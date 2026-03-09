import json
from django.shortcuts import render, redirect, get_object_or_404
from django.views import View
from django.views.generic import ListView, CreateView, UpdateView, DetailView
from django.urls import reverse
from django.utils import timezone
from django.http import JsonResponse
from django.db import transaction
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from .models import *
from .forms import (
    ExamSetForm, MCQQuestionForm, TextQuestionForm,
    AnswerForm, GradingForm, CorrectionForm
)
from .services.redis_service import redis_service
from trends.models import User
from django.utils import timezone
from django.db.models import Count, Q
from .constants import QUESTION_TYPE_MCQ, QUESTION_TYPE_TEXT


class ExamSetListView(LoginRequiredMixin, ListView):
    model = ExamSet
    template_name = 'exams/exam_set_list.html'
    context_object_name = 'exam_sets'

    def get_queryset(self):
        if self.request.user.profile.role == 'setter':
            return ExamSet.objects.filter(creator=self.request.user)
        return ExamSet.objects.filter(is_active=True)


def exam_set_create(request):
    if request.method == 'POST':
        form = ExamSetForm(request.POST)
        if form.is_valid():
            instance = form.save(commit=False)
            instance.creator = request.user
            instance.save()
            form.save_m2m()
            return redirect('exams:exam_set_detail', pk=instance.pk)
        else:
            print("Form errors:", form.errors)
    else:
        form = ExamSetForm()
    return render(request, 'exams/exam_set_form.html', {'form': form})


class ExamSetUpdateView(LoginRequiredMixin, UpdateView):
    model = ExamSet
    form_class = ExamSetForm
    template_name = 'exams/exam_set_form.html'

    def get_success_url(self):
        return reverse('exams:exam_set_detail', kwargs={'pk': self.object.pk})


class ExamSetDetailView(LoginRequiredMixin, DetailView):
    model = ExamSet
    template_name = 'exams/exam_set_detail.html'
    context_object_name = 'exam_set'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        exam_set = self.object
        context['mcq_count'] = exam_set.questions.filter(question_type=QUESTION_TYPE_MCQ).count()
        context['text_count'] = exam_set.questions.filter(question_type=QUESTION_TYPE_TEXT).count()
        
        if self.request.user.is_authenticated:
            first_attempt = ExamAttempt.objects.filter(
                user=self.request.user,
                exam_set=exam_set,
                is_first_attempt=True
            ).first()
            context['has_first_attempt'] = bool(first_attempt)
            context['practice_attempts_count'] = ExamAttempt.objects.filter(
                user=self.request.user,
                exam_set=exam_set,
                is_first_attempt=False
            ).count()
        return context


class QuestionCreateView(LoginRequiredMixin, CreateView):
    template_name = 'exams/question_form.html'

    def get_form_class(self):
        question_type = self.request.GET.get('type')
        if question_type == QUESTION_TYPE_MCQ:
            return MCQQuestionForm
        return TextQuestionForm

    def get_template_names(self):
        question_type = self.request.GET.get('type')
        if question_type == QUESTION_TYPE_MCQ:
            return ['exams/mcq_question_form.html']
        return ['exams/text_question_form.html']

    def form_valid(self, form):
        form.instance.exam_set = get_object_or_404(ExamSet, pk=self.kwargs['exam_set_id'])
        form.instance.created_by = self.request.user
        return super().form_valid(form)

    def get_success_url(self):
        return reverse('exams:exam_set_detail', kwargs={'pk': self.kwargs['exam_set_id']})

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['exam_set'] = get_object_or_404(ExamSet, pk=self.kwargs['exam_set_id'])
        return context


class QuestionUpdateView(LoginRequiredMixin, UpdateView):
    model = Question
    template_name = 'exams/question_form.html'

    def get_form_class(self):
        if self.object.question_type == QUESTION_TYPE_MCQ:
            return MCQQuestionForm
        return TextQuestionForm

    def get_template_names(self):
        if self.object.question_type == QUESTION_TYPE_MCQ:
            return ['exams/mcq_question_form.html']
        return ['exams/text_question_form.html']

    def get_success_url(self):
        return reverse('exams:exam_set_detail', kwargs={'pk': self.object.exam_set.id})


