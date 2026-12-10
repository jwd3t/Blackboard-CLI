---
name: blackboard-cli
description: "Opera Blackboard CLI (comando `bb` / `blackboard`) para sincronizar cursos, descargar materiales de Blackboard Ultra con conversión automática a Markdown (AnyDoc), consultar exámenes/agenda, leer anuncios de profesores, exportar a NotebookLM y actualizar la herramienta sin intervención manual."
---

# 🎓 Skill Operadora: Blackboard CLI (`bb`)

Usa esta skill cuando el usuario pida consultar, descargar, actualizar o resumir información de su **aula virtual Blackboard Ultra** (UPC, UCV, UPN, SENATI o universidad personalizada): cursos, diapositivas, semanas, exámenes, entregas, anuncios del profesor o NotebookLM.

---

## 1. Cómo invocar el comando `bb`

Prioridad de invocación:
1. Primero prueba directamente `bb --version` (o `blackboard --version`).
2. Si `bb` aún no está en el `PATH`, busca la carpeta donde el usuario tiene Blackboard CLI y ejecuta su entorno virtual:
   - Windows: `<ruta>\.venv\Scripts\python.exe <ruta>\src\cli.py <args>`
   - macOS/Linux: `<ruta>/.venv/bin/python <ruta>/src/cli.py <args>`
   - (Puedes ofrecerle al usuario ejecutar `bb setup-path` una sola vez para dejar `bb` disponible globalmente).

**Regla estricta para agentes de IA:**
- Pasa **siempre `--json`** en cada subcomando para recibir salida estructurada limpia en `stdout` sin códigos ANSI ni bloqueos.
- Nunca ejecutes `bb` sin subcomandos (eso abre la TUI interactiva pensada para humanos).

---

## 2. Protocolo Pre-Flight y Manejo de Autenticación (SSO / 2FA)

Antes de descargar o consultar cursos, verifica el estado:

```bash
bb status --json
```

Interpreta el resultado y los códigos de salida semánticos:
- **`0`**: Éxito.
- **`2` (`AUTH_EXPIRED`)**: La sesión institucional expiró o no se ha iniciado sesión.
  - **Nunca intentes adivinar contraseñas ni evadir el 2FA.**
  - Avisa al usuario: *"Tu sesión de Blackboard expiró (requiere login institucional / 2FA)."*
  - Con su permiso, ejecuta `bb login --json` (esto abre la ventana del navegador para que el usuario complete su 2FA y devuelve `{"ok": true}` apenas Blackboard valida las cookies) y luego retoma automáticamente la tarea original.
- **`3` (`NOT_FOUND` o `AMBIGUOUS_MATCH`)**: El JSON incluye `"candidates"` con los cursos o secciones reales disponibles; usa el nombre o código exacto del candidato correcto sin adivinar.
- **`4` (`CONFIG_REQUIRED`)**: No hay institución configurada. Pregunta al usuario su universidad (`upc`, `ucv`, `upn`, `senati` o URL personalizada) y ejecuta `bb config institution --set <id> --json`.
- **`5` (`NETWORK_ERROR`)**: Error de red o Blackboard temporalmente caído; informa al usuario.

---

## 3. Recetas de Un Comando por Solicitud del Usuario

### A. "Sácame todo de Blackboard" / "Actualiza todos mis cuadernos"
```bash
bb sync --all --json
```
- Al terminar, revisa el JSON:
  - `data.master_summary_md` (`RESUMEN_SEMESTRE_IA.md`)
  - `data.courses[].new_files` (archivos recién descargados hoy)
  - `data.courses[].converted_md_files` (versiones Markdown limpias generadas con AnyDoc)
- Informa al estudiante qué archivos nuevos llegaron y enlaza/resume lo más relevante.

### B. "Descarga o actualiza solo [Curso] (opcional: [Semana])"
```bash
bb sync --course "<nombre o código>" --json
bb sync --course "<nombre o código>" --section "Semana 5" --json
```
- Acepta nombres parciales sin tildes (ej. `"moviles"`, `"calculo"`, `"1ACC0238"`).
- Si no sabes el nombre exacto de las unidades/semanas, consulta antes:
  ```bash
  bb sections --course "<nombre o código>" --json
  ```

### C. "¿Qué exámenes, prácticas o entregas tengo pronto?"
```bash
bb agenda --upcoming --days 14 --json
```
- Opcional: `--course "<curso>"` para filtrar por asignatura.
- El JSON incluye fechas formateadas, puntaje y **descripciones/temarios completos**.

### D. "¿Publicó algún anuncio el profesor?"
```bash
bb announcements --limit 10 --json
bb announcements --course "<curso>" --limit 5 --json
```

### E. "Prepárame los archivos para NotebookLM"
```bash
bb notebook --course "<curso>" --json
# o todos los cursos:
bb notebook --all --json
```
- También puedes combinarlo al sincronizar con `bb sync --all --notebook --json`.

### F. Cambiar dónde se guardan los cuadernos (ej. Escritorio)
```bash
bb config folder --desktop --json
bb config folder --set "C:\ruta\a\tu\carpeta" --json
```

### G. Actualizar Blackboard CLI a la última versión
```bash
bb update --check --json
bb update --json
```
- Actualiza in-place desde GitHub Releases sin borrar cookies (`.session_data/`), cuadernos ni `.venv`, y refresca automáticamente esta skill.

---

## 4. Regla de Oro Después de Sincronizar (AnyDoc `.md`)

Una vez descargados los materiales en `output_dir`:
1. Respeta también el `SKILL.md` que existe dentro de cada carpeta de curso (`<output_dir>/<curso>/SKILL.md`).
2. **Lee prioritariamente los archivos `.md` complementarios generados por AnyDoc** (conviven junto al `.pdf`, `.pptx`, `.docx`, `.xlsx`) para ahorrar >90% de tokens y responder con máxima precisión.
3. Para dudas sobre exámenes y fórmulas de notas, consulta `01_EVALUACIONES_Y_EXAMENES/agenda_evaluaciones.md` y el sílabo en `00_INFORMACION_GENERAL/`.
