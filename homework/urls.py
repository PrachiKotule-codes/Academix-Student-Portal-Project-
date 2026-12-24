from django.urls import path

from . import views

urlpatterns = [
    path('teacher/', views.teacher_dashboard, name='teacher_dashboard'),
    path('student/', views.student_dashboard, name='student_dashboard'),
    path('teacher/homework/new/', views.homework_create, name='homework_create'),
    path('teacher/homework/<int:pk>/', views.homework_detail, name='homework_detail'),
    path('teacher/homework/<int:pk>/publish/', views.homework_toggle_publish, name='homework_toggle_publish'),
    path('teacher/question/<int:pk>/delete/', views.question_delete, name='question_delete'),
    path('student/homework/<int:pk>/', views.homework_attempt, name='homework_attempt'),
    path('teacher/homework/<int:pk>/submissions/', views.homework_submissions, name='homework_submissions'),
    path('teacher/submission/<int:pk>/', views.submission_detail, name='submission_detail'),
    path('teacher/submission/<int:pk>/file/', views.submission_file, name='submission_file'),
]