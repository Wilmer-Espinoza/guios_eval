from html import escape
from io import BytesIO

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import transaction
from django.db.models import Max, Q
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from apps.ai_assistant.models import AIAnalysis, AnalysisStatus, AnalysisType
from apps.evaluations.models import (
    Evaluation,
    EvaluationStatus,
    EvaluationStep,
    EvaluationSubfactor,
    FodaClassification,
    ResultStatus,
)

from .models import GeneratedReport, ReportStatus


NAVY = colors.HexColor("#1E3A5F")
BLUE = colors.HexColor("#2E6FD8")
TEXT = colors.HexColor("#1F2937")
MUTED = colors.HexColor("#6B7280")
BORDER = colors.HexColor("#DCE3EC")
SURFACE = colors.HexColor("#F5F7FA")
GREEN = colors.HexColor("#D1FAE5")
AMBER = colors.HexColor("#FEF3C7")
RED = colors.HexColor("#FEE2E2")


def safe_text(value):
    """Escapa texto guardado antes de entregarlo al parser XML de ReportLab."""
    return escape(str(value or ""), quote=True)


def validate_report_ready(evaluation):
    try:
        result = evaluation.result
    except ObjectDoesNotExist as exc:
        raise ValidationError("La evaluación todavía no tiene un resultado final.") from exc
    if result.status != ResultStatus.VIGENTE:
        raise ValidationError("El resultado fue invalidado y debe recalcularse antes del reporte.")
    if EvaluationSubfactor.objects.filter(
        Q(is_pending=True) | Q(nivel_cumplimiento__isnull=True) | Q(ponderacion__isnull=True),
        evaluation_factor__evaluation=evaluation,
    ).exists():
        raise ValidationError("No se puede generar el reporte mientras existan subfactores pendientes.")
    return result


def validate_generated_report(report):
    """Comprueba que una versión registrada todavía representa el resultado vigente."""
    if report.status != ReportStatus.GENERATED:
        raise ValidationError("El reporte fue invalidado por cambios posteriores.")
    result = validate_report_ready(report.evaluation)
    if report.result_calculated_at != result.calculated_at:
        raise ValidationError("El reporte no corresponde al resultado vigente de la evaluación.")
    return result


def get_report_data(evaluation):
    evaluation = (
        Evaluation.objects.select_related(
            "organization", "software", "responsible_user", "result"
        ).get(pk=evaluation.pk)
    )
    result = validate_report_ready(evaluation)
    factors = list(
        evaluation.evaluation_factors.order_by("orden").prefetch_related(
            "evaluation_subfactors"
        )
    )
    relevant_factors = [factor for factor in factors if factor.is_relevant]
    subfactors = [
        subfactor
        for factor in relevant_factors
        for subfactor in factor.evaluation_subfactors.all()
    ]
    groups = {
        classification: [factor for factor in relevant_factors if factor.foda == classification]
        for classification in FodaClassification.values
    }
    ai_analysis = (
        AIAnalysis.objects.filter(
            evaluation=evaluation,
            analysis_type=AnalysisType.RESULT_EXPLANATION,
            status=AnalysisStatus.GENERATED,
            result_calculated_at=result.calculated_at,
        )
        .select_related("generated_by")
        .first()
    )
    return {
        "evaluation": evaluation,
        "organization": evaluation.organization,
        "software": evaluation.software,
        "responsible": evaluation.responsible_user,
        "result": result,
        "factors": factors,
        "relevant_factors": relevant_factors,
        "subfactors": subfactors,
        "foda_groups": groups,
        "ai_analysis": ai_analysis,
    }


def _styles():
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="ReportTitle", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=18, leading=23, textColor=NAVY, spaceAfter=5))
    styles.add(ParagraphStyle(name="ReportSubtitle", parent=styles["BodyText"], fontSize=10, leading=14, textColor=MUTED, spaceAfter=12))
    styles.add(ParagraphStyle(name="Section", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=NAVY, spaceBefore=7, spaceAfter=7))
    styles.add(ParagraphStyle(name="Body", parent=styles["BodyText"], fontSize=8.7, leading=12.5, textColor=TEXT))
    styles.add(ParagraphStyle(name="Muted", parent=styles["BodyText"], fontSize=8, leading=11, textColor=MUTED))
    styles.add(ParagraphStyle(name="GuiosCode", parent=styles["BodyText"], fontName="Helvetica-Bold", fontSize=22, leading=25, alignment=TA_CENTER, textColor=BLUE))
    styles.add(ParagraphStyle(name="Cell", parent=styles["BodyText"], fontSize=7.3, leading=9.4, textColor=TEXT, alignment=TA_LEFT))
    styles.add(ParagraphStyle(name="HeaderCell", parent=styles["BodyText"], fontName="Helvetica-Bold", fontSize=6.1, leading=7.3, textColor=colors.white, alignment=TA_LEFT, splitLongWords=False))
    return styles