class ExamAttemptStartView(LoginRequiredMixin, View):
    """
    Start a new exam attempt.
    First attempts have strict rules (timer, auto-submit, browser tracking).
    Practice attempts are unrestricted.
    """
    def get(self, request, pk):
        exam_set = get_object_or_404(ExamSet, pk=pk)
        
        # Check if this is the first attempt
        any_attempt_exists = ExamAttempt.objects.filter(
            user=request.user,
            exam_set=exam_set
        ).exists()
        
        is_first_attempt = not any_attempt_exists
        
        # Premium check only for first attempts
        if is_first_attempt and exam_set.set_type == 'PREMIUM' and request.user.credits < exam_set.credits_required:
            messages.warning(request, "You don't have enough credits to take this exam")
            return redirect('exams:exam_set_detail', pk=pk)
        
        # Create the attempt
        start_time = timezone.now()
        attempt = ExamAttempt.objects.create(
            user=request.user,
            exam_set=exam_set,
            is_first_attempt=is_first_attempt,
            start_time=start_time
        )
        
        # Initial Redis data
        redis_data = {
            'user_id': str(request.user.id),
            'exam_set_id': str(exam_set.id),
            'start_time': str(start_time.timestamp()),
            'browser_leaves': '0',
            'is_first_attempt': str(is_first_attempt),
            'current_question': '0'
        }
        
        # Cache settings differ based on attempt type
        if is_first_attempt:
            # First attempt: cache with expiry equal to exam duration + buffer
            redis_service.cache_attempt_state(
                str(attempt.id),
                redis_data,
                exam_set.duration_minutes * 60 + 300  # duration + 5 min buffer
            )
            # Schedule auto-submit for first attempts
            redis_service.schedule_auto_submit(
                str(attempt.id),
                exam_set.duration_minutes
            )
            messages.info(request, "This is your first attempt - you have strict time limits and browser monitoring.")
        else:
            # Practice attempt: cache indefinitely (7 days)
            redis_service.cache_attempt_state(
                str(attempt.id),
                redis_data,
                7 * 24 * 60 * 60  # 7 days
            )
            messages.info(request, "Practice mode - take your time, no restrictions!")
        
        return redirect('exams:exam_interface', pk=attempt.id)


