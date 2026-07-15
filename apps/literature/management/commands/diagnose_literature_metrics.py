from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.catalog.models import Factor


class Command(BaseCommand):
    help = "Muestra métricas y evidencias bibliográficas guardadas; no modifica datos."

    def add_arguments(self, parser):
        parser.add_argument("--factor", type=int, help="Diagnostica únicamente el ID indicado.")

    def handle(self, *args, **options):
        factors = (
            Factor.objects.filter(is_active=True)
            .select_related("dimension", "literature_metric")
            .prefetch_related("literature_evidence__source", "literature_keywords")
            .order_by("dimension__orden", "orden", "nombre")
        )
        if options.get("factor"):
            factors = factors.filter(pk=options["factor"])

        processed = 0
        for factor in factors:
            processed += 1
            metric = getattr(factor, "literature_metric", None)
            evidence = {item.source.codigo: item for item in factor.literature_evidence.all()}
            self.stdout.write(self.style.MIGRATE_HEADING(factor.nombre))
            keywords = [item.keyword for item in factor.literature_keywords.all() if item.is_active]
            self.stdout.write(f"- Palabras clave: {', '.join(keywords) or 'No registradas'}")
            self.stdout.write(f"- Experto: {factor.get_importancia_experto_display()}")
            self.stdout.write(f"- Literatura: {factor.get_importancia_literatura_display()}")
            self.stdout.write(f"- Sugerida: {factor.get_importancia_sugerida_display()}")
            self.stdout.write(
                f"- Fuente: {metric.get_source_used_display() if metric else 'Base académica'}"
            )
            updated_at = timezone.localtime(metric.calculated_at).strftime("%d/%m/%Y %H:%M") if metric else "No calculada"
            self.stdout.write(f"- Actualizado: {updated_at}")
            for code, label in (("OPENALEX", "OpenAlex"), ("SCOPUS", "Scopus")):
                item = evidence.get(code)
                sample_count = len((item.metadata_resumen or {}).get("sample") or []) if item else 0
                total_results = item.total_results if item else 0
                fetched_at = timezone.localtime(item.fetched_at).strftime("%d/%m/%Y %H:%M") if item else "—"
                self.stdout.write(
                    f"- Evidencias {label}: {total_results} resultados; "
                    f"{sample_count} resúmenes guardados; consulta: {fetched_at}"
                )
            self.stdout.write(
                f"- Citas totales de las muestras: {sum(item.citation_count for item in evidence.values())}"
            )
            self.stdout.write("")

        if not processed:
            self.stdout.write(self.style.WARNING("No se encontraron factores activos para el diagnóstico."))
        else:
            self.stdout.write(self.style.SUCCESS(f"Factores diagnosticados: {processed}"))
