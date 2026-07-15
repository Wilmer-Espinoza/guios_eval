from django.conf import settings
from django.db import models

from apps.catalog.models import Factor, ImportanceLevel, Organization, Scope, Software, Subfactor
from apps.literature.constants import IMPORTANCE_SOURCE_CHOICES, SOURCE_BASE


class EvaluationStatus(models.TextChoices):
    BORRADOR = "BORRADOR", "Borrador"
    DATOS_COMPLETOS = "DATOS_COMPLETOS", "Datos completos"
    FACTORES_COMPLETOS = "FACTORES_COMPLETOS", "Factores completos"
    SUBFACTORES_EN_PROCESO = "SUBFACTORES_EN_PROCESO", "Subfactores en proceso"
    SUBFACTORES_COMPLETOS = "SUBFACTORES_COMPLETOS", "Subfactores completos"
    RESULTADO_GENERADO = "RESULTADO_GENERADO", "Resultado generado"
    REPORTE_DISPONIBLE = "REPORTE_DISPONIBLE", "Reporte disponible"


class EvaluationStep(models.TextChoices):
    DATOS_GENERALES = "DATOS_GENERALES", "Datos generales"
    FACTORES = "FACTORES", "Factores relevantes"
    SUBFACTORES = "SUBFACTORES", "Subfactores"
    RESULTADO = "RESULTADO", "Resultado"
    REPORTE = "REPORTE", "Reporte"


class ComplianceLevel(models.IntegerChoices):
    NO_CUMPLE = 1, "No cumple"
    NO_SE_CONOCE = 2, "No se conoce si cumple"
    CUMPLE_PARCIALMENTE = 3, "Cumple parcialmente"
    CUMPLE = 4, "Cumple"


class FodaClassification(models.TextChoices):
    FORTALEZA = "FORTALEZA", "Fortaleza"
    OPORTUNIDAD = "OPORTUNIDAD", "Oportunidad"
    DEBILIDAD = "DEBILIDAD", "Debilidad"
    AMENAZA = "AMENAZA", "Amenaza"


class RecommendationCode(models.TextChoices):
    ADOPTAR = "A", "Adoptar"
    OBSERVACIONES = "B", "Adoptar con observaciones"
    NO_ADOPTAR = "C", "Mejorar antes de adoptar"


class ResultStatus(models.TextChoices):
    VIGENTE = "VIGENTE", "Vigente"
    INVALIDADO = "INVALIDADO", "Invalidado"


class Evaluation(models.Model):
    organization = models.ForeignKey(
        Organization,
        verbose_name="organización",
        on_delete=models.PROTECT,
        related_name="evaluations",
    )
    software = models.ForeignKey(
        Software,
        verbose_name="software",
        on_delete=models.PROTECT,
        related_name="evaluations",
    )
    responsible_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="usuario responsable",
        on_delete=models.PROTECT,
        related_name="guios_evaluations",
    )
    status = models.CharField(
        "estado",
        max_length=40,
        choices=EvaluationStatus.choices,
        default=EvaluationStatus.BORRADOR,
        db_index=True,
    )
    current_step = models.CharField(
        "paso actual",
        max_length=30,
        choices=EvaluationStep.choices,
        default=EvaluationStep.DATOS_GENERALES,
    )
    started_at = models.DateTimeField("fecha de inicio", auto_now_add=True)
    updated_at = models.DateTimeField("última actualización", auto_now=True)
    completed_at = models.DateTimeField("fecha de finalización", null=True, blank=True)
    observations = models.TextField("observaciones", blank=True)

    class Meta:
        verbose_name = "evaluación"
        verbose_name_plural = "evaluaciones"
        ordering = ("-updated_at", "-started_at")
        indexes = [
            models.Index(fields=("responsible_user", "status"), name="evaluation_user_status_idx"),
        ]

    def __str__(self):
        return f"{self.software} en {self.organization.nombre}"


