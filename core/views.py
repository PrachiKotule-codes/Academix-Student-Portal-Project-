from decimal import Decimal, InvalidOperation
from functools import wraps

import secrets
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Max, Q
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from . import ai_service, analytics, email_service, sms_service
from .forms import AssessmentForm, DoubtForm, QuestionFormSet, ResourceForm
from .models import (Answer, Assessment, ClassRoom, Doubt, FeedbackResponse,
                     Message, PasswordResetOTP, Resource,
                     RevisionActivity, RevisionCompletion, RevisionPlan,
                     Subject, Submission, Topic, User)


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapper(request, *args, **kwargs):
            if request.user.role not in roles and not request.user.is_superuser:
                raise PermissionDenied('This page is not for your role.')
            return view(request, *args, **kwargs)
        return wrapper
    return decorator


teacher_only = role_required(User.Role.TEACHER, User.Role.ADMIN)
student_only = role_required(User.Role.STUDENT)


def teacher_subjects(user):
    return Subject.objects.all() if user.is_superuser or user.role == User.Role.ADMIN \
        else Subject.objects.filter(teacher=user)


def check_teacher_owns(user, subject):
    if not (user.is_superuser or user.role == User.Role.ADMIN or subject.teacher_id == user.id):
        raise PermissionDenied('You can only access your own subjects.')


def visible_subjects(user):
    """Subjects this user may browse, organised class -> subject."""
    if user.is_student:
        qs = Subject.objects.filter(classroom=user.classroom)
    else:
        qs = teacher_subjects(user)
    return qs.select_related('classroom', 'teacher').order_by(
        'classroom__name', 'name')


def class_tabs(subjects):
    tabs, seen = [], set()
    for sub in subjects:
        if sub.classroom_id not in seen:
            seen.add(sub.classroom_id)
            tabs.append(sub.classroom)
    return tabs


def apply_org_filters(request, qs, subjects, subject_field='subject'):
    """Class -> subject -> topic filtering shared by list pages."""
    classroom_id = request.GET.get('classroom', '')
    subject_id = request.GET.get('subject', '')
    topic_id = request.GET.get('topic', '')
    if classroom_id:
        qs = qs.filter(**{f'{subject_field}__classroom_id': classroom_id})
    if subject_id:
        qs = qs.filter(**{f'{subject_field}_id': subject_id})
    topics = Topic.objects.filter(subject__in=subjects)
    if subject_id:
        topics = topics.filter(subject_id=subject_id)
    elif classroom_id:
        topics = topics.filter(subject__classroom_id=classroom_id)
    return qs, {
        'classrooms': class_tabs(subjects),
        'subjects': subjects,
        'topics': topics.select_related('subject').order_by(
            'subject__classroom__name', 'subject__name', 'order', 'name'),
        'selected_classroom': classroom_id,
        'selected_subject': subject_id,
        'selected_topic': topic_id,
    }


def group_subject_lessons(rows, subject_of, topic_of):
    """Group rows Subject -> numbered Lessons (topics in subject order).
    Each row appears once, under its primary lesson."""
    subjects = {}
    for row in rows:
        subject = subject_of(row)
        block = subjects.setdefault(subject.id, {'subject': subject, 'lessons': {}, 'count': 0})
        block['count'] += 1
        topic = topic_of(row)
        key = topic.id if topic else 0
        lesson = block['lessons'].setdefault(key, {'topic': topic, 'rows': []})
        lesson['rows'].append(row)
    out = []
    for block in subjects.values():
        ordered_topics = list(block['subject'].topics.order_by('order', 'name'))
        number = {topic.id: i + 1 for i, topic in enumerate(ordered_topics)}
        lessons = sorted(block['lessons'].values(),
                         key=lambda l: number.get(l['topic'].id, 999) if l['topic'] else 999)
        for lesson in lessons:
            lesson['number'] = number.get(lesson['topic'].id, '–') if lesson['topic'] else '–'
            lesson['name'] = lesson['topic'].name if lesson['topic'] else 'General'
        block['lessons'] = lessons
        out.append(block)
    out.sort(key=lambda b: (b['subject'].classroom.name, b['subject'].name))
    return out


# ---------------------------------------------------------------- dashboards
@login_required
def dashboard(request):
    if request.user.is_student:
        return student_dashboard(request)
    if request.user.is_admin:
        return admin_dashboard(request)
    return teacher_dashboard(request)


def _phone_key(phone):
    digits = ''.join(ch for ch in (phone or '') if ch.isdigit())
    return digits[-10:] if len(digits) >= 10 else digits


def _send_otp_email(user, code):
    """Primary OTP channel: registered email via Brevo (preferred,
    BREVO_API_KEY + BREVO_SENDER_EMAIL in .env), SMTP second. Only
    counts as delivered when a provider really accepted it; otherwise
    the admin/terminal fallback stays available for the demo."""
    return email_service.send_otp_email(user, code)


OTP_NOT_ACTIVE = ('Email service is not active in this school setup yet. '
                  'Ask admin - OTP is available in Manage School.')


def _issue_otp(request, user, method='email'):
    """Create + deliver an OTP. Returns (otp, notice, notice_kind).
    The notice is honest: it only claims delivery that really happened."""
    now = timezone.now()
    code = f'{secrets.randbelow(1000000):06d}'
    email_status = _send_otp_email(user, code)
    # SMS code path kept dormant: only attempted when a provider is
    # configured in .env (sms_service checks env itself).
    sms_status = sms_service.send_otp_sms(user.phone, code) if user.phone else 'sms-none'
    delivered = email_status.startswith('sent-') or sms_status.startswith('sent')
    status = f'email:{email_status} sms:{sms_status}'
    PasswordResetOTP.objects.filter(
        user=user, used_at__isnull=True).update(admin_code='')
    otp = PasswordResetOTP.objects.create(
        user=user, code_hash=make_password(code),
        admin_code='' if delivered else code,
        phone=user.phone, delivery_status=status[:80],
        expires_at=now + timedelta(minutes=10))
    if not delivered:
        print(f'[Academix OTP demo] {user.username}: {code} '
              f'({status}; admin can also see it in Manage School)')
    if email_status.startswith('sent-'):
        notice, kind = 'OTP sent to your registered email.', 'success'
    elif sms_status.startswith('sent'):
        notice, kind = 'OTP sent to your registered mobile number.', 'success'
    elif 'failed' in email_status:
        notice, kind = ('We could not send the email right now. '
                        'Ask admin - OTP is available in Manage School.'), 'warning'
    else:
        notice, kind = OTP_NOT_ACTIVE, 'warning'
    request.session['otp_user_id'] = user.id
    request.session['otp_id'] = otp.id
    request.session['otp_method'] = method
    request.session['otp_notice'] = notice
    request.session['otp_notice_kind'] = kind
    return otp, notice, kind


def _otp_cooldown_seconds(otp):
    """Seconds until a resend is allowed (60s from issue; 0 if the OTP
    is expired / attempts exhausted, so a fresh one can be requested)."""
    if not otp or otp.used_at or otp.attempts >= 5 \
            or timezone.now() > otp.expires_at:
        return 0
    elapsed = (timezone.now() - otp.created_at).total_seconds()
    return max(0, int(60 - elapsed) + (1 if elapsed < 60 else 0))


