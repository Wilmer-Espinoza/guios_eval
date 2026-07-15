from django.contrib import admin

from .models import GeneratedReport


@admin.register(GeneratedReport)
class GeneratedReportAdmin(admin.ModelAdmin):
    list_display = (
        "evaluation",
        "version",
        "status",
        "generated_by",
        "generated_at",
        "file_name",
    )
    list_filter = ("status", "generated_at")
    search_fields = (
        "evaluation__organization__nombre",
        "evaluation__software__nombre",
        "generated_by__username",
        "file_name",
    )
    readonly_fields = ("generated_at", "result_calculated_at")
    list_select_related = (
        "evaluation",
        "evaluation__organization",
        "evaluation__software",
        "generated_by",
    )
