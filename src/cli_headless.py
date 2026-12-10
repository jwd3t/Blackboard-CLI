"""
Motor CLI headless (no interactivo) para Blackboard CLI.
Diseñado para agentes de IA (Antigravity, Claude Code, Cursor, Codex) y automatización:
- Cero prompts bloqueantes (nunca lee stdin).
- Salida JSON pura en stdout con --json (logs/progreso en stderr).
- Códigos de salida semánticos (0=OK, 1=Error, 2=Auth expirada, 3=No encontrado/Ambiguo, 4=Sin configurar, 5=Red).
"""
from __future__ import annotations

import json
import sys
import webbrowser
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from dateutil import parser as date_parser

from auth import interactive_login, logout, verify_session
from config import (
    DEFAULT_INSTITUTIONS,
    DEFAULT_OUTPUT_DIR,
    SESSION_DIR,
    VERSION,
    clean_user_path,
    detect_course_folders,
    get_active_institution,
    get_base_url,
    get_cookies_file,
    get_desktop_dir,
    get_operator_skill_source,
    get_output_dir,
    install_operator_skill,
    install_user_path_shim,
    is_institution_configured,
    normalize_text,
    open_in_file_manager,
    set_active_institution,
    set_output_dir,
    validate_blackboard_url,
)
from organizer import (
    CourseNotebookOrganizer,
    format_date,
    generate_gemini_notebook,
    parse_week_number,
)
from ultra_client import UltraClient
from updater import detect_install_mode, fetch_latest_release, perform_self_update

# Códigos de salida semánticos
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_AUTH_REQUIRED = 2
EXIT_NOT_FOUND = 3
EXIT_CONFIG_REQUIRED = 4
EXIT_NETWORK_ERROR = 5


def _clean_course_name(name: str) -> str:
    return (name or "").replace(" - Virtual", "").replace(" - Presencial", "").strip()


def _serialize_course(c: dict) -> dict:
    raw_name = c.get("name", "Sin nombre")
    modality = "Virtual" if "Virtual" in raw_name else "Presencial"
    return {
        "id": c.get("id", ""),
        "code": c.get("course_id", ""),
        "name": _clean_course_name(raw_name),
        "raw_name": raw_name,
        "modality": modality,
    }


def _print_json(payload: dict) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2), flush=True)


def emit_ok(command: str, data: Any, as_json: bool, plain_lines: list[str] | None = None) -> int:
    if as_json:
        inst = get_active_institution()
        _print_json({
            "ok": True,
            "command": command,
            "version": VERSION,
            "institution": inst.get("id", "upc"),
            "output_dir": str(get_output_dir()),
            "data": data,
        })
    elif plain_lines:
        for line in plain_lines:
            print(line, flush=True)
    return EXIT_OK


def emit_error(
    command: str,
    error_code: str,
    message: str,
    exit_code: int,
    as_json: bool,
    *,
    hint: str = "",
    extra: dict | None = None,
) -> int:
    if as_json:
        payload: dict[str, Any] = {
            "ok": False,
            "command": command,
            "version": VERSION,
            "error_code": error_code,
            "message": message,
        }
        if hint:
            payload["hint"] = hint
        if extra:
            payload.update(extra)
        _print_json(payload)
    else:
        print(f"Error [{error_code}]: {message}", file=sys.stderr, flush=True)
        if hint:
            print(f"Sugerencia: {hint}", file=sys.stderr, flush=True)
    return exit_code


def _require_configured_and_auth(command: str, as_json: bool) -> tuple[dict | None, int | None]:
    if not is_institution_configured():
        code = emit_error(
            command,
            "CONFIG_REQUIRED",
            "No hay ninguna universidad configurada todavía.",
            EXIT_CONFIG_REQUIRED,
            as_json,
            hint="Ejecuta: bb config institution --set upc (o ucv, upn, senati, custom --url <URL>)",
        )
        return None, code

    user = verify_session()
    if not user:
        inst = get_active_institution()
        short = inst.get("short_name", "Blackboard")
        code = emit_error(
            command,
            "AUTH_EXPIRED",
            f"Sesión no iniciada o expirada para {short}. Requiere autenticación humana (SSO/2FA).",
            EXIT_AUTH_REQUIRED,
            as_json,
            hint="Ejecuta 'bb login' (o 'bb login --json') para abrir el navegador y completar el inicio de sesión.",
        )
        return None, code
    return user, None


