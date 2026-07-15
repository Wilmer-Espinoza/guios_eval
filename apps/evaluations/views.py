import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.csrf import csrf_failure as django_csrf_failure

from apps.catalog.models import Dimension, Factor, Organization, Software, Subfactor
from apps.ai_assistant.models import AIAnalysis, AnalysisStatus, AnalysisType
from apps.literature.constants import (
    SOURCE_BASE,
    SOURCE_OPENALEX,
    SOURCE_OPENALEX_SCOPUS,
    SOURCE_SCOPUS,
    SOURCE_LITERATURE_CALCULATED,
)

from .forms import (
    EvaluationGeneralForm,
    FactorDecisionForm,
    OrganizationDataForm,
    SoftwareDataForm,
    SubfactorComplianceForm,
)
from .models import (
    Evaluation,
    EvaluationResult,
    EvaluationStatus,
    EvaluationStep,
    EvaluationSubfactor,
    FodaClassification,
    ResultStatus,
)
from .permissions import get_visible_evaluation, visible_evaluations
from .services import (
    create_evaluation_with_snapshots,
    generate_evaluation_result,
    save_factor_decisions,
    save_subfactor_levels,
)


logger = logging.getLogger(__name__)


IN_PROGRESS_STATUSES = (
    EvaluationStatus.BORRADOR,
    EvaluationStatus.DATOS_COMPLETOS,
    EvaluationStatus.FACTORES_COMPLETOS,
    EvaluationStatus.SUBFACTORES_EN_PROCESO,
    EvaluationStatus.SUBFACTORES_COMPLETOS,
)
FINISHED_STATUSES = (
    EvaluationStatus.RESULTADO_GENERADO,
    EvaluationStatus.REPORTE_DISPONIBLE,
)


