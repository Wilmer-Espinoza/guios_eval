from decimal import Decimal
from io import BytesIO, StringIO
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from google.genai import errors
from pypdf import PdfReader

from apps.catalog.models import Organization, Software
from apps.evaluations.models import EvaluationStatus, EvaluationStep, EvaluationSubfactor
from apps.evaluations.services import (
    create_evaluation_with_snapshots,
    generate_evaluation_result,
    save_factor_decisions,
)
from apps.literature.models import FactorEvidence, FactorKeyword, LiteratureSource
from apps.reports.services import create_report, render_report_pdf

from .models import AIAnalysis, AnalysisStatus, AnalysisType
from .services import (
    generate_importance_justification,
    generate_result_explanation,
    generate_section_help,
)
from .services.gemini_client import (
    GeminiClientError,
    GeminiModelNotFound,
    GeminiNotConfigured,
    generate_text,
    list_generate_content_models,
    normalize_model_name,
)


class GeminiClientTests(SimpleTestCase):
    @override_settings(GEMINI_API_KEY="", GEMINI_MODEL="gemini-2.5-flash", GEMINI_TIMEOUT=20)
    def test_client_is_optional_without_api_key(self):
        with self.assertRaisesMessage(GeminiNotConfigured, "Asistente IA no configurado"):
            generate_text("Explica GUIOS")

    @override_settings(GEMINI_API_KEY="test-key", GEMINI_MODEL="gemini-2.5-flash", GEMINI_TIMEOUT=7)
    @patch("apps.ai_assistant.services.gemini_client._build_client")
    def test_client_returns_clean_text_using_official_sdk(self, build_client):
        sdk_client = build_client.return_value.__enter__.return_value
        sdk_client.models.generate_content.return_value = Mock(text="  Respuesta segura.  ")

        self.assertEqual(generate_text("Consulta"), "Respuesta segura.")
        call = sdk_client.models.generate_content.call_args
        self.assertEqual(call.kwargs["model"], "gemini-2.5-flash")
        self.assertEqual(call.kwargs["contents"], "Consulta")

    @override_settings(GEMINI_API_KEY="test-key", GEMINI_MODEL="gemini-2.5-flash", GEMINI_TIMEOUT=1)
    @patch("apps.ai_assistant.services.gemini_client._build_client")
    def test_client_handles_timeout_with_safe_message(self, build_client):
        sdk_client = build_client.return_value.__enter__.return_value
        sdk_client.models.generate_content.side_effect = httpx.TimeoutException(
            "detail containing transport data"
        )
        with self.assertRaisesMessage(GeminiClientError, "tardó demasiado"):
            generate_text("Consulta")

    @override_settings(GEMINI_API_KEY="test-key", GEMINI_MODEL="models/gemini-2.5-flash")
    @patch("apps.ai_assistant.services.gemini_client._build_client")
    def test_client_normalizes_model_prefix_and_explains_404(self, build_client):
        sdk_client = build_client.return_value.__enter__.return_value
        sdk_client.models.generate_content.side_effect = errors.ClientError(
            404,
            {"message": "model missing", "status": "NOT_FOUND"},
        )
        with self.assertRaisesMessage(GeminiModelNotFound, "Revise GEMINI_MODEL"):
            generate_text("Consulta")
        self.assertEqual(normalize_model_name("models/models/gemini-flash-latest"), "gemini-flash-latest")

    @override_settings(GEMINI_API_KEY="test-key")
    @patch("apps.ai_assistant.services.gemini_client._build_client")
    def test_lists_only_models_supporting_generate_content(self, build_client):
        sdk_client = build_client.return_value.__enter__.return_value
        sdk_client.models.list.return_value = [
            SimpleNamespace(name="models/gemini-flash-latest", display_name="Flash", supported_actions=["generateContent"]),
            SimpleNamespace(name="models/text-embedding", display_name="Embedding", supported_actions=["embedContent"]),
        ]
        self.assertEqual(
            list_generate_content_models(),
            [{"name": "models/gemini-flash-latest", "display_name": "Flash"}],
        )

    @override_settings(GEMINI_API_KEY="test-key", GEMINI_MODEL="gemini-flash-latest")
    @patch(
        "apps.ai_assistant.management.commands.test_gemini_api.generate_text",
        return_value="OK",
    )
    def test_diagnostic_command_reports_success(self, mocked_generate):
        output = StringIO()
        call_command("test_gemini_api", stdout=output)
        self.assertIn("Prueba generate content: correcta", output.getvalue())
        self.assertIn("Respuesta: OK", output.getvalue())
        mocked_generate.assert_called_once_with("Responde únicamente OK.")

    @override_settings(GEMINI_API_KEY="test-key", GEMINI_MODEL="bad-model")
    @patch(
        "apps.ai_assistant.management.commands.test_gemini_api.generate_text",
        side_effect=GeminiModelNotFound("modelo no encontrado"),
    )
    def test_diagnostic_command_explains_404(self, mocked_generate):
        output = StringIO()
        call_command("test_gemini_api", stdout=output)
        self.assertIn("error 404", output.getvalue())
        self.assertIn("list_gemini_models", output.getvalue())

    @override_settings(GEMINI_API_KEY="test-key", GEMINI_MODEL="bad-model")
    @patch(
        "apps.ai_assistant.management.commands.list_gemini_models.list_generate_content_models",
        return_value=[{"name": "models/gemini-flash-latest", "display_name": "Flash"}],
    )
    def test_list_models_command_shows_compatible_models(self, mocked_list):
        output = StringIO()
        call_command("list_gemini_models", stdout=output)
        self.assertIn("models/gemini-flash-latest", output.getvalue())
        mocked_list.assert_called_once()


