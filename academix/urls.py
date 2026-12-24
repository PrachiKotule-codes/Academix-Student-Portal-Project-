from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.shortcuts import redirect
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('accounts/', include('accounts.urls')),
    path('', include('homework.urls')),
    path('', lambda request: redirect('role_redirect')),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)