def forgot_password(request):
    """Step 1: user ID + registered EMAIL -> 6-digit OTP by email.

    Admin first gives every student/teacher a user ID + initial password
    and saves their email. If forgotten, the OTP goes to that registered
    email when Brevo (preferred) or SMTP is configured in .env;
    otherwise the page says so
    honestly and the school admin can read the OTP in Manage School ->
    Password reset OTPs (also printed to the server console locally).
    Registered mobile number is kept as an optional alternative.
    """
    errors = {}
    values = {'username': '', 'email': '', 'phone': '', 'method': 'email'}
    if request.method == 'POST':
        values['username'] = request.POST.get('username', '').strip()
        values['email'] = request.POST.get('email', '').strip()
        values['phone'] = request.POST.get('phone', '').strip()
        values['method'] = 'phone' if request.POST.get('method') == 'phone' else 'email'
        username, email, phone = values['username'], values['email'], values['phone']
        if not username:
            errors['username'] = 'Enter your user ID.'
        if values['method'] == 'phone':
            if not phone:
                errors['phone'] = 'Enter your registered mobile number.'
            elif len(_phone_key(phone)) < 10:
                errors['phone'] = 'Enter a valid 10-digit mobile number.'
        else:
            if not email:
                errors['email'] = 'Enter your registered email address.'
            else:
                try:
                    validate_email(email)
                except ValidationError:
                    errors['email'] = 'Enter a valid email address, e.g. name@gmail.com.'
        user = None
        if not errors:
            user = User.objects.filter(
                username__iexact=username, is_active=True).first()
            if not user:
                errors['username'] = ('This user ID was not found. '
                                      'Check the user ID given by your admin.')
            elif values['method'] == 'phone':
                if not user.phone or _phone_key(user.phone) != _phone_key(phone):
                    errors['phone'] = ('This mobile number is not registered '
                                       'with this user ID.')
            elif not user.email or user.email.strip().lower() != email.lower():
                errors['email'] = ('This email is not registered with this user ID.')
        if user and not errors:
            now = timezone.now()
            request.session.pop('otp_verified_id', None)
            latest_valid = PasswordResetOTP.objects.filter(
                user=user, used_at__isnull=True, expires_at__gt=now,
                attempts__lt=5).order_by('-created_at').first()
            hour_count = PasswordResetOTP.objects.filter(
                user=user, created_at__gte=now - timedelta(hours=1)).count()
            if latest_valid and _otp_cooldown_seconds(latest_valid) > 0:
                # Reuse the still-valid OTP instead of orphaning session.
                request.session['otp_user_id'] = user.id
                request.session['otp_id'] = latest_valid.id
                request.session['otp_method'] = values['method']
                request.session['otp_notice'] = (
                    'An OTP was already generated for you. Enter it below, '
                    'or resend after the timer.')
                request.session['otp_notice_kind'] = 'info'
                return redirect('forgot_verify')
            if hour_count >= 5:
                errors['username'] = ('Too many OTP requests for this user ID. '
                                      'Please try again after one hour, or ask admin.')
            else:
                _issue_otp(request, user, values['method'])
                return redirect('forgot_verify')
    return render(request, 'registration/forgot_password.html',
                  {'errors': errors, 'values': values, 'step': 1})


def _current_otp(request):
    return PasswordResetOTP.objects.filter(
        pk=request.session.get('otp_id'),
        user_id=request.session.get('otp_user_id')).select_related('user').first()


def forgot_verify(request):
    """Step 2: enter the OTP (10-minute expiry, max 5 attempts,
    resend after 60 seconds)."""
    error = ''
    otp = _current_otp(request)
    if request.method == 'POST' and request.POST.get('action') == 'resend':
        if not otp:
            error = 'This OTP is no longer valid. Please request a new one.'
        elif _otp_cooldown_seconds(otp) > 0:
            error = (f'Please wait {_otp_cooldown_seconds(otp)} seconds '
                     'before requesting a new OTP.')
        elif PasswordResetOTP.objects.filter(
                user=otp.user,
                created_at__gte=timezone.now() - timedelta(hours=1)).count() >= 5:
            error = ('Too many OTP requests for this user ID. '
                     'Please try again after one hour, or ask admin.')
        else:
            otp, _, _ = _issue_otp(request, otp.user,
                                   request.session.get('otp_method', 'email'))
            return redirect('forgot_verify')
    elif request.method == 'POST':
        raw = request.POST.get('otp', '').strip().replace(' ', '')
        if not otp or otp.used_at:
            error = 'This OTP is no longer valid. Please request a new one.'
        elif timezone.now() > otp.expires_at:
            otp.admin_code = ''
            otp.save(update_fields=['admin_code'])
            error = 'OTP expired. Please resend a new OTP below.'
        elif otp.attempts >= 5:
            error = 'Too many wrong attempts. Please resend a new OTP below.'
        elif not raw:
            error = 'Enter the 6-digit OTP.'
        elif not raw.isdigit() or len(raw) != 6:
            error = 'OTP must be exactly 6 digits.'
        elif check_password(raw, otp.code_hash):
            request.session['otp_verified_id'] = otp.id
            return redirect('forgot_reset')
        else:
            otp.attempts += 1
            otp.save(update_fields=['attempts'])
            left = 5 - otp.attempts
            if left > 0:
                error = (f'Incorrect OTP. {left} attempt'
                         f'{"s" if left != 1 else ""} left.')
            else:
                error = 'Incorrect OTP. No attempts left. Please resend a new OTP below.'
    notice = request.session.get('otp_notice', '')
    kind = request.session.get('otp_notice_kind', 'info')
    return render(request, 'registration/forgot_verify.html', {
        'error': error, 'notice': notice, 'notice_kind': kind, 'step': 2,
        'cooldown': _otp_cooldown_seconds(otp),
        'attempts_left': max(0, 5 - otp.attempts) if otp else 0,
        'has_otp': bool(otp and not otp.used_at)})


def forgot_reset(request):
    """Step 3: set a new password after OTP verification."""
    otp = PasswordResetOTP.objects.filter(
        pk=request.session.get('otp_verified_id'), used_at__isnull=True).select_related('user').first()
    if not otp or timezone.now() > otp.expires_at:
        return redirect('forgot_password')
    errors = {}
    if request.method == 'POST':
        pw1 = request.POST.get('password1', '')
        pw2 = request.POST.get('password2', '')
        if not pw1:
            errors['password1'] = 'Enter a new password.'
        elif len(pw1) < 8:
            errors['password1'] = 'Password must be at least 8 characters long.'
        if not pw2:
            errors['password2'] = 'Confirm your new password.'
        elif pw1 and pw1 != pw2:
            errors['password2'] = 'Both passwords do not match.'
        if not errors:
            try:
                validate_password(pw1, otp.user)
            except ValidationError as exc:
                errors['password1'] = ' '.join(exc.messages)
            else:
                otp.user.set_password(pw1)
                otp.user.save(update_fields=['password'])
                otp.used_at = timezone.now()
                otp.admin_code = ''
                otp.save(update_fields=['used_at', 'admin_code'])
                for key in ('otp_user_id', 'otp_id', 'otp_verified_id',
                            'otp_method', 'otp_notice', 'otp_notice_kind'):
                    request.session.pop(key, None)
                messages.success(request, 'Password reset done. Login with your new password.')
                return redirect('login')
    return render(request, 'registration/forgot_reset.html',
                  {'errors': errors, 'username': otp.user.username, 'step': 3})


@role_required(User.Role.ADMIN)
def admin_dashboard(request):
    ctx = {
        'class_count': ClassRoom.objects.count(),
        'subject_count': Subject.objects.count(),
        'teacher_count': User.objects.filter(role=User.Role.TEACHER).count(),
        'student_count': User.objects.filter(role=User.Role.STUDENT).count(),
        'classes': ClassRoom.objects.annotate(
            student_total=Count('students', distinct=True),
            subject_total=Count('subjects', distinct=True)).order_by('name'),
        'subjects': Subject.objects.select_related('classroom', 'teacher').order_by('classroom__name', 'name'),
        'recent_users': User.objects.order_by('-date_joined')[:6],
        'teachers': User.objects.filter(role=User.Role.TEACHER).order_by('first_name'),
    }
    return render(request, 'core/dashboard_admin.html', ctx)


@teacher_only
def teacher_dashboard(request):
    subjects = teacher_subjects(request.user)
    assessments = Assessment.objects.filter(subject__in=subjects)
    pending_review = Submission.objects.filter(
        assessment__subject__in=subjects,
        status__in=[Submission.Status.SUBMITTED, Submission.Status.EVALUATED]).count()
    weak_topics, mistakes = [], []
    for s in subjects:
        weak_topics += [dict(r, subject=s) for r in analytics.topic_stats(s) if r['is_class_gap']]
        mistakes += analytics.common_mistakes(s)
    ctx = {
        'subjects': subjects,
        'student_count': User.objects.filter(role=User.Role.STUDENT,
                                             classroom__subjects__in=subjects).distinct().count(),
        'assessment_count': assessments.count(),
        'submission_count': Submission.objects.filter(assessment__subject__in=subjects)
                            .exclude(status=Submission.Status.DRAFT).count(),
        'pending_review': pending_review,
        'weak_topics': weak_topics[:4],
        'mistakes': mistakes[:5],
        'recent': assessments[:5],
        'open_doubts': Doubt.objects.filter(subject__in=subjects, answer='').count(),
        'unread_messages': Message.objects.filter(recipient=request.user, read_at__isnull=True).count(),
        'recent_submissions': Submission.objects.filter(assessment__subject__in=subjects).exclude(status=Submission.Status.DRAFT).select_related('student', 'assessment__subject').order_by('-submitted_at')[:5],
    }
    return render(request, 'core/dashboard_teacher.html', ctx)


