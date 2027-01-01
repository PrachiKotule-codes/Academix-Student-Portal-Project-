from django import forms
from django.forms import inlineformset_factory
from .models import Assessment, Doubt, Question, Resource, Subject, Topic

INPUT = 'form-control'
SELECT = 'form-select'


class AssessmentForm(forms.ModelForm):
    def __init__(self, *args, subjects=None, **kwargs):
        super().__init__(*args, **kwargs)
        if subjects is not None:
            self.fields['subject'].queryset = subjects
            self.fields['subject'].label_from_instance = lambda s: f'{s.classroom} · {s.name}'

    def clean_title(self):
        title = (self.cleaned_data.get('title') or '').strip()
        if len(title) < 3:
            raise forms.ValidationError('Title is too short.')
        return title

    def clean_duration_minutes(self):
        minutes = self.cleaned_data.get('duration_minutes')
        if minutes and not 5 <= minutes <= 300:
            raise forms.ValidationError('Duration must be between 5 and 300 minutes.')
        return minutes

    class Meta:
        model = Assessment
        fields = ['title', 'subject', 'instructions', 'due_date', 'duration_minutes', 'status']
        widgets = {
            'title': forms.TextInput(attrs={'class': INPUT, 'placeholder': 'e.g. Laws of Motion - Homework 3'}),
            'subject': forms.Select(attrs={'class': SELECT}),
            'instructions': forms.Textarea(attrs={'class': INPUT, 'rows': 2}),
            'due_date': forms.DateTimeInput(attrs={'class': INPUT, 'type': 'datetime-local'}),
            'duration_minutes': forms.NumberInput(attrs={'class': INPUT, 'placeholder': 'Exams only'}),
            'status': forms.Select(attrs={'class': SELECT}),
        }


class QuestionForm(forms.ModelForm):
    new_topic = forms.CharField(required=False, max_length=120,
        label='Or type a new topic / lesson',
        widget=forms.TextInput(attrs={'class': INPUT,
            'placeholder': 'Type new topic name (saved in database)'}))

    def __init__(self, *args, subjects=None, **kwargs):
        super().__init__(*args, **kwargs)
        if subjects is not None:
            topics = Topic.objects.filter(subject__in=subjects).select_related(
                'subject__classroom').order_by('subject__classroom__name', 'subject__name', 'order', 'name')
            self.fields['topic'].queryset = topics
            groups = {}
            for t in topics:
                groups.setdefault(f'{t.subject.classroom} · {t.subject.name}', []).append((t.pk, t.name))
            self.fields['topic'].choices = [('', 'Choose topic / lesson')] + [
                (label, choices) for label, choices in groups.items()]
        # Homework has no marks and the field is hidden on that form,
        # so it must never be required. Exams are checked in the view.
        self.fields['max_marks'].required = False
        # No initial value: the model default (0) would make blank extra
        # question forms look "changed" and fail validation.
        self.fields['max_marks'].initial = None
        self.fields['topic'].required = False

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('text') and not cleaned.get('topic') and not (cleaned.get('new_topic') or '').strip():
            self.add_error('topic', 'Choose a topic or type a new topic name.')
        return cleaned

    def clean_max_marks(self):
        return self.cleaned_data.get('max_marks') or 0

    class Meta:
        model = Question
        fields = ['topic', 'text', 'model_answer', 'expected_concepts', 'max_marks']
        widgets = {
            'topic': forms.Select(attrs={'class': SELECT}),
            'text': forms.Textarea(attrs={'class': INPUT, 'rows': 2}),
            'model_answer': forms.Textarea(attrs={'class': INPUT, 'rows': 2}),
            'expected_concepts': forms.TextInput(attrs={'class': INPUT,
                                                        'placeholder': 'mass, weight, gravity'}),
            'max_marks': forms.NumberInput(attrs={'class': INPUT, 'step': '0.5'}),
        }


QuestionFormSet = inlineformset_factory(Assessment, Question, form=QuestionForm,
                                        extra=3, can_delete=True)


class ResourceForm(forms.ModelForm):
    def __init__(self, *args, subjects=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['link'].required = False
        self.fields['file'].required = False
        self.fields['topic'].required = False
        self.fields['description'].required = False
        if subjects is not None:
            self.fields['subject'].queryset = subjects
            self.fields['subject'].label_from_instance = lambda s: f'{s.classroom} · {s.name}'
            topics = Topic.objects.filter(subject__in=subjects).select_related(
                'subject__classroom').order_by('subject__classroom__name', 'subject__name', 'order', 'name')
            self.fields['topic'].queryset = topics
            groups = {}
            for t in topics:
                groups.setdefault(f'{t.subject.classroom} · {t.subject.name}', []).append((t.pk, t.name))
            self.fields['topic'].choices = [('', 'No specific topic')] + [
                (label, choices) for label, choices in groups.items()]

    def clean(self):
        cleaned = super().clean()
        subject, topic = cleaned.get('subject'), cleaned.get('topic')
        if subject and topic and topic.subject_id != subject.id:
            self.add_error('topic', 'This topic belongs to a different class/subject. Choose a topic from the selected subject.')
        return cleaned

    def clean_link(self):
        link = (self.cleaned_data.get('link') or '').strip()
        if link and not link.startswith(('http://', 'https://')):
            raise forms.ValidationError('Link must start with http:// or https://')
        return link

    class Meta:
        model = Resource
        fields = ['title', 'type', 'subject', 'topic', 'description', 'link', 'file']
        widgets = {f: forms.TextInput(attrs={'class': INPUT}) for f in ('title', 'link')}
        widgets.update({'type': forms.Select(attrs={'class': SELECT}),
                        'subject': forms.Select(attrs={'class': SELECT}),
                        'topic': forms.Select(attrs={'class': SELECT}),
                        'description': forms.Textarea(attrs={'class': INPUT, 'rows': 2}),
                        'file': forms.FileInput(attrs={'class': INPUT})})


class DoubtForm(forms.ModelForm):
    def __init__(self, *args, subjects=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['topic'].required = False
        if subjects is not None:
            self.fields['subject'].queryset = subjects
            self.fields['subject'].label_from_instance = lambda s: f'{s.classroom} · {s.name}'
            topics = Topic.objects.filter(subject__in=subjects).select_related(
                'subject__classroom').order_by('subject__classroom__name', 'subject__name', 'order', 'name')
            self.fields['topic'].queryset = topics
            groups = {}
            for t in topics:
                groups.setdefault(f'{t.subject.classroom} · {t.subject.name}', []).append((t.pk, t.name))
            self.fields['topic'].choices = [('', 'No specific topic')] + [
                (label, choices) for label, choices in groups.items()]

    def clean(self):
        cleaned = super().clean()
        subject, topic = cleaned.get('subject'), cleaned.get('topic')
        if subject and topic and topic.subject_id != subject.id:
            self.add_error('topic', 'This topic belongs to a different class/subject.')
        return cleaned

    def clean_question(self):
        question = (self.cleaned_data.get('question') or '').strip()
        if len(question) < 10:
            raise forms.ValidationError('Please write your doubt in a little more detail.')
        return question

    class Meta:
        model = Doubt
        fields = ['subject', 'topic', 'title', 'question']
        widgets = {'subject': forms.Select(attrs={'class': SELECT}),
                   'topic': forms.Select(attrs={'class': SELECT}),
                   'title': forms.TextInput(attrs={'class': INPUT}),
                   'question': forms.Textarea(attrs={'class': INPUT, 'rows': 3})}
