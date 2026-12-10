"""
Parser argparse unificado para Blackboard CLI (comandos 'bb' y 'blackboard').
Separa los subcomandos headless para IA/automatización de la TUI interactiva,
manteniendo retrocompatibilidad con los atajos numéricos heredados.
"""
from __future__ import annotations

import argparse
import sys

from config import VERSION
from cli_headless import (
    handle_agenda,
    handle_announcements,
    handle_config,
    handle_courses,
    handle_login,
    handle_logout,
    handle_notebook,
    handle_open,
    handle_sections,
    handle_setup_path,
    handle_skill,
    handle_status,
    handle_sync,
    handle_update,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bb",
        description=(
            "Blackboard CLI + TUI — Sincronizador de cuadernos de Blackboard Ultra con AnyDoc.\n"
            "Ejecuta 'bb' sin argumentos para abrir la interfaz interactiva (TUI)."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("-v", "--version", action="version", version=f"Blackboard CLI v{VERSION}")

    subparsers = parser.add_subparsers(dest="command", metavar="<comando>")

    # status
    p_status = subparsers.add_parser("status", help="Estado de sesión, institución y carpeta de cuadernos")
    p_status.add_argument("--json", action="store_true", help="Salida estructurada JSON para agentes de IA")
    p_status.set_defaults(handler=handle_status)

    # login
    p_login = subparsers.add_parser("login", help="Abre el navegador para autenticar sesión (SSO/2FA)")
    p_login.add_argument("--timeout", type=int, default=180, help="Tiempo máximo de espera en segundos (default: 180)")
    p_login.add_argument("--json", action="store_true", help="Salida estructurada JSON")
    p_login.set_defaults(handler=handle_login)

    # logout
    p_logout = subparsers.add_parser("logout", help="Cierra sesión y borra cookies de la institución activa")
    p_logout.add_argument("--json", action="store_true", help="Salida estructurada JSON")
    p_logout.set_defaults(handler=handle_logout)

    # courses / cursos
    p_courses = subparsers.add_parser("courses", aliases=["cursos"], help="Lista los cursos matriculados")
    p_courses.add_argument("--json", action="store_true", help="Salida estructurada JSON")
    p_courses.set_defaults(handler=handle_courses)

    # sections / secciones
    p_sections = subparsers.add_parser("sections", aliases=["secciones"], help="Lista unidades y semanas de un curso")
    p_sections.add_argument("--course", "-c", required=True, help="Nombre, código o ID del curso")
    p_sections.add_argument("--json", action="store_true", help="Salida estructurada JSON")
    p_sections.set_defaults(handler=handle_sections)

    # agenda / examenes / calendar
    p_agenda = subparsers.add_parser("agenda", aliases=["examenes", "calendar"], help="Lista evaluaciones, tareas y fechas límite")
    p_agenda.add_argument("--course", "-c", help="Filtrar por un curso específico")
    p_agenda.add_argument("--days", "-d", type=int, help="Solo evaluaciones dentro de los próximos N días")
    p_agenda.add_argument("--upcoming", "-u", action="store_true", help="Solo evaluaciones futuras")
    p_agenda.add_argument("--json", action="store_true", help="Salida estructurada JSON con descripciones completas")
    p_agenda.set_defaults(handler=handle_agenda)

    # announcements / anuncios
    p_ann = subparsers.add_parser("announcements", aliases=["anuncios"], help="Lee comunicados y anuncios oficiales de los docentes")
    p_ann.add_argument("--course", "-c", help="Filtrar por un curso específico")
    p_ann.add_argument("--limit", "-n", type=int, help="Cantidad máxima de anuncios recientes")
    p_ann.add_argument("--json", action="store_true", help="Salida estructurada JSON")
    p_ann.set_defaults(handler=handle_announcements)

    # sync
    p_sync = subparsers.add_parser("sync", help="Sincroniza cursos/semanas, convierte a Markdown (AnyDoc) y actualiza skills")
    p_sync.add_argument("--all", "-a", action="store_true", help="Sincronizar todos los cursos matriculados")
    p_sync.add_argument("--course", "-c", help="Sincronizar un curso específico (nombre, código o ID)")
    p_sync.add_argument("--section", "-s", help="Sincronizar solo una unidad/semana específica del curso")
    p_sync.add_argument("--output", "-o", help="Carpeta destino temporal para esta sincronización")
    p_sync.add_argument("--notebook", action="store_true", help="Generar también carpeta plana gemini_notebook/")
    p_sync.add_argument("--no-anydoc", action="store_true", help="Omitir conversión automática a Markdown con AnyDoc")
    p_sync.add_argument("--json", action="store_true", help="Salida estructurada JSON")
    p_sync.set_defaults(handler=handle_sync)

    # notebook / export
    p_nb = subparsers.add_parser("notebook", aliases=["export"], help="Exporta materiales originales a gemini_notebook/ para NotebookLM")
    p_nb.add_argument("--all", "-a", action="store_true", help="Exportar todos los cursos locales")
    p_nb.add_argument("--course", "-c", help="Exportar un curso local específico")
    p_nb.add_argument("--json", action="store_true", help="Salida estructurada JSON")
    p_nb.set_defaults(handler=handle_notebook)

    # config
    p_cfg = subparsers.add_parser("config", help="Ver o modificar institución activa y carpeta de cuadernos")
    cfg_sub = p_cfg.add_subparsers(dest="config_action", metavar="<accion>")

    p_cfg_show = cfg_sub.add_parser("show", help="Muestra la configuración activa")
    p_cfg_show.add_argument("--json", action="store_true", help="Salida estructurada JSON")
    p_cfg_show.set_defaults(handler=handle_config)

    p_cfg_inst = cfg_sub.add_parser("institution", aliases=["institucion"], help="Ver o cambiar la universidad activa")
    p_cfg_inst.add_argument("--set", dest="set", help="ID de universidad: upc, ucv, upn, senati o custom")
    p_cfg_inst.add_argument("--url", help="URL de Blackboard (requerido si --set custom)")
    p_cfg_inst.add_argument("--name", help="Nombre o sigla personalizada (opcional para custom)")
    p_cfg_inst.add_argument("--skip-validate", action="store_true", help="Guardar URL custom sin comprobar conectividad")
    p_cfg_inst.add_argument("--json", action="store_true", help="Salida estructurada JSON")
    p_cfg_inst.set_defaults(handler=handle_config)

    p_cfg_dir = cfg_sub.add_parser("folder", aliases=["carpeta", "ruta"], help="Ver o cambiar la carpeta donde se guardan los cuadernos")
    p_cfg_dir.add_argument("--set", dest="set", help="Nueva ruta de carpeta (o 'default' para restaurar)")
    p_cfg_dir.add_argument("--desktop", action="store_true", help="Apuntar automáticamente a Escritorio/cuadernos")
    p_cfg_dir.add_argument("--json", action="store_true", help="Salida estructurada JSON")
    p_cfg_dir.set_defaults(handler=handle_config)

    p_cfg.set_defaults(handler=handle_config, config_action="show", json=False)

    # skill
    p_skill = subparsers.add_parser("skill", help="Instalar o ubicar la Skill operadora para agentes de IA")
    skill_sub = p_skill.add_subparsers(dest="skill_action", metavar="<accion>")

    p_skill_inst = skill_sub.add_parser("install", help="Instala la skill blackboard-cli en Antigravity, Claude Code o .agents")
    p_skill_inst.add_argument(
        "--target",
        "-t",
        choices=["antigravity", "claude", "agents", "all"],
        default="antigravity",
        help="Destino de instalación (default: antigravity)",
    )
    p_skill_inst.add_argument("--json", action="store_true", help="Salida estructurada JSON")
    p_skill_inst.set_defaults(handler=handle_skill)

    p_skill_path = skill_sub.add_parser("path", help="Muestra la ruta local de la skill operadora")
    p_skill_path.add_argument("--json", action="store_true", help="Salida estructurada JSON")
    p_skill_path.set_defaults(handler=handle_skill)

    p_skill.set_defaults(handler=handle_skill, skill_action="path", json=False)

    # setup-path
    p_path = subparsers.add_parser("setup-path", help="Registra 'bb' y 'blackboard' en el PATH del usuario")
    p_path.add_argument("--json", action="store_true", help="Salida estructurada JSON")
    p_path.set_defaults(handler=handle_setup_path)

    # update / actualizar
    p_upd = subparsers.add_parser("update", aliases=["actualizar"], help="Comprueba, descarga e instala la última versión desde GitHub Releases")
    p_upd.add_argument("--check", action="store_true", help="Solo comprobar si existe actualización sin instalar")
    p_upd.add_argument("--force", action="store_true", help="Forzar reinstalación aunque ya estés en la última versión")
    p_upd.add_argument("--json", action="store_true", help="Salida estructurada JSON")
    p_upd.set_defaults(handler=handle_update)

    # open / abrir
    p_open = subparsers.add_parser("open", aliases=["abrir"], help="Abre la carpeta de cuadernos o el aula virtual en tu sistema")
    p_open.add_argument("--gemini", action="store_true", help="Abre la carpeta de cuadernos (NotebookLM)")
    p_open.add_argument("--web", action="store_true", help="Abre el aula virtual en el navegador web")
    p_open.add_argument("--json", action="store_true", help="Salida estructurada JSON")
    p_open.set_defaults(handler=handle_open)

    return parser


def dispatch_cli(argv: list[str], tui_fallbacks: dict | None = None) -> int:
    """
    Parsea argv y ejecuta el comando correspondiente.
    Si el usuario está en TTY interactivo y llama 'bb sync' / 'bb notebook' / atajos heredados
    sin flags, delega a la TUI para mantener 100% retrocompatibilidad.
    """
    is_tty = hasattr(sys.stdin, "isatty") and sys.stdin.isatty()
    first = argv[0].lower() if argv else ""

    # Retrocompatibilidad con atajos interactivos heredados de 1 solo argumento en TTY
    if tui_fallbacks and len(argv) == 1:
        legacy_map = {
            "1": "sync",
            "2": "agenda",
            "3": "courses",
            "4": "status",
            "5": "login",
            "6": "logout",
            "7": "notebook",
            "8": "institucion",
            "9": "carpeta",
            "o": "abrir",
            "g": "gemini",
            "w": "web",
            "institucion": "institucion",
            "universidad": "institucion",
            "university": "institucion",
            "inst": "institucion",
            "carpeta": "carpeta",
            "ruta": "carpeta",
            "ubicacion": "carpeta",
            "destino": "carpeta",
            "folder": "carpeta",
            "dir": "carpeta",
            "path": "carpeta",
            "gemini": "gemini",
            "notebooklm": "gemini",
            "web": "web",
            "aula": "web",
        }
        if first in legacy_map:
            fn = tui_fallbacks.get(legacy_map[first])
            if fn:
                fn()
                return 0
        if is_tty and first in ("sync", "notebook", "export"):
            fn = tui_fallbacks.get("sync" if first == "sync" else "notebook")
            if fn:
                fn()
                return 0

    parser = build_parser()
    args = parser.parse_args(argv)
    handler = getattr(args, "handler", None)
    if handler is None:
        parser.print_help()
        return 1
    return int(handler(args))
