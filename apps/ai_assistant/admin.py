from django.contrib import admin

from .models import AIAnalysis


@admin.register(AIAnalysis)
class AIAnalysisAdmin(admin.ModelAdmin):
    list_display = (
        "analysis_type",
        "evaluation",
        "evaluation_factor",
        "generated_by",
        "status",
        "model_used",
        "result_calculated_at",
        "generated_at",
    )
    list_filter = ("analysis_type", "status", "model_used")
    search_fields = (
        "evaluation__organization__nombre",
        "evaluation__software__nombre",
        "evaluation_factor__factor_name_snapshot",
        "content",
    )
    readonly_fields = ("generated_at",)
