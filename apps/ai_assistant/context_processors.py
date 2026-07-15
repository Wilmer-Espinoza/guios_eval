from django.conf import settings
from django.db.models import F

from .models import AIAnalysis, AnalysisStatus, AnalysisType


SECTION_BY_URL_NAME = {
    "create": "general_data",
    "general_data": "general_data",
    "factors": "factors",
    "subfactors": "subfactors",
    "result": "result",
}


def ai_assistant(request):
    context = {
        "ai_assistant_configured": bool(settings.GEMINI_API_KEY),
        "ai_section": None,
        "ai_section_help": None,
        "ai_result_analysis": None,
    }
    if not request.user.is_authenticated or request.resolver_match is None:
        return context
    section = SECTION_BY_URL_NAME.get(request.resolver_match.url_name)
    if not section:
        return context
    evaluation_id = request.resolver_match.kwargs.get("evaluation_id")
    help_query = AIAnalysis.objects.filter(
        analysis_type=AnalysisType.SECTION_HELP,
        status=AnalysisStatus.GENERATED,
        prompt_version=f"help-{section}-v2",
    ).select_related("generated_by")
    if evaluation_id:
        help_query = help_query.filter(evaluation_id=evaluation_id)
    else:
        help_query = help_query.filter(evaluation__isnull=True, generated_by=request.user)
    context.update(
        {
            "ai_section": section,
            "ai_section_help": help_query.first(),
        }
    )
    if evaluation_id and section == "result":
        context["ai_result_analysis"] = (
            AIAnalysis.objects.filter(
                evaluation_id=evaluation_id,
                analysis_type=AnalysisType.RESULT_EXPLANATION,
                status=AnalysisStatus.GENERATED,
                result_calculated_at=F("evaluation__result__calculated_at"),
            )
            .select_related("generated_by")
            .first()
        )
    return context
