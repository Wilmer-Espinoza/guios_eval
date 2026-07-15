from django.db import models
from django.db.models.functions import Lower


class ImportanceLevel(models.IntegerChoices):
    IRRELEVANTE = 1, "Irrelevante"
    OPCIONAL = 2, "Opcional"
    IMPORTANTE = 3, "Importante"
    FUNDAMENTAL = 4, "Fundamental"


class Scope(models.TextChoices):
    INTERNO = "INTERNO", "Interno"
    EXTERNO = "EXTERNO", "Externo"


class Dimension(models.Model):
    nombre = models.CharField("nombre", max_length=80)
    codigo = models.CharField("codigo", max_length=20, unique=True)
    descripcion = models.TextField("descripción", blank=True)
    orden = models.PositiveSmallIntegerField("orden", default=0)
    is_active = models.BooleanField("activa", default=True, db_index=True)

    class Meta:
        verbose_name = "dimension"
        verbose_name_plural = "dimensiones"
        ordering = ("orden", "nombre")
        constraints = [
            models.UniqueConstraint(Lower("nombre"), name="catalog_dimension_nombre_ci_unique"),
            models.CheckConstraint(condition=models.Q(orden__gte=0), name="catalog_dimension_orden_nonnegative"),
        ]

    def __str__(self):
        return f"{self.nombre} ({self.codigo})"


class Organization(models.Model):
    nombre = models.CharField("nombre", max_length=180)
    ruc = models.CharField("RUC", max_length=20, unique=True, blank=True, null=True)
    sector = models.CharField("sector", max_length=120, blank=True)
    direccion = models.CharField("dirección", max_length=255, blank=True)
    telefono = models.CharField("teléfono", max_length=30, blank=True)
    correo_institucional = models.EmailField("correo institucional", blank=True)
    is_active = models.BooleanField("activa", default=True, db_index=True)
    created_at = models.DateTimeField("fecha de creacion", auto_now_add=True)
    updated_at = models.DateTimeField("ultima actualizacion", auto_now=True)

    class Meta:
        verbose_name = "organización"
        verbose_name_plural = "organizaciones"
        ordering = ("nombre",)
        constraints = [
            models.UniqueConstraint(Lower("nombre"), name="catalog_organization_nombre_ci_unique"),
        ]

    def __str__(self):
        return f"{self.nombre} - {self.ruc}" if self.ruc else self.nombre


class Software(models.Model):
    nombre = models.CharField("nombre", max_length=180)
    version = models.CharField("versión", max_length=80, blank=True)
    tipo = models.CharField("tipo", max_length=120, blank=True)
    proveedor = models.CharField("proveedor", max_length=180, blank=True)
    licencia = models.CharField("licencia", max_length=120, blank=True)
    descripcion = models.TextField("descripción", blank=True)
    is_active = models.BooleanField("activo", default=True, db_index=True)
    created_at = models.DateTimeField("fecha de creacion", auto_now_add=True)
    updated_at = models.DateTimeField("ultima actualizacion", auto_now=True)

    class Meta:
        verbose_name = "software"
        verbose_name_plural = "software"
        ordering = ("nombre", "version")
        constraints = [
            models.UniqueConstraint(
                Lower("nombre"),
                Lower("version"),
                Lower("proveedor"),
                name="catalog_software_identity_ci_unique",
            ),
        ]

    def __str__(self):
        return f"{self.nombre} {self.version}"


class Factor(models.Model):
    dimension = models.ForeignKey(
        Dimension,
        verbose_name="dimension",
        on_delete=models.PROTECT,
        related_name="factores",
    )
    nombre = models.CharField("nombre", max_length=180)
    descripcion = models.TextField("descripción", blank=True)
    importancia_experto = models.PositiveSmallIntegerField(
        "importancia del experto",
        choices=ImportanceLevel.choices,
        default=ImportanceLevel.IMPORTANTE,
    )
    importancia_literatura = models.PositiveSmallIntegerField(
        "importancia de la literatura",
        choices=ImportanceLevel.choices,
        default=ImportanceLevel.OPCIONAL,
    )
    importancia_sugerida = models.PositiveSmallIntegerField(
        "importancia sugerida",
        choices=ImportanceLevel.choices,
        default=ImportanceLevel.OPCIONAL,
    )
    alcance_predeterminado = models.CharField(
        "alcance predeterminado",
        max_length=10,
        choices=Scope.choices,
    )
    orden = models.PositiveSmallIntegerField("orden", default=0)
    is_active = models.BooleanField("activo", default=True, db_index=True)
    created_at = models.DateTimeField("fecha de creacion", auto_now_add=True)
    updated_at = models.DateTimeField("ultima actualizacion", auto_now=True)

    class Meta:
        verbose_name = "factor"
        verbose_name_plural = "factores"
        ordering = ("dimension__orden", "orden", "nombre")
        constraints = [
            models.UniqueConstraint(
                models.F("dimension"),
                Lower("nombre"),
                name="catalog_factor_dimension_nombre_ci_unique",
            ),
            models.CheckConstraint(condition=models.Q(importancia_experto__range=(1, 4)), name="catalog_factor_ie_valid"),
            models.CheckConstraint(condition=models.Q(importancia_literatura__range=(1, 4)), name="catalog_factor_il_valid"),
            models.CheckConstraint(condition=models.Q(importancia_sugerida__range=(1, 4)), name="catalog_factor_is_valid"),
            models.CheckConstraint(condition=models.Q(orden__gte=0), name="catalog_factor_orden_nonnegative"),
        ]

    def __str__(self):
        return f"{self.nombre} - {self.dimension.nombre}"

    @property
    def suggested_importance_source(self):
        """Fuente vigente consultable mediante LiteratureMetric, sin duplicarla."""
        from apps.literature.constants import SOURCE_BASE

        metric = getattr(self, "literature_metric", None)
        return metric.source_used if metric else SOURCE_BASE

    @property
    def literature_metrics_updated_at(self):
        metric = getattr(self, "literature_metric", None)
        return metric.calculated_at if metric else None


class Subfactor(models.Model):
    factor = models.ForeignKey(
        Factor,
        verbose_name="factor",
        on_delete=models.PROTECT,
        related_name="subfactores",
    )
    nombre = models.CharField("nombre", max_length=500)
    descripcion = models.TextField("descripción", blank=True)
    orden = models.PositiveSmallIntegerField("orden", default=0)
    is_active = models.BooleanField("activo", default=True, db_index=True)
    created_at = models.DateTimeField("fecha de creacion", auto_now_add=True)
    updated_at = models.DateTimeField("ultima actualizacion", auto_now=True)

    class Meta:
        verbose_name = "subfactor"
        verbose_name_plural = "subfactores"
        ordering = ("factor__dimension__orden", "factor__orden", "orden", "nombre")
        constraints = [
            models.UniqueConstraint(
                models.F("factor"),
                Lower("nombre"),
                name="catalog_subfactor_factor_nombre_ci_unique",
            ),
            models.CheckConstraint(condition=models.Q(orden__gte=0), name="catalog_subfactor_orden_nonnegative"),
        ]

    def __str__(self):
        return f"{self.factor.nombre}: {self.nombre}"
