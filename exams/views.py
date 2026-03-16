import json
import hashlib
from django.shortcuts import render, redirect, get_object_or_404
from django.views import View
from django.views.generic import ListView, CreateView, UpdateView, DetailView
from django.urls import reverse
from django.utils import timezone
from django.http import JsonResponse
from django.db import transaction
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.paginator import Paginator
from django.db.models import Q, Count, Sum
from .models import *
from .forms import (
    ExamSetForm, MCQQuestionForm, TextQuestionForm,
    AnswerForm, GradingForm, CorrectionForm
)
from .services.redis_service import redis_service
from trends.models import User
from .constants import QUESTION_TYPE_MCQ, QUESTION_TYPE_TEXT
from .services.grading_service import grading_service
from django.contrib.auth.decorators import login_required


# ==================== EXAM SET VIEWS ====================

class ExamSetListView(LoginRequiredMixin, ListView):
    model = ExamSet
    template_name = 'exams/exam_set_list.html'
    context_object_name = 'exam_sets'
    paginate_by = 12

    def get_queryset(self):
        if self.request.user.profile.role == 'setter':
            return ExamSet.objects.filter(creator=self.request.user).prefetch_related('sections')
        return ExamSet.objects.filter(is_active=True).prefetch_related('sections')
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['total_exams'] = self.get_queryset().count()
        
        # Calculate totals safely
        total_questions = 0
        total_marks = 0
        for exam_set in context['exam_sets']:
            total_questions += exam_set.questions.count()
            # If you have a total_marks field on ExamSet, use it
            if hasattr(exam_set, 'total_marks'):
                total_marks += exam_set.total_marks
        
        context['total_questions'] = total_questions
        context['total_marks'] = total_marks
        
        return context


def exam_set_create(request):
    if request.method == 'POST':
        form = ExamSetForm(request.POST)
        if form.is_valid():
            instance = form.save(commit=False)
            instance.creator = request.user
            instance.save()
            form.save_m2m()
            messages.success(request, f"Exam set '{instance.title}' created successfully! Now add sections and questions.")
            return redirect('exams:manage_sections', set_id=instance.id)
        else:
            messages.error(request, "Please correct the errors below.")
    else:
        form = ExamSetForm()
    
    return render(request, 'exams/exam_set_form.html', {'form': form})


class ExamSetUpdateView(LoginRequiredMixin, UpdateView):
    model = ExamSet
    form_class = ExamSetForm
    template_name = 'exams/exam_set_form.html'

    def get_success_url(self):
        return reverse('exams:exam_set_detail', kwargs={'pk': self.object.pk})
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['object'] = self.object
        return context


class ExamSetDetailView(LoginRequiredMixin, DetailView):
    model = ExamSet
    template_name = 'exams/exam_set_detail.html'
    context_object_name = 'exam_set'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        exam_set = self.object
        
        # Get sections with questions
        sections = exam_set.sections.prefetch_related('questions').order_by('order')
        context['sections'] = sections
        
        # Calculate totals
        total_questions = 0
        total_marks = 0
        mcq_count = 0
        text_count = 0
        
        for section in sections:
            section_questions = section.questions.all()
            section_total = section_questions.count()
            total_questions += section_total
            total_marks += section.total_marks
            mcq_count += section_questions.filter(question_type=QUESTION_TYPE_MCQ).count()
            text_count += section_questions.filter(question_type=QUESTION_TYPE_TEXT).count()
        
        context['total_questions'] = total_questions
        context['total_marks'] = total_marks
        context['mcq_count'] = mcq_count
        context['text_count'] = text_count
        
        # Check if user has taken first attempt
        if self.request.user.is_authenticated:
            first_attempt = ExamAttempt.objects.filter(
                user=self.request.user,
                exam_set=exam_set,
                is_first_attempt=True
            ).first()
            context['has_first_attempt'] = bool(first_attempt)
            
            # Check if results are released
            if first_attempt and first_attempt.results_released:
                context['results_available'] = True
                context['record'] = first_attempt.record
        
        return context


# ==================== SECTION MANAGEMENT ====================

@login_required
def manage_sections(request, set_id):
    exam_set = get_object_or_404(ExamSet, id=set_id, creator=request.user)
    sections = exam_set.sections.prefetch_related('questions').order_by('order')
    
    context = {
        'exam_set': exam_set,
        'sections': sections,
    }
    return render(request, 'exams/manage_sections.html', context)


@login_required
def add_section(request, set_id):
    exam_set = get_object_or_404(ExamSet, id=set_id, creator=request.user)
    
    if request.method == 'POST':
        letter = request.POST.get('letter', '').upper()
        name = request.POST.get('name', '')
        instructions = request.POST.get('instructions', '')
        
        # Get next order number
        last_order = exam_set.sections.aggregate(max_order=models.Max('order'))['max_order'] or 0
        order = last_order + 1
        
        section = ExamSection.objects.create(
            exam_set=exam_set,
            letter=letter,
            name=name,
            instructions=instructions,
            order=order
        )
        
        messages.success(request, f"Section {letter} added successfully!")
        return redirect('exams:manage_sections', set_id=exam_set.id)
    
    return redirect('exams:manage_sections', set_id=exam_set.id)