def resolve_course(courses: list[dict], query: str) -> tuple[dict | None, str | None, list[dict]]:
    """
    Resuelve un curso a partir de su ID interno, código, prefijo de código o nombre (sin tildes).
    Retorna (curso, error_code, candidatos).
    """
    q_raw = (query or "").strip()
    q_norm = normalize_text(q_raw)
    if not q_norm:
        return None, "NOT_FOUND", courses

    # 1. Exact internal id
    for c in courses:
        if c.get("id", "") == q_raw:
            return c, None, []

    # 2. Exact course_id (code)
    exact_code = [c for c in courses if normalize_text(c.get("course_id", "")) == q_norm]
    if len(exact_code) == 1:
        return exact_code[0], None, []

    # 3. Prefix on course_id (e.g. '1ACC0238' -> '1ACC0238-2620-4948')
    prefix_code = [c for c in courses if normalize_text(c.get("course_id", "")).startswith(q_norm)]
    if len(prefix_code) == 1:
        return prefix_code[0], None, []

    # 4. Exact clean name
    exact_name = [c for c in courses if normalize_text(_clean_course_name(c.get("name", ""))) == q_norm]
    if len(exact_name) == 1:
        return exact_name[0], None, []

    # 5. Substring in clean name or course_id
    sub_matches = [
        c for c in courses
        if q_norm in normalize_text(_clean_course_name(c.get("name", "")))
        or q_norm in normalize_text(c.get("course_id", ""))
    ]
    if len(sub_matches) == 1:
        return sub_matches[0], None, []
    if len(sub_matches) > 1:
        return None, "AMBIGUOUS_MATCH", sub_matches

    return None, "NOT_FOUND", courses


def resolve_section(sections: list[dict], query: str) -> tuple[dict | None, str | None, list[dict]]:
    """Resuelve una unidad o semana dentro de un curso usando coincidencia exacta, subcadena o número de semana."""
    q_raw = (query or "").strip()
    q_norm = normalize_text(q_raw)
    if not q_norm:
        return None, "NOT_FOUND", sections

    for s in sections:
        if s.get("id", "") == q_raw:
            return s, None, []

    exact_title = [s for s in sections if normalize_text(s.get("title", "")) == q_norm]
    if len(exact_title) == 1:
        return exact_title[0], None, []

    sub_matches = [
        s for s in sections
        if q_norm in normalize_text(s.get("title", ""))
        or q_norm in normalize_text(f"{s.get('parent_title', '')} {s.get('title', '')}")
    ]
    if len(sub_matches) == 1:
        return sub_matches[0], None, []
    if len(sub_matches) > 1:
        return None, "AMBIGUOUS_MATCH", sub_matches

    # Coincidencia por número de semana (ej. "s5", "semana 5", "5")
    q_week = parse_week_number(q_raw)
    if q_week is None and q_raw.isdigit():
        q_week = int(q_raw)
    if q_week is not None:
        wk_matches = [s for s in sections if parse_week_number(s.get("title", "")) == q_week]
        if len(wk_matches) == 1:
            return wk_matches[0], None, []
        if len(wk_matches) > 1:
            return None, "AMBIGUOUS_MATCH", wk_matches

    return None, "NOT_FOUND", sections


