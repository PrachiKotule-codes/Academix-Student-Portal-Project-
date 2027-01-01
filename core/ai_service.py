"""
All AI code lives in this ONE module, so the provider can be changed
without touching the rest of Academix.

Rule: AI only SUGGESTS. A teacher reviews/edits/approves before anything
is released to a student. No student name is ever sent to the AI -
only the question, model answer, expected concepts and answer text.

If GEMINI_API_KEY is set in .env, Gemini is used. Otherwise (or if the
API fails / quota ends) a keyword-matching fallback produces exactly
the same output format, so the demo never breaks.
"""
import json
import re
import urllib.request
from decimal import Decimal

from django.conf import settings

LEVELS = ('understood', 'partial', 'not_understood')


def _keyword_fallback(question, answer_text, is_exam):
    answer = (answer_text or '').lower()
    covered, missing = [], []
    for concept in question.concepts_list:
        words = [w for w in re.findall(r'[a-z0-9]+', concept.lower()) if len(w) > 2]
        hit = concept.lower() in answer or (words and all(w in answer for w in words))
        (covered if hit else missing).append(concept)
    total = len(covered) + len(missing)
    ratio = len(covered) / total if total else 0
    if not answer.strip():
        level, mistake = 'not_understood', 'No answer attempted'
    elif ratio >= 0.75:
        level, mistake = 'understood', 'None - concept clear'
    elif ratio >= 0.4:
        level, mistake = 'partial', 'Incomplete explanation'
    else:
        level, mistake = 'not_understood', 'Missing key concept'
    if missing and level != 'understood':
        feedback = (f'Good attempt. You covered: {", ".join(covered) or "the basics"}. '
                    f'Now revise: {", ".join(missing)} - these were missing in your answer.')
    else:
        feedback = 'Well done - your answer covers the expected concepts clearly.'
    confidence = round(min(0.95, 0.45 + ratio * 0.4 + min(len(answer) / 800, 0.1)), 2)
    result = {
        'concepts_covered': covered, 'concepts_missing': missing,
        'mistake_category': mistake, 'feedback': feedback,
        'level': level, 'confidence': confidence, 'source': 'keyword-fallback',
    }
    if is_exam:
        result['suggested_marks'] = float(
            (Decimal(str(ratio)) * question.max_marks).quantize(Decimal('0.5')))
    return result


def _gemini(question, answer_text, is_exam):
    prompt = (
        'You are evaluating a school student answer. Reply with ONLY valid JSON, '
        'no markdown, with keys: concepts_covered (list), concepts_missing (list), '
        'mistake_category (short string), feedback (2 short sentences for the student), '
        'level (one of understood/partial/not_understood), confidence (0 to 1)'
        + (', suggested_marks (number)' if is_exam else '') + '.\n'
        f'Question: {question.text}\nModel answer: {question.model_answer}\n'
        f'Expected concepts: {question.expected_concepts}\n'
        + (f'Maximum marks: {question.max_marks}\n' if is_exam else '')
        + f'Student answer: {answer_text}'
    )
    url = (f'https://generativelanguage.googleapis.com/v1beta/models/'
           f'{settings.GEMINI_MODEL}:generateContent?key={settings.GEMINI_API_KEY}')
    body = json.dumps({'contents': [{'parts': [{'text': prompt}]}]}).encode()
    req = urllib.request.Request(url, data=body, headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = json.loads(resp.read())
    text = data['candidates'][0]['content']['parts'][0]['text']
    text = re.sub(r'^```(json)?|```$', '', text.strip(), flags=re.M).strip()
    result = json.loads(text)
    # Validate shape; raise (and fall back) if anything is off
    assert result['level'] in LEVELS
    assert isinstance(result['concepts_covered'], list)
    assert isinstance(result['concepts_missing'], list)
    result['confidence'] = max(0.0, min(1.0, float(result.get('confidence', 0.7))))
    if is_exam and result.get('suggested_marks') is not None:
        result['suggested_marks'] = max(0.0, min(float(question.max_marks),
                                                 float(result['suggested_marks'])))
    result['source'] = 'gemini'
    return result


def evaluate_answer(question, answer_text, is_exam=False):
    """Return a suggestion dict. Never raises: falls back to keywords."""
    answer_text = (answer_text or '')[:8000]  # keep AI request small and safe
    if getattr(settings, 'GEMINI_API_KEY', ''):
        for _attempt in range(2):  # retry once on malformed reply
            try:
                return _gemini(question, answer_text, is_exam)
            except Exception:
                continue
    return _keyword_fallback(question, answer_text, is_exam)


def apply_suggestion(answer, suggestion):
    answer.ai_concepts_covered = ', '.join(suggestion.get('concepts_covered', []))
    answer.ai_concepts_missing = ', '.join(suggestion.get('concepts_missing', []))
    answer.ai_mistake_category = suggestion.get('mistake_category', '')[:120]
    answer.ai_feedback = (suggestion.get('feedback') or '')[:1000]
    answer.ai_level = suggestion.get('level', '')
    answer.ai_confidence = suggestion.get('confidence')
    marks = suggestion.get('suggested_marks')
    answer.ai_suggested_marks = Decimal(str(marks)) if marks is not None else None
    # Pre-fill teacher fields with the suggestion; teacher edits before approving
    answer.final_feedback = answer.ai_feedback
    answer.final_level = answer.ai_level
    answer.final_marks = answer.ai_suggested_marks
    answer.save()
