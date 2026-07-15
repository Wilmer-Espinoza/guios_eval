from django.urls import path

from . import views


app_name = "reports"

urlpatterns = [
    path("reportes/", views.index, name="index"),
    path("evaluaciones/<int:evaluation_id>/reporte/generar/", views.generate, name="generate"),
    path("evaluaciones/<int:evaluation_id>/reporte/", views.latest_preview, name="latest_preview"),
    path("reportes/<int:report_id>/", views.preview, name="preview"),
    path("reportes/<int:report_id>/descargar/", views.download_pdf, name="download_pdf"),
    path("reportes/<int:report_id>/nueva-version/", views.new_version, name="new_version"),
]