@login_required
def edit_section(request, section_id):
    section = get_object_or_404(ExamSection, id=section_id, exam_set__creator=request.user)
    
    if request.method == 'POST':
        section.letter = request.POST.get('letter', section.letter).upper()
        section.name = request.POST.get('name', section.name)
        section.instructions = request.POST.get('instructions', section.instructions)
        section.save()
        
        messages.success(request, f"Section {section.letter} updated successfully!")
        return redirect('exams:manage_sections', set_id=section.exam_set.id)
    
    context = {
        'section': section,
        'exam_set': section.exam_set,
    }
    return render(request, 'exams/edit_section.html', context)


@login_required
def delete_section(request, section_id):
    section = get_object_or_404(ExamSection, id=section_id, exam_set__creator=request.user)
    exam_set_id = section.exam_set.id
    
    if request.method == 'POST':
        section.delete()
        messages.success(request, f"Section deleted successfully!")
    
    return redirect('exams:manage_sections', set_id=exam_set_id)


# ==================== QUESTION MANAGEMENT ====================


@login_required
def add_question_to_section(request, section_id):
    section = get_object_or_404(ExamSection, id=section_id, exam_set__creator=request.user)
    question_type = request.GET.get('type', 'TEXT')  # Default to TEXT
    
    print(f"\n🔧 ADDING QUESTION TO SECTION:")
    print(f"   Section ID: {section_id}")
    print(f"   Section: {section.letter} - {section.name}")
    print(f"   Exam Set: {section.exam_set.title}")
    print(f"   Question Type: {question_type}")
    
    if question_type == 'MCQ':
        form_class = MCQQuestionForm
        template = 'exams/mcq_question_form.html'
    else:
        form_class = TextQuestionForm
        template = 'exams/text_question_form.html'
    
    if request.method == 'POST':
        print(f"\n📝 POST DATA RECEIVED:")
        for key, value in request.POST.items():
            if key not in ['csrfmiddlewaretoken']:
                print(f"   {key}: {value}")
        
        form = form_class(request.POST)
        if form.is_valid():
            print(f"\n✅ FORM IS VALID")
            question = form.save(commit=False)
            question.exam_set = section.exam_set
            question.section = section
            question.created_by = request.user
            question.question_type = 'TEXT' if question_type == 'TEXT' else 'MCQ'
            
            # Get next section order
            last_order = section.questions.aggregate(max_order=models.Max('section_order'))['max_order'] or 0
            question.section_order = last_order + 1
            
            print(f"\n💾 SAVING QUESTION:")
            print(f"   Exam Set: {question.exam_set.id} - {question.exam_set.title}")
            print(f"   Section: {question.section.id} - {question.section.letter}")
            print(f"   Text: {question.text[:50]}...")
            print(f"   Type: {question.question_type}")
            print(f"   Section Order: {question.section_order}")
            
            question.save()
            
            # Verify it was saved
            saved_question = Question.objects.get(id=question.id)
            print(f"\n✅ VERIFICATION - Question saved with ID: {saved_question.id}")
            print(f"   Found in database: {saved_question is not None}")
            
            messages.success(request, f"Question added to Section {section.letter}!")
            return redirect('exams:manage_sections', set_id=section.exam_set.id)
        else:
            print(f"\n❌ FORM ERRORS: {form.errors}")
    else:
        form = form_class()
    
    context = {
        'form': form,
        'section': section,
        'exam_set': section.exam_set,
        'question_type': question_type,
    }
    return render(request, template, context)

@login_required
def edit_question(request, question_id):
    question = get_object_or_404(Question, id=question_id, exam_set__creator=request.user)
    
    if question.question_type == 'MCQ':
        form_class = MCQQuestionForm
        template = 'exams/mcq_question_form.html'
    else:
        form_class = TextQuestionForm
        template = 'exams/text_question_form.html'
    
    if request.method == 'POST':
        form = form_class(request.POST, instance=question)
        if form.is_valid():
            form.save()
            messages.success(request, "Question updated successfully!")
            return redirect('exams:manage_sections', set_id=question.exam_set.id)
    else:
        initial = {}
        if question.question_type == 'MCQ':
            initial = {
                'choices': json.dumps(question.choices),
                'correct_choice': question.correct_choice
            }
        form = form_class(instance=question, initial=initial)
    
    context = {
        'form': form,
        'question': question,
        'section': question.section,
        'exam_set': question.exam_set,
    }
    return render(request, template, context)


@login_required
def delete_question(request, question_id):
    question = get_object_or_404(Question, id=question_id, exam_set__creator=request.user)
    exam_set_id = question.exam_set.id
    
    if request.method == 'POST':
        question.delete()
        messages.success(request, "Question deleted successfully!")
    
    return redirect('exams:manage_sections', set_id=exam_set_id)


# ==================== EXAM ATTEMPT VIEWS ====================

