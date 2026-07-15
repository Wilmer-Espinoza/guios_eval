# GUIOS Eval

Aplicación web para evaluar la adopción de soluciones FLOSS mediante el método GUIOS. Permite administrar el catálogo académico, obtener evidencia bibliográfica, ejecutar la evaluación paso a paso, calcular ponderaciones y FODA, generar una recomendación A/B/C y emitir reportes PDF versionados.

## Tecnologías

- Python 3.12 y Django 5.2 LTS.
- PostgreSQL y psycopg.
- Django Templates, Tailwind CSS y JavaScript puro.
- ReportLab para PDF y pypdf para verificación automatizada.
- OpenAlex y soporte opcional para Scopus, exclusivamente mediante comandos administrativos.
- Asistente interpretativo opcional mediante Gemini API y la SDK oficial `google-genai`, activado únicamente por el usuario.

## Instalación desde GitHub

El repositorio es autocontenido y no necesita carpetas de Figma, proyectos de referencia ni documentos académicos externos. Clona el repositorio y entra en su raíz:

```powershell
git clone <URL_DEL_REPOSITORIO>
cd <NOMBRE_DEL_REPOSITORIO>
```

Después crea los entornos e instala las dependencias declaradas:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
npm install
```

No copies `.venv`, `node_modules` ni un `.env` de otra máquina. Esos elementos son locales y están excluidos mediante `.gitignore`.

## Configuración

Copia el archivo de ejemplo:

```powershell
Copy-Item .env.example .env
```

Variables disponibles:

- `SECRET_KEY`: clave privada de Django.
- `DEBUG`: `True` en desarrollo y `False` en producción.
- `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`: conexión PostgreSQL.
- `OPENALEX_EMAIL`: correo opcional recomendado para identificar consultas a OpenAlex.
- `OPENALEX_API_KEY`: clave opcional de OpenAlex; si se configura se envía únicamente al cliente bibliográfico.
- `SCOPUS_API_KEY`: clave opcional; vacío mantiene Scopus deshabilitado.
- `LITERATURE_API_TIMEOUT`: tiempo máximo de cada consulta bibliográfica.
- `GEMINI_API_KEY`: clave opcional de Gemini; vacía mantiene el asistente deshabilitado.
- `GEMINI_MODEL`: modelo de texto utilizado; debe definirse explícitamente en `.env`.
- `GEMINI_TIMEOUT`: tiempo máximo de cada solicitud explícita al asistente.

No almacenes credenciales reales en `.env.example` ni en el repositorio.

## Preparación de la base de datos

```powershell
python manage.py migrate
python manage.py createsuperuser
python manage.py load_guios_catalog
python manage.py seed_factor_keywords
```

`load_guios_catalog` es idempotente y carga 3 dimensiones, 18 factores y 61 subfactores sin duplicarlos. `seed_factor_keywords` también es idempotente y prepara las palabras clave de los factores.

El perfil se crea automáticamente con rol `EVALUADOR`. Un superusuario o administrador puede cambiar roles y revisar datos desde `/admin/`.

## Evidencia bibliográfica

Actualizar métricas y la importancia sugerida:

```powershell
python manage.py update_literature_metrics
```

Comprobar conectividad sin modificar datos críticos:

```powershell
python manage.py test_literature_apis
```

OpenAlex admite `OPENALEX_API_KEY` y `OPENALEX_EMAIL`, aunque puede funcionar sin clave según las condiciones vigentes del servicio. Scopus se omite de forma segura cuando `SCOPUS_API_KEY` está vacío. Las vistas web nunca invocan OpenAlex, Scopus ni otros servicios externos.

Opciones útiles del comando:

```powershell
python manage.py update_literature_metrics --count 10
python manage.py update_literature_metrics --factor 3
python manage.py update_literature_metrics --force --count 10
python manage.py update_literature_metrics --dry-run
python manage.py diagnose_literature_metrics
```

El proceso consulta cada fuente de manera independiente: si Scopus falla, OpenAlex continúa; si OpenAlex falla, Scopus puede aportar evidencia. Los timeouts, límites y errores de autenticación se informan sin exponer claves. Una consulta fallida o sin evidencia nueva nunca convierte automáticamente un factor en irrelevante: se conservan sus valores anteriores y, si nunca tuvo una métrica, permanece la base académica del catálogo.

La evidencia persistida es un resumen acotado (consulta, conteos, rango de años y hasta cinco publicaciones con título, año, DOI/URL, citas, fuente y resumen disponible), no la respuesta completa de las APIs. La puntuación de literatura combina volumen de resultados, citas con reducción logarítmica, recencia y número de subfactores. Después se normaliza entre factores y se clasifica por cuartiles en la escala GUIOS 1–4. La importancia sugerida combina importancia de expertos e importancia de literatura mediante la matriz discreta 4×4 existente en `apps/literature/services/metrics.py`.

Cada métrica registra su fuente (`Base académica`, `OpenAlex`, `Scopus` u `OpenAlex + Scopus`) y fecha. Una evaluación nueva copia experto, literatura, sugerida, fuente, fecha y un resumen acotado de evidencias a sus snapshots; por ello, una actualización posterior del catálogo no modifica evaluaciones históricas. Gemini lee ese snapshot para justificar el valor en lenguaje natural y nunca participa en el cálculo. Las evaluaciones creadas antes de actualizar las métricas conservan su base histórica: cree una evaluación nueva para utilizar la evidencia recién calculada.

`diagnose_literature_metrics` es de solo lectura y muestra por factor los tres niveles de importancia, fuente, fecha, resultados y cantidad de resúmenes guardados en OpenAlex y Scopus. `--force` vuelve a consultar explícitamente las fuentes, pero solo reemplaza un resumen cuando la API responde con evidencia; un fallo no borra el valor anterior.

### Evidencia contextual de una evaluación

Después de crear una evaluación se puede complementar su snapshot con búsquedas que incluyen nombre, tipo y licencia del software:

```powershell
python manage.py update_evaluation_literature_metrics --evaluation ID --count 10
python manage.py diagnose_evaluation_literature --evaluation ID
```

También están disponibles `--force`, `--dry-run` y `--factor ID_EVALUATION_FACTOR`. Este proceso nunca se ejecuta desde una vista. La evidencia contextual se guarda separada del catálogo y no cambia la importancia sugerida ni la matriz GUIOS: sirve para fundamentar mejor la interpretación de ese software y para que Gemini use únicamente títulos y métricas persistidos. Si una fuente falla, se conserva la evidencia contextual anterior.

## Asistente inteligente opcional

Para habilitarlo, añade la clave en `.env` y reinicia el servidor:

```env
GEMINI_API_KEY=tu-clave-de-gemini
GEMINI_MODEL=gemini-3.1-flash-lite
GEMINI_TIMEOUT=20
```

El asistente ofrece tres acciones manuales:

- Explicar una recomendación GUIOS vigente y proponer un plan de mejora.
- Explicar brevemente la sección actual de la evaluación.
- Justificar en lenguaje natural la importancia sugerida ya calculada para un factor.

Gemini no calcula la importancia sugerida, no modifica la matriz, no clasifica FODA y no decide la recomendación A/B/C. Las llamadas ocurren únicamente al pulsar un botón. Sin clave, el proyecto funciona normalmente y presenta las acciones como no configuradas.

Solo se envía el contexto mínimo necesario: valores GUIOS ya calculados, nombres del software y organización, FODA, factores relevantes o críticos y evidencia bibliográfica resumida. No se envían contraseñas, claves, RUC, teléfono, correo ni direcciones. Los análisis y fallos seguros quedan registrados en `AIAnalysis` para auditoría.

Las justificaciones utilizan palabras clave, métricas y resúmenes previamente guardados por `apps/literature`. No realizan consultas nuevas a OpenAlex o Scopus. Si no hay evidencia, el prompt obliga a indicarlo explícitamente.

La explicación de recomendación se incorpora opcionalmente a la vista previa y al PDF bajo “Análisis complementario con IA”, acompañada de una nota que aclara que GUIOS sigue siendo la fuente de los cálculos y la recomendación.

### Diagnóstico de Gemini

Comprueba la clave, el modelo y una generación mínima sin mostrar la API key:

```powershell
python manage.py test_gemini_api
```

El comando envía únicamente `Responde únicamente OK.` y presenta por separado la configuración, dependencia, modelo y resultado de la prueba. Para consultar los modelos que la clave puede usar con `generateContent`:

```powershell
python manage.py list_gemini_models
```

Los identificadores devueltos pueden aparecer con el prefijo `models/`; se puede copiar el nombre completo o guardar solo el identificador, porque GUIOS Eval normaliza el prefijo antes de llamar a la SDK. Modelos habituales que puede probar según la disponibilidad de su clave:

```env
GEMINI_MODEL=gemini-3.1-flash-lite
# GEMINI_MODEL=gemini-2.5-flash
# GEMINI_MODEL=gemini-2.5-flash-lite
# GEMINI_MODEL=gemini-flash-latest
```

Si aparece un error 404, el modelo no fue encontrado o no admite generación de contenido para la API y clave utilizadas. Ejecute `list_gemini_models`, seleccione uno que soporte `generateContent`, actualice `GEMINI_MODEL` y reinicie el servidor. Django carga `.env` al iniciar: ejecutar un comando nuevo puede mostrar el valor actualizado mientras un servidor que quedó abierto continúa usando el anterior. Los errores mostrados y almacenados son mensajes controlados y nunca contienen la API key.

## Tailwind y servidor

```powershell
npm run css:build
python manage.py runserver
```

Acceso local: `http://127.0.0.1:8000/login/`.

