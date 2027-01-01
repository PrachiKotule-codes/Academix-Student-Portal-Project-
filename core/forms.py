from django import forms
from django.forms import inlineformset_factory
from .models import Assessment, Doubt, Question, Resource

INPUT = 'form-control'
SELECT = 'form-select'


class AssessmentForm(forms.ModelForm):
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
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Homework has no marks and the field is hidden on that form,
        # so it must never be required. Exams are checked in the view.
        self.fields['max_marks'].required = False
        # No initial value: the model default (0) would make blank extra
        # question forms look "changed" and fail validation.
        self.fields['max_marks'].initial = None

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