class ExamAttemptStartView(LoginRequiredMixin, View):
    def get(self, request, pk):
        exam_set = get_object_or_404(ExamSet, pk=pk)
        
        # Check if this user already has a first attempt record
        has_record = ExamRecord.objects.filter(
            user=request.user,
            exam_set=exam_set
        ).exists()
        
        is_first_attempt = not has_record
        
        # Premium check only for first attempts
        if is_first_attempt and exam_set.set_type == 'PREMIUM' and request.user.credits < exam_set.credits_required:
            messages.warning(request, "You don't have enough credits to take this exam")
            return redirect('exams:exam_set_detail', pk=pk)
        
        # Create attempt
        attempt = ExamAttempt.objects.create(
            user=request.user,
            exam_set=exam_set,
            is_first_attempt=is_first_attempt,
            status='IN_PROGRESS',
            start_time=timezone.now(),
            ip_address=request.META.get('REMOTE_ADDR'),
            user_agent=request.META.get('HTTP_USER_AGENT', '')
        )
        
        # Set up Redis state
        redis_data = {
            'user_id': str(request.user.id),
            'exam_set_id': str(exam_set.id),
            'start_time': str(attempt.start_time.timestamp()),
            'browser_leaves': '0',
            'is_first_attempt': str(is_first_attempt),
            'current_question': ''
        }
        
        # Get first question
        first_question = Question.objects.filter(exam_set=exam_set).order_by('section__order', 'section_order', 'part').first()
        if first_question:
            redis_data['current_question'] = str(first_question.id)
        
        if is_first_attempt:
            redis_service.cache_attempt_state(
                str(attempt.id),
                redis_data,
                exam_set.duration_minutes * 60 + 300
            )
            redis_service.schedule_auto_submit(
                str(attempt.id),
                exam_set.duration_minutes
            )
            messages.info(request, "This is your first attempt - it will create a permanent record after grading.")
        else:
            redis_service.cache_attempt_state(
                str(attempt.id),
                redis_data,
                7 * 24 * 60 * 60
            )
            messages.info(request, "Practice mode - no permanent record will be created.")
        
        return redirect('exams:exam_interface', pk=attempt.id)


class ExamInterfaceView(LoginRequiredMixin, View):
    def get(self, request, pk):
        attempt = get_object_or_404(ExamAttempt, pk=pk, user=request.user)
        
        if attempt.status != 'IN_PROGRESS':
            if attempt.is_first_attempt and not attempt.results_released:
                return redirect('exams:student_pending_view', pk=attempt.id)
            return redirect('exams:student_dashboard')
        
        # Get all questions organized by section
        sections = attempt.exam_set.sections.prefetch_related('questions').order_by('order')
        
        # Build question list with metadata
        all_questions = []
        section_data = []
        
        for section in sections:
            questions = list(section.questions.order_by('section_order', 'part'))
            section_questions = []
            
            for q in questions:
                answered = attempt.answers.filter(question=q).exists()
                q_data = {
                    'id': q.id,
                    'display_number': q.display_number,
                    'text': q.text,
                    'type': q.question_type,
                    'points': q.points,
                    'answered': answered,
                    'section_letter': section.letter,
                    'question': q
                }
                section_questions.append(q_data)
                all_questions.append(q_data)
            
            section_data.append({
                'id': section.id,
                'letter': section.letter,
                'name': section.name,
                'instructions': section.instructions,
                'total_marks': section.total_marks,
                'question_count': len(questions),
                'completed_count': sum(1 for q in section_questions if q['answered']),
                'questions': section_questions
            })
        
        # Get current question from Redis or URL
        redis_data = redis_service.get_attempt_state(str(attempt.id)) or {}
        current_question_id = redis_data.get('current_question')
        
        if 'go_to' in request.GET:
            current_question_id = request.GET.get('go_to')
        
        # Find current question
        current_question_data = None
        current_index = 0
        
        if current_question_id:
            for i, q in enumerate(all_questions):
                if str(q['id']) == current_question_id:
                    current_question_data = q
                    current_index = i
                    break
        
        if not current_question_data and all_questions:
            current_question_data = all_questions[0]
            current_index = 0
        
        # Get the actual Question object
        current_question = None
        if current_question_data:
            current_question = Question.objects.get(id=current_question_data['id'])
        
        # Get existing answer if any
        try:
            existing_answer = Answer.objects.get(attempt=attempt, question=current_question)
            form = AnswerForm(question=current_question, instance=existing_answer)
        except (Answer.DoesNotExist, AttributeError):
            form = AnswerForm(question=current_question) if current_question else None
        
        # Calculate time information
        if attempt.is_first_attempt:
            time_remaining_seconds = attempt.time_remaining
            minutes = time_remaining_seconds // 60
            seconds = time_remaining_seconds % 60
            time_remaining_display = f"{minutes}:{seconds:02d}"
            time_elapsed_display = None
        else:
            time_remaining_seconds = None
            time_remaining_display = None
            elapsed_seconds = int((timezone.now() - attempt.start_time).total_seconds())
            elapsed_minutes = elapsed_seconds // 60
            elapsed_seconds_remainder = elapsed_seconds % 60
            time_elapsed_display = f"{elapsed_minutes}:{elapsed_seconds_remainder:02d}"
        
        # Calculate progress
        answered_count = attempt.answers.count()
        progress_percent = int((answered_count / len(all_questions)) * 100) if all_questions else 0
        
        # Calculate marks summary
        total_marks = attempt.exam_set.sections.aggregate(total=Sum('total_marks'))['total'] or 0
        earned_marks = 0
        for answer in attempt.answers.filter(is_correct=True):
            earned_marks += answer.question.points
        
        context = {
            'attempt': attempt,
            'sections': section_data,
            'current_section': next((s for s in section_data if any(q['id'] == current_question_data['id'] for q in s['questions'])), None) if current_question_data else None,
            'question': current_question,
            'question_data': current_question_data,
            'all_questions': all_questions,
            'current_index': current_index,
            'total_questions': len(all_questions),
            'previous_question': all_questions[current_index - 1] if current_index > 0 else None,
            'next_question': all_questions[current_index + 1] if current_index < len(all_questions) - 1 else None,
            'form': form,
            'is_first_attempt': attempt.is_first_attempt,
            'progress_percent': progress_percent,
            'time_remaining_display': time_remaining_display,
            'time_remaining_seconds': time_remaining_seconds,
            'time_elapsed_display': time_elapsed_display,
            'answered_count': answered_count,
            'total_marks': total_marks,
            'earned_marks': earned_marks,
        }
        
        return render(request, 'exams/exam_interface.html', context)
    
    def post(self, request, pk):
        attempt = get_object_or_404(ExamAttempt, pk=pk, user=request.user)
        
        if attempt.status != 'IN_PROGRESS':
            return redirect('exams:student_dashboard')
        
        # Handle browser leave tracking
        if request.POST.get('type') == 'browser_leave':
            if not attempt.is_first_attempt:
                return JsonResponse({'status': 'ignored', 'reason': 'practice mode'})
            
            redis_data = redis_service.get_attempt_state(str(attempt.id)) or {}
            leaves = int(redis_data.get('browser_leaves', 0)) + 1
            redis_service.cache_attempt_state(
                str(attempt.id),
                {**redis_data, 'browser_leaves': str(leaves)}
            )
            return JsonResponse({'status': 'leave recorded', 'count': leaves})
        
        # Save answer
        question_id = request.POST.get('question_id')
        if not question_id:
            return redirect('exams:exam_interface', pk=attempt.id)
        
        question = get_object_or_404(Question, pk=question_id)
        form = AnswerForm(request.POST, question=question)
        
        if form.is_valid():
            Answer.objects.update_or_create(
                attempt=attempt,
                question=question,
                defaults={
                    'mcq_answer': form.cleaned_data.get('mcq_answer', ''),
                    'text_answer': form.cleaned_data.get('text_answer', '')
                }
            )
        
        # Handle navigation
        redis_data = redis_service.get_attempt_state(str(attempt.id)) or {}
        
        if 'go_to' in request.POST:
            redis_data['current_question'] = request.POST.get('go_to')
            redis_service.cache_attempt_state(str(attempt.id), redis_data)
            return redirect('exams:exam_interface', pk=attempt.id)
        
        elif 'next' in request.POST and request.POST.get('next_question_id'):
            redis_data['current_question'] = request.POST.get('next_question_id')
            redis_service.cache_attempt_state(str(attempt.id), redis_data)
            return redirect('exams:exam_interface', pk=attempt.id)
        
        elif 'prev' in request.POST and request.POST.get('prev_question_id'):
            redis_data['current_question'] = request.POST.get('prev_question_id')
            redis_service.cache_attempt_state(str(attempt.id), redis_data)
            return redirect('exams:exam_interface', pk=attempt.id)
        
        elif 'submit' in request.POST:
            return redirect('exams:exam_submit', pk=attempt.id)
        
        return redirect('exams:exam_interface', pk=attempt.id)