def handle_status(args) -> int:
    as_json = bool(getattr(args, "json", False))
    configured = is_institution_configured()
    inst = get_active_institution()
    out_dir = get_output_dir()
    local_courses = [p.name for p in detect_course_folders(out_dir)] if out_dir.exists() else []
    user = verify_session() if configured else None

    user_data = None
    if user:
        full_name = f"{user.get('name', {}).get('given', '')} {user.get('name', {}).get('family', '')}".strip()
        user_data = {
            "id": user.get("id", ""),
            "name": full_name or user.get("userName", ""),
            "student_id": user.get("studentId") or user.get("userName", ""),
        }

    data = {
        "authenticated": bool(user),
        "institution_configured": configured,
        "institution": {
            "id": inst.get("id", ""),
            "name": inst.get("name", ""),
            "short_name": inst.get("short_name", ""),
            "base_url": get_base_url(),
        },
        "user": user_data,
        "output_dir": str(out_dir),
        "is_custom_output_dir": out_dir.resolve() != DEFAULT_OUTPUT_DIR.resolve(),
        "local_courses_count": len(local_courses),
        "local_courses": local_courses,
        "install_mode": detect_install_mode(),
        "session_dir": str(SESSION_DIR),
        "cookies_file": str(get_cookies_file()),
        "operator_skill_source": str(get_operator_skill_source() or ""),
    }

    lines = [
        f"Blackboard CLI v{VERSION} ({data['install_mode']})",
        f"Estado: {'Conectado' if user else 'Sesión inactiva / expirada'}",
        f"Institución: {inst.get('name', 'N/A')} ({get_base_url()})",
        f"Estudiante: {user_data['name']} ({user_data['student_id']})" if user_data else "Estudiante: -",
        f"Cuadernos: {out_dir} ({len(local_courses)} cursos locales)",
    ]
    return emit_ok("status", data, as_json, lines)


def handle_login(args) -> int:
    as_json = bool(getattr(args, "json", False))
    timeout = int(getattr(args, "timeout", 180) or 180)
    if not is_institution_configured():
        return emit_error(
            "login",
            "CONFIG_REQUIRED",
            "No hay universidad configurada.",
            EXIT_CONFIG_REQUIRED,
            as_json,
            hint="Ejecuta primero: bb config institution --set upc",
        )

    ok = interactive_login(timeout_seconds=timeout, quiet=False, log_to_stderr=as_json)
    if not ok:
        return emit_error(
            "login",
            "LOGIN_FAILED",
            "No se completó el inicio de sesión (tiempo agotado o navegador cerrado).",
            EXIT_AUTH_REQUIRED,
            as_json,
        )

    user = verify_session()
    if not user:
        return emit_error(
            "login",
            "AUTH_VALIDATION_FAILED",
            "Se guardaron las cookies pero Blackboard aún no valida la sesión activa.",
            EXIT_AUTH_REQUIRED,
            as_json,
        )

    full_name = f"{user.get('name', {}).get('given', '')} {user.get('name', {}).get('family', '')}".strip()
    data = {
        "authenticated": True,
        "user": {
            "id": user.get("id", ""),
            "name": full_name or user.get("userName", ""),
            "student_id": user.get("studentId") or user.get("userName", ""),
        },
    }
    return emit_ok("login", data, as_json, [f"Sesión iniciada correctamente para {data['user']['name']}."])


def handle_logout(args) -> int:
    as_json = bool(getattr(args, "json", False))
    inst = get_active_institution()
    ok = logout()
    if not ok:
        return emit_error("logout", "LOGOUT_FAILED", "No se pudieron eliminar las credenciales.", EXIT_ERROR, as_json)
    return emit_ok(
        "logout",
        {"logged_out": True, "institution": inst.get("id", "")},
        as_json,
        [f"Sesión de {inst.get('short_name', 'Blackboard')} cerrada."],
    )


def handle_courses(args) -> int:
    as_json = bool(getattr(args, "json", False))
    _, err = _require_configured_and_auth("courses", as_json)
    if err is not None:
        return err

    try:
        client = UltraClient()
        courses = client.get_courses()
    except Exception as e:
        return emit_error("courses", "NETWORK_ERROR", f"Error al consultar cursos: {e}", EXIT_NETWORK_ERROR, as_json)

    serialized = [_serialize_course(c) for c in courses]
    lines = [f"[{c['code']}] {c['name']} ({c['modality']}) [id={c['id']}]" for c in serialized]
    if not lines:
        lines = ["No se encontraron cursos activos."]
    return emit_ok("courses", {"count": len(serialized), "courses": serialized}, as_json, lines)


