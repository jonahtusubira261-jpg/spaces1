import uuid
from django.db import models
from django.utils.translation import gettext_lazy as _
from django.conf import settings
from cloudinary.models import CloudinaryField
from trends.models import Subject, Topic, EducationLevel, SkillDomain
from trends.constants import AccessLevel
from .constants import ResourceType, UIDPrefix
import cloudinary
import cloudinary.uploader

User = settings.AUTH_USER_MODEL


class StudyResource(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(_('title'), max_length=200)
    description = models.TextField(_('description'))
    resource_type = models.CharField(
        _('resource type'),
        max_length=20,
        choices=ResourceType.CHOICES,
        default=ResourceType.TEXT
    )
    file = CloudinaryField(
        'file',
        resource_type='auto',
        folder='study_resources/',
        blank=True,
        null=True
    )
    content = models.TextField(_('content'), blank=True)
    creator = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='study_resources'
    )
    created_at = models.DateTimeField(_('created at'), auto_now_add=True)
    subjects = models.ManyToManyField(Subject, blank=True)
    topics = models.ManyToManyField(Topic, blank=True)
    access_level = models.CharField(
        _('access level'),
        max_length=20,
        choices=AccessLevel.ACCESS_LEVEL_CHOICES,
        default=AccessLevel.PUBLIC
    )
    access_cost = models.PositiveIntegerField(
        _('access cost'),
        default=0
    )
    education_level = models.ForeignKey(
        EducationLevel,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    skill_domains = models.ManyToManyField(
        SkillDomain,
        blank=True,
    )
    thumbnail = CloudinaryField(
        'thumbnail',
        folder='resource_thumbnails/',
        blank=True,
        null=True,
        transformation=[
            {'width': 400, 'height': 300, 'crop': 'fill'},
            {'quality': 'auto'},
            {'fetch_format': 'auto'}
        ]
    )
    transcript = models.TextField(
        _('transcript'),
        blank=True
    )
    duration = models.PositiveIntegerField(
        _('duration (seconds)'),
        blank=True,
        null=True
    )

    def __str__(self):
        return self.title

    @property
    def uid(self):
        return f"{UIDPrefix.RESOURCE}-{str(self.id)[:7]}"

    def get_duration_display(self):
        if not self.duration:
            return None
        minutes = self.duration // 60
        seconds = self.duration % 60
        return f"{minutes}:{seconds:02d}"

    def generate_thumbnail(self):
        """
        Generate thumbnail for video resources using Cloudinary
        """
        if self.resource_type == ResourceType.VIDEO and self.file and not self.thumbnail:
            try:
                public_id = self.file.public_id
                thumbnail_url = cloudinary.CloudinaryVideo(public_id).video_thumbnail(
                    width=400,
                    height=300,
                    crop='fill',
                    start_offset='2'
                )
                result = cloudinary.uploader.upload(
                    thumbnail_url,
                    folder='resource_thumbnails/',
                    public_id=f"{public_id}_thumb",
                    overwrite=True,
                    transformation=[
                        {'width': 400, 'height': 300, 'crop': 'fill'},
                        {'quality': 'auto'},
                        {'fetch_format': 'auto'}
                    ]
                )
                self.thumbnail = result['public_id']
                return True
            except Exception as e:
                print(f"Error generating thumbnail: {e}")
                return False
        return False

    def clean(self):
        """Add validation logic if needed"""
        pass


class ResourceCategory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(_('name'), max_length=100)
    description = models.TextField(_('description'), blank=True)

    def __str__(self):
        return self.name

    @property
    def uid(self):
        return f"{UIDPrefix.CATEGORY}-{str(self.id)[:7]}"


class ResourceBookmark(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='resource_bookmarks'
    )
    resource = models.ForeignKey(
        StudyResource,
        on_delete=models.CASCADE,
        related_name='bookmarks'
    )
    created_at = models.DateTimeField(_('created at'), auto_now_add=True)

    class Meta:
        unique_together = [('user', 'resource')]

    def __str__(self):
        return f"{self.user.username} bookmarked {self.resource.title}"

    @property
    def uid(self):
        return f"{UIDPrefix.BOOKMARK}-{str(self.id)[:7]}"



class PassPaper(models.Model):
    """
    Past exam papers for student practice and reference
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    
    # File storage on Cloudinary
    file = CloudinaryField(
        'file',
        resource_type='auto',  # Auto-detect PDF, TXT, etc.
        folder='pass_papers/',
        null=True,
        blank=True
    )
    
    # Metadata
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    education_level = models.ForeignKey(EducationLevel, on_delete=models.CASCADE)
    year = models.IntegerField(help_text="Year of the exam")
    term = models.CharField(max_length=20, choices=[
        ('TERM1', 'Term 1'),
        ('TERM2', 'Term 2'),
        ('TERM3', 'Term 3'),
        ('YEARLY', 'Yearly'),
    ], default='YEARLY')
    
    # Paper type
    paper_type = models.CharField(max_length=20, choices=[
        ('QUESTION', 'Question Paper'),
        ('MARKING_SCHEME', 'Marking Scheme'),
        ('BOTH', 'Question Paper + Marking Scheme'),
    ], default='QUESTION')
    
    # Statistics
    download_count = models.PositiveIntegerField(default=0)
    view_count = models.PositiveIntegerField(default=0)
    
    # Timestamps
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    # Access control
    is_public = models.BooleanField(default=True)
    requires_credits = models.PositiveIntegerField(default=0)
    
    class Meta:
        ordering = ['-year', 'subject__name']
    
    def __str__(self):
        return f"{self.subject.name} - {self.year} ({self.get_term_display()})"
    
    @property
    def uid(self):
        return f"pp-{str(self.id)[:7]}"
    
    @property
    def file_url(self):
        """Get optimized Cloudinary URL"""
        if self.file:
            return self.file.url
        return None
    
    @property
    def thumbnail_url(self):
        """Generate thumbnail for PDFs"""
        if self.file and self.file.resource_type == 'raw' and self.file.format == 'pdf':
            # Cloudinary can generate PDF thumbnails
            return self.file.build_url(format='jpg', page=1, width=200, height=280, crop='fill')
        return None
    
    def increment_download(self):
        self.download_count += 1
        self.save(update_fields=['download_count'])        