def _table(rows, widths, *, header=False, row_backgrounds=False):
    table = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    commands = [
        ("BOX", (0, 0), (-1, -1), 0.55, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.35, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    if header:
        commands.append(("BACKGROUND", (0, 0), (-1, 0), NAVY))
    if row_backgrounds:
        commands.append(("ROWBACKGROUNDS", (0, 1 if header else 0), (-1, -1), [colors.white, SURFACE]))
    table.setStyle(TableStyle(commands))
    return table


def _label_value_rows(items, styles):
    rows = []
    for left_label, left_value, right_label, right_value in items:
        rows.append(
            [
                Paragraph(f"<b>{safe_text(left_label)}</b>", styles["Muted"]),
                Paragraph(safe_text(left_value) or "-", styles["Body"]),
                Paragraph(f"<b>{safe_text(right_label)}</b>", styles["Muted"]),
                Paragraph(safe_text(right_value) or "-", styles["Body"]),
            ]
        )
    return _table(rows, [34 * mm, 55 * mm, 34 * mm, 55 * mm])


def _factor_list(factors):
    if not factors:
        return "Sin factores clasificados"
    return "<br/>".join(
        f"- {safe_text(factor.factor_name_snapshot)} ({factor.ponderacion_media:.2f})"
        for factor in factors
    )


def _header_footer(canvas, doc, report_code, generated_at):
    canvas.saveState()
    canvas.setStrokeColor(BORDER)
    canvas.setFillColor(NAVY)
    canvas.setFont("Helvetica-Bold", 10)
    canvas.drawString(doc.leftMargin, A4[1] - 14 * mm, "GUIOS Eval")
    canvas.setFillColor(MUTED)
    canvas.setFont("Helvetica", 7.5)
    canvas.drawRightString(A4[0] - doc.rightMargin, A4[1] - 14 * mm, f"{report_code} | {generated_at:%d/%m/%Y %H:%M}")
    canvas.line(doc.leftMargin, A4[1] - 16 * mm, A4[0] - doc.rightMargin, A4[1] - 16 * mm)
    canvas.line(doc.leftMargin, 12 * mm, A4[0] - doc.rightMargin, 12 * mm)
    canvas.drawString(doc.leftMargin, 8 * mm, "GUIOS Eval - Reporte generado automáticamente")
    canvas.drawRightString(A4[0] - doc.rightMargin, 8 * mm, f"Página {canvas.getPageNumber()}")
    canvas.restoreState()


def build_report_pdf(data, *, version, generated_at):
    evaluation = data["evaluation"]
    organization = data["organization"]
    software = data["software"]
    result = data["result"]
    responsible = data["responsible"]
    styles = _styles()
    report_code = f"GUIOS-E{evaluation.pk:05d}-V{version:02d}"
    buffer = BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=22 * mm, bottomMargin=18 * mm, title="Reporte de evaluación de adopción FLOSS", author="GUIOS Eval")

    responsible_name = responsible.get_full_name().strip() or responsible.get_username()
    result_calculated_at = timezone.localtime(result.calculated_at)
    story = [
        Paragraph("REPORTE DE EVALUACIÓN DE ADOPCIÓN FLOSS", styles["ReportTitle"]),
        Paragraph(f"GUIOS Eval | Evaluación #{evaluation.pk} | Versión {version}", styles["ReportSubtitle"]),
        Paragraph("DATOS DEL REPORTE", styles["Section"]),
        _label_value_rows(
            [
                ("Fecha de generación", f"{generated_at:%d/%m/%Y %H:%M}", "Responsable", responsible_name),
                ("Código de evaluación", f"EVAL-{evaluation.pk:05d}", "Estado", evaluation.get_status_display()),
            ],
            styles,
        ),
        Spacer(1, 8),
        Paragraph("ORGANIZACIÓN", styles["Section"]),
        _label_value_rows(
            [
                ("Nombre", organization.nombre, "RUC", organization.ruc),
                ("Sector", organization.sector, "Correo", organization.correo_institucional),
                ("Dirección", organization.direccion, "Teléfono", organization.telefono),
            ],
            styles,
        ),
        Spacer(1, 8),
        Paragraph("SOFTWARE EVALUADO", styles["Section"]),
        _label_value_rows(
            [
                ("Nombre", software.nombre, "Versión", software.version),
                ("Tipo", software.tipo, "Proveedor", software.proveedor),
                ("Licencia", software.licencia, "Descripción", software.descripcion or "Sin descripción registrada"),
            ],
            styles,
        ),
        Spacer(1, 9),
        Paragraph("RESULTADO FINAL", styles["Section"]),
        _table(
            [[Paragraph(safe_text(result.recommendation_code), styles["GuiosCode"]), Paragraph(f"<b>{safe_text(result.recommendation_title)}</b><br/>{safe_text(result.recommendation_description)}<br/><br/><b>Puntaje global:</b> {result.puntaje_global:.2f} / 4<br/><b>Resultado calculado:</b> {result_calculated_at:%d/%m/%Y %H:%M}", styles["Body"])]],
            [22 * mm, 156 * mm],
        ),
        Spacer(1, 9),
        Paragraph("RESUMEN FODA", styles["Section"]),
        _table(
            [[Paragraph("Fortalezas", styles["Body"]), Paragraph("Oportunidades", styles["Body"]), Paragraph("Debilidades", styles["Body"]), Paragraph("Amenazas", styles["Body"])], [Paragraph(str(result.total_fortalezas), styles["GuiosCode"]), Paragraph(str(result.total_oportunidades), styles["GuiosCode"]), Paragraph(str(result.total_debilidades), styles["GuiosCode"]), Paragraph(str(result.total_amenazas), styles["GuiosCode"])]],
            [44.5 * mm] * 4,
        ),
        PageBreak(),
        Paragraph("DETALLE FODA", styles["Section"]),
        _table(
            [
                [Paragraph("<b>Fortalezas</b>", styles["Body"]), Paragraph("<b>Oportunidades</b>", styles["Body"])],
                [Paragraph(_factor_list(data["foda_groups"][FodaClassification.FORTALEZA]), styles["Cell"]), Paragraph(_factor_list(data["foda_groups"][FodaClassification.OPORTUNIDAD]), styles["Cell"])],
                [Paragraph("<b>Debilidades</b>", styles["Body"]), Paragraph("<b>Amenazas</b>", styles["Body"])],
                [Paragraph(_factor_list(data["foda_groups"][FodaClassification.DEBILIDAD]), styles["Cell"]), Paragraph(_factor_list(data["foda_groups"][FodaClassification.AMENAZA]), styles["Cell"])],
            ],
            [89 * mm, 89 * mm],
        ),
        Spacer(1, 10),
        Paragraph("DETALLE DE FACTORES EVALUADOS", styles["Section"]),
    ]

    factor_rows = [[Paragraph(label, styles["HeaderCell"]) for label in ("#", "Factor", "Dimensión", "Importancia<br/>sugerida", "Importancia<br/>del decisor", "Importancia<br/>relativa", "Alcance", "Ponderación<br/>media", "FODA")]]
    for index, factor in enumerate(data["factors"], start=1):
        factor_rows.append(
            [
                Paragraph(str(index), styles["Cell"]),
                Paragraph(safe_text(factor.factor_name_snapshot), styles["Cell"]),
                Paragraph(safe_text(factor.dimension_name_snapshot), styles["Cell"]),
                Paragraph(safe_text(factor.get_importancia_sugerida_display()), styles["Cell"]),
                Paragraph(safe_text(factor.get_importancia_decisor_display() if factor.importancia_decisor else "-"), styles["Cell"]),
                Paragraph(safe_text(factor.get_importancia_relativa_display() if factor.importancia_relativa else "-"), styles["Cell"]),
                Paragraph(safe_text(factor.get_alcance_display()), styles["Cell"]),
                Paragraph(f"{factor.ponderacion_media:.2f}" if factor.ponderacion_media is not None else "-", styles["Cell"]),
                Paragraph(safe_text(factor.get_foda_display() if factor.foda else "No relevante"), styles["Cell"]),
            ]
        )
    story.extend(
        [
            _table(factor_rows, [7 * mm, 37 * mm, 22 * mm, 16 * mm, 19 * mm, 16 * mm, 17 * mm, 18 * mm, 26 * mm], header=True, row_backgrounds=True),
            PageBreak(),
            Paragraph("DETALLE DE SUBFACTORES RELEVANTES", styles["Section"]),
        ]
    )

    subfactor_rows = [[Paragraph(label, styles["HeaderCell"]) for label in ("Factor", "Subfactor", "Nivel de cumplimiento", "Ponderación")]]
    for subfactor in data["subfactors"]:
        subfactor_rows.append(
            [
                Paragraph(safe_text(subfactor.evaluation_factor.factor_name_snapshot), styles["Cell"]),
                Paragraph(safe_text(subfactor.subfactor_name_snapshot), styles["Cell"]),
                Paragraph(safe_text(subfactor.get_nivel_cumplimiento_display()), styles["Cell"]),
                Paragraph(f"{subfactor.ponderacion:.2f}", styles["Cell"]),
            ]
        )
    story.extend(
        [
            _table(subfactor_rows, [35 * mm, 91 * mm, 30 * mm, 22 * mm], header=True, row_backgrounds=True),
            Spacer(1, 12),
        ]
    )
    ai_analysis = data.get("ai_analysis")
    if ai_analysis:
        story.extend(
            [
                Paragraph("ANÁLISIS COMPLEMENTARIO CON IA", styles["Section"]),
                Paragraph(safe_text(ai_analysis.content).replace("\n", "<br/>"), styles["Body"]),
                Spacer(1, 6),
                Paragraph(
                    "Este análisis fue generado como apoyo interpretativo. Los cálculos y la "
                    "recomendación final provienen del método GUIOS Eval.",
                    styles["Muted"],
                ),
                Spacer(1, 10),
            ]
        )
    story.extend(
        [
            Paragraph("CONCLUSIÓN", styles["Section"]),
            Paragraph(safe_text(result.recommendation_description), styles["Body"]),
            Spacer(1, 7),
            Paragraph("Este reporte fue generado automáticamente por GUIOS Eval usando exclusivamente los datos guardados en la evaluación y las reglas del método GUIOS.", styles["Muted"]),
        ]
    )

    document.build(
        story,
        onFirstPage=lambda canvas, doc: _header_footer(canvas, doc, report_code, generated_at),
        onLaterPages=lambda canvas, doc: _header_footer(canvas, doc, report_code, generated_at),
    )
    content = buffer.getvalue()
    buffer.close()
    return content


@transaction.atomic
def create_report(evaluation, generated_by, *, notes="", force_new=False):
    locked_evaluation = Evaluation.objects.select_for_update().get(pk=evaluation.pk)
    data = get_report_data(locked_evaluation)
    if not force_new:
        existing = GeneratedReport.objects.filter(
            evaluation=locked_evaluation,
            result_calculated_at=data["result"].calculated_at,
            status=ReportStatus.GENERATED,
        ).first()
        if existing:
            return existing, False
    last_version = (
        GeneratedReport.objects.filter(evaluation=locked_evaluation).aggregate(maximum=Max("version"))["maximum"]
        or 0
    )
    version = last_version + 1
    file_name = f"GUIOS_Eval_E{locked_evaluation.pk:05d}_v{version}.pdf"
    report = GeneratedReport.objects.create(
        evaluation=locked_evaluation,
        generated_by=generated_by,
        result_calculated_at=data["result"].calculated_at,
        version=version,
        file_name=file_name,
        status=ReportStatus.GENERATED,
        notes=notes,
    )
    locked_evaluation.status = EvaluationStatus.REPORTE_DISPONIBLE
    locked_evaluation.current_step = EvaluationStep.REPORTE
    locked_evaluation.save(update_fields=("status", "current_step", "updated_at"))
    return report, True


def render_report_pdf(report):
    """Renderiza una versión existente sin crear registros ni cambiar su versión."""
    report = GeneratedReport.objects.select_related("evaluation").get(pk=report.pk)
    validate_generated_report(report)
    data = get_report_data(report.evaluation)
    return build_report_pdf(
        data,
        version=report.version,
        generated_at=timezone.localtime(report.generated_at),
    )
