from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from .models import (Answer, Assessment, ClassRoom, Question, Subject,
                     Submission, Topic, User)

PW = 'Academix@123'


def make_user(username, role, classroom=None):
    user = User(username=username, role=role, classroom=classroom,
                first_name=username.title())
    user.set_password(PW)
    user.save()
    return user


class AcademixSmokeTests(TestCase):
    """Tests create their own small data, so they run on a fresh clone
    without any demo seed command."""

    @classmethod
    def setUpTestData(cls):
        room = ClassRoom.objects.create(name='11-A', standard='11')
        teacher = make_user('teacher1', User.Role.TEACHER)
        chem_teacher = make_user('teacher2', User.Role.TEACHER)
        for name in ('student1', 'student2', 'student8'):
            make_user(name, User.Role.STUDENT, classroom=room)
        physics = Subject.objects.create(
            name='Physics', classroom=room, teacher=teacher)
        Subject.objects.create(
            name='Chemistry', classroom=room, teacher=chem_teacher)
        topics = {name: Topic.objects.create(subject=physics, name=name)
                  for name in ('Laws of Motion', 'Kinematics',
                               'Work and Energy')}
        homework = Assessment.objects.create(
            type='homework', title='Laws of Motion Homework',
            subject=physics, created_by=teacher,
            status=Assessment.Status.PUBLISHED)
        Question.objects.create(
            assessment=homework, topic=topics['Laws of Motion'],
            text='Explain the difference between mass and weight.',
            model_answer='Mass is quantity of matter in kilogram. '
                         'Weight is gravitational force in newton.',
            expected_concepts='mass, weight, gravity, newton, kilogram')
        exam = Assessment.objects.create(
            type='exam', title='Physics Unit Test', subject=physics,
            created_by=teacher, status=Assessment.Status.PUBLISHED,
            duration_minutes=45)
        for topic_name in topics:
            Question.objects.create(
                assessment=exam, topic=topics[topic_name],
                text=f'Question on {topic_name}.',
                model_answer='mass kilogram gravity newton',
                expected_concepts='mass, kilogram',
                max_marks=Decimal('5'))
        student2 = User.objects.get(username='student2')
        sub = Submission.objects.create(
            assessment=homework, student=student2,
            status=Submission.Status.SUBMITTED)
        Answer.objects.create(
            submission=sub, question=homework.questions.first(),
            text='Mass is quantity of matter in kilogram.')

    def login(self, username):
        self.client.logout()
        assert self.client.login(username=username, password=PW)

    def test_teacher_dashboard_and_pages(self):
        self.login('teacher1')
        for name in ('dashboard', 'homework_list', 'exam_list', 'tracker',
                     'analytics', 'revision_list', 'resources', 'doubts',
                     'students', 'classes'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_student_dashboard_and_pages(self):
        self.login('student1')
        for name in ('dashboard', 'homework_list', 'exam_list', 'student_report',
                     'revision_list', 'resources', 'doubts'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_homework_has_no_marks_exam_has_marks(self):
        hw = Assessment.objects.get(type='homework', title__contains='Laws of Motion')
        exam = Assessment.objects.get(type='exam')
        self.assertEqual(hw.total_marks, 0)
        self.assertEqual(float(exam.total_marks), 15.0)

    def test_create_assessment_student_submit_evaluate_approve(self):
        self.login('teacher1')
        subject = Assessment.objects.get(type='exam').subject
        topic = subject.topics.first()
        resp = self.client.post(reverse('homework_create'), {
            'title': 'Test Homework XYZ', 'subject': subject.pk, 'instructions': 'Do it',
            'status': 'published',
            'questions-TOTAL_FORMS': '1', 'questions-INITIAL_FORMS': '0',
            'questions-MIN_NUM_FORMS': '0', 'questions-MAX_NUM_FORMS': '1000',
            'questions-0-topic': topic.pk, 'questions-0-text': 'What is mass?',
            'questions-0-model_answer': 'Mass is quantity of matter in kilogram.',
            'questions-0-expected_concepts': 'mass, kilogram, matter',
            'questions-0-max_marks': '5',  # must be forced to 0 for homework
        })
        self.assertEqual(resp.status_code, 302)
        hw = Assessment.objects.get(title='Test Homework XYZ')
        self.assertEqual(hw.total_marks, 0)

        self.login('student8')  # pending student, no submission yet for new hw
        q = hw.questions.first()
        resp = self.client.post(reverse('attempt', args=[hw.pk]),
                                {f'ans_{q.pk}': 'Mass is quantity of matter in kilogram.',
                                 'action': 'submit'})
        self.assertEqual(resp.status_code, 302)
        sub = Submission.objects.get(assessment=hw, student__username='student8')
        self.assertEqual(sub.status, Submission.Status.SUBMITTED)

        self.login('teacher1')
        resp = self.client.post(reverse('evaluate', args=[sub.pk]))
        self.assertEqual(resp.status_code, 302)
        sub.refresh_from_db()
        self.assertEqual(sub.status, Submission.Status.EVALUATED)
        answer = sub.answers.first()
        self.assertTrue(answer.ai_level)
        resp = self.client.post(reverse('review', args=[sub.pk]), {
            f'feedback_{answer.pk}': 'Good work', f'level_{answer.pk}': 'understood'})
        self.assertEqual(resp.status_code, 302)
        sub.refresh_from_db()
        self.assertEqual(sub.status, Submission.Status.RELEASED)

    def test_homework_create_without_max_marks_and_blank_extras(self):
        # Regression: homework form hides max_marks, so it must not be required;
        # blank extra question forms must be ignored.
        self.login('teacher1')
        subject = Assessment.objects.get(type='exam').subject
        topic = subject.topics.first()
        resp = self.client.post(reverse('homework_create'), {
            'title': 'Kinematics Homework', 'subject': subject.pk,
            'instructions': 'Explain', 'status': 'published',
            'questions-TOTAL_FORMS': '3', 'questions-INITIAL_FORMS': '0',
            'questions-MIN_NUM_FORMS': '0', 'questions-MAX_NUM_FORMS': '1000',
            'questions-0-topic': topic.pk,
            'questions-0-text': 'Explain Law of Kinematics with Example and Diagram.',
            'questions-0-model_answer': 'diagrams',
            'questions-0-expected_concepts': 'kinematics',
            # no questions-0-max_marks: hidden on homework form
        })
        self.assertEqual(resp.status_code, 302)
        hw = Assessment.objects.get(title='Kinematics Homework')
        self.assertEqual(hw.questions.count(), 1)
        self.assertEqual(hw.total_marks, 0)

    def test_exam_report_and_analytics(self):
        self.login('teacher1')
        exam = Assessment.objects.get(type='exam')
        self.assertEqual(self.client.get(
            reverse('exam_report', args=[exam.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('analytics')).status_code, 200)

    def test_student_cannot_access_teacher_or_others_data(self):
        other_sub = Submission.objects.filter(student__username='student2').first()
        self.login('student1')
        # Teacher review page is forbidden for students
        self.assertEqual(self.client.get(
            reverse('review', args=[other_sub.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('tracker')).status_code, 403)
        self.assertEqual(self.client.get(reverse('analytics')).status_code, 403)
        # Student report only ever shows own released work
        resp = self.client.get(reverse('student_report'))
        self.assertEqual(resp.status_code, 200)
        for sub in resp.context['released']:
            self.assertEqual(sub.student.username, 'student1')

    def test_teacher_cannot_access_other_teacher_subject(self):
        physics_hw = Assessment.objects.get(title__contains='Laws of Motion')
        self.login('teacher2')  # chemistry teacher
        self.assertEqual(self.client.get(
            reverse('assessment_detail', args=[physics_hw.pk])).status_code, 403)