Durante cambios visuales puede utilizarse:

```powershell
npm run css:watch
```

## Flujo funcional

1. Iniciar sesión.
2. Crear una evaluación con organización y software.
3. Asignar la importancia del decisor a los factores.
4. Calcular importancia relativa y seleccionar factores relevantes.
5. Evaluar los subfactores relevantes.
6. Calcular ponderaciones, FODA y recomendación final.
7. Generar el registro del reporte.
8. Revisar la vista previa y descargar la versión existente en PDF.

El servidor impide saltar pasos. Un evaluador solamente puede consultar sus evaluaciones y reportes; los administradores pueden consultar todos. Las modificaciones del catálogo requieren rol de administrador.

Rutas principales:

- `/dashboard/`: métricas y actividad reales.
- `/evaluaciones/`: historial y continuidad del flujo.
- `/evaluaciones/nueva/`: nueva evaluación.
- `/evaluaciones/<id>/factores/`: decisiones e importancia relativa.
- `/evaluaciones/<id>/subfactores/`: niveles de cumplimiento.
- `/evaluaciones/<id>/resultado/`: FODA y recomendación.
- `/resultados/`: resultados vigentes.
- `/administracion/`: catálogo GUIOS.
- `/reportes/`: historial de reportes generados.
- `/configuracion/`: información de la cuenta activa.

