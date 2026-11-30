from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path

from store.admin import store_admin_site

urlpatterns = [
    path("admin/", store_admin_site.urls),
    path("", include("store.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
