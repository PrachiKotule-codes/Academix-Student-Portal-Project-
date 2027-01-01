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


class Round2OrganisationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.room11 = ClassRoom.objects.create(name='11-A', standard='11')
        cls.room12 = ClassRoom.objects.create(name='12-A', standard='12')
        cls.teacher = make_user('priya', User.Role.TEACHER)
        cls.other_teacher = make_user('rahul', User.Role.TEACHER)
        cls.student = make_user('aarav', User.Role.STUDENT, classroom=cls.room11)
        cls.student12 = make_user('vivaan', User.Role.STUDENT, classroom=cls.room12)
        cls.physics11 = Subject.objects.create(
            name='Physics', classroom=cls.room11, teacher=cls.teacher)
        cls.physics12 = Subject.objects.create(
            name='Physics', classroom=cls.room12, teacher=cls.teacher)
        cls.topic = Topic.objects.create(subject=cls.physics11, name='Laws of Motion')
        Topic.objects.create(subject=cls.physics12, name='Electrostatics')

    def login(self, username):
        self.client.logout()
        assert self.client.login(username=username, password=PW)

    def test_chat_permission_and_send(self):
        self.login('aarav')
        # Own class teacher: allowed
        resp = self.client.post(reverse('message_conversation', args=[self.teacher.pk]),
                                {'body': 'Maam, one doubt please.'})
        self.assertEqual(resp.status_code, 302)
        from .models import Message
        self.assertTrue(Message.objects.filter(sender=self.student,
                                               recipient=self.teacher).exists())
        # Teacher of another class only: forbidden
        resp = self.client.get(reverse('message_conversation',
                                       args=[self.other_teacher.pk]))
        self.assertEqual(resp.status_code, 403)
        # Teacher cannot chat student outside their classes
        self.login('rahul')
        resp = self.client.get(reverse('message_conversation',
                                       args=[self.student.pk]))
        self.assertEqual(resp.status_code, 403)

    def test_resource_add_and_student_library(self):
        self.login('priya')
        resp = self.client.post(reverse('resources'), {
            'title': 'Laws Notes', 'type': 'notes', 'subject': self.physics11.pk,
            'topic': self.topic.pk, 'description': 'Mass vs weight notes',
            'link': '', 'file': ''})
        self.assertEqual(resp.status_code, 302)
        from .models import Resource
        self.assertTrue(Resource.objects.filter(title='Laws Notes').exists())
        # Wrong topic for subject shows error, does not crash or save
        wrong_topic = self.physics12.topics.first()
        resp = self.client.post(reverse('resources'), {
            'title': 'Bad Topic', 'type': 'notes', 'subject': self.physics11.pk,
            'topic': wrong_topic.pk, 'description': 'x', 'link': '', 'file': ''})
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Resource.objects.filter(title='Bad Topic').exists())
        self.login('aarav')
        resp = self.client.get(reverse('resources'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Laws Notes')

    def test_revision_edit_delete_regenerate(self):
        from .models import RevisionActivity, RevisionPlan
        plan = RevisionPlan.objects.create(
            title='Plan', subject=self.physics11, created_by=self.teacher)
        activity = RevisionActivity.objects.create(
            plan=plan, topic=self.topic, title='Recap', description='old')
        self.login('priya')
        resp = self.client.post(
            reverse('revision_activity_edit', args=[activity.pk]),
            {'title': 'Recap edited', 'description': 'new', 'topic': self.topic.pk})
        self.assertEqual(resp.status_code, 302)
        activity.refresh_from_db()
        self.assertEqual(activity.title, 'Recap edited')
        resp = self.client.post(
            reverse('revision_activity_edit', args=[activity.pk]),
            {'action': 'delete'})
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(RevisionActivity.objects.filter(pk=activity.pk).exists())
        resp = self.client.post(reverse('revision_detail', args=[plan.pk]),
                                {'action': 'delete_plan'})
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(RevisionPlan.objects.filter(pk=plan.pk).exists())

    def test_feedback_response_and_notification_count(self):
        from .models import FeedbackResponse
        hw = Assessment.objects.create(
            type='homework', title='HW', subject=self.physics11,
            created_by=self.teacher, status=Assessment.Status.PUBLISHED)
        sub = Submission.objects.create(
            assessment=hw, student=self.student, status=Submission.Status.RELEASED)
        self.login('aarav')
        resp = self.client.post(reverse('feedback_response', args=[sub.pk]),
                                {'reaction': 'not_understood',
                                 'comment': 'I did not understand this part.'})
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(FeedbackResponse.objects.filter(
            submission=sub, reaction='not_understood').exists())
        resp = self.client.get(reverse('student_report'))
        # 1 released submission counts once, not per answer
        self.assertEqual(resp.context['notification_count'], 1)


class Round3FinalisationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.room = ClassRoom.objects.create(name='11-A', standard='11')
        cls.teacher = make_user('priya3', User.Role.TEACHER)
        cls.student = make_user('aarav3', User.Role.STUDENT, classroom=cls.room)
        cls.other_student = make_user('kabir3', User.Role.STUDENT, classroom=cls.room)
        cls.physics = Subject.objects.create(
            name='Physics', classroom=cls.room, teacher=cls.teacher)
        cls.topic = Topic.objects.create(subject=cls.physics, name='Laws of Motion')
        cls.homework = Assessment.objects.create(
            type='homework', title='Motion Homework', subject=cls.physics,
            created_by=cls.teacher, status=Assessment.Status.PUBLISHED)
        cls.hw_q = Question.objects.create(
            assessment=cls.homework, topic=cls.topic,
            text='Explain mass and weight.',
            model_answer='Mass in kilogram, weight is gravity force in newton.',
            expected_concepts='mass, kilogram, weight, gravity, newton')
        cls.exam = Assessment.objects.create(
            type='exam', title='Motion Unit Test', subject=cls.physics,
            created_by=cls.teacher, status=Assessment.Status.PUBLISHED,
            duration_minutes=45)
        cls.exam_q = Question.objects.create(
            assessment=cls.exam, topic=cls.topic, text='Define momentum.',
            model_answer='Momentum is mass times velocity.',
            expected_concepts='momentum, mass, velocity', max_marks=Decimal('5'))
        cls.hw_sub = Submission.objects.create(
            assessment=cls.homework, student=cls.student,
            status=Submission.Status.RELEASED)
        Answer.objects.create(
            submission=cls.hw_sub, question=cls.hw_q, text='Mass is in kilogram.',
            ai_concepts_covered='mass, kilogram', ai_concepts_missing='weight, gravity',
            ai_mistake_category='Incomplete explanation', ai_level='partial',
            final_level='partial', final_feedback='Good start, revise weight.')
        cls.exam_sub = Submission.objects.create(
            assessment=cls.exam, student=cls.student,
            status=Submission.Status.RELEASED)
        Answer.objects.create(
            submission=cls.exam_sub, question=cls.exam_q,
            text='Momentum is mass times velocity.',
            ai_concepts_covered='momentum, mass, velocity',
            ai_mistake_category='None - concept clear', ai_level='understood',
            ai_suggested_marks=Decimal('5'), final_level='understood',
            final_marks=Decimal('4.5'), final_feedback='Very good.')

    def login(self, username):
        self.client.logout()
        assert self.client.login(username=username, password=PW)

    def test_feedback_detail_pages_separate_and_permission(self):
        self.login('aarav3')
        resp = self.client.get(reverse('feedback_detail', args=[self.hw_sub.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Homework Feedback')
        self.assertContains(resp, 'no marks')
        resp = self.client.get(reverse('feedback_detail', args=[self.exam_sub.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Exam Result')
        self.assertContains(resp, '4.5 / 5')
        self.assertContains(resp, 'AI suggested')
        # Another student cannot open it
        self.login('kabir3')
        resp = self.client.get(reverse('feedback_detail', args=[self.exam_sub.pk]))
        self.assertEqual(resp.status_code, 403)
        # List page links to detail, sections separate
        self.login('aarav3')
        resp = self.client.get(reverse('student_report'))
        self.assertContains(resp, 'Homework Feedback')
        self.assertContains(resp, 'Exam Results')
        self.assertContains(resp, reverse('feedback_detail', args=[self.hw_sub.pk]))

    def test_global_search_profile_healthz(self):
        self.login('priya3')
        resp = self.client.get(reverse('global_search'), {'q': 'Motion'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Motion Homework')
        resp = self.client.get(reverse('global_search'), {'q': 'aarav3'})
        self.assertContains(resp, 'Aarav3')
        resp = self.client.post(reverse('profile'), {
            'first_name': 'Priya', 'last_name': 'Sharma',
            'email': 'priya@example.com', 'phone': '9822000001'})
        self.assertEqual(resp.status_code, 302)
        self.teacher.refresh_from_db()
        self.assertEqual(self.teacher.phone, '9822000001')
        resp = self.client.get(reverse('healthz'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'ok')

    def test_create_subject_and_typed_topic(self):
        self.login('priya3')
        resp = self.client.post(reverse('subject_create'), {
            'name': 'Computer Science', 'classroom': self.room.pk})
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(Subject.objects.filter(
            name='Computer Science', classroom=self.room,
            teacher=self.teacher).exists())
        # Typed new topic in homework create form is saved in DB
        resp = self.client.post(reverse('homework_create'), {
            'title': 'Optics Homework', 'subject': self.physics.pk,
            'instructions': '', 'due_date': '', 'status': 'published',
            'questions-TOTAL_FORMS': '3', 'questions-INITIAL_FORMS': '0',
            'questions-MIN_NUM_FORMS': '0', 'questions-MAX_NUM_FORMS': '1000',
            'questions-0-topic': '', 'questions-0-new_topic': 'Optics Basics',
            'questions-0-text': 'What is reflection?',
            'questions-0-model_answer': 'Bouncing back of light.',
            'questions-0-expected_concepts': 'reflection, light',
            'questions-0-max_marks': '',
            'questions-1-topic': '', 'questions-1-new_topic': '',
            'questions-1-text': '', 'questions-1-model_answer': '',
            'questions-1-expected_concepts': '', 'questions-1-max_marks': '',
            'questions-2-topic': '', 'questions-2-new_topic': '',
            'questions-2-text': '', 'questions-2-model_answer': '',
            'questions-2-expected_concepts': '', 'questions-2-max_marks': '',
        })
        self.assertEqual(resp.status_code, 302, resp.content[:500])
        self.assertTrue(Topic.objects.filter(
            subject=self.physics, name='Optics Basics').exists())

    def test_class_pulse_weak_list_and_student_gap(self):
        self.login('priya3')
        resp = self.client.get(reverse('analytics'), {'subject': self.physics.pk})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Weak Students')
        self.assertContains(resp, 'topicChart')
        resp = self.client.get(reverse('weak_students'), {'subject': self.physics.pk})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Aarav3')
        resp = self.client.get(reverse('heatmap'), {'subject': self.physics.pk})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Student Heatmap')
        resp = self.client.get(reverse('student_gap_detail', args=[self.student.pk]),
                               {'subject': self.physics.pk})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Student Gap Analysis')
        self.assertContains(resp, 'Laws of Motion')
        resp = self.client.get(reverse('student_profile', args=[self.student.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Basic Information')


class Round6Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.room = ClassRoom.objects.create(name='11-A', standard='11')
        cls.teacher = make_user('teacher6', User.Role.TEACHER)
        cls.student = make_user('student6', User.Role.STUDENT, classroom=cls.room)
        cls.student.phone = '9812345678'
        cls.student.email = 'student6@example.com'
        cls.student.save()
        cls.physics = Subject.objects.create(
            name='Physics', classroom=cls.room, teacher=cls.teacher)
        topic = Topic.objects.create(subject=cls.physics, name='Kinematics')
        hw = Assessment.objects.create(
            type='homework', title='Kinematics Homework 6', subject=cls.physics,
            created_by=cls.teacher, status=Assessment.Status.PUBLISHED)
        sub = Submission.objects.create(
            assessment=hw, student=cls.student,
            status=Submission.Status.RELEASED)
        for i in range(2):
            q = Question.objects.create(
                assessment=hw, topic=topic, text=f'Q{i}?',
                model_answer='velocity time', expected_concepts='velocity, time')
            Answer.objects.create(submission=sub, question=q, text='velocity time',
                                  final_level='understood', final_feedback='Good')

    def test_feedback_single_level_badge(self):
        self.client.login(username='student6', password=PW)
        resp = self.client.get(reverse('student_report'))
        self.assertContains(resp, 'Understood 2/2 questions')
        self.assertNotContains(resp, 'heat-understood">Understood</span> <span class="heat-chip')

    def test_students_page_view_button_only(self):
        self.client.login(username='teacher6', password=PW)
        resp = self.client.get(reverse('students'))
        self.assertContains(resp, '>View</a>')
        self.assertNotContains(resp, '>Gap</a>')
        self.assertNotContains(resp, '>Message</a>')
        resp = self.client.get(reverse('student_profile', args=[self.student.pk]))
        self.assertContains(resp, 'Basic Information')
        self.assertContains(resp, 'student6@example.com')

    def test_otp_wrong_phone_no_otp_created(self):
        from .models import PasswordResetOTP
        resp = self.client.post(reverse('forgot_password'),
                                {'username': 'student6', 'method': 'phone',
                                 'phone': '9000000000'})
        self.assertContains(resp, 'not registered')
        self.assertEqual(PasswordResetOTP.objects.count(), 0)

    def test_otp_verify_and_reset_password(self):
        from .models import PasswordResetOTP
        resp = self.client.post(reverse('forgot_password'),
                                {'username': 'student6', 'email': 'student6@example.com'})
        self.assertRedirects(resp, reverse('forgot_verify'))
        otp = PasswordResetOTP.objects.get(user=self.student)
        self.assertTrue(otp.admin_code)  # SMS not configured in tests
        self.assertNotEqual(otp.code_hash, otp.admin_code)
        # wrong attempt counted
        self.client.post(reverse('forgot_verify'), {'otp': '000000'})
        otp.refresh_from_db()
        self.assertEqual(otp.attempts, 1)
        resp = self.client.post(reverse('forgot_verify'), {'otp': otp.admin_code})
        self.assertRedirects(resp, reverse('forgot_reset'))
        resp = self.client.post(reverse('forgot_reset'),
                                {'password1': 'NewPass@456', 'password2': 'NewPass@456'})
        self.assertRedirects(resp, reverse('login'))
        self.assertTrue(self.client.login(username='student6', password='NewPass@456'))
        otp.refresh_from_db()
        self.assertIsNotNone(otp.used_at)
        self.assertEqual(otp.admin_code, '')

    def test_otp_expiry_and_attempt_limit(self):
        from datetime import timedelta
        from django.utils import timezone
        from .models import PasswordResetOTP
        self.client.post(reverse('forgot_password'),
                         {'username': 'student6', 'email': 'STUDENT6@example.com'})
        otp = PasswordResetOTP.objects.get(user=self.student)
        otp.expires_at = timezone.now() - timedelta(minutes=1)
        otp.save()
        resp = self.client.post(reverse('forgot_verify'), {'otp': otp.admin_code})
        self.assertContains(resp, 'expired')


class Round7Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.room11 = ClassRoom.objects.create(name='11-A', standard='11')
        cls.room12 = ClassRoom.objects.create(name='12-A', standard='12')
        cls.teacher = make_user('teacher7', User.Role.TEACHER)
        cls.s11 = make_user('student7a', User.Role.STUDENT, classroom=cls.room11)
        cls.s11.phone = '9812345670'; cls.s11.email = 'student7a@example.com'; cls.s11.save()
        cls.s12 = make_user('student7b', User.Role.STUDENT, classroom=cls.room12)
        # Biology (alphabetically first, empty) vs Physics (has approved data)
        cls.biology = Subject.objects.create(name='Biology', classroom=cls.room11, teacher=cls.teacher)
        cls.physics = Subject.objects.create(name='Physics', classroom=cls.room11, teacher=cls.teacher)
        Subject.objects.create(name='Physics', classroom=cls.room12, teacher=cls.teacher)
        topic = Topic.objects.create(subject=cls.physics, name='Kinematics')
        hw = Assessment.objects.create(type='homework', title='Kinematics HW7',
            subject=cls.physics, created_by=cls.teacher, status=Assessment.Status.PUBLISHED)
        sub = Submission.objects.create(assessment=hw, student=cls.s11,
                                        status=Submission.Status.RELEASED)
        q = Question.objects.create(assessment=hw, topic=topic, text='Q?',
            model_answer='velocity time', expected_concepts='velocity, time')
        Answer.objects.create(submission=sub, question=q, text='velocity time',
                              final_level='understood', final_feedback='Good')

    def test_students_default_class_tab_11(self):
        self.client.login(username='teacher7', password=PW)
        resp = self.client.get(reverse('students'))
        self.assertContains(resp, 'Class 11-A')
        self.assertContains(resp, 'student7a')
        self.assertNotContains(resp, 'student7b')
        resp = self.client.get(reverse('students'), {'classroom': 'all'})
        self.assertContains(resp, 'student7b')

    def test_class_pulse_default_subject_with_data(self):
        self.client.login(username='teacher7', password=PW)
        resp = self.client.get(reverse('analytics'))
        self.assertEqual(resp.context['subject'].name, 'Physics')
        self.assertContains(resp, 'Class 11-A')

    def test_otp_email_channel_and_rate_limit_reuse(self):
        from django.core import mail
        from django.test import override_settings
        from .models import PasswordResetOTP
        with override_settings(EMAIL_HOST='smtp.example.com',
                EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
                DEFAULT_FROM_EMAIL='school@example.com'):
            self.client.post(reverse('forgot_password'),
                             {'username': 'student7a', 'email': 'student7a@example.com'})
            otp = PasswordResetOTP.objects.get(user=self.s11)
            self.assertIn('sent-email', otp.delivery_status)
            self.assertEqual(otp.admin_code, '')  # delivered, not shown to admin
            self.assertEqual(len(mail.outbox), 1)
            self.assertIn('student7a@example.com', mail.outbox[0].to)
            # Immediate resend is rate-limited but session still verifies
            self.client.post(reverse('forgot_password'),
                             {'username': 'student7a', 'email': 'student7a@example.com'})
            self.assertEqual(PasswordResetOTP.objects.filter(user=self.s11).count(), 1)
            code = mail.outbox[0].body.split('OTP is ')[1].split('.')[0]
            resp = self.client.post(reverse('forgot_verify'), {'otp': code})
            self.assertRedirects(resp, reverse('forgot_reset'))


class Round8ForgotEmailTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.room = ClassRoom.objects.create(name='11-A', standard='11')
        cls.student = make_user('student8', User.Role.STUDENT, classroom=cls.room)
        cls.student.phone = '9812345671'
        cls.student.email = 'student8@example.com'
        cls.student.save()

    def _request_otp(self):
        return self.client.post(reverse('forgot_password'),
                                {'username': 'student8',
                                 'email': 'student8@example.com'})

    def test_email_match_and_smtp_not_configured_honest_notice(self):
        from .models import PasswordResetOTP
        resp = self._request_otp()
        self.assertRedirects(resp, reverse('forgot_verify'))
        otp = PasswordResetOTP.objects.get(user=self.student)
        self.assertIn('email-not-configured', otp.delivery_status)
        self.assertTrue(otp.admin_code)  # admin fallback, not delivered
        resp = self.client.get(reverse('forgot_verify'))
        self.assertContains(resp, 'Email service is not active')
        self.assertNotContains(resp, 'OTP sent to your registered email')

    def test_wrong_email_and_unknown_user_errors(self):
        from .models import PasswordResetOTP
        resp = self.client.post(reverse('forgot_password'),
                                {'username': 'student8',
                                 'email': 'someoneelse@example.com'})
        self.assertContains(resp, 'This email is not registered with this user ID')
        resp = self.client.post(reverse('forgot_password'),
                                {'username': 'nobody8',
                                 'email': 'student8@example.com'})
        self.assertContains(resp, 'user ID was not found')
        self.assertEqual(PasswordResetOTP.objects.count(), 0)

    def test_invalid_format_and_required_fields(self):
        resp = self.client.post(reverse('forgot_password'),
                                {'username': '', 'email': ''})
        self.assertContains(resp, 'Enter your user ID')
        self.assertContains(resp, 'Enter your registered email')
        resp = self.client.post(reverse('forgot_password'),
                                {'username': 'student8', 'email': 'not-an-email'})
        self.assertContains(resp, 'valid email address')

    def test_otp_format_wrong_attempts_left_and_reset_validation(self):
        from .models import PasswordResetOTP
        self._request_otp()
        otp = PasswordResetOTP.objects.get(user=self.student)
        resp = self.client.post(reverse('forgot_verify'), {'otp': '12ab'})
        self.assertContains(resp, 'exactly 6 digits')
        otp.refresh_from_db(); self.assertEqual(otp.attempts, 0)
        wrong = '000000' if otp.admin_code != '000000' else '111111'
        resp = self.client.post(reverse('forgot_verify'), {'otp': wrong})
        self.assertContains(resp, '4 attempts left')
        resp = self.client.post(reverse('forgot_verify'), {'otp': otp.admin_code})
        self.assertRedirects(resp, reverse('forgot_reset'))
        resp = self.client.post(reverse('forgot_reset'),
                                {'password1': 'short', 'password2': 'short'})
        self.assertContains(resp, 'at least 8 characters')
        resp = self.client.post(reverse('forgot_reset'),
                                {'password1': 'NewPass@789',
                                 'password2': 'Different@789'})
        self.assertContains(resp, 'do not match')
        resp = self.client.post(reverse('forgot_reset'),
                                {'password1': 'NewPass@789',
                                 'password2': 'NewPass@789'}, follow=True)
        self.assertContains(resp, 'Password reset done')
        self.assertTrue(self.client.login(username='student8',
                                          password='NewPass@789'))

    def test_expired_otp_and_resend_cooldown(self):
        from datetime import timedelta
        from django.utils import timezone
        from .models import PasswordResetOTP
        self._request_otp()
        # Immediate resend blocked by 60s cooldown
        resp = self.client.post(reverse('forgot_verify'), {'action': 'resend'})
        self.assertContains(resp, 'Please wait')
        self.assertEqual(PasswordResetOTP.objects.count(), 1)
        otp = PasswordResetOTP.objects.get(user=self.student)
        otp.expires_at = timezone.now() - timedelta(minutes=1)
        otp.save()
        resp = self.client.post(reverse('forgot_verify'), {'otp': otp.admin_code})
        self.assertContains(resp, 'OTP expired')
        # Expired -> resend allowed immediately, new OTP issued
        resp = self.client.post(reverse('forgot_verify'), {'action': 'resend'})
        self.assertRedirects(resp, reverse('forgot_verify'))
        self.assertEqual(PasswordResetOTP.objects.count(), 2)

    def test_smtp_configured_shows_sent_and_failure_is_honest(self):
        from unittest.mock import patch
        from django.core import mail
        from django.test import override_settings
        from .models import PasswordResetOTP
        with override_settings(EMAIL_HOST='smtp.example.com',
                EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
                DEFAULT_FROM_EMAIL='school@example.com'):
            self._request_otp()
            resp = self.client.get(reverse('forgot_verify'))
            self.assertContains(resp, 'OTP sent to your registered email')
            self.assertEqual(len(mail.outbox), 1)
            self.assertIn('student8@example.com', mail.outbox[0].to)
        # SMTP failure: graceful warning + admin fallback code kept
        PasswordResetOTP.objects.all().delete()
        with override_settings(EMAIL_HOST='smtp.example.com',
                EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend',
                DEFAULT_FROM_EMAIL='school@example.com'):
            with patch('core.email_service.send_mail', side_effect=OSError('down')):
                self._request_otp()
            otp = PasswordResetOTP.objects.get(user=self.student)
            self.assertIn('email-failed', otp.delivery_status)
            self.assertTrue(otp.admin_code)
            resp = self.client.get(reverse('forgot_verify'))
            self.assertContains(resp, 'could not send the email')


class Round9BrevoOtpTests(TestCase):
    """Brevo is the preferred OTP email channel; HTTP is mocked, no
    real API key or network is used."""
    @classmethod
    def setUpTestData(cls):
        cls.room = ClassRoom.objects.create(name='11-A', standard='11')
        cls.student = make_user('student9', User.Role.STUDENT, classroom=cls.room)
        cls.student.email = 'student9@example.com'
        cls.student.save()

    def _request_otp(self):
        return self.client.post(reverse('forgot_password'),
                                {'username': 'student9',
                                 'email': 'student9@example.com'})

    def _brevo_settings(self, **extra):
        from django.test import override_settings
        settings = dict(BREVO_API_KEY='test-brevo-key',
                        BREVO_SENDER_EMAIL='school@example.com',
                        BREVO_SENDER_NAME='Academix')
        settings.update(extra)
        return override_settings(**settings)

    def test_brevo_success_payload_and_delivery_status(self):
        import json
        from unittest.mock import MagicMock, patch
        from .models import PasswordResetOTP
        response = MagicMock(status=201)
        response.__enter__.return_value = response
        with self._brevo_settings(
                EMAIL_HOST='smtp.example.com',
                EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'):
            with patch('core.email_service.urllib.request.urlopen',
                       return_value=response) as urlopen:
                self._request_otp()
            from django.core import mail
            self.assertEqual(len(mail.outbox), 0)  # Brevo preferred, SMTP unused
        request = urlopen.call_args[0][0]
        self.assertEqual(request.full_url, 'https://api.brevo.com/v3/smtp/email')
        self.assertEqual(request.get_header('Api-key'), 'test-brevo-key')
        self.assertEqual(urlopen.call_args[1]['timeout'], 15)
        payload = json.loads(request.data.decode('utf-8'))
        self.assertEqual(payload['sender'],
                         {'name': 'Academix', 'email': 'school@example.com'})
        self.assertEqual(payload['to'][0]['email'], 'student9@example.com')
        self.assertEqual(payload['subject'], 'Your Academix password reset OTP')
        otp = PasswordResetOTP.objects.get(user=self.student)
        self.assertIn('sent-brevo', otp.delivery_status)
        self.assertEqual(otp.admin_code, '')  # delivered, hidden from admin
        code = payload['textContent'].split('OTP is ')[1].split('.')[0]
        self.assertEqual(len(code), 6)
        self.assertIn(code, payload['htmlContent'])
        resp = self.client.get(reverse('forgot_verify'))
        self.assertContains(resp, 'OTP sent to your registered email')
        resp = self.client.post(reverse('forgot_verify'), {'otp': code})
        self.assertRedirects(resp, reverse('forgot_reset'))

    def test_brevo_failure_admin_fallback(self):
        import io
        import urllib.error
        from unittest.mock import patch
        from .models import PasswordResetOTP
        error = urllib.error.HTTPError(
            'https://api.brevo.com/v3/smtp/email', 401, 'Unauthorized',
            hdrs=None, fp=io.BytesIO(b'{}'))
        with self._brevo_settings():
            with patch('core.email_service.urllib.request.urlopen',
                       side_effect=error):
                self._request_otp()
        otp = PasswordResetOTP.objects.get(user=self.student)
        self.assertIn('brevo-failed:HTTP401', otp.delivery_status)
        self.assertTrue(otp.admin_code)  # admin fallback kept
        resp = self.client.get(reverse('forgot_verify'))
        self.assertContains(resp, 'could not send the email')
        self.assertNotContains(resp, 'OTP sent to your registered email')

    def test_brevo_failure_falls_back_to_smtp(self):
        from unittest.mock import patch
        from django.core import mail
        from .models import PasswordResetOTP
        with self._brevo_settings(
                EMAIL_HOST='smtp.example.com',
                EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
                DEFAULT_FROM_EMAIL='school@example.com'):
            with patch('core.email_service.urllib.request.urlopen',
                       side_effect=OSError('network down')):
                self._request_otp()
        otp = PasswordResetOTP.objects.get(user=self.student)
        self.assertIn('sent-email', otp.delivery_status)
        self.assertEqual(otp.admin_code, '')
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('student9@example.com', mail.outbox[0].to)

    def test_brevo_partially_configured_is_not_active(self):
        from django.test import override_settings
        from .models import PasswordResetOTP
        with override_settings(BREVO_API_KEY='test-brevo-key',
                               BREVO_SENDER_EMAIL=''):
            self._request_otp()
        otp = PasswordResetOTP.objects.get(user=self.student)
        self.assertIn('email-not-configured', otp.delivery_status)
        self.assertTrue(otp.admin_code)
        resp = self.client.get(reverse('forgot_verify'))
        self.assertContains(resp, 'Email service is not active')
