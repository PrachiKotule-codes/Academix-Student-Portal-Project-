from decimal import Decimal, InvalidOperation
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from . import ai_service, analytics
from .forms import AssessmentForm, DoubtForm, QuestionFormSet, ResourceForm
from .models import (Answer, Assessment, ClassRoom, Doubt, Resource,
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


# ---------------------------------------------------------------- dashboards
@login_required
def dashboard(request):
    if request.user.is_student:
        return student_dashboard(request)
    return teacher_dashboard(request)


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
        'weak_topics': weak_topics[:5],
        'mistakes': mistakes[:5],
        'recent': assessments[:6],
        'open_doubts': Doubt.objects.filter(subject__in=subjects, answer='').count(),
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
        'deadlines': sorted(deadlines, key=lambda d: d['assessment'].due_date or timezone.now())[:5],
        'latest_feedback': released.order_by('-submitted_at')[:3],
        'exam_results': exam_results[:5],
        'weak_topics': [r for r in topic_rows if r['weak']][:4],
        'strong_topics': [r for r in reversed(topic_rows) if not r['weak']][:4],
        'resources': Resource.objects.filter(subject__classroom=me.classroom)[:4],
        'my_doubts': me.doubts.all()[:4],
    }
    return render(request, 'core/dashboard_student.html', ctx)


# ---------------------------------------------------------------- assessments
@login_required
def assessment_list(request, type_):
    if type_ not in ('homework', 'exam'):
        raise PermissionDenied
    qs = Assessment.objects.filter(type=type_)
    if request.user.is_teacher or request.user.role == User.Role.ADMIN:
        qs = qs.filter(subject__in=teacher_subjects(request.user))
    elif request.user.is_student:
        qs = qs.filter(status=Assessment.Status.PUBLISHED,
                       subject__classroom=request.user.classroom)
    q = request.GET.get('q', '')
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(subject__name__icontains=q))
    my_status = {}
    if request.user.is_student:
        my_status = {s.assessment_id: s for s in request.user.submissions.all()}
    return render(request, 'core/assessment_list.html',
                  {'assessments': qs, 'type': type_, 'q': q, 'my_status': my_status})


@teacher_only
def assessment_create(request, type_):
    if type_ not in ('homework', 'exam'):
        raise PermissionDenied
    if request.method == 'POST':
        form = AssessmentForm(request.POST)
        formset = QuestionFormSet(request.POST)
        if form.is_valid() and formset.is_valid():
            filled = [d for d in formset.cleaned_data
                      if d and not d.get('DELETE') and d.get('text')]
            if type_ == 'exam' and any((d.get('max_marks') or 0) <= 0 for d in filled):
                messages.error(request, 'Every exam question needs max marks above 0.')
                topics = Topic.objects.filter(subject__in=teacher_subjects(request.user))
                return render(request, 'core/assessment_form.html',
                              {'form': form, 'formset': formset, 'type': type_, 'topics': topics})
            check_teacher_owns(request.user, form.cleaned_data['subject'])
            assessment = form.save(commit=False)
            assessment.type = type_
            assessment.created_by = request.user
            if type_ == 'homework':
                assessment.duration_minutes = None
            assessment.save()
            formset.instance = assessment
            questions = formset.save(commit=False)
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
        form = AssessmentForm()
        form.fields['subject'].queryset = teacher_subjects(request.user)
        formset = QuestionFormSet()
    topics = Topic.objects.filter(subject__in=teacher_subjects(request.user))
    return render(request, 'core/assessment_form.html',
                  {'form': form, 'formset': formset, 'type': type_, 'topics': topics})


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
    qs = Submission.objects.filter(
        assessment__subject__in=teacher_subjects(request.user)).select_related(
        'student', 'assessment__subject')
    status, q = request.GET.get('status', ''), request.GET.get('q', '')
    if status:
        qs = qs.filter(status=status)
    if q:
        qs = qs.filter(Q(student__first_name__icontains=q) | Q(student__username__icontains=q)
                       | Q(assessment__title__icontains=q))
    return render(request, 'core/tracker.html',
                  {'submissions': qs.order_by('-submitted_at'), 'status': status, 'q': q,
                   'statuses': Submission.Status.choices})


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
@teacher_only
def analytics_page(request):
    subjects = teacher_subjects(request.user)
    subject = subjects.filter(pk=request.GET.get('subject')).first() or subjects.first()
    ctx = {'subjects': subjects, 'subject': subject}
    if subject:
        stats = analytics.topic_stats(subject)
        topics, rows = analytics.heatmap(subject)
        ctx.update({'stats': stats, 'mistakes': analytics.common_mistakes(subject),
                    'heatmap_topics': topics, 'heatmap_rows': rows,
                    'chart_labels': [r['topic'].name for r in stats],
                    'chart_values': [r['weak_percent'] for r in stats]})
    return render(request, 'core/analytics.html', ctx)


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
    released = request.user.submissions.filter(
        status=Submission.Status.RELEASED).select_related('assessment__subject')
    return render(request, 'core/student_report.html',
                  {'released': released,
                   'topic_rows': analytics.student_topic_summary(request.user)})


