from django.db import models
from django.conf import settings


class Classroom(models.Model):

    STANDARD_CHOICES = [
        (11, '11th'),
        (12, '12th'),
    ]

    DIVISION_CHOICES = [
        ('A', 'A'),
        ('B', 'B'),
    ]

    standard = models.PositiveSmallIntegerField(
        choices=STANDARD_CHOICES
    )

    division = models.CharField(
        max_length=1,
        choices=DIVISION_CHOICES
    )

    academic_year = models.CharField(max_length=20)

    def __str__(self):
        return f"{self.standard}th - {self.division}"


class Subject(models.Model):

    name = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.name


class Topic(models.Model):

    STANDARD_CHOICES = [
        (11, '11th'),
        (12, '12th'),
    ]

    subject = models.ForeignKey(
        Subject,
        on_delete=models.CASCADE,
        related_name='topics'
    )

    standard = models.PositiveSmallIntegerField(
        choices=STANDARD_CHOICES
    )

    name = models.CharField(max_length=150)

    def __str__(self):
        return f"{self.subject.name} - {self.name}"


class TeachingAssignment(models.Model):

    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE
    )

    classroom = models.ForeignKey(
        Classroom,
        on_delete=models.CASCADE
    )

    subject = models.ForeignKey(
        Subject,
        on_delete=models.CASCADE
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['teacher', 'classroom', 'subject'],
                name='unique_teaching_assignment'
            )
        ]

    def __str__(self):
        return f"{self.teacher} - {self.subject} - {self.classroom}"