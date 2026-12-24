from django.contrib import admin
from .models import ClassRoom, Subject, Topic, Homework, Question, Submission, Answer

for model in (ClassRoom, Subject, Topic, Homework, Question, Submission, Answer):
    admin.site.register(model)