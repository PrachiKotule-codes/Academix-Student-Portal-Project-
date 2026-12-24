from django.http import FileResponse, Http404
from django.contrib import messages
from django.db import transaction
from django.db.models import Max
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from .forms import HomeworkForm, QuestionForm
from .models import Answer, Homework, Question, Submission

MAX_UPLOAD_MB = 5
def _own_homework(request, pk):
    return get_object_or_404(
        Homework.objects.select_related('subject', 'subject__classroom'),
        pk=pk, subject__teacher=request.user)


@role_required('teacher')
def teacher_dashboard(request):
    homeworks = (Homework.objects.filter(subject__teacher=request.user)
                 .select_related('subject', 'subject__classroom')
                 .order_by('-created_at'))
    return render(request, 'teacher/dashboard.html', {'homeworks': homeworks})


@role_required('student')
def student_dashboard(request):
    homeworks = list(Homework.objects.filter(is_published=True,
                                             subject__classroom__students=request.user)
                     .select_related('subject')
                     .order_by('due_date'))
    submissions = {s.homework_id: s for s in
                   Submission.objects.filter(student=request.user, homework__in=homeworks)}
    for hw in homeworks:
        hw.my_submission = submissions.get(hw.id)
    return render(request, 'student/dashboard.html', {'homeworks': homeworks})

@role_required('teacher')
def homework_create(request):
    form = HomeworkForm(request.POST or None, teacher=request.user)
    if request.method == 'POST' and form.is_valid():
        homework = form.save()
        messages.success(request, 'Homework created. Now add its questions.')
        return redirect('homework_detail', pk=homework.pk)
    return render(request, 'teacher/homework_form.html', {'form': form})


@role_required('teacher')
def homework_detail(request, pk):
    homework = _own_homework(request, pk)
    locked = homework.submissions.exists()  # no edits once students have submitted
    form = QuestionForm(request.POST or None, subject=homework.subject)

    if request.method == 'POST':
        if locked:
            messages.error(request, 'Students have already submitted. Questions can no longer be changed.')
            return redirect('homework_detail', pk=pk)
        if form.is_valid():
            question = form.save(commit=False)
            question.homework = homework
            last = homework.questions.aggregate(m=Max('order'))['m'] or 0
            question.order = last + 1
            question.save()
            messages.success(request, 'Question added.')
            return redirect('homework_detail', pk=pk)

    return render(request, 'teacher/homework_detail.html', {
        'homework': homework,
        'questions': homework.questions.select_related('topic'),
        'form': form,
        'locked': locked,
        'total_marks': sum(q.max_marks for q in homework.questions.all()),
    })


@role_required('teacher')
@require_POST
def question_delete(request, pk):
    question = get_object_or_404(Question, pk=pk, homework__subject__teacher=request.user)
    homework = question.homework
    if homework.submissions.exists():
        messages.error(request, 'Students have already submitted. Questions can no longer be changed.')
    else:
        question.delete()
        for number, q in enumerate(homework.questions.order_by('order'), start=1):
            if q.order != number:
                q.order = number
                q.save(update_fields=['order'])
        messages.success(request, 'Question deleted.')
    return redirect('homework_detail', pk=homework.pk)


@role_required('teacher')
@require_POST
def homework_toggle_publish(request, pk):
    homework = _own_homework(request, pk)
    if not homework.is_published and not homework.questions.exists():
        messages.error(request, 'Add at least one question before publishing.')
    else:
        homework.is_published = not homework.is_published
        homework.save(update_fields=['is_published'])
        state = 'published' if homework.is_published else 'moved back to draft'
        messages.success(request, f'Homework {state}.')
    return redirect('homework_detail', pk=pk)

def _student_homework(request, pk):
    return get_object_or_404(
        Homework.objects.select_related('subject', 'subject__classroom'),
        pk=pk, is_published=True, subject__classroom__students=request.user)