## Reglas de cálculo

La importancia relativa usa una matriz discreta 4×4 centralizada en `apps/evaluations/services.py`. El factor es relevante cuando el resultado es mayor que 1.

El nivel de cumplimiento se convierte directamente en ponderación:

- 1: No cumple.
- 2: No se conoce si cumple.
- 3: Cumple parcialmente.
- 4: Cumple.

La ponderación media de un factor relevante es el promedio de todos sus subfactores. No se calcula con respuestas pendientes.

Clasificación FODA:

- Interno y media mayor o igual que 3: Fortaleza.
- Interno y media menor que 3: Debilidad.
- Externo y media mayor o igual que 3: Oportunidad.
- Externo y media menor que 3: Amenaza.

Recomendación:

- `A — Adoptar`: todos los factores relevantes son fortalezas u oportunidades.
- `B — Adoptar con observaciones`: hay debilidades o amenazas opcionales.
- `C — Mejorar antes de adoptar`: hay debilidades o amenazas importantes o fundamentales.

La importancia de literatura se normaliza con resultados, citas, recencia y cantidad de subfactores. Los factores sin evidencia nueva conservan el valor anterior o la base académica. La importancia sugerida combina experto y literatura con una matriz GUIOS 4×4; Gemini solo puede justificar el valor resultante.

## Reportes y versionado

Las acciones documentales están separadas:

- **Generar reporte** crea inmediatamente `GeneratedReport` y lo incorpora a `/reportes/`.
- **Ver** abre la vista previa de esa versión.
- **Descargar PDF** renderiza y descarga esa misma versión; no crea registros adicionales.
- **Nueva versión PDF** crea una versión nueva únicamente mediante una solicitud explícita.

El PDF utiliza solamente información guardada en la evaluación. Incluye organización, software, resultado, recomendación, FODA, factores, subfactores, cabecera, versión y numeración de páginas.

Si cambia una decisión, un subfactor o se recalcula el resultado, las versiones anteriores quedan `INVALIDADO`. Se conservan como evidencia de auditoría, pero no pueden verse ni descargarse como vigentes.

Actualmente se guarda el registro y la identidad de la versión; el PDF se renderiza de forma determinista al descargarlo. El almacenamiento permanente del binario o una firma digital son extensiones opcionales.

## Pruebas y calidad

```powershell
python manage.py makemigrations --check
python manage.py migrate
python manage.py check
python manage.py test
npm run css:build
```

Las pruebas utilizan una base PostgreSQL temporal. Para una ejecución aislada con SQLite:

```powershell
python manage.py test --settings=config.settings_test
```

Las pruebas cubren autenticación, permisos, catálogo, comandos idempotentes, literatura con mocks, flujo de evaluación, cálculos, bloqueos, dashboard, resultados, generación/versionado de reportes, PDF, favicon y títulos principales.

## Estructura

- `config/`: configuración y URLs del proyecto.
- `apps/accounts/`: autenticación, perfiles y roles.
- `apps/catalog/`: catálogo, organizaciones y software.
- `apps/literature/`: fuentes, clientes, evidencias y métricas.
- `apps/evaluations/`: flujo GUIOS, snapshots, cálculos y resultados.
- `apps/reports/`: registro, vista previa, versionado y generación PDF.
- `templates/`: interfaz mediante Django Templates.
- `static/`: marca, Tailwind compilado y JavaScript.

## Extensiones opcionales

- Persistencia del archivo PDF exacto en almacenamiento local u objeto externo.
- Firma digital o identidad gráfica institucional proporcionada por la universidad.
- Envío controlado por correo.
- Registro de auditoría más detallado y exportaciones adicionales.
