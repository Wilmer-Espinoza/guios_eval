import json
import logging

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.catalog.models import ImportanceLevel
from apps.evaluations.models import EvaluationSubfactor, ResultStatus

from ..models import AIAnalysis, AnalysisStatus, AnalysisType
from .gemini_client import GeminiError, generate_text, normalize_model_name


logger = logging.getLogger(__name__)


SYSTEM_INSTRUCTION = (
    "Eres un asistente de apoyo para GUIOS Eval. Responde en español claro, profesional y breve. "
    "Nunca recalcules ni contradigas los valores GUIOS proporcionados. No inventes evidencia, "
    "no cambies la recomendación y distingue hechos disponibles de orientaciones prácticas. "
    "Usa texto plano con títulos breves y listas simples, sin sintaxis Markdown."
)

SECTION_GUIDANCE = {
    "general_data": (
        "Datos generales",
        "Orienta para registrar el contexto donde se adoptará la solución FLOSS y el software que "
        "se evaluará. Aclara que basta identificar correctamente organización y software para iniciar, "
        "pero versión, tipo, licencia, proveedor y una descripción breve mejoran el análisis y el reporte. "
        "Recomienda usar nombres identificables y describir brevemente el propósito del software.",
    ),
    "factors": (
        "Factores relevantes",
        "Explica que importancia sugerida y alcance ya vienen del sistema; el usuario solo selecciona "
        "la evaluación del decisor, y GUIOS actualiza importancia relativa y relevancia. Criterios: "
        "Irrelevante si no afecta la adopción; Opcional si influye pero no determina; Importante si tiene "
        "impacto claro; Fundamental si es crítico y puede definir la adopción. Advierte que no debe marcar "
        "todo como importante: debe valorar la realidad de la organización y prestar especial atención a "
        "compatibilidad, soporte, costos, capacitación, documentación y continuidad.",
    ),
    "subfactors": (
        "Subfactores",
        "Orienta para revisar cada subfactor del factor activo y elegir la situación real del software. "
        "Aclara que el cambio se guarda automáticamente y la ponderación se calcula a partir del nivel. "
        "Criterios: No cumple cuando el criterio no se satisface; No se conoce cuando falta información "
        "suficiente; Cumple parcialmente cuando se satisface con limitaciones; Cumple cuando existe "
        "cumplimiento claro. Usa como referencia este ejemplo si corresponde: si el software funciona en "
        "algunos sistemas operativos, pero no en todos los usados por la organización, Compatibilidad puede "
        "marcarse como Cumple parcialmente.",
    ),
    "result": (
        "Resultado",
        "Ayuda a interpretar la recomendación ya calculada y el FODA sin cambiarlos. Explica A como adoptar, "
        "B como adoptar con observaciones y C como corregir aspectos críticos antes de adoptar. Indica cómo "
        "leer fortalezas y debilidades internas, oportunidades y amenazas externas; recomienda revisar el "
        "plan de mejora cuando existan debilidades o amenazas y comprobar el resultado antes del reporte.",
    ),
}


