from io import StringIO
from decimal import Decimal
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse

from apps.accounts.models import UserProfile, UserRole
from apps.catalog.models import Dimension, Factor, Organization, Scope, Software, Subfactor
from apps.reports.models import GeneratedReport, ReportStatus

from .models import (
    EvaluationResult,
    EvaluationStatus,
    EvaluationStep,
    EvaluationSubfactor,
    FodaClassification,
    RecommendationCode,
    ResultStatus,
)
from .services import (
    RELATIVE_IMPORTANCE_MATRIX,
    calculate_mean_weight,
    calculate_relative_importance,
    calculate_subfactor_weight,
    classify_foda,
    create_evaluation_with_snapshots,
    determine_recommendation,
    generate_evaluation_result,
    save_factor_decisions,
    save_subfactor_levels,
)


class RelativeImportanceTests(SimpleTestCase):
    def test_complete_guios_matrix(self):
        for decision, row in enumerate(RELATIVE_IMPORTANCE_MATRIX, start=1):
            for suggested, expected in enumerate(row, start=1):
                with self.subTest(decision=decision, suggested=suggested):
                    self.assertEqual(
                        calculate_relative_importance(suggested, decision),
                        expected,
                    )

    def test_rejects_values_outside_scale(self):
        with self.assertRaises(ValidationError):
            calculate_relative_importance(5, 1)

    def test_documented_examples_for_suggested_important_use_existing_matrix(self):
        self.assertEqual(calculate_relative_importance(3, 1), 2)
        self.assertEqual(calculate_relative_importance(3, 2), 2)
        self.assertEqual(calculate_relative_importance(3, 3), 3)
        self.assertEqual(calculate_relative_importance(3, 4), 3)

    def test_guios_subfactor_weight_and_mean(self):
        self.assertIsNone(calculate_subfactor_weight(None))
        self.assertEqual(calculate_subfactor_weight(4), Decimal("4.00"))
        self.assertEqual(
            calculate_mean_weight([Decimal("3.00"), Decimal("4.00")]),
            Decimal("3.50"),
        )

    def test_foda_classification_uses_scope_and_threshold_three(self):
        self.assertEqual(classify_foda(3, Scope.INTERNO), FodaClassification.FORTALEZA)
        self.assertEqual(classify_foda(2.99, Scope.INTERNO), FodaClassification.DEBILIDAD)
        self.assertEqual(classify_foda(3, Scope.EXTERNO), FodaClassification.OPORTUNIDAD)
        self.assertEqual(classify_foda(2.99, Scope.EXTERNO), FodaClassification.AMENAZA)

    def test_recommendation_rules_generate_a_b_and_c(self):
        positive = SimpleNamespace(foda=FodaClassification.FORTALEZA, importancia_relativa=4)
        optional_negative = SimpleNamespace(foda=FodaClassification.DEBILIDAD, importancia_relativa=2)
        critical_negative = SimpleNamespace(foda=FodaClassification.AMENAZA, importancia_relativa=3)
        self.assertEqual(determine_recommendation([positive])[0], RecommendationCode.ADOPTAR)
        self.assertEqual(
            determine_recommendation([positive, optional_negative])[0],
            RecommendationCode.OBSERVACIONES,
        )
        self.assertEqual(
            determine_recommendation([positive, critical_negative])[0],
            RecommendationCode.NO_ADOPTAR,
        )


class EvaluationFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("load_guios_catalog", stdout=StringIO())
        cls.user = get_user_model().objects.create_user(
            username="evaluator",
            password="safe-test-password",
        )
        cls.other_user = get_user_model().objects.create_user(
            username="other-evaluator",
            password="safe-test-password",
        )
        cls.admin_user = get_user_model().objects.create_user(
            username="catalog-admin",
            password="safe-test-password",
        )
        UserProfile.objects.update_or_create(
            user=cls.admin_user,
            defaults={"role": UserRole.ADMINISTRADOR},
        )
        cls.organization = Organization.objects.create(
            nombre="Organización de prueba",
            ruc="1799999999001",
            sector="Educación",
            direccion="Quito",
            telefono="0999999999",
            correo_institucional="info@example.com",
        )
        cls.software = Software.objects.create(
            nombre="Sistema FLOSS",
            version="1.0",
            tipo="Aplicación web",
            proveedor="Comunidad",
            licencia="GPL-3.0",
        )

    def setUp(self):
        self.client.force_login(self.user)

    def create_evaluation(self):
        return create_evaluation_with_snapshots(
            organization=self.organization,
            software=self.software,
            responsible_user=self.user,
            observations="Evaluación de prueba",
        )

    @staticmethod
    def factor_decisions(evaluation, decision=1):
        return {
            f"factor_{factor.pk}": decision
            for factor in evaluation.evaluation_factors.all()
        }

    def prepare_completed_subfactors(self, *, level=4):
        evaluation = self.create_evaluation()
        save_factor_decisions(
            evaluation,
            self.factor_decisions(evaluation, decision=4),
            advance=True,
        )
        EvaluationSubfactor.objects.filter(
            evaluation_factor__evaluation=evaluation
        ).update(
            nivel_cumplimiento=level,
            ponderacion=Decimal(level),
            is_pending=False,
        )
        evaluation.status = EvaluationStatus.SUBFACTORES_COMPLETOS
        evaluation.current_step = EvaluationStep.RESULTADO
        evaluation.save(update_fields=("status", "current_step", "updated_at"))
        return evaluation

    def test_general_data_creates_evaluation_and_factor_snapshots(self):
        response = self.client.post(
            reverse("evaluations:create"),
            {
                "organization-nombre": "Institución nueva",
                "organization-ruc": "1798888888001",
                "organization-sector": "Servicios",
                "organization-direccion": "Guayaquil",
                "organization-telefono": "042000000",
                "organization-correo_institucional": "contacto@institucion.test",
                "software-nombre": "Solución nueva",
                "software-version": "2.0",
                "software-tipo": "ERP",
                "software-proveedor": "Comunidad FLOSS",
                "software-licencia": "AGPL-3.0",
                "software-descripcion": "Software evaluado.",
                "evaluation-observations": "Registro inicial.",
            },
        )
        evaluation = self.user.guios_evaluations.get(
            organization__ruc="1798888888001"
        )
        self.assertRedirects(
            response,
            reverse("evaluations:factors", args=(evaluation.pk,)),
        )
        self.assertEqual(evaluation.status, EvaluationStatus.DATOS_COMPLETOS)
        self.assertEqual(evaluation.current_step, EvaluationStep.FACTORES)
        self.assertEqual(evaluation.evaluation_factors.count(), 18)
        self.assertFalse(
            EvaluationSubfactor.objects.filter(
                evaluation_factor__evaluation=evaluation
            ).exists()
        )

    def test_general_data_creates_evaluation_with_only_essential_names(self):
        response = self.client.post(
            reverse("evaluations:create"),
            {
                "organization-nombre": "Organización mínima",
                "organization-ruc": "",
                "organization-sector": "",
                "organization-direccion": "",
                "organization-telefono": "",
                "organization-correo_institucional": "",
                "software-nombre": "Software mínimo",
                "software-version": "",
                "software-tipo": "",
                "software-proveedor": "",
                "software-licencia": "",
                "software-descripcion": "",
                "evaluation-observations": "",
            },
        )

        evaluation = self.user.guios_evaluations.get(
            organization__nombre="Organización mínima"
        )
        self.assertRedirects(
            response,
            reverse("evaluations:factors", args=(evaluation.pk,)),
        )
        self.assertIsNone(evaluation.organization.ruc)
        self.assertEqual(evaluation.evaluation_factors.count(), 18)

    def test_invalid_general_data_does_not_create_evaluation_or_snapshots(self):
        initial_evaluations = self.user.guios_evaluations.count()
        response = self.client.post(
            reverse("evaluations:create"),
            {
                "organization-nombre": " ",
                "organization-ruc": "RUC-inválido",
                "organization-sector": " ",
                "organization-direccion": " ",
                "organization-telefono": "teléfono",
                "organization-correo_institucional": "correo-inválido",
                "software-nombre": " ",
                "software-version": "versión desconocida",
                "software-tipo": " ",
                "software-proveedor": " ",
                "software-licencia": " ",
                "software-descripcion": "Corta",
                "evaluation-observations": "No debe guardarse.",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.user.guios_evaluations.count(), initial_evaluations)
        self.assertEqual(response.context["organization_form"].errors.keys() >= {
            "nombre", "ruc", "telefono", "correo_institucional"
        }, True)
        self.assertEqual(response.context["software_form"].errors.keys() >= {"nombre"}, True)
        self.assertContains(response, "RUC-inválido")
        self.assertContains(response, 'class="form-error"')

    def test_factor_snapshots_preserve_catalog_values(self):
        evaluation = self.create_evaluation()
        snapshot = evaluation.evaluation_factors.select_related("original_factor").first()
        self.assertEqual(snapshot.factor_name_snapshot, snapshot.original_factor.nombre)
        self.assertEqual(snapshot.importancia_sugerida, snapshot.original_factor.importancia_sugerida)
        self.assertEqual(snapshot.alcance, snapshot.original_factor.alcance_predeterminado)

    def test_partial_factor_save_marks_relevant_and_not_relevant(self):
        evaluation = self.create_evaluation()
        suggested_two = evaluation.evaluation_factors.filter(importancia_sugerida=2).first()
        suggested_three = evaluation.evaluation_factors.filter(importancia_sugerida=3).first()

        save_factor_decisions(
            evaluation,
            {
                f"factor_{suggested_two.pk}": 1,
                f"factor_{suggested_three.pk}": 1,
            },
        )
        suggested_two.refresh_from_db()
        suggested_three.refresh_from_db()
        self.assertEqual(suggested_two.importancia_relativa, 1)
        self.assertFalse(suggested_two.is_relevant)
        self.assertEqual(suggested_three.importancia_relativa, 2)
        self.assertTrue(suggested_three.is_relevant)

    def test_factor_autosave_returns_real_recalculated_values(self):
        evaluation = self.create_evaluation()
        factor = evaluation.evaluation_factors.first()
        original_scope = factor.alcance
        response = self.client.post(
            reverse("evaluations:factor_autosave", args=(evaluation.pk, factor.pk)),
            {
                "evaluation_factor_id": factor.pk,
                "importancia_decisor": 3,
                "alcance": Scope.EXTERNO if original_scope == Scope.INTERNO else Scope.INTERNO,
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            HTTP_ACCEPT="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Content-Type"], "application/json")
        payload = response.json()
        self.assertTrue(payload["success"])
        self.assertEqual(payload["evaluated_count"], 1)
        self.assertEqual(payload["evaluation_factor_id"], factor.pk)
        factor.refresh_from_db()
        self.assertEqual(payload["importancia_relativa_value"], factor.importancia_relativa)
        self.assertEqual(payload["is_relevant"], factor.is_relevant)
        self.assertEqual(factor.alcance, original_scope)
        self.assertEqual(payload["alcance_label"], factor.get_alcance_display())
        self.assertIn("alcance_badge_class", payload)
        self.assertEqual(payload["progress_label"], "1 / 18 evaluados")
        self.assertFalse(payload["can_continue"])
        self.assertEqual(payload["estado_label"], "Relevante" if factor.is_relevant else "No relevante")

    def test_factor_autosave_updates_relevant_and_not_relevant_states(self):
        evaluation = self.create_evaluation()
        not_relevant = evaluation.evaluation_factors.filter(importancia_sugerida=2).first()
        relevant = evaluation.evaluation_factors.filter(importancia_sugerida=3).first()

        first_response = self.client.post(
            reverse("evaluations:factor_autosave", args=(evaluation.pk, not_relevant.pk)),
            {
                "evaluation_factor_id": not_relevant.pk,
                "importancia_decisor": 1,
            },
        ).json()
        second_response = self.client.post(
            reverse("evaluations:factor_autosave", args=(evaluation.pk, relevant.pk)),
            {
                "evaluation_factor_id": relevant.pk,
                "importancia_decisor": 1,
            },
        ).json()

        self.assertEqual(first_response["importancia_relativa_value"], 1)
        self.assertFalse(first_response["is_relevant"])
        self.assertEqual(first_response["estado_label"], "No relevante")
        self.assertEqual(first_response["estado_badge_class"], "status-inactive")
        self.assertGreater(second_response["importancia_relativa_value"], 1)
        self.assertTrue(second_response["is_relevant"])
        self.assertEqual(second_response["estado_label"], "Relevante")
        self.assertEqual(second_response["estado_badge_class"], "status-active")

    def test_factor_autosave_enables_continue_after_last_factor(self):
        evaluation = self.create_evaluation()
        factors = list(evaluation.evaluation_factors.order_by("orden"))
        save_factor_decisions(
            evaluation,
            {f"factor_{factor.pk}": 3 for factor in factors[:-1]},
        )
        last = factors[-1]

        payload = self.client.post(
            reverse("evaluations:factor_autosave", args=(evaluation.pk, last.pk)),
            {
                "evaluation_factor_id": last.pk,
                "importancia_decisor": 3,
            },
        ).json()

        self.assertEqual(payload["evaluated_count"], len(factors))
        self.assertEqual(payload["progress_label"], f"{len(factors)} / {len(factors)} evaluados")
        self.assertTrue(payload["can_continue"])

    def test_scope_remains_automatic_and_cannot_be_overridden_by_autosave(self):
        evaluation = self.create_evaluation()
        factor = evaluation.evaluation_factors.select_related("original_factor").first()
        original_scope = factor.original_factor.alcance_predeterminado
        attempted_scope = Scope.EXTERNO if original_scope == Scope.INTERNO else Scope.INTERNO

        response = self.client.post(
            reverse("evaluations:factor_autosave", args=(evaluation.pk, factor.pk)),
            {
                "evaluation_factor_id": factor.pk,
                "importancia_decisor": 3,
                "alcance": attempted_scope,
            },
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        factor.refresh_from_db()
        self.assertEqual(factor.alcance, original_scope)
        self.assertEqual(payload["alcance_label"], factor.get_alcance_display())
        self.assertIn("alcance_badge_class", payload)

    def test_factor_autosave_errors_are_always_json(self):
        evaluation = self.create_evaluation()
        factor = evaluation.evaluation_factors.first()
        url = reverse("evaluations:factor_autosave", args=(evaluation.pk, factor.pk))

        method_response = self.client.get(url)
        self.assertEqual(method_response.status_code, 405)
        self.assertEqual(method_response.headers["Content-Type"], "application/json")

        missing_response = self.client.post(
            reverse("evaluations:factor_autosave", args=(evaluation.pk, 999999)),
            {"importancia_decisor": 3},
        )
        self.assertEqual(missing_response.status_code, 404)
        self.assertEqual(missing_response.headers["Content-Type"], "application/json")

        self.client.force_login(self.other_user)
        forbidden_response = self.client.post(
            url,
            {"importancia_decisor": 3},
        )
        self.assertEqual(forbidden_response.status_code, 403)
        self.assertFalse(forbidden_response.json()["success"])
        self.assertEqual(forbidden_response.headers["Content-Type"], "application/json")

        self.client.force_login(self.admin_user)
        allowed_response = self.client.post(
            url,
            {
                "evaluation_factor_id": factor.pk,
                "importancia_decisor": 4,
            },
        )
        self.assertEqual(allowed_response.status_code, 200)
        self.assertTrue(allowed_response.json()["success"])

    def test_factor_autosave_accepts_csrf_header_and_rejects_missing_token_as_json(self):
        evaluation = self.create_evaluation()
        factor = evaluation.evaluation_factors.first()
        url = reverse("evaluations:factor_autosave", args=(evaluation.pk, factor.pk))
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        csrf_client.get(reverse("evaluations:factors", args=(evaluation.pk,)))
        token = csrf_client.cookies["csrftoken"].value

        success = csrf_client.post(
            url,
            {
                "evaluation_factor_id": factor.pk,
                "importancia_decisor": 4,
            },
            HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(success.status_code, 200)
        self.assertTrue(success.json()["success"])

        missing_token_client = Client(enforce_csrf_checks=True)
        missing_token_client.force_login(self.user)
        failure = missing_token_client.post(
            url,
            {"importancia_decisor": 3},
        )
        self.assertEqual(failure.status_code, 403)
        self.assertEqual(failure.headers["Content-Type"], "application/json")
        self.assertFalse(failure.json()["success"])

    def test_factor_screen_uses_compact_autosave_without_row_actions(self):
        evaluation = self.create_evaluation()
        response = self.client.get(reverse("evaluations:factors", args=(evaluation.pk,)))

        self.assertContains(response, "data-factor-autosave")
        self.assertContains(response, "data-scope-badge")
        self.assertContains(response, "scope-pill")
        self.assertNotContains(response, "scope-pill-dot")
        self.assertNotContains(response, "scope-helper")
        self.assertNotContains(response, ">Automático<")
        self.assertContains(response, "data-autosave-status")
        self.assertContains(response, "data-continue-button")
        self.assertNotContains(response, "data-factor-scope")
        self.assertNotContains(response, 'name="importancia_sugerida"')
        self.assertNotContains(response, ">Acciones<")
        self.assertNotContains(response, "table-save")
        self.assertNotContains(response, "segmented-importance")

    def test_cannot_advance_with_incomplete_factor_decisions(self):
        evaluation = self.create_evaluation()
        first = evaluation.evaluation_factors.first()
        with self.assertRaises(ValidationError):
            save_factor_decisions(
                evaluation,
                {f"factor_{first.pk}": 4},
                advance=True,
            )
        evaluation.refresh_from_db()
        self.assertEqual(evaluation.current_step, EvaluationStep.FACTORES)
        self.assertEqual(evaluation.evaluation_factors.exclude(importancia_decisor=None).count(), 0)

    def test_advance_creates_pending_subfactors_only_for_relevant_factors(self):
        evaluation = self.create_evaluation()
        decisions = self.factor_decisions(evaluation, decision=1)
        save_factor_decisions(evaluation, decisions, advance=True)
        evaluation.refresh_from_db()

        relevant = evaluation.evaluation_factors.filter(is_relevant=True)
        irrelevant = evaluation.evaluation_factors.filter(is_relevant=False)
        expected_count = Subfactor.objects.filter(
            factor__evaluation_snapshots__evaluation=evaluation,
            factor__evaluation_snapshots__is_relevant=True,
            is_active=True,
        ).count()
        snapshots = EvaluationSubfactor.objects.filter(
            evaluation_factor__evaluation=evaluation
        )
        self.assertEqual(evaluation.status, EvaluationStatus.FACTORES_COMPLETOS)
        self.assertEqual(evaluation.current_step, EvaluationStep.SUBFACTORES)
        self.assertTrue(relevant.exists())
        self.assertTrue(irrelevant.exists())
        self.assertEqual(snapshots.count(), expected_count)
        self.assertFalse(snapshots.filter(evaluation_factor__in=irrelevant).exists())
        self.assertFalse(snapshots.filter(is_pending=False).exists())
        self.assertFalse(snapshots.filter(nivel_cumplimiento__isnull=False).exists())

    def test_subfactor_route_is_blocked_until_factors_complete(self):
        evaluation = self.create_evaluation()
        response = self.client.get(
            reverse("evaluations:subfactors", args=(evaluation.pk,))
        )
        self.assertRedirects(
            response,
            reverse("evaluations:factors", args=(evaluation.pk,)),
        )

    def test_subfactor_autosave_persists_level_weight_state_and_progress(self):
        evaluation = self.create_evaluation()
        save_factor_decisions(
            evaluation,
            self.factor_decisions(evaluation, decision=4),
            advance=True,
        )
        factor = evaluation.evaluation_factors.filter(is_relevant=True).first()
        subfactor = factor.evaluation_subfactors.first()
        response = self.client.post(
            reverse("evaluations:subfactor_autosave", args=(evaluation.pk, subfactor.pk)),
            {
                "evaluation_subfactor_id": subfactor.pk,
                "nivel_cumplimiento": 3,
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            HTTP_ACCEPT="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Content-Type"], "application/json")
        payload = response.json()
        self.assertTrue(payload["success"])
        self.assertEqual(payload["nivel_cumplimiento_value"], 3)
        self.assertEqual(payload["nivel_cumplimiento_label"], "Cumple parcialmente")
        self.assertEqual(payload["ponderacion"], 3.0)
        self.assertEqual(payload["ponderacion_label"], "3.00")
        self.assertEqual(payload["ponderacion_percent"], 75)
        self.assertEqual(payload["estado_label"], "Evaluado")
        self.assertEqual(payload["factor_completed_count"], 1)
        self.assertEqual(payload["global_completed_count"], 1)
        self.assertFalse(payload["can_view_result"])

        subfactor.refresh_from_db()
        self.assertEqual(subfactor.nivel_cumplimiento, 3)
        self.assertEqual(subfactor.ponderacion, Decimal("3.00"))
        self.assertFalse(subfactor.is_pending)

        rendered = self.client.get(
            f"{reverse('evaluations:subfactors', args=(evaluation.pk,))}?factor={factor.pk}"
        )
        self.assertContains(
            rendered,
            f'name="subfactor_{subfactor.pk}" value="3" data-subfactor-autosave checked',
        )

    def test_subfactor_autosave_returns_json_for_validation_and_lookup_errors(self):
        evaluation = self.create_evaluation()
        save_factor_decisions(
            evaluation,
            self.factor_decisions(evaluation, decision=4),
            advance=True,
        )
        subfactor = EvaluationSubfactor.objects.filter(
            evaluation_factor__evaluation=evaluation
        ).first()
        url = reverse("evaluations:subfactor_autosave", args=(evaluation.pk, subfactor.pk))

        method_response = self.client.get(url)
        self.assertEqual(method_response.status_code, 405)
        self.assertEqual(method_response.headers["Content-Type"], "application/json")

        invalid_response = self.client.post(url, {"nivel_cumplimiento": 8})
        self.assertEqual(invalid_response.status_code, 400)
        self.assertEqual(invalid_response.headers["Content-Type"], "application/json")
        self.assertFalse(invalid_response.json()["success"])

        missing_response = self.client.post(
            reverse("evaluations:subfactor_autosave", args=(evaluation.pk, 999999)),
            {"nivel_cumplimiento": 3},
        )
        self.assertEqual(missing_response.status_code, 404)
        self.assertEqual(missing_response.headers["Content-Type"], "application/json")

    def test_subfactor_autosave_permissions_allow_owner_and_admin_only(self):
        evaluation = self.create_evaluation()
        save_factor_decisions(
            evaluation,
            self.factor_decisions(evaluation, decision=4),
            advance=True,
        )
        subfactor = EvaluationSubfactor.objects.filter(
            evaluation_factor__evaluation=evaluation
        ).first()
        url = reverse("evaluations:subfactor_autosave", args=(evaluation.pk, subfactor.pk))

        self.client.force_login(self.other_user)
        forbidden = self.client.post(url, {"nivel_cumplimiento": 2})
        self.assertEqual(forbidden.status_code, 403)
        self.assertEqual(forbidden.headers["Content-Type"], "application/json")

        self.client.force_login(self.admin_user)
        allowed = self.client.post(url, {"nivel_cumplimiento": 2})
        self.assertEqual(allowed.status_code, 200)
        self.assertTrue(allowed.json()["success"])

    def test_subfactor_autosave_accepts_csrf_header_and_rejects_missing_token_as_json(self):
        evaluation = self.create_evaluation()
        save_factor_decisions(
            evaluation,
            self.factor_decisions(evaluation, decision=4),
            advance=True,
        )
        subfactor = EvaluationSubfactor.objects.filter(
            evaluation_factor__evaluation=evaluation
        ).first()
        url = reverse("evaluations:subfactor_autosave", args=(evaluation.pk, subfactor.pk))
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        csrf_client.get(reverse("evaluations:subfactors", args=(evaluation.pk,)))
        token = csrf_client.cookies["csrftoken"].value

        success = csrf_client.post(
            url,
            {"evaluation_subfactor_id": subfactor.pk, "nivel_cumplimiento": 4},
            HTTP_X_CSRFTOKEN=token,
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(success.status_code, 200)
        self.assertTrue(success.json()["success"])

        missing_token_client = Client(enforce_csrf_checks=True)
        missing_token_client.force_login(self.user)
        failure = missing_token_client.post(url, {"nivel_cumplimiento": 3})
        self.assertEqual(failure.status_code, 403)
        self.assertEqual(failure.headers["Content-Type"], "application/json")
        self.assertFalse(failure.json()["success"])

    def test_last_subfactor_autosave_completes_global_progress_and_enables_result(self):
        evaluation = self.create_evaluation()
        save_factor_decisions(
            evaluation,
            self.factor_decisions(evaluation, decision=4),
            advance=True,
        )
        subfactors = list(
            EvaluationSubfactor.objects.filter(
                evaluation_factor__evaluation=evaluation
            ).select_related("evaluation_factor")
        )
        last = subfactors[-1]
        for factor in evaluation.evaluation_factors.filter(is_relevant=True):
            data = {
                f"subfactor_{subfactor.pk}": 4
                for subfactor in factor.evaluation_subfactors.exclude(pk=last.pk)
            }
            if data:
                save_subfactor_levels(evaluation, factor, data)

        response = self.client.post(
            reverse("evaluations:subfactor_autosave", args=(evaluation.pk, last.pk)),
            {"evaluation_subfactor_id": last.pk, "nivel_cumplimiento": 4},
        )
        payload = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["global_completed_count"], payload["global_total_count"])
        self.assertEqual(payload["global_progress_percent"], 100)
        self.assertEqual(payload["factor_progress_percent"], 100)
        self.assertTrue(payload["can_view_result"])
        evaluation.refresh_from_db()
        self.assertEqual(evaluation.status, EvaluationStatus.SUBFACTORES_COMPLETOS)

    def test_subfactor_autosave_invalidates_existing_result_and_report(self):
        evaluation = self.prepare_completed_subfactors(level=4)
        result = generate_evaluation_result(evaluation)
        report = GeneratedReport.objects.create(
            evaluation=evaluation,
            generated_by=self.user,
            result_calculated_at=result.calculated_at,
            version=1,
            file_name="reporte-v1.pdf",
        )
        subfactor = EvaluationSubfactor.objects.filter(
            evaluation_factor__evaluation=evaluation
        ).first()

        response = self.client.post(
            reverse("evaluations:subfactor_autosave", args=(evaluation.pk, subfactor.pk)),
            {"nivel_cumplimiento": 3},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["downstream_invalidated"])
        result.refresh_from_db()
        report.refresh_from_db()
        self.assertEqual(result.status, ResultStatus.INVALIDADO)
        self.assertEqual(report.status, ReportStatus.INVALIDATED)

    def test_subfactor_screen_uses_autosave_without_manual_save_button(self):
        evaluation = self.create_evaluation()
        save_factor_decisions(
            evaluation,
            self.factor_decisions(evaluation, decision=4),
            advance=True,
        )
        response = self.client.get(reverse("evaluations:subfactors", args=(evaluation.pk,)))
        self.assertContains(response, "data-subfactor-autosave-form")
        self.assertContains(response, "data-subfactor-autosave")
        self.assertContains(response, "Los cambios se guardan automáticamente")
        self.assertNotContains(response, ">Guardar cambios<")

    def test_result_route_is_blocked_while_subfactors_are_pending(self):
        evaluation = self.create_evaluation()
        save_factor_decisions(
            evaluation,
            self.factor_decisions(evaluation, decision=1),
            advance=True,
        )
        response = self.client.get(reverse("evaluations:result", args=(evaluation.pk,)))
        self.assertRedirects(
            response,
            reverse("evaluations:subfactors", args=(evaluation.pk,)),
        )

    def test_completing_all_subfactors_calculates_weights_and_unlocks_result(self):
        evaluation = self.create_evaluation()
        save_factor_decisions(
            evaluation,
            self.factor_decisions(evaluation, decision=1),
            advance=True,
        )
        for factor in evaluation.evaluation_factors.filter(is_relevant=True):
            data = {
                f"subfactor_{subfactor.pk}": 3
                for subfactor in factor.evaluation_subfactors.all()
            }
            save_subfactor_levels(evaluation, factor, data)

        evaluation.refresh_from_db()
        snapshots = EvaluationSubfactor.objects.filter(
            evaluation_factor__evaluation=evaluation
        )
        self.assertEqual(evaluation.status, EvaluationStatus.SUBFACTORES_COMPLETOS)
        self.assertEqual(evaluation.current_step, EvaluationStep.RESULTADO)
        self.assertFalse(snapshots.filter(is_pending=True).exists())
        self.assertFalse(snapshots.filter(ponderacion__isnull=True).exists())
        self.assertFalse(
            evaluation.evaluation_factors.filter(
                is_relevant=True,
                ponderacion_media__isnull=True,
            ).exists()
        )
        self.assertEqual(
            self.client.get(reverse("evaluations:result", args=(evaluation.pk,))).status_code,
            200,
        )

    def test_result_cannot_be_generated_with_pending_subfactors(self):
        evaluation = self.create_evaluation()
        save_factor_decisions(
            evaluation,
            self.factor_decisions(evaluation, decision=4),
            advance=True,
        )
        with self.assertRaises(ValidationError):
            generate_evaluation_result(evaluation)
        self.assertFalse(EvaluationResult.objects.filter(evaluation=evaluation).exists())

    def test_generates_recommendation_a_and_real_foda_totals(self):
        evaluation = self.prepare_completed_subfactors(level=4)
        result = generate_evaluation_result(evaluation)
        evaluation.refresh_from_db()
        self.assertEqual(result.recommendation_code, RecommendationCode.ADOPTAR)
        self.assertEqual(result.total_debilidades, 0)
        self.assertEqual(result.total_amenazas, 0)
        self.assertEqual(
            result.total_fortalezas + result.total_oportunidades,
            evaluation.evaluation_factors.filter(is_relevant=True).count(),
        )
        self.assertEqual(result.puntaje_global, Decimal("4.00"))
        self.assertEqual(evaluation.status, EvaluationStatus.RESULTADO_GENERADO)
        self.assertIsNotNone(evaluation.completed_at)

    def test_generates_recommendation_b_for_optional_negative(self):
        evaluation = self.prepare_completed_subfactors(level=4)
        negative = evaluation.evaluation_factors.filter(is_relevant=True).first()
        negative.importancia_relativa = 2
        negative.save(update_fields=("importancia_relativa", "updated_at"))
        negative.evaluation_subfactors.update(
            nivel_cumplimiento=1,
            ponderacion=Decimal("1.00"),
            is_pending=False,
        )
        result = generate_evaluation_result(evaluation)
        self.assertEqual(result.recommendation_code, RecommendationCode.OBSERVACIONES)

    def test_generates_recommendation_c_for_critical_negative(self):
        evaluation = self.prepare_completed_subfactors(level=4)
        negative = evaluation.evaluation_factors.filter(is_relevant=True).first()
        negative.importancia_relativa = 3
        negative.save(update_fields=("importancia_relativa", "updated_at"))
        negative.evaluation_subfactors.update(
            nivel_cumplimiento=1,
            ponderacion=Decimal("1.00"),
            is_pending=False,
        )
        result = generate_evaluation_result(evaluation)
        self.assertEqual(result.recommendation_code, RecommendationCode.NO_ADOPTAR)

    def test_editing_subfactor_invalidates_generated_result(self):
        evaluation = self.prepare_completed_subfactors(level=4)
        generate_evaluation_result(evaluation)
        factor = evaluation.evaluation_factors.filter(is_relevant=True).first()
        data = {
            f"subfactor_{subfactor.pk}": 3
            for subfactor in factor.evaluation_subfactors.all()
        }
        save_subfactor_levels(evaluation, factor, data)
        evaluation.result.refresh_from_db()
        evaluation.refresh_from_db()
        self.assertEqual(evaluation.result.status, ResultStatus.INVALIDADO)
        self.assertEqual(evaluation.status, EvaluationStatus.SUBFACTORES_COMPLETOS)
        self.assertIsNone(evaluation.completed_at)

    def test_editing_factor_importance_invalidates_downstream_result(self):
        evaluation = self.prepare_completed_subfactors(level=4)
        generate_evaluation_result(evaluation)
        factor = evaluation.evaluation_factors.first()
        save_factor_decisions(
            evaluation,
            {f"factor_{factor.pk}": 2},
            advance=False,
        )
        evaluation.result.refresh_from_db()
        evaluation.refresh_from_db()
        self.assertEqual(evaluation.result.status, ResultStatus.INVALIDADO)
        self.assertEqual(evaluation.status, EvaluationStatus.DATOS_COMPLETOS)
        self.assertEqual(evaluation.evaluation_factors.first().evaluation_subfactors.count(), 0)
        self.assertIsNone(evaluation.completed_at)

    def test_result_page_is_real_and_respects_permissions(self):
        evaluation = self.prepare_completed_subfactors(level=4)
        generate_evaluation_result(evaluation)
        url = reverse("evaluations:result", args=(evaluation.pk,))
        response = self.client.get(url)
        self.assertContains(response, "Recomendación final")
        self.assertNotContains(response, "datos demostrativos")

        self.client.force_login(self.other_user)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.admin_user)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_dashboard_counts_generated_result_as_completed(self):
        evaluation = self.prepare_completed_subfactors(level=4)
        generate_evaluation_result(evaluation)
        response = self.client.get(reverse("dashboard"))
        metrics = {item["label"]: item["value"] for item in response.context["metrics"]}
        self.assertEqual(metrics["Evaluaciones en proceso"], 0)
        self.assertEqual(metrics["Evaluaciones completadas"], 1)
        self.assertContains(response, "Último resultado final")

    def test_only_owner_or_administrator_can_access_evaluation(self):
        evaluation = self.create_evaluation()
        factor_url = reverse("evaluations:factors", args=(evaluation.pk,))

        self.client.force_login(self.other_user)
        self.assertEqual(self.client.get(factor_url).status_code, 404)

        self.client.force_login(self.admin_user)
        self.assertEqual(self.client.get(factor_url).status_code, 200)

    def test_dashboard_uses_real_catalog_and_pending_evaluation_counts(self):
        self.create_evaluation()
        response = self.client.get(reverse("dashboard"))
        metrics = {item["label"]: item["value"] for item in response.context["metrics"]}
        self.assertEqual(metrics["Total factores activos"], 18)
        self.assertEqual(metrics["Subfactores activos"], 61)
        self.assertEqual(metrics["Dimensiones activas"], 3)
        self.assertEqual(metrics["Evaluaciones en proceso"], 1)
        self.assertEqual(metrics["Evaluaciones completadas"], 0)

    def test_continue_redirects_to_current_server_step(self):
        evaluation = self.create_evaluation()
        response = self.client.get(reverse("evaluations:continue"))
        self.assertRedirects(
            response,
            reverse("evaluations:factors", args=(evaluation.pk,)),
        )

    def test_catalog_has_expected_reference_counts(self):
        self.assertEqual(Dimension.objects.filter(is_active=True).count(), 3)
        self.assertEqual(Factor.objects.filter(is_active=True).count(), 18)
        self.assertEqual(Subfactor.objects.filter(is_active=True).count(), 61)
