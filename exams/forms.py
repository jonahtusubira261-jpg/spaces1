# exams/forms.py

from django import forms
from .models import ExamSet, Question, Answer, Grading, Correction, ExamSection
from trends.models import Subject, Topic
from .constants import QUESTION_TYPE_MCQ, QUESTION_TYPE_TEXT, EXAM_SET_TYPE_PREMIUM
import json


class ExamSetForm(forms.ModelForm):
    """Form for creating/editing exam sets"""
    
    class Meta:
        model = ExamSet
        fields = ['title', 'description', 'subject', 'topic', 'set_type',
                  'credits_required', 'duration_minutes', 'is_active', 'reward_eligible']
        widgets = {
            'description': forms.Textarea(attrs={'rows': 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['credits_required'].required = False
        self.fields['topic'].required = False

    def clean(self):
        cleaned_data = super().clean()
        set_type = cleaned_data.get('set_type')
        credits_required = cleaned_data.get('credits_required', 0)

        if set_type == EXAM_SET_TYPE_PREMIUM:
            if credits_required is None or credits_required <= 0:
                self.add_error('credits_required', 'Premium exams require a positive credit value.')
        else:
            cleaned_data['credits_required'] = 0

        return cleaned_data


class MCQQuestionForm(forms.ModelForm):
    """Form for creating/editing MCQ questions"""
    
    choices = forms.CharField(
        widget=forms.HiddenInput(),
        required=False
    )
    correct_choice = forms.CharField(
        max_length=1,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'})
    )

    class Meta:
        model = Question
        fields = ['text', 'points', 'order', 'section_order', 'part', 'difficulty']
        widgets = {
            'text': forms.Textarea(attrs={'rows': 4, 'class': 'w-full px-4 py-3 border rounded-xl'}),
            'points': forms.NumberInput(attrs={'class': 'w-full px-4 py-3 border rounded-xl', 'min': 1}),
            'order': forms.NumberInput(attrs={'class': 'w-full px-4 py-3 border rounded-xl', 'min': 1}),
            'section_order': forms.NumberInput(attrs={'class': 'w-full px-4 py-3 border rounded-xl', 'min': 1}),
            'part': forms.TextInput(attrs={'class': 'w-full px-4 py-3 border rounded-xl', 'maxlength': 5}),
            'difficulty': forms.Select(attrs={'class': 'w-full px-4 py-3 border rounded-xl'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            if self.instance.choices:
                self.initial['choices'] = json.dumps(self.instance.choices)
            if self.instance.correct_choice:
                self.initial['correct_choice'] = self.instance.correct_choice
        self.fields['correct_choice'].required = False
        self.fields['section_order'].required = False
        self.fields['section_order'].initial = 1
        self.fields['part'].required = False

    def clean_choices(self):
        data = self.cleaned_data['choices']
        if not data:
            return []
        
        try:
            choices = json.loads(data)
            if not isinstance(choices, list):
                raise forms.ValidationError("Choices must be a list")
            
            if len(choices) < 2:
                raise forms.ValidationError("At least two choices are required")
            
            for choice in choices:
                if 'letter' not in choice or 'text' not in choice:
                    raise forms.ValidationError("Each choice must have 'letter' and 'text' properties")
                if not choice['text'].strip():
                    raise forms.ValidationError("Choice text cannot be empty")
            
            return choices
        except json.JSONDecodeError:
            raise forms.ValidationError("Invalid choices format")

    def clean_correct_choice(self):
        data = self.cleaned_data.get('correct_choice', '')
        choices = self.cleaned_data.get('choices', [])
        
        if choices and not data:
            raise forms.ValidationError("Please select the correct answer")
        
        if choices and data:
            choice_letters = [c['letter'] for c in choices]
            if data not in choice_letters:
                raise forms.ValidationError("Correct choice must be one of the provided options")
        
        return data

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.question_type = QUESTION_TYPE_MCQ
        instance.choices = self.cleaned_data.get('choices', [])
        instance.correct_choice = self.cleaned_data.get('correct_choice', '')
        
        if commit:
            instance.save()
        return instance


# exams/forms.py

class TextQuestionForm(forms.ModelForm):
    class Meta:
        model = Question
        fields = [
            'text', 'points', 'order', 'section_order', 'part', 'difficulty',
            'grading_type', 'reference_answer', 'acceptable_answers',
            'key_points', 'required_items', 'points_per_item', 'minimum_points_to_pass',
            'max_length'
        ]
        widgets = {
            'text': forms.Textarea(attrs={'rows': 4}),
            'reference_answer': forms.Textarea(attrs={'rows': 4}),
            'acceptable_answers': forms.Textarea(attrs={
                'rows': 4,
                'placeholder': 'Enter one answer per line'
            }),
            'key_points': forms.Textarea(attrs={
                'rows': 4,
                'placeholder': 'Format: Point description | points\nExample: Hitler invaded Poland | 2'
            }),
            'required_items': forms.Textarea(attrs={
                'rows': 4,
                'placeholder': 'Enter one required item per line'
            }),
        }
    
    def clean_acceptable_answers(self):
        """Convert textarea input to JSON list"""
        data = self.cleaned_data['acceptable_answers']
        if isinstance(data, str):
            # Split by lines and clean
            lines = [line.strip() for line in data.split('\n') if line.strip()]
            return lines
        return data
    
    def clean_key_points(self):
        """Convert textarea input to JSON list of dicts"""
        data = self.cleaned_data['key_points']
        if isinstance(data, str):
            key_points = []
            for line in data.split('\n'):
                line = line.strip()
                if not line:
                    continue
                
                # Parse "description | points" format
                if '|' in line:
                    desc, pts = line.split('|', 1)
                    key_points.append({
                        'point': desc.strip(),
                        'points': int(pts.strip())
                    })
                else:
                    # Default 1 point
                    key_points.append({
                        'point': line,
                        'points': 1
                    })
            return key_points
        return data
    
    def clean_required_items(self):
        """Convert textarea input to list"""
        data = self.cleaned_data['required_items']
        if isinstance(data, str):
            items = [line.strip() for line in data.split('\n') if line.strip()]
            return items
        return data

class AnswerForm(forms.ModelForm):
    """Form for students to submit answers during exam"""
    
    class Meta:
        model = Answer
        fields = ['mcq_answer', 'text_answer']
        widgets = {
            'mcq_answer': forms.RadioSelect(attrs={'class': 'mr-2'}),
            'text_answer': forms.Textarea(attrs={
                'rows': 6,
                'class': 'w-full px-4 py-3 border rounded-xl focus:ring-2 focus:ring-blue-500 font-mono'
            }),
        }

    def __init__(self, *args, **kwargs):
        self.question = kwargs.pop('question', None)
        super().__init__(*args, **kwargs)
        
        if self.question:
            if self.question.question_type == QUESTION_TYPE_MCQ:
                self.fields['mcq_answer'].required = True
                self.fields['text_answer'].widget = forms.HiddenInput()
                
                # Create choices from question.choices
                if self.question.choices:
                    choices = [(choice['letter'], f"{choice['letter']}. {choice['text']}") 
                              for choice in self.question.choices]
                    self.fields['mcq_answer'].widget = forms.RadioSelect(choices=choices)
                    self.fields['mcq_answer'].widget.attrs.update({'class': 'mr-2'})
            
            else:  # TEXT question
                self.fields['text_answer'].required = True
                self.fields['mcq_answer'].widget = forms.HiddenInput()
                
                # Add maxlength attribute if specified
                if self.question.max_length:
                    self.fields['text_answer'].widget.attrs['maxlength'] = self.question.max_length


class GradingForm(forms.ModelForm):
    """Form for teachers to grade answers"""
    
    class Meta:
        model = Grading
        fields = ['is_correct', 'feedback']
        widgets = {
            'is_correct': forms.RadioSelect(choices=[
                (True, '✓ Correct'),
                (False, '✗ Incorrect')
            ]),
            'feedback': forms.Textarea(attrs={
                'rows': 3,
                'class': 'w-full px-4 py-3 border rounded-xl',
                'placeholder': 'Provide feedback to the student...'
            }),
        }


class CorrectionForm(forms.ModelForm):
    """Form for adding corrections/explanations to questions"""
    
    class Meta:
        model = Correction
        fields = ['explanation']
        widgets = {
            'explanation': forms.Textarea(attrs={
                'rows': 4,
                'class': 'w-full px-4 py-3 border rounded-xl'
            }),
        }


class ExamSectionForm(forms.ModelForm):
    """Form for creating/editing exam sections"""
    
    class Meta:
        model = ExamSection
        fields = ['letter', 'name', 'instructions', 'order']
        widgets = {
            'letter': forms.TextInput(attrs={
                'class': 'w-full px-4 py-3 border rounded-xl',
                'maxlength': 1,
                'placeholder': 'A'
            }),
            'name': forms.TextInput(attrs={
                'class': 'w-full px-4 py-3 border rounded-xl',
                'placeholder': 'e.g., Multiple Choice'
            }),
            'instructions': forms.Textarea(attrs={
                'rows': 3,
                'class': 'w-full px-4 py-3 border rounded-xl',
                'placeholder': 'Instructions for this section...'
            }),
            'order': forms.NumberInput(attrs={
                'class': 'w-full px-4 py-3 border rounded-xl',
                'min': 1
            }),
        }