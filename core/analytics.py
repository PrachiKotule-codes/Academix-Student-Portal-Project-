"""Analytics are plain Python over TEACHER-APPROVED (released) answers.
Numbers always come from code, never from the AI's guess."""
from collections import Counter, defaultdict

from .models import Answer, Submission, User

WEAK_LEVELS = ('partial', 'not_understood')
CLASS_GAP_PERCENT = 40  # topic is a class gap if >=40% of students are weak


def released_answers(subject=None, student=None):
    qs = Answer.objects.filter(submission__status=Submission.Status.RELEASED)
    if subject:
        qs = qs.filter(question__topic__subject=subject)
    if student:
        qs = qs.filter(submission__student=student)
    return qs.select_related('question__topic', 'submission__student')


def topic_stats(subject):
    """Per topic: answers, students needing support, weak %, class-gap flag."""
    per_topic = defaultdict(lambda: {'answers': 0, 'weak_students': set(), 'students': set()})
    for a in released_answers(subject=subject):
        t = per_topic[a.question.topic]
        t['answers'] += 1
        t['students'].add(a.submission.student_id)
        if a.final_level in WEAK_LEVELS:
            t['weak_students'].add(a.submission.student_id)
    rows = []
    for topic, d in per_topic.items():
        n_students = len(d['students'])
        weak = len(d['weak_students'])
        pct = round(weak / n_students * 100) if n_students else 0
        rows.append({'topic': topic, 'answers': d['answers'], 'students': n_students,
                     'weak_students': weak, 'weak_percent': pct,
                     'is_class_gap': pct >= CLASS_GAP_PERCENT and d['answers'] >= 2})
    return sorted(rows, key=lambda r: (-r['weak_percent'], -r['answers']))


def common_mistakes(subject):
    counter = Counter()
    for a in released_answers(subject=subject):
        m = (a.ai_mistake_category or '').strip()
        if m and not m.lower().startswith('none'):
            counter[m] += 1
    # Stable order for reports: most common first, then A-Z for equal counts.
    return sorted(counter.items(), key=lambda item: (-item[1], item[0].lower()))[:8]


def heatmap(subject):
    """Students (rows) x topics (columns); worst approved level per cell."""
    topics = list(subject.topics.all())
    students = list(User.objects.filter(role=User.Role.STUDENT,
                                        classroom=subject.classroom).order_by('first_name'))
    rank = {'understood': 0, 'partial': 1, 'not_understood': 2}
    worst = {}
    for a in released_answers(subject=subject):
        key = (a.submission.student_id, a.question.topic_id)
        if key not in worst or rank.get(a.final_level, 0) > rank.get(worst[key], 0):
            worst[key] = a.final_level
    rows = []
    for s in students:
        cells = [{'level': worst.get((s.id, t.id), ''),
                  'label': {'understood': 'OK', 'partial': 'Partial',
                            'not_understood': 'Weak'}.get(worst.get((s.id, t.id), ''), '-')}
                 for t in topics]
        weak_count = sum(1 for c in cells if c['level'] in WEAK_LEVELS)
        rows.append({'student': s, 'cells': cells, 'weak_count': weak_count,
                     'classroom': subject.classroom})
    return topics, rows


def student_topic_summary(student):
    per_topic = defaultdict(lambda: {'answers': 0, 'weak': 0})
    for a in released_answers(student=student):
        d = per_topic[a.question.topic]
        d['answers'] += 1
        if a.final_level in WEAK_LEVELS:
            d['weak'] += 1
    rows = []
    for topic, d in per_topic.items():
        strength = round((d['answers'] - d['weak']) / d['answers'] * 100) if d['answers'] else 0
        rows.append({'topic': topic, 'answers': d['answers'],
                     'weak': d['weak'], 'strength': strength})
    return sorted(rows, key=lambda r: r['strength'])