class EvaluationFactor(models.Model):
    evaluation = models.ForeignKey(
        Evaluation,
        verbose_name="evaluación",
        on_delete=models.CASCADE,
        related_name="evaluation_factors",
    )
    original_factor = models.ForeignKey(
        Factor,
        verbose_name="factor original",
        on_delete=models.PROTECT,
        related_name="evaluation_snapshots",
    )
    factor_name_snapshot = models.CharField("nombre del factor", max_length=180)
    dimension_name_snapshot = models.CharField("nombre de la dimensión", max_length=80)
    description_snapshot = models.TextField("descripción", blank=True)
    importancia_sugerida = models.PositiveSmallIntegerField(
        "importancia sugerida",
        choices=ImportanceLevel.choices,
    )
    importancia_experto_snapshot = models.PositiveSmallIntegerField(
        "importancia del experto al crear snapshot",
        choices=ImportanceLevel.choices,
        default=ImportanceLevel.IMPORTANTE,
    )
    importancia_literatura_snapshot = models.PositiveSmallIntegerField(
        "importancia de literatura al crear snapshot",
        choices=ImportanceLevel.choices,
        default=ImportanceLevel.OPCIONAL,
    )
    importance_source_snapshot = models.CharField(
        "fuente de importancia sugerida",
        max_length=30,
        choices=IMPORTANCE_SOURCE_CHOICES,
        default=SOURCE_BASE,
    )
    literature_calculated_at = models.DateTimeField(
        "literatura calculada al crear snapshot",
        null=True,
        blank=True,
    )
    literature_evidence_snapshot = models.JSONField(
        "evidencia bibliográfica al crear snapshot",
        default=dict,
        blank=True,
    )
    openalex_results_snapshot = models.PositiveIntegerField(
        "resultados OpenAlex al crear snapshot",
        default=0,
    )
    scopus_results_snapshot = models.PositiveIntegerField(
        "resultados Scopus al crear snapshot",
        default=0,
    )
    literature_citations_snapshot = models.PositiveBigIntegerField(
        "citas bibliográficas al crear snapshot",
        default=0,
    )
    contextual_evidence_snapshot = models.JSONField(
        "evidencia bibliográfica contextual del software",
        default=dict,
        blank=True,
    )
    contextual_literature_updated_at = models.DateTimeField(
        "fecha de evidencia contextual",
        null=True,
        blank=True,
    )
    importancia_decisor = models.PositiveSmallIntegerField(
        "importancia del decisor",
        choices=ImportanceLevel.choices,
        null=True,
        blank=True,
    )
    importancia_relativa = models.PositiveSmallIntegerField(
        "importancia relativa",
        choices=ImportanceLevel.choices,
        null=True,
        blank=True,
    )
    is_relevant = models.BooleanField("relevante", default=False, db_index=True)
    alcance = models.CharField("alcance", max_length=10, choices=Scope.choices)
    ponderacion_media = models.DecimalField(
        "ponderación media",
        max_digits=4,
        decimal_places=2,
        null=True,
        blank=True,
    )
    foda = models.CharField(
        "clasificación FODA",
        max_length=20,
        choices=FodaClassification.choices,
        null=True,
        blank=True,
    )
    orden = models.PositiveSmallIntegerField("orden", default=0)
    created_at = models.DateTimeField("fecha de creación", auto_now_add=True)
    updated_at = models.DateTimeField("última actualización", auto_now=True)

    class Meta:
        verbose_name = "factor de evaluación"
        verbose_name_plural = "factores de evaluación"
        ordering = ("orden", "factor_name_snapshot")
        constraints = [
            models.UniqueConstraint(
                fields=("evaluation", "original_factor"),
                name="evaluation_factor_snapshot_unique",
            ),
            models.CheckConstraint(
                condition=models.Q(importancia_sugerida__range=(1, 4)),
                name="evaluation_factor_suggested_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(importancia_decisor__isnull=True)
                | models.Q(importancia_decisor__range=(1, 4)),
                name="evaluation_factor_decision_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(importancia_relativa__isnull=True)
                | models.Q(importancia_relativa__range=(1, 4)),
                name="evaluation_factor_relative_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(ponderacion_media__isnull=True)
                | models.Q(ponderacion_media__range=(1, 4)),
                name="evaluation_factor_mean_weight_valid",
            ),
        ]

    def __str__(self):
        return f"{self.evaluation_id}: {self.factor_name_snapshot}"


