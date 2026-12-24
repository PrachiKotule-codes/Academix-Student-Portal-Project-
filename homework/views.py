from django.shortcuts import render

from accounts.decorators import role_required
from .models import Homework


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