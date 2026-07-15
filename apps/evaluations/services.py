from django.core.exceptions import ValidationError
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.catalog.models import Factor, ImportanceLevel, Scope
from apps.literature.constants import SOURCE_BASE

from .models import (
    ComplianceLevel,
    Evaluation,
    EvaluationFactor,
    EvaluationResult,
    EvaluationStatus,
    EvaluationStep,
    EvaluationSubfactor,
    FodaClassification,
    RecommendationCode,
    ResultStatus,
)


# Matriz discreta propuesta por GUIOS. Las filas representan la importancia
# del decisor (1..4) y las columnas la importancia sugerida (1..4).
# Se mantiene centralizada para poder ajustarla si el docente publica una
# revisión formal de los valores sin alterar vistas, formularios o templates.
RELATIVE_IMPORTANCE_MATRIX = (
    (1, 1, 2, 2),
    (1, 2, 2, 3),
    (2, 2, 3, 3),
    (2, 3, 3, 4),
)


def calculate_relative_importance(importancia_sugerida, importancia_decisor):
    try:
        suggested = int(importancia_sugerida)
        decision = int(importancia_decisor)
    except (TypeError, ValueError) as exc:
        raise ValidationError("Las importancias deben ser valores enteros entre 1 y 4.") from exc

    if suggested not in ImportanceLevel.values or decision not in ImportanceLevel.values:
        raise ValidationError("Las importancias deben estar entre 1 y 4.")
    return RELATIVE_IMPORTANCE_MATRIX[decision - 1][suggested - 1]


def calculate_subfactor_weight(nivel_cumplimiento):
    """
    GUIOS usa directamente la escala de cumplimiento 1..4 como ponderación.
    Un valor pendiente no produce ponderación y se conserva como NULL.
    """
    if nivel_cumplimiento in (None, ""):
        return None
    try:
        level = int(nivel_cumplimiento)
    except (TypeError, ValueError) as exc:
        raise ValidationError("El nivel de cumplimiento no es válido.") from exc
    if level not in ComplianceLevel.values:
        raise ValidationError("El nivel de cumplimiento no es válido.")
    return Decimal(level).quantize(Decimal("0.01"))


