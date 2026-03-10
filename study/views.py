from django.views.generic import ListView, DetailView, CreateView, UpdateView, DeleteView  # Add DeleteView here
from django.urls import reverse_lazy
from django.contrib import messages
from django.shortcuts import get_object_or_404
from django.http import JsonResponse
from .models import *
from .forms import *
from trends.models import Subject, Topic, EducationLevel, SkillDomain
from .constants import ResourceType  # IMPORTANT: Add this import
from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.db.models import Q, Count
from django.core.paginator import Paginator
from django.contrib.auth.decorators import login_required, user_passes_test




class StudyResourceListView(ListView):
    model = StudyResource
    template_name = 'study/resource_list.html'
    context_object_name = 'resources'
    paginate_by = 12
    
    def get_queryset(self):
        queryset = super().get_queryset()
        
        # Filter by resource type
        resource_type = self.request.GET.get('type')
        if resource_type and resource_type in dict(ResourceType.CHOICES):
            queryset = queryset.filter(resource_type=resource_type)
        
        # Filter by subject
        subject_id = self.request.GET.get('subject')
        if subject_id:
            queryset = queryset.filter(subjects__id=subject_id)
        
        # Filter by topic
        topic_id = self.request.GET.get('topic')
        if topic_id:
            queryset = queryset.filter(topics__id=topic_id)
        
        return queryset.select_related('creator', 'education_level').prefetch_related(
            'subjects', 'topics', 'skill_domains'
        ).order_by('-created_at')
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['subjects'] = Subject.objects.all()
        context['topics'] = Topic.objects.all()
        return context

class StudyResourceCreateView(CreateView):
    model = StudyResource
    form_class = StudyResourceForm
    template_name = 'study/resource_form.html'
    success_url = reverse_lazy('study:resource_list')
    
    def form_valid(self, form):
        form.instance.creator = self.request.user
        messages.success(self.request, 'Resource created successfully!')
        return super().form_valid(form)
    
    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

class StudyResourceUpdateView(UpdateView):
    model = StudyResource
    form_class = StudyResourceForm
    template_name = 'study/resource_form.html'
    
    def get_success_url(self):
        return reverse_lazy('study:resource_detail', kwargs={'pk': self.object.pk})
    
    def form_valid(self, form):
        messages.success(self.request, 'Resource updated successfully!')
        return super().form_valid(form)
    
    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

class StudyResourceDetailView(DetailView):
    model = StudyResource
    context_object_name = 'resource'
    
    def get_template_names(self):
        resource_type = self.object.resource_type
        
        templates = {
            ResourceType.TEXT: 'study/resource_detail_text.html',
            ResourceType.VIDEO: 'study/resource_detail_video.html',
            ResourceType.AUDIO: 'study/resource_detail_audio.html',
            ResourceType.PDF: 'study/resource_detail_pdf.html',
        }
        return [templates.get(resource_type, 'study/resource_detail.html')]
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        resource = self.object
        
        # Generate thumbnail if missing for video
        if resource.resource_type == ResourceType.VIDEO and not resource.thumbnail:
            resource.generate_thumbnail()
            resource.save()
        
        # Check if user has bookmarked this resource
        if self.request.user.is_authenticated:
            context['is_bookmarked'] = ResourceBookmark.objects.filter(
                user=self.request.user,
                resource=resource
            ).exists()
        
        # Add related resources
        related_resources = StudyResource.objects.filter(
            subjects__in=resource.subjects.all()
        ).exclude(id=resource.id).distinct()[:5]
        
        context['related_resources'] = related_resources
        return context

def toggle_bookmark(request, pk):
    if not request.user.is_authenticated:
        return JsonResponse({'status': 'error', 'message': 'Authentication required'}, status=401)
        
    resource = get_object_or_404(StudyResource, pk=pk)
    bookmark, created = ResourceBookmark.objects.get_or_create(
        user=request.user,
        resource=resource
    )
    
    if not created:
        bookmark.delete()
    
    return JsonResponse({
        'status': 'success',
        'is_bookmarked': created
    })

# study/views.py