def handle_sections(args) -> int:
    as_json = bool(getattr(args, "json", False))
    _, err = _require_configured_and_auth("sections", as_json)
    if err is not None:
        return err

    try:
        client = UltraClient()
        courses = client.get_courses()
    except Exception as e:
        return emit_error("sections", "NETWORK_ERROR", f"Error al consultar cursos: {e}", EXIT_NETWORK_ERROR, as_json)

    course, match_err, candidates = resolve_course(courses, args.course)
    if match_err:
        return emit_error(
            "sections",
            match_err,
            f"No se pudo resolver de forma única el curso '{args.course}'.",
            EXIT_NOT_FOUND,
            as_json,
            hint="Usa el código o nombre exacto de uno de los cursos disponibles.",
            extra={"candidates": [_serialize_course(c) for c in candidates]},
        )

    try:
        sections = client.get_course_sections(course["id"])
    except Exception as e:
        return emit_error("sections", "NETWORK_ERROR", f"Error al consultar secciones: {e}", EXIT_NETWORK_ERROR, as_json)

    c_ser = _serialize_course(course)
    lines = [f"Curso: [{c_ser['code']}] {c_ser['name']}"]
    for s in sections:
        prefix = "  - " if s.get("level", 0) > 0 else "* "
        lines.append(f"{prefix}{s.get('title', '')} [id={s.get('id', '')}]")
    if len(sections) == 0:
        lines.append("No se encontraron unidades o semanas individuales.")
    return emit_ok("sections", {"course": c_ser, "count": len(sections), "sections": sections}, as_json, lines)


def handle_agenda(args) -> int:
    as_json = bool(getattr(args, "json", False))
    _, err = _require_configured_and_auth("agenda", as_json)
    if err is not None:
        return err

    try:
        client = UltraClient()
        courses = client.get_courses()
    except Exception as e:
        return emit_error("agenda", "NETWORK_ERROR", f"Error al consultar cursos: {e}", EXIT_NETWORK_ERROR, as_json)

    target_courses = courses
    if getattr(args, "course", None):
        course, match_err, candidates = resolve_course(courses, args.course)
        if match_err:
            return emit_error(
                "agenda",
                match_err,
                f"No se pudo resolver el curso '{args.course}'.",
                EXIT_NOT_FOUND,
                as_json,
                extra={"candidates": [_serialize_course(c) for c in candidates]},
            )
        target_courses = [course]

    all_evals = []
    try:
        for c in target_courses:
            c_clean = _clean_course_name(c.get("name", ""))
            for ev in client.get_course_evaluations(c["id"]):
                ev_copy = dict(ev)
                ev_copy["course_id"] = c.get("id", "")
                ev_copy["course_code"] = c.get("course_id", "")
                ev_copy["course_name"] = c_clean
                ev_copy["due_formatted"] = format_date(ev.get("due_date"))
                all_evals.append(ev_copy)
    except Exception as e:
        return emit_error("agenda", "NETWORK_ERROR", f"Error al consultar evaluaciones: {e}", EXIT_NETWORK_ERROR, as_json)

    upcoming_only = bool(getattr(args, "upcoming", False))
    days = getattr(args, "days", None)
    now_utc = datetime.now(timezone.utc)

    filtered = []
    for ev in all_evals:
        due_raw = ev.get("due_date")
        if upcoming_only or days is not None:
            if not due_raw or due_raw == "Por definir":
                continue
            try:
                dt = date_parser.parse(due_raw)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                if upcoming_only and dt < now_utc:
                    continue
                if days is not None:
                    if dt < now_utc or dt > now_utc + timedelta(days=days):
                        continue
            except Exception:
                continue
        filtered.append(ev)

    filtered.sort(key=lambda x: x.get("due_date") or "9999")
    lines = [
        f"{ev['due_formatted']} | [{ev['course_code']}] {ev['course_name']} | {ev.get('title', '')}"
        for ev in filtered
    ]
    if not lines:
        lines = ["No hay evaluaciones que coincidan con el filtro."]
    return emit_ok("agenda", {"count": len(filtered), "evaluations": filtered}, as_json, lines)


