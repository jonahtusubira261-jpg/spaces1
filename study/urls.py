from django.urls import path
from .views import *

app_name = 'study'

urlpatterns = [
    path('', StudyResourceListView.as_view(), name='resource_list'),
    path('create/', StudyResourceCreateView.as_view(), name='resource_create'),
    path('<uuid:pk>/', StudyResourceDetailView.as_view(), name='resource_detail'),
    path('<uuid:pk>/edit/', StudyResourceUpdateView.as_view(), name='resource_edit'),
    path('<uuid:pk>/bookmark/', toggle_bookmark, name='toggle_bookmark'),

    path('passpapers/', PassPaperListView.as_view(), name='passpaper_list'),
    path('passpapers/upload/', upload_passpaper, name='upload_passpaper'),
    path('passpapers/bulk-upload/', bulk_upload_passpapers, name='bulk_upload_passpapers'),
    path('passpapers/my-uploads/', MyUploadsView.as_view(), name='my_uploads'),
    path('passpapers/<uuid:pk>/', PassPaperDetailView.as_view(), name='passpaper_detail'),
    path('passpapers/<uuid:pk>/edit/', PassPaperUpdateView.as_view(), name='passpaper_update'),
    path('passpapers/<uuid:pk>/delete/', PassPaperDeleteView.as_view(), name='passpaper_delete'),
    path('passpapers/<uuid:pk>/download/', download_passpaper, name='download_passpaper'),
    path('passpapers/statistics/', passpaper_statistics, name='passpaper_statistics'),
]