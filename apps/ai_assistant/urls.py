from django.urls import path

from . import views


app_name = "ai_assistant"

urlpatterns = [
    path(
        "evaluaciones/<int:evaluation_id>/asistente/explicar-resultado/",
        views.result_explanation,
        name="result_explanation",
    ),
    path(
        "evaluaciones/<int:evaluation_id>/factores/<int:factor_id>/asistente/justificar/",
        views.importance_justification,
        name="importance_justification",
    ),
    path(
        "asistente/ayuda/<str:section>/",
        views.section_help,
        name="section_help",
    ),
]