def _section_context(evaluation, section, selected_factor_id=None):
    if evaluation is None:
        return {"estado": "Nueva evaluación todavía no guardada"}

    context = {
        "organización": evaluation.organization.nombre,
        "software": evaluation.software.nombre,
    }
    if section == "general_data":
        context["software_registrado"] = {
            "versión": evaluation.software.version or "No registrada",
            "tipo": evaluation.software.tipo or "No registrado",
            "licencia": evaluation.software.licencia or "No registrada",
            "proveedor": evaluation.software.proveedor or "No registrado",
        }
    elif section == "factors":
        factors = evaluation.evaluation_factors.order_by("orden")
        pending = factors.filter(importancia_decisor__isnull=True)
        relevant = factors.filter(is_relevant=True)
        context.update(
            {
                "escala_GUIOS": "1 Irrelevante, 2 Opcional, 3 Importante, 4 Fundamental",
                "factores_evaluados": factors.exclude(importancia_decisor__isnull=True).count(),
                "factores_pendientes": pending.count(),
                "muestra_pendientes": list(
                    pending.values_list("factor_name_snapshot", flat=True)[:5]
                ),
                "muestra_relevantes": list(
                    relevant.values_list("factor_name_snapshot", flat=True)[:5]
                ),
            }
        )
    elif section == "subfactors":
        factors = evaluation.evaluation_factors.filter(is_relevant=True).order_by("orden")
        selected_factor = factors.filter(pk=selected_factor_id).first() if selected_factor_id else None
        selected_factor = selected_factor or factors.first()
        if selected_factor:
            subfactors = selected_factor.evaluation_subfactors.order_by("orden")
            context.update(
                {
                    "factor_activo": selected_factor.factor_name_snapshot,
                    "subfactores_evaluados": subfactors.filter(is_pending=False).count(),
                    "subfactores_pendientes": subfactors.filter(is_pending=True).count(),
                    "subfactores_visibles": list(
                        subfactors.values_list("subfactor_name_snapshot", flat=True)[:6]
                    ),
                }
            )
    elif section == "result":
        result = getattr(evaluation, "result", None)
        if result:
            foda = evaluation.evaluation_factors.filter(is_relevant=True, foda__isnull=False)
            context.update(
                {
                    "recomendación": f"{result.recommendation_code} - {result.recommendation_title}",
                    "puntaje_global": str(result.puntaje_global),
                    "resumen_FODA": {
                        "fortalezas": result.total_fortalezas,
                        "oportunidades": result.total_oportunidades,
                        "debilidades": result.total_debilidades,
                        "amenazas": result.total_amenazas,
                    },
                    "debilidades_principales": list(
                        foda.filter(foda="DEBILIDAD").values_list("factor_name_snapshot", flat=True)[:5]
                    ),
                    "amenazas_principales": list(
                        foda.filter(foda="AMENAZA").values_list("factor_name_snapshot", flat=True)[:5]
                    ),
                }
            )
    return context


def latest_generated_analysis(evaluation, analysis_type, **filters):
    return (
        AIAnalysis.objects.filter(
            evaluation=evaluation,
            analysis_type=analysis_type,
            status=AnalysisStatus.GENERATED,
            **filters,
        )
        .select_related("generated_by")
        .first()
    )


def _generate_and_record(
    *,
    prompt,
    analysis_type,
    prompt_version,
    user,
    evaluation=None,
    evaluation_factor=None,
    result_calculated_at=None,
    replace_existing=False,
):
    try:
        model_used = normalize_model_name(settings.GEMINI_MODEL)
    except GeminiError:
        model_used = settings.GEMINI_MODEL or "No configurado"
    base = {
        "evaluation": evaluation,
        "evaluation_factor": evaluation_factor,
        "generated_by": user,
        "analysis_type": analysis_type,
        "prompt_version": prompt_version,
        "model_used": model_used,
        "result_calculated_at": result_calculated_at,
    }
    logger.info(
        "Solicitud IA iniciada: función=%s modelo=%s api_key_configurada=%s tipo_análisis=%s",
        prompt_version,
        model_used,
        "sí" if bool(settings.GEMINI_API_KEY) else "no",
        analysis_type,
    )
    try:
        content = generate_text(prompt, system_instruction=SYSTEM_INSTRUCTION)
    except GeminiError as exc:
        AIAnalysis.objects.create(
            **base,
            status=AnalysisStatus.FAILED,
            error_message=str(exc),
        )
        logger.warning(
            "Solicitud IA finalizada: función=%s modelo=%s tipo_análisis=%s estado=error clase=%s",
            prompt_version,
            model_used,
            analysis_type,
            exc.__class__.__name__,
        )
        raise
    existing = None
    if replace_existing:
        existing_query = AIAnalysis.objects.filter(
            evaluation=evaluation,
            analysis_type=analysis_type,
            prompt_version=prompt_version,
            status=AnalysisStatus.GENERATED,
        )
        if evaluation is None:
            existing_query = existing_query.filter(generated_by=user)
        existing = existing_query.first()
    if existing:
        existing.generated_by = user
        existing.generated_at = timezone.now()
        existing.model_used = model_used
        existing.content = content
        existing.error_message = ""
        existing.evaluation_factor = evaluation_factor
        existing.result_calculated_at = result_calculated_at
        existing.save(
            update_fields=(
                "generated_by",
                "generated_at",
                "model_used",
                "content",
                "error_message",
                "evaluation_factor",
                "result_calculated_at",
            )
        )
        analysis = existing
    else:
        analysis = AIAnalysis.objects.create(
            **base,
            status=AnalysisStatus.GENERATED,
            content=content,
        )
    logger.info(
        "Solicitud IA finalizada: función=%s modelo=%s tipo_análisis=%s estado=correcta",
        prompt_version,
        model_used,
        analysis_type,
    )
    return analysis