class ExamInterfaceView(LoginRequiredMixin, View):
    """
    View for taking an exam attempt.
    First attempts have strict rules, practice attempts are unrestricted.
    """
    
    def get(self, request, pk):
        """Display the current question for the attempt"""
        attempt = get_object_or_404(ExamAttempt, pk=pk, user=request.user)
        
        # Check if attempt is still in progress
        if attempt.status != 'IN_PROGRESS':
            return redirect('exams:exam_result', pk=attempt.id)
        
        # Get questions and current state
        questions = list(attempt.exam_set.questions.order_by('order'))
        total_questions = len(questions)
        
        # Get current question index from Redis
        redis_data = redis_service.get_attempt_state(str(attempt.id)) or {}
        current_index = int(redis_data.get('current_question', 0))
        
        # Handle direct navigation via URL parameter
        if 'go_to' in request.GET:
            go_to = int(request.GET.get('go_to'))
            if 0 <= go_to < total_questions:
                current_index = go_to
                redis_data['current_question'] = str(current_index)
                redis_service.cache_attempt_state(str(attempt.id), redis_data)
        
        # Ensure index is valid
        if current_index >= total_questions:
            current_index = total_questions - 1
        elif current_index < 0:
            current_index = 0
        
        question = questions[current_index]
        
        # Get existing answer if any
        try:
            existing_answer = Answer.objects.get(attempt=attempt, question=question)
            form = AnswerForm(question=question, instance=existing_answer)
        except Answer.DoesNotExist:
            form = AnswerForm(question=question)
        
        # Calculate time information based on attempt type
        if attempt.is_first_attempt:
            # First attempt: show countdown timer
            time_remaining_seconds = attempt.time_remaining
            minutes = time_remaining_seconds // 60
            seconds = time_remaining_seconds % 60
            time_remaining_display = f"{minutes}:{seconds:02d}"
            time_elapsed_display = None
            time_elapsed_seconds = 0
        else:
            # Practice attempt: show elapsed time
            time_remaining_seconds = None
            time_remaining_display = None
            elapsed_seconds = int((timezone.now() - attempt.start_time).total_seconds())
            elapsed_minutes = elapsed_seconds // 60
            elapsed_seconds_remainder = elapsed_seconds % 60
            time_elapsed_display = f"{elapsed_minutes}:{elapsed_seconds_remainder:02d}"
            time_elapsed_seconds = elapsed_seconds
        
        # Calculate progress
        progress_percent = int((current_index / total_questions) * 100) if total_questions > 0 else 0
        
        # Get answered questions count
        answered_count = attempt.answers.values('question').distinct().count()
        unanswered_count = total_questions - answered_count
        
        # Get indices of answered questions for navigation highlighting
        answered_indices = []
        for i, q in enumerate(questions):
            if attempt.answers.filter(question=q).exists():
                answered_indices.append(i)
        
        context = {
            'attempt': attempt,
            'question': question,
            'questions': questions,
            'current_index': current_index,
            'total_questions': total_questions,
            'form': form,
            'is_first_attempt': attempt.is_first_attempt,
            'progress_percent': progress_percent,
            'time_remaining_display': time_remaining_display,
            'time_remaining_seconds': time_remaining_seconds,
            'time_elapsed_display': time_elapsed_display,
            'time_elapsed_seconds': time_elapsed_seconds,
            'question_range': range(total_questions),
            'unanswered_count': unanswered_count,
            'answered_indices': answered_indices,
        }
        
        return render(request, 'exams/exam_interface.html', context)
    
    def post(self, request, pk):
        """Handle answer submission and navigation"""
        attempt = get_object_or_404(ExamAttempt, pk=pk, user=request.user)
        
        # Check if attempt is still in progress
        if attempt.status != 'IN_PROGRESS':
            return redirect('exams:exam_result', pk=attempt.id)
        
        # Handle browser leave tracking - ONLY for first attempts
        if request.POST.get('type') == 'browser_leave':
            if not attempt.is_first_attempt:
                return JsonResponse({'status': 'ignored', 'reason': 'practice mode'})
            
            redis_data = redis_service.get_attempt_state(str(attempt.id)) or {}
            leaves = int(redis_data.get('browser_leaves', 0)) + 1
            redis_service.cache_attempt_state(
                str(attempt.id),
                {**redis_data, 'browser_leaves': str(leaves)}
            )
            
            # Check if exceeded limit (only for first attempts)
            if leaves >= 3:
                # You could trigger auto-submit here if needed
                pass
            
            return JsonResponse({'status': 'leave recorded', 'count': leaves})
        
        # Get the question being answered
        question_id = request.POST.get('question_id')
        if not question_id:
            return redirect('exams:exam_interface', pk=attempt.id)
        
        question = get_object_or_404(Question, pk=question_id)
        
        # Validate and save answer
        form = AnswerForm(request.POST, question=question)
        
        if form.is_valid():
            # Save or update the answer
            Answer.objects.update_or_create(
                attempt=attempt,
                question=question,
                defaults={
                    'mcq_answer': form.cleaned_data.get('mcq_answer', ''),
                    'text_answer': form.cleaned_data.get('text_answer', '')
                }
            )
        
        # Get current state from Redis
        redis_data = redis_service.get_attempt_state(str(attempt.id)) or {}
        current_index = int(redis_data.get('current_question', 0))
        total_questions = attempt.exam_set.questions.count()
        
        # Handle navigation based on button clicked
        if 'go_to' in request.POST:
            # Direct navigation to specific question
            new_index = int(request.POST.get('go_to'))
            if 0 <= new_index < total_questions:
                redis_data['current_question'] = str(new_index)
                redis_service.cache_attempt_state(str(attempt.id), redis_data)
            
            return redirect('exams:exam_interface', pk=attempt.id)
        
        elif 'next' in request.POST:
            # Next button clicked
            if current_index < total_questions - 1:
                redis_data['current_question'] = str(current_index + 1)
                redis_service.cache_attempt_state(str(attempt.id), redis_data)
            
            return redirect('exams:exam_interface', pk=attempt.id)
        
        elif 'prev' in request.POST:
            # Previous button clicked
            if current_index > 0:
                redis_data['current_question'] = str(current_index - 1)
                redis_service.cache_attempt_state(str(attempt.id), redis_data)
            
            return redirect('exams:exam_interface', pk=attempt.id)
        
        elif 'submit' in request.POST:
            # Submit button clicked - go to submission page
            return redirect('exams:exam_submit', pk=attempt.id)
        
        # Default fallback - just reload the same page
        return redirect('exams:exam_interface', pk=attempt.id)

