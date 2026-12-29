from django.contrib.auth import views as auth_views
from django.urls import path
from . import views

urlpatterns = [
    path('login/', auth_views.LoginView.as_view(), name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('', views.dashboard, name='dashboard'),
    path('homework/', views.assessment_list, {'type_': 'homework'}, name='homework_list'),
    path('exams/', views.assessment_list, {'type_': 'exam'}, name='exam_list'),
    path('homework/create/', views.assessment_create, {'type_': 'homework'}, name='homework_create'),
    path('exams/create/', views.assessment_create, {'type_': 'exam'}, name='exam_create'),
    path('assessment/<int:pk>/', views.assessment_detail, name='assessment_detail'),
    path('assessment/<int:pk>/toggle-publish/', views.assessment_toggle_publish, name='assessment_toggle'),
    path('assessment/<int:pk>/attempt/', views.attempt, name='attempt'),
    path('tracker/', views.tracker, name='tracker'),
    path('submission/<int:pk>/evaluate/', views.evaluate, name='evaluate'),
    path('submission/<int:pk>/review/', views.review, name='review'),
    path('analytics/', views.analytics_page, name='analytics'),
    path('exam/<int:pk>/report/', views.exam_report, name='exam_report'),
    path('my-report/', views.student_report, name='student_report'),
    path('revision/', views.revision_list, name='revision_list'),
    path('revision/generate/', views.revision_generate, name='revision_generate'),
    path('revision/<int:pk>/', views.revision_detail, name='revision_detail'),
    path('revision/activity/<int:pk>/toggle/', views.revision_toggle, name='revision_toggle'),
    path('resources/', views.resources, name='resources'),
    path('doubts/', views.doubts, name='doubts'),
    path('doubts/<int:pk>/reply/', views.doubt_reply, name='doubt_reply'),
    path('students/', views.students_page, name='students'),
    path('classes/', views.classes_page, name='classes'),
    path('help/', views.help_page, name='help'),
]
