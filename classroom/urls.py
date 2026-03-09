from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path('', include('trends.urls')),
    path('admin/', admin.site.urls),
    path('exams/', include('exams.urls', namespace='exams')),
    path('study/', include('study.urls', namespace='study')),  # Add this
    
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)