# ---------------------------------------------------------------- revision
@login_required
def revision_list(request):
    if request.user.is_student:
        activities = RevisionActivity.objects.filter(
            target_students=request.user, plan__status=RevisionPlan.Status.APPROVED)
        done_ids = set(RevisionCompletion.objects.filter(
            student=request.user, done=True).values_list('activity_id', flat=True))
        return render(request, 'core/revision_student.html',
                      {'activities': activities, 'done_ids': done_ids})
    plans = RevisionPlan.objects.filter(subject__in=teacher_subjects(request.user))
    return render(request, 'core/revision_list.html',
                  {'plans': plans, 'subjects': teacher_subjects(request.user)})


@teacher_only
def revision_generate(request):
    if request.method == 'POST':
        subject = get_object_or_404(Subject, pk=request.POST.get('subject'))
        check_teacher_owns(request.user, subject)
        plan = RevisionPlan.objects.create(
            title=f'Revision plan - {subject.name} {subject.classroom}',
            subject=subject, created_by=request.user)
        weak = [r for r in analytics.topic_stats(subject) if r['weak_students']]
        students = User.objects.filter(role=User.Role.STUDENT, classroom=subject.classroom)
        for i, row in enumerate(weak[:5]):
            for j, (kind, text) in enumerate([
                    ('Recap', f'Re-teach core ideas of {row["topic"].name} with one worked example.'),
                    ('Practice', f'Solve 5 practice questions on {row["topic"].name}.'),
                    ('Mini quiz', f'10-minute follow-up quiz on {row["topic"].name}.')]):
                activity = RevisionActivity.objects.create(
                    plan=plan, topic=row['topic'], order=i * 3 + j,
                    title=f'{kind}: {row["topic"].name}', description=text)
                activity.target_students.set(students)
        messages.success(request, 'Draft revision plan generated from weak topics.')
        return redirect('revision_detail', pk=plan.pk)
    return redirect('revision_list')


@login_required
def revision_detail(request, pk):
    plan = get_object_or_404(RevisionPlan, pk=pk)
    if not request.user.is_student:
        check_teacher_owns(request.user, plan.subject)
    if request.method == 'POST' and not request.user.is_student:
        plan.status = RevisionPlan.Status.APPROVED
        plan.save()
        messages.success(request, 'Revision plan approved and shared with students.')
    return render(request, 'core/revision_detail.html', {'plan': plan})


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
    qs = Resource.objects.select_related('subject', 'topic')
    if request.user.is_student:
        qs = qs.filter(subject__classroom=request.user.classroom)
    q = request.GET.get('q', '')
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(topic__name__icontains=q)
                       | Q(subject__name__icontains=q))
    form = ResourceForm(request.POST or None, request.FILES or None) \
        if not request.user.is_student else None
    if form and request.method == 'POST' and form.is_valid():
        check_teacher_owns(request.user, form.cleaned_data['subject'])
        resource = form.save(commit=False)
        resource.created_by = request.user
        resource.save()
        messages.success(request, 'Resource added.')
        return redirect('resources')
    return render(request, 'core/resources.html', {'resources': qs, 'form': form, 'q': q})


@login_required
def doubts(request):
    if request.user.is_student:
        qs = Doubt.objects.filter(Q(student=request.user) | Q(is_faq=True))
        form = DoubtForm(request.POST or None)
        if request.method == 'POST' and form.is_valid():
            doubt = form.save(commit=False)
            doubt.student = request.user
            doubt.save()
            messages.success(request, 'Doubt posted. Your teacher will reply here.')
            return redirect('doubts')
    else:
        qs = Doubt.objects.filter(subject__in=teacher_subjects(request.user))
        form = None
    q = request.GET.get('q', '')
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(question__icontains=q) | Q(answer__icontains=q))
    return render(request, 'core/doubts.html', {'doubts': qs, 'form': form, 'q': q})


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
    classrooms = ClassRoom.objects.filter(subjects__in=teacher_subjects(request.user)).distinct()
    students = User.objects.filter(role=User.Role.STUDENT, classroom__in=classrooms)
    q = request.GET.get('q', '')
    if q:
        students = students.filter(Q(first_name__icontains=q) | Q(username__icontains=q))
    return render(request, 'core/students.html', {'students': students, 'q': q})


@teacher_only
def classes_page(request):
    subjects = teacher_subjects(request.user).annotate(
        topic_count=Count('topics', distinct=True),
        assessment_count=Count('assessments', distinct=True))
    return render(request, 'core/classes.html', {'subjects': subjects})


@login_required
def help_page(request):
    return render(request, 'core/help.html')