# exams/views.py
from .services.grading_service import grading_service  # Import your grader

# exams/views.py

# exams/views.py

class ExamSubmitView(LoginRequiredMixin, View):
    """
    Handle exam submission with auto-grading for text answers using semantic AI
    Supports hybrid grading types: SINGLE, MULTIPLE, KEY_POINTS, COMBINATION
    """
    
    def get(self, request, pk):
        """Show submission confirmation page"""
        attempt = get_object_or_404(ExamAttempt, pk=pk, user=request.user)
        
        # Don't allow if already submitted
        if attempt.status != 'IN_PROGRESS':
            if attempt.is_first_attempt and not attempt.results_released:
                return redirect('exams:student_pending_view', pk=attempt.id)
            return redirect('exams:student_dashboard')
        
        # Get stats for confirmation page
        answered_count = attempt.answers.count()
        total_questions = attempt.exam_set.questions.count()
        unanswered_count = total_questions - answered_count
        
        # Calculate time spent
        time_spent = int((timezone.now() - attempt.start_time).total_seconds() / 60)
        
        context = {
            'attempt': attempt,
            'is_first_attempt': attempt.is_first_attempt,
            'answered_count': answered_count,
            'unanswered_count': unanswered_count,
            'total_questions': total_questions,
            'time_spent': time_spent,
        }
        
        return render(request, 'exams/exam_submit.html', context)
    
    def post(self, request, pk):
        """Process exam submission with auto-grading"""
        attempt = get_object_or_404(ExamAttempt, pk=pk, user=request.user)
        
        # Don't allow if already submitted
        if attempt.status != 'IN_PROGRESS':
            messages.warning(request, "This exam has already been submitted.")
            return redirect('exams:student_dashboard')
        
        print(f"\n{'='*60}")
        print(f"📝 PROCESSING EXAM SUBMISSION: Attempt {attempt.id}")
        print(f"   Student: {attempt.user.username}")
        print(f"   Exam: {attempt.exam_set.title}")
        print(f"   Type: {'First Attempt' if attempt.is_first_attempt else 'Practice'}")
        print(f"{'='*60}")
        
        # ============================================================
        # STEP 1: Auto-grade MCQ answers (simple exact matching)
        # ============================================================
        mcq_answers = attempt.answers.filter(
            question__question_type='MCQ'
        ).select_related('question')
        
        print(f"\n🔍 Grading {mcq_answers.count()} MCQ answers...")
        
        for answer in mcq_answers:
            question = answer.question
            is_correct = (answer.mcq_answer and 
                         answer.mcq_answer.upper() == question.correct_choice.upper())
            
            answer.is_correct = is_correct
            answer.save()
            
            # Create grading record
            Grading.objects.create(
                attempt=attempt,
                question=question,
                is_correct=is_correct,
                feedback="Auto-graded MCQ",
                graded_by=None,
                grading_source='AUTO',
                confidence_score=1.0
            )
            
            status = "✓" if is_correct else "✗"
            print(f"   {status} Q{question.display_number}: {answer.mcq_answer} -> {is_correct}")
        
        # ============================================================
        # STEP 2: Auto-grade text answers using semantic AI with hybrid grading
        # ============================================================
        text_answers = attempt.answers.filter(
            question__question_type='TEXT',
            text_answer__isnull=False
        ).exclude(
            text_answer__exact=''
        ).select_related('question')
        
        print(f"\n🤖 Grading {text_answers.count()} text answers with Semantic AI...")
        print(f"   Using hybrid grading types: SINGLE, MULTIPLE, KEY_POINTS, COMBINATION")
        
        for answer in text_answers:
            question = answer.question
            
            # Grade using the semantic grader with hybrid support
            result = grading_service.grade_answer(
                question=question,
                student_answer=answer.text_answer
            )
            
            # Save the result
            answer.is_correct = result['is_correct']
            answer.confidence_score = result.get('confidence', result.get('similarity', 0.5))
            answer.needs_review = result.get('needs_review', False)
            answer.save()
            
            # Create grading record with metadata
            grading = Grading.objects.create(
                attempt=attempt,
                question=question,
                is_correct=result['is_correct'],
                feedback=result['feedback'],
                graded_by=None,
                grading_source='AUTO',
                confidence_score=result.get('confidence', result.get('similarity', 0.5))
            )
            
            # Add metadata to grading if you have a JSONField
            if hasattr(grading, 'metadata'):
                grading.metadata = result.get('details', {})
                grading.save()
            
            # Print detailed result
            status = "✓" if result['is_correct'] else "✗"
            print(f"\n   {status} Q{question.display_number} ({question.get_grading_type_display()})")
            print(f"      Score: {result['score']}/{question.points}")
            print(f"      Feedback: {result['feedback']}")
            print(f"      Similarity: {result.get('similarity', 0):.2%}")
            
            # Print details based on grading type
            details = result.get('details', {})
            if question.grading_type == 'KEY_POINTS':
                found = details.get('found_points', [])
                missing = details.get('missing_points', [])
                print(f"      Found: {len(found)} key points")
                if missing:
                    print(f"      Missing: {', '.join(missing[:3])}")
            elif question.grading_type == 'COMBINATION':
                found = details.get('items_found', [])
                missing = details.get('items_missing', [])
                print(f"      Found: {len(found)}/{len(question.required_items)} items")
        
        # ============================================================
        # STEP 3: Update attempt status based on results
        # ============================================================
        attempt.end_time = timezone.now()
        
        # Check if there are any text questions
        text_questions_exist = attempt.exam_set.questions.filter(
            question_type='TEXT'
        ).exists()
        
        # Check if any answers need teacher review (low confidence)
        needs_review = attempt.answers.filter(needs_review=True).exists()
        
        if attempt.is_first_attempt:
            # FIRST ATTEMPT LOGIC
            if text_questions_exist or needs_review:
                # Needs teacher review
                attempt.status = 'SUBMITTED'
                attempt.results_released = False
                
                # Calculate how many need review
                review_count = attempt.answers.filter(needs_review=True).count()
                
                if review_count > 0:
                    messages.success(
                        request,
                        f"✅ Exam submitted! {review_count} answer(s) need teacher review. "
                        f"You'll be notified when results are ready."
                    )
                else:
                    messages.success(
                        request,
                        f"✅ Exam submitted! Your text answers have been auto-graded and "
                        f"are pending teacher review."
                    )
            else:
                # All answers high confidence, can auto-release
                attempt.status = 'GRADED'
                attempt.results_released = True
                attempt.released_at = timezone.now()
                
                # Calculate final score
                total_points = attempt.exam_set.questions.aggregate(
                    total=models.Sum('points')
                )['total'] or 0
                
                earned_points = attempt.answers.filter(
                    is_correct=True
                ).aggregate(
                    total=models.Sum('question__points')
                )['total'] or 0
                
                score_percentage = (earned_points / total_points * 100) if total_points > 0 else 0
                
                # Create permanent record
                record = ExamRecord.objects.create(
                    user=attempt.user,
                    exam_set=attempt.exam_set,
                    title=attempt.exam_set.title,
                    description=attempt.exam_set.description,
                    total_questions=attempt.exam_set.questions.count(),
                    total_points=total_points,
                    earned_points=earned_points,
                    score_percentage=score_percentage,
                    duration_minutes=int((attempt.end_time - attempt.start_time).total_seconds() / 60),
                )
                
                # Link attempt to record
                attempt.record = record
                
                # Create immutable answer records
                for idx, answer in enumerate(attempt.answers.order_by('question__section__order', 'question__section_order'), 1):
                    grading = Grading.objects.filter(attempt=attempt, question=answer.question).first()
                    
                    ExamRecordAnswer.objects.create(
                        record=record,
                        question_text=answer.question.text,
                        question_type=answer.question.question_type,
                        points=answer.question.points,
                        student_answer=answer.text_answer or answer.mcq_answer or '',
                        is_correct=answer.is_correct or False,
                        earned_points=answer.question.points if answer.is_correct else 0,
                        teacher_feedback=grading.feedback if grading else '',
                        feedback_from=None,
                        order=idx
                    )
                
                messages.success(
                    request,
                    f"✅ Exam completed! Your score: {score_percentage:.1f}%"
                )
                
                print(f"\n🎉 FIRST ATTEMPT AUTO-RELEASED: Score {score_percentage:.1f}%")
        else:
            # PRACTICE ATTEMPT LOGIC
            attempt.status = 'SUBMITTED'
            messages.info(
                request,
                "Practice attempt completed. No permanent record was created."
            )
            print(f"\n🎯 PRACTICE ATTEMPT COMPLETED")
        
        attempt.save()
        
        # ============================================================
        # STEP 4: Clean up Redis
        # ============================================================
        redis_service.delete_attempt_state(str(attempt.id))
        if attempt.is_first_attempt:
            redis_service.clear_auto_submit(str(attempt.id))
        
        # ============================================================
        # STEP 5: Print summary
        # ============================================================
        print(f"\n{'='*60}")
        print(f"📊 SUBMISSION SUMMARY")
        print(f"   Status: {attempt.get_status_display()}")
        print(f"   Results Released: {attempt.results_released}")
        if attempt.is_first_attempt and attempt.results_released:
            print(f"   Final Score: {attempt.final_score:.1f}%")
        elif attempt.is_first_attempt and not attempt.results_released:
            print(f"   Needs Review: Yes")
            review_count = attempt.answers.filter(needs_review=True).count()
            print(f"   Answers needing review: {review_count}")
        print(f"{'='*60}\n")
        
        # Redirect based on attempt type and status
        if attempt.is_first_attempt and not attempt.results_released:
            return redirect('exams:student_pending_view', pk=attempt.id)
        else:
            return redirect('exams:student_dashboard')