def generate_result_explanation(evaluation, user):
    result = getattr(evaluation, "result", None)
    if result is None or result.status != ResultStatus.VIGENTE:
        raise ValidationError("La evaluación no tiene un resultado vigente para explicar.")
    if EvaluationSubfactor.objects.filter(
        evaluation_factor__evaluation=evaluation,
        is_pending=True,
    ).exists():
        raise ValidationError("Complete todos los subfactores antes de solicitar la explicación.")

    factors = list(evaluation.evaluation_factors.filter(is_relevant=True).order_by("orden"))
    foda = {}
    for factor in factors:
        foda.setdefault(factor.get_foda_display(), []).append(
            f"{factor.factor_name_snapshot} (ponderación {factor.ponderacion_media:.2f})"
        )
    low_factors = [
        f"{factor.factor_name_snapshot}: {factor.ponderacion_media:.2f}"
        for factor in factors
        if factor.ponderacion_media is not None and factor.ponderacion_media < 3
    ]
    prompt = f"""
Explica el siguiente resultado ya calculado por GUIOS Eval. No cambies el código, puntaje ni FODA.

Organización: {evaluation.organization.nombre}
Sector: {evaluation.organization.sector or 'No registrado'}
Software: {evaluation.software.nombre} {evaluation.software.version or ''}
Recomendación calculada: {result.recommendation_code} - {result.recommendation_title}
Descripción oficial: {result.recommendation_description}
Puntaje global: {result.puntaje_global} de 4
FODA: {json.dumps(foda, ensure_ascii=False)}
Factores con ponderación menor que 3: {', '.join(low_factors) or 'Ninguno'}

Entrega exactamente estas secciones: Explicación del resultado, Factores influyentes, Plan de mejora y Conclusión.
El plan debe ser práctico y derivarse únicamente de debilidades, amenazas y factores de baja ponderación disponibles.
"""
    return _generate_and_record(
        prompt=prompt,
        analysis_type=AnalysisType.RESULT_EXPLANATION,
        prompt_version="result-v1",
        user=user,
        evaluation=evaluation,
        result_calculated_at=result.calculated_at,
    )


def generate_section_help(section, user, evaluation=None, selected_factor_id=None):
    if section not in SECTION_GUIDANCE:
        raise ValidationError("La sección solicitada no es válida.")
    title, instruction = SECTION_GUIDANCE[section]
    context = _section_context(evaluation, section, selected_factor_id=selected_factor_id)
    prompt = f"""
Genera una guía práctica para completar la sección «{title}» de GUIOS Eval. No respondas como glosario ni
como manual académico. Ayuda al usuario a actuar y decidir, pero nunca elijas valores por él ni modifiques GUIOS.

Orientación obligatoria para esta sección:
{instruction}

Contexto real disponible, que puedes usar sin inventar conclusiones:
{json.dumps(context, ensure_ascii=False)}

Responde en máximo 320 palabras y usa exactamente este título y estos cuatro bloques:
Cómo completar esta sección
1. Qué debe hacer aquí
2. Cómo decidir
3. Recomendación práctica y errores que debe evitar
4. Ejemplo rápido

Da instrucciones concretas, criterios de decisión y un ejemplo breve relacionado con el contexto disponible.
Si faltan datos, indícalo sin suponerlos. No recalcules valores ni recomiendes una selección concreta.
"""
    return _generate_and_record(
        prompt=prompt,
        analysis_type=AnalysisType.SECTION_HELP,
        prompt_version=f"help-{section}-v2",
        user=user,
        evaluation=evaluation,
        replace_existing=True,
    )


