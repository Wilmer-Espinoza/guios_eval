import requests
from django.conf import settings

from apps.literature.constants import MAX_METADATA_ITEMS, MIN_PUBLICATION_YEAR

from . import LiteratureAPIError


OPENALEX_WORKS_URL = "https://api.openalex.org/works"


def _abstract_from_inverted_index(index, max_length=600):
    if not isinstance(index, dict) or not index:
        return ""
    positions = []
    for word, indexes in index.items():
        for position in indexes or []:
            if isinstance(position, int):
                positions.append((position, word))
    text = " ".join(word for _, word in sorted(positions))
    return text[:max_length].strip()


def fetch_openalex_evidence(query, *, per_page=25):
    params = {
        "search": query,
        "filter": f"from_publication_date:{MIN_PUBLICATION_YEAR}-01-01",
        "per-page": max(1, min(int(per_page), 100)),
        "sort": "cited_by_count:desc",
    }
    if settings.OPENALEX_EMAIL:
        params["mailto"] = settings.OPENALEX_EMAIL
    if settings.OPENALEX_API_KEY:
        params["api_key"] = settings.OPENALEX_API_KEY

    try:
        response = requests.get(
            OPENALEX_WORKS_URL,
            params=params,
            headers={"Accept": "application/json", "User-Agent": "GUIOS-Eval/1.0"},
            timeout=settings.LITERATURE_API_TIMEOUT,
        )
        response.raise_for_status()
        payload = response.json()
    except requests.Timeout as exc:
        raise LiteratureAPIError("OpenAlex agotó el tiempo de espera.") from exc
    except (requests.RequestException, ValueError) as exc:
        raise LiteratureAPIError("OpenAlex no pudo completar la consulta.") from exc

    works = payload.get("results") or []
    years = [work.get("publication_year") for work in works if isinstance(work.get("publication_year"), int)]
    summary = []
    for work in works[:MAX_METADATA_ITEMS]:
        primary_location = work.get("primary_location") or {}
        source = primary_location.get("source") or {}
        summary.append(
            {
                "id": work.get("id", ""),
                "title": work.get("display_name") or "Sin título",
                "year": work.get("publication_year"),
                "citations": int(work.get("cited_by_count") or 0),
                "doi": (work.get("doi") or "").removeprefix("https://doi.org/"),
                "url": primary_location.get("landing_page_url") or work.get("id", ""),
                "source": source.get("display_name") or "OpenAlex",
                "abstract": _abstract_from_inverted_index(work.get("abstract_inverted_index")),
            }
        )
    return {
        "total_results": int((payload.get("meta") or {}).get("count") or len(works)),
        # OpenAlex no entrega la suma global de citas en esta búsqueda; se
        # conserva la suma de la muestra consultada, claramente trazable.
        "citation_count": sum(int(work.get("cited_by_count") or 0) for work in works),
        "year_min": min(years) if years else None,
        "year_max": max(years) if years else None,
        "metadata_resumen": {
            "status": "success",
            "query": query,
            "sampled_count": len(works),
            "sample": summary,
        },
    }
