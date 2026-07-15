from io import StringIO
from unittest.mock import patch

import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from apps.catalog.models import Factor, ImportanceLevel, Organization, Software
from apps.evaluations.services import create_evaluation_with_snapshots
from apps.literature.clients import LiteratureAPIError, ScopusDisabled
from apps.literature.clients.openalex import fetch_openalex_evidence
from apps.literature.clients.scopus import fetch_scopus_evidence
from apps.literature.constants import (
    FACTOR_KEYWORDS,
    SOURCE_OPENALEX,
    SOURCE_OPENALEX_SCOPUS,
    SOURCE_SCOPUS,
)
from apps.literature.models import (
    EvaluationFactorEvidence,
    FactorEvidence,
    FactorKeyword,
    LiteratureMetric,
    LiteratureSource,
)
from apps.literature.services.metrics import (
    SUGGESTED_IMPORTANCE_MATRIX,
    calculate_literature_importance,
    calculate_quartile_thresholds,
    calculate_suggested_importance,
)


class LiteratureCalculationTests(SimpleTestCase):
    def test_literature_importance_uses_four_quartiles(self):
        thresholds = calculate_quartile_thresholds([1, 2, 3, 4])
        self.assertEqual(thresholds, (1, 2, 3))
        self.assertEqual(calculate_literature_importance(1, thresholds), 1)
        self.assertEqual(calculate_literature_importance(2, thresholds), 2)
        self.assertEqual(calculate_literature_importance(3, thresholds), 3)
        self.assertEqual(calculate_literature_importance(4, thresholds), 4)

    def test_suggested_importance_uses_guios_matrix(self):
        for expert, row in enumerate(SUGGESTED_IMPORTANCE_MATRIX, start=1):
            for literature, expected in enumerate(row, start=1):
                with self.subTest(expert=expert, literature=literature):
                    self.assertEqual(
                        calculate_suggested_importance(expert, literature),
                        expected,
                    )


class LiteratureIntegrationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("load_guios_catalog", stdout=StringIO())
        cls.user = get_user_model().objects.create_user(
            username="literature-user",
            password="safe-test-password",
        )

    def setUp(self):
        self.client.force_login(self.user)

    def test_seed_factor_keywords_is_idempotent_and_covers_catalog(self):
        output = StringIO()
        call_command("seed_factor_keywords", stdout=output)
        expected = sum(len(keywords) for keywords in FACTOR_KEYWORDS.values())
        self.assertEqual(FactorKeyword.objects.count(), expected)
        self.assertEqual(
            FactorKeyword.objects.values("factor_id").distinct().count(),
            18,
        )
        self.assertEqual(LiteratureSource.objects.count(), 2)

        call_command("seed_factor_keywords", stdout=StringIO())
        self.assertEqual(FactorKeyword.objects.count(), expected)

    @override_settings(SCOPUS_API_KEY="")
    def test_scopus_is_optional_without_api_key(self):
        self.assertEqual(settings.SCOPUS_API_KEY, "")
        with self.assertRaises(ScopusDisabled):
            fetch_scopus_evidence("open source adoption")

    @override_settings(SCOPUS_API_KEY="private-scopus-key")
    @patch("apps.literature.clients.scopus.requests.get")
    def test_scopus_uses_key_and_returns_summarized_evidence(self, request_get):
        response = request_get.return_value
        response.ok = True
        response.json.return_value = {
            "search-results": {
                "opensearch:totalResults": "1",
                "entry": [{
                    "eid": "2-s2.0-1",
                    "dc:title": "FLOSS adoption",
                    "prism:coverDate": "2025-01-01",
                    "citedby-count": "3",
                    "prism:doi": "10.1/scopus",
                    "prism:publicationName": "Software Journal",
                    "link": [{"@ref": "scopus", "@href": "https://example.org/scopus"}],
                }],
            }
        }
        data = fetch_scopus_evidence("query", per_page=1)
        headers = request_get.call_args.kwargs["headers"]
        self.assertEqual(headers["X-ELS-APIKey"], "private-scopus-key")
        self.assertNotIn("private-scopus-key", str(data))
        self.assertEqual(data["metadata_resumen"]["sample"][0]["source"], "Software Journal")

    @override_settings(SCOPUS_API_KEY="private-scopus-key")
    @patch("apps.literature.clients.scopus.requests.get")
    def test_scopus_rate_limit_is_a_safe_controlled_error(self, request_get):
        response = request_get.return_value
        response.ok = False
        response.status_code = 429
        with self.assertRaisesMessage(LiteratureAPIError, "límite de consultas"):
            fetch_scopus_evidence("query")

    @override_settings(SCOPUS_API_KEY="")
    @patch("apps.literature.management.commands.test_literature_apis.fetch_openalex_evidence")
    def test_connectivity_command_does_not_modify_catalog(self, openalex):
        openalex.return_value = {
            "total_results": 7,
            "citation_count": 0,
            "year_min": None,
            "year_max": None,
            "metadata_resumen": {},
        }
        before = (
            FactorEvidence.objects.count(),
            LiteratureMetric.objects.count(),
            FactorKeyword.objects.count(),
        )
        output = StringIO()
        call_command("test_literature_apis", stdout=output)
        after = (
            FactorEvidence.objects.count(),
            LiteratureMetric.objects.count(),
            FactorKeyword.objects.count(),
        )
        self.assertEqual(before, after)
        self.assertIn("conexión: correcta", output.getvalue())
        self.assertIn("conexión: deshabilitado", output.getvalue())

    @override_settings(SCOPUS_API_KEY="")
    @patch("apps.literature.management.commands.update_literature_metrics.fetch_scopus_evidence")
    @patch("apps.literature.management.commands.update_literature_metrics.fetch_openalex_evidence")
    def test_update_command_uses_mocks_and_updates_catalog(self, openalex, scopus):
        call_command("seed_factor_keywords", stdout=StringIO())
        openalex.return_value = {
            "total_results": 20,
            "citation_count": 100,
            "year_min": 2020,
            "year_max": 2026,
            "metadata_resumen": {"status": "success", "sample": []},
        }

        call_command("update_literature_metrics", stdout=StringIO())

        self.assertEqual(openalex.call_count, 18)
        scopus.assert_not_called()
        self.assertEqual(FactorEvidence.objects.count(), 18)
        self.assertEqual(LiteratureMetric.objects.count(), 18)
        factor = Factor.objects.get(nombre="Compatibilidad")
        self.assertIn(factor.importancia_literatura, ImportanceLevel.values)
        self.assertEqual(
            factor.importancia_sugerida,
            calculate_suggested_importance(
                factor.importancia_experto,
                factor.importancia_literatura,
            ),
        )

    @override_settings(SCOPUS_API_KEY="")
    @patch("apps.literature.management.commands.update_literature_metrics.fetch_openalex_evidence")
    def test_openalex_failure_does_not_break_or_overwrite_catalog(self, openalex):
        call_command("seed_factor_keywords", stdout=StringIO())
        factor = Factor.objects.get(nombre="Compatibilidad")
        previous_values = (factor.importancia_literatura, factor.importancia_sugerida)
        openalex.side_effect = LiteratureAPIError("OpenAlex no disponible")

        call_command("update_literature_metrics", stdout=StringIO())

        factor.refresh_from_db()
        self.assertEqual(
            (factor.importancia_literatura, factor.importancia_sugerida),
            previous_values,
        )
        self.assertFalse(LiteratureMetric.objects.exists())

    @override_settings(SCOPUS_API_KEY="")
    @patch("apps.literature.management.commands.update_literature_metrics.fetch_openalex_evidence")
    def test_empty_search_preserves_previous_values(self, openalex):
        call_command("seed_factor_keywords", stdout=StringIO())
        factor = Factor.objects.get(nombre="Compatibilidad")
        previous_values = (factor.importancia_literatura, factor.importancia_sugerida)
        openalex.return_value = {
            "total_results": 0,
            "citation_count": 0,
            "year_min": None,
            "year_max": None,
            "metadata_resumen": {"status": "success", "sample": []},
        }
        call_command("update_literature_metrics", stdout=StringIO())
        factor.refresh_from_db()
        self.assertEqual(
            (factor.importancia_literatura, factor.importancia_sugerida),
            previous_values,
        )
        self.assertFalse(LiteratureMetric.objects.exists())

    @override_settings(SCOPUS_API_KEY="configured-test-key")
    @patch("apps.literature.management.commands.update_literature_metrics.fetch_scopus_evidence")
    @patch("apps.literature.management.commands.update_literature_metrics.fetch_openalex_evidence")
    def test_scopus_can_update_when_openalex_fails(self, openalex, scopus):
        call_command("seed_factor_keywords", stdout=StringIO())
        openalex.side_effect = LiteratureAPIError("OpenAlex no disponible")
        scopus.return_value = {
            "total_results": 8,
            "citation_count": 20,
            "year_min": 2021,
            "year_max": 2026,
            "metadata_resumen": {"status": "success", "sample": []},
        }
        call_command("update_literature_metrics", stdout=StringIO(), factor=1)
        metric = LiteratureMetric.objects.get(factor_id=1)
        self.assertEqual(metric.source_used, SOURCE_SCOPUS)
        self.assertEqual(metric.scopus_results, 8)

    @override_settings(SCOPUS_API_KEY="configured-test-key")
    @patch("apps.literature.management.commands.update_literature_metrics.fetch_scopus_evidence")
    @patch("apps.literature.management.commands.update_literature_metrics.fetch_openalex_evidence")
    def test_force_update_saves_both_sources_and_combined_metric(self, openalex, scopus):
        call_command("seed_factor_keywords", stdout=StringIO())
        openalex.return_value = {
            "total_results": 12,
            "citation_count": 40,
            "year_min": 2021,
            "year_max": 2026,
            "metadata_resumen": {"status": "success", "sample": [{"title": "OA"}]},
        }
        scopus.return_value = {
            "total_results": 7,
            "citation_count": 18,
            "year_min": 2022,
            "year_max": 2026,
            "metadata_resumen": {"status": "success", "sample": [{"title": "Scopus"}]},
        }
        factor = Factor.objects.get(nombre="Compatibilidad")
        output = StringIO()
        call_command(
            "update_literature_metrics",
            stdout=output,
            factor=factor.pk,
            count=10,
            force=True,
        )
        metric = LiteratureMetric.objects.get(factor=factor)
        self.assertEqual(metric.source_used, SOURCE_OPENALEX_SCOPUS)
        self.assertEqual(FactorEvidence.objects.filter(factor=factor).count(), 2)
        self.assertIn("Resúmenes OpenAlex guardados: 1", output.getvalue())
        self.assertIn("Resúmenes Scopus guardados: 1", output.getvalue())

    def test_diagnose_command_reports_saved_sources_without_modifying_data(self):
        call_command("seed_factor_keywords", stdout=StringIO())
        factor = Factor.objects.get(nombre="Compatibilidad")
        source = LiteratureSource.objects.get(codigo="OPENALEX")
        FactorEvidence.objects.create(
            factor=factor,
            source=source,
            query="query",
            total_results=5,
            citation_count=11,
            metadata_resumen={"status": "success", "sample": [{"title": "Evidence"}]},
        )
        LiteratureMetric.objects.create(
            factor=factor,
            importancia_literatura=ImportanceLevel.IMPORTANTE,
            normalized_score="0.5",
            source_used=SOURCE_OPENALEX,
        )
        before = (FactorEvidence.objects.count(), LiteratureMetric.objects.count())
        output = StringIO()
        call_command("diagnose_literature_metrics", stdout=output, factor=factor.pk)
        self.assertEqual(before, (FactorEvidence.objects.count(), LiteratureMetric.objects.count()))
        self.assertIn("Compatibilidad", output.getvalue())
        self.assertIn("Fuente: OpenAlex", output.getvalue())
        self.assertIn("Evidencias OpenAlex: 5 resultados", output.getvalue())
        self.assertIn("Palabras clave:", output.getvalue())
        self.assertIn("Citas totales de las muestras: 11", output.getvalue())

    @patch("apps.literature.clients.openalex.requests.get")
    def test_openalex_timeout_is_converted_to_safe_error(self, request_get):
        request_get.side_effect = requests.Timeout("secret request details")
        with self.assertRaisesMessage(
            LiteratureAPIError,
            "OpenAlex agotó el tiempo de espera.",
        ):
            fetch_openalex_evidence("open source adoption")

    @override_settings(OPENALEX_API_KEY="private-test-key", OPENALEX_EMAIL="contact@example.com")
    @patch("apps.literature.clients.openalex.requests.get")
    def test_openalex_uses_configured_key_and_saves_only_summary(self, request_get):
        response = request_get.return_value
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "meta": {"count": 1},
            "results": [{
                "id": "https://openalex.org/W1",
                "display_name": "Open source adoption",
                "publication_year": 2025,
                "cited_by_count": 4,
                "doi": "https://doi.org/10.1/test",
                "abstract_inverted_index": {"Useful": [0], "evidence": [1]},
                "primary_location": {
                    "landing_page_url": "https://example.org/work",
                    "source": {"display_name": "Journal"},
                },
            }],
        }
        data = fetch_openalex_evidence("query", per_page=1)
        params = request_get.call_args.kwargs["params"]
        self.assertEqual(params["api_key"], "private-test-key")
        self.assertEqual(params["mailto"], "contact@example.com")
        self.assertNotIn("private-test-key", str(data))
        self.assertEqual(data["metadata_resumen"]["sample"][0]["abstract"], "Useful evidence")

    def test_catalog_shows_not_calculated_without_metric(self):
        response = self.client.get(reverse("catalog:index"))
        self.assertContains(response, "No calculada")
        self.assertNotContains(response, "Contenido demostrativo")

    def test_factor_screen_displays_snapshot_source_without_calling_apis(self):
        organization = Organization.objects.create(nombre="Organización fuente")
        software = Software.objects.create(nombre="Software fuente")
        evaluation = create_evaluation_with_snapshots(
            organization=organization,
            software=software,
            responsible_user=self.user,
        )
        response = self.client.get(reverse("evaluations:factors", args=(evaluation.pk,)))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Base académica")
        self.assertContains(response, "update_literature_metrics")

    def test_evaluation_snapshot_records_if_literature_was_calculated(self):
        factor = Factor.objects.get(nombre="Compatibilidad")
        source, _ = LiteratureSource.objects.get_or_create(
            codigo="OPENALEX",
            defaults={"nombre": "OpenAlex"},
        )
        FactorEvidence.objects.create(
            factor=factor,
            source=source,
            query="open source compatibility",
            total_results=9,
            citation_count=30,
            year_min=2021,
            year_max=2026,
            metadata_resumen={"status": "success", "sample": [{"title": "Compatibility"}]},
        )
        metric = LiteratureMetric.objects.create(
            factor=factor,
            importancia_literatura=ImportanceLevel.IMPORTANTE,
            normalized_score="0.500000",
            source_used=SOURCE_OPENALEX,
        )
        organization = Organization.objects.create(
            nombre="Organización bibliográfica",
            ruc="1797777777001",
            sector="Educación",
            direccion="Quito",
            telefono="020000000",
            correo_institucional="bibliografia@example.com",
        )
        software = Software.objects.create(
            nombre="Software bibliográfico",
            version="1.0",
            tipo="Web",
            proveedor="Comunidad",
            licencia="GPL",
        )
        evaluation = create_evaluation_with_snapshots(
            organization=organization,
            software=software,
            responsible_user=self.user,
        )

        snapshot = evaluation.evaluation_factors.get(original_factor=factor)
        self.assertEqual(snapshot.literature_calculated_at, metric.calculated_at)
        self.assertEqual(snapshot.importancia_experto_snapshot, factor.importancia_experto)
        self.assertEqual(snapshot.importancia_literatura_snapshot, factor.importancia_literatura)
        self.assertEqual(snapshot.importance_source_snapshot, SOURCE_OPENALEX)
        self.assertEqual(snapshot.openalex_results_snapshot, 9)
        self.assertEqual(snapshot.scopus_results_snapshot, 0)
        self.assertEqual(snapshot.literature_citations_snapshot, 30)
        self.assertTrue(snapshot.literature_evidence_snapshot["has_evidence"])
        self.assertEqual(
            snapshot.literature_evidence_snapshot["sources"][0]["total_results"],
            9,
        )
        response = self.client.get(reverse("evaluations:factors", args=(evaluation.pk,)))
        self.assertContains(response, "OpenAlex")
        self.assertContains(response, "Actualizado:")

        catalog_response = self.client.get(reverse("catalog:index"))
        self.assertContains(catalog_response, "OA:")
        self.assertContains(catalog_response, "Scopus:")
        self.assertEqual(
            evaluation.evaluation_factors.filter(literature_calculated_at__isnull=True).count(),
            17,
        )

    @override_settings(SCOPUS_API_KEY="configured-test-key")
    @patch("apps.literature.management.commands.update_evaluation_literature_metrics.fetch_scopus_evidence")
    @patch("apps.literature.management.commands.update_evaluation_literature_metrics.fetch_openalex_evidence")
    def test_contextual_command_uses_software_and_saves_snapshot(self, openalex, scopus):
        call_command("seed_factor_keywords", stdout=StringIO())
        organization = Organization.objects.create(nombre="Context Organization")
        software = Software.objects.create(
            nombre="LibreOffice",
            tipo="Ofimática",
            licencia="MPL",
        )
        evaluation = create_evaluation_with_snapshots(
            organization=organization,
            software=software,
            responsible_user=self.user,
        )
        evaluation_factor = evaluation.evaluation_factors.first()
        openalex.return_value = {
            "total_results": 6,
            "citation_count": 21,
            "year_min": 2022,
            "year_max": 2026,
            "metadata_resumen": {"status": "success", "sample": [{"title": "LibreOffice adoption"}]},
        }
        scopus.return_value = {
            "total_results": 4,
            "citation_count": 9,
            "year_min": 2021,
            "year_max": 2025,
            "metadata_resumen": {"status": "success", "sample": [{"title": "Office migration"}]},
        }
        call_command(
            "update_evaluation_literature_metrics",
            stdout=StringIO(),
            evaluation=evaluation.pk,
            factor=evaluation_factor.pk,
            count=10,
            force=True,
        )
        self.assertIn("LibreOffice", openalex.call_args.args[0])
        self.assertIn("LibreOffice", scopus.call_args.args[0])
        self.assertEqual(
            EvaluationFactorEvidence.objects.filter(evaluation_factor=evaluation_factor).count(),
            2,
        )
        evaluation_factor.refresh_from_db()
        contextual = evaluation_factor.contextual_evidence_snapshot
        self.assertTrue(contextual["has_evidence"])
        self.assertEqual(contextual["source_summary"], "OpenAlex + Scopus")
        self.assertEqual(contextual["openalex_results"], 6)
        self.assertEqual(contextual["scopus_results"], 4)
        self.assertIsNotNone(evaluation_factor.contextual_literature_updated_at)

        output = StringIO()
        call_command(
            "diagnose_evaluation_literature",
            stdout=output,
            evaluation=evaluation.pk,
        )
        self.assertIn("Software: LibreOffice", output.getvalue())
        self.assertIn("Evidencia contextual: OpenAlex + Scopus", output.getvalue())

    def test_dashboard_without_evaluations_has_only_real_empty_state(self):
        response = self.client.get(reverse("dashboard"))
        metrics = {item["label"]: item["value"] for item in response.context["metrics"]}
        self.assertEqual(metrics["Evaluaciones en proceso"], 0)
        self.assertEqual(metrics["Evaluaciones completadas"], 0)
        self.assertContains(response, "Sin evaluaciones registradas")
        self.assertNotContains(response, "42/61")
        self.assertNotContains(response, "LibreOffice")
        self.assertNotContains(response, "Contenido demostrativo")
