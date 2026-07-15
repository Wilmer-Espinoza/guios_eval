def build_contextual_evidence_snapshot(evaluation_factor):
    sources = []
    for evidence in evaluation_factor.contextual_literature_evidence.select_related("source"):
        metadata = evidence.metadata_resumen or {}
        if evidence.total_results <= 0 or metadata.get("status") == "error":
            continue
        sources.append(
            {
                "code": evidence.source.codigo,
                "name": evidence.source.nombre,
                "software_name": evidence.software_name,
                "query": evidence.query,
                "total_results": evidence.total_results,
                "citation_count": evidence.citation_count,
                "year_min": evidence.year_min,
                "year_max": evidence.year_max,
                "fetched_at": evidence.fetched_at.isoformat() if evidence.fetched_at else None,
                "sample": (metadata.get("sample") or [])[:5],
            }
        )
    codes = {item["code"] for item in sources}
    if {"OPENALEX", "SCOPUS"}.issubset(codes):
        source_summary = "OpenAlex + Scopus"
    elif "OPENALEX" in codes:
        source_summary = "OpenAlex"
    elif "SCOPUS" in codes:
        source_summary = "Scopus"
    else:
        source_summary = "Sin evidencia contextual"
    return {
        "has_evidence": bool(sources),
        "scope": "EVALUATION_CONTEXT",
        "source_summary": source_summary,
        "openalex_results": sum(item["total_results"] for item in sources if item["code"] == "OPENALEX"),
        "scopus_results": sum(item["total_results"] for item in sources if item["code"] == "SCOPUS"),
        "citation_count": sum(item["citation_count"] for item in sources),
        "sources": sources,
    }