def calculate_mean_weight(weights):
    values = [Decimal(value) for value in weights if value is not None]
    if not values:
        return None
    return (sum(values) / len(values)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def classify_foda(mean_weight, scope):
    if mean_weight is None:
        return None
    positive = Decimal(mean_weight) >= Decimal("3.00")
    if scope == Scope.INTERNO:
        return FodaClassification.FORTALEZA if positive else FodaClassification.DEBILIDAD
    if scope == Scope.EXTERNO:
        return FodaClassification.OPORTUNIDAD if positive else FodaClassification.AMENAZA
    raise ValidationError("El alcance del factor no es válido para la clasificación FODA.")


def determine_recommendation(evaluation_factors):
    factors = list(evaluation_factors)
    negatives = [
        factor
        for factor in factors
        if factor.foda in (FodaClassification.DEBILIDAD, FodaClassification.AMENAZA)
    ]
    if any(factor.importancia_relativa >= ImportanceLevel.IMPORTANTE for factor in negatives):
        return (
            RecommendationCode.NO_ADOPTAR,
            "Mejorar antes de adoptar",
            "Existen debilidades o amenazas en factores importantes o fundamentales. "
            "La organización debe corregir los aspectos internos y asignar recursos "
            "para mitigar los riesgos externos antes de adoptar la solución FLOSS.",
        )
    if negatives:
        return (
            RecommendationCode.OBSERVACIONES,
            "Adoptar con observaciones",
            "La adopción es viable, pero existen debilidades o amenazas en factores "
            "opcionales. Se recomienda aplicar mejoras y dar seguimiento a estos criterios.",
        )
    return (
        RecommendationCode.ADOPTAR,
        "Adoptar",
        "Los factores relevantes fueron clasificados como fortalezas u oportunidades. "
        "La organización cumple satisfactoriamente las condiciones evaluadas para adoptar "
        "la solución FLOSS.",
    )


def invalidate_evaluation_result(evaluation):
    EvaluationResult.objects.filter(evaluation=evaluation).update(status=ResultStatus.INVALIDADO)
    # Se conserva el registro para auditoría, pero deja de estar vigente si
    # cambia cualquier dato que interviene en el resultado.
    from apps.reports.models import GeneratedReport, ReportStatus

    GeneratedReport.objects.filter(
        evaluation=evaluation,
        status=ReportStatus.GENERATED,
    ).update(status=ReportStatus.INVALIDATED)
    evaluation.completed_at = None
    Evaluation.objects.filter(pk=evaluation.pk).update(completed_at=None)


def update_factor_outcome(evaluation_factor):
    subfactors = list(evaluation_factor.evaluation_subfactors.all())
    if not subfactors or any(
        subfactor.is_pending or subfactor.ponderacion is None
        for subfactor in subfactors
    ):
        evaluation_factor.ponderacion_media = None
        evaluation_factor.foda = None
    else:
        mean_weight = calculate_mean_weight(subfactor.ponderacion for subfactor in subfactors)
        evaluation_factor.ponderacion_media = mean_weight
        evaluation_factor.foda = classify_foda(mean_weight, evaluation_factor.alcance)
    evaluation_factor.save(update_fields=("ponderacion_media", "foda", "updated_at"))
    return evaluation_factor


@transaction.atomic
def generate_evaluation_result(evaluation):
    evaluation = Evaluation.objects.select_for_update().get(pk=evaluation.pk)
    relevant_factors = list(
        evaluation.evaluation_factors.filter(is_relevant=True)
        .prefetch_related("evaluation_subfactors")
        .order_by("orden")
    )
    if not relevant_factors:
        raise ValidationError("No existen factores relevantes para generar el resultado.")
    if EvaluationSubfactor.objects.filter(
        Q(is_pending=True) | Q(nivel_cumplimiento__isnull=True),
        evaluation_factor__evaluation=evaluation,
    ).exists():
        raise ValidationError("No se puede generar el resultado mientras existan subfactores pendientes.")

    for factor in relevant_factors:
        # Compatibilidad con respuestas históricas donde el nivel ya estaba
        # guardado pero la ponderación todavía permanecía vacía.
        for subfactor in factor.evaluation_subfactors.all():
            if subfactor.ponderacion is None:
                subfactor.ponderacion = calculate_subfactor_weight(subfactor.nivel_cumplimiento)
                subfactor.save(update_fields=("ponderacion", "updated_at"))
        update_factor_outcome(factor)
    if any(factor.ponderacion_media is None or factor.foda is None for factor in relevant_factors):
        raise ValidationError("No existen ponderaciones completas para todos los factores relevantes.")

    counts = {
        classification: sum(factor.foda == classification for factor in relevant_factors)
        for classification in FodaClassification.values
    }
    global_score = calculate_mean_weight(factor.ponderacion_media for factor in relevant_factors)
    code, title, description = determine_recommendation(relevant_factors)
    # Un recálculo es un nuevo estado documental. Las versiones emitidas con
    # el resultado anterior se conservan para auditoría, pero dejan de estar vigentes.
    invalidate_evaluation_result(evaluation)
    result, _ = EvaluationResult.objects.update_or_create(
        evaluation=evaluation,
        defaults={
            "status": ResultStatus.VIGENTE,
            "total_fortalezas": counts[FodaClassification.FORTALEZA],
            "total_oportunidades": counts[FodaClassification.OPORTUNIDAD],
            "total_debilidades": counts[FodaClassification.DEBILIDAD],
            "total_amenazas": counts[FodaClassification.AMENAZA],
            "puntaje_global": global_score,
            "recommendation_code": code,
            "recommendation_title": title,
            "recommendation_description": description,
        },
    )
    evaluation.status = EvaluationStatus.RESULTADO_GENERADO
    evaluation.current_step = EvaluationStep.RESULTADO
    evaluation.completed_at = timezone.now()
    evaluation.save(update_fields=("status", "current_step", "completed_at", "updated_at"))
    return result


def _build_literature_evidence_snapshot(factor):
    sources = []
    for evidence in factor.literature_evidence.all():
        metadata = evidence.metadata_resumen or {}
        if evidence.total_results <= 0 or metadata.get("status") == "error":
            continue
        sources.append(
            {
                "code": evidence.source.codigo,
                "name": evidence.source.nombre,
                "query": evidence.query,
                "total_results": evidence.total_results,
                "citation_count": evidence.citation_count,
                "year_min": evidence.year_min,
                "year_max": evidence.year_max,
                "fetched_at": evidence.fetched_at.isoformat() if evidence.fetched_at else None,
                "sample": (metadata.get("sample") or [])[:5],
            }
        )
    return {"has_evidence": bool(sources), "sources": sources}


def _evidence_snapshot_totals(snapshot):
    sources = snapshot.get("sources") or []
    by_code = {item.get("code"): item for item in sources}
    return {
        "openalex": int((by_code.get("OPENALEX") or {}).get("total_results") or 0),
        "scopus": int((by_code.get("SCOPUS") or {}).get("total_results") or 0),
        "citations": sum(int(item.get("citation_count") or 0) for item in sources),
    }


@transaction.atomic
def create_evaluation_with_snapshots(*, organization, software, responsible_user, observations=""):
    factors = list(
        Factor.objects.filter(is_active=True, dimension__is_active=True)
        .select_related("dimension", "literature_metric")
        .prefetch_related("literature_evidence__source")
        .order_by("dimension__orden", "orden", "nombre")
    )
    if not factors:
        raise ValidationError("No existen factores activos para iniciar la evaluación.")

    evaluation = Evaluation.objects.create(
        organization=organization,
        software=software,
        responsible_user=responsible_user,
        status=EvaluationStatus.DATOS_COMPLETOS,
        current_step=EvaluationStep.FACTORES,
        observations=observations,
    )
    snapshots = []
    for factor in factors:
        evidence_snapshot = _build_literature_evidence_snapshot(factor)
        evidence_totals = _evidence_snapshot_totals(evidence_snapshot)
        snapshots.append(
            EvaluationFactor(
                evaluation=evaluation,
                original_factor=factor,
                factor_name_snapshot=factor.nombre,
                dimension_name_snapshot=factor.dimension.nombre,
                description_snapshot=factor.descripcion,
                importancia_sugerida=factor.importancia_sugerida,
                importancia_experto_snapshot=factor.importancia_experto,
                importancia_literatura_snapshot=factor.importancia_literatura,
                importance_source_snapshot=(
                    factor.literature_metric.source_used
                    if hasattr(factor, "literature_metric")
                    else SOURCE_BASE
                ),
                literature_calculated_at=(
                    factor.literature_metric.calculated_at
                    if hasattr(factor, "literature_metric")
                    else None
                ),
                literature_evidence_snapshot=evidence_snapshot,
                openalex_results_snapshot=evidence_totals["openalex"],
                scopus_results_snapshot=evidence_totals["scopus"],
                literature_citations_snapshot=evidence_totals["citations"],
                alcance=factor.alcance_predeterminado,
                orden=factor.orden,
            )
        )
    EvaluationFactor.objects.bulk_create(snapshots)
    return evaluation


@transaction.atomic
def save_factor_decisions(evaluation, cleaned_data, *, advance=False):
    evaluation_factors = list(
        evaluation.evaluation_factors.select_related("original_factor").order_by("orden")
    )

    # Cualquier cambio en factores invalida las respuestas y resultados posteriores.
    invalidate_evaluation_result(evaluation)
    EvaluationSubfactor.objects.filter(evaluation_factor__evaluation=evaluation).delete()
    evaluation.evaluation_factors.update(ponderacion_media=None, foda=None)
    evaluation.status = EvaluationStatus.DATOS_COMPLETOS
    evaluation.current_step = EvaluationStep.FACTORES

    for evaluation_factor in evaluation_factors:
        value = cleaned_data.get(f"factor_{evaluation_factor.pk}")
        if value in (None, ""):
            if advance:
                raise ValidationError("Debe asignar la importancia del decisor a todos los factores.")
            continue

        relative = calculate_relative_importance(
            evaluation_factor.importancia_sugerida,
            value,
        )
        evaluation_factor.importancia_decisor = int(value)
        evaluation_factor.importancia_relativa = relative
        evaluation_factor.is_relevant = relative > ImportanceLevel.IRRELEVANTE
        evaluation_factor.save(
            update_fields=(
                "importancia_decisor",
                "importancia_relativa",
                "is_relevant",
                "updated_at",
            )
        )

    if advance:
        if any(f.importancia_decisor is None for f in evaluation_factors):
            raise ValidationError("Debe asignar la importancia del decisor a todos los factores.")

        relevant_factors = [factor for factor in evaluation_factors if factor.is_relevant]
        if not relevant_factors:
            raise ValidationError("La evaluación debe conservar al menos un factor relevante.")

        for evaluation_factor in relevant_factors:
            subfactors = list(
                evaluation_factor.original_factor.subfactores.filter(is_active=True).order_by("orden", "nombre")
            )
            if not subfactors:
                raise ValidationError(
                    f"El factor relevante '{evaluation_factor.factor_name_snapshot}' no tiene subfactores activos."
                )
            EvaluationSubfactor.objects.bulk_create(
                [
                    EvaluationSubfactor(
                        evaluation_factor=evaluation_factor,
                        original_subfactor=subfactor,
                        subfactor_name_snapshot=subfactor.nombre,
                        description_snapshot=subfactor.descripcion,
                        orden=subfactor.orden,
                    )
                    for subfactor in subfactors
                ]
            )

        evaluation.status = EvaluationStatus.FACTORES_COMPLETOS
        evaluation.current_step = EvaluationStep.SUBFACTORES

    evaluation.save(update_fields=("status", "current_step", "updated_at"))
    return evaluation


@transaction.atomic
def save_subfactor_levels(evaluation, evaluation_factor, cleaned_data):
    invalidate_evaluation_result(evaluation)
    subfactors = list(evaluation_factor.evaluation_subfactors.order_by("orden"))
    for subfactor in subfactors:
        value = cleaned_data.get(f"subfactor_{subfactor.pk}")
        if value in (None, ""):
            continue
        level = int(value)
        weight = calculate_subfactor_weight(level)
        subfactor.nivel_cumplimiento = level
        subfactor.ponderacion = weight
        subfactor.is_pending = False
        subfactor.save(
            update_fields=("nivel_cumplimiento", "ponderacion", "is_pending", "updated_at")
        )

    update_factor_outcome(evaluation_factor)

    pending_exists = EvaluationSubfactor.objects.filter(
        evaluation_factor__evaluation=evaluation,
        is_pending=True,
    ).exists()
    if pending_exists:
        evaluation.status = EvaluationStatus.SUBFACTORES_EN_PROCESO
        evaluation.current_step = EvaluationStep.SUBFACTORES
    else:
        evaluation.status = EvaluationStatus.SUBFACTORES_COMPLETOS
        evaluation.current_step = EvaluationStep.RESULTADO
    evaluation.save(update_fields=("status", "current_step", "updated_at"))
    return not pending_exists
