from django.conf import settings
from django.db import models

from apps.evaluations.models import Evaluation, EvaluationFactor


class AnalysisType(models.TextChoices):
    RESULT_EXPLANATION = "RESULT_EXPLANATION", "Explicación de resultado"
    SECTION_HELP = "SECTION_HELP", "Ayuda de sección"
    SUGGESTED_IMPORTANCE_JUSTIFICATION = (
        "SUGGESTED_IMPORTANCE_JUSTIFICATION",
        "Justificación de importancia sugerida",
    )


class AnalysisStatus(models.TextChoices):
    GENERATED = "GENERATED", "Generado"
    FAILED = "FAILED", "Fallido"


class AIAnalysis(models.Model):
    evaluation = models.ForeignKey(
        Evaluation,
        verbose_name="evaluación",
        on_delete=models.CASCADE,
        related_name="ai_analyses",
        null=True,
        blank=True,
    )
    evaluation_factor = models.ForeignKey(
        EvaluationFactor,
        verbose_name="factor de evaluación",
        on_delete=models.SET_NULL,
        related_name="ai_analyses",
        null=True,
        blank=True,
    )
    generated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="generado por",
        on_delete=models.PROTECT,
        related_name="generated_ai_analyses",
    )
    generated_at = models.DateTimeField("fecha de generación", auto_now_add=True)
    result_calculated_at = models.DateTimeField(
        "fecha del resultado utilizado",
        null=True,
        blank=True,
    )
    analysis_type = models.CharField(
        "tipo de análisis",
        max_length=45,
        choices=AnalysisType.choices,
        db_index=True,
    )
    status = models.CharField(
        "estado",
        max_length=12,
        choices=AnalysisStatus.choices,
        default=AnalysisStatus.GENERATED,
        db_index=True,
    )
    prompt_version = models.CharField("versión del prompt", max_length=50)
    model_used = models.CharField("modelo utilizado", max_length=100, blank=True)
    content = models.TextField("contenido", blank=True)
    error_message = models.TextField("mensaje de error", blank=True)

    class Meta:
        verbose_name = "análisis de IA"
        verbose_name_plural = "análisis de IA"
        ordering = ("-generated_at", "-pk")
        indexes = [
            models.Index(
                fields=("evaluation", "analysis_type", "status"),
                name="ai_analysis_eval_type_idx",
            ),
        ]

    def __str__(self):
        target = f"Evaluación {self.evaluation_id}" if self.evaluation_id else "Ayuda general"
        return f"{target} · {self.get_analysis_type_display()}"