class ExamSubmitView(LoginRequiredMixin, View):
    """
    Submit an exam attempt.
    First attempts may go to grading queue, practice attempts are immediately complete.
    """
    def get(self, request, pk):
        attempt = get_object_or_404(ExamAttempt, pk=pk, user=request.user)
        
        # Don't allow if already submitted
        if attempt.status != 'IN_PROGRESS':
            return redirect('exams:exam_result', pk=attempt.id)
        
        total_questions = attempt.exam_set.questions.count()
        answered_questions = attempt.answers.values('question').distinct().count()
        unanswered_count = total_questions - answered_questions
        
        # Calculate time spent
        time_spent = (timezone.now() - attempt.start_time).seconds // 60
        
        context = {
            'attempt': attempt,
            'is_first_attempt': attempt.is_first_attempt,
            'answered_count': answered_questions,
            'unanswered_count': unanswered_count,
            'total_questions': total_questions,
            'time_spent': time_spent,
        }
        
        return render(request, 'exams/exam_submit.html', context)
    
    def post(self, request, pk):
        attempt = get_object_or_404(ExamAttempt, pk=pk, user=request.user)
        
        # Don't allow if already submitted
        if attempt.status != 'IN_PROGRESS':
            return redirect('exams:exam_result', pk=attempt.id)
        
        is_auto_submit = 'auto_submit' in request.POST
        
        # Mark as submitted
        attempt.end_time = timezone.now()
        
        if is_auto_submit:
            attempt.status = 'AUTO_SUBMITTED'
        else:
            attempt.status = 'SUBMITTED'
        
        # Only first attempts with text questions go to grading pending
        if (attempt.is_first_attempt and 
            attempt.exam_set.questions.filter(question_type=QUESTION_TYPE_TEXT).exists() and
            not is_auto_submit):
            attempt.status = 'GRADING_PENDING'
        
        attempt.save()
        
        # Clean up Redis
        redis_service.delete_attempt_state(str(attempt.id))
        
        # Clear auto-submit only for first attempts
        if attempt.is_first_attempt:
            redis_service.clear_auto_submit(str(attempt.id))
        
        # Set appropriate message
        if attempt.is_first_attempt:
            if attempt.status == 'GRADING_PENDING':
                messages.success(request, "Exam submitted successfully! Your text answers will be graded soon.")
            else:
                messages.success(request, "First attempt completed! Check your results below.")
        else:
            messages.success(request, "Practice attempt completed! You can review your answers below.")
        
        return redirect('exams:exam_result', pk=attempt.id)


class GradingDashboardView(LoginRequiredMixin, ListView):
    model = ExamAttempt
    template_name = 'exams/grading_dashboard.html'
    context_object_name = 'pending_attempts'

    def get_queryset(self):
        return ExamAttempt.objects.filter(
            status='GRADING_PENDING',
            exam_set__creator=self.request.user
        ).order_by('-end_time')


