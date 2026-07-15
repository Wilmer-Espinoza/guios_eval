from decimal import Decimal
from io import BytesIO, StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from pypdf import PdfReader

from apps.accounts.models import UserProfile, UserRole
from apps.catalog.models import Organization, Software
from apps.evaluations.models import (
    EvaluationStatus,
    EvaluationStep,
    EvaluationSubfactor,
    ResultStatus,
)
from apps.evaluations.services import (
    create_evaluation_with_snapshots,
    generate_evaluation_result,
    save_factor_decisions,
    save_subfactor_levels,
)

from .models import GeneratedReport, ReportStatus


class ReportFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("load_guios_catalog", stdout=StringIO())
        cls.owner = get_user_model().objects.create_user(
            username="report-owner", password="test-password", first_name="Ana"
        )
        cls.other = get_user_model().objects.create_user(
            username="other-report-user", password="test-password"
        )
        cls.admin = get_user_model().objects.create_user(
            username="report-admin", password="test-password"
        )
        UserProfile.objects.update_or_create(
            user=cls.admin, defaults={"role": UserRole.ADMINISTRADOR}
        )
        cls.organization = Organization.objects.create(
            nombre="Universidad GUIOS",
            ruc="1795555555001",
            sector="Educacion",
            direccion="Guayaquil",
            telefono="042000001",
            correo_institucional="reportes@example.test",
        )
        cls.software = Software.objects.create(
            nombre="Suite FLOSS Academica",
            version="5.0",
            tipo="Aplicacion web",
            proveedor="Comunidad GUIOS",
            licencia="AGPL-3.0",
            descripcion="Solucion institucional evaluada.",
        )

    def setUp(self):
        self.client.force_login(self.owner)

    def create_evaluation(self):
        return create_evaluation_with_snapshots(
            organization=self.organization,
            software=self.software,
            responsible_user=self.owner,
            observations="Evaluacion para reporte formal.",
        )

    def complete_evaluation(self):
        evaluation = self.create_evaluation()
        decisions = {
            f"factor_{factor.pk}": 4
            for factor in evaluation.evaluation_factors.all()
        }
        save_factor_decisions(evaluation, decisions, advance=True)
        EvaluationSubfactor.objects.filter(
            evaluation_factor__evaluation=evaluation
        ).update(
            nivel_cumplimiento=4,
            ponderacion=Decimal("4.00"),
            is_pending=False,
        )
        evaluation.status = EvaluationStatus.SUBFACTORES_COMPLETOS
        evaluation.current_step = EvaluationStep.RESULTADO
        evaluation.save(update_fields=("status", "current_step", "updated_at"))
        generate_evaluation_result(evaluation)
        evaluation.refresh_from_db()
        return evaluation

    def generate_report(self, evaluation):
        return self.client.post(reverse("reports:generate", args=(evaluation.pk,)))

    def test_report_is_blocked_without_final_result(self):
        evaluation = self.create_evaluation()
        response = self.generate_report(evaluation)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(GeneratedReport.objects.count(), 0)

    def test_generate_registers_report_before_download_and_updates_evaluation(self):
        evaluation = self.complete_evaluation()
        response = self.generate_report(evaluation)

        report = GeneratedReport.objects.get()
        self.assertRedirects(response, reverse("reports:preview", args=(report.pk,)))
        history = self.client.get(reverse("reports:index"))
        self.assertContains(history, "Universidad GUIOS")
        self.assertContains(history, "Descargar PDF")
        self.assertNotContains(history, "Nueva versión PDF")
        self.assertNotContains(
            self.client.get(reverse("reports:preview", args=(report.pk,))),
            "Nueva versión PDF",
        )
        evaluation.refresh_from_db()
        self.assertEqual(evaluation.status, EvaluationStatus.REPORTE_DISPONIBLE)
        self.assertEqual(evaluation.current_step, EvaluationStep.REPORTE)

    def test_download_existing_report_does_not_create_another_version(self):
        evaluation = self.complete_evaluation()
        self.generate_report(evaluation)
        report = GeneratedReport.objects.get()
        response = self.client.get(reverse("reports:download_pdf", args=(report.pk,)))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertTrue(response.content.startswith(b"%PDF"))
        self.assertEqual(report.version, 1)
        self.assertEqual(report.status, ReportStatus.GENERATED)
        self.assertEqual(GeneratedReport.objects.count(), 1)

        text = "\n".join(
            page.extract_text() or ""
            for page in PdfReader(BytesIO(response.content)).pages
        )
        self.assertIn("GUIOS Eval", text)
        self.assertIn("Universidad GUIOS", text)
        self.assertIn("Suite FLOSS Academica", text)
        self.assertIn("Adoptar", text)

    def test_only_explicit_new_version_action_creates_another_version(self):
        evaluation = self.complete_evaluation()
        self.generate_report(evaluation)
        first = GeneratedReport.objects.get()
        download_url = reverse("reports:download_pdf", args=(first.pk,))
        self.client.get(download_url)
        self.client.get(download_url)
        self.assertEqual(GeneratedReport.objects.count(), 1)

        response = self.client.post(reverse("reports:new_version", args=(first.pk,)))
        self.assertEqual(
            list(
                GeneratedReport.objects.filter(evaluation=evaluation)
                .order_by("version")
                .values_list("version", flat=True)
            ),
            [1, 2],
        )
        second = GeneratedReport.objects.get(version=2)
        self.assertRedirects(response, reverse("reports:preview", args=(second.pk,)))

    def test_report_permissions_allow_owner_and_admin_but_not_other_user(self):
        evaluation = self.complete_evaluation()
        self.generate_report(evaluation)
        report = GeneratedReport.objects.get()
        preview_url = reverse("reports:preview", args=(report.pk,))
        self.assertEqual(self.client.get(preview_url).status_code, 200)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(preview_url).status_code, 200)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(preview_url).status_code, 404)
        self.assertEqual(
            self.client.get(reverse("reports:download_pdf", args=(report.pk,))).status_code,
            404,
        )

    def test_modifying_subfactor_invalidates_result_and_prior_reports(self):
        evaluation = self.complete_evaluation()
        self.generate_report(evaluation)
        report = GeneratedReport.objects.get()
        factor = evaluation.evaluation_factors.filter(is_relevant=True).first()
        subfactor = factor.evaluation_subfactors.first()

        save_subfactor_levels(
            evaluation,
            factor,
            {f"subfactor_{subfactor.pk}": 3},
        )

        self.assertEqual(
            GeneratedReport.objects.get().status,
            ReportStatus.INVALIDATED,
        )
        evaluation.result.refresh_from_db()
        self.assertEqual(evaluation.result.status, ResultStatus.INVALIDADO)
        response = self.client.get(reverse("reports:download_pdf", args=(report.pk,)))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(GeneratedReport.objects.count(), 1)

    def test_generate_is_idempotent_for_the_same_result(self):
        evaluation = self.complete_evaluation()
        self.generate_report(evaluation)
        self.generate_report(evaluation)
        self.assertEqual(GeneratedReport.objects.count(), 1)

    def test_recalculating_result_invalidates_existing_report(self):
        evaluation = self.complete_evaluation()
        self.generate_report(evaluation)
        report = GeneratedReport.objects.get()

        generate_evaluation_result(evaluation)

        report.refresh_from_db()
        self.assertEqual(report.status, ReportStatus.INVALIDATED)
        evaluation.refresh_from_db()
        self.assertEqual(evaluation.status, EvaluationStatus.RESULTADO_GENERADO)

    def test_report_mutations_require_post(self):
        evaluation = self.complete_evaluation()
        self.assertEqual(
            self.client.get(reverse("reports:generate", args=(evaluation.pk,))).status_code,
            405,
        )
        self.generate_report(evaluation)
        report = GeneratedReport.objects.get()
        self.assertEqual(
            self.client.get(reverse("reports:new_version", args=(report.pk,))).status_code,
            405,
        )

    def test_empty_report_history_has_no_fake_rows(self):
        response = self.client.get(reverse("reports:index"))
        self.assertContains(response, "Sin reportes generados")
        self.assertNotContains(response, "LibreOffice")
