from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from . import models

@admin.register(models.User)
class AcademixUserAdmin(UserAdmin):
    list_display = ('username', 'first_name', 'last_name', 'role', 'classroom')
    list_filter = ('role', 'classroom')
    search_fields = ('username', 'first_name', 'last_name')
    ordering = ('role', 'first_name')
    fieldsets = UserAdmin.fieldsets + (('Academix', {'fields': ('role', 'classroom')}),)

for model in (models.ClassRoom, models.Subject, models.Topic, models.Assessment,
              models.Question, models.Submission, models.Answer, models.Resource,
              models.Doubt, models.RevisionPlan, models.RevisionActivity,
              models.RevisionCompletion):
    admin.site.register(model)