class GradingInterfaceView(LoginRequiredMixin, View):
    template_name = 'exams/grading_interface.html'
    
    def get(self, request, pk):
        attempt = get_object_or_404(ExamAttempt, pk=pk)
        
        # Only allow grading by the exam set creator
        if attempt.exam_set.creator != request.user:
            messages.error(request, "You don't have permission to grade this attempt")
            return redirect('exams:grading_dashboard')
        
        text_questions = attempt.exam_set.questions.filter(question_type=QUESTION_TYPE_TEXT)
        text_answers = Answer.objects.filter(
            attempt=attempt,
            question__in=text_questions
        ).select_related('question')
        
        redis_data = redis_service.get_attempt_state(str(attempt.id)) or {}
        current_index = int(redis_data.get('grading_index', 0))
        
        if text_answers and current_index < len(text_answers):
            current_answer = text_answers[current_index]
            form = GradingForm(initial={
                'is_correct': True,
                'feedback': ''
            })
        else:
            current_answer = None
            form = None
        
        context = {
            'attempt': attempt,
            'answers': text_answers,
            'current_answer': current_answer,
            'current_index': current_index,
            'form': form,
            'total_questions': len(text_answers)
        }
        return render(request, self.template_name, context)
    
    def post(self, request, pk):
        attempt = get_object_or_404(ExamAttempt, pk=pk)
        
        # Only allow grading by the exam set creator
        if attempt.exam_set.creator != request.user:
            messages.error(request, "You don't have permission to grade this attempt")
            return redirect('exams:grading_dashboard')
        
        answer = get_object_or_404(Answer, pk=request.POST.get('answer_id'))
        form = GradingForm(request.POST)
        
        if form.is_valid():
            Grading.objects.update_or_create(
                attempt=attempt,
                question=answer.question,
                defaults={
                    'is_correct': form.cleaned_data['is_correct'],
                    'feedback': form.cleaned_data['feedback'],
                    'graded_by': request.user
                }
            )
            
            text_answers = Answer.objects.filter(
                attempt=attempt,
                question__question_type=QUESTION_TYPE_TEXT
            ).order_by('question__order')
            
            total_questions = text_answers.count()
            redis_data = redis_service.get_attempt_state(str(attempt.id)) or {}
            current_index = int(redis_data.get('grading_index', 0))
            
            if 'next' in request.POST and current_index < total_questions - 1:
                redis_data['grading_index'] = str(current_index + 1)
                redis_service.cache_attempt_state(str(attempt.id), redis_data)
                return redirect('exams:grading_interface', pk=attempt.id)
            elif 'prev' in request.POST and current_index > 0:
                redis_data['grading_index'] = str(current_index - 1)
                redis_service.cache_attempt_state(str(attempt.id), redis_data)
                return redirect('exams:grading_interface', pk=attempt.id)
            
            return redirect('exams:grading_submit', pk=attempt.id)
        
        return redirect('exams:grading_interface', pk=attempt.id)


class GradingSubmitView(LoginRequiredMixin, View):
    def post(self, request, pk):
        attempt = get_object_or_404(ExamAttempt, pk=pk)
        
        # Only allow grading by the exam set creator
        if attempt.exam_set.creator != request.user:
            messages.error(request, "You don't have permission to grade this attempt")
            return redirect('exams:grading_dashboard')
        
        total_points = 0
        earned_points = 0
        
        for answer in attempt.answers.all():
            question = answer.question
            total_points += question.points
            
            if question.question_type == QUESTION_TYPE_MCQ:
                if answer.is_correct:
                    earned_points += question.points
            elif question.question_type == QUESTION_TYPE_TEXT:
                grading = Grading.objects.filter(
                    attempt=attempt,
                    question=question
                ).first()
                if grading and grading.is_correct:
                    earned_points += question.points
        
        attempt.final_score = (earned_points / total_points * 100) if total_points > 0 else 0
        attempt.status = 'GRADED'
        attempt.graded_at = timezone.now()
        
        if attempt.is_first_attempt:
            attempt.assessment_hash = attempt.generate_assessment_hash()
        
        attempt.save()
        
        redis_service.delete_attempt_state(str(attempt.id))
        messages.success(request, "Grading completed successfully!")
        
        return redirect('exams:exam_result', pk=attempt.id)


