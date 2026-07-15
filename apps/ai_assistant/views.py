from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.evaluations.permissions import get_visible_evaluation

from .services import (
    generate_importance_justification,
    generate_result_explanation,
    generate_section_help,
)
from .services.analysis import SECTION_GUIDANCE
from .services.gemini_client import GeminiError


SECTION_ROUTES = {
    "general_data": "evaluations:general_data",
    "factors": "evaluations:factors",
    "subfactors": "evaluations:subfactors",
    "result": "evaluations:result",
}


@login_required
@require_POST
def result_explanation(request, evaluation_id):
    evaluation = get_visible_evaluation(request.user, evaluation_id)
    try:
        generate_result_explanation(evaluation, request.user)
    except (GeminiError, ValidationError) as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, "Explicación complementaria generada correctamente.")
    return redirect("evaluations:result", evaluation_id=evaluation.pk)


@login_required
@require_POST
def section_help(request, section):
    if section not in SECTION_GUIDANCE:
        messages.error(request, "La sección solicitada no es válida.")
        return redirect("dashboard")
    evaluation = None
    evaluation_id = request.POST.get("evaluation_id")
    if evaluation_id:
        try:
            evaluation_id = int(evaluation_id)
        except (TypeError, ValueError):
            messages.error(request, "La evaluación indicada no es válida.")
            return redirect("evaluations:create")
        evaluation = get_visible_evaluation(request.user, evaluation_id)
    selected_factor_id = request.POST.get("selected_factor_id")
    if selected_factor_id:
        try:
            selected_factor_id = int(selected_factor_id)
        except (TypeError, ValueError):
            selected_factor_id = None
    try:
        generate_section_help(
            section,
            request.user,
            evaluation=evaluation,
            selected_factor_id=selected_factor_id,
        )
    except (GeminiError, ValidationError) as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, "Ayuda de la sección generada correctamente.")
    if evaluation is None:
        return redirect("evaluations:create")
    return redirect(SECTION_ROUTES[section], evaluation_id=evaluation.pk)


@login_required
@require_POST
def importance_justification(request, evaluation_id, factor_id):
    evaluation = get_visible_evaluation(request.user, evaluation_id)
    evaluation_factor = get_object_or_404(
        evaluation.evaluation_factors.select_related(
            "original_factor__dimension"
        ),
        pk=factor_id,
    )
    try:
        generate_importance_justification(evaluation_factor, request.user)
    except (GeminiError, ValidationError) as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, "Justificación de importancia generada correctamente.")
    return HttpResponseRedirect(
        f"{reverse('evaluations:factors', args=(evaluation.pk,))}#factor-{evaluation_factor.pk}"
    )
