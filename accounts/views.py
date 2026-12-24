from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect


@login_required
def role_redirect(request):
    role = request.user.role
    if role == 'teacher':
        return redirect('teacher_dashboard')
    if role == 'student':
        return redirect('student_dashboard')
    return redirect('/admin/')