def handle_announcements(args) -> int:
    as_json = bool(getattr(args, "json", False))
    _, err = _require_configured_and_auth("announcements", as_json)
    if err is not None:
        return err

    try:
        client = UltraClient()
        courses = client.get_courses()
    except Exception as e:
        return emit_error("announcements", "NETWORK_ERROR", f"Error al consultar cursos: {e}", EXIT_NETWORK_ERROR, as_json)

    target_courses = courses
    if getattr(args, "course", None):
        course, match_err, candidates = resolve_course(courses, args.course)
        if match_err:
            return emit_error(
                "announcements",
                match_err,
                f"No se pudo resolver el curso '{args.course}'.",
                EXIT_NOT_FOUND,
                as_json,
                extra={"candidates": [_serialize_course(c) for c in candidates]},
            )
        target_courses = [course]

    limit = getattr(args, "limit", None)
    items = []
    try:
        for c in target_courses:
            c_clean = _clean_course_name(c.get("name", ""))
            for ann in client.get_course_announcements(c["id"]):
                ann_copy = dict(ann)
                ann_copy["course_id"] = c.get("id", "")
                ann_copy["course_code"] = c.get("course_id", "")
                ann_copy["course_name"] = c_clean
                ann_copy["created_formatted"] = format_date(ann.get("created"))
                items.append(ann_copy)
    except Exception as e:
        return emit_error("announcements", "NETWORK_ERROR", f"Error al consultar anuncios: {e}", EXIT_NETWORK_ERROR, as_json)

    items.sort(key=lambda x: x.get("created") or "", reverse=True)
    if limit is not None and limit > 0:
        items = items[:limit]

    lines = [
        f"[{a['created_formatted']}] {a['course_name']} - {a.get('title', '')}"
        for a in items
    ]
    if not lines:
        lines = ["No se encontraron anuncios."]
    return emit_ok("announcements", {"count": len(items), "announcements": items}, as_json, lines)


def _format_sync_course_result(c_info: dict, gemini_count: int = 0) -> dict:
    return {
        "id": c_info.get("id", ""),
        "code": c_info.get("code", ""),
        "name": _clean_course_name(c_info.get("name", "")),
        "dir": c_info.get("dir", ""),
        "notebook_md": c_info.get("notebook_md", ""),
        "skill_md": c_info.get("skill_md", ""),
        "files_count": c_info.get("files_count", 0),
        "new_files": c_info.get("new_files", []),
        "existing_files_count": len(c_info.get("existing_files", [])),
        "converted_md_files": c_info.get("converted_md_files", []),
        "evaluations_count": len(c_info.get("evaluations", [])),
        "announcements_count": c_info.get("announcements_count", 0),
        "gemini_notebook_files": gemini_count,
    }


