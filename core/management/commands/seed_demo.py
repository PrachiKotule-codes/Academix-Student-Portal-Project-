"""Seed realistic demo data. Safe to run again (get_or_create everywhere).
Demo password for every account: Academix@123  (change before real use!)"""
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.utils import timezone

from core import ai_service
from core.models import (Answer, Assessment, ClassRoom, Doubt, Question,
                         Resource, RevisionActivity, RevisionPlan, Subject,
                         Submission, Topic, User)

PASSWORD = 'Academix@123'
STUDENTS = [('Aarav', 'Patil'), ('Sneha', 'Deshmukh'), ('Kabir', 'Mehta'),
            ('Ananya', 'Sharma'), ('Rohan', 'Joshi'), ('Isha', 'Kulkarni'),
            ('Arjun', 'Nair'), ('Meera', 'Iyer'), ('Vivaan', 'Rao'),
            ('Diya', 'Khan')]

# (topic, question, model answer, expected concepts, max_marks)
PHYSICS_HW = [
    ('Laws of Motion', 'Explain the difference between mass and weight.',
     'Mass is the quantity of matter in a body, measured in kg, and stays constant. '
     'Weight is the gravitational force on that mass (W = mg), measured in newtons, '
     'and changes with gravity.',
     'mass, weight, gravity, newton, kilogram', 0),
    ('Laws of Motion', "State Newton's second law and give its mathematical form.",
     "Newton's second law says force equals mass times acceleration, F = ma. "
     'Greater force produces greater acceleration for the same mass.',
     'force, mass, acceleration, F = ma', 0),
    ('Kinematics', 'A car travels 100 m in 5 s from rest. Find its acceleration.',
     'Using s = ut + 1/2 a t^2 with u = 0, 100 = 0.5 x a x 25, so a = 8 m/s^2.',
     'initial velocity, displacement, acceleration, equation of motion', 0),
]
PHYSICS_EXAM = [
    ('Laws of Motion', 'Define momentum and state the law of conservation of momentum.',
     'Momentum is mass times velocity, p = mv. Total momentum of an isolated system '
     'remains constant if no external force acts.',
     'momentum, mass, velocity, conservation, external force', 5),
    ('Work and Energy', 'State the work-energy theorem with an example.',
     'Work done by net force equals change in kinetic energy. Pushing a trolley '
     'increases its kinetic energy by the work done.',
     'work, kinetic energy, net force, change', 5),
    ('Kinematics', 'Derive v^2 = u^2 + 2as.',
     'From v = u + at and s = ut + 1/2 a t^2, eliminating t gives v^2 = u^2 + 2as, '
     'relating final velocity, initial velocity, acceleration and displacement.',
     'final velocity, initial velocity, acceleration, displacement', 5),
]
CHEM_HW = [
    ('Chemical Bonding', 'Why is the H-O-H bond angle in water about 104.5 degrees?',
     'Oxygen has two lone pairs that repel bond pairs, compressing the tetrahedral '
     'angle from 109.5 to 104.5 degrees (VSEPR theory).',
     'lone pair, bond pair, repulsion, VSEPR, tetrahedral', 0),
    ('Mole Concept', 'How many molecules are in 2 moles of CO2?',
     'One mole contains Avogadro number 6.022 x 10^23 molecules, so 2 moles contain '
     '1.2044 x 10^24 molecules.',
     'mole, Avogadro number, molecules', 0),
]

GOOD = ('Mass is quantity of matter in kilogram and stays constant. Weight is '
        'gravitational force due to gravity, measured in newton, W = mg.')
WEAK = 'Mass and weight are the same thing, both measured in kg.'
MID = 'Mass is in kilogram. Weight depends on gravity but I am not sure of the unit.'


