# Registro de Cambios (Changelog)

Todas las modificaciones notables de este proyecto serán documentadas en este archivo.

El formato está basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.0.0/)
y este proyecto se adhiere a [Semantic Versioning](https://semver.org/lang/es/).

---

## [4.0.0] - 2026-12-09

### ✨ Añadido
- **Arquitectura Híbrida CLI + TUI (`bb` / `blackboard`):**
  - Ejecutar `bb` (o el lanzador) sin argumentos abre la **TUI interactiva completa** sin cambios.
  - Nuevo parser CLI completo ([`src/cli_parser.py`](src/cli_parser.py)) y motor headless no interactivo ([`src/cli_headless.py`](src/cli_headless.py)) sin prompts bloqueantes (`Confirm.ask` / `pause`), con salida estructurada **`--json`** pura en `stdout`, logs en `stderr` y códigos de salida semánticos (`0` OK, `1` Error, `2` `AUTH_EXPIRED`, `3` `NOT_FOUND`/`AMBIGUOUS_MATCH`, `4` `CONFIG_REQUIRED`, `5` `NETWORK_ERROR`).
  - Nuevos subcomandos: `bb status`, `bb login`, `bb logout`, `bb courses`, `bb sections`, `bb agenda --upcoming --days N`, **`bb announcements`** (comunicados de docentes sin sincronizar todo), `bb sync --all | --course --section`, `bb notebook`, `bb config show|institution|folder`, `bb open`.
  - **Resolución fuzzy sin tildes** de cursos y semanas (acepta códigos, prefijos o nombres parciales, devolviendo candidatos ante ambigüedad).
  - **Seguimiento delta en `sync`:** Distingue `new_files`, `existing_files_count` y `converted_md_files` en la respuesta JSON.
- **Motor de Auto-Actualización In-Place ([`src/updater.py`](src/updater.py)):**
  - Nuevo comando **`bb update [--check] [--force] [--json]`** y actualización interactiva in-place desde **`[u] update`** en la TUI.
  - Soporta los 3 modos de instalación (**ZIP Portable**, **Git Clone** y **Paquete Python**) con validación anti Zip-Slip, preservación estricta de `.session_data/`, `cuadernos/` y `.venv/`, reinstalación automática de dependencias si cambia `requirements.txt` y auto-refresco de skills instaladas.
- **Skill Operadora Global para Agentes de IA (`skills/blackboard-cli/SKILL.md`):**
  - Enseña a Antigravity, Claude Code, Cursor y Codex a operar `bb` de punta a punta (incluyendo manejo seguro de expiración de sesión SSO/2FA).
  - Nuevos comandos **`bb skill install --target antigravity|claude|agents|all`**, **`bb skill path`** y **`bb setup-path`** para registrar `bb` y `blackboard` globalmente en el `PATH`.
  - Prompt listo para copiar y pegar añadido al `README.md`.
- **Empaquetado estándar (`pyproject.toml`) y robustez interna:**
  - Soporte para `pip install -e .`, `uv tool install .` y `pipx`, con detección automática de almacenamiento portable vs `~/.blackboard-cli` (y variable `BLACKBOARD_HOME`).
  - Escritura atómica de archivos JSON (`atomic_write_json`) para configuración, cookies y caché de descargas.

### 🐛 Corregido
- **Lanzadores seguros para CLI y agentes:**
  - `BlackboardCLI-Windows.bat` ahora resuelve rutas con `%~dp0` y omite `mode con` y `pause` cuando recibe argumentos CLI, propagando el código de salida real.
  - `BlackboardCLI-macOS.command` y `BlackboardCLI-Linux.sh` corrigen la ruta del primer arranque (`src/cli.py`) y omiten secuencias de redimensionado en modo CLI.
- **Higiene de `stdout`:** Eliminado `force_terminal=True` forzado en `Console` y movidos errores de descarga de `ultra_client.py` y logs de `auth.py` a `stderr` en modo JSON.

---

## [3.2.0] - 2026-11-16

### ✨ Añadido
- **Carpeta Personalizada para Guardar/Actualizar Cuadernos (`[9] carpeta`):**
  - Nuevo comando interactivo `[9] carpeta` (`carpeta`, `ruta`, `ubicacion`) y argumento CLI para elegir dónde guardar o actualizar tus cuadernos en tu PC (por ejemplo, en el Escritorio).
  - **Detección automática de Escritorio y cuadernos movidos:** Identifica tu Escritorio real en Windows (incluyendo OneDrive), macOS y Linux, detectando si ya moviste allí tus cuadernos o carpetas de cursos para actualizarlos directamente sin volver a descargar archivos existentes.
  - **Selector visual nativo de carpetas:** Permite explorar y elegir cualquier directorio gráficamente con el explorador del sistema operativo (`tkinter.filedialog`).
  - **Soporte para arrastrar y soltar rutas:** Limpieza automática de comillas y prefijos (`& `) de PowerShell al arrastrar una carpeta a la terminal.
  - **Migración opcional y ruta visible:** Muestra la ruta activa en el encabezado de la aplicación y en `status`, y ofrece mover tus cuadernos actuales si eliges una carpeta vacía.
  - Nuevas pruebas unitarias en `tests/test_output_dir.py`.

---

## [3.1.1] - 2026-10-02

### 🐛 Corregido
- **Aislamiento Limpio de `gemini_notebook/`:**
  - Se corrigió la inclusión redundante de archivos `.md` de AnyDoc y `SKILL.md` dentro de `gemini_notebook/`.
  - Ahora `gemini_notebook/` contiene exclusivamente los materiales originales reales (PDF, PPTX, DOCX, XLSX, etc.) y documentos de lectura nativos de Blackboard, evitando duplicar contenido al importar en Google NotebookLM.
  - Limpieza automática de versiones `.md` de AnyDoc o `SKILL.md` residuales de exportaciones anteriores.

---

## [3.1.0] - 2026-10-01

### ✨ Añadido
- **Motor AnyDoc de Conversión a Markdown Integrado (`firecrawl-anydoc`):**
  - Conversión automática y ultrarrápida de documentos (`.pdf`, `.docx`, `.pptx`, `.xlsx`, `.csv`, etc.) a formato Markdown limpio (`.md`).
  - Coexistencia *side-by-side*: cada documento original conserva su gemelo `.md` adyacente en el mismo directorio del curso (`02_MATERIALES_Y_CLASES` y `00_INFORMACION_GENERAL`).
  - Motor Rust 100% local sin costos ni dependencias de APIs en la nube. Fallback silencioso y resiliente ante archivos no estándar o corruptos.
- **Generación Automática de Skills para Agentes IA (`SKILL.md`):**
  - Creación de `SKILL.md` y `.skills/estudio-curso/SKILL.md` con frontmatter YAML dentro de cada cuaderno de curso.
  - Instrucciones especializadas para Antigravity, Claude, ChatGPT, Gemini y Cursor que obligan al modelo a priorizar los archivos `.md` de AnyDoc, ahorrando más del 90% de ventana de contexto en consultas.
  - Mapeo de reglas para exámenes (`agenda_evaluaciones.md`), sílabo oficial y temarios por semana.
  - Generación de `SKILL.md` maestro en la raíz de `cuadernos/` (`.skills/estudio-semestre/SKILL.md`) coordinado con `RESUMEN_SEMESTRE_IA.md`.
  - Instrucciones integradas en la skill para convertir nuevos archivos al vuelo con AnyDoc en Python (`import anydoc; anydoc.to_markdown(...)`).

---

## [3.0.0] - 2026-09-30

### ✨ Añadido
- **Control Híbrido y Motor de UI Desacoplado (`src/terminal_ui.py`):**
  - Navegación instantánea por teclado con flechas `[▲/▼]` con rotación cíclica suave (*wrap-around*) y selección con `Enter`.
  - Buffer de texto simultáneo en tiempo real: teclea números o comandos (`sync`, `o`, `status`, etc.) con borrado `Backspace`, viendo cómo el cursor salta a la opción en vivo.
  - Mecanismo de resiliencia con fallback automático en entornos no interactivos o pipes (`sys.stdin.isatty() == False`) recurriendo a `Prompt.ask()`.
  - Barra de tips didácticos rotativos en español al pie de los menús para enseñar trucos del programa y flujos de estudio con IA.
  - Experiencia unificada de `hybrid_select` en el Menú Principal, Selector de Cursos, Selector de Semanas, Selector de Universidad y Exportador a Gemini Notebook.
- **Tamaño de Ventana Óptimo por Defecto (120x40):**
  - Auto-ajuste de consola a 120 columnas por 40 líneas para mostrar el banner ASCII en paralelo sin scroll vertical.
- **Accesos Rápidos de Sistema (`[o]`, `[g]`, `[w]`):**
  - `[o]` / `abrir`: Abre la carpeta de cuadernos en el Explorador de Windows o Finder de Mac mediante la nueva utilidad `open_in_file_manager` en `src/config.py`.
  - `[g]` / `gemini`: Acceso rápido a las notas optimizadas para arrastrar a Google NotebookLM con tips interactivos.
  - `[w]` / `web`: Abre directamente el aula virtual de la universidad activa en el navegador web habitual.
- **Suite de Pruebas Unitarias de UI (`tests/test_terminal_ui.py`):**
  - Cobertura completa de lectura de eventos de teclado, wrap-around de flechas, limpieza de buffer, edición por backspace, fallback TTY y apertura en gestor de archivos.
- **Notificación y actualizador de versión integrado:**
  - Consulta automática no bloqueante de lanzamientos en GitHub (`https://github.com/jwd3t/Blackboard-CLI/releases/`).
  - Si existe una versión más reciente, se muestra un aviso destacado `[u] ✨ update` ubicado inmediatamente debajo de `[0] exit` en el menú interactivo y en la barra de subtítulo.
  - El comando `update` (o presionar `u`) muestra los detalles de la nueva versión y abre automáticamente la página oficial de releases en el navegador predeterminado.
  - Diagnóstico (`cmd_status`) enriquecido con el estado de la versión (`(Al día)` o `(¡Nueva versión disponible!)`).
  - Caché local con TTL (`.session_data/update_check.json`) y timeout seguro (2s) para garantizar velocidad instantánea en la interfaz.
- **Estandarización de confirmaciones en español (`s/n`):**
  - Nueva clase `SpanishConfirm` para Rich que estandariza todas las preguntas de confirmación del programa en `[s/n] (s):` o `[s/n] (n):`.
  - Acepta de forma natural y tolerante respuestas como `s`, `si`, `sí`, `y`, `yes`, `n`, `no`.
  - Soluciona inconsistencias donde algunos menús o prompts solicitaban confirmar con `Y` y otros con `S`.
- **Soporte Multi-Institución y Genérico:**
  - Soporte nativo preconfigurado para múltiples universidades e institutos: **UPC** (`aulavirtual.upc.edu.pe`), **UCV** (`ucv.blackboard.com`), **UPN** (`upn.blackboard.com`) y **SENATI** (`senati.blackboard.com`).
  - Detección de atajos y dominios de SENATI (`senati`, `senati.pe`, `aulavirtual.senati.edu.pe`).
  - Soporte genérico para **cualquier servidor Blackboard Learn / Ultra**: permite ingresar la URL de cualquier institución y valida automáticamente la compatibilidad con los endpoints de Blackboard Learn REST API (`/learn/api/public/v1/system/version`).
- **Resiliencia de navegador con fallback automático (Fix `spawn UNKNOWN`):**
  - Nuevo lanzador de navegador en cascada: si Chromium es bloqueado por antivirus o falla con `spawn UNKNOWN`, detecta y utiliza de inmediato **Microsoft Edge** (`channel="msedge"`) o **Google Chrome** (`channel="chrome"`) preinstalados en Windows.
  - Protección ante cierres inesperados de la ventana del navegador sin interrumpir ni crashear el programa.
- **Aislamiento completo de sesiones por universidad:**
  - Cookies persistentes separadas por institución (`cookies_upc.json`, `cookies_senati.json`, etc.) y perfiles de navegador independientes (`browser_upc/`, `browser_senati/`).
  - Cambiar de universidad no cierra la sesión ni invalida las credenciales de las otras.
  - Caché de descargas independiente por institución (`downloads_cache_<inst>.json`).
- **Selector interactivo de institución:**
  - Nueva opción en el menú interactivo `[8] institucion` y argumento CLI `institucion` para alternar de manera fluida entre instituciones o configurar una URL personalizada.
- **Headers y diagnóstico dinámicos:**
  - El banner, barra de estado y tabla de diagnóstico reflejan el nombre de la institución activa, URL base y color temático.
- **Reorganización modular limpia (`src/` y `tests/`):**
  - Todo el código fuente (`cli.py`, `auth.py`, `config.py`, `organizer.py`, `ultra_client.py`, `requirements.txt`) se agrupó dentro de la carpeta `src/`.
  - Las pruebas unitarias se estructuraron dentro del directorio `tests/`.
  - La raíz del proyecto y el paquete descargable ZIP quedan despejados visualmente con los ejecutables y documentación destacados (`BlackboardCLI-Windows.bat`, etc.), sin archivos de código dispersos.
- **Inyección de dependencias y desacoplamiento (SOLID):**
  - `UltraClient` y `CourseNotebookOrganizer` ahora permiten inyectar URLs base, rutas de caché y directorios de salida arbitrarios.
- **Retrocompatibilidad transparente:**
  - Detección automática y migración de sesiones existentes de la versión 2.x (`cookies.json` y `downloads_cache.json`).

## [2.2.0] - 2026-09-25

### ✨ Añadido
- **Exportación unificada para Gemini Notebook / NotebookLM:** Nuevo comando `notebook` que genera una carpeta plana (`gemini_notebook/`) con todos los archivos de estudio ordenados cronológicamente (`uX_sXX_YY_archivo.ext`) listos para ser arrastrados a Gemini.

## [2.1.1] - 2026-09-24

### ✨ Añadido
- **Verificación previa en disco:** Antes de emitir cualquier petición de red o mostrar el spinner de descarga, se comprueba si el archivo ya existe físicamente en disco y tiene un tamaño válido (`> 0 bytes`).
- **Caché persistente de descargas:** Nuevo archivo de caché local (`.session_data/downloads_cache.json`) que mapea URLs de Blackboard Ultra a sus nombres de archivo reales, evitando consultas HTTP innecesarias.
- **Diferenciación visual en consola:**
  - `⚡` *(color atenuado)* para recursos que ya estaban descargados previamente y al día (`ya descargado`).
  - `💾` *(color brillante)* para nuevos archivos descargados.
- **Rutas de origen en consola (Breadcrumbs):** Los logs ahora muestran la jerarquía de carpetas/semanas de origen (`format_display_path`), ej: `Semana 5 _ Storage › Recursos de aprendizaje ➔ archivo.pdf`.
- **Barra de progreso interactiva:** Integración de `Rich.Progress` con spinner animado, barra de progreso gráfica y contador de tiempo transcurrido en sincronizaciones por curso y sección.
- **Lanzadores descriptivos por plataforma:** Se renombraron los scripts de inicio genéricos a `BlackboardCLI-v{VERSION}-{Plataforma}`:
  - `BlackboardCLI-v2.1.1-Windows.bat` *(Windows)*
  - `BlackboardCLI-v2.1.1-macOS.command` *(macOS)*
  - `BlackboardCLI-v2.1.1-Linux.sh` *(Linux)*
- **Soporte multiplataforma completo:** Detección automática de Python 3.10+, creación de entorno virtual `.venv` aislado e instalación desatendida de dependencias y Playwright Chromium tanto en macOS/Linux como en Windows.
- **Salida elegante con `Ctrl+C`:** La interrupción por teclado (`KeyboardInterrupt`) en `cli.py` ahora muestra una despedida amigable y sale limpiamente sin mostrar trazas de error de Python.
- **Empaquetado inteligente:** `package.py` ahora empaqueta dinámicamente según la versión actual, incluyendo automáticamente el `CHANGELOG.md` y los lanzadores de cada plataforma.
- **Limpieza de sistema en Git:** Se agregaron `.DS_Store` y `Thumbs.db` al `.gitignore` para evitar archivos temporales generados por Finder (macOS) y el explorador de Windows.

### ⚡ Rendimiento
- **0 peticiones redundantes:** La resincronización de un curso con materiales ya descargados pasa de tomar ~30 segundos a menos de 1 segundo, eliminando tráfico innecesario hacia los servidores de Blackboard.
- **Normalización canónica de URLs:** Unificación y limpieza de entidades HTML (`&amp;` a `&`) y parámetros de consulta para evitar duplicidad de solicitudes en enlaces embebidos de `bbcswebdav`.

### 🐛 Corregido
- **Duplicidad de logs y descargas por documento:** Solucionado el problema donde archivos como PDFs y Word se imprimían hasta 3 veces consecutivas debido a los bloques hijos internos de documentos Ultra (`ultradocumentbody`).
- **Descargas incompletas:** Detección de archivos corruptos o de 0 bytes para forzar su re-descarga limpia si fueron interrumpidos previamente.

---

## [2.0.0] - 2026-09-22

> 💡 **Nota del desarrollador: El mito de la v1.0.0 y por qué arrancamos en la 2.0.0**  
> La versión 1.0.0 existió... pero era fea con ganas: una terminal en blanco y negro sin piedad que descargaba absolutamente todo el semestre a la fuerza sin darte a elegir nada.  
> En un ataque de inspiración (y cafeína), se rehizo todo el mismo día: interfaz visual pro con su logo, radar de evaluaciones, menús interactivos y la opción de elegir qué curso o semana descargar.  
> ¿El resultado? La v1.0.0 se convirtió oficialmente en *lost media* el mismísimo día de su creación, porque el proyecto saltó de 1.0 a 2.0 en cuestión de horas. No quedó de otra que inaugurar el primer commit directamente como `v2.0.0`. 🚀

### ✨ Lanzamiento Inicial v2.0
- **Cuadernos de Estudio para IA:** Estructuración automática de todo el contenido académico en carpetas organizadas y archivos Markdown listos para ser consumidos por modelos de IA (Claude, ChatGPT, Antigravity, Gemini).
- **Inicio de sesión interactivo:** Autenticación segura mediante navegador automatizado con Playwright Chromium y guardado de cookies locales en `.session_data/`.
- **Radar de evaluaciones:** Extracción y compilación automática de fechas de entrega, exámenes parciales/finales y rúbricas en `01_EVALUACIONES_Y_EXAMENES/agenda_evaluaciones.md`.
- **Resumen general del ciclo:** Generación del archivo maestro `RESUMEN_SEMESTRE_IA.md` con el índice integral de asignaturas, evaluaciones pendientes y rutas de materiales.
- **Empaquetado seguro (`package`):** Generador de archivos ZIP para compartir el proyecto sin incluir credenciales privadas, cookies ni materiales descargados.
- **Lanzador automático en Windows:** Script `run.bat` con resolución de alias de Microsoft Store, creación automática de `.venv` e instalación de dependencias.

---

[2.1.1]: https://github.com/jwd3t/Blackboard-CLI/compare/2.0.0...2.1.1
[2.0.0]: https://github.com/jwd3t/Blackboard-CLI/releases/tag/2.0.0
