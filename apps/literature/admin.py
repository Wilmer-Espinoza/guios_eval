from django.contrib import admin

from .models import (
    EvaluationFactorEvidence,
    FactorEvidence,
    FactorKeyword,
    LiteratureMetric,
    LiteratureSource,
)


@admin.register(LiteratureSource)
class LiteratureSourceAdmin(admin.ModelAdmin):
    list_display = ("nombre", "codigo", "is_active")
    list_editable = ("is_active",)
    search_fields = ("nombre", "codigo")


@admin.register(FactorKeyword)
class FactorKeywordAdmin(admin.ModelAdmin):
    list_display = ("factor", "keyword", "is_active")
    list_filter = ("is_active", "factor__dimension")
    search_fields = ("factor__nombre", "keyword")
    list_select_related = ("factor",)


@admin.register(FactorEvidence)
class FactorEvidenceAdmin(admin.ModelAdmin):
    list_display = ("factor", "source", "total_results", "citation_count", "fetched_at")
    list_filter = ("source", "factor__dimension")
    search_fields = ("factor__nombre", "query")
    readonly_fields = ("fetched_at", "metadata_resumen")
    list_select_related = ("factor", "source")


@admin.register(LiteratureMetric)
class LiteratureMetricAdmin(admin.ModelAdmin):
    list_display = (
        "factor",
        "importancia_literatura",
        "normalized_score",
        "source_used",
        "openalex_results",
        "scopus_results",
        "calculated_at",
    )
    list_filter = ("importancia_literatura", "source_used", "factor__dimension")
    search_fields = ("factor__nombre",)
    readonly_fields = ("calculated_at",)
    list_select_related = ("factor",)


@admin.register(EvaluationFactorEvidence)
class EvaluationFactorEvidenceAdmin(admin.ModelAdmin):
    list_display = (
        "evaluation_factor",
        "software_name",
        "source",
        "total_results",
        "citation_count",
        "fetched_at",
    )
    list_filter = ("source", "evaluation_factor__evaluation__status")
    search_fields = (
        "software_name",
        "evaluation_factor__factor_name_snapshot",
        "query",
    )
    readonly_fields = ("fetched_at", "metadata_resumen")
    list_select_related = ("evaluation_factor", "source")