@student_only
def student_dashboard(request):
    me = request.user
    published = Assessment.objects.filter(status=Assessment.Status.PUBLISHED,
                                          subject__classroom=me.classroom)
    my_subs = {s.assessment_id: s for s in me.submissions.all()}
    due, deadlines = [], []
    for a in published:
        sub = my_subs.get(a.id)
        if not sub or sub.status == Submission.Status.DRAFT:
            due.append(a)
            deadlines.append({'assessment': a, 'submission': sub})
    released = me.submissions.filter(status=Submission.Status.RELEASED)
    exam_results = [s for s in released if s.assessment.is_exam]
    exam_average = round(sum(s.percentage for s in exam_results) / len(exam_results), 1) \
        if exam_results else None
    topic_rows = analytics.student_topic_summary(me)
    revision_pending = RevisionActivity.objects.filter(
        target_students=me, plan__status=RevisionPlan.Status.APPROVED).exclude(
        completions__student=me, completions__done=True).count()
    ctx = {
        'due_count': len(due),
        'submitted_count': me.submissions.exclude(status=Submission.Status.DRAFT).count(),
        'feedback_count': released.count(),
        'exam_average': exam_average,
        'revision_pending': revision_pending,
        'deadlines': sorted(deadlines, key=lambda d: d['assessment'].due_date or timezone.now())[:4],
        'latest_feedback': released.order_by('-submitted_at')[:3],
        'exam_results': exam_results[:5],
        'weak_topics': [r for r in topic_rows if r['weak']][:4],
        'strong_topics': [r for r in reversed(topic_rows) if not r['weak']][:4],
        'resources': Resource.objects.filter(subject__classroom=me.classroom)[:4],
        'my_doubts': me.doubts.all()[:4],
        'unread_messages': Message.objects.filter(recipient=me, read_at__isnull=True).count(),
        'subjects': visible_subjects(me),
    }
    return render(request, 'core/dashboard_student.html', ctx)


# ---------------------------------------------------------------- assessments
@login_required
def assessment_list(request, type_):
    if type_ not in ('homework', 'exam'):
        raise PermissionDenied
    subjects = visible_subjects(request.user)
    qs = Assessment.objects.filter(type=type_, subject__in=subjects).select_related(
        'subject__classroom').prefetch_related('questions__topic', 'submissions')
    if request.user.is_student:
        qs = qs.filter(status=Assessment.Status.PUBLISHED)
    qs, org = apply_org_filters(request, qs, subjects)
    if org['selected_topic']:
        qs = qs.filter(questions__topic_id=org['selected_topic']).distinct()
    status = request.GET.get('status', '')
    if status and not request.user.is_student:
        qs = qs.filter(status=status)
    q = request.GET.get('q', '').strip()
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(subject__name__icontains=q) |
                       Q(questions__topic__name__icontains=q)).distinct()
    rows = []
    my_subs = {}
    if request.user.is_student:
        my_subs = {sub.assessment_id: sub for sub in request.user.submissions.all()}
    for a in qs.order_by('subject__classroom__name', 'subject__name', '-created_at'):
        topics = []
        for question in a.questions.all():
            if question.topic.name not in topics:
                topics.append(question.topic.name)
        submitted = sum(1 for sub in a.submissions.all()
                        if sub.status != Submission.Status.DRAFT)
        waiting = sum(1 for sub in a.submissions.all() if sub.status in (
            Submission.Status.SUBMITTED, Submission.Status.EVALUATED))
        primary = next((q.topic for q in a.questions.all()), None)
        rows.append({'assessment': a, 'topics': topics, 'submitted': submitted,
                     'waiting': waiting, 'my_submission': my_subs.get(a.id),
                     'primary_topic': primary})
    grouped = group_subject_lessons(rows, lambda r: r['assessment'].subject,
                                    lambda r: r['primary_topic'])
    recent_rows = sorted(rows, key=lambda r: r['assessment'].created_at, reverse=True)[:2]
    ctx = {'rows': rows, 'grouped': grouped, 'recent_rows': recent_rows,
           'assessments': qs, 'type': type_, 'q': q,
           'status': status, 'total': len(rows),
           'published_total': sum(1 for r in rows if r['assessment'].status == 'published'),
           'waiting_total': sum(r['waiting'] for r in rows), **org}
    return render(request, 'core/assessment_list.html', ctx)


@teacher_only
def assessment_create(request, type_):
    if type_ not in ('homework', 'exam'):
        raise PermissionDenied
    subjects = teacher_subjects(request.user).select_related('classroom').order_by(
        'classroom__name', 'name')
    if request.method == 'POST':
        form = AssessmentForm(request.POST, subjects=subjects)
        formset = QuestionFormSet(request.POST, form_kwargs={'subjects': subjects})
        if form.is_valid() and formset.is_valid():
            filled = [d for d in formset.cleaned_data
                      if d and not d.get('DELETE') and d.get('text')]
            # Typed new topics are created under the selected subject below.
            subject = form.cleaned_data['subject']
            check_teacher_owns(request.user, subject)
            if not filled:
                messages.error(request, 'Add at least one question.')
            elif any(d.get('topic') and d['topic'].subject_id != subject.id for d in filled):
                messages.error(request, 'Every question topic must belong to the selected class/subject.')
            elif type_ == 'exam' and any((d.get('max_marks') or 0) <= 0 for d in filled):
                messages.error(request, 'Every exam question needs max marks above 0.')
            else:
                assessment = form.save(commit=False)
                assessment.type = type_
                assessment.created_by = request.user
                if type_ == 'homework':
                    assessment.duration_minutes = None
                assessment.save()
                formset.instance = assessment
                questions = formset.save(commit=False)
                by_form = {id(f.instance): (f.cleaned_data.get('new_topic') or '').strip()
                           for f in formset.forms if f.cleaned_data.get('text')}
                for question in questions:
                    new_topic = by_form.get(id(question), '')
                    if new_topic:
                        question.topic, _ = Topic.objects.get_or_create(
                            subject=subject, name=new_topic,
                            defaults={'order': subject.topics.count() + 1})
                for i, question in enumerate(questions):
                    question.order = i
                    if type_ == 'homework':
                        question.max_marks = 0  # homework never carries marks
                    question.save()
                for deleted in formset.deleted_objects:
                    deleted.delete()
                messages.success(request, f'{assessment.get_type_display()} saved.')
                return redirect('assessment_detail', pk=assessment.pk)
    else:
        initial = {}
        if request.GET.get('subject'):
            initial['subject'] = request.GET['subject']
        form = AssessmentForm(initial=initial, subjects=subjects)
        formset = QuestionFormSet(form_kwargs={'subjects': subjects})
    topics = Topic.objects.filter(subject__in=subjects)
    return render(request, 'core/assessment_form.html',
                  {'form': form, 'formset': formset, 'type': type_, 'topics': topics,
                   'subjects': subjects})


@login_required
def assessment_detail(request, pk):
    assessment = get_object_or_404(Assessment, pk=pk)
    ctx = {'assessment': assessment, 'questions': assessment.questions.all()}
    if request.user.is_student:
        if assessment.status != Assessment.Status.PUBLISHED or \
                assessment.subject.classroom_id != request.user.classroom_id:
            raise PermissionDenied
        ctx['my_submission'] = request.user.submissions.filter(assessment=assessment).first()
    else:
        check_teacher_owns(request.user, assessment.subject)
        students = User.objects.filter(role=User.Role.STUDENT,
                                       classroom=assessment.subject.classroom)
        subs = {s.student_id: s for s in assessment.submissions.all()}
        ctx['rows'] = [{'student': s, 'submission': subs.get(s.id)} for s in students]
        ctx['submitted'] = sum(1 for s in subs.values() if s.status != Submission.Status.DRAFT)
        ctx['pending'] = len(students) - ctx['submitted']
    return render(request, 'core/assessment_detail.html', ctx)


@teacher_only
def assessment_toggle_publish(request, pk):
    assessment = get_object_or_404(Assessment, pk=pk)
    check_teacher_owns(request.user, assessment.subject)
    if request.method == 'POST':
        assessment.status = (Assessment.Status.DRAFT
                             if assessment.status == Assessment.Status.PUBLISHED
                             else Assessment.Status.PUBLISHED)
        assessment.save()
        messages.success(request, f'Now {assessment.get_status_display()}.')
    return redirect('assessment_detail', pk=pk)


def extract_pdf_text(uploaded):
    try:
        from pypdf import PdfReader
        reader = PdfReader(uploaded)
        return '\n'.join((page.extract_text() or '') for page in reader.pages)[:20000]
    except Exception:
        return ''


@student_only
def attempt(request, pk):
    assessment = get_object_or_404(Assessment, pk=pk, status=Assessment.Status.PUBLISHED)
    if assessment.subject.classroom_id != request.user.classroom_id:
        raise PermissionDenied
    submission, _ = Submission.objects.get_or_create(
        assessment=assessment, student=request.user)
    if submission.status != Submission.Status.DRAFT:
        messages.info(request, 'Already submitted - answers are locked.')
        return redirect('assessment_detail', pk=pk)
    questions = list(assessment.questions.all())
    existing = {a.question_id: a.text for a in submission.answers.all()}
    if request.method == 'POST':
        for question in questions:
            Answer.objects.update_or_create(
                submission=submission, question=question,
                defaults={'text': request.POST.get(f'ans_{question.id}', '').strip()})
        if request.FILES.get('pdf'):
            submission.pdf = request.FILES['pdf']
            submission.extracted_text = extract_pdf_text(request.FILES['pdf'])
        if request.POST.get('action') == 'submit':
            submission.status = Submission.Status.SUBMITTED
            submission.submitted_at = timezone.now()
            submission.is_late = bool(assessment.due_date and timezone.now() > assessment.due_date)
            submission.save()
            messages.success(request, 'Submitted successfully. Good luck!')
            return redirect('dashboard')
        submission.save()
        messages.success(request, 'Draft saved.')
        return redirect('attempt', pk=pk)
    return render(request, 'core/attempt.html',
                  {'assessment': assessment, 'questions': questions, 'existing': existing})


