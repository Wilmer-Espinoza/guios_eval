from decimal import Decimal
from math import ceil, floor, log1p

from django.db import transaction
from django.utils import timezone

from apps.catalog.models import Factor, ImportanceLevel
from apps.literature.constants import (
    SOURCE_OPENALEX,
    SOURCE_OPENALEX_SCOPUS,
    SOURCE_SCOPUS,
)
from apps.literature.models import LiteratureMetric


SUGGESTED_IMPORTANCE_MATRIX = (
    (1, 1, 2, 2),
    (1, 2, 2, 3),
    (2, 2, 3, 3),
    (2, 3, 3, 4),
)


def calculate_suggested_importance(importancia_experto, importancia_literatura):
    """Combina IE (filas) e IL (columnas) con la matriz discreta GUIOS."""
    expert = int(importancia_experto)
    literature = int(importancia_literatura)
    if expert not in ImportanceLevel.values or literature not in ImportanceLevel.values:
        raise ValueError("Las importancias deben estar entre 1 y 4.")
    return SUGGESTED_IMPORTANCE_MATRIX[expert - 1][literature - 1]


def calculate_raw_score(
    total_results,
    citation_count,
    subfactor_count,
    latest_year=None,
    *,
    current_year=None,
):
    """
    Convierte la evidencia en una magnitud comparable entre factores.

    Parte de la razón referencias/subfactores documentada para GUIOS. Se
    aplica log1p al volumen y a las citas para evitar que valores extremos
    dominen el catálogo. La recencia aporta como máximo 0.5 puntos antes de
    dividir por el número de subfactores.
    """
    divisor = max(int(subfactor_count), 1)
    year = current_year or timezone.now().year
    recency = 0.0
    if latest_year:
        age = max(year - int(latest_year), 0)
        recency = max(0.0, 1.0 - (age / 6.0))
    return (
        log1p(max(int(total_results), 0))
        + 0.5 * log1p(max(int(citation_count), 0))
        + 0.5 * recency
    ) / divisor


def calculate_quartile_thresholds(values):
    ordered = sorted(values)
    if not ordered:
        return ()
    count = len(ordered)
    indexes = (
        max(ceil(count * 0.25) - 1, 0),
        max(floor(count * 0.50) - 1, 0),
        max(floor(count * 0.75) - 1, 0),
    )
    return tuple(ordered[index] for index in indexes)


def calculate_literature_importance(score, thresholds):
    if score <= 0 or not thresholds:
        return ImportanceLevel.IRRELEVANTE
    first, second, third = thresholds
    if score <= first:
        return ImportanceLevel.IRRELEVANTE
    if score <= second:
        return ImportanceLevel.OPCIONAL
    if score <= third:
        return ImportanceLevel.IMPORTANTE
    return ImportanceLevel.FUNDAMENTAL


def _usable_evidence(factor):
    """Solo usa consultas exitosas que realmente devolvieron evidencia."""
    return [
        evidence
        for evidence in factor.literature_evidence.all()
        if evidence.metadata_resumen.get("status") == "success"
        and evidence.total_results > 0
        and evidence.source.codigo in (SOURCE_OPENALEX, SOURCE_SCOPUS)
    ]


def _source_used(evidence):
    sources = {item.source.codigo for item in evidence}
    if SOURCE_OPENALEX in sources and SOURCE_SCOPUS in sources:
        return SOURCE_OPENALEX_SCOPUS
    if SOURCE_SCOPUS in sources:
        return SOURCE_SCOPUS
    return SOURCE_OPENALEX


@transaction.atomic
def update_catalog_importance(factors=None):
    """
    Actualiza únicamente factores con evidencia válida.

    Los cuartiles se calculan con toda la evidencia válida disponible para
    conservar comparabilidad. Si `factors` se proporciona, solo esos factores
    se escriben; los que fallaron o no obtuvieron evidencia conservan su valor.
    """
    requested_ids = None if factors is None else {factor.pk for factor in factors}
    catalog = list(
        Factor.objects.filter(is_active=True)
        .prefetch_related("subfactores", "literature_evidence__source")
    )
    rows = []
    for factor in catalog:
        evidence = _usable_evidence(factor)
        if not evidence:
            continue
        total_results = sum(item.total_results for item in evidence)
        total_citations = sum(item.citation_count for item in evidence)
        latest_year = max((item.year_max or 0 for item in evidence), default=0) or None
        raw_score = calculate_raw_score(
            total_results,
            total_citations,
            factor.subfactores.filter(is_active=True).count(),
            latest_year,
        )
        rows.append((factor, evidence, raw_score))

    thresholds = calculate_quartile_thresholds([row[2] for row in rows])
    maximum = max((row[2] for row in rows), default=0)
    updated = 0
    for factor, evidence, raw_score in rows:
        if requested_ids is not None and factor.pk not in requested_ids:
            continue
        by_source = {item.source.codigo: item for item in evidence}
        importance = calculate_literature_importance(raw_score, thresholds)
        normalized = raw_score / maximum if maximum else 0
        openalex = by_source.get(SOURCE_OPENALEX)
        scopus = by_source.get(SOURCE_SCOPUS)
        LiteratureMetric.objects.update_or_create(
            factor=factor,
            defaults={
                "openalex_results": openalex.total_results if openalex else 0,
                "openalex_citations": openalex.citation_count if openalex else 0,
                "scopus_results": scopus.total_results if scopus else 0,
                "scopus_citations": scopus.citation_count if scopus else 0,
                "normalized_score": Decimal(str(round(normalized, 6))),
                "importancia_literatura": importance,
                "source_used": _source_used(evidence),
            },
        )
        factor.importancia_literatura = importance
        factor.importancia_sugerida = calculate_suggested_importance(
            factor.importancia_experto,
            importance,
        )
        factor.save(update_fields=("importancia_literatura", "importancia_sugerida", "updated_at"))
        updated += 1
    return updated