class PassPaperListView(ListView):
    model = PassPaper
    template_name = 'study/passpaper_list.html'
    context_object_name = 'papers'
    paginate_by = 20
    
    def get_queryset(self):
        queryset = PassPaper.objects.filter(is_public=True)
        
        # Filter by subject
        subject_id = self.request.GET.get('subject')
        if subject_id:
            queryset = queryset.filter(subject_id=subject_id)
        
        # Filter by year
        year = self.request.GET.get('year')
        if year:
            queryset = queryset.filter(year=year)
        
        # Filter by term
        term = self.request.GET.get('term')
        if term:
            queryset = queryset.filter(term=term)
        
        # Filter by education level
        level_id = self.request.GET.get('level')
        if level_id:
            queryset = queryset.filter(education_level_id=level_id)
        
        return queryset.select_related('subject', 'education_level', 'uploaded_by')
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['subjects'] = Subject.objects.all()
        context['education_levels'] = EducationLevel.objects.all()
        context['years'] = PassPaper.objects.values_list('year', flat=True).distinct().order_by('-year')
        return context


class PassPaperDetailView(DetailView):
    model = PassPaper
    template_name = 'study/passpaper_detail.html'
    context_object_name = 'paper'
    
    def get(self, request, *args, **kwargs):
        response = super().get(request, *args, **kwargs)
        # Increment view count
        self.object.view_count += 1
        self.object.save(update_fields=['view_count'])
        return response
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Get related papers (same subject, different years)
        context['related_papers'] = PassPaper.objects.filter(
            subject=self.object.subject,
            is_public=True
        ).exclude(id=self.object.id)[:5]
        return context



# ==================== PASS PAPER LIST VIEW ====================

class PassPaperListView(ListView):
    """
    Display all pass papers with filtering options
    """
    model = PassPaper
    template_name = 'study/passpaper_list.html'
    context_object_name = 'papers'
    paginate_by = 12

    def get_queryset(self):
        queryset = PassPaper.objects.filter(is_public=True).select_related(
            'subject', 'education_level', 'uploaded_by'
        )

        # Filter by subject
        subject_id = self.request.GET.get('subject')
        if subject_id:
            queryset = queryset.filter(subject_id=subject_id)

        # Filter by year
        year = self.request.GET.get('year')
        if year:
            queryset = queryset.filter(year=year)

        # Filter by term
        term = self.request.GET.get('term')
        if term:
            queryset = queryset.filter(term=term)

        # Filter by education level
        level_id = self.request.GET.get('level')
        if level_id:
            queryset = queryset.filter(education_level_id=level_id)

        # Filter by paper type
        paper_type = self.request.GET.get('paper_type')
        if paper_type:
            queryset = queryset.filter(paper_type=paper_type)

        # Search by title/description
        search = self.request.GET.get('search')
        if search:
            queryset = queryset.filter(
                Q(title__icontains=search) | 
                Q(description__icontains=search)
            )

        return queryset.order_by('-year', 'subject__name')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['subjects'] = Subject.objects.all()
        context['education_levels'] = EducationLevel.objects.all()
        context['years'] = PassPaper.objects.values_list('year', flat=True).distinct().order_by('-year')
        context['paper_types'] = PassPaper._meta.get_field('paper_type').choices
        context['terms'] = PassPaper._meta.get_field('term').choices
        
        # Keep filter values in context
        context['current_filters'] = {
            'subject': self.request.GET.get('subject', ''),
            'year': self.request.GET.get('year', ''),
            'term': self.request.GET.get('term', ''),
            'level': self.request.GET.get('level', ''),
            'paper_type': self.request.GET.get('paper_type', ''),
            'search': self.request.GET.get('search', ''),
        }
        
        return context


# ==================== PASS PAPER DETAIL VIEW ====================

