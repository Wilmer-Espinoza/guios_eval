from django.contrib import admin

from .models import Dimension, Factor, Organization, Software, Subfactor


admin.site.site_header = "Administración GUIOS Eval"
admin.site.site_title = "GUIOS Eval"
admin.site.index_title = "Catálogo y usuarios"


@admin.action(description="Activar registros seleccionados")
def activate_records(modeladmin, request, queryset):
    queryset.update(is_active=True)


@admin.action(description="Desactivar registros seleccionados")
def deactivate_records(modeladmin, request, queryset):
    queryset.update(is_active=False)


@admin.register(Dimension)
class DimensionAdmin(admin.ModelAdmin):
    list_display = ("nombre", "codigo", "orden", "is_active")
    list_editable = ("orden", "is_active")
    search_fields = ("nombre", "codigo")
    actions = (activate_records, deactivate_records)


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ("nombre", "ruc", "sector", "correo_institucional", "is_active")
    list_filter = ("sector", "is_active")
    search_fields = ("nombre", "ruc", "correo_institucional")
    readonly_fields = ("created_at", "updated_at")
    actions = (activate_records, deactivate_records)


@admin.register(Software)
class SoftwareAdmin(admin.ModelAdmin):
    list_display = ("nombre", "version", "tipo", "proveedor", "licencia", "is_active")
    list_filter = ("tipo", "licencia", "is_active")
    search_fields = ("nombre", "version", "proveedor")
    readonly_fields = ("created_at", "updated_at")
    actions = (activate_records, deactivate_records)


class SubfactorInline(admin.TabularInline):
    model = Subfactor
    extra = 0
    fields = ("nombre", "orden", "is_active")
    show_change_link = True
    can_delete = False


@admin.register(Factor)
class FactorAdmin(admin.ModelAdmin):
    list_display = (
        "nombre",
        "dimension",
        "importancia_experto",
        "literature_status",
        "literature_source",
        "literature_updated_at",
        "importancia_sugerida",
        "alcance_predeterminado",
        "orden",
        "is_active",
    )
    list_filter = ("dimension", "alcance_predeterminado", "importancia_sugerida", "is_active")
    search_fields = ("nombre", "descripcion")
    list_select_related = ("dimension", "literature_metric")
    readonly_fields = ("importancia_literatura", "importancia_sugerida", "created_at", "updated_at")
    actions = (activate_records, deactivate_records)
    inlines = (SubfactorInline,)

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="Importancia literatura")
    def literature_status(self, obj):
        if not hasattr(obj, "literature_metric"):
            return "No calculada"
        return obj.get_importancia_literatura_display()

    @admin.display(description="Fuente")
    def literature_source(self, obj):
        if not hasattr(obj, "literature_metric"):
            return "Base académica"
        return obj.literature_metric.get_source_used_display()

    @admin.display(description="Actualizada")
    def literature_updated_at(self, obj):
        if not hasattr(obj, "literature_metric"):
            return "—"
        return obj.literature_metric.calculated_at


@admin.register(Subfactor)
class SubfactorAdmin(admin.ModelAdmin):
    list_display = ("short_name", "factor", "orden", "is_active")
    list_filter = ("factor__dimension", "factor", "is_active")
    search_fields = ("nombre", "factor__nombre")
    list_select_related = ("factor", "factor__dimension")
    readonly_fields = ("created_at", "updated_at")
    actions = (activate_records, deactivate_records)

    @admin.display(description="Nombre")
    def short_name(self, obj):
        return obj.nombre if len(obj.nombre) <= 90 else f"{obj.nombre[:87]}..."

    def has_delete_permission(self, request, obj=None):
        return False