def home_redirect(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    return redirect("accounts:login")


def _continue_url(evaluation):
    if evaluation.status == EvaluationStatus.BORRADOR:
        return "evaluations:general_data"
    if evaluation.status == EvaluationStatus.DATOS_COMPLETOS:
        return "evaluations:factors"
    if evaluation.status in (
        EvaluationStatus.FACTORES_COMPLETOS,
        EvaluationStatus.SUBFACTORES_EN_PROCESO,
    ):
        return "evaluations:subfactors"
    return "evaluations:result"


def _stepper_steps(evaluation):
    step_order = {
        EvaluationStep.DATOS_GENERALES: 1,
        EvaluationStep.FACTORES: 2,
        EvaluationStep.SUBFACTORES: 3,
        EvaluationStep.RESULTADO: 4,
        EvaluationStep.REPORTE: 5,
    }
    current = step_order[evaluation.current_step]
    definitions = (
        ("Datos generales", EvaluationStep.DATOS_GENERALES, "evaluations:general_data"),
        ("Factores relevantes", EvaluationStep.FACTORES, "evaluations:factors"),
        ("Subfactores", EvaluationStep.SUBFACTORES, "evaluations:subfactors"),
        ("Resultado", EvaluationStep.RESULTADO, "evaluations:result"),
        ("Reporte", EvaluationStep.REPORTE, "reports:latest_preview"),
    )
    return [
        {
            "label": label,
            "step": step,
            "number": index,
            "active": current == index,
            "completed": current > index,
            "accessible": current >= index,
            "url_name": url_name,
        }
        for index, (label, step, url_name) in enumerate(definitions, start=1)
    ]


def _base_evaluation_context(evaluation):
    return {
        "evaluation": evaluation,
        "stepper_steps": _stepper_steps(evaluation),
        "active_nav": "evaluations",
    }


@login_required
def dashboard(request):
    active_factors = Factor.objects.filter(is_active=True, dimension__is_active=True)
    active_subfactors = Subfactor.objects.filter(
        is_active=True,
        factor__is_active=True,
        factor__dimension__is_active=True,
    )
    user_evaluations = Evaluation.objects.filter(responsible_user=request.user)
    pending_evaluations = user_evaluations.filter(status__in=IN_PROGRESS_STATUSES)
    finished_evaluations = user_evaluations.filter(status__in=FINISHED_STATUSES)
    latest_evaluation = pending_evaluations.select_related("organization", "software").first()
    latest_completed = (
        finished_evaluations.select_related("organization", "software", "result").first()
    )

    reviewed_factors = total_factors = relevant_factors = 0
    completed_subfactors = total_subfactors = 0
    if latest_evaluation:
        factor_queryset = latest_evaluation.evaluation_factors.all()
        total_factors = factor_queryset.count()
        reviewed_factors = factor_queryset.filter(importancia_decisor__isnull=False).count()
        relevant_factors = factor_queryset.filter(is_relevant=True).count()
        subfactor_queryset = EvaluationSubfactor.objects.filter(
            evaluation_factor__evaluation=latest_evaluation
        )
        total_subfactors = subfactor_queryset.count()
        completed_subfactors = subfactor_queryset.filter(is_pending=False).count()

    factor_percent = round(reviewed_factors * 100 / total_factors) if total_factors else 0
    subfactor_percent = round(completed_subfactors * 100 / total_subfactors) if total_subfactors else 0
    general_data_complete = bool(
        latest_evaluation and latest_evaluation.status != EvaluationStatus.BORRADOR
    )
    context = {
        "active_nav": "dashboard",
        "page_title": "Panel principal",
        "latest_evaluation": latest_evaluation,
        "continue_url_name": _continue_url(latest_evaluation) if latest_evaluation else None,
        "metrics": [
            {"label": "Total factores activos", "value": active_factors.count(), "tone": "blue"},
            {"label": "Subfactores activos", "value": active_subfactors.count(), "tone": "mint"},
            {"label": "Dimensiones activas", "value": Dimension.objects.filter(is_active=True).count(), "tone": "beige"},
            {"label": "Evaluaciones en proceso", "value": pending_evaluations.count(), "tone": "amber"},
            {"label": "Evaluaciones completadas", "value": finished_evaluations.count(), "tone": "green"},
        ],
        "progress_items": [
            {"label": "Datos generales", "detail": "Empresa y software registrados" if general_data_complete else "Datos generales pendientes", "percent": 100 if general_data_complete else 0, "done": general_data_complete},
            {"label": "Factores relevantes", "detail": f"{reviewed_factors} de {total_factors} factores revisados", "percent": factor_percent, "done": bool(total_factors and reviewed_factors == total_factors)},
            {"label": "Subfactores", "detail": f"{completed_subfactors} de {total_subfactors} subfactores evaluados", "percent": subfactor_percent, "done": bool(total_subfactors and completed_subfactors == total_subfactors)},
            {"label": "Resultado y recomendación", "detail": "Listo para generar" if latest_evaluation and latest_evaluation.status == EvaluationStatus.SUBFACTORES_COMPLETOS else "Completa primero los subfactores", "percent": 0, "done": False},
        ],
        "recent_evaluations": user_evaluations.select_related("organization", "software")[:3],
        "relevant_factors": relevant_factors,
        "latest_completed": latest_completed,
    }
    return render(request, "dashboard/index.html", context)


@login_required
def continue_evaluation(request):
    evaluation = (
        Evaluation.objects.filter(responsible_user=request.user, status__in=IN_PROGRESS_STATUSES)
        .order_by("-updated_at")
        .first()
    )
    if evaluation is None:
        messages.info(request, "No tienes una evaluación en proceso. Inicia una nueva evaluación.")
        return redirect("evaluations:create")
    return redirect(_continue_url(evaluation), evaluation_id=evaluation.pk)


@login_required
def index(request):
    evaluations = visible_evaluations(request.user).select_related("result").annotate(
        total_factors=Count("evaluation_factors", distinct=True),
        relevant_factors=Count(
            "evaluation_factors",
            filter=Q(evaluation_factors__is_relevant=True),
            distinct=True,
        ),
    )
    return render(
        request,
        "evaluations/index.html",
        {"active_nav": "evaluations", "page_title": "Evaluaciones", "evaluations": evaluations},
    )


def _new_general_forms(request):
    organization_instance = None
    software_instance = None
    if request.method == "POST":
        ruc = request.POST.get("organization-ruc", "").strip()
        if ruc:
            organization_instance = Organization.objects.filter(ruc=ruc).first()
        else:
            organization_name = request.POST.get("organization-nombre", "").strip()
            if organization_name:
                organization_instance = Organization.objects.filter(
                    nombre__iexact=organization_name
                ).first()
        software_instance = Software.objects.filter(
            nombre__iexact=request.POST.get("software-nombre", "").strip(),
            version__iexact=request.POST.get("software-version", "").strip(),
            proveedor__iexact=request.POST.get("software-proveedor", "").strip(),
        ).first()

    return (
        OrganizationDataForm(request.POST or None, instance=organization_instance, prefix="organization"),
        SoftwareDataForm(request.POST or None, instance=software_instance, prefix="software"),
        EvaluationGeneralForm(request.POST or None, prefix="evaluation"),
    )


@login_required
def create(request):
    organization_form, software_form, evaluation_form = _new_general_forms(request)
    forms_are_valid = False
    if request.method == "POST":
        # Ejecutar las tres validaciones permite mostrar todos los errores a la vez.
        forms_are_valid = all(
            (organization_form.is_valid(), software_form.is_valid(), evaluation_form.is_valid())
        )
    if forms_are_valid:
        try:
            with transaction.atomic():
                organization = organization_form.save(commit=False)
                organization.is_active = True
                organization.save()
                software = software_form.save(commit=False)
                software.is_active = True
                software.save()
                evaluation = create_evaluation_with_snapshots(
                    organization=organization,
                    software=software,
                    responsible_user=request.user,
                    observations=evaluation_form.cleaned_data["observations"],
                )
        except ValidationError as exc:
            messages.error(request, exc.messages[0])
        else:
            messages.success(request, "Datos generales guardados. Continúa con los factores relevantes.")
            return redirect("evaluations:factors", evaluation_id=evaluation.pk)

    context = {
        "organization_form": organization_form,
        "software_form": software_form,
        "evaluation_form": evaluation_form,
        "active_nav": "evaluations",
        "page_title": "Nueva evaluación",
        "is_new": True,
    }
    return render(request, "evaluations/general_data.html", context)


@login_required
def general_data(request, evaluation_id):
    evaluation = get_visible_evaluation(request.user, evaluation_id)
    organization_form = OrganizationDataForm(
        request.POST or None,
        instance=evaluation.organization,
        prefix="organization",
    )
    software_form = SoftwareDataForm(
        request.POST or None,
        instance=evaluation.software,
        prefix="software",
    )
    evaluation_form = EvaluationGeneralForm(
        request.POST or None,
        instance=evaluation,
        prefix="evaluation",
    )
    forms_are_valid = False
    if request.method == "POST":
        forms_are_valid = all(
            (organization_form.is_valid(), software_form.is_valid(), evaluation_form.is_valid())
        )
    if forms_are_valid:
        with transaction.atomic():
            organization_form.save()
            software_form.save()
            evaluation_form.save()
        messages.success(request, "Datos generales actualizados correctamente.")
        return redirect("evaluations:factors", evaluation_id=evaluation.pk)

    context = _base_evaluation_context(evaluation)
    context.update(
        {
            "organization_form": organization_form,
            "software_form": software_form,
            "evaluation_form": evaluation_form,
            "page_title": "Datos generales",
            "is_new": False,
        }
    )
    return render(request, "evaluations/general_data.html", context)


@login_required
def factors(request, evaluation_id):
    evaluation = get_visible_evaluation(request.user, evaluation_id)
    if evaluation.status == EvaluationStatus.BORRADOR:
        messages.warning(request, "Completa y guarda los datos generales antes de evaluar factores.")
        return redirect("evaluations:general_data", evaluation_id=evaluation.pk)

    evaluation_factors = list(evaluation.evaluation_factors.order_by("orden"))
    form = FactorDecisionForm(
        request.POST or None,
        evaluation_factors=evaluation_factors,
    )
    if request.method == "POST" and form.is_valid():
        advance = request.POST.get("action") == "continue"
        try:
            save_factor_decisions(evaluation, form.cleaned_data, advance=advance)
        except ValidationError as exc:
            messages.error(request, exc.messages[0])
        else:
            if advance:
                messages.success(request, "Factores completados. Continúa con los subfactores relevantes.")
                return redirect("evaluations:subfactors", evaluation_id=evaluation.pk)
            messages.success(request, "Avance de factores guardado.")
            return redirect("evaluations:factors", evaluation_id=evaluation.pk)

    rows = []
    justifications = {}
    for analysis in AIAnalysis.objects.filter(
        evaluation=evaluation,
        analysis_type=AnalysisType.SUGGESTED_IMPORTANCE_JUSTIFICATION,
        status=AnalysisStatus.GENERATED,
        evaluation_factor__isnull=False,
    ).order_by("-generated_at", "-pk"):
        justifications.setdefault(analysis.evaluation_factor_id, analysis)
    for factor in evaluation_factors:
        literature_calculated = factor.literature_calculated_at is not None
        evidence_snapshot = factor.literature_evidence_snapshot or {}
        contextual_snapshot = factor.contextual_evidence_snapshot or {}
        has_general_evidence = bool(evidence_snapshot.get("has_evidence"))
        has_contextual_evidence = bool(contextual_snapshot.get("has_evidence"))
        ai_justification = justifications.get(factor.pk)
        if (
            ai_justification
            and factor.contextual_literature_updated_at
            and ai_justification.generated_at < factor.contextual_literature_updated_at
        ):
            ai_justification = None
        rows.append(
            {
                "factor": factor,
                "field": form[f"factor_{factor.pk}"],
                "literature_calculated": literature_calculated,
                "has_literature_evidence": has_general_evidence or has_contextual_evidence,
                "has_general_evidence": has_general_evidence,
                "has_contextual_evidence": has_contextual_evidence,
                "contextual_source": contextual_snapshot.get("source_summary"),
                "evidence_total": factor.openalex_results_snapshot + factor.scopus_results_snapshot,
                "ai_justification": ai_justification,
            }
        )
    context = _base_evaluation_context(evaluation)
    completed_count = sum(f.importancia_decisor is not None for f in evaluation_factors)
    literature_sources = {factor.importance_source_snapshot for factor in evaluation_factors}
    has_contextual_literature = any(
        (factor.contextual_evidence_snapshot or {}).get("has_evidence")
        for factor in evaluation_factors
    )
    if has_contextual_literature:
        literature_message_type = "contextual"
    elif SOURCE_OPENALEX_SCOPUS in literature_sources or (
        SOURCE_OPENALEX in literature_sources and SOURCE_SCOPUS in literature_sources
    ):
        literature_message_type = "combined"
    elif SOURCE_OPENALEX in literature_sources:
        literature_message_type = "openalex"
    elif SOURCE_SCOPUS in literature_sources:
        literature_message_type = "scopus"
    elif SOURCE_LITERATURE_CALCULATED in literature_sources:
        literature_message_type = "calculated"
    else:
        literature_message_type = "base"
    context.update(
        {
            "form": form,
            "factor_rows": rows,
            "completed_count": completed_count,
            "total_count": len(evaluation_factors),
            "can_continue": bool(
                evaluation_factors
                and completed_count == len(evaluation_factors)
                and any(factor.is_relevant for factor in evaluation_factors)
            ),
            "has_pending_literature": any(not row["literature_calculated"] for row in rows),
            "literature_message_type": literature_message_type,
            "page_title": "Factores relevantes",
        }
    )
    return render(request, "evaluations/factors.html", context)


def factor_autosave(request, evaluation_id, factor_id):
    """Guarda una decisión individual y responde exclusivamente en JSON."""
    if request.method != "POST":
        return JsonResponse(
            {"success": False, "message": "Método no permitido."},
            status=405,
        )
    if not request.user.is_authenticated:
        return JsonResponse(
            {"success": False, "message": "La sesión no está autenticada."},
            status=403,
        )

    evaluation = Evaluation.objects.filter(pk=evaluation_id).first()
    if evaluation is None:
        return JsonResponse(
            {"success": False, "message": "La evaluación no existe."},
            status=404,
        )
    if not visible_evaluations(request.user).filter(pk=evaluation_id).exists():
        return JsonResponse(
            {"success": False, "message": "No tienes permiso para modificar esta evaluación."},
            status=403,
        )
    if evaluation.status == EvaluationStatus.BORRADOR:
        return JsonResponse(
            {"success": False, "message": "Completa primero los datos generales."},
            status=400,
        )

    evaluation_factor = evaluation.evaluation_factors.filter(pk=factor_id).first()
    if evaluation_factor is None:
        return JsonResponse(
            {"success": False, "message": "El factor no pertenece a esta evaluación."},
            status=404,
        )

    posted_factor_id = request.POST.get("evaluation_factor_id")
    if posted_factor_id and posted_factor_id != str(evaluation_factor.pk):
        return JsonResponse(
            {"success": False, "message": "El identificador del factor no coincide."},
            status=400,
        )

    raw_importance = request.POST.get("importancia_decisor")
    try:
        importance = int(raw_importance)
    except (TypeError, ValueError):
        importance = None
    if importance not in (1, 2, 3, 4):
        return JsonResponse(
            {"success": False, "message": "Selecciona una importancia válida."},
            status=400,
        )

    invalidates_following_steps = (
        evaluation.status
        not in (EvaluationStatus.BORRADOR, EvaluationStatus.DATOS_COMPLETOS)
        or evaluation.evaluation_factors.filter(
            evaluation_subfactors__isnull=False
        ).exists()
        or hasattr(evaluation, "result")
    )

    try:
        save_factor_decisions(
            evaluation,
            {f"factor_{evaluation_factor.pk}": importance},
            advance=False,
        )
    except ValidationError as exc:
        return JsonResponse(
            {"success": False, "message": exc.messages[0]},
            status=400,
        )
    except Exception:
        logger.exception(
            "Error inesperado al autoguardar el factor %s de la evaluación %s",
            factor_id,
            evaluation_id,
        )
        return JsonResponse(
            {"success": False, "message": "Ocurrió un error al guardar el factor."},
            status=500,
        )

    evaluation_factor.refresh_from_db()
    completed_count = evaluation.evaluation_factors.filter(
        importancia_decisor__isnull=False
    ).count()
    total_count = evaluation.evaluation_factors.count()
    can_continue = bool(
        completed_count == total_count
        and evaluation.evaluation_factors.filter(is_relevant=True).exists()
    )
    message = (
        "Cambio guardado. Los pasos posteriores quedaron invalidados."
        if invalidates_following_steps
        else "Cambio guardado."
    )
    return JsonResponse(
        {
            "success": True,
            "message": message,
            "evaluation_factor_id": evaluation_factor.pk,
            "importancia_decisor_label": evaluation_factor.get_importancia_decisor_display()
            if evaluation_factor.importancia_decisor
            else "Pendiente",
            "importancia_decisor_value": evaluation_factor.importancia_decisor,
            "importancia_relativa_label": evaluation_factor.get_importancia_relativa_display()
            if evaluation_factor.importancia_relativa
            else "Pendiente",
            "importancia_relativa_value": evaluation_factor.importancia_relativa,
            "importancia_relativa_badge_class": (
                f"importance-badge importance-{evaluation_factor.importancia_relativa}"
                if evaluation_factor.importancia_relativa
                else "status-inactive"
            ),
            "is_relevant": evaluation_factor.is_relevant,
            "estado_label": (
                "Relevante"
                if evaluation_factor.is_relevant
                else "No relevante"
                if evaluation_factor.importancia_relativa
                else "Pendiente"
            ),
            "estado_badge_class": (
                "status-active"
                if evaluation_factor.importancia_relativa and evaluation_factor.is_relevant
                else "status-inactive"
            ),
            "alcance_label": evaluation_factor.get_alcance_display(),
            "alcance_badge_class": (
                "scope-pill is-internal"
                if evaluation_factor.alcance == "INTERNO"
                else "scope-pill is-external"
            ),
            "evaluated_count": completed_count,
            "completed_count": completed_count,
            "total_count": total_count,
            "progress_label": f"{completed_count} / {total_count} evaluados",
            "can_continue": can_continue,
            "downstream_invalidated": invalidates_following_steps,
        }
    )


def csrf_failure(request, reason=""):
    if request.path.rstrip("/").endswith("autosave"):
        return JsonResponse(
            {"success": False, "message": "La sesión de seguridad expiró. Recarga la página."},
            status=403,
        )
    return django_csrf_failure(request, reason=reason)


@login_required
def subfactors(request, evaluation_id):
    evaluation = get_visible_evaluation(request.user, evaluation_id)
    if evaluation.status in (EvaluationStatus.BORRADOR, EvaluationStatus.DATOS_COMPLETOS):
        messages.warning(request, "Completa todos los factores antes de acceder a los subfactores.")
        return redirect("evaluations:factors", evaluation_id=evaluation.pk)

    relevant_factors = list(
        evaluation.evaluation_factors.filter(is_relevant=True)
        .annotate(
            total_subfactors=Count("evaluation_subfactors"),
            completed_subfactors=Count(
                "evaluation_subfactors",
                filter=Q(evaluation_subfactors__is_pending=False),
            ),
        )
        .order_by("orden")
    )
    requested_factor = request.GET.get("factor")
    selected_factor = next(
        (factor for factor in relevant_factors if str(factor.pk) == requested_factor),
        relevant_factors[0] if relevant_factors else None,
    )
    if selected_factor is None:
        messages.error(request, "La evaluación no tiene factores relevantes preparados.")
        return redirect("evaluations:factors", evaluation_id=evaluation.pk)

    selected_subfactors = list(selected_factor.evaluation_subfactors.order_by("orden"))
    form = SubfactorComplianceForm(
        request.POST or None,
        evaluation_subfactors=selected_subfactors,
    )
    if request.method == "POST" and form.is_valid():
        all_complete = save_subfactor_levels(evaluation, selected_factor, form.cleaned_data)
        if request.POST.get("action") == "result":
            if all_complete:
                try:
                    generate_evaluation_result(evaluation)
                except ValidationError as exc:
                    messages.error(request, exc.messages[0])
                    return redirect(f"{request.path}?factor={selected_factor.pk}")
                return redirect("evaluations:result", evaluation_id=evaluation.pk)
            messages.warning(request, "Aún existen subfactores pendientes de evaluar.")
        else:
            messages.success(request, "Avance de subfactores guardado.")
        return redirect(f"{request.path}?factor={selected_factor.pk}")

    rows = [
        {"subfactor": subfactor, "field": form[f"subfactor_{subfactor.pk}"]}
        for subfactor in selected_subfactors
    ]
    all_subfactors = EvaluationSubfactor.objects.filter(evaluation_factor__evaluation=evaluation)
    total_subfactors = all_subfactors.count()
    completed_subfactors = all_subfactors.filter(is_pending=False).count()
    progress = round(completed_subfactors * 100 / total_subfactors) if total_subfactors else 0

    context = _base_evaluation_context(evaluation)
    context.update(
        {
            "relevant_factors": relevant_factors,
            "selected_factor": selected_factor,
            "subfactor_rows": rows,
            "form": form,
            "total_subfactors": total_subfactors,
            "completed_subfactors": completed_subfactors,
            "progress": progress,
            "all_complete": bool(total_subfactors and completed_subfactors == total_subfactors),
            "page_title": "Subfactores",
        }
    )
    return render(request, "evaluations/subfactors.html", context)


def subfactor_autosave(request, evaluation_id, subfactor_id):
    """Guarda un nivel de cumplimiento individual y responde siempre en JSON."""
    if request.method != "POST":
        return JsonResponse(
            {"success": False, "message": "Método no permitido."},
            status=405,
        )
    if not request.user.is_authenticated:
        return JsonResponse(
            {"success": False, "message": "La sesión no está autenticada."},
            status=403,
        )

    evaluation = Evaluation.objects.filter(pk=evaluation_id).first()
    if evaluation is None:
        return JsonResponse(
            {"success": False, "message": "La evaluación no existe."},
            status=404,
        )
    if not visible_evaluations(request.user).filter(pk=evaluation_id).exists():
        return JsonResponse(
            {"success": False, "message": "No tienes permiso para modificar esta evaluación."},
            status=403,
        )

    evaluation_subfactor = (
        EvaluationSubfactor.objects.select_related("evaluation_factor")
        .filter(
            pk=subfactor_id,
            evaluation_factor__evaluation=evaluation,
            evaluation_factor__is_relevant=True,
        )
        .first()
    )
    if evaluation_subfactor is None:
        return JsonResponse(
            {"success": False, "message": "El subfactor no pertenece a esta evaluación."},
            status=404,
        )

    posted_subfactor_id = request.POST.get("evaluation_subfactor_id")
    if posted_subfactor_id and posted_subfactor_id != str(evaluation_subfactor.pk):
        return JsonResponse(
            {"success": False, "message": "El identificador del subfactor no coincide."},
            status=400,
        )

    raw_level = request.POST.get("nivel_cumplimiento")
    try:
        level = int(raw_level)
    except (TypeError, ValueError):
        level = None
    if level not in (1, 2, 3, 4):
        return JsonResponse(
            {"success": False, "message": "Selecciona un nivel de cumplimiento válido."},
            status=400,
        )

    invalidates_following_steps = (
        hasattr(evaluation, "result")
        or evaluation.generated_reports.filter(status="GENERADO").exists()
    )
    evaluation_factor = evaluation_subfactor.evaluation_factor
    try:
        save_subfactor_levels(
            evaluation,
            evaluation_factor,
            {f"subfactor_{evaluation_subfactor.pk}": level},
        )
    except ValidationError as exc:
        return JsonResponse(
            {"success": False, "message": exc.messages[0]},
            status=400,
        )
    except Exception:
        logger.exception(
            "Error inesperado al autoguardar el subfactor %s de la evaluación %s",
            subfactor_id,
            evaluation_id,
        )
        return JsonResponse(
            {"success": False, "message": "Ocurrió un error al guardar el subfactor."},
            status=500,
        )

    evaluation_subfactor.refresh_from_db()
    factor_subfactors = EvaluationSubfactor.objects.filter(
        evaluation_factor=evaluation_factor
    )
    factor_total_count = factor_subfactors.count()
    factor_completed_count = factor_subfactors.filter(is_pending=False).count()
    factor_progress_percent = (
        round(factor_completed_count * 100 / factor_total_count)
        if factor_total_count
        else 0
    )
    global_subfactors = EvaluationSubfactor.objects.filter(
        evaluation_factor__evaluation=evaluation
    )
    global_total_count = global_subfactors.count()
    global_completed_count = global_subfactors.filter(is_pending=False).count()
    global_progress_percent = (
        round(global_completed_count * 100 / global_total_count)
        if global_total_count
        else 0
    )
    can_view_result = bool(
        global_total_count and global_completed_count == global_total_count
    )
    weight = evaluation_subfactor.ponderacion
    message = (
        "Cambio guardado. El resultado y los reportes anteriores quedaron invalidados."
        if invalidates_following_steps
        else "Cambio guardado."
    )
    return JsonResponse(
        {
            "success": True,
            "message": message,
            "evaluation_subfactor_id": evaluation_subfactor.pk,
            "evaluation_factor_id": evaluation_factor.pk,
            "nivel_cumplimiento_value": evaluation_subfactor.nivel_cumplimiento,
            "nivel_cumplimiento_label": evaluation_subfactor.get_nivel_cumplimiento_display(),
            "ponderacion": float(weight) if weight is not None else None,
            "ponderacion_label": f"{weight:.2f}" if weight is not None else "—",
            "ponderacion_percent": round(float(weight) * 100 / 4) if weight is not None else 0,
            "estado_label": "Evaluado" if not evaluation_subfactor.is_pending else "Pendiente",
            "estado_badge_class": "status-active" if not evaluation_subfactor.is_pending else "status-inactive",
            "factor_completed_count": factor_completed_count,
            "factor_total_count": factor_total_count,
            "factor_progress_percent": factor_progress_percent,
            "global_completed_count": global_completed_count,
            "global_total_count": global_total_count,
            "global_progress_percent": global_progress_percent,
            "can_view_result": can_view_result,
            "downstream_invalidated": invalidates_following_steps,
        }
    )


@login_required
def result(request, evaluation_id):
    evaluation = get_visible_evaluation(request.user, evaluation_id)
    pending = EvaluationSubfactor.objects.filter(
        evaluation_factor__evaluation=evaluation,
        is_pending=True,
    ).exists()
    if evaluation.status not in (
        EvaluationStatus.SUBFACTORES_COMPLETOS,
        EvaluationStatus.RESULTADO_GENERADO,
        EvaluationStatus.REPORTE_DISPONIBLE,
    ) or pending:
        messages.warning(request, "No puedes ver el resultado mientras existan subfactores pendientes.")
        if evaluation.status in (EvaluationStatus.BORRADOR, EvaluationStatus.DATOS_COMPLETOS):
            return redirect("evaluations:factors", evaluation_id=evaluation.pk)
        return redirect("evaluations:subfactors", evaluation_id=evaluation.pk)
    if request.method == "POST":
        try:
            generate_evaluation_result(evaluation)
        except ValidationError as exc:
            messages.error(request, exc.messages[0])
        else:
            messages.success(request, "Resultado GUIOS calculado correctamente.")
        return redirect("evaluations:result", evaluation_id=evaluation.pk)

    evaluation_result = EvaluationResult.objects.filter(
        evaluation=evaluation,
        status=ResultStatus.VIGENTE,
    ).first()
    context = _base_evaluation_context(evaluation)
    if evaluation_result is None:
        context.update(
            {
                "page_title": "Resultado pendiente de generar",
                "invalidated_result": EvaluationResult.objects.filter(
                    evaluation=evaluation,
                    status=ResultStatus.INVALIDADO,
                ).exists(),
            }
        )
        return render(request, "evaluations/result_pending.html", context)

    factors = list(evaluation.evaluation_factors.filter(is_relevant=True).order_by("orden"))
    group_labels = {
        FodaClassification.FORTALEZA: "Fortalezas",
        FodaClassification.OPORTUNIDAD: "Oportunidades",
        FodaClassification.DEBILIDAD: "Debilidades",
        FodaClassification.AMENAZA: "Amenazas",
    }
    groups = [
        {
            "code": code,
            "label": group_labels[code],
            "factors": [factor for factor in factors if factor.foda == code],
        }
        for code in FodaClassification.values
    ]
    context.update(
        {
            "page_title": "Resultado de evaluación",
            "result": evaluation_result,
            "result_factors": factors,
            "foda_groups": groups,
            "current_report": evaluation.generated_reports.filter(
                status="GENERADO",
                result_calculated_at=evaluation_result.calculated_at,
            ).first(),
        }
    )
    return render(request, "evaluations/result.html", context)


@login_required
def results(request):
    completed = visible_evaluations(request.user).filter(
        result__status=ResultStatus.VIGENTE,
    ).select_related("result")
    return render(
        request,
        "evaluations/results.html",
        {"active_nav": "results", "page_title": "Resultados", "completed": completed},
    )