class PassPaperDetailView(DetailView):
    """
    Display single pass paper with details and download options
    """
    model = PassPaper
    template_name = 'study/passpaper_detail.html'
    context_object_name = 'paper'

    def get(self, request, *args, **kwargs):
        response = super().get(request, *args, **kwargs)
        # Increment view count
        self.object.view_count += 1
        self.object.save(update_fields=['view_count'])
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        paper = self.object
        
        # Get related papers (same subject, different years)
        context['related_papers'] = PassPaper.objects.filter(
            subject=paper.subject,
            is_public=True
        ).exclude(id=paper.id).order_by('-year')[:5]
        
        # Check if user can download (credits check)
        if self.request.user.is_authenticated:
            if paper.requires_credits > 0:
                context['can_download'] = self.request.user.credits >= paper.requires_credits
                context['credits_needed'] = paper.requires_credits
                context['user_credits'] = self.request.user.credits
            else:
                context['can_download'] = True
        else:
            context['can_download'] = False
            context['login_required'] = True
        
        # Get file info
        if paper.file:
            context['file_size'] = self.get_file_size(paper.file)
            context['file_type'] = paper.file.format.upper() if paper.file.format else 'Unknown'
        
        return context
    
    def get_file_size(self, file_field):
        """Get human readable file size"""
        if hasattr(file_field, 'size') and file_field.size:
            size = file_field.size
            for unit in ['B', 'KB', 'MB', 'GB']:
                if size < 1024.0:
                    return f"{size:.1f} {unit}"
                size /= 1024.0
        return "Unknown size"


# ==================== UPLOAD PASS PAPER ====================

@login_required
@user_passes_test(lambda u: u.profile.role in ['setter', 'teacher', 'admin'])
def upload_passpaper(request):
    """
    Upload a new pass paper (setters, teachers, admins only)
    """
    if request.method == 'POST':
        form = PassPaperForm(request.POST, request.FILES, user=request.user)
        if form.is_valid():
            paper = form.save()
            messages.success(
                request, 
                f"✅ Pass paper '{paper.title}' uploaded successfully! It is now available for students."
            )
            return redirect('study:passpaper_detail', pk=paper.id)
        else:
            messages.error(request, "Please correct the errors below.")
    else:
        form = PassPaperForm(user=request.user)
    
    return render(request, 'study/passpaper_form.html', {
        'form': form,
        'title': 'Upload Past Paper'
    })


# ==================== EDIT PASS PAPER ====================

class PassPaperUpdateView(LoginRequiredMixin, UserPassesTestMixin, UpdateView):
    """
    Edit an existing pass paper
    """
    model = PassPaper
    form_class = PassPaperForm
    template_name = 'study/passpaper_form.html'
    
    def test_func(self):
        paper = self.get_object()
        # Allow if user is uploader, admin, or has setter/teacher role
        return (
            self.request.user == paper.uploaded_by or
            self.request.user.is_staff or
            self.request.user.profile.role in ['setter', 'teacher', 'admin']
        )
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = f'Edit: {self.object.title}'
        context['is_edit'] = True
        return context
    
    def form_valid(self, form):
        messages.success(self.request, "✅ Pass paper updated successfully!")
        return super().form_valid(form)
    
    def get_success_url(self):
        return reverse_lazy('study:passpaper_detail', kwargs={'pk': self.object.pk})


# ==================== DELETE PASS PAPER ====================

class PassPaperDeleteView(LoginRequiredMixin, UserPassesTestMixin, DeleteView):
    """
    Delete a pass paper
    """
    model = PassPaper
    template_name = 'study/passpaper_confirm_delete.html'
    success_url = reverse_lazy('study:passpaper_list')
    
    def test_func(self):
        paper = self.get_object()
        # Allow if user is uploader, admin, or has admin role
        return (
            self.request.user == paper.uploaded_by or
            self.request.user.is_staff or
            self.request.user.profile.role == 'admin'
        )
    
    def delete(self, request, *args, **kwargs):
        messages.success(request, "✅ Pass paper deleted successfully!")
        return super().delete(request, *args, **kwargs)


# ==================== DOWNLOAD PASS PAPER ====================

