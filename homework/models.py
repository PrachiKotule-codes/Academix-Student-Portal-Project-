from django.conf import settings
from django.db import models


class ClassRoom(models.Model):
    name = models.CharField(max_length=60)  # e.g. FY MCA - Division B
    students = models.ManyToManyField(
        settings.AUTH_USER_MODEL, related_name='classrooms', blank=True,
        limit_choices_to={'role': 'student'},
    )

    def __str__(self):
        return self.name


class Subject(models.Model):
    name = models.CharField(max_length=80)
    classroom = models.ForeignKey(ClassRoom, on_delete=models.CASCADE, related_name='subjects')
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='subjects',
        limit_choices_to={'role': 'teacher'},
    )

    def __str__(self):
        return f"{self.name} ({self.classroom})"


class Topic(models.Model):
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='topics')
    name = models.CharField(max_length=100)

    def __str__(self):
        return f"{self.name} - {self.subject.name}"


class Homework(models.Model):
    title = models.CharField(max_length=150)
    instructions = models.TextField(blank=True)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='homeworks')
    due_date = models.DateTimeField()
    is_published = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title


class Question(models.Model):
    homework = models.ForeignKey(Homework, on_delete=models.CASCADE, related_name='questions')
    order = models.PositiveIntegerField(default=1)
    text = models.TextField()
    max_marks = models.PositiveIntegerField(default=5)
    topic = models.ForeignKey(Topic, on_delete=models.PROTECT, related_name='questions')
    model_answer = models.TextField(blank=True)
    expected_concepts = models.TextField(
        blank=True, help_text="Comma-separated, e.g. uniqueness, NOT NULL, identifies a row")

    class Meta:
        ordering = ['order']

    def concept_list(self):
        return [c.strip() for c in self.expected_concepts.split(',') if c.strip()]

    def __str__(self):
        return f"Q{self.order}: {self.text[:50]}"


class Submission(models.Model):
    STATUS_CHOICES = [
        ('draft', 'Draft'),
        ('submitted', 'Submitted'),
        ('evaluated', 'Evaluated'),
        ('released', 'Released'),
    ]
    homework = models.ForeignKey(Homework, on_delete=models.CASCADE, related_name='submissions')
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='submissions')
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default='draft')
    file = models.FileField(upload_to='submissions/', blank=True, null=True)
    submitted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ('homework', 'student')

    def __str__(self):
        return f"{self.student.username} - {self.homework.title}"


class Answer(models.Model):
    LEVEL_CHOICES = [
        ('understood', 'Understood'),
        ('partial', 'Partial'),
        ('not_understood', 'Not Understood'),
    ]
    submission = models.ForeignKey(Submission, on_delete=models.CASCADE, related_name='answers')
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name='answers')
    text = models.TextField(blank=True)

    # AI suggestion (never final)
    ai_level = models.CharField(max_length=15, choices=LEVEL_CHOICES, blank=True)
    ai_concepts_covered = models.JSONField(default=list, blank=True)
    ai_concepts_missing = models.JSONField(default=list, blank=True)
    ai_mistake_category = models.CharField(max_length=120, blank=True)
    ai_feedback = models.TextField(blank=True)
    ai_confidence = models.CharField(max_length=10, blank=True)

    # Teacher-approved result (this drives analytics)
    final_level = models.CharField(max_length=15, choices=LEVEL_CHOICES, blank=True)
    final_feedback = models.TextField(blank=True)
    is_approved = models.BooleanField(default=False)

    class Meta:
        unique_together = ('submission', 'question')

    def __str__(self):
        return f"{self.submission.student.username} - {self.question}"