# ==================== STUDENT VIEWS ====================

class StudentDashboardView(LoginRequiredMixin, View):
    template_name = 'exams/student_dashboard.html'
    
    def get(self, request):
        # Get permanent records (first attempts that are graded and released)
        records = ExamRecord.objects.filter(
            user=request.user
        ).select_related('exam_set').order_by('-taken_at')
        
        # Get pending first attempts
        pending_attempts = ExamAttempt.objects.filter(
            user=request.user,
            is_first_attempt=True,
            status='SUBMITTED',
            results_released=False
        ).select_related('exam_set')
        
        # Get recent practice attempts
        practice_attempts = ExamAttempt.objects.filter(
            user=request.user,
            is_first_attempt=False
        ).select_related('exam_set').order_by('-end_time')[:5]
        
        context = {
            'records': records,
            'pending_attempts': pending_attempts,
            'practice_attempts': practice_attempts,
            'pending_count': pending_attempts.count(),
        }
        return render(request, self.template_name, context)


class StudentPendingView(LoginRequiredMixin, DetailView):
    model = ExamAttempt
    template_name = 'exams/student_pending.html'
    context_object_name = 'attempt'
    
    def get_queryset(self):
        return ExamAttempt.objects.filter(user=self.request.user, is_first_attempt=True)
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        attempt = self.object
        
        if attempt.end_time:
            time_diff = timezone.now() - attempt.end_time
            hours_pending = time_diff.total_seconds() / 3600
            context['hours_pending'] = round(hours_pending, 1)
        
        # Get queue position (simplified - just for feedback)
        earlier_count = ExamAttempt.objects.filter(
            exam_set__creator=attempt.exam_set.creator,
            status='SUBMITTED',
            end_time__lt=attempt.end_time
        ).count()
        context['queue_position'] = earlier_count + 1
        
        return context


