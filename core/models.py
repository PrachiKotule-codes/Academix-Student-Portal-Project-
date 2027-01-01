from decimal import Decimal
from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone
from django.db.models import Sum


class ClassRoom(models.Model):
    name = models.CharField(max_length=30, unique=True)  # e.g. 11-A
    standard = models.CharField(max_length=10)           # 11 / 12
    def __str__(self): return self.name


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = 'admin', 'Admin'
        TEACHER = 'teacher', 'Teacher'
        STUDENT = 'student', 'Student'
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.STUDENT)
    phone = models.CharField(max_length=15, blank=True,
                             help_text='Registered mobile number for password reset')
    classroom = models.ForeignKey(ClassRoom, null=True, blank=True,
                                  on_delete=models.SET_NULL, related_name='students')
    @property
    def is_admin(self): return self.role == self.Role.ADMIN or self.is_superuser
    @property
    def is_teacher(self): return self.role == self.Role.TEACHER
    @property
    def is_student(self): return self.role == self.Role.STUDENT
    @property
    def display_name(self): return self.get_full_name() or self.username


class Subject(models.Model):
    name = models.CharField(max_length=80)
    classroom = models.ForeignKey(ClassRoom, on_delete=models.CASCADE, related_name='subjects')
    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='subjects')
    class Meta: unique_together = ('name', 'classroom')
    def __str__(self): return f'{self.name} ({self.classroom})'


class Topic(models.Model):
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='topics')
    name = models.CharField(max_length=120)
    order = models.PositiveIntegerField(default=0)
    class Meta: ordering = ['order', 'name']
    def __str__(self): return f'{self.name} - {self.subject.name}'


class Assessment(models.Model):
    class Type(models.TextChoices):
        HOMEWORK = 'homework', 'Homework'   # NO marks: review + analysis only
        EXAM = 'exam', 'Exam'               # marks + reports + analysis
    class Status(models.TextChoices):
        DRAFT = 'draft', 'Draft'
        PUBLISHED = 'published', 'Published'
    type = models.CharField(max_length=10, choices=Type.choices)
    title = models.CharField(max_length=200)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='assessments')
    instructions = models.TextField(blank=True)
    due_date = models.DateTimeField(null=True, blank=True)
    duration_minutes = models.PositiveIntegerField(null=True, blank=True,
                                                   help_text='Exams only')
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta: ordering = ['-created_at']
    @property
    def is_exam(self): return self.type == self.Type.EXAM
    @property
    def total_marks(self):
        if not self.is_exam:
            return Decimal('0')
        return self.questions.aggregate(s=Sum('max_marks'))['s'] or Decimal('0')
    def __str__(self): return f'{self.get_type_display()}: {self.title}'


class Question(models.Model):
    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name='questions')
    topic = models.ForeignKey(Topic, on_delete=models.PROTECT, related_name='questions')
    text = models.TextField()
    model_answer = models.TextField()
    expected_concepts = models.CharField(max_length=500,
                                         help_text='Comma-separated, e.g. mass, weight, gravity')
    max_marks = models.DecimalField(max_digits=5, decimal_places=1, default=0,
                                    help_text='Exams only; ignored for homework')
    order = models.PositiveIntegerField(default=0)
    class Meta: ordering = ['order', 'id']
    @property
    def concepts_list(self):
        return [c.strip() for c in self.expected_concepts.split(',') if c.strip()]
    def __str__(self): return self.text[:60]


class Submission(models.Model):
    class Status(models.TextChoices):
        DRAFT = 'draft', 'Draft'
        SUBMITTED = 'submitted', 'Submitted'
        EVALUATED = 'evaluated', 'Evaluated (AI suggestion ready)'
        RELEASED = 'released', 'Released to student'
    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name='submissions')
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='submissions')
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    submitted_at = models.DateTimeField(null=True, blank=True)
    is_late = models.BooleanField(default=False)
    pdf = models.FileField(upload_to='submissions/', null=True, blank=True)
    extracted_text = models.TextField(blank=True)
    class Meta: unique_together = ('assessment', 'student')
    @property
    def total_final_marks(self):
        return sum((a.final_marks or Decimal('0')) for a in self.answers.all())
    @property
    def percentage(self):
        total = self.assessment.total_marks
        return round(float(self.total_final_marks) / float(total) * 100, 1) if total else 0
    def __str__(self): return f'{self.student} - {self.assessment.title}'


