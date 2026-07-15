from django.conf import settings
from django.core.management.base import BaseCommand

from apps.literature.clients import LiteratureAPIError
from apps.literature.clients.openalex import fetch_openalex_evidence
from apps.literature.clients.scopus import fetch_scopus_evidence


class Command(BaseCommand):
    help = "Prueba OpenAlex y Scopus sin modificar la base de datos."

    def add_arguments(self, parser):
        parser.add_argument("--query", default="open source software adoption usability")

    def handle(self, *args, **options):
        query = options["query"]
        self.stdout.write("OpenAlex:")
        self.stdout.write("- configurado: sí")
        self.stdout.write(f"- API key configurada: {'sí' if settings.OPENALEX_API_KEY else 'no'}")
        self.stdout.write(f"- email configurado: {'sí' if settings.OPENALEX_EMAIL else 'no'}")
        try:
            result = fetch_openalex_evidence(query, per_page=1)
        except LiteratureAPIError as exc:
            self.stdout.write(self.style.ERROR(f"- conexión: error ({exc})"))
        else:
            self.stdout.write(self.style.SUCCESS("- conexión: correcta"))
            self.stdout.write(f"- resultados de prueba: {result['total_results']}")

        self.stdout.write("")
        self.stdout.write("Scopus:")
        configured = bool(settings.SCOPUS_API_KEY)
        self.stdout.write(f"- configurado: {'sí' if configured else 'no'}")
        if not configured:
            self.stdout.write(self.style.WARNING("- conexión: deshabilitado"))
            self.stdout.write("- resultados de prueba: 0")
            return
        try:
            result = fetch_scopus_evidence(query, per_page=1)
        except LiteratureAPIError as exc:
            self.stdout.write(self.style.ERROR(f"- conexión: error ({exc})"))
        else:
            self.stdout.write(self.style.SUCCESS("- conexión: correcta"))
            self.stdout.write(f"- resultados de prueba: {result['total_results']}")