class StudentRecordView(LoginRequiredMixin, DetailView):
    model = ExamRecord
    template_name = 'exams/student_record.html'
    context_object_name = 'record'
    
    def get_queryset(self):
        return ExamRecord.objects.filter(user=self.request.user)
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        record = self.object
        
        answers = record.answers.all().order_by('order')
        
        # Group by section (if section info is stored)
        # For now, just pass all answers
        correct_count = answers.filter(is_correct=True).count()
        total_questions = answers.count()
        
        context.update({
            'answers': answers,
            'correct_count': correct_count,
            'incorrect_count': total_questions - correct_count,
            'total_questions': total_questions,
            'score_percentage': record.score_percentage,
            'grade_letter': self.get_grade_letter(record.score_percentage),
            'performance_level': self.get_performance_level(record.score_percentage),
        })
        
        return context
    
    def get_grade_letter(self, percentage):
        if percentage >= 90: return 'A'
        elif percentage >= 80: return 'B'
        elif percentage >= 70: return 'C'
        elif percentage >= 60: return 'D'
        else: return 'F'
    
    def get_performance_level(self, percentage):
        if percentage >= 90: return 'Excellent'
        elif percentage >= 80: return 'Very Good'
        elif percentage >= 70: return 'Good'
        elif percentage >= 60: return 'Fair'
        else: return 'Needs Improvement'


# ==================== SETTER VIEWS ====================