class Answer(models.Model):
    class Level(models.TextChoices):
        UNDERSTOOD = 'understood', 'Understood'
        PARTIAL = 'partial', 'Partial'
        NOT = 'not_understood', 'Not Understood'
    submission = models.ForeignKey(Submission, on_delete=models.CASCADE, related_name='answers')
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name='answers')
    text = models.TextField(blank=True)
    # AI suggestion (never shown to student directly)
    ai_concepts_covered = models.TextField(blank=True)
    ai_concepts_missing = models.TextField(blank=True)
    ai_mistake_category = models.CharField(max_length=120, blank=True)
    ai_feedback = models.TextField(blank=True)
    ai_level = models.CharField(max_length=20, choices=Level.choices, blank=True)
    ai_confidence = models.FloatField(null=True, blank=True)
    ai_suggested_marks = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    # Teacher-approved final (this is what the student sees)
    final_feedback = models.TextField(blank=True)
    final_level = models.CharField(max_length=20, choices=Level.choices, blank=True)
    final_marks = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    class Meta: unique_together = ('submission', 'question')


class Resource(models.Model):
    class Type(models.TextChoices):
        NOTES = 'notes', 'Notes'; SUMMARY = 'summary', 'Summary'
        WORKSHEET = 'worksheet', 'Worksheet'; PRACTICE = 'practice', 'Practice Questions'
        LINK = 'link', 'Link'
    title = models.CharField(max_length=200)
    type = models.CharField(max_length=20, choices=Type.choices, default=Type.NOTES)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='resources')
    topic = models.ForeignKey(Topic, null=True, blank=True, on_delete=models.SET_NULL)
    description = models.TextField(blank=True)
    link = models.URLField(blank=True)
    file = models.FileField(upload_to='resources/', null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta: ordering = ['-created_at']
    def __str__(self): return self.title


class Doubt(models.Model):
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='doubts')
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='doubts')
    topic = models.ForeignKey(Topic, null=True, blank=True, on_delete=models.SET_NULL)
    title = models.CharField(max_length=200)
    question = models.TextField()
    answer = models.TextField(blank=True)
    answered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name='answered_doubts')
    is_faq = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta: ordering = ['-created_at']
    def __str__(self): return self.title


class RevisionPlan(models.Model):
    class Status(models.TextChoices):
        DRAFT = 'draft', 'Draft'; APPROVED = 'approved', 'Approved'
    title = models.CharField(max_length=200)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='revision_plans')
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta: ordering = ['-created_at']
    def __str__(self): return self.title


class RevisionActivity(models.Model):
    plan = models.ForeignKey(RevisionPlan, on_delete=models.CASCADE, related_name='activities')
    topic = models.ForeignKey(Topic, on_delete=models.CASCADE)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    target_students = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True,
                                             related_name='revision_activities')
    order = models.PositiveIntegerField(default=0)
    class Meta: ordering = ['order', 'id']


class RevisionCompletion(models.Model):
    activity = models.ForeignKey(RevisionActivity, on_delete=models.CASCADE, related_name='completions')
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    done = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta: unique_together = ('activity', 'student')


class Message(models.Model):
    """Direct teacher-student chat message (page-refresh based, no sockets)."""
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                               related_name='sent_messages')
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                  related_name='received_messages')
    subject = models.ForeignKey(Subject, null=True, blank=True,
                                on_delete=models.SET_NULL, related_name='messages')
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)
    class Meta: ordering = ['created_at']
    def __str__(self): return f'{self.sender} -> {self.recipient}: {self.body[:40]}'


class FeedbackResponse(models.Model):
    """Student reaction/comment on teacher-released feedback.
    Students do not write the feedback itself; this is their reply to it."""
    class Reaction(models.TextChoices):
        UNDERSTOOD = 'understood', 'I understood'
        NOT_UNDERSTOOD = 'not_understood', 'I did not understand'
    submission = models.ForeignKey(Submission, on_delete=models.CASCADE,
                                   related_name='feedback_responses')
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name='feedback_responses')
    reaction = models.CharField(max_length=20, choices=Reaction.choices, blank=True)
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta: unique_together = ('submission', 'student')


class PasswordResetOTP(models.Model):
    """6-digit OTP for mobile-number password reset.

    Verification uses only the salted hash. admin_code keeps the plain code
    ONLY so the school admin can read it in Manage School when no SMS
    provider is configured (local demo); it is cleared on use/expiry and
    is never shown to the person requesting the reset.
    """
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name='password_reset_otps')
    code_hash = models.CharField(max_length=128)
    admin_code = models.CharField(max_length=6, blank=True,
                                  help_text='For school admin only when SMS is not configured')
    phone = models.CharField(max_length=15, blank=True)
    delivery_status = models.CharField(max_length=80, blank=True)
    attempts = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    class Meta:
        ordering = ['-created_at']
    @property
    def is_valid(self):
        return (not self.used_at and self.attempts < 5
                and timezone.now() <= self.expires_at)
    def __str__(self):
        return f'OTP for {self.user.username} ({self.created_at:%d %b %H:%M})'