# ---------------------------------------------------------------- teacher review
@teacher_only
def tracker(request):
    """Step 1: pick a homework/exam, organised class -> subject."""
    subjects = visible_subjects(request.user)
    qs = Assessment.objects.filter(subject__in=subjects).select_related(
        'subject__classroom').prefetch_related('submissions', 'questions__topic')
    qs, org = apply_org_filters(request, qs, subjects)
    type_ = request.GET.get('type', 'homework')
    if type_ not in ('homework', 'exam'):
        type_ = 'homework'
    qs = qs.filter(type=type_)
    if org['selected_topic']:
        qs = qs.filter(questions__topic_id=org['selected_topic']).distinct()
    q = request.GET.get('q', '').strip()
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(subject__name__icontains=q)).distinct()
    rows = []
    for a in qs.order_by('subject__classroom__name', 'subject__name', '-created_at'):
        subs = list(a.submissions.all())
        class_total = User.objects.filter(
            role=User.Role.STUDENT, classroom=a.subject.classroom).count()
        topics = []
        for question in a.questions.all():
            if question.topic.name not in topics:
                topics.append(question.topic.name)
        rows.append({
            'assessment': a, 'topics': topics,
            'primary_topic': next((q.topic for q in a.questions.all()), None),
            'submitted': sum(1 for x in subs if x.status != Submission.Status.DRAFT),
            'waiting': sum(1 for x in subs if x.status in (
                Submission.Status.SUBMITTED, Submission.Status.EVALUATED)),
            'released': sum(1 for x in subs if x.status == Submission.Status.RELEASED),
            'class_total': class_total})
    grouped = group_subject_lessons(rows, lambda r: r['assessment'].subject,
                                    lambda r: r['primary_topic'])
    recent_rows = sorted(rows, key=lambda r: r['assessment'].created_at, reverse=True)[:2]
    return render(request, 'core/tracker.html',
                  {'rows': rows, 'grouped': grouped, 'recent_rows': recent_rows,
                   'q': q, 'type': type_, **org})


@teacher_only
def assessment_submissions(request, pk):
    """Step 2: ERP table of every student for one homework/exam."""
    assessment = get_object_or_404(
        Assessment.objects.select_related('subject__classroom'), pk=pk)
    check_teacher_owns(request.user, assessment.subject)
    students = User.objects.filter(
        role=User.Role.STUDENT, classroom=assessment.subject.classroom
    ).order_by('first_name', 'last_name')
    subs = {sub.student_id: sub for sub in assessment.submissions.select_related('student')}
    q = request.GET.get('q', '').strip().lower()
    status = request.GET.get('status', '')
    rows = []
    for student in students:
        sub = subs.get(student.id)
        level = ''
        if sub and sub.status == Submission.Status.RELEASED:
            levels = [a.final_level for a in sub.answers.all() if a.final_level]
            if 'not_understood' in levels:
                level = 'Needs support'
            elif 'partial' in levels:
                level = 'Partial'
            elif levels:
                level = 'Understood'
        row_status = sub.status if sub else 'pending'
        if q and q not in student.display_name.lower() and q not in student.username.lower():
            continue
        if status and row_status != status:
            continue
        rows.append({'student': student, 'submission': sub, 'level': level,
                     'row_status': row_status})
    return render(request, 'core/assessment_submissions.html',
                  {'assessment': assessment, 'rows': rows, 'q': request.GET.get('q', ''),
                   'status': status,
                   'submitted': sum(1 for x in subs.values() if x.status != Submission.Status.DRAFT),
                   'waiting': sum(1 for x in subs.values() if x.status in (
                       Submission.Status.SUBMITTED, Submission.Status.EVALUATED)),
                   'released': sum(1 for x in subs.values() if x.status == Submission.Status.RELEASED),
                   'class_total': students.count()})


@login_required
def submission_pdf(request, pk):
    """Permission-checked PDF: owning student, subject teacher, or admin."""
    submission = get_object_or_404(Submission, pk=pk)
    user = request.user
    allowed = (user.is_admin or submission.student_id == user.id or
               (not user.is_student and submission.assessment.subject.teacher_id == user.id))
    if not allowed:
        raise PermissionDenied('You cannot open this answer file.')
    if not submission.pdf:
        raise Http404('No PDF uploaded for this submission.')
    return FileResponse(submission.pdf.open('rb'), content_type='application/pdf')


@login_required
def resource_file(request, pk):
    resource = get_object_or_404(Resource, pk=pk)
    user = request.user
    allowed = (user.is_admin or resource.subject.teacher_id == user.id or
               (user.is_student and resource.subject.classroom_id == user.classroom_id))
    if not allowed:
        raise PermissionDenied('You cannot open this resource file.')
    if not resource.file:
        raise Http404('No file attached to this resource.')
    return FileResponse(resource.file.open('rb'), as_attachment=False)


@teacher_only
def evaluate(request, pk):
    submission = get_object_or_404(Submission, pk=pk)
    check_teacher_owns(request.user, submission.assessment.subject)
    if request.method == 'POST' and submission.status in (
            Submission.Status.SUBMITTED, Submission.Status.EVALUATED):
        for answer in submission.answers.select_related('question'):
            text = answer.text or submission.extracted_text
            suggestion = ai_service.evaluate_answer(
                answer.question, text, is_exam=submission.assessment.is_exam)
            ai_service.apply_suggestion(answer, suggestion)
        submission.status = Submission.Status.EVALUATED
        submission.save()
        messages.success(request, 'AI review ready. Please check and approve before release.')
    return redirect('review', pk=pk)


@teacher_only
def review(request, pk):
    submission = get_object_or_404(Submission, pk=pk)
    check_teacher_owns(request.user, submission.assessment.subject)
    answers = submission.answers.select_related('question__topic').all()
    if request.method == 'POST':
        for answer in answers:
            answer.final_feedback = request.POST.get(f'feedback_{answer.id}', '')
            answer.final_level = request.POST.get(f'level_{answer.id}', answer.final_level)
            if submission.assessment.is_exam:
                try:
                    marks = Decimal(request.POST.get(f'marks_{answer.id}', '0'))
                except InvalidOperation:
                    marks = Decimal('0')
                answer.final_marks = max(Decimal('0'), min(marks, answer.question.max_marks))
            answer.save()
        submission.status = Submission.Status.RELEASED
        submission.save()
        messages.success(request, 'Approved and released to the student.')
        return redirect('tracker')
    return render(request, 'core/review.html',
                  {'submission': submission, 'answers': answers,
                   'levels': Answer.Level.choices})


# ---------------------------------------------------------------- analytics/reports

def _pulse_subjects(user):
    """Subjects with approved-answer counts, for Class Pulse tabs/default."""
    return list(teacher_subjects(user).select_related('classroom').annotate(
        approved_count=Count('topics__questions__answers', distinct=True, filter=Q(
            topics__questions__answers__submission__status=Submission.Status.RELEASED))
    ).order_by('classroom__name', 'name'))


def _default_pulse_subject(subjects, requested):
    chosen = next((x for x in subjects if str(x.pk) == requested), None)
    if chosen:
        return chosen
    # Default: Physics with data first (main demo subject), else the
    # subject with most approved data. Never an alphabetical empty
    # subject with blank graphs.
    physics = [s for s in subjects if s.name == 'Physics' and s.approved_count]
    if physics:
        return max(physics, key=lambda s: s.approved_count)
    return max(subjects, key=lambda s: s.approved_count, default=None)


def _subject_groups(subjects):
    groups = []
    for s in subjects:
        if not groups or groups[-1][0].pk != s.classroom_id:
            groups.append((s.classroom, []))
        groups[-1][1].append(s)
    return groups


