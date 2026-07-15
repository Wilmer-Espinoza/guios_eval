from django.urls import path

from . import views


app_name = "catalog"

urlpatterns = [
    path("administracion/", views.index, name="index"),
    path("administracion/factores/nuevo/", views.factor_create, name="factor_create"),
    path("administracion/factores/<int:factor_id>/editar/", views.factor_edit, name="factor_edit"),
    path("administracion/factores/<int:factor_id>/estado/", views.factor_toggle, name="factor_toggle"),
    path("administracion/factores/<int:factor_id>/subfactores/", views.factor_subfactors, name="factor_subfactors"),
    path("administracion/factores/<int:factor_id>/subfactores/nuevo/", views.subfactor_create, name="subfactor_create"),
    path("administracion/subfactores/<int:subfactor_id>/editar/", views.subfactor_edit, name="subfactor_edit"),
    path("administracion/subfactores/<int:subfactor_id>/estado/", views.subfactor_toggle, name="subfactor_toggle"),
]
