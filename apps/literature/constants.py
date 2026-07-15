MIN_PUBLICATION_YEAR = 2020
DEFAULT_RESULTS_PER_FACTOR = 25
MAX_METADATA_ITEMS = 5

SOURCE_BASE = "BASE_ACADEMICA"
SOURCE_OPENALEX = "OPENALEX"
SOURCE_SCOPUS = "SCOPUS"
SOURCE_OPENALEX_SCOPUS = "OPENALEX_SCOPUS"
SOURCE_LITERATURE_CALCULATED = "LITERATURE_CALCULATED"
IMPORTANCE_SOURCE_CHOICES = (
    (SOURCE_BASE, "Base académica"),
    (SOURCE_OPENALEX, "OpenAlex"),
    (SOURCE_SCOPUS, "Scopus"),
    (SOURCE_OPENALEX_SCOPUS, "OpenAlex + Scopus"),
    (SOURCE_LITERATURE_CALCULATED, "Literatura calculada"),
)


FACTOR_KEYWORDS = {
    "Compatibilidad": ("compatibility", "interoperability", "integration", "migration", "open standards"),
    "Personalización": ("customization", "configuration", "extension", "plugin", "modularity"),
    "Prueba": ("testing", "deployment", "trial", "pilot"),
    "Fiabilidad": ("reliability", "stability", "security", "trust"),
    "Reusabilidad": ("software reuse", "library", "framework", "license"),
    "Usabilidad": ("usability", "user experience", "ease of use", "learning curve"),
    "Mantenibilidad": ("maintainability", "maintenance", "active development", "updates"),
    "Portabilidad": ("portability", "cross platform", "mobile", "database independent"),
    "Documentación": ("documentation", "manual", "tutorial", "community documentation"),
    "Formación": ("training", "learning", "skills", "capacity building"),
    "Tiempo de adopción": ("adoption time", "implementation time", "migration time"),
    "Casos de estudio FLOSS": ("case study", "success story", "open source adoption case"),
    "Centralidad de TI": ("IT centrality", "IT infrastructure", "information technology"),
    "Apoyo de la alta dirección": ("top management support", "management support", "organizational support"),
    "Bloqueo de proveedores": ("vendor lock-in", "lock in", "proprietary dependency"),
    "Soporte": ("technical support", "community support", "help desk", "commercial support"),
    "Actitud hacia el cambio": ("attitude to change", "change management", "resistance to change"),
    "Coste total de propiedad": ("total cost of ownership", "TCO", "licensing cost", "migration cost"),
}
