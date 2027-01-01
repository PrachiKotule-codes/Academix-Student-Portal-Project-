"""Live notification counts, computed from real pending actions.

Teacher: submissions waiting review + open doubts + unread messages.
Student: released submissions (not answers) + pending revision tasks
         + unread messages.
Counts use distinct rows so joins never inflate them. Display caps at 9+.
"""
from django.urls import reverse

from .models import (Doubt, Message, RevisionActivity, RevisionCompletion,
                     RevisionPlan, Subject, Submission, User)


def notifications(request):
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return {'notification_count': 0, 'notification_count_display': '',
                'notification_items': []}
    items = []
    try:
        unread = Message.objects.filter(recipient=user, read_at__isnull=True).count()
        if user.is_student:
            feedback = user.submissions.filter(
                status=Submission.Status.RELEASED).distinct().count()
            if feedback:
                items.append({'count': feedback, 'title': 'Feedback released',
                              'sub': f'{feedback} submission(s) with teacher feedback to read.',
                              'url': reverse('student_report')})
            done_ids = RevisionCompletion.objects.filter(
                student=user, done=True).values_list('activity_id', flat=True)
            pending = RevisionActivity.objects.filter(
                target_students=user,
                plan__status=RevisionPlan.Status.APPROVED).exclude(
                id__in=done_ids).distinct().count()
            if pending:
                items.append({'count': pending, 'title': 'Revision tasks pending',
                              'sub': f'{pending} revision task(s) still to complete.',
                              'url': reverse('revision_list')})
        elif user.is_admin:
            teachers = User.objects.filter(role=User.Role.TEACHER).count()
            students = User.objects.filter(role=User.Role.STUDENT).count()
            items.append({'count': 0, 'title': 'School overview',
                          'sub': f'{teachers} teachers and {students} students are registered.',
                          'url': reverse('dashboard')})
        else:
            subjects = Subject.objects.filter(teacher=user)
            waiting = Submission.objects.filter(
                assessment__subject__in=subjects,
                status__in=[Submission.Status.SUBMITTED,
                            Submission.Status.EVALUATED]).distinct().count()
            if waiting:
                items.append({'count': waiting, 'title': 'Submissions waiting for review',
                              'sub': f'{waiting} submission(s) need your review and approval.',
                              'url': reverse('tracker')})
            doubts = Doubt.objects.filter(
                subject__in=subjects, answer='').distinct().count()
            if doubts:
                items.append({'count': doubts, 'title': 'Open student doubts',
                              'sub': f'{doubts} doubt(s) waiting for your reply.',
                              'url': reverse('doubts')})
        if unread:
            items.append({'count': unread, 'title': 'Unread messages',
                          'sub': f'{unread} new message(s) in your inbox.',
                          'url': reverse('messages_inbox')})
    except Exception:
        return {'notification_count': 0, 'notification_count_display': '',
                'notification_items': []}
    total = sum(i['count'] for i in items)
    return {'notification_count': total,
            'notification_count_display': '9+' if total > 9 else str(total),
            'notification_items': items}