def handle_sync(args) -> int:
    as_json = bool(getattr(args, "json", False))
    sync_all = bool(getattr(args, "all", False))
    course_query = getattr(args, "course", None)
    section_query = getattr(args, "section", None)

    if not sync_all and not course_query:
        return emit_error(
            "sync",
            "INVALID_ARGS",
            "Debes especificar --all o --course <nombre/código> en modo CLI.",
            EXIT_ERROR,
            as_json,
            hint="Ejemplos: 'bb sync --all --json' o 'bb sync --course \"Redes\" --section \"Semana 5\" --json'",
        )

    if section_query and sync_all:
        return emit_error(
            "sync",
            "INVALID_ARGS",
            "No puedes combinar --all con --section.",
            EXIT_ERROR,
            as_json,
            hint="Usa --course <nombre> junto con --section <semana>.",
        )

    _, err = _require_configured_and_auth("sync", as_json)
    if err is not None:
        return err

    out_override = getattr(args, "output", None)
    out_dir = Path(clean_user_path(out_override)).expanduser().resolve() if out_override else get_output_dir()
    convert_anydoc = not bool(getattr(args, "no_anydoc", False))
    gen_notebook = bool(getattr(args, "notebook", False))

    def stderr_progress(event_type: str, *p_args):
        if as_json:
            return
        if event_type == "course_start":
            print(f"[{p_args[1]}/{p_args[2]}] Sincronizando: {p_args[0]}", file=sys.stderr, flush=True)
        elif event_type == "course_end":
            print(f"[OK] {p_args[0]}", file=sys.stderr, flush=True)

    try:
        client = UltraClient()
        organizer = CourseNotebookOrganizer(client, output_dir=out_dir)

        if sync_all:
            summary = organizer.sync_all_courses(
                progress_callback=stderr_progress,
                convert_anydoc=convert_anydoc,
            )
            results = []
            for c_info in summary.get("courses", []):
                g_count = 0
                if gen_notebook:
                    g_count = generate_gemini_notebook(Path(c_info["dir"]), c_info.get("downloaded_files"))
                results.append(_format_sync_course_result(c_info, g_count))

            data = {
                "scope": "all",
                "output_dir": str(out_dir),
                "master_summary_md": str(out_dir / "RESUMEN_SEMESTRE_IA.md"),
                "semester_skill_md": str(out_dir / "SKILL.md"),
                "courses_synced": len(results),
                "total_new_files": sum(len(r["new_files"]) for r in results),
                "courses": results,
            }
            lines = [
                f"Sincronización completa: {len(results)} cursos en {out_dir} ({data['total_new_files']} archivos nuevos)."
            ]
            for r in results:
                lines.append(
                    f"  - [{r['code']}] {r['name']}: {len(r['new_files'])} nuevos, {r['existing_files_count']} existentes, {len(r['converted_md_files'])} .md"
                )
            return emit_ok("sync", data, as_json, lines)

        # Sincronizar un curso específico (y opcionalmente una sección)
        courses = client.get_courses()
        course, match_err, candidates = resolve_course(courses, course_query)
        if match_err:
            return emit_error(
                "sync",
                match_err,
                f"No se pudo resolver el curso '{course_query}'.",
                EXIT_NOT_FOUND,
                as_json,
                hint="Ejecuta 'bb courses --json' para ver la lista exacta de cursos.",
                extra={"candidates": [_serialize_course(c) for c in candidates]},
            )

        target_section = None
        if section_query:
            sections = client.get_course_sections(course["id"])
            target_section, sec_err, sec_cands = resolve_section(sections, section_query)
            if sec_err:
                return emit_error(
                    "sync",
                    sec_err,
                    f"No se pudo resolver la sección '{section_query}' en '{_clean_course_name(course['name'])}'.",
                    EXIT_NOT_FOUND,
                    as_json,
                    hint="Ejecuta 'bb sections --course ... --json' para listar las secciones disponibles.",
                    extra={"candidates": sec_cands},
                )

        c_info = organizer.sync_course(
            course,
            target_section=target_section,
            progress_callback=stderr_progress,
            convert_anydoc=convert_anydoc,
        )
        g_count = 0
        if gen_notebook:
            g_count = generate_gemini_notebook(Path(c_info["dir"]), c_info.get("downloaded_files"))

        formatted = _format_sync_course_result(c_info, g_count)
        data = {
            "scope": "section" if target_section else "course",
            "section": target_section.get("title") if target_section else None,
            "output_dir": str(out_dir),
            "courses_synced": 1,
            "total_new_files": len(formatted["new_files"]),
            "courses": [formatted],
        }
        lines = [
            f"Curso sincronizado: [{formatted['code']}] {formatted['name']}",
            f"Carpeta: {formatted['dir']}",
            f"Archivos nuevos: {len(formatted['new_files'])} | Existentes: {formatted['existing_files_count']} | Markdown AnyDoc: {len(formatted['converted_md_files'])}",
        ]
        return emit_ok("sync", data, as_json, lines)

    except Exception as e:
        return emit_error("sync", "NETWORK_ERROR", f"Error durante la sincronización: {e}", EXIT_NETWORK_ERROR, as_json)


def handle_notebook(args) -> int:
    as_json = bool(getattr(args, "json", False))
    out_dir = get_output_dir()
    dirs = detect_course_folders(out_dir) if out_dir.exists() else []
    if not dirs:
        return emit_error(
            "notebook",
            "NOT_FOUND",
            f"No se encontraron cuadernos de cursos en {out_dir}.",
            EXIT_NOT_FOUND,
            as_json,
            hint="Ejecuta 'bb sync --all' primero.",
        )

    export_all = bool(getattr(args, "all", False))
    course_query = getattr(args, "course", None)
    if not export_all and not course_query:
        return emit_error(
            "notebook",
            "INVALID_ARGS",
            "Debes especificar --all o --course <nombre>.",
            EXIT_ERROR,
            as_json,
        )

    targets = dirs
    if course_query:
        q_norm = normalize_text(course_query)
        matched = [d for d in dirs if q_norm in normalize_text(d.name)]
        if len(matched) == 0:
            return emit_error(
                "notebook",
                "NOT_FOUND",
                f"No se encontró ninguna carpeta local que coincida con '{course_query}'.",
                EXIT_NOT_FOUND,
                as_json,
                extra={"candidates": [d.name for d in dirs]},
            )
        if len(matched) > 1:
            return emit_error(
                "notebook",
                "AMBIGUOUS_MATCH",
                f"Múltiples carpetas coinciden con '{course_query}'.",
                EXIT_NOT_FOUND,
                as_json,
                extra={"candidates": [d.name for d in matched]},
            )
        targets = matched

    exported = []
    for d in targets:
        count = generate_gemini_notebook(d)
        exported.append({
            "course_dir": str(d),
            "gemini_notebook_dir": str(d / "gemini_notebook"),
            "files_count": count,
        })

    lines = [f"{e['gemini_notebook_dir']} ({e['files_count']} materiales)" for e in exported]
    return emit_ok("notebook", {"exported": exported}, as_json, lines)


