from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.evaluations.models import Evaluation
from apps.literature.clients import LiteratureAPIError
from apps.literature.clients.openalex import fetch_openalex_evidence
from apps.literature.clients.scopus import fetch_scopus_evidence
from apps.literature.constants import DEFAULT_RESULTS_PER_FACTOR
from apps.literature.models import EvaluationFactorEvidence, LiteratureSource
from apps.literature.services.queries import (
    build_contextual_openalex_query,
    build_contextual_scopus_query,
)
from apps.literature.services.snapshots import build_contextual_evidence_snapshot


class Command(BaseCommand):
    help = "Guarda evidencia bibliográfica contextual para una evaluación; no recalcula GUIOS."

    def add_arguments(self, parser):
        parser.add_argument("--evaluation", type=int, required=True)
        parser.add_argument("--count", type=int, default=DEFAULT_RESULTS_PER_FACTOR)
        parser.add_argument("--factor", type=int, help="ID del EvaluationFactor que se desea consultar.")
        parser.add_argument("--force", action="store_true")
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        try:
            evaluation = Evaluation.objects.select_related("software", "organization").get(
                pk=options["evaluation"]
            )
        except Evaluation.DoesNotExist as exc:
            raise CommandError("No existe la evaluación indicada.") from exc

        count = max(1, min(options["count"], 100))
        dry_run = options["dry_run"]
        sources = {
            source.codigo: source
            for source in LiteratureSource.objects.filter(
                codigo__in=("OPENALEX", "SCOPUS"), is_active=True
            )
        }
        if "OPENALEX" not in sources:
            raise CommandError("Ejecute seed_factor_keywords antes de consultar evidencia contextual.")

        factors = evaluation.evaluation_factors.select_related(
            "evaluation__software", "original_factor"
        ).prefetch_related("original_factor__literature_keywords")
        if not factors.filter(importancia_decisor__isnull=True).exists():
            factors = factors.filter(is_relevant=True)
        if options.get("factor"):
            factors = factors.filter(pk=options["factor"])
            if not factors.exists():
                raise CommandError("El factor indicado no pertenece al conjunto procesable de la evaluación.")

        self.stdout.write(
            f"Evaluación {evaluation.pk}: {evaluation.software.nombre} en {evaluation.organization.nombre}"
        )
        if options["force"]:
            self.stdout.write("Actualización contextual forzada.")
        if dry_run:
            self.stdout.write(self.style.WARNING("Modo dry-run: no se guardarán cambios."))

        updated = 0
        errors = 0
        for evaluation_factor in factors.order_by("orden"):
            obtained = False
            openalex_query = build_contextual_openalex_query(evaluation_factor)
            try:
                openalex_data = fetch_openalex_evidence(openalex_query, per_page=count)
            except LiteratureAPIError as exc:
                errors += 1
                self.stdout.write(self.style.WARNING(f"{evaluation_factor.factor_name_snapshot} / OpenAlex: {exc}"))
            else:
                if openalex_data["total_results"] > 0:
                    obtained = True
                    if not dry_run:
                        EvaluationFactorEvidence.objects.update_or_create(
                            evaluation_factor=evaluation_factor,
                            source=sources["OPENALEX"],
                            defaults={
                                "software_name": evaluation.software.nombre,
                                "query": openalex_query,
                                **openalex_data,
                            },
                        )

            if settings.SCOPUS_API_KEY and "SCOPUS" in sources:
                scopus_query = build_contextual_scopus_query(evaluation_factor)
                try:
                    scopus_data = fetch_scopus_evidence(scopus_query, per_page=count)
                except LiteratureAPIError as exc:
                    errors += 1
                    self.stdout.write(self.style.WARNING(f"{evaluation_factor.factor_name_snapshot} / Scopus: {exc}"))
                else:
                    if scopus_data["total_results"] > 0:
                        obtained = True
                        if not dry_run:
                            EvaluationFactorEvidence.objects.update_or_create(
                                evaluation_factor=evaluation_factor,
                                source=sources["SCOPUS"],
                                defaults={
                                    "software_name": evaluation.software.nombre,
                                    "query": scopus_query,
                                    **scopus_data,
                                },
                            )

            if not dry_run:
                evaluation_factor.refresh_from_db()
                snapshot = build_contextual_evidence_snapshot(evaluation_factor)
                if snapshot["has_evidence"]:
                    evaluation_factor.contextual_evidence_snapshot = snapshot
                    if obtained:
                        evaluation_factor.contextual_literature_updated_at = timezone.now()
                    evaluation_factor.save(
                        update_fields=(
                            "contextual_evidence_snapshot",
                            "contextual_literature_updated_at",
                            "updated_at",
                        )
                    )
            if obtained:
                updated += 1
                self.stdout.write(f"{evaluation_factor.factor_name_snapshot}: evidencia contextual guardada.")
            else:
                self.stdout.write(f"{evaluation_factor.factor_name_snapshot}: sin evidencia nueva; se conserva la anterior.")

        self.stdout.write(self.style.SUCCESS(f"Factores con evidencia nueva: {updated}; errores controlados: {errors}."))
        self.stdout.write("La evidencia contextual complementa la justificación; no recalcula valores GUIOS.")