@role_required('student')
def homework_attempt(request, pk):
    homework = _student_homework(request, pk)
    questions = list(homework.questions.select_related('topic'))
    submission = Submission.objects.filter(homework=homework, student=request.user).first()
    locked = submission is not None and submission.status != 'draft'

    saved = {}
    if submission:
        saved = {a.question_id: a.text for a in submission.answers.all()}
    answers = dict(saved)

    if request.method == 'POST':
        if locked:
            messages.error(request, 'You have already submitted this homework.')
            return redirect('homework_attempt', pk=pk)

        answers = {q.id: request.POST.get(f'answer_{q.id}', '').strip() for q in questions}
        upload = request.FILES.get('file')
        final = request.POST.get('action') == 'submit'
        errors = []

        if upload:
            if not upload.name.lower().endswith('.pdf'):
                errors.append('Only PDF files are accepted.')
            elif upload.size > MAX_UPLOAD_MB * 1024 * 1024:
                errors.append(f'The file must be smaller than {MAX_UPLOAD_MB} MB.')
        has_file = bool(upload) or bool(submission and submission.file)
        if final and not any(answers.values()) and not has_file:
            errors.append('Write at least one answer or upload a PDF before submitting.')

        if errors:
            for error in errors:
                messages.error(request, error)
        else:
            with transaction.atomic():
                submission, _ = Submission.objects.get_or_create(
                    homework=homework, student=request.user)
                for q in questions:
                    Answer.objects.update_or_create(
                        submission=submission, question=q,
                        defaults={'text': answers[q.id]})
                if upload:
                    submission.file = upload
                if final:
                    submission.status = 'submitted'
                    submission.submitted_at = timezone.now()
                submission.save()
            if final:
                messages.success(request, 'Homework submitted.')
            else:
                messages.success(request, 'Draft saved.')
            return redirect('homework_attempt', pk=pk)

    return render(request, 'student/homework_attempt.html', {
        'homework': homework,
        'rows': [{'question': q, 'text': answers.get(q.id, '')} for q in questions],
        'submission': submission,
        'locked': locked,
        'is_late': timezone.now() > homework.due_date,
    })

@role_required('teacher')
def homework_submissions(request, pk):
    homework = _own_homework(request, pk)
    students = homework.subject.classroom.students.order_by('username')
    submissions = {s.student_id: s for s in homework.submissions.all()}
    overdue = timezone.now() > homework.due_date

    labels = {
        'on_time': 'Submitted',
        'late': 'Submitted late',
        'draft': 'Missing (draft only)' if overdue else 'Draft saved',
        'not_started': 'Missing' if overdue else 'Not started',
    }
    rows = []
    counts = {'on_time': 0, 'late': 0, 'draft': 0, 'not_started': 0}
    for student in students:
        sub = submissions.get(student.id)
        if sub and sub.status != 'draft':
            late = sub.submitted_at and sub.submitted_at > homework.due_date
            state = 'late' if late else 'on_time'
        elif sub:
            state = 'draft'
        else:
            state = 'not_started'
        counts[state] += 1
        rows.append({'student': student, 'submission': sub,
                     'state': state, 'label': labels[state]})

    return render(request, 'teacher/homework_submissions.html', {
        'homework': homework,
        'rows': rows,
        'counts': counts,
        'total': len(rows),
        'submitted_total': counts['on_time'] + counts['late'],
        'overdue': overdue,
    })


@role_required('teacher')
def submission_detail(request, pk):
    submission = get_object_or_404(
        Submission.objects.select_related('student', 'homework', 'homework__subject'),
        pk=pk, homework__subject__teacher=request.user)
    if submission.status == 'draft':
        messages.error(request, 'This student has only saved a draft, so it is not available yet.')
        return redirect('homework_submissions', pk=submission.homework_id)
    answers = (submission.answers.select_related('question', 'question__topic')
               .order_by('question__order'))
    return render(request, 'teacher/submission_detail.html', {
        'submission': submission, 'homework': submission.homework, 'answers': answers})


@role_required('teacher')
def submission_file(request, pk):
    submission = get_object_or_404(Submission, pk=pk, homework__subject__teacher=request.user)
    if not submission.file or submission.status == 'draft':
        raise Http404
    return FileResponse(submission.file.open('rb'), content_type='application/pdf')