@teacher_only
def analytics_page(request):
    """Class Pulse: main learning-gap detection page."""
    subjects = _pulse_subjects(request.user)
    subject = _default_pulse_subject(subjects, request.GET.get('subject'))
    ctx = {'subjects': subjects, 'subject': subject,
           'subject_groups': _subject_groups(subjects),
           'classrooms': class_tabs(subjects)}
    if subject:
        stats = analytics.topic_stats(subject)
        topics, rows = analytics.heatmap(subject)
        # filters: student search, topic, status
        q = request.GET.get('q', '').strip().lower()
        topic_id = request.GET.get('topic', '')
        status = request.GET.get('status', '')
        if topic_id:
            stats = [r for r in stats if str(r['topic'].pk) == topic_id]
            idx = [i for i, t in enumerate(topics) if str(t.pk) == topic_id]
            if idx:
                topics = [topics[idx[0]]]
                for r in rows:
                    r['cells'] = [r['cells'][idx[0]]]
                    r['weak_count'] = 1 if r['cells'][0]['level'] in analytics.WEAK_LEVELS else 0
        if q:
            rows = [r for r in rows if q in r['student'].display_name.lower()
                    or q in r['student'].username.lower()]
        if status == 'weak':
            rows = [r for r in rows if r['weak_count']]
        elif status == 'strong':
            rows = [r for r in rows if not r['weak_count']]
        # understanding distribution over released answers
        dist = {'understood': 0, 'partial': 0, 'not_understood': 0}
        for a in analytics.released_answers(subject=subject):
            if a.final_level in dist:
                dist[a.final_level] += 1
        dist_total = sum(dist.values()) or 1
        distribution = [{'label': k.replace('_', ' ').title(), 'level': k, 'count': v,
                         'percent': round(v / dist_total * 100)} for k, v in dist.items()]
        # subject comparison for this teacher
        comparison = []
        for sub in subjects:
            st = analytics.topic_stats(sub)
            comparison.append({'subject': sub,
                'avg_weak': round(sum(r['weak_percent'] for r in st) / len(st)) if st else 0,
                'gaps': sum(1 for r in st if r['is_class_gap'])})
        # weak students list (all topics, before heatmap topic filter effect on weak_count recompute from summary)
        weak_students = []
        for student in User.objects.filter(role=User.Role.STUDENT, classroom=subject.classroom):
            summary = [r for r in analytics.student_topic_summary(student)
                       if r['topic'].subject_id == subject.id and r['weak']]
            if summary:
                weak_students.append({'student': student, 'weak_topics': summary,
                                      'weak_count': len(summary)})
        weak_students.sort(key=lambda r: -r['weak_count'])
        if q:
            weak_students = [r for r in weak_students if q in r['student'].display_name.lower()]
        released_count = sum(r['answers'] for r in analytics.topic_stats(subject))
        ctx.update({'stats': stats, 'q': request.GET.get('q', ''),
                    'selected_topic': topic_id, 'status': status,
                    'all_topics': subject.topics.all(),
                    'mistakes': analytics.common_mistakes(subject),
                    'heatmap_topics': topics, 'heatmap_rows': rows,
                    'distribution': distribution, 'comparison': comparison,
                    'weak_students': weak_students,
                    'gap_count': sum(1 for r in analytics.topic_stats(subject) if r['is_class_gap']),
                    'student_total': User.objects.filter(role=User.Role.STUDENT, classroom=subject.classroom).count(),
                    'released_answers': released_count,
                    'avg_weak': round(sum(r['weak_percent'] for r in analytics.topic_stats(subject)) / len(analytics.topic_stats(subject))) if analytics.topic_stats(subject) else 0,
                    'weakest': analytics.topic_stats(subject)[0] if analytics.topic_stats(subject) else None})
    return render(request, 'core/analytics.html', ctx)


def _pulse_subject(request):
    subjects = _pulse_subjects(request.user)
    return subjects, _default_pulse_subject(subjects, request.GET.get('subject'))


@teacher_only
def weak_students_page(request):
    """Inner Class Pulse page: weak students for one class-subject."""
    subjects, subject = _pulse_subject(request)
    q = request.GET.get('q', '').strip().lower()
    rows = []
    if subject:
        for student in User.objects.filter(role=User.Role.STUDENT, classroom=subject.classroom):
            summary = [r for r in analytics.student_topic_summary(student)
                       if r['topic'].subject_id == subject.id and r['weak']]
            if summary:
                rows.append({'student': student, 'weak_topics': summary, 'weak_count': len(summary)})
        rows.sort(key=lambda r: (-r['weak_count'], r['student'].display_name))
        if q:
            rows = [r for r in rows if q in r['student'].display_name.lower() or q in r['student'].username.lower()]
    return render(request, 'core/weak_students.html',
                  {'subjects': subjects, 'subject': subject, 'weak_students': rows,
                   'subject_groups': _subject_groups(subjects), 'q': request.GET.get('q', '')})


@teacher_only
def heatmap_page(request):
    """Inner Class Pulse page: student-wise topic heatmap."""
    subjects, subject = _pulse_subject(request)
    q = request.GET.get('q', '').strip().lower()
    topics, rows = ([], [])
    if subject:
        topics, rows = analytics.heatmap(subject)
        if q:
            rows = [r for r in rows if q in r['student'].display_name.lower() or q in r['student'].username.lower()]
    return render(request, 'core/heatmap.html',
                  {'subjects': subjects, 'subject': subject, 'heatmap_topics': topics,
                   'heatmap_rows': rows, 'subject_groups': _subject_groups(subjects), 'q': request.GET.get('q', '')})


@teacher_only
def exam_report(request, pk):
    assessment = get_object_or_404(Assessment, pk=pk, type=Assessment.Type.EXAM)
    check_teacher_owns(request.user, assessment.subject)
    released = [s for s in assessment.submissions.filter(status=Submission.Status.RELEASED)
                .select_related('student')]
    released.sort(key=lambda s: -s.percentage)
    percentages = [s.percentage for s in released]
    def grade(p):
        return 'A' if p >= 90 else 'B' if p >= 75 else 'C' if p >= 60 else 'D' if p >= 40 else 'E'
    rows = [{'submission': s, 'grade': grade(s.percentage), 'rank': i + 1}
            for i, s in enumerate(released)]
    ctx = {'assessment': assessment, 'rows': rows,
           'average': round(sum(percentages) / len(percentages), 1) if percentages else 0,
           'highest': max(percentages) if percentages else 0,
           'lowest': min(percentages) if percentages else 0}
    return render(request, 'core/exam_report.html', ctx)


@student_only
def student_report(request):
    released = list(request.user.submissions.filter(
        status=Submission.Status.RELEASED).select_related(
        'assessment__subject__classroom').prefetch_related(
        'answers__question__topic', 'feedback_responses').order_by(
        'assessment__subject__classroom__name', 'assessment__subject__name',
        '-submitted_at'))
    for sub in released:
        levels = [a.final_level for a in sub.answers.all() if a.final_level]
        counts = {lv: levels.count(lv) for lv in ('understood', 'partial', 'not_understood')}
        overall = ('not_understood' if counts['not_understood'] > len(levels) / 2 else
                   'partial' if counts['partial'] or counts['not_understood'] else 'understood')
        labels = dict(Answer.Level.choices)
        parts = [f"{labels[lv]} {counts[lv]}/{len(levels)}" for lv in counts if counts[lv]]
        sub.level_overall = overall
        sub.level_label = labels.get(overall, '—')
        sub.level_summary = ' · '.join(parts) if parts else 'No level yet'
        sub.my_response = next(
            (r for r in sub.feedback_responses.all()
             if r.student_id == request.user.id), None)
    def grouped(items):
        groups = {}
        for sub in items:
            key = (sub.assessment.subject.classroom.name, sub.assessment.subject.name)
            groups.setdefault(key, []).append(sub)
        return [(k, v) for k, v in groups.items()]
    return render(request, 'core/student_report.html',
                  {'released': released,
                   'homework_groups': grouped([x for x in released if not x.assessment.is_exam]),
                   'exam_groups': grouped([x for x in released if x.assessment.is_exam]),
                   'topic_rows': analytics.student_topic_summary(request.user)})


@student_only
def feedback_response(request, pk):
    """Student replies to released feedback: reaction and/or comment.
    The feedback itself is written by the teacher; this is the student's
    response to it. A comment also becomes a doubt for the teacher."""
    submission = get_object_or_404(
        Submission, pk=pk, student=request.user,
        status=Submission.Status.RELEASED)
    if request.method == 'POST':
        reaction = request.POST.get('reaction', '')
        if reaction not in ('understood', 'not_understood', ''):
            reaction = ''
        comment = request.POST.get('comment', '').strip()
        FeedbackResponse.objects.update_or_create(
            submission=submission, student=request.user,
            defaults={'reaction': reaction, 'comment': comment})
        if comment:
            first_q = submission.answers.select_related('question__topic').first()
            Doubt.objects.create(
                student=request.user, subject=submission.assessment.subject,
                topic=first_q.question.topic if first_q else None,
                title=f'About feedback: {submission.assessment.title}'[:200],
                question=comment)
            messages.success(request, 'Sent to your teacher as a doubt. You can also chat directly from Messages.')
        else:
            messages.success(request, 'Your response is saved. Your teacher can see it.')
    return redirect('feedback_detail', pk=pk)