class SetterDashboardView(LoginRequiredMixin, View):
    template_name = 'exams/setter_dashboard.html'
    
    def get(self, request):
        if request.user.profile.role != 'setter' and not request.user.is_staff:
            messages.error(request, "Access denied. Setters only.")
            return redirect('dashboard')
        
        all_attempts = ExamAttempt.objects.filter(
            exam_set__creator=request.user
        ).select_related(
            'user', 'exam_set', 'record', 'released_by'
        ).order_by('-end_time')
        
        # Statistics
        stats = {
            'total_attempts': all_attempts.count(),
            'first_attempts': all_attempts.filter(is_first_attempt=True).count(),
            'practice_attempts': all_attempts.filter(is_first_attempt=False).count(),
            'submitted': all_attempts.filter(status='SUBMITTED').count(),
            'graded': all_attempts.filter(status='GRADED').count(),
            'pending_grading': all_attempts.filter(status='GRADING_PENDING').count(),
            'results_released': all_attempts.filter(results_released=True).count(),
        }
        
        pending_release = all_attempts.filter(
            status='SUBMITTED',
            results_released=False
        ).count()
        
        # Filtering
        status_filter = request.GET.get('status', 'all')
        if status_filter == 'submitted':
            attempts = all_attempts.filter(status='SUBMITTED')
        elif status_filter == 'graded':
            attempts = all_attempts.filter(status='GRADED')
        elif status_filter == 'pending':
            attempts = all_attempts.filter(status='GRADING_PENDING')
        elif status_filter == 'released':
            attempts = all_attempts.filter(results_released=True)
        elif status_filter == 'unreleased':
            attempts = all_attempts.filter(results_released=False, status='GRADED')
        else:
            attempts = all_attempts
        
        # Search
        search_query = request.GET.get('search', '')
        if search_query:
            attempts = attempts.filter(
                Q(user__username__icontains=search_query) |
                Q(user__email__icontains=search_query) |
                Q(user__first_name__icontains=search_query) |
                Q(user__last_name__icontains=search_query) |
                Q(exam_set__title__icontains=search_query)
            )
        
        # Pagination
        paginator = Paginator(attempts, 20)
        page = request.GET.get('page', 1)
        attempts_page = paginator.get_page(page)
        
        context = {
            'attempts': attempts_page,
            'stats': stats,
            'pending_release': pending_release,
            'current_filters': {
                'status': status_filter,
                'search': search_query,
            },
            'is_paginated': attempts_page.has_other_pages(),
        }
        
        return render(request, self.template_name, context)


class SetterAttemptDetailView(LoginRequiredMixin, DetailView):
    model = ExamAttempt
    template_name = 'exams/setter_attempt_detail.html'
    context_object_name = 'attempt'
    
    def get_queryset(self):
        return ExamAttempt.objects.filter(
            exam_set__creator=self.request.user
        ).select_related('user', 'exam_set', 'record')
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        attempt = self.object
        
        # Get answers with questions
        answers = attempt.answers.select_related('question').order_by('question__section__order', 'question__section_order')
        context['answers'] = answers
        
        # Calculate duration
        if attempt.end_time and attempt.start_time:
            duration = (attempt.end_time - attempt.start_time).total_seconds() / 60
            context['duration_minutes'] = round(duration, 1)
        
        return context


class SetterReleaseResultsView(LoginRequiredMixin, View):
    template_name = 'exams/setter_release_results.html'
    
    def get(self, request, pk):
        attempt = get_object_or_404(ExamAttempt, pk=pk)
        
        if attempt.exam_set.creator != request.user:
            messages.error(request, "You don't have permission to release these results")
            return redirect('exams:setter_dashboard')
        
        answers = attempt.answers.select_related('question').order_by('question__section__order', 'question__section_order')
        
        context = {
            'attempt': attempt,
            'answers': answers,
            'student': attempt.user,
            'exam_set': attempt.exam_set,
        }
        return render(request, self.template_name, context)
    
    def post(self, request, pk):
        attempt = get_object_or_404(ExamAttempt, pk=pk)
        
        if attempt.exam_set.creator != request.user:
            messages.error(request, "Permission denied")
            return redirect('exams:setter_dashboard')
        
        action = request.POST.get('action')
        
        if action == 'release':
            # Process each answer's grading
            total_points = 0
            earned_points = 0
            
            for answer in attempt.answers.all():
                is_correct = request.POST.get(f'q_{answer.id}_correct') == 'true'
                feedback = request.POST.get(f'feedback_{answer.id}', '')
                
                # Update answer
                answer.is_correct = is_correct
                answer.save()
                
                # Save grading
                Grading.objects.update_or_create(
                    attempt=attempt,
                    question=answer.question,
                    defaults={
                        'is_correct': is_correct,
                        'feedback': feedback,
                        'graded_by': request.user,
                        'grading_source': 'TEACHER_REVIEW'
                    }
                )
                
                total_points += answer.question.points
                if is_correct:
                    earned_points += answer.question.points
            
            # If first attempt, create permanent record
            if attempt.is_first_attempt:
                score_percentage = (earned_points / total_points * 100) if total_points > 0 else 0
                
                record = ExamRecord.objects.create(
                    user=attempt.user,
                    exam_set=attempt.exam_set,
                    title=attempt.exam_set.title,
                    description=attempt.exam_set.description,
                    total_questions=attempt.exam_set.questions.count(),
                    total_points=total_points,
                    earned_points=earned_points,
                    score_percentage=score_percentage,
                    duration_minutes=int((attempt.end_time - attempt.start_time).total_seconds() / 60),
                )
                
                # Create record answers
                for idx, answer in enumerate(attempt.answers.order_by('question__section__order', 'question__section_order'), 1):
                    grading = Grading.objects.filter(attempt=attempt, question=answer.question).first()
                    ExamRecordAnswer.objects.create(
                        record=record,
                        question_text=answer.question.text,
                        question_type=answer.question.question_type,
                        points=answer.question.points,
                        student_answer=answer.text_answer or answer.mcq_answer,
                        is_correct=answer.is_correct,
                        earned_points=answer.question.points if answer.is_correct else 0,
                        teacher_feedback=grading.feedback if grading else '',
                        feedback_from=request.user,
                        order=idx
                    )
                
                attempt.record = record
            
            # Mark as released
            attempt.results_released = True
            attempt.released_at = timezone.now()
            attempt.released_by = request.user
            attempt.release_notes = request.POST.get('release_notes', '')
            attempt.status = 'GRADED'
            attempt.save()
            
            messages.success(
                request,
                f"✅ Results released for {attempt.user.username}. Student can now view their report."
            )
            
        elif action == 'save_draft':
            # Save feedback but don't release
            for answer in attempt.answers.filter(question__question_type='TEXT'):
                feedback = request.POST.get(f'feedback_{answer.id}', '')
                if feedback:
                    Grading.objects.update_or_create(
                        attempt=attempt,
                        question=answer.question,
                        defaults={
                            'feedback': feedback,
                            'graded_by': request.user,
                            'grading_source': 'TEACHER_REVIEW'
                        }
                    )
            messages.info(request, "Feedback saved as draft. Results not yet released.")
            return redirect('exams:setter_release_results', pk=attempt.id)
        
        return redirect('exams:setter_dashboard')


