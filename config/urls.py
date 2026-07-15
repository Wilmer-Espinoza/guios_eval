from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

from apps.evaluations import views as evaluation_views


urlpatterns = [
    path("admin/", admin.site.urls),
    path("admin-django/", RedirectView.as_view(url="/admin/", permanent=True)),
    path("", evaluation_views.home_redirect, name="home"),
    path("dashboard/", evaluation_views.dashboard, name="dashboard"),
    path("", include("apps.accounts.urls")),
    path("", include("apps.catalog.urls")),
    path("", include("apps.evaluations.urls")),
    path("", include("apps.ai_assistant.urls")),
    path("", include("apps.reports.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