def handle_config(args) -> int:
    as_json = bool(getattr(args, "json", False))
    sub = getattr(args, "config_action", "show")

    if sub == "show" or not sub:
        inst = get_active_institution()
        out_dir = get_output_dir()
        data = {
            "institution_configured": is_institution_configured(),
            "institution": inst,
            "output_dir": str(out_dir),
            "default_output_dir": str(DEFAULT_OUTPUT_DIR),
            "is_custom_output_dir": out_dir.resolve() != DEFAULT_OUTPUT_DIR.resolve(),
            "session_dir": str(SESSION_DIR),
        }
        lines = [
            f"Institución: {inst.get('name')} ({inst.get('base_url')})",
            f"Carpeta de cuadernos: {out_dir}",
            f"Sesiones: {SESSION_DIR}",
        ]
        return emit_ok("config", data, as_json, lines)

    if sub == "institution":
        inst_id = getattr(args, "set", None)
        if not inst_id:
            return emit_ok(
                "config.institution",
                {"active": get_active_institution(), "available": list(DEFAULT_INSTITUTIONS.keys())},
                as_json,
                [f"Institución activa: {get_active_institution().get('name')}"],
            )
        inst_key = inst_id.lower().strip()
        custom_url = getattr(args, "url", "") or ""
        custom_name = getattr(args, "name", "") or ""
        if inst_key not in DEFAULT_INSTITUTIONS and not custom_url:
            return emit_error(
                "config.institution",
                "INVALID_ARGS",
                f"Institución desconocida: '{inst_id}'. Usa upc, ucv, upn, senati o custom --url <URL>.",
                EXIT_ERROR,
                as_json,
            )
        if inst_key == "custom":
            if not custom_url:
                return emit_error(
                    "config.institution",
                    "INVALID_ARGS",
                    "Para 'custom' debes indicar --url <URL>.",
                    EXIT_ERROR,
                    as_json,
                )
            if not getattr(args, "skip_validate", False):
                ok, desc = validate_blackboard_url(custom_url)
                if not ok:
                    return emit_error(
                        "config.institution",
                        "INVALID_URL",
                        f"No se pudo verificar Blackboard en '{custom_url}': {desc}",
                        EXIT_ERROR,
                        as_json,
                        hint="Si estás seguro de la URL, agrega --skip-validate.",
                    )
        saved = set_active_institution(inst_key, custom_url=custom_url, custom_name=custom_name)
        return emit_ok(
            "config.institution",
            {"institution": saved},
            as_json,
            [f"Institución configurada: {saved['name']} ({saved['base_url']})"],
        )

    if sub == "folder":
        use_desktop = bool(getattr(args, "desktop", False))
        new_folder = getattr(args, "set", None)
        if use_desktop:
            target = get_desktop_dir() / "cuadernos"
            saved = set_output_dir(target)
        elif new_folder is not None:
            saved = set_output_dir(new_folder)
        else:
            saved = get_output_dir()
        existing = [p.name for p in detect_course_folders(saved)]
        return emit_ok(
            "config.folder",
            {"output_dir": str(saved), "existing_courses_count": len(existing), "existing_courses": existing},
            as_json,
            [f"Carpeta de cuadernos: {saved} ({len(existing)} cursos detectados)"],
        )

    return emit_error("config", "INVALID_ARGS", f"Subcomando de config no reconocido: {sub}", EXIT_ERROR, as_json)