class EvaluationSubfactor(models.Model):
    evaluation_factor = models.ForeignKey(
        EvaluationFactor,
        verbose_name="factor de evaluación",
        on_delete=models.CASCADE,
        related_name="evaluation_subfactors",
    )
    original_subfactor = models.ForeignKey(
        Subfactor,
        verbose_name="subfactor original",
        on_delete=models.PROTECT,
        related_name="evaluation_snapshots",
    )
    subfactor_name_snapshot = models.CharField("nombre del subfactor", max_length=500)
    description_snapshot = models.TextField("descripción", blank=True)
    nivel_cumplimiento = models.PositiveSmallIntegerField(
        "nivel de cumplimiento",
        choices=ComplianceLevel.choices,
        null=True,
        blank=True,
    )
    ponderacion = models.DecimalField(
        "ponderación",
        max_digits=4,
        decimal_places=2,
        null=True,
        blank=True,
    )
    is_pending = models.BooleanField("pendiente", default=True, db_index=True)
    orden = models.PositiveSmallIntegerField("orden", default=0)
    created_at = models.DateTimeField("fecha de creación", auto_now_add=True)
    updated_at = models.DateTimeField("última actualización", auto_now=True)

    class Meta:
        verbose_name = "subfactor de evaluación"
        verbose_name_plural = "subfactores de evaluación"
        ordering = ("orden", "subfactor_name_snapshot")
        constraints = [
            models.UniqueConstraint(
                fields=("evaluation_factor", "original_subfactor"),
                name="evaluation_subfactor_snapshot_unique",
            ),
            models.CheckConstraint(
                condition=models.Q(nivel_cumplimiento__isnull=True)
                | models.Q(nivel_cumplimiento__range=(1, 4)),
                name="evaluation_subfactor_level_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(ponderacion__isnull=True)
                | models.Q(ponderacion__range=(1, 4)),
                name="evaluation_subfactor_weight_valid",
            ),
        ]

    def __str__(self):
        return f"{self.evaluation_factor.factor_name_snapshot}: {self.subfactor_name_snapshot}"


class EvaluationResult(models.Model):
    evaluation = models.OneToOneField(
        Evaluation,
        verbose_name="evaluación",
        on_delete=models.CASCADE,
        related_name="result",
    )
    status = models.CharField(
        "estado",
        max_length=15,
        choices=ResultStatus.choices,
        default=ResultStatus.VIGENTE,
        db_index=True,
    )
    total_fortalezas = models.PositiveSmallIntegerField("fortalezas", default=0)
    total_oportunidades = models.PositiveSmallIntegerField("oportunidades", default=0)
    total_debilidades = models.PositiveSmallIntegerField("debilidades", default=0)
    total_amenazas = models.PositiveSmallIntegerField("amenazas", default=0)
    puntaje_global = models.DecimalField(
        "puntaje global",
        max_digits=4,
        decimal_places=2,
    )
    recommendation_code = models.CharField(
        "código de recomendación",
        max_length=1,
        choices=RecommendationCode.choices,
    )
    recommendation_title = models.CharField("título", max_length=180)
    recommendation_description = models.TextField("descripción")
    calculated_at = models.DateTimeField("fecha de cálculo", auto_now=True)

    class Meta:
        verbose_name = "resultado de evaluación"
        verbose_name_plural = "resultados de evaluaciones"
        ordering = ("-calculated_at",)
        constraints = [
            models.CheckConstraint(
                condition=models.Q(puntaje_global__range=(1, 4)),
                name="evaluation_result_global_score_valid",
            ),
        ]

    def __str__(self):
        return f"{self.evaluation}: recomendación {self.recommendation_code}"