# ---------------------------------------------------------------- revision
def build_plan_activities(plan, subject):
    """(Re)build draft activities from weak topics. Caller clears old ones
    first when regenerating. Teacher edits/approves before students see it."""
    weak = [r for r in analytics.topic_stats(subject) if r['weak_students']]
    students = User.objects.filter(role=User.Role.STUDENT, classroom=subject.classroom)
    created = 0
    for i, row in enumerate(weak[:5]):
        for j, (kind, text) in enumerate([
                ('Recap', f'Re-teach core ideas of {row["topic"].name} with one worked example.'),
                ('Practice', f'Solve 5 practice questions on {row["topic"].name}.'),
                ('Mini quiz', f'10-minute follow-up quiz on {row["topic"].name}.')]):
            activity = RevisionActivity.objects.create(
                plan=plan, topic=row['topic'], order=i * 3 + j,
                title=f'{kind}: {row["topic"].name}', description=text)
            activity.target_students.set(students)
            created += 1
    return created


@login_required
def revision_list(request):
    if request.user.is_student:
        activities = RevisionActivity.objects.filter(
            target_students=request.user, plan__status=RevisionPlan.Status.APPROVED
        ).select_related('topic__subject__classroom', 'plan').distinct().order_by(
            'topic__subject__classroom__name', 'topic__subject__name',
            'topic__order', 'order')
        subjects = visible_subjects(request.user)
        if request.GET.get('subject'):
            activities = activities.filter(topic__subject_id=request.GET['subject'])
        if request.GET.get('q'):
            activities = activities.filter(Q(title__icontains=request.GET['q']) | Q(topic__name__icontains=request.GET['q']))
        done_ids = set(RevisionCompletion.objects.filter(
            student=request.user, done=True).values_list('activity_id', flat=True))
        groups, total, done_total = {}, 0, 0
        for act in activities:
            key = (act.topic.subject.classroom.name, act.topic.subject.name,
                   act.topic.name)
            groups.setdefault(key, []).append(act)
            total += 1
            done_total += 1 if act.id in done_ids else 0
        return render(request, 'core/revision_student.html',
                      {'activities': activities, 'done_ids': done_ids,
                       'groups': [(k, v) for k, v in groups.items()],
                       'total': total, 'done_total': done_total,
                       'progress': round(done_total / total * 100) if total else 0,
                       'subjects': subjects, 'selected_subject': request.GET.get('subject',''), 'q': request.GET.get('q','')})
    subjects = visible_subjects(request.user)
    plans = RevisionPlan.objects.filter(subject__in=subjects).select_related(
        'subject__classroom').prefetch_related('activities__topic')
    plans, org = apply_org_filters(request, plans, subjects)
    status = request.GET.get('status', '')
    if status:
        plans = plans.filter(status=status)
    if org['selected_topic']:
        plans = plans.filter(activities__topic_id=org['selected_topic']).distinct()
    q = request.GET.get('q', '').strip()
    if q:
        plans = plans.filter(Q(title__icontains=q) | Q(subject__name__icontains=q)).distinct()
    groups = {}
    for plan in plans.order_by('subject__classroom__name', 'subject__name', '-created_at'):
        key = (plan.subject.classroom.name, plan.subject.name)
        groups.setdefault(key, []).append(plan)
    return render(request, 'core/revision_list.html',
                  {'plans': plans, 'subjects': subjects, 'status': status,
                   'groups': [(k, v) for k, v in groups.items()], 'q': q, **org})


@teacher_only
def revision_generate(request):
    if request.method == 'POST':
        subject = get_object_or_404(Subject, pk=request.POST.get('subject'))
        check_teacher_owns(request.user, subject)
        plan = RevisionPlan.objects.create(
            title=f'Revision plan - {subject.name} {subject.classroom}',
            subject=subject, created_by=request.user)
        created = build_plan_activities(plan, subject)
        if created:
            messages.success(request, 'Draft revision plan generated from weak topics. Edit it, then approve when you are happy.')
        else:
            messages.info(request, 'No weak topics yet, so the draft plan is empty. Approve some reviews first.')
        return redirect('revision_detail', pk=plan.pk)
    return redirect('revision_list')


@login_required
def revision_detail(request, pk):
    plan = get_object_or_404(
        RevisionPlan.objects.select_related('subject__classroom'), pk=pk)
    if request.user.is_student:
        if plan.status != RevisionPlan.Status.APPROVED:
            raise PermissionDenied
    else:
        check_teacher_owns(request.user, plan.subject)
    if request.method == 'POST' and not request.user.is_student:
        action = request.POST.get('action', 'approve')
        if action == 'approve':
            plan.status = RevisionPlan.Status.APPROVED
            plan.save()
            messages.success(request, 'Revision plan approved and shared with students.')
        elif action == 'unapprove':
            plan.status = RevisionPlan.Status.DRAFT
            plan.save()
            messages.success(request, 'Plan moved back to draft. Students cannot see it now.')
        elif action == 'regenerate':
            plan.activities.all().delete()
            plan.status = RevisionPlan.Status.DRAFT
            plan.save()
            created = build_plan_activities(plan, plan.subject)
            messages.success(request, f'Draft regenerated with {created} activities from current weak topics.')
        elif action == 'delete_plan':
            plan.delete()
            messages.success(request, 'Revision plan deleted.')
            return redirect('revision_list')
        elif action == 'add_activity':
            topic = get_object_or_404(Topic, pk=request.POST.get('topic'),
                                      subject=plan.subject)
            title = request.POST.get('title', '').strip()
            if title:
                activity = RevisionActivity.objects.create(
                    plan=plan, topic=topic, title=title,
                    description=request.POST.get('description', '').strip(),
                    order=plan.activities.count())
                activity.target_students.set(User.objects.filter(
                    role=User.Role.STUDENT, classroom=plan.subject.classroom))
                messages.success(request, 'Activity added.')
        return redirect('revision_detail', pk=plan.pk)
    activities = plan.activities.select_related('topic__subject').order_by(
        'topic__order', 'order', 'id')
    groups = {}
    for act in activities:
        groups.setdefault(act.topic.name, []).append(act)
    done_map = {}
    if request.user.is_student:
        done_map = {c.activity_id: c.done for c in RevisionCompletion.objects.filter(
            student=request.user, activity__plan=plan)}
    return render(request, 'core/revision_detail.html',
                  {'plan': plan, 'groups': [(k, v) for k, v in groups.items()],
                   'topics': plan.subject.topics.all(), 'done_map': done_map})


@teacher_only
def revision_activity_edit(request, pk):
    activity = get_object_or_404(RevisionActivity, pk=pk)
    check_teacher_owns(request.user, activity.plan.subject)
    if request.method == 'POST':
        if request.POST.get('action') == 'delete':
            activity.delete()
            messages.success(request, 'Activity deleted.')
        else:
            title = request.POST.get('title', '').strip()
            if title:
                activity.title = title
                activity.description = request.POST.get('description', '').strip()
                topic_id = request.POST.get('topic')
                if topic_id:
                    activity.topic = get_object_or_404(
                        Topic, pk=topic_id, subject=activity.plan.subject)
                activity.save()
                messages.success(request, 'Activity updated.')
    return redirect('revision_detail', pk=activity.plan_id)


@student_only
def revision_toggle(request, pk):
    activity = get_object_or_404(RevisionActivity, pk=pk, target_students=request.user)
    if request.method == 'POST':
        completion, _ = RevisionCompletion.objects.get_or_create(
            activity=activity, student=request.user)
        completion.done = not completion.done
        completion.save()
    return redirect('revision_list')


# ---------------------------------------------------------------- resources/doubts
@login_required
def resources(request):
    subjects = visible_subjects(request.user)
    qs = Resource.objects.filter(subject__in=subjects).select_related(
        'subject__classroom', 'topic', 'created_by')
    qs, org = apply_org_filters(request, qs, subjects)
    if org['selected_topic']:
        qs = qs.filter(topic_id=org['selected_topic'])
    type_ = request.GET.get('type', '')
    if type_:
        qs = qs.filter(type=type_)
    q = request.GET.get('q', '').strip()
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(topic__name__icontains=q)
                       | Q(subject__name__icontains=q) | Q(description__icontains=q))
    form = None
    if not request.user.is_student:
        if request.method == 'POST':
            form = ResourceForm(request.POST, request.FILES, subjects=subjects)
            if form.is_valid():
                # Subject queryset is already limited to this teacher, so a
                # subject outside it fails validation with a visible error
                # instead of crashing or silently doing nothing.
                resource = form.save(commit=False)
                resource.created_by = request.user
                resource.save()
                messages.success(request, 'Resource added.')
                return redirect('resources')
            messages.error(request, 'Resource was not added. Check the highlighted fields below.')
        else:
            form = ResourceForm(subjects=subjects)
    ordered = list(qs.order_by('subject__classroom__name', 'subject__name',
                               'topic__order', '-created_at'))
    grouped = group_subject_lessons(ordered, lambda r: r.subject, lambda r: r.topic)
    recent_resources = sorted(ordered, key=lambda r: r.created_at, reverse=True)[:2]
    return render(request, 'core/resources.html',
                  {'resources': qs, 'grouped': grouped,
                   'recent_resources': recent_resources,
                   'form': form, 'q': q, 'type': type_,
                   'resource_types': Resource.Type.choices, **org})


