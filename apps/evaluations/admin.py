from django.contrib import admin

from .models import Evaluation, EvaluationFactor, EvaluationResult, EvaluationSubfactor


class EvaluationFactorInline(admin.TabularInline):
    model = EvaluationFactor
    extra = 0
    fields = (
        "factor_name_snapshot",
        "importancia_sugerida",
        "importancia_decisor",
        "importancia_relativa",
        "is_relevant",
        "ponderacion_media",
        "foda",
    )
    readonly_fields = fields
    can_delete = False
    show_change_link = True


@admin.register(Evaluation)
class EvaluationAdmin(admin.ModelAdmin):
    list_display = ("software", "organization", "responsible_user", "status", "current_step", "updated_at")
    list_filter = ("status", "current_step", "started_at")
    search_fields = ("software__nombre", "organization__nombre", "responsible_user__username")
    readonly_fields = ("started_at", "updated_at", "completed_at")
    inlines = (EvaluationFactorInline,)


@admin.register(EvaluationFactor)
class EvaluationFactorAdmin(admin.ModelAdmin):
    list_display = (
        "factor_name_snapshot",
        "evaluation",
        "importancia_sugerida",
        "importancia_decisor",
        "importancia_relativa",
        "is_relevant",
        "ponderacion_media",
        "foda",
    )
    list_filter = ("dimension_name_snapshot", "is_relevant", "alcance")
    search_fields = ("factor_name_snapshot", "evaluation__software__nombre")


@admin.register(EvaluationSubfactor)
class EvaluationSubfactorAdmin(admin.ModelAdmin):
    list_display = ("short_name", "evaluation_factor", "nivel_cumplimiento", "ponderacion", "is_pending")
    list_filter = ("is_pending", "nivel_cumplimiento")
    search_fields = ("subfactor_name_snapshot", "evaluation_factor__factor_name_snapshot")

    @admin.display(description="Subfactor")
    def short_name(self, obj):
        return obj.subfactor_name_snapshot[:100]


@admin.register(EvaluationResult)
class EvaluationResultAdmin(admin.ModelAdmin):
    list_display = (
        "evaluation",
        "recommendation_code",
        "puntaje_global",
        "status",
        "calculated_at",
    )
    list_filter = ("recommendation_code", "status", "calculated_at")
    search_fields = ("evaluation__software__nombre", "evaluation__organization__nombre")
    readonly_fields = ("calculated_at",)
    list_select_related = ("evaluation", "evaluation__software", "evaluation__organization")