# ==================== LEGACY VIEWS (for backward compatibility) ====================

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


# ==================== GRADING VIEWS ====================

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
            auto_grade = Grading.objects.filter(
                attempt=attempt,
                question=current_answer.question,
                grading_source='AUTO'
            ).first()
            
            initial = {
                'is_correct': auto_grade.is_correct if auto_grade else True,
                'feedback': auto_grade.feedback if auto_grade else ''
            }
            form = GradingForm(initial=initial)
        else:
            current_answer = None
            form = None
        
        context = {
            'attempt': attempt,
            'answers': text_answers,
            'current_answer': current_answer,
            'current_index': current_index,
            'form': form,
            'total_questions': len(text_answers),
            'auto_grade': auto_grade if current_answer else None
        }
        return render(request, self.template_name, context)
    
    def post(self, request, pk):
        attempt = get_object_or_404(ExamAttempt, pk=pk)
        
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
                    'graded_by': request.user,
                    'grading_source': 'TEACHER_REVIEW'
                }
            )
            
            answer.is_correct = form.cleaned_data['is_correct']
            answer.save()
            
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
        
        if attempt.exam_set.creator != request.user:
            messages.error(request, "You don't have permission to grade this attempt")
            return redirect('exams:grading_dashboard')
        
        # Calculate final score
        total_points = 0
        earned_points = 0
        
        for answer in attempt.answers.all():
            total_points += answer.question.points
            if answer.is_correct:
                earned_points += answer.question.points
        
        attempt.final_score = (earned_points / total_points * 100) if total_points > 0 else 0
        attempt.status = 'GRADED'
        attempt.graded_at = timezone.now()
        attempt.save()
        
        redis_service.delete_attempt_state(str(attempt.id))
        messages.success(request, "Grading completed successfully!")
        
        return redirect('exams:exam_result', pk=attempt.id)


class ExamResultView(LoginRequiredMixin, DetailView):
    model = ExamAttempt
    template_name = 'exams/exam_result.html'
    context_object_name = 'attempt'
    
    def get_queryset(self):
        if self.request.user.profile.role == 'setter':
            return ExamAttempt.objects.filter(exam_set__creator=self.request.user)
        return ExamAttempt.objects.filter(user=self.request.user)
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        attempt = self.object
        
        answers = attempt.answers.select_related('question').order_by('question__order')
        context['answers'] = answers
        
        correct_answers = answers.filter(is_correct=True).count()
        context['correct_answers'] = correct_answers
        context['incorrect_answers'] = answers.count() - correct_answers
        
        return context


class ExamResultListView(LoginRequiredMixin, ListView):
    model = ExamAttempt
    template_name = 'exams/exam_result_list.html'
    context_object_name = 'attempts'
    
    def get_queryset(self):
        return ExamAttempt.objects.filter(user=self.request.user).order_by('-start_time')



        # exams/views.py - Add temporarily for debugging

from django.http import JsonResponse

def debug_questions(request, set_id):
    exam_set = get_object_or_404(ExamSet, id=set_id)
    questions = Question.objects.filter(exam_set=exam_set).select_related('section')
    
    data = {
        'exam_set': exam_set.title,
        'total_questions': questions.count(),
        'questions': []
    }
    
    for q in questions:
        data['questions'].append({
            'id': str(q.id),
            'text': q.text[:50],
            'type': q.question_type,
            'section': q.section.letter if q.section else 'No section',
            'has_reference': bool(q.reference_answer),
            'max_length': q.max_length
        })
    
    return JsonResponse(data)