@login_required
def doubts(request):
    if request.user.is_student:
        qs = Doubt.objects.filter(Q(student=request.user) | Q(is_faq=True))
        subjects = visible_subjects(request.user)
        initial = {}
        if request.GET.get('subject'):
            initial['subject'] = request.GET['subject']
        if request.GET.get('title'):
            initial['title'] = request.GET['title'][:200]
        form = DoubtForm(request.POST or None, subjects=subjects, initial=initial)
        if request.method == 'POST' and form.is_valid():
            doubt = form.save(commit=False)
            doubt.student = request.user
            doubt.save()
            messages.success(request, 'Doubt posted. Your teacher will reply here.')
            return redirect('doubts')
    else:
        qs = Doubt.objects.filter(subject__in=teacher_subjects(request.user))
        form = None
    subjects = visible_subjects(request.user)
    qs = qs.select_related('subject__classroom', 'topic', 'student', 'answered_by')
    qs, org = apply_org_filters(request, qs, subjects)
    if org['selected_topic']:
        qs = qs.filter(topic_id=org['selected_topic'])
    status = request.GET.get('status', '')
    if status == 'open':
        qs = qs.filter(answer='')
    elif status == 'answered':
        qs = qs.filter(answer__gt='')
    elif status == 'faq':
        qs = qs.filter(is_faq=True)
    q = request.GET.get('q', '')
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(question__icontains=q) | Q(answer__icontains=q) | Q(subject__name__icontains=q) | Q(topic__name__icontains=q))
    groups = {}
    for d in qs.order_by('subject__classroom__name', 'subject__name', 'topic__order', '-created_at'):
        key = (d.subject.classroom.name, d.subject.name, d.topic.name if d.topic else 'General')
        groups.setdefault(key, []).append(d)
    return render(request, 'core/doubts.html',
                  {'doubts': qs, 'groups': [(k, v) for k, v in groups.items()],
                   'form': form, 'q': q, 'status': status, **org})


@teacher_only
def doubt_reply(request, pk):
    doubt = get_object_or_404(Doubt, pk=pk)
    check_teacher_owns(request.user, doubt.subject)
    if request.method == 'POST':
        doubt.answer = request.POST.get('answer', '').strip()
        doubt.is_faq = bool(request.POST.get('is_faq'))
        doubt.answered_by = request.user
        doubt.save()
        messages.success(request, 'Reply saved.')
    return redirect('doubts')


@teacher_only
def students_page(request):
    classrooms = list(ClassRoom.objects.filter(
        subjects__in=teacher_subjects(request.user)).distinct().annotate(
        student_total=Count('students', filter=Q(students__role=User.Role.STUDENT),
                            distinct=True)).order_by('name'))
    students = User.objects.filter(role=User.Role.STUDENT, classroom__in=classrooms).select_related('classroom').annotate(
        submission_count=Count('submissions', filter=~Q(submissions__status=Submission.Status.DRAFT), distinct=True),
        last_submitted=Max('submissions__submitted_at'))
    q = request.GET.get('q', '').strip()
    # Class tabs: default first class (11-A), 'all' shows both classes
    classroom_id = request.GET.get('classroom')
    if classroom_id is None:
        classroom_id = str(classrooms[0].pk) if classrooms else 'all'
    if classroom_id and classroom_id != 'all':
        students = students.filter(classroom_id=classroom_id)
    if q:
        students = students.filter(Q(first_name__icontains=q) | Q(last_name__icontains=q) |
                                   Q(username__icontains=q) | Q(phone__icontains=q) | Q(email__icontains=q))
    rows = []
    for student in students.order_by('classroom__name', 'first_name', 'last_name'):
        weak = [r for r in analytics.student_topic_summary(student) if r['weak']]
        rows.append({'student': student, 'weak_topic': weak[0] if weak else None,
                     'status': 'Needs support' if weak else ('Active' if student.submission_count else 'No submissions yet')})
    return render(request, 'core/students.html',
                  {'rows': rows, 'students': students, 'q': q,
                   'classrooms': classrooms, 'selected_classroom': classroom_id,
                   'all_count': sum(c.student_total for c in classrooms),
                   'total_students': len(rows),
                   'needs_support': sum(1 for r in rows if r['status'] == 'Needs support')})


@teacher_only
def classes_page(request):
    subjects = list(teacher_subjects(request.user).select_related('classroom', 'teacher').prefetch_related('topics').annotate(
        topic_count=Count('topics', distinct=True),
        assessment_count=Count('assessments', distinct=True),
        student_count=Count('classroom__students', distinct=True)))
    for subject in subjects:
        stats = analytics.topic_stats(subject)
        subject.gap_count = sum(1 for r in stats if r['is_class_gap'])
        subject.weakest_topic = stats[0] if stats and stats[0]['weak_students'] else None
    return render(request, 'core/classes.html', {'subjects': subjects, 'classrooms': ClassRoom.objects.order_by('name')})


# ---------------------------------------------------------------- messages/chat
def chat_contacts(user):
    """Who this user may chat with, with the shared subject if any.
    Student -> teachers of subjects in their classroom.
    Teacher -> students in classrooms of subjects they teach.
    Admin -> everyone."""
    contacts = {}
    if user.is_admin:
        for other in User.objects.exclude(pk=user.pk).order_by('role', 'first_name'):
            contacts[other.id] = {'user': other, 'subject': None,
                                  'label': other.get_role_display()}
    elif user.is_student:
        for subject in Subject.objects.filter(
                classroom=user.classroom).select_related('teacher', 'classroom'):
            contacts[subject.teacher_id] = {
                'user': subject.teacher, 'subject': subject,
                'label': f'{subject.classroom} · {subject.name}'}
    else:
        for subject in teacher_subjects(user).select_related('classroom'):
            for student in User.objects.filter(
                    role=User.Role.STUDENT, classroom=subject.classroom):
                contacts.setdefault(student.id, {
                    'user': student, 'subject': subject,
                    'label': f'{subject.classroom} · {subject.name}'})
    return contacts


@login_required
def messages_inbox(request):
    contacts = chat_contacts(request.user)
    classroom_id = request.GET.get('classroom', '')
    subject_id = request.GET.get('subject', '')
    q = request.GET.get('q', '').strip().lower()
    rows = []
    for contact in contacts.values():
        other = contact['user']
        last = Message.objects.filter(
            Q(sender=request.user, recipient=other) |
            Q(sender=other, recipient=request.user)).order_by('-created_at').first()
        unread = Message.objects.filter(
            sender=other, recipient=request.user, read_at__isnull=True).count()
        subject = contact.get('subject')
        room = subject.classroom if subject else other.classroom
        if classroom_id and str(room.id if room else '') != classroom_id:
            continue
        if subject_id and str(subject.id if subject else '') != subject_id:
            continue
        if q and q not in other.display_name.lower() and q not in other.username.lower():
            continue
        rows.append({**contact, 'last': last, 'unread': unread,
                     'classroom': room})
    rows.sort(key=lambda r: (r['last'].created_at.timestamp() if r['last'] else 0),
              reverse=True)
    subjects = visible_subjects(request.user)
    return render(request, 'core/messages_inbox.html',
                  {'rows': rows, 'classrooms': class_tabs(subjects),
                   'subjects': subjects, 'selected_classroom': classroom_id,
                   'selected_subject': subject_id, 'q': request.GET.get('q', '')})


@login_required
def message_conversation(request, user_id):
    contacts = chat_contacts(request.user)
    if user_id not in contacts:
        raise PermissionDenied('You cannot chat with this person.')
    other = contacts[user_id]['user']
    subject = contacts[user_id]['subject']
    if request.method == 'POST':
        body = request.POST.get('body', '').strip()
        if body:
            Message.objects.create(sender=request.user, recipient=other,
                                   subject=subject, body=body[:2000])
        return redirect('message_conversation', user_id=user_id)
    Message.objects.filter(sender=other, recipient=request.user,
                           read_at__isnull=True).update(read_at=timezone.now())
    thread = Message.objects.filter(
        Q(sender=request.user, recipient=other) |
        Q(sender=other, recipient=request.user)).select_related('sender')
    return render(request, 'core/message_conversation.html',
                  {'other': other, 'subject': subject,
                   'label': contacts[user_id]['label'], 'thread': thread})