class Command(BaseCommand):
    help = 'Create Academix demo data (classes, users, homework, exam, submissions)'

    def user(self, username, first, last, role, classroom=None, superuser=False):
        user, _ = User.objects.get_or_create(username=username, defaults={
            'first_name': first, 'last_name': last, 'role': role, 'classroom': classroom})
        user.first_name, user.last_name, user.role = first, last, role
        user.classroom = classroom
        user.is_staff = superuser or role == User.Role.ADMIN
        user.is_superuser = superuser
        user.set_password(PASSWORD)
        user.save()
        return user

    def assessment(self, type_, title, subject, teacher, questions, days=3):
        obj, _ = Assessment.objects.get_or_create(
            title=title, subject=subject, defaults={
                'type': type_, 'created_by': teacher,
                'status': Assessment.Status.PUBLISHED,
                'instructions': 'Answer all questions in your own words.',
                'due_date': timezone.now() + timedelta(days=days),
                'duration_minutes': 45 if type_ == 'exam' else None})
        for i, (topic_name, text, model, concepts, marks) in enumerate(questions):
            topic = Topic.objects.get(subject=subject, name=topic_name)
            Question.objects.get_or_create(
                assessment=obj, text=text, defaults={
                    'topic': topic, 'model_answer': model,
                    'expected_concepts': concepts,
                    'max_marks': Decimal(str(marks)), 'order': i})
        return obj

    def submit(self, assessment, student, answers, status, late=False):
        sub, _ = Submission.objects.get_or_create(assessment=assessment, student=student)
        sub.status = status
        sub.is_late = late
        sub.submitted_at = None if status == Submission.Status.DRAFT else timezone.now()
        sub.save()
        for question, text in zip(assessment.questions.all(), answers):
            answer, _ = Answer.objects.get_or_create(
                submission=sub, question=question, defaults={'text': text})
            answer.text = text
            answer.save()
            if status in (Submission.Status.EVALUATED, Submission.Status.RELEASED):
                suggestion = ai_service.evaluate_answer(
                    question, text, is_exam=assessment.is_exam)
                ai_service.apply_suggestion(answer, suggestion)
        return sub

    def handle(self, *args, **options):
        c11, _ = ClassRoom.objects.get_or_create(name='11-A', defaults={'standard': '11'})
        c12, _ = ClassRoom.objects.get_or_create(name='12-A', defaults={'standard': '12'})
        self.user('admin', 'School', 'Admin', User.Role.ADMIN, superuser=True)
        t_physics = self.user('teacher1', 'Nikita', 'Tannu', User.Role.TEACHER)
        t_chem = self.user('teacher2', 'Praneet', 'Jaiswal', User.Role.TEACHER)
        physics, _ = Subject.objects.get_or_create(
            name='Physics', classroom=c11, defaults={'teacher': t_physics})
        physics.teacher = t_physics; physics.save()
        chemistry, _ = Subject.objects.get_or_create(
            name='Chemistry', classroom=c12, defaults={'teacher': t_chem})
        chemistry.teacher = t_chem; chemistry.save()
        for i, name in enumerate(['Laws of Motion', 'Kinematics', 'Work and Energy']):
            Topic.objects.get_or_create(subject=physics, name=name, defaults={'order': i})
        for i, name in enumerate(['Chemical Bonding', 'Mole Concept', 'Thermodynamics']):
            Topic.objects.get_or_create(subject=chemistry, name=name, defaults={'order': i})

        students = [self.user(f'student{i+1}', first, last, User.Role.STUDENT,
                              classroom=c11 if i < 8 else c12)
                    for i, (first, last) in enumerate(STUDENTS)]
        class11 = students[:8]

        hw = self.assessment('homework', 'Laws of Motion - Homework 1',
                             physics, t_physics, PHYSICS_HW)
        exam = self.assessment('exam', 'Physics Unit Test 1',
                               physics, t_physics, PHYSICS_EXAM, days=7)
        chem_hw = self.assessment('homework', 'Bonding and Mole Concept - Homework',
                                  chemistry, t_chem, CHEM_HW)

        generic = ['Force equals mass times acceleration, F = ma, so more force means '
                   'more acceleration.',
                   'Initial velocity is zero, displacement 100 m, using equation of '
                   'motion acceleration is 8 m/s^2.']
        # Varied states: released / evaluated / submitted / draft / pending
        for i, student in enumerate(class11[:4]):
            first = [GOOD, WEAK, MID, WEAK][i]
            self.submit(hw, student, [first] + generic, Submission.Status.RELEASED)
        self.submit(hw, class11[4], [WEAK] + generic, Submission.Status.EVALUATED)
        self.submit(hw, class11[5], [MID] + generic, Submission.Status.SUBMITTED, late=True)
        self.submit(hw, class11[6], [GOOD, '', ''], Submission.Status.DRAFT)
        # class11[7] stays pending (no submission)
        exam_answers = [
            'Momentum is mass times velocity p = mv. Conservation of momentum: total '
            'momentum stays constant with no external force.',
            'Work done by net force equals change in kinetic energy, like pushing a trolley.',
            'Using final velocity, initial velocity, acceleration and displacement, '
            'v^2 = u^2 + 2as.']
        for i, student in enumerate(class11[:5]):
            answers = exam_answers if i % 2 == 0 else [exam_answers[0], 'Energy changes.', '']
            self.submit(exam, student, answers, Submission.Status.RELEASED)
        self.submit(chem_hw, students[8],
                    ['Lone pair repulsion compresses tetrahedral angle, VSEPR theory, '
                     'bond pair angle 104.5 degrees.',
                     'Mole means Avogadro number of molecules, 2 moles is double.'],
                    Submission.Status.SUBMITTED)

        Resource.objects.get_or_create(
            title='Laws of Motion - Quick Revision Notes', subject=physics, defaults={
                'type': Resource.Type.NOTES, 'created_by': t_physics,
                'topic': Topic.objects.get(subject=physics, name='Laws of Motion'),
                'description': 'Mass vs weight, Newton laws and solved examples.'})
        Resource.objects.get_or_create(
            title='Kinematics Formula Sheet', subject=physics, defaults={
                'type': Resource.Type.SUMMARY, 'created_by': t_physics,
                'topic': Topic.objects.get(subject=physics, name='Kinematics'),
                'description': 'All equations of motion on one page.'})
        Doubt.objects.get_or_create(
            title='Why does weight change on the Moon?', student=class11[1],
            subject=physics, defaults={
                'topic': Topic.objects.get(subject=physics, name='Laws of Motion'),
                'question': 'If mass stays same, why is weight less on the Moon?',
                'answer': 'Because gravity on the Moon is weaker, and weight = mass x gravity. '
                          'Mass (quantity of matter) does not change.',
                'answered_by': t_physics, 'is_faq': True})
        Doubt.objects.get_or_create(
            title='Friction direction confusion', student=class11[3],
            subject=physics, defaults={
                'topic': Topic.objects.get(subject=physics, name='Laws of Motion'),
                'question': 'Does friction always oppose motion?'})

        plan, _ = RevisionPlan.objects.get_or_create(
            title='Revision plan - Laws of Motion', subject=physics, defaults={
                'status': RevisionPlan.Status.APPROVED, 'created_by': t_physics})
        topic = Topic.objects.get(subject=physics, name='Laws of Motion')
        for i, (title, desc) in enumerate([
                ('Recap: Mass vs Weight', 'Re-teach with spring balance vs beam balance demo.'),
                ('Practice: Newton laws', 'Solve 5 practice questions on F = ma.'),
                ('Mini quiz: Laws of Motion', '10-minute follow-up quiz to check improvement.')]):
            activity, _ = RevisionActivity.objects.get_or_create(
                plan=plan, title=title, defaults={'topic': topic, 'description': desc, 'order': i})
            activity.target_students.set(class11)

        self.stdout.write(self.style.SUCCESS(
            'Demo data ready. Logins (password Academix@123): '
            'admin / teacher1 / teacher2 / student1 ... student10'))
