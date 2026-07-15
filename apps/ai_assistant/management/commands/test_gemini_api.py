from django.conf import settings
from django.core.management.base import BaseCommand

from apps.ai_assistant.services.gemini_client import (
    GeminiError,
    GeminiModelNotFound,
    generate_text,
    normalize_model_name,
    sdk_is_available,
)


class Command(BaseCommand):
    help = "Comprueba la configuración y una generación mínima de Gemini sin mostrar la API key."

    def handle(self, *args, **options):
        configured = bool(settings.GEMINI_API_KEY)
        dependency = sdk_is_available()
        self.stdout.write(f"Gemini configurado: {'sí' if configured else 'no'}")
        self.stdout.write(f"Modelo configurado: {settings.GEMINI_MODEL or 'No definido'}")
        self.stdout.write(f"Dependencia instalada: {'sí' if dependency else 'no'}")

        if not configured:
            self.stdout.write(self.style.WARNING("Prueba generate content: omitida (falta GEMINI_API_KEY)"))
            return
        if not dependency:
            self.stdout.write(self.style.ERROR("Prueba generate content: error (falta google-genai)"))
            return

        try:
            answer = generate_text("Responde únicamente OK.")
        except GeminiModelNotFound:
            self.stdout.write(self.style.ERROR("Prueba generate content: error 404"))
            self.stdout.write(
                self.style.WARNING(
                    "El modelo configurado no fue encontrado o no es compatible con esta versión "
                    "de API. Pruebe GEMINI_MODEL=gemini-flash-latest o ejecute list_gemini_models."
                )
            )
        except GeminiError as exc:
            self.stdout.write(self.style.ERROR(f"Prueba generate content: error ({exc})"))
        else:
            self.stdout.write(self.style.SUCCESS("Prueba generate content: correcta"))
            self.stdout.write(f"Respuesta: {answer.strip()}")
            self.stdout.write(f"Modelo utilizado: {normalize_model_name(settings.GEMINI_MODEL)}")

