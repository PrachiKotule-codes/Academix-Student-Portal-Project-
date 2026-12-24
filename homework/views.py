from django.contrib import messages
from django.db.models import Max
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from .forms import HomeworkForm, QuestionForm
from .models import Homework, Question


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
    homeworks = (Homework.objects.filter(is_published=True,
                                         subject__classroom__students=request.user)
                 .select_related('subject')
                 .order_by('due_date'))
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