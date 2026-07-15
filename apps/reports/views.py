from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.evaluations.permissions import get_visible_evaluation, visible_evaluations
from apps.evaluations.views import _stepper_steps

from .models import GeneratedReport, ReportStatus
from .services import create_report, get_report_data, render_report_pdf, validate_generated_report


def _visible_reports(user):
    return GeneratedReport.objects.filter(
        evaluation__in=visible_evaluations(user)
    ).select_related(
        "evaluation__organization",
        "evaluation__software",
        "evaluation__result",
        "generated_by",
    )


def _get_visible_report(user, report_id):
    return get_object_or_404(_visible_reports(user), pk=report_id)


@login_required
def index(request):
    return render(
        request,
        "reports/index.html",
        {
            "active_nav": "reports",
            "page_title": "Reportes generados",
            "reports": _visible_reports(request.user),
        },
    )


@login_required
@require_POST
def generate(request, evaluation_id):
    evaluation = get_visible_evaluation(request.user, evaluation_id)
    try:
        report, created = create_report(evaluation, request.user)
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
        return redirect("evaluations:result", evaluation_id=evaluation.pk)
    if created:
        messages.success(request, f"Reporte v{report.version} generado correctamente.")
    else:
        messages.info(request, "La evaluación ya tiene un reporte vigente para este resultado.")
    return redirect("reports:preview", report_id=report.pk)


@login_required
def latest_preview(request, evaluation_id):
    evaluation = get_visible_evaluation(request.user, evaluation_id)
    report = evaluation.generated_reports.filter(
        status=ReportStatus.GENERATED,
        result_calculated_at=getattr(getattr(evaluation, "result", None), "calculated_at", None),
    ).first()
    if report is None:
        messages.info(request, "Genere el reporte desde el resultado antes de abrir su vista previa.")
        return redirect("evaluations:result", evaluation_id=evaluation.pk)
    return redirect("reports:preview", report_id=report.pk)


@login_required
def preview(request, report_id):
    report = _get_visible_report(request.user, report_id)
    try:
        validate_generated_report(report)
        data = get_report_data(report.evaluation)
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
        return redirect("reports:index")
    data.update(
        {
            "report": report,
            "active_nav": "reports",
            "page_title": f"Reporte v{report.version}",
            "stepper_steps": _stepper_steps(report.evaluation),
        }
    )
    return render(request, "reports/preview.html", data)


@login_required
def download_pdf(request, report_id):
    report = _get_visible_report(request.user, report_id)
    try:
        pdf_bytes = render_report_pdf(report)
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
        return redirect("reports:index")
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{report.file_name}"'
    response["Content-Length"] = len(pdf_bytes)
    return response


@login_required
@require_POST
def new_version(request, report_id):
    source_report = _get_visible_report(request.user, report_id)
    try:
        validate_generated_report(source_report)
        report, _ = create_report(
            source_report.evaluation,
            request.user,
            notes=f"Nueva versión solicitada desde v{source_report.version}.",
            force_new=True,
        )
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
        return redirect("reports:index")
    messages.success(request, f"Nueva versión v{report.version} generada correctamente.")
    return redirect("reports:preview", report_id=report.pk)