@login_required
def download_passpaper(request, pk):
    """
    Download a pass paper (handles credit deduction)
    """
    paper = get_object_or_404(PassPaper, pk=pk)
    
    # Check if paper is public
    if not paper.is_public and not request.user.is_staff:
        messages.error(request, "This paper is not available for download.")
        return redirect('study:passpaper_list')
    
    # Check credits if required
    if paper.requires_credits > 0:
        if request.user.credits < paper.requires_credits:
            messages.error(
                request, 
                f"Insufficient credits. You need {paper.requires_credits} credits but you have {request.user.credits}."
            )
            return redirect('study:passpaper_detail', pk=pk)
        
        # Deduct credits
        request.user.credits -= paper.requires_credits
        request.user.save()
        messages.info(request, f"{paper.requires_credits} credits deducted.")
    
    # Increment download count
    paper.download_count += 1
    paper.save(update_fields=['download_count'])
    
    # Log download (optional)
    # DownloadLog.objects.create(user=request.user, paper=paper)
    
    # Redirect to Cloudinary file
    return redirect(paper.file.url)


# ==================== BULK UPLOAD PASS PAPERS ====================

@login_required
@user_passes_test(lambda u: u.profile.role in ['admin'])
def bulk_upload_passpapers(request):
    """
    Bulk upload multiple pass papers via ZIP or CSV (admin only)
    """
    if request.method == 'POST':
        # Handle ZIP file upload
        zip_file = request.FILES.get('zip_file')
        csv_file = request.FILES.get('csv_file')
        
        if not zip_file and not csv_file:
            messages.error(request, "Please upload a ZIP file or CSV file.")
            return redirect('study:bulk_upload_passpapers')
        
        # Process bulk upload (simplified - you'd need to implement extraction)
        messages.success(request, f"Bulk upload feature coming soon!")
        return redirect('study:passpaper_list')
    
    return render(request, 'study/bulk_upload.html')


# ==================== MY UPLOADS (for setters/teachers) ====================

class MyUploadsView(LoginRequiredMixin, ListView):
    """
    View papers uploaded by the current user
    """
    model = PassPaper
    template_name = 'study/my_uploads.html'
    context_object_name = 'papers'
    paginate_by = 20
    
    def get_queryset(self):
        return PassPaper.objects.filter(
            uploaded_by=self.request.user
        ).select_related('subject', 'education_level').order_by('-uploaded_at')
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['total_downloads'] = self.get_queryset().aggregate(
            total=models.Sum('download_count')
        )['total'] or 0
        context['total_views'] = self.get_queryset().aggregate(
            total=models.Sum('view_count')
        )['total'] or 0
        return context


# ==================== PASS PAPER STATISTICS (for admins) ====================

@login_required
@user_passes_test(lambda u: u.is_staff or u.profile.role == 'admin')
def passpaper_statistics(request):
    """
    View statistics about pass papers (admin only)
    """
    total_papers = PassPaper.objects.count()
    total_downloads = PassPaper.objects.aggregate(total=models.Sum('download_count'))['total'] or 0
    total_views = PassPaper.objects.aggregate(total=models.Sum('view_count'))['total'] or 0
    
    # Most downloaded papers
    top_downloaded = PassPaper.objects.order_by('-download_count')[:10]
    
    # Papers by subject
    papers_by_subject = PassPaper.objects.values(
        'subject__name'
    ).annotate(
        count=models.Count('id'),
        downloads=models.Sum('download_count')
    ).order_by('-count')
    
    # Papers by year
    papers_by_year = PassPaper.objects.values('year').annotate(
        count=models.Count('id')
    ).order_by('-year')
    
    context = {
        'total_papers': total_papers,
        'total_downloads': total_downloads,
        'total_views': total_views,
        'top_downloaded': top_downloaded,
        'papers_by_subject': papers_by_subject,
        'papers_by_year': papers_by_year,
    }
    
    return render(request, 'study/passpaper_statistics.html', context)


# ==================== FEATURED PASS PAPERS (for homepage) ====================

def get_featured_passpapers(limit=6):
    """
    Utility function to get featured pass papers for homepage
    """
    return PassPaper.objects.filter(
        is_public=True
    ).select_related(
        'subject', 'education_level'
    ).order_by('-year', '-download_count')[:limit]