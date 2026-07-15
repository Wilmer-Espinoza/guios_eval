from apps.literature.constants import MIN_PUBLICATION_YEAR


def active_keywords(factor):
    return list(
        factor.literature_keywords.filter(is_active=True)
        .order_by("keyword")
        .values_list("keyword", flat=True)
    )


def build_openalex_query(factor):
    keywords = active_keywords(factor)
    terms = " OR ".join(keywords[:5] or [factor.nombre])
    return f'("open source" OR FLOSS) adoption ({terms})'


def build_scopus_query(factor):
    keywords = active_keywords(factor)
    terms = " OR ".join(f'"{keyword}"' for keyword in (keywords[:5] or [factor.nombre]))
    return (
        f'TITLE-ABS-KEY(("open source" OR FLOSS OR OSS) AND adoption AND ({terms})) '
        f"AND PUBYEAR > {MIN_PUBLICATION_YEAR - 1}"
    )


def build_contextual_openalex_query(evaluation_factor):
    software = evaluation_factor.evaluation.software
    keywords = active_keywords(evaluation_factor.original_factor)
    terms = " OR ".join(keywords[:4] or [evaluation_factor.factor_name_snapshot])
    context = " ".join(
        value for value in (software.nombre, software.tipo, software.licencia) if value
    )
    return f'"{context.strip()}" ("open source" OR FLOSS) adoption ({terms})'


def build_contextual_scopus_query(evaluation_factor):
    software = evaluation_factor.evaluation.software
    keywords = active_keywords(evaluation_factor.original_factor)
    terms = " OR ".join(
        f'"{keyword}"' for keyword in (keywords[:4] or [evaluation_factor.factor_name_snapshot])
    )
    context = " OR ".join(
        f'"{value}"' for value in (software.nombre, software.tipo, software.licencia) if value
    )
    return (
        f'TITLE-ABS-KEY(({context}) AND ("open source" OR FLOSS OR OSS) AND ({terms})) '
        f"AND PUBYEAR > {MIN_PUBLICATION_YEAR - 1}"
    )
