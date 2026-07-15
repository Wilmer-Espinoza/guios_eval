import requests
from django.conf import settings

from apps.literature.constants import MAX_METADATA_ITEMS

from . import LiteratureAPIError, ScopusDisabled


SCOPUS_SEARCH_URL = "https://api.elsevier.com/content/search/scopus"


def _safe_scopus_error(status_code):
    if status_code == 401:
        return "Scopus rechazó la autenticación configurada."
    if status_code == 403:
        return "Scopus denegó el acceso para la clave configurada."
    if status_code == 404:
        return "Scopus no encontró el recurso solicitado."
    if status_code == 429:
        return "Scopus alcanzó temporalmente el límite de consultas."
    return "Scopus no pudo completar la consulta."


def fetch_scopus_evidence(query, *, per_page=25):
    if not settings.SCOPUS_API_KEY:
        raise ScopusDisabled("Scopus deshabilitado: SCOPUS_API_KEY no está configurada.")

    try:
        response = requests.get(
            SCOPUS_SEARCH_URL,
            params={
                "query": query,
                "count": max(1, min(int(per_page), 25)),
                "sort": "-citedby-count",
                "view": "STANDARD",
            },
            headers={"Accept": "application/json", "X-ELS-APIKey": settings.SCOPUS_API_KEY},
            timeout=settings.LITERATURE_API_TIMEOUT,
        )
        if not response.ok:
            raise LiteratureAPIError(_safe_scopus_error(response.status_code))
        payload = response.json().get("search-results") or {}
    except LiteratureAPIError:
        raise
    except requests.Timeout as exc:
        raise LiteratureAPIError("Scopus agotó el tiempo de espera.") from exc
    except (requests.RequestException, ValueError, AttributeError) as exc:
        raise LiteratureAPIError("Scopus no pudo completar la consulta.") from exc

    entries = payload.get("entry") or []
    years = []
    summary = []
    citations = 0
    for entry in entries:
        cover_date = entry.get("prism:coverDate") or ""
        try:
            year = int(cover_date[:4])
        except (TypeError, ValueError):
            year = None
        if year:
            years.append(year)
        citation_count = int(entry.get("citedby-count") or 0)
        citations += citation_count
        if len(summary) < MAX_METADATA_ITEMS:
            links = entry.get("link") or []
            link = next((item.get("@href") for item in links if item.get("@ref") == "scopus"), "")
            summary.append(
                {
                    "id": entry.get("eid") or entry.get("dc:identifier", ""),
                    "title": entry.get("dc:title") or "Sin título",
                    "year": year,
                    "citations": citation_count,
                    "doi": entry.get("prism:doi") or "",
                    "url": link,
                    "source": entry.get("prism:publicationName") or "Scopus",
                    "abstract": (entry.get("dc:description") or "")[:600],
                }
            )

    total = payload.get("opensearch:totalResults")
    return {
        "total_results": int(total or len(entries)),
        "citation_count": citations,
        "year_min": min(years) if years else None,
        "year_max": max(years) if years else None,
        "metadata_resumen": {
            "status": "success",
            "query": query,
            "sampled_count": len(entries),
            "sample": summary,
        },
    }
