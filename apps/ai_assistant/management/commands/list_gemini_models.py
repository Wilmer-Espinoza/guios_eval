from django.conf import settings
from django.core.management.base import BaseCommand

from apps.ai_assistant.services.gemini_client import (
    GeminiError,
    list_generate_content_models,
)


class Command(BaseCommand):
    help = "Lista los modelos visibles para la API key que admiten generateContent."

    def handle(self, *args, **options):
        self.stdout.write(f"Gemini configurado: {'sí' if settings.GEMINI_API_KEY else 'no'}")
        self.stdout.write(f"Modelo configurado: {settings.GEMINI_MODEL or 'No definido'}")
        if not settings.GEMINI_API_KEY:
            self.stdout.write(self.style.WARNING("Asistente IA no configurado."))
            return

        try:
            models = list_generate_content_models()
        except GeminiError as exc:
            self.stdout.write(self.style.ERROR(f"No fue posible listar los modelos: {exc}"))
            return

        if not models:
            self.stdout.write(self.style.WARNING("No se encontraron modelos compatibles con generateContent."))
            return
        self.stdout.write(self.style.SUCCESS("Modelos compatibles con generateContent:"))
        for model in models:
            label = model["display_name"]
            self.stdout.write(f"- {model['name']}{f' — {label}' if label else ''}")
