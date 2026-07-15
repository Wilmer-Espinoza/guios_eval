from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.catalog.models import Factor
from apps.literature.clients import LiteratureAPIError
from apps.literature.clients.openalex import fetch_openalex_evidence
from apps.literature.clients.scopus import fetch_scopus_evidence
from apps.literature.constants import DEFAULT_RESULTS_PER_FACTOR
from apps.literature.models import FactorEvidence, LiteratureSource
from apps.literature.services.metrics import update_catalog_importance
from apps.literature.services.queries import build_openalex_query, build_scopus_query


class Command(BaseCommand):
    help = "Consulta fuentes bibliográficas y actualiza IL e IS del catálogo GUIOS."

    def add_arguments(self, parser):
        parser.add_argument("--count", type=int, default=DEFAULT_RESULTS_PER_FACTOR)
        parser.add_argument("--factor", type=int, help="Procesa únicamente el ID indicado.")
        parser.add_argument(
            "--force",
            action="store_true",
            help="Fuerza una consulta explícita aunque ya existan evidencias guardadas.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Consulta las fuentes y muestra el resumen sin guardar cambios.",
        )

    def handle(self, *args, **options):
        count = max(1, min(options["count"], 100))
        dry_run = options["dry_run"]
        force = options["force"]
        factors = Factor.objects.filter(is_active=True).prefetch_related("literature_keywords")
        if options.get("factor"):
            factors = factors.filter(pk=options["factor"])
            if not factors.exists():
                raise CommandError("No existe un factor activo con el ID indicado.")

        sources = {
            source.codigo: source
            for source in LiteratureSource.objects.filter(
                codigo__in=("OPENALEX", "SCOPUS"), is_active=True
            )
        }
        if "OPENALEX" not in sources:
            raise CommandError("Faltan las fuentes bibliográficas. Ejecute seed_factor_keywords primero.")

        self.stdout.write(
            "Scopus habilitado."
            if settings.SCOPUS_API_KEY
            else self.style.WARNING("Scopus deshabilitado: SCOPUS_API_KEY está vacía.")
        )
        if dry_run:
            self.stdout.write(self.style.WARNING("Modo dry-run: no se guardarán evidencias ni métricas."))
        elif force:
            self.stdout.write("Actualización forzada: cada resumen se reemplaza solo si la fuente devuelve evidencia.")

        stats = {
            "processed": 0,
            "openalex": 0,
            "scopus": 0,
            "openalex_saved": 0,
            "scopus_saved": 0,
            "preserved": 0,
            "without_evidence": 0,
            "errors": 0,
        }
        refreshed_factors = []
        for factor in factors.order_by("dimension__orden", "orden", "nombre"):
            stats["processed"] += 1
            if not factor.literature_keywords.filter(is_active=True).exists():
                stats["without_evidence"] += 1
                self.stdout.write(self.style.WARNING(f"{factor.nombre}: sin palabras clave; conservado."))
                continue

            obtained_evidence = False
            openalex_query = build_openalex_query(factor)
            try:
                openalex_data = fetch_openalex_evidence(openalex_query, per_page=count)
            except LiteratureAPIError as exc:
                stats["errors"] += 1
                self.stdout.write(self.style.ERROR(f"{factor.nombre} / OpenAlex: {exc}"))
            else:
                stats["openalex"] += openalex_data["total_results"]
                if openalex_data["total_results"] > 0:
                    obtained_evidence = True
                    if not dry_run:
                        FactorEvidence.objects.update_or_create(
                            factor=factor,
                            source=sources["OPENALEX"],
                            defaults={"query": openalex_query, **openalex_data},
                        )
                        stats["openalex_saved"] += 1
                else:
                    self.stdout.write(f"{factor.nombre} / OpenAlex: sin evidencia nueva.")

            if settings.SCOPUS_API_KEY and "SCOPUS" in sources:
                scopus_query = build_scopus_query(factor)
                try:
                    scopus_data = fetch_scopus_evidence(scopus_query, per_page=count)
                except LiteratureAPIError as exc:
                    stats["errors"] += 1
                    self.stdout.write(self.style.WARNING(f"{factor.nombre} / Scopus: {exc}"))
                else:
                    stats["scopus"] += scopus_data["total_results"]
                    if scopus_data["total_results"] > 0:
                        obtained_evidence = True
                        if not dry_run:
                            FactorEvidence.objects.update_or_create(
                                factor=factor,
                                source=sources["SCOPUS"],
                                defaults={"query": scopus_query, **scopus_data},
                            )
                            stats["scopus_saved"] += 1
                    else:
                        self.stdout.write(f"{factor.nombre} / Scopus: sin evidencia nueva.")

            if obtained_evidence:
                refreshed_factors.append(factor)
                self.stdout.write(f"{factor.nombre}: evidencia disponible.")
            else:
                stats["preserved"] += 1
                stats["without_evidence"] += 1
                self.stdout.write(self.style.WARNING(f"{factor.nombre}: valores anteriores conservados."))

        updated = 0 if dry_run else update_catalog_importance(refreshed_factors)
        if not dry_run and refreshed_factors:
            self.stdout.write("")
            self.stdout.write(self.style.MIGRATE_HEADING("Detalle de factores actualizados"))
            refreshed_ids = [factor.pk for factor in refreshed_factors]
            detailed_factors = (
                Factor.objects.filter(pk__in=refreshed_ids)
                .select_related("literature_metric")
                .prefetch_related("literature_evidence__source")
                .order_by("dimension__orden", "orden", "nombre")
            )
            for factor in detailed_factors:
                metric = getattr(factor, "literature_metric", None)
                evidence = {item.source.codigo: item for item in factor.literature_evidence.all()}
                openalex = evidence.get("OPENALEX")
                scopus = evidence.get("SCOPUS")
                citations = sum(item.citation_count for item in evidence.values())
                self.stdout.write(f"{factor.nombre}:")
                self.stdout.write(f"- OpenAlex evidencias: {openalex.total_results if openalex else 0}")
                self.stdout.write(f"- Scopus evidencias: {scopus.total_results if scopus else 0}")
                self.stdout.write(f"- Citas totales de las muestras: {citations}")
                self.stdout.write(f"- Importancia literatura: {factor.get_importancia_literatura_display()}")
                self.stdout.write(f"- Importancia expertos: {factor.get_importancia_experto_display()}")
                self.stdout.write(f"- Importancia sugerida: {factor.get_importancia_sugerida_display()}")
                self.stdout.write(
                    f"- Fuente: {metric.get_source_used_display() if metric else 'Base académica'}"
                )
                self.stdout.write("- Estado: actualizado" if metric else "- Estado: conservado")

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("Resumen de actualización bibliográfica"))
        self.stdout.write(f"Factores procesados: {stats['processed']}")
        self.stdout.write(f"Resultados OpenAlex encontrados: {stats['openalex']}")
        self.stdout.write(f"Resultados Scopus encontrados: {stats['scopus']}")
        self.stdout.write(f"Resúmenes OpenAlex guardados: {stats['openalex_saved']}")
        self.stdout.write(f"Resúmenes Scopus guardados: {stats['scopus_saved']}")
        self.stdout.write(f"Factores actualizados: {updated}")
        self.stdout.write(f"Factores conservados por error o ausencia: {stats['preserved']}")
        self.stdout.write(f"Factores sin evidencia nueva: {stats['without_evidence']}")
        self.stdout.write(f"Errores controlados: {stats['errors']}")
        self.stdout.write(f"Fecha: {timezone.localtime():%d/%m/%Y %H:%M:%S}")
