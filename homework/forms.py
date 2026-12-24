from django import forms

from .models import Homework, Question, Subject, Topic


class BootstrapFormMixin:
    def style_fields(self):
        for field in self.fields.values():
            css = 'form-select' if isinstance(field.widget, forms.Select) else 'form-control'
            field.widget.attrs['class'] = css


class HomeworkForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Homework
        fields = ['title', 'instructions', 'subject', 'due_date']
        widgets = {
            'instructions': forms.Textarea(attrs={'rows': 3}),
            'due_date': forms.DateTimeInput(attrs={'type': 'datetime-local'},
                                            format='%Y-%m-%dT%H:%M'),
        }

    def __init__(self, *args, teacher, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['subject'].queryset = Subject.objects.filter(teacher=teacher)
        self.fields['due_date'].input_formats = ['%Y-%m-%dT%H:%M']
        self.style_fields()


class QuestionForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Question
        fields = ['text', 'max_marks', 'topic', 'model_answer', 'expected_concepts']
        widgets = {
            'text': forms.Textarea(attrs={'rows': 2}),
            'model_answer': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, subject, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['topic'].queryset = Topic.objects.filter(subject=subject)
        self.style_fields()