def generate_importance_justification(evaluation_factor, user):
    factor = evaluation_factor.original_factor
    keywords = list(
        factor.literature_keywords.filter(is_active=True).values_list("keyword", flat=True)
    )
    evidence_snapshot = evaluation_factor.literature_evidence_snapshot or {}
    evidence_lines = []
    evidence_titles = []
    for evidence in evidence_snapshot.get("sources") or []:
        for item in evidence.get("sample") or []:
            if item.get("title") and len(evidence_titles) < 5:
                evidence_titles.append(
                    f"{item['title']} ({item.get('year') or 'año N/D'}, "
                    f"{item.get('citations', 0)} citas)"
                )
        evidence_lines.append(
            f"{evidence.get('name') or evidence.get('code')}: "
            f"{evidence.get('total_results', 0)} resultados, "
            f"{evidence.get('citation_count', 0)} citas, años "
            f"{evidence.get('year_min') or 'N/D'}-{evidence.get('year_max') or 'N/D'}, "
            f"consulta {evidence.get('query') or 'N/D'}"
        )
    has_evidence = bool(evidence_snapshot.get("has_evidence") and evidence_lines)
    evidence_text = (
        "\n".join(evidence_lines)
        if has_evidence
        else "No existe evidencia bibliográfica guardada en este snapshot."
    )
    source_label = evaluation_factor.get_importance_source_snapshot_display()
    contextual_snapshot = evaluation_factor.contextual_evidence_snapshot or {}
    contextual_lines = []
    contextual_titles = []
    for evidence in contextual_snapshot.get("sources") or []:
        for item in evidence.get("sample") or []:
            if item.get("title") and len(contextual_titles) < 5:
                contextual_titles.append(
                    f"{item['title']} ({item.get('year') or 'año N/D'}, "
                    f"{item.get('citations', 0)} citas)"
                )
        contextual_lines.append(
            f"{evidence.get('name') or evidence.get('code')}: "
            f"{evidence.get('total_results', 0)} resultados, "
            f"{evidence.get('citation_count', 0)} citas, consulta "
            f"{evidence.get('query') or 'N/D'}"
        )
    has_contextual_evidence = bool(
        contextual_snapshot.get("has_evidence") and contextual_lines
    )
    if has_evidence:
        evidence_instruction = (
            "Indica expresamente que la importancia se calculó con "
            f"{source_label} y valoración de expertos. "
            "No afirmes que falta evidencia."
        )
    elif has_contextual_evidence:
        evidence_instruction = (
            "Aclara que el valor numérico conserva la base académica y que la evidencia contextual "
            "del software complementa su interpretación, sin afirmar que recalculó el valor."
        )
    else:
        evidence_instruction = "Advierte que este snapshot no contiene evidencia bibliográfica."
    updated_label = (
        timezone.localtime(evaluation_factor.literature_calculated_at).strftime("%d/%m/%Y")
        if evaluation_factor.literature_calculated_at
        else "Sin actualización bibliográfica; base académica"
    )
    prompt = f"""
Justifica en lenguaje natural la importancia sugerida ya calculada para este factor. No la recalcules ni propongas otro valor.

Factor: {factor.nombre}
Dimensión: {factor.dimension.nombre}
Software evaluado: {evaluation_factor.evaluation.software.nombre}
Tipo de software: {evaluation_factor.evaluation.software.tipo or 'No registrado'}
Importancia de experto guardada en el snapshot: {ImportanceLevel(evaluation_factor.importancia_experto_snapshot).label} ({evaluation_factor.importancia_experto_snapshot})
Importancia de literatura guardada en el snapshot: {ImportanceLevel(evaluation_factor.importancia_literatura_snapshot).label} ({evaluation_factor.importancia_literatura_snapshot})
Importancia sugerida calculada y guardada en la evaluación: {ImportanceLevel(evaluation_factor.importancia_sugerida).label} ({evaluation_factor.importancia_sugerida})
Fuente guardada: {source_label}
Fecha de actualización bibliográfica guardada: {updated_label}
Palabras clave: {', '.join(keywords) or 'No registradas'}
Resultados OpenAlex guardados: {evaluation_factor.openalex_results_snapshot}
Resultados Scopus guardados: {evaluation_factor.scopus_results_snapshot}
Citas bibliográficas guardadas: {evaluation_factor.literature_citations_snapshot}
Evidencia disponible:
{evidence_text}
Títulos representativos (solo los guardados, no inventar otros): {"; ".join(evidence_titles) or "No disponibles"}
Evidencia contextual del software: {chr(10).join(contextual_lines) if has_contextual_evidence else "No calculada"}
Títulos contextuales guardados: {"; ".join(contextual_titles) or "No disponibles"}

Explica la relación del factor con la adopción FLOSS y cómo respaldan el valor los expertos y la evidencia guardada.
{evidence_instruction}
No recalcules ni cambies el valor. Máximo 260 palabras.
"""
    return _generate_and_record(
        prompt=prompt,
        analysis_type=AnalysisType.SUGGESTED_IMPORTANCE_JUSTIFICATION,
        prompt_version="importance-v3",
        user=user,
        evaluation=evaluation_factor.evaluation,
        evaluation_factor=evaluation_factor,
    )
