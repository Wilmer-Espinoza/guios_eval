class LiteratureAPIError(RuntimeError):
    """Error seguro y esperado al consultar una fuente bibliográfica."""


class ScopusDisabled(LiteratureAPIError):
    """Scopus no está habilitado porque no existe una clave configurada."""
