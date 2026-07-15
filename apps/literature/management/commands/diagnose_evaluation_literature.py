from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.evaluations.models import Evaluation


class Command(BaseCommand):
    help = "Diagnostica snapshots bibliográficos generales y contextuales de una evaluación."

    def add_arguments(self, parser):
        parser.add_argument("--evaluation", type=int, required=True)

    def handle(self, *args, **options):
        try:
            evaluation = Evaluation.objects.select_related("software", "organization").get(
                pk=options["evaluation"]
            )
        except Evaluation.DoesNotExist as exc:
            raise CommandError("No existe la evaluación indicada.") from exc

        self.stdout.write(self.style.MIGRATE_HEADING(f"Evaluación {evaluation.pk}"))
        self.stdout.write(f"Software: {evaluation.software.nombre}")
        self.stdout.write(f"Organización: {evaluation.organization.nombre}")
        for factor in evaluation.evaluation_factors.order_by("orden"):
            general = factor.literature_evidence_snapshot or {}
            contextual = factor.contextual_evidence_snapshot or {}
            date = (
                timezone.localtime(factor.literature_calculated_at).strftime("%d/%m/%Y %H:%M")
                if factor.literature_calculated_at
                else "Base académica"
            )
            contextual_date = (
                timezone.localtime(factor.contextual_literature_updated_at).strftime("%d/%m/%Y %H:%M")
                if factor.contextual_literature_updated_at
                else "No calculada"
            )
            self.stdout.write("")
            self.stdout.write(f"Factor: {factor.factor_name_snapshot}")
            self.stdout.write(f"- Sugerida snapshot: {factor.get_importancia_sugerida_display()}")
            self.stdout.write(f"- Fuente snapshot: {factor.get_importance_source_snapshot_display()}")
            self.stdout.write(f"- Fecha snapshot: {date}")
            self.stdout.write(f"- OpenAlex snapshot: {factor.openalex_results_snapshot}")
            self.stdout.write(f"- Scopus snapshot: {factor.scopus_results_snapshot}")
            self.stdout.write(f"- Citas snapshot: {factor.literature_citations_snapshot}")
            self.stdout.write(
                f"- Evidencia general guardada: {'sí' if general.get('has_evidence') else 'no'}"
            )
            self.stdout.write(
                f"- Evidencia contextual: {contextual.get('source_summary', 'No calculada')}"
            )
            self.stdout.write(f"- Fecha contextual: {contextual_date}")

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("Diagnóstico completado sin modificar datos."))