def handle_skill(args) -> int:
    as_json = bool(getattr(args, "json", False))
    sub = getattr(args, "skill_action", "path")

    if sub == "path":
        src = get_operator_skill_source()
        if not src:
            return emit_error("skill.path", "NOT_FOUND", "No se encontró skills/blackboard-cli/SKILL.md.", EXIT_NOT_FOUND, as_json)
        return emit_ok("skill.path", {"path": str(src)}, as_json, [str(src)])

    if sub == "install":
        target = getattr(args, "target", "antigravity") or "antigravity"
        try:
            results = install_operator_skill(target=target)
        except FileNotFoundError as e:
            return emit_error("skill.install", "NOT_FOUND", str(e), EXIT_NOT_FOUND, as_json)
        except ValueError as e:
            return emit_error("skill.install", "INVALID_ARGS", str(e), EXIT_ERROR, as_json)
        lines = [f"Skill instalada ({r['target']}): {r['path']}" for r in results]
        return emit_ok("skill.install", {"installed": results}, as_json, lines)

    return emit_error("skill", "INVALID_ARGS", f"Acción de skill no reconocida: {sub}", EXIT_ERROR, as_json)


def handle_setup_path(args) -> int:
    as_json = bool(getattr(args, "json", False))
    try:
        res = install_user_path_shim()
    except Exception as e:
        return emit_error("setup-path", "ERROR", f"No se pudo configurar el comando global: {e}", EXIT_ERROR, as_json)
    lines = [
        f"Comandos 'bb' y 'blackboard' creados en: {res['bin_dir']}",
        "Abre una nueva terminal para usar 'bb' desde cualquier carpeta."
        if res.get("restart_shell_recommended")
        else "Ya puedes usar 'bb' y 'blackboard' directamente.",
    ]
    return emit_ok("setup-path", res, as_json, lines)


def handle_update(args) -> int:
    as_json = bool(getattr(args, "json", False))
    check_only = bool(getattr(args, "check", False))
    force = bool(getattr(args, "force", False))

    if check_only:
        try:
            rel = fetch_latest_release()
        except Exception as e:
            return emit_error("update", "NETWORK_ERROR", f"No se pudo consultar GitHub Releases: {e}", EXIT_NETWORK_ERROR, as_json)
        rel["install_mode"] = detect_install_mode()
        lines = [
            f"Versión actual: {rel['current_version']} | Última en GitHub: {rel['latest_version']}",
            "Hay una nueva versión disponible. Ejecuta 'bb update' para instalarla."
            if rel["has_update"]
            else "Ya cuentas con la última versión.",
        ]
        return emit_ok("update", rel, as_json, lines)

    def _progress(msg: str) -> None:
        if not as_json:
            print(f"[*] {msg}", file=sys.stderr, flush=True)

    try:
        res = perform_self_update(force=force, progress_callback=_progress)
    except Exception as e:
        return emit_error("update", "UPDATE_FAILED", str(e), EXIT_ERROR, as_json)

    if res.get("already_latest"):
        lines = [f"Blackboard CLI ya está actualizado ({res['from_version']})."]
    else:
        lines = [
            f"¡Actualización completada! {res['from_version']} -> {res['to_version']} (modo: {res['install_mode']})",
        ]
        if res.get("deps_updated"):
            lines.append("Dependencias actualizadas automáticamente.")
        if res.get("skills_refreshed"):
            lines.append(f"Skills actualizadas: {', '.join(res['skills_refreshed'])}")
    return emit_ok("update", res, as_json, lines)


def handle_open(args) -> int:
    as_json = bool(getattr(args, "json", False))
    if getattr(args, "web", False):
        url = get_base_url()
        webbrowser.open(url)
        return emit_ok("open", {"opened": "web", "target": url}, as_json, [f"Abierto en navegador: {url}"])
    out_dir = get_output_dir()
    ok = open_in_file_manager(out_dir)
    if not ok:
        return emit_error("open", "OPEN_FAILED", f"No se pudo abrir {out_dir}.", EXIT_ERROR, as_json)
    return emit_ok("open", {"opened": "folder", "target": str(out_dir)}, as_json, [f"Abierto: {out_dir}"])
