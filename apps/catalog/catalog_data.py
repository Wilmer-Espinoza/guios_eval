"""Catálogo base extraído de la definición académica de GUIOS."""

from .models import Scope


DIMENSIONS = (
    ("TEC", "Tecnológica", "Factores propios de la solución tecnológica."),
    ("ORG", "Organizacional", "Factores internos relacionados con la organización."),
    ("ECO", "Económica", "Factores económicos asociados con la adopción."),
)

# codigo_dimension, nombre, importancia_experto, importancia_literatura,
# importancia_sugerida, alcance_predeterminado
FACTORS = (
    ("TEC", "Compatibilidad", 3, 3, 3, Scope.EXTERNO),
    ("TEC", "Personalización", 3, 4, 3, Scope.EXTERNO),
    ("TEC", "Prueba", 3, 3, 3, Scope.EXTERNO),
    ("TEC", "Fiabilidad", 3, 3, 3, Scope.EXTERNO),
    ("TEC", "Reusabilidad", 3, 2, 2, Scope.EXTERNO),
    ("TEC", "Usabilidad", 3, 2, 2, Scope.EXTERNO),
    ("TEC", "Mantenibilidad", 3, 3, 3, Scope.EXTERNO),
    ("TEC", "Portabilidad", 3, 2, 2, Scope.EXTERNO),
    ("TEC", "Documentación", 3, 1, 2, Scope.EXTERNO),
    ("ORG", "Formación", 3, 4, 3, Scope.INTERNO),
    ("ORG", "Tiempo de adopción", 3, 1, 2, Scope.INTERNO),
    ("ORG", "Casos de estudio FLOSS", 3, 1, 2, Scope.EXTERNO),
    ("ORG", "Centralidad de TI", 3, 1, 2, Scope.INTERNO),
    ("ORG", "Apoyo de la alta dirección", 3, 4, 3, Scope.INTERNO),
    ("ORG", "Bloqueo de proveedores", 3, 2, 2, Scope.EXTERNO),
    ("ORG", "Soporte", 3, 4, 3, Scope.INTERNO),
    ("ORG", "Actitud hacia el cambio", 3, 1, 2, Scope.INTERNO),
    ("ECO", "Coste total de propiedad", 3, 4, 3, Scope.INTERNO),
)

SUBFACTORS = {
    "Compatibilidad": (
        "Una empresa proporciona una infraestructura de nube lista para usar para este software",
        "Los programas informáticos pueden exportar formatos propietarios",
        "El software interactúa y se integra con el software propietario existente",
        "El software está certificado para operar en su nicho de mercado",
        "El software es compatible con los casos de uso y las funcionalidades más comunes",
        "El software es compatible con múltiples componentes de hardware",
        "El software utiliza formatos estándar",
        "El software es compatible con varios sistemas operativos diferentes (el software es multiplataforma)",
    ),
    "Personalización": (
        "El acceso al código fuente es un incentivo para la organización",
        "El software se puede ampliar fácilmente para satisfacer las necesidades de la organización modificando el código fuente",
        "Las innovaciones se introducen en el software a un ritmo rápido",
        "El software es fácil de personalizar sin necesidad de modificar el código fuente",
        "El software soporta nuevas funciones a través de módulos (el software es modular)",
        "Hay un repositorio público de extensiones para este software",
    ),
    "Prueba": (
        "El software es fácil de desplegar y de probar",
    ),
    "Fiabilidad": (
        "El software es fiable y estable",
        "El software tiene un buen historial en cuanto a errores de seguridad (el software es seguro)",
        "El software es más flexible que la solución propietaria",
        "El software es más confiable que la solución propietaria",
        "El programa proporciona una amplia variedad de funciones de control de acceso",
    ),
    "Reusabilidad": (
        "La licencia permite extensiones propietarias",
        "El software se ofrece como una biblioteca / marco de trabajo",
    ),
    "Usabilidad": (
        "El software proporciona una interfaz gráfica de usuario (GUI)",
        "El software es más fácil de usar que la alternativa propietaria",
        "El software es fácil de aprender",
        "El usuario esta descontento con el software propietario",
    ),
    "Mantenibilidad": (
        "El software es mantenido activamente por los desarrolladores",
    ),
    "Portabilidad": (
        "Una versión de aplicación móvil de este software está disponible",
        "El software es un sistema de administración de base de datos independiente",
    ),
    "Documentación": (
        "El software está bien documentado",
        "La documentación de desarrollo cubre todas las características",
        "La documentación está disponible en múltiples formatos",
        "La documentación es fácil de entender",
        "La documentación está actualizada",
        "La documentación está escrita por escritores especializados (no desarrolladores)",
        "La documentación del software es de alta calidad",
        "El software viene con documentación de desarrollo",
        "El software viene con documentación de usuario",
        "La documentación del usuario cubre todas las características",
        "Los formatos de datos están bien documentados",
    ),
    "Formación": (
        "La adopción de este software permite a los usuarios mejorar las habilidades técnicas de TI",
        "El personal de la organización puede aprender fácilmente por sí mismo a utilizar este software",
        "El personal de la organización está capacitado para resolver problemas tecnológicos",
        "Los planes de entrenamiento de este software estan disponibles",
    ),
    "Tiempo de adopción": (
        "Los requisitos de instalación y despliegue del software son fáciles de cumplir",
        "El tiempo requerido para adoptar este software es bajo",
    ),
    "Casos de estudio FLOSS": (
        "Hay informes públicos disponibles en Internet que describen el éxito de la adopción de este software",
    ),
    "Centralidad de TI": (
        "La adopción de este software mejora el entorno de trabajo de los usuarios",
        "Centralizar la infraestructura de TI ayuda a acelerar la adopción de este software",
    ),
    "Apoyo de la alta dirección": (
        "La alta dirección apoya la adopción exitosa de este software",
    ),
    "Bloqueo de proveedores": (
        "El software reduce las dependencias de los proveedores en su entorno",
    ),
    "Soporte": (
        "El soporte de la comunidad para este software está disponible",
        "Soporte de expertos y consultores externos para consultas específicas está disponible",
        "El soporte comercial de este software está disponible 24/7/365",
        "Hay desarrolladores en su organización que saben cómo desarrollar este software",
        "Soporte comercial para la personalización de software está disponible",
        "Es fácil contratar personal informático en la comunidad que conozca este software",
    ),
    "Actitud hacia el cambio": (
        "El personal de la organización muestra poca resistencia al cambio tecnológico",
        "El personal técnico encargado del despliegue y soporte en la organización respalda la adopción de este software",
    ),
    "Coste total de propiedad": (
        "Es poco probable que haya costos ocultos al adoptar este software",
        "La adopción de este software es menos costosa que la alternativa patentada",
    ),
}
