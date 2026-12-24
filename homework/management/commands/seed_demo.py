import os
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils import timezone

from homework.models import ClassRoom, Subject, Topic, Homework, Question

User = get_user_model()

SUBJECTS = {'11 A': 'Physics', '12 A': 'Chemistry'}

TOPICS = {
    '11 A': ['Units and Measurements', 'Motion in a Straight Line',
             'Laws of Motion', 'Work, Energy and Power', 'Gravitation'],
    '12 A': ['Solutions', 'Electrochemistry', 'Chemical Kinetics',
             'Alcohols and Phenols', 'Biomolecules'],
}

HOMEWORK = {
    '11 A': ('Mechanics Homework 1', 'Answer in your own words. Write formulas where needed.', [
        (1, 'Define velocity. How is it different from speed?', 3, 'Motion in a Straight Line',
         'Velocity is the rate of change of displacement with time. It is a vector quantity with direction, while speed is the rate of change of distance and is a scalar quantity.',
         'displacement per unit time, velocity is a vector, speed is a scalar, direction matters'),
        (2, "State Newton's second law of motion and write its formula.", 5, 'Laws of Motion',
         'The rate of change of momentum of a body is directly proportional to the applied force and takes place in the direction of the force. F = ma.',
         'rate of change of momentum, force proportional to acceleration, F = ma, direction of force'),
        (3, 'What is work done? When is the work done by a force zero?', 5, 'Work, Energy and Power',
         'Work done is the product of force and displacement in the direction of force, W = F d cos(theta). It is zero when there is no displacement or when the force is perpendicular to the displacement.',
         'force times displacement, W = F d cos theta, zero when no displacement, zero when force is perpendicular, unit joule'),
    ]),
    '12 A': ('Physical Chemistry Homework 1', 'Answer each question in 3 to 5 lines.', [
        (1, 'What is molarity? Write its formula and unit.', 3, 'Solutions',
         'Molarity is the number of moles of solute dissolved per litre of solution. M = moles of solute / volume of solution in litres. Its unit is mol/L.',
         'moles of solute, per litre of solution, formula, unit mol per litre'),
        (2, 'What is the rate of a chemical reaction? Name two factors that affect it.', 5, 'Chemical Kinetics',
         'The rate of reaction is the change in concentration of a reactant or product per unit time. It depends on factors such as concentration, temperature, catalyst and surface area.',
         'change in concentration per unit time, concentration, temperature, catalyst, surface area'),
        (3, 'Explain the working of an electrolytic cell. What happens at the anode and the cathode?', 5, 'Electrochemistry',
         'An electrolytic cell uses electrical energy to bring about a non-spontaneous chemical reaction. Oxidation takes place at the anode and reduction takes place at the cathode.',
         'electrical energy to chemical change, non-spontaneous reaction, oxidation at anode, reduction at cathode, electrolyte'),
    ]),
}


class Command(BaseCommand):
    help = 'Create demo classes, subjects, topics, homework and questions.'

    def handle(self, *args, **options):
        password = os.environ.get('SEED_PASSWORD', 'demo@12345')

        def get_user(username, role):
            user, created = User.objects.get_or_create(username=username, defaults={'role': role})
            if created:
                user.set_password(password)
                user.save()
            return user

        teachers = {'11 A': get_user('teacher1', 'teacher'), '12 A': get_user('teacher2', 'teacher')}
        students = {
            '11 A': [get_user(f'student{i}', 'student') for i in range(1, 9)],
            '12 A': [get_user(f'student{i}', 'student') for i in range(9, 15)],
        }

        for class_name in ('11 A', '12 A'):
            classroom, _ = ClassRoom.objects.get_or_create(name=class_name)
            classroom.students.add(*students[class_name])

            subject, _ = Subject.objects.get_or_create(
                name=SUBJECTS[class_name], classroom=classroom,
                defaults={'teacher': teachers[class_name]})

            topics = {}
            for name in TOPICS[class_name]:
                topics[name], _ = Topic.objects.get_or_create(subject=subject, name=name)

            title, instructions, questions = HOMEWORK[class_name]
            homework, _ = Homework.objects.get_or_create(
                title=title, subject=subject,
                defaults={'instructions': instructions, 'is_published': True,
                          'due_date': timezone.now() + timedelta(days=7)})

            for order, text, marks, topic_name, model_answer, concepts in questions:
                Question.objects.update_or_create(
                    homework=homework, order=order,
                    defaults={'text': text, 'max_marks': marks, 'topic': topics[topic_name],
                              'model_answer': model_answer, 'expected_concepts': concepts})

        self.stdout.write(self.style.SUCCESS('Demo data ready.'))