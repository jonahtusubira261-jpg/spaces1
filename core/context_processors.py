# core/context_processors.py
from django.conf import settings

def cloudinary_settings(request):
    return {
        'cloudinary_cloud_name': settings.CLOUDINARY_CLOUD_NAME,
    }