from django.conf import settings
from django.db import models

from apps.evaluations.models import Evaluation


class ReportStatus(models.TextChoices):
    GENERATED = "GENERADO", "Generado"
    INVALIDATED = "INVALIDADO", "Invalidado"


class GeneratedReport(models.Model):
    evaluation = models.ForeignKey(
        Evaluation,
        verbose_name="evaluación",
        on_delete=models.CASCADE,
        related_name="generated_reports",
    )
    generated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="generado por",
        on_delete=models.PROTECT,
        related_name="generated_guios_reports",
    )
    generated_at = models.DateTimeField("fecha de generación", auto_now_add=True)
    result_calculated_at = models.DateTimeField("fecha del resultado utilizado")
    version = models.PositiveSmallIntegerField("versión")
    file_name = models.CharField("nombre del archivo", max_length=255)
    status = models.CharField(
        "estado",
        max_length=15,
        choices=ReportStatus.choices,
        default=ReportStatus.GENERATED,
        db_index=True,
    )
    notes = models.TextField("notas", blank=True)

    class Meta:
        verbose_name = "reporte generado"
        verbose_name_plural = "reportes generados"
        ordering = ("-generated_at", "-version")
        constraints = [
            models.UniqueConstraint(
                fields=("evaluation", "version"),
                name="reports_evaluation_version_unique",
            ),
            models.CheckConstraint(
                condition=models.Q(version__gte=1),
                name="reports_version_positive",
            ),
        ]

    def __str__(self):
        return f"{self.evaluation} · v{self.version}"
