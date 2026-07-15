from django.db import models
from django.db.models.functions import Lower

from apps.catalog.models import Factor, ImportanceLevel
from apps.literature.constants import IMPORTANCE_SOURCE_CHOICES, SOURCE_BASE


class LiteratureSource(models.Model):
    nombre = models.CharField("nombre", max_length=80)
    codigo = models.CharField("código", max_length=30, unique=True)
    descripcion = models.TextField("descripción", blank=True)
    is_active = models.BooleanField("activa", default=True, db_index=True)

    class Meta:
        verbose_name = "fuente bibliográfica"
        verbose_name_plural = "fuentes bibliográficas"
        ordering = ("nombre",)
        constraints = [
            models.UniqueConstraint(Lower("nombre"), name="literature_source_name_ci_unique"),
        ]

    def __str__(self):
        return self.nombre


class FactorKeyword(models.Model):
    factor = models.ForeignKey(
        Factor,
        verbose_name="factor",
        on_delete=models.CASCADE,
        related_name="literature_keywords",
    )
    keyword = models.CharField("palabra clave", max_length=160)
    is_active = models.BooleanField("activa", default=True, db_index=True)

    class Meta:
        verbose_name = "palabra clave de factor"
        verbose_name_plural = "palabras clave de factores"
        ordering = ("factor__nombre", "keyword")
        constraints = [
            models.UniqueConstraint(
                models.F("factor"),
                Lower("keyword"),
                name="literature_factor_keyword_ci_unique",
            ),
            models.CheckConstraint(
                condition=~models.Q(keyword=""),
                name="literature_keyword_not_empty",
            ),
        ]

    def __str__(self):
        return f"{self.factor.nombre}: {self.keyword}"


class FactorEvidence(models.Model):
    factor = models.ForeignKey(
        Factor,
        verbose_name="factor",
        on_delete=models.CASCADE,
        related_name="literature_evidence",
    )
    source = models.ForeignKey(
        LiteratureSource,
        verbose_name="fuente",
        on_delete=models.PROTECT,
        related_name="factor_evidence",
    )
    query = models.TextField("consulta")
    total_results = models.PositiveIntegerField("resultados", default=0)
    citation_count = models.PositiveBigIntegerField("citas", default=0)
    year_min = models.PositiveSmallIntegerField("año mínimo", null=True, blank=True)
    year_max = models.PositiveSmallIntegerField("año máximo", null=True, blank=True)
    metadata_resumen = models.JSONField("metadatos resumidos", default=dict, blank=True)
    fetched_at = models.DateTimeField("fecha de consulta", auto_now=True)

    class Meta:
        verbose_name = "evidencia bibliográfica"
        verbose_name_plural = "evidencias bibliográficas"
        ordering = ("factor__nombre", "source__nombre")
        constraints = [
            models.UniqueConstraint(
                fields=("factor", "source"),
                name="literature_evidence_factor_source_unique",
            ),
        ]

    def __str__(self):
        return f"{self.factor.nombre} · {self.source.nombre}"


class EvaluationFactorEvidence(models.Model):
    evaluation_factor = models.ForeignKey(
        "evaluations.EvaluationFactor",
        verbose_name="factor de evaluación",
        on_delete=models.CASCADE,
        related_name="contextual_literature_evidence",
    )
    source = models.ForeignKey(
        LiteratureSource,
        verbose_name="fuente",
        on_delete=models.PROTECT,
        related_name="evaluation_factor_evidence",
    )
    software_name = models.CharField("software", max_length=180)
    query = models.TextField("consulta")
    total_results = models.PositiveIntegerField("resultados", default=0)
    citation_count = models.PositiveBigIntegerField("citas", default=0)
    year_min = models.PositiveSmallIntegerField("año mínimo", null=True, blank=True)
    year_max = models.PositiveSmallIntegerField("año máximo", null=True, blank=True)
    metadata_resumen = models.JSONField("metadatos resumidos", default=dict, blank=True)
    fetched_at = models.DateTimeField("fecha de consulta", auto_now=True)

    class Meta:
        verbose_name = "evidencia contextual de evaluación"
        verbose_name_plural = "evidencias contextuales de evaluaciones"
        ordering = ("evaluation_factor__orden", "source__nombre")
        constraints = [
            models.UniqueConstraint(
                fields=("evaluation_factor", "source"),
                name="literature_evaluation_factor_source_unique",
            ),
        ]

    def __str__(self):
        return f"{self.evaluation_factor.factor_name_snapshot} · {self.source.nombre}"


class LiteratureMetric(models.Model):
    factor = models.OneToOneField(
        Factor,
        verbose_name="factor",
        on_delete=models.CASCADE,
        related_name="literature_metric",
    )
    openalex_results = models.PositiveIntegerField("resultados OpenAlex", default=0)
    openalex_citations = models.PositiveBigIntegerField("citas OpenAlex", default=0)
    scopus_results = models.PositiveIntegerField("resultados Scopus", default=0)
    scopus_citations = models.PositiveBigIntegerField("citas Scopus", default=0)
    normalized_score = models.DecimalField(
        "puntuación normalizada",
        max_digits=8,
        decimal_places=6,
        default=0,
    )
    importancia_literatura = models.PositiveSmallIntegerField(
        "importancia de literatura",
        choices=ImportanceLevel.choices,
    )
    source_used = models.CharField(
        "fuente utilizada",
        max_length=30,
        choices=IMPORTANCE_SOURCE_CHOICES,
        default=SOURCE_BASE,
    )
    calculated_at = models.DateTimeField("fecha de cálculo", auto_now=True)

    class Meta:
        verbose_name = "métrica de literatura"
        verbose_name_plural = "métricas de literatura"
        ordering = ("factor__nombre",)
        constraints = [
            models.CheckConstraint(
                condition=models.Q(normalized_score__range=(0, 1)),
                name="literature_metric_score_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(importancia_literatura__range=(1, 4)),
                name="literature_metric_importance_valid",
            ),
        ]

    def __str__(self):
        return f"{self.factor.nombre}: {self.get_importancia_literatura_display()}"