@override_settings(
    GEMINI_API_KEY="test-key",
    GEMINI_MODEL="gemini-2.5-flash",
    GEMINI_TIMEOUT=20,
)
class AIAssistantFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("load_guios_catalog", stdout=StringIO())
        call_command("seed_factor_keywords", stdout=StringIO())
        cls.user = get_user_model().objects.create_user(
            username="ai-owner", password="test-password"
        )
        cls.other = get_user_model().objects.create_user(
            username="ai-other", password="test-password"
        )
        cls.organization = Organization.objects.create(
            nombre="Organización IA",
            ruc="1794444444001",
            sector="Educación",
        )
        cls.software = Software.objects.create(
            nombre="Solución FLOSS IA",
            version="1.0",
            licencia="GPL",
        )

    def setUp(self):
        self.client.force_login(self.user)

    def create_evaluation(self):
        return create_evaluation_with_snapshots(
            organization=self.organization,
            software=self.software,
            responsible_user=self.user,
        )

    def complete_evaluation(self):
        evaluation = self.create_evaluation()
        save_factor_decisions(
            evaluation,
            {f"factor_{factor.pk}": 4 for factor in evaluation.evaluation_factors.all()},
            advance=True,
        )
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

    @patch("apps.ai_assistant.services.analysis.generate_text", return_value="Explicación y plan verificables.")
    def test_generates_and_stores_result_explanation(self, mocked_generate):
        evaluation = self.complete_evaluation()
        response = self.client.post(
            reverse("ai_assistant:result_explanation", args=(evaluation.pk,))
        )
        self.assertRedirects(
            response, reverse("evaluations:result", args=(evaluation.pk,))
        )
        analysis = AIAnalysis.objects.get(
            evaluation=evaluation,
            analysis_type=AnalysisType.RESULT_EXPLANATION,
        )
        self.assertEqual(analysis.status, AnalysisStatus.GENERATED)
        self.assertEqual(analysis.content, "Explicación y plan verificables.")
        prompt = mocked_generate.call_args.args[0]
        self.assertIn(evaluation.result.recommendation_code, prompt)
        self.assertIn("FODA", prompt)

    @patch("apps.ai_assistant.services.analysis.generate_text", return_value="Ayuda breve de factores.")
    def test_generates_section_help_on_explicit_post(self, mocked_generate):
        evaluation = self.create_evaluation()
        response = self.client.post(
            reverse("ai_assistant:section_help", args=("factors",)),
            {"evaluation_id": evaluation.pk},
        )
        self.assertRedirects(
            response, reverse("evaluations:factors", args=(evaluation.pk,))
        )
        analysis = AIAnalysis.objects.get(analysis_type=AnalysisType.SECTION_HELP)
        self.assertEqual(analysis.evaluation, evaluation)
        self.assertEqual(analysis.prompt_version, "help-factors-v2")
        mocked_generate.assert_called_once()

    @patch(
        "apps.ai_assistant.services.analysis.generate_text",
        side_effect=("Guía general", "Guía de factores", "Guía de subfactores", "Guía de resultado"),
    )
    def test_section_help_prompts_are_practical_contextual_and_safe(self, mocked_generate):
        self.organization.correo_institucional = "privado@organizacion.example"
        self.organization.telefono = "+593 999-000-111"
        self.organization.save(update_fields=("correo_institucional", "telefono", "updated_at"))
        evaluation = self.complete_evaluation()
        selected_factor = evaluation.evaluation_factors.filter(is_relevant=True).first()
        factor_values_before = list(
            evaluation.evaluation_factors.values_list(
                "pk", "importancia_decisor", "importancia_relativa", "is_relevant"
            )
        )
        subfactor_values_before = list(
            EvaluationSubfactor.objects.filter(
                evaluation_factor__evaluation=evaluation
            ).values_list("pk", "nivel_cumplimiento", "ponderacion", "is_pending")
        )

        generate_section_help("general_data", self.user, evaluation=evaluation)
        generate_section_help("factors", self.user, evaluation=evaluation)
        generate_section_help(
            "subfactors",
            self.user,
            evaluation=evaluation,
            selected_factor_id=selected_factor.pk,
        )
        generate_section_help("result", self.user, evaluation=evaluation)

        prompts = [call.args[0] for call in mocked_generate.call_args_list]
        for prompt in prompts:
            self.assertIn("Qué debe hacer aquí", prompt)
            self.assertIn("Cómo decidir", prompt)
            self.assertIn("Ejemplo rápido", prompt)
            self.assertIn(evaluation.organization.nombre, prompt)
            self.assertIn(evaluation.software.nombre, prompt)
            self.assertNotIn(evaluation.organization.ruc, prompt)
            self.assertNotIn(evaluation.organization.correo_institucional, prompt)
            self.assertNotIn(evaluation.organization.telefono, prompt)

        self.assertIn("versión, tipo, licencia, proveedor", prompts[0])
        self.assertIn("Irrelevante si no afecta la adopción", prompts[1])
        self.assertIn("factores_pendientes", prompts[1])
        self.assertIn("No se conoce cuando falta información", prompts[2])
        self.assertIn(selected_factor.factor_name_snapshot, prompts[2])
        self.assertIn("Cumple parcialmente", prompts[2])
        self.assertIn(evaluation.result.recommendation_code, prompts[3])
        self.assertIn("resumen_FODA", prompts[3])

        self.assertEqual(
            factor_values_before,
            list(
                evaluation.evaluation_factors.values_list(
                    "pk", "importancia_decisor", "importancia_relativa", "is_relevant"
                )
            ),
        )
        self.assertEqual(
            subfactor_values_before,
            list(
                EvaluationSubfactor.objects.filter(
                    evaluation_factor__evaluation=evaluation
                ).values_list("pk", "nivel_cumplimiento", "ponderacion", "is_pending")
            ),
        )

    @patch(
        "apps.ai_assistant.services.analysis.generate_text",
        side_effect=("Primera guía", "Guía actualizada"),
    )
    def test_regenerating_section_help_reuses_the_latest_record(self, mocked_generate):
        evaluation = self.create_evaluation()
        generate_section_help("factors", self.user, evaluation=evaluation)
        generate_section_help("factors", self.user, evaluation=evaluation)

        help_records = AIAnalysis.objects.filter(
            evaluation=evaluation,
            analysis_type=AnalysisType.SECTION_HELP,
            prompt_version="help-factors-v2",
            status=AnalysisStatus.GENERATED,
        )
        self.assertEqual(help_records.count(), 1)
        self.assertEqual(help_records.get().content, "Guía actualizada")
        self.assertEqual(mocked_generate.call_count, 2)
        response = self.client.get(reverse("evaluations:factors", args=(evaluation.pk,)))
        self.assertContains(response, "Regenerar ayuda")
        self.assertContains(response, "Esta ayuda no modifica los valores")
        self.assertContains(response, 'data-ai-panel')
        self.assertContains(response, 'data-label-open="Ver ayuda"')
        self.assertContains(response, 'data-label-close="Ocultar"')

    @patch("apps.ai_assistant.services.analysis.generate_text")
    def test_existing_factor_justification_uses_a_full_width_collapsible_row_without_calling_ai(
        self, mocked_generate
    ):
        evaluation = self.create_evaluation()
        evaluation_factor = evaluation.evaluation_factors.first()
        AIAnalysis.objects.create(
            evaluation=evaluation,
            evaluation_factor=evaluation_factor,
            generated_by=self.user,
            analysis_type=AnalysisType.SUGGESTED_IMPORTANCE_JUSTIFICATION,
            status=AnalysisStatus.GENERATED,
            prompt_version="importance-v1",
            model_used="gemini-3.1-flash-lite",
            content="Justificación amplia y verificable del factor.",
        )

        response = self.client.get(reverse("evaluations:factors", args=(evaluation.pk,)))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-ai-expansion-row')
        self.assertContains(response, 'colspan="7"')
        self.assertContains(response, "Justificación de la importancia sugerida")
        self.assertContains(response, "Ver justificación")
        self.assertContains(response, "Ocultar justificación")
        self.assertContains(response, "Regenerar justificación")
        self.assertNotContains(response, "<details")
        mocked_generate.assert_not_called()

    @patch("apps.ai_assistant.services.analysis.generate_text", return_value="Justificación bibliográfica.")
    def test_justification_uses_expert_literature_keywords_and_evidence(self, mocked_generate):
        evaluation = self.create_evaluation()
        evaluation_factor = evaluation.evaluation_factors.select_related(
            "original_factor__dimension"
        ).first()
        source, _ = LiteratureSource.objects.get_or_create(
            codigo="OPENALEX",
            defaults={"nombre": "OpenAlex"},
        )
        FactorEvidence.objects.create(
            factor=evaluation_factor.original_factor,
            source=source,
            query="floss adoption",
            total_results=25,
            citation_count=140,
            metadata_resumen={"works": ["Estudio resumido"]},
        )
        evaluation_factor.importance_source_snapshot = "OPENALEX"
        evaluation_factor.literature_evidence_snapshot = {
            "has_evidence": True,
            "sources": [{
                "code": "OPENALEX",
                "name": "OpenAlex",
                "query": "floss adoption",
                "total_results": 25,
                "citation_count": 140,
                "year_min": 2020,
                "year_max": 2026,
                "sample": [{"title": "Estudio resumido"}],
            }],
        }
        evaluation_factor.openalex_results_snapshot = 25
        evaluation_factor.scopus_results_snapshot = 0
        evaluation_factor.literature_citations_snapshot = 140
        evaluation_factor.save(
            update_fields=(
                "importance_source_snapshot",
                "literature_evidence_snapshot",
                "openalex_results_snapshot",
                "scopus_results_snapshot",
                "literature_citations_snapshot",
            )
        )
        suggested_before = evaluation_factor.importancia_sugerida
        response = self.client.post(
            reverse(
                "ai_assistant:importance_justification",
                args=(evaluation.pk, evaluation_factor.pk),
            )
        )
        self.assertEqual(response.status_code, 302)
        analysis = AIAnalysis.objects.get(
            analysis_type=AnalysisType.SUGGESTED_IMPORTANCE_JUSTIFICATION
        )
        self.assertEqual(analysis.evaluation_factor, evaluation_factor)
        prompt = mocked_generate.call_args.args[0]
        self.assertIn("Importancia de experto", prompt)
        self.assertIn("Importancia de literatura", prompt)
        self.assertIn("OpenAlex", prompt)
        self.assertIn("140 citas", prompt)
        self.assertIn("Resultados OpenAlex guardados: 25", prompt)
        self.assertIn("Estudio resumido", prompt)
        self.assertIn("Fuente guardada", prompt)
        self.assertNotIn("No existe evidencia bibliográfica guardada", prompt)
        evaluation_factor.refresh_from_db()
        self.assertEqual(evaluation_factor.importancia_sugerida, suggested_before)
        self.assertTrue(FactorKeyword.objects.filter(factor=evaluation_factor.original_factor).exists())
        page = self.client.get(reverse("evaluations:factors", args=(evaluation.pk,)))
        self.assertNotContains(page, "No se encontró evidencia bibliográfica calculada")

    @patch("apps.ai_assistant.services.analysis.generate_text", return_value="Justificación contextual.")
    def test_justification_uses_contextual_software_evidence_without_recalculating(self, mocked_generate):
        evaluation = self.create_evaluation()
        evaluation.software.nombre = "Moodle"
        evaluation.software.tipo = "Educación virtual"
        evaluation.software.save(update_fields=("nombre", "tipo", "updated_at"))
        evaluation_factor = evaluation.evaluation_factors.first()
        original_suggested = evaluation_factor.importancia_sugerida
        evaluation_factor.contextual_evidence_snapshot = {
            "has_evidence": True,
            "scope": "EVALUATION_CONTEXT",
            "source_summary": "OpenAlex",
            "openalex_results": 8,
            "scopus_results": 0,
            "citation_count": 16,
            "sources": [{
                "code": "OPENALEX",
                "name": "OpenAlex",
                "query": "Moodle adoption usability",
                "total_results": 8,
                "citation_count": 16,
                "sample": [{"title": "Moodle usability", "year": 2025, "citations": 4}],
            }],
        }
        evaluation_factor.save(update_fields=("contextual_evidence_snapshot",))
        response = self.client.post(
            reverse(
                "ai_assistant:importance_justification",
                args=(evaluation.pk, evaluation_factor.pk),
            )
        )
        self.assertEqual(response.status_code, 302)
        prompt = mocked_generate.call_args.args[0]
        self.assertIn("Software evaluado: Moodle", prompt)
        self.assertIn("Moodle usability", prompt)
        self.assertIn("complementa su interpretación", prompt)
        self.assertNotIn("Advierte que este snapshot no contiene evidencia", prompt)
        evaluation_factor.refresh_from_db()
        self.assertEqual(evaluation_factor.importancia_sugerida, original_suggested)

    @patch("apps.ai_assistant.services.analysis.generate_text")
    def test_get_pages_never_call_gemini_automatically(self, mocked_generate):
        evaluation = self.complete_evaluation()
        urls = (
            reverse("evaluations:general_data", args=(evaluation.pk,)),
            reverse("evaluations:factors", args=(evaluation.pk,)),
            reverse("evaluations:subfactors", args=(evaluation.pk,)),
            reverse("evaluations:result", args=(evaluation.pk,)),
        )
        for url in urls:
            with self.subTest(url=url):
                self.client.get(url)
        mocked_generate.assert_not_called()

    @patch(
        "apps.ai_assistant.services.analysis.generate_text",
        side_effect=GeminiClientError("No fue posible comunicarse con el asistente IA."),
    )
    def test_gemini_failure_is_recorded_without_breaking_result_page(self, mocked_generate):
        evaluation = self.complete_evaluation()
        response = self.client.post(
            reverse("ai_assistant:result_explanation", args=(evaluation.pk,))
        )
        self.assertRedirects(
            response, reverse("evaluations:result", args=(evaluation.pk,))
        )
        failure = AIAnalysis.objects.get(status=AnalysisStatus.FAILED)
        self.assertEqual(failure.error_message, "No fue posible comunicarse con el asistente IA.")
        self.assertEqual(
            self.client.get(reverse("evaluations:result", args=(evaluation.pk,))).status_code,
            200,
        )

    def test_other_user_cannot_generate_analysis_for_foreign_evaluation(self):
        evaluation = self.complete_evaluation()
        self.client.force_login(self.other)
        response = self.client.post(
            reverse("ai_assistant:result_explanation", args=(evaluation.pk,))
        )
        self.assertEqual(response.status_code, 404)
        self.assertFalse(AIAnalysis.objects.exists())

    @override_settings(GEMINI_MODEL="gemini-3.1-flash-lite")
    @patch("apps.ai_assistant.services.gemini_client._build_client")
    def test_all_web_actions_use_the_same_configured_model_and_client(self, build_client):
        evaluation = self.complete_evaluation()
        evaluation_factor = evaluation.evaluation_factors.filter(is_relevant=True).first()
        sdk_client = build_client.return_value.__enter__.return_value
        sdk_client.models.generate_content.return_value = Mock(text="Respuesta desde la SDK común.")

        with self.assertLogs("apps.ai_assistant.services.analysis", level="INFO") as logs:
            responses = (
                self.client.post(
                    reverse("ai_assistant:section_help", args=("result",)),
                    {"evaluation_id": evaluation.pk},
                ),
                self.client.post(
                    reverse(
                        "ai_assistant:importance_justification",
                        args=(evaluation.pk, evaluation_factor.pk),
                    )
                ),
                self.client.post(
                    reverse("ai_assistant:result_explanation", args=(evaluation.pk,))
                ),
            )

        self.assertTrue(all(response.status_code == 302 for response in responses))
        self.assertEqual(sdk_client.models.generate_content.call_count, 3)
        self.assertTrue(
            all(
                call.kwargs["model"] == "gemini-3.1-flash-lite"
                for call in sdk_client.models.generate_content.call_args_list
            )
        )
        self.assertEqual(
            set(AIAnalysis.objects.values_list("analysis_type", flat=True)),
            {
                AnalysisType.SECTION_HELP,
                AnalysisType.SUGGESTED_IMPORTANCE_JUSTIFICATION,
                AnalysisType.RESULT_EXPLANATION,
            },
        )
        self.assertFalse(
            AIAnalysis.objects.exclude(model_used="gemini-3.1-flash-lite").exists()
        )
        self.assertTrue(any("modelo=gemini-3.1-flash-lite" in line for line in logs.output))

    @override_settings(GEMINI_MODEL="gemini-3.1-flash-lite")
    @patch("apps.ai_assistant.services.gemini_client._build_client")
    def test_web_model_error_reports_the_actual_runtime_model(self, build_client):
        evaluation = self.create_evaluation()
        sdk_client = build_client.return_value.__enter__.return_value
        sdk_client.models.generate_content.side_effect = errors.ClientError(
            404,
            {"message": "model unavailable", "status": "NOT_FOUND"},
        )

        response = self.client.post(
            reverse("ai_assistant:section_help", args=("factors",)),
            {"evaluation_id": evaluation.pk},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Modelo utilizado: gemini-3.1-flash-lite")
        failure = AIAnalysis.objects.get(status=AnalysisStatus.FAILED)
        self.assertIn("gemini-3.1-flash-lite", failure.error_message)

    def test_pdf_includes_ai_result_analysis_only_when_it_exists(self):
        evaluation = self.complete_evaluation()
        report, _ = create_report(evaluation, self.user)
        pdf_without_ai = render_report_pdf(report)
        text_without_ai = "\n".join(
            page.extract_text() or ""
            for page in PdfReader(BytesIO(pdf_without_ai)).pages
        )
        self.assertNotIn("ANÁLISIS COMPLEMENTARIO CON IA", text_without_ai)

        AIAnalysis.objects.create(
            evaluation=evaluation,
            generated_by=self.user,
            analysis_type=AnalysisType.RESULT_EXPLANATION,
            status=AnalysisStatus.GENERATED,
            prompt_version="result-v1",
            model_used="gemini-3.1-flash-lite",
            result_calculated_at=evaluation.result.calculated_at,
            content="Plan complementario de mejora institucional.",
        )
        pdf_with_ai = render_report_pdf(report)
        text_with_ai = "\n".join(
            page.extract_text() or ""
            for page in PdfReader(BytesIO(pdf_with_ai)).pages
        )
        self.assertIn("ANÁLISIS COMPLEMENTARIO CON IA", text_with_ai)
        self.assertIn("Plan complementario de mejora institucional", text_with_ai)
        self.assertIn("apoyo interpretativo", text_with_ai)


@override_settings(GEMINI_API_KEY="", GEMINI_MODEL="gemini-2.5-flash", GEMINI_TIMEOUT=20)
class AIAssistantDisabledTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="ai-disabled", password="test-password"
        )
        self.client.force_login(self.user)

    def test_new_evaluation_shows_disabled_assistant_without_external_call(self):
        with patch("apps.ai_assistant.services.gemini_client.genai.Client") as client:
            response = self.client.get(reverse("evaluations:create"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Asistente IA no configurado")
        self.assertContains(response, "disabled")
        client.assert_not_called()

    def test_direct_request_without_key_fails_safely_and_records_status(self):
        with patch("apps.ai_assistant.services.gemini_client.genai.Client") as client:
            response = self.client.post(
                reverse("ai_assistant:section_help", args=("general_data",))
            )
        self.assertRedirects(response, reverse("evaluations:create"))
        analysis = AIAnalysis.objects.get()
        self.assertEqual(analysis.status, AnalysisStatus.FAILED)
        self.assertEqual(analysis.error_message, "Asistente IA no configurado.")
        client.assert_not_called()
