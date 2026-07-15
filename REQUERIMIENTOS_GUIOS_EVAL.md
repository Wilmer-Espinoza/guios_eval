# GUIOS Eval - Requerimientos del proyecto

Objetivo:
Desarrollar una aplicación web en Python con Django para evaluar la adopción de soluciones FLOSS en una organización, respetando la lógica de GUIOS PRO.

Tecnologías:
- Python
- Django
- PostgreSQL
- HTML
- Tailwind CSS
- JavaScript puro
- PDF para reportes

Flujo obligatorio:
1. Inicio / Dashboard
2. Nueva evaluación
3. Datos generales de empresa y software
4. Factores relevantes
5. Subfactores
6. Resultado y recomendación
7. Reporte final

Reglas obligatorias:
- No permitir avanzar a Factores relevantes sin completar datos generales.
- No permitir avanzar a Subfactores sin guardar factores relevantes.
- No permitir ver Resultado si existen subfactores relevantes sin evaluar.
- No permitir generar Reporte si no existe recomendación final.

Cálculos:
- Importancia relativa = promedio entre importancia sugerida e importancia del decisor.
- Factores irrelevantes no pasan a subfactores.
- Ponderación media = promedio de los subfactores evaluados.
- FODA:
  Interno + ponderación alta = Fortaleza.
  Interno + ponderación baja = Debilidad.
  Externo + ponderación alta = Oportunidad.
  Externo + ponderación baja = Amenaza.
- Recomendación final:
  A = adoptar.
  B = adoptar con observaciones.
  C = no adoptar o mejorar antes de adoptar.

CRUD:
- Agregar factores.
- Editar factores.
- Eliminar o desactivar factores.
- Agregar subfactores.
- Editar subfactores.
- Eliminar subfactores.

Diseño:
- Usar como referencia el diseño exportado de Figma.
- Mantener menú lateral azul.
- Mantener tarjetas blancas, bordes redondeados y estilo moderno.
- Mantener la pantalla de evaluación por pasos.
- La sección FODA y la recomendación final deben aparecer primero en Resultados.