class ExamResultView(LoginRequiredMixin, DetailView):
    model = ExamAttempt
    template_name = 'exams/exam_result.html'
    context_object_name = 'attempt'
    
    def get_queryset(self):
        # Users can only see their own results, but setters can see results for their exams
        if self.request.user.profile.role == 'setter':
            return ExamAttempt.objects.filter(exam_set__creator=self.request.user)
        return ExamAttempt.objects.filter(user=self.request.user)
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        attempt = self.object
        
        answers = attempt.answers.select_related('question').order_by('question__order')
        context['answers'] = answers
        
        correct_answers = 0
        incorrect_answers = 0
        
        for answer in answers:
            if answer.is_correct:
                correct_answers += 1
            else:
                incorrect_answers += 1
        
        context['correct_answers'] = correct_answers
        context['incorrect_answers'] = incorrect_answers
        
        # Get corrections for display
        corrections = Correction.objects.filter(
            exam_set=attempt.exam_set,
            question__in=[a.question for a in answers]
        ).select_related('question')
        context['corrections'] = corrections
        
        context['debug_info'] = {
            'submission_time': attempt.end_time,
            'grading_time': attempt.graded_at,
            'is_auto_submitted': attempt.status == 'AUTO_SUBMITTED',
            'answer_count': answers.count(),
            'first_attempt': attempt.is_first_attempt,
        }
        
        return context


class ExamResultListView(LoginRequiredMixin, ListView):
    model = ExamAttempt
    template_name = 'exams/exam_result_list.html'
    context_object_name = 'attempts'
    
    def get_queryset(self):
        return ExamAttempt.objects.filter(user=self.request.user).order_by('-start_time')


class CorrectionCreateView(LoginRequiredMixin, CreateView):
    model = Correction
    form_class = CorrectionForm
    template_name = 'exams/correction_form.html'
    
    def form_valid(self, form):
        exam_set = get_object_or_404(ExamSet, pk=self.kwargs['exam_set_id'])
        form.instance.exam_set = exam_set
        form.instance.created_by = self.request.user
        return super().form_valid(form)
    
    def get_success_url(self):
        return reverse('exams:exam_set_detail', kwargs={'pk': self.kwargs['exam_set_id']})


def add_mcq_question(request, set_id):
    exam_set = get_object_or_404(ExamSet, id=set_id)
    if request.method == 'POST':
        form = MCQQuestionForm(request.POST)
        if form.is_valid():
            question = form.save(commit=False)
            question.exam_set = exam_set
            question.save()
            return redirect('exams:exam_set_detail', pk=exam_set.id)
    else:
        form = MCQQuestionForm()
    return render(request, 'exams/mcq_question_form.html', {
        'form': form,
        'exam_set': exam_set,
    })


def add_text_question(request, set_id):
    exam_set = get_object_or_404(ExamSet, id=set_id)
    if request.method == 'POST':
        form = TextQuestionForm(request.POST)
        if form.is_valid():
            question = form.save(commit=False)
            question.exam_set = exam_set
            question.question_type = 'TEXT'
            question.save()
            return redirect('exams:exam_set_detail', pk=exam_set.id)
    else:
        form = TextQuestionForm()
    return render(request, 'exams/text_question_form.html', {
        'form': form,
        'exam_set': exam_set
    })


def edit_question(request, set_id, question_id):
    exam_set = get_object_or_404(ExamSet, id=set_id)
    question = get_object_or_404(Question, id=question_id, exam_set=exam_set)
    
    if question.question_type == 'MCQ':
        form_class = MCQQuestionForm
        template = 'exams/mcq_question_form.html'
        initial = {
            'choices': json.dumps(question.choices),
            'correct_choice': question.correct_choice
        }
    else:
        form_class = TextQuestionForm
        template = 'exams/text_question_form.html'
        initial = {}
    
    if request.method == 'POST':
        form = form_class(request.POST, instance=question)
        if form.is_valid():
            form.save()
            return redirect('exams:exam_set_detail', pk=exam_set.id)
    else:
        form = form_class(instance=question, initial=initial)
    
    return render(request, template, {
        'form': form,
        'exam_set': exam_set,
        'question': question
    })