# ---------------------------------------------------------------- round 3
def grade_for(p):
    return 'A' if p >= 90 else 'B' if p >= 75 else 'C' if p >= 60 else 'D' if p >= 40 else 'E'


@login_required
def feedback_detail(request, pk):
    """One submission, one detailed page. Homework and exam have separate
    templates because homework has no marks and exams need marks analysis."""
    submission = get_object_or_404(
        Submission.objects.select_related('assessment__subject__classroom',
                                          'assessment__subject__teacher', 'student'),
        pk=pk, status=Submission.Status.RELEASED)
    user = request.user
    allowed = (user.is_admin or submission.student_id == user.id or
               (not user.is_student and submission.assessment.subject.teacher_id == user.id))
    if not allowed:
        raise PermissionDenied('You cannot open this feedback.')
    answers = list(submission.answers.select_related('question__topic').order_by('question__order', 'id'))
    # topic-wise analysis for this submission
    topic_map = {}
    for a in answers:
        row = topic_map.setdefault(a.question.topic, {'topic': a.question.topic, 'answers': 0,
            'weak': 0, 'marks': Decimal('0'), 'max_marks': Decimal('0')})
        row['answers'] += 1
        row['weak'] += 1 if a.final_level in analytics.WEAK_LEVELS else 0
        row['marks'] += a.final_marks or Decimal('0')
        row['max_marks'] += a.question.max_marks or Decimal('0')
    topic_rows = []
    for row in topic_map.values():
        row['strength'] = round((row['answers'] - row['weak']) / row['answers'] * 100) if row['answers'] else 0
        row['percent'] = round(float(row['marks']) / float(row['max_marks']) * 100, 1) if row['max_marks'] else 0
        topic_rows.append(row)
    rank = None
    if submission.assessment.is_exam:
        released = sorted(submission.assessment.submissions.filter(
            status=Submission.Status.RELEASED), key=lambda x: -x.percentage)
        for i, other in enumerate(released, 1):
            if other.id == submission.id:
                rank = i
    ctx = {'submission': submission, 'answers': answers, 'topic_rows': topic_rows,
           'weak_topics': [r for r in topic_rows if r['weak']],
           'grade': grade_for(submission.percentage), 'rank': rank,
           'my_response': submission.feedback_responses.filter(student=submission.student).first(),
           'teacher': submission.assessment.subject.teacher}
    template = 'core/feedback_exam_detail.html' if submission.assessment.is_exam else 'core/feedback_homework_detail.html'
    return render(request, template, ctx)


@teacher_only
def student_gap_detail(request, student_id):
    student = get_object_or_404(User, pk=student_id, role=User.Role.STUDENT)
    subjects = [s for s in teacher_subjects(request.user).select_related('classroom')
                if s.classroom_id == student.classroom_id]
    if not subjects and not request.user.is_admin:
        raise PermissionDenied('This student is not in your classes.')
    subject = next((x for x in subjects if str(x.pk) == request.GET.get('subject')), subjects[0] if subjects else None)
    topic_rows = [r for r in analytics.student_topic_summary(student)
                  if not subject or r['topic'].subject_id == subject.id]
    answers = analytics.released_answers(student=student)
    if subject:
        answers = answers.filter(question__topic__subject=subject)
    mistakes = {}
    for a in answers:
        if a.ai_mistake_category and not a.ai_mistake_category.lower().startswith('none'):
            mistakes[a.ai_mistake_category] = mistakes.get(a.ai_mistake_category, 0) + 1
    submissions = student.submissions.exclude(status=Submission.Status.DRAFT).select_related('assessment__subject')
    if subject:
        submissions = submissions.filter(assessment__subject=subject)
    weak = [r for r in topic_rows if r['weak']]
    suggestion = ('Start revision with ' + weak[0]['topic'].name + ': recap, 5 practice questions, then a mini quiz.'
                  if weak else 'No weak topics in released work yet. Keep giving regular practice.')
    return render(request, 'core/student_gap_detail.html',
                  {'student': student, 'subjects': subjects, 'subject': subject,
                   'topic_rows': topic_rows, 'weak_topics': weak,
                   'mistakes': sorted(mistakes.items(), key=lambda x: -x[1]),
                   'submissions': submissions.order_by('-submitted_at')[:12],
                   'suggestion': suggestion})


@teacher_only
def subject_create(request):
    """Teacher creates her own subject for a class; stored in DB and then
    available for homework, exams, resources, doubts and Class Pulse."""
    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        classroom = get_object_or_404(ClassRoom, pk=request.POST.get('classroom'))
        teacher = request.user
        if request.user.is_admin and request.POST.get('teacher'):
            teacher = get_object_or_404(User, pk=request.POST['teacher'], role=User.Role.TEACHER)
        if not name:
            messages.error(request, 'Subject name is required.')
        elif Subject.objects.filter(name__iexact=name, classroom=classroom).exists():
            messages.error(request, f'{name} already exists for {classroom}.')
        else:
            subject = Subject.objects.create(name=name, classroom=classroom, teacher=teacher)
            messages.success(request, f'Subject created: {subject}. Now add topics through homework questions or admin.')
    return redirect('classes')


@teacher_only
def student_profile(request, student_id):
    student = get_object_or_404(User.objects.select_related('classroom'), pk=student_id, role=User.Role.STUDENT)
    subjects = list(Subject.objects.filter(classroom=student.classroom)
                    .select_related('classroom', 'teacher').order_by('name'))
    my_subjects = [s for s in teacher_subjects(request.user)
                   if s.classroom_id == student.classroom_id]
    if not my_subjects and not request.user.is_admin:
        raise PermissionDenied('This student is not in your classes.')
    released = student.submissions.filter(status=Submission.Status.RELEASED).select_related('assessment__subject')
    exams = [x for x in released if x.assessment.is_exam]
    topic_rows = analytics.student_topic_summary(student)
    return render(request, 'core/student_profile.html',
                  {'student': student, 'subjects': subjects,
                   'submissions': student.submissions.exclude(status=Submission.Status.DRAFT).select_related('assessment__subject').order_by('-submitted_at')[:12],
                   'submission_count': student.submissions.exclude(status=Submission.Status.DRAFT).count(),
                   'released_count': released.count(),
                   'exam_average': round(sum(x.percentage for x in exams) / len(exams), 1) if exams else None,
                   'weak_topics': [r for r in topic_rows if r['weak']],
                   'topic_rows': topic_rows,
                   'revision_pending': RevisionActivity.objects.filter(
                       target_students=student, plan__status=RevisionPlan.Status.APPROVED).exclude(
                       completions__student=student, completions__done=True).count(),
                   'feedback_count': released.count()})


@login_required
def global_search(request):
    q = request.GET.get('q', '').strip()
    subjects = visible_subjects(request.user)
    assessments = resources_qs = students = []
    if q:
        assessments = Assessment.objects.filter(subject__in=subjects).filter(
            Q(title__icontains=q) | Q(subject__name__icontains=q) |
            Q(questions__topic__name__icontains=q)).distinct().select_related('subject__classroom')[:20]
        if request.user.is_student:
            assessments = assessments.filter(status=Assessment.Status.PUBLISHED)
        resources_qs = Resource.objects.filter(subject__in=subjects).filter(
            Q(title__icontains=q) | Q(subject__name__icontains=q) |
            Q(topic__name__icontains=q) | Q(description__icontains=q)).distinct().select_related('subject__classroom', 'topic')[:20]
        if not request.user.is_student:
            classrooms = ClassRoom.objects.filter(subjects__in=subjects).distinct()
            students = User.objects.filter(role=User.Role.STUDENT, classroom__in=classrooms).filter(
                Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(username__icontains=q)).select_related('classroom')[:20]
    return render(request, 'core/search_results.html',
                  {'q': q, 'assessments': assessments, 'resources': resources_qs, 'students': students})


@login_required
def profile(request):
    user = request.user
    if request.method == 'POST':
        user.first_name = request.POST.get('first_name', user.first_name).strip()
        user.last_name = request.POST.get('last_name', user.last_name).strip()
        user.email = request.POST.get('email', user.email).strip()
        user.phone = request.POST.get('phone', user.phone).strip()[:15]
        user.save(update_fields=['first_name', 'last_name', 'email', 'phone'])
        messages.success(request, 'Profile saved.')
        return redirect('profile')
    if user.is_student:
        subjects = Subject.objects.filter(classroom=user.classroom).select_related('classroom', 'teacher')
    else:
        subjects = teacher_subjects(user).select_related('classroom')
    return render(request, 'core/profile.html', {'subjects': subjects})


def healthz(request):
    """Deployment health check: GET /healthz/ -> {"status": "ok"}."""
    return JsonResponse({'status': 'ok', 'app': 'academix'})
