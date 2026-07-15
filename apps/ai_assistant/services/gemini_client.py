import importlib.util
import logging

import httpx
from django.conf import settings
from google import genai
from google.genai import errors, types


logger = logging.getLogger(__name__)

class GeminiError(Exception):
    """Error seguro y apto para presentar al usuario."""


class GeminiNotConfigured(GeminiError):
    pass


class GeminiClientError(GeminiError):
    pass


class GeminiModelNotFound(GeminiClientError):
    pass


def sdk_is_available():
    """Permite a los comandos diagnosticar la instalación sin revelar configuración."""
    return importlib.util.find_spec("google.genai") is not None


def normalize_model_name(model):
    """La SDK espera el identificador, no un prefijo ``models/`` duplicado."""
    normalized = (model or "").strip()
    while normalized.startswith("models/"):
        normalized = normalized.removeprefix("models/")
    if not normalized:
        raise GeminiClientError("No existe un modelo Gemini configurado.")
    return normalized


def _build_client():
    if not settings.GEMINI_API_KEY:
        raise GeminiNotConfigured("Asistente IA no configurado.")
    return genai.Client(
        api_key=settings.GEMINI_API_KEY,
        http_options=types.HttpOptions(timeout=settings.GEMINI_TIMEOUT * 1000),
    )


def _raise_safe_error(exc, *, model=None):
    if isinstance(exc, errors.APIError) and exc.code == 404:
        logger.warning("Gemini rechazó el modelo %s con estado 404.", model or "no especificado")
        model_detail = f" Modelo utilizado: {model}." if model else ""
        raise GeminiModelNotFound(
            "No fue posible comunicarse con Gemini. El modelo configurado no fue encontrado "
            f"o no es compatible.{model_detail} Revise GEMINI_MODEL en el archivo .env y "
            "reinicie el servidor."
        ) from exc
    if isinstance(exc, (httpx.TimeoutException, TimeoutError)):
        logger.warning("La solicitud al asistente IA superó el tiempo configurado.")
        raise GeminiClientError("El asistente IA tardó demasiado en responder.") from exc
    if isinstance(exc, errors.APIError):
        logger.warning("Gemini respondió con un error controlado (estado %s).", exc.code)
    else:
        logger.warning("No fue posible obtener una respuesta válida del asistente IA.")
    raise GeminiClientError("No fue posible comunicarse con el asistente IA.") from exc


def generate_text(prompt, *, system_instruction=None):
    if not prompt or not prompt.strip():
        raise GeminiClientError("No existe información suficiente para generar el análisis.")

    model = normalize_model_name(settings.GEMINI_MODEL)
    try:
        with _build_client() as client:
            response = client.models.generate_content(
                model=model,
                contents=prompt.strip(),
                config=types.GenerateContentConfig(
                    system_instruction=(system_instruction or "").strip() or None,
                    temperature=0.2,
                    max_output_tokens=1400,
                ),
            )
    except GeminiError:
        raise
    except Exception as exc:
        _raise_safe_error(exc, model=model)

    content = (getattr(response, "text", None) or "").strip()
    if not content:
        raise GeminiClientError("El asistente IA no devolvió contenido utilizable.")
    return content


def list_generate_content_models():
    """Lista modelos visibles para la clave que admiten generación de contenido."""
    try:
        with _build_client() as client:
            models = client.models.list()
            return [
                {
                    "name": getattr(model, "name", ""),
                    "display_name": getattr(model, "display_name", "") or "",
                }
                for model in models
                if "generateContent" in (getattr(model, "supported_actions", None) or [])
            ]
    except GeminiError:
        raise
    except Exception as exc:
        _raise_safe_error(exc)
