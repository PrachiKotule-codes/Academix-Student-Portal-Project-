from django.contrib import admin

from .models import (
    Classroom,
    Subject,
    Topic,
    TeachingAssignment
)

admin.site.register([
    Classroom,
    Subject,
    Topic,
    TeachingAssignment
])