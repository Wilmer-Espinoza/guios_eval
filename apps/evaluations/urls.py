from django.urls import path

from . import views


app_name = "evaluations"

urlpatterns = [
    path("evaluaciones/", views.index, name="index"),
    path("evaluaciones/nueva/", views.create, name="create"),
    path("evaluaciones/continuar/", views.continue_evaluation, name="continue"),
    path("evaluaciones/<int:evaluation_id>/datos-generales/", views.general_data, name="general_data"),
    path("evaluaciones/<int:evaluation_id>/factores/", views.factors, name="factors"),
    path(
        "evaluaciones/<int:evaluation_id>/factores/<int:factor_id>/autosave/",
        views.factor_autosave,
        name="factor_autosave",
    ),
    path("evaluaciones/<int:evaluation_id>/subfactores/", views.subfactors, name="subfactors"),
    path(
        "evaluaciones/<int:evaluation_id>/subfactores/<int:subfactor_id>/autosave/",
        views.subfactor_autosave,
        name="subfactor_autosave",
    ),
    path("evaluaciones/<int:evaluation_id>/resultado/", views.result, name="result"),
    path("resultados/", views.results, name="results"),
]
