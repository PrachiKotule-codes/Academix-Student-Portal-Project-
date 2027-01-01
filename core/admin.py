"""Django admin organised so the school admin can understand the database:
every table has search, filters and readable columns. See DATABASE_OVERVIEW.md."""
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from . import models

admin.site.site_header = 'Academix School Admin'
admin.site.site_title = 'Academix Admin'
admin.site.index_title = 'Classes, subjects, homework, exams and results'


@admin.register(models.User)
class AcademixUserAdmin(UserAdmin):
    list_display = ('username', 'first_name', 'last_name', 'role', 'classroom', 'phone', 'is_active')
    list_filter = ('role', 'classroom', 'is_active')
    search_fields = ('username', 'first_name', 'last_name', 'phone', 'email')
    ordering = ('role', 'first_name')
    fieldsets = UserAdmin.fieldsets + (('Academix', {'fields': ('role', 'classroom', 'phone')}),)


def register(model, list_display, list_filter=(), search_fields=(), autocomplete=()):
    cls = type(f'{model.__name__}Admin', (admin.ModelAdmin,), {
        'list_display': list_display, 'list_filter': list_filter,
        'search_fields': search_fields, 'autocomplete_fields': autocomplete})
    admin.site.register(model, cls)


register(models.ClassRoom, ('name', 'standard'), search_fields=('name', 'standard'))
register(models.Subject, ('name', 'classroom', 'teacher'),
         ('classroom', 'teacher'), ('name', 'classroom__name'), ('classroom', 'teacher'))
register(models.Topic, ('name', 'subject', 'order'),
         ('subject__classroom', 'subject'), ('name', 'subject__name'), ('subject',))
register(models.Assessment, ('title', 'type', 'subject', 'status', 'due_date'),
         ('type', 'status', 'subject__classroom', 'subject'), ('title', 'subject__name'),
         ('subject', 'created_by'))
register(models.Question, ('text', 'assessment', 'topic', 'max_marks'),
         ('assessment__type', 'topic__subject'), ('text', 'expected_concepts'),
         ('assessment', 'topic'))
register(models.Submission, ('student', 'assessment', 'status', 'submitted_at', 'is_late'),
         ('status', 'assessment__type', 'assessment__subject__classroom'),
         ('student__username', 'assessment__title'), ('assessment', 'student'))
register(models.Answer, ('submission', 'question', 'ai_level', 'final_level',
                         'ai_suggested_marks', 'final_marks'),
         ('final_level', 'ai_level'), ('text', 'ai_mistake_category'),
         ('submission', 'question'))
register(models.Resource, ('title', 'type', 'subject', 'topic', 'created_at'),
         ('type', 'subject__classroom', 'subject'), ('title', 'description'),
         ('subject', 'topic', 'created_by'))
register(models.Doubt, ('title', 'student', 'subject', 'topic', 'is_faq', 'created_at'),
         ('is_faq', 'subject__classroom', 'subject'), ('title', 'question', 'answer'),
         ('student', 'subject', 'topic', 'answered_by'))
register(models.RevisionPlan, ('title', 'subject', 'status', 'created_at'),
         ('status', 'subject__classroom'), ('title',), ('subject', 'created_by'))
register(models.RevisionActivity, ('title', 'plan', 'topic', 'order'),
         ('plan__subject__classroom',), ('title', 'description'), ('plan', 'topic'))
register(models.RevisionCompletion, ('activity', 'student', 'done', 'updated_at'),
         ('done',), ('student__username', 'activity__title'))
register(models.Message, ('sender', 'recipient', 'subject', 'created_at', 'read_at'),
         ('subject',), ('body', 'sender__username', 'recipient__username'))
register(models.FeedbackResponse, ('student', 'submission', 'reaction', 'updated_at'),
         ('reaction',), ('comment', 'student__username'))


@admin.register(models.PasswordResetOTP)
class PasswordResetOTPAdmin(admin.ModelAdmin):
    """Admin can read the OTP here when SMS is not configured and tell the
    student/teacher after verifying identity in person."""
    list_display = ('user', 'admin_code', 'phone', 'delivery_status',
                    'attempts', 'created_at', 'expires_at', 'used_at')
    list_filter = ('delivery_status',)
    search_fields = ('user__username', 'phone')
    readonly_fields = ('user', 'code_hash', 'admin_code', 'phone',
                       'delivery_status', 'attempts', 'created_at',
                       'expires_at', 'used_at')
    ordering = ('-created_at',)
