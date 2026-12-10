"""
Motor de auto-actualización in-place para Blackboard CLI.
Soporta los 3 modos de instalación de forma segura:
1. ZIP Portable (sobrescribe src/, skills/, lanzadores; PRESERVA .session_data/, cuadernos/ y .venv/).
2. Repositorio Git (git pull --ff-only cuando el árbol está limpio).
3. Paquete Python instalado en site-packages / uv tool / pipx (pip install --upgrade).
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Callable

import httpx

from config import (
    API_LATEST_RELEASE,
    BASE_DIR,
    RELEASES_URL,
    REPO_URL,
    UPDATE_CACHE_FILE,
    VERSION,
    atomic_write_json,
    parse_version_tuple,
    refresh_installed_skills,
)

ALLOWED_DOWNLOAD_PREFIXES = (
    "https://github.com/jwd3t/Blackboard-CLI/",
    "https://objects.githubusercontent.com/",
    "https://release-assets.githubusercontent.com/",
)

PROTECTED_TOP_LEVEL = {
    ".session_data",
    ".venv",
    "cuadernos",
    ".git",
}


def detect_install_mode(base_dir: Path | None = None) -> str:
    """Detecta el modo de instalación actual: 'git', 'portable' o 'package'."""
    root = base_dir or BASE_DIR
    if (root / ".git").exists():
        return "git"
    if (root / "src").is_dir():
        return "portable"
    return "package"


def _sha256_file(path: Path) -> str:
    if not path.exists() or not path.is_file():
        return ""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch_latest_release(timeout: float = 10.0) -> dict:
    """
    Consulta directamente la API de GitHub Releases (sin caché) para obtener la última versión.
    """
    resp = httpx.get(
        API_LATEST_RELEASE,
        headers={"User-Agent": f"Blackboard-CLI/{VERSION}", "Accept": "application/vnd.github+json"},
        follow_redirects=True,
        timeout=timeout,
    )
    resp.raise_for_status()
    data = resp.json()

    tag_name = str(data.get("tag_name", "")).strip()
    html_url = str(data.get("html_url") or RELEASES_URL).strip()
    body = str(data.get("body") or "").strip()

    zip_url = ""
    zip_name = ""
    for asset in data.get("assets", []):
        a_name = str(asset.get("name", ""))
        a_url = str(asset.get("browser_download_url", ""))
        if a_name.lower().endswith(".zip") and "blackboard-cli" in a_name.lower():
            zip_url = a_url
            zip_name = a_name
            break

    # Refrescar caché de actualización
    try:
        atomic_write_json(
            UPDATE_CACHE_FILE,
            {"checked_at": time.time(), "tag_name": tag_name, "html_url": html_url},
        )
    except Exception:
        pass

    has_update = bool(tag_name) and parse_version_tuple(tag_name) > parse_version_tuple(VERSION)
    return {
        "current_version": f"v{VERSION}",
        "latest_version": tag_name or f"v{VERSION}",
        "has_update": has_update,
        "url": html_url,
        "zip_url": zip_url,
        "zip_name": zip_name,
        "release_notes": body,
    }


def _safe_extract_zip(zip_path: Path, dest_dir: Path) -> Path:
    """
    Extrae un archivo ZIP validando protección contra Zip-Slip.
    Retorna la carpeta raíz del contenido extraído (si el ZIP envuelve todo en Blackboard-CLI-vX.Y.Z/).
    """
    dest_resolved = dest_dir.resolve()
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            member_path = (dest_dir / member.filename).resolve()
            if not member_path.is_relative_to(dest_resolved):
                raise ValueError(f"Entrada ZIP inválida (posible Zip-Slip): {member.filename}")
        zf.extractall(dest_dir)

    entries = [p for p in dest_dir.iterdir() if not p.name.startswith("__MACOSX")]
    if len(entries) == 1 and entries[0].is_dir():
        return entries[0]
    return dest_dir


def _atomic_copy_file(src: Path, dst: Path) -> None:
    """Copia un archivo usando archivo temporal + os.replace para evitar sobrescrituras parciales."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_dst = dst.parent / f".{dst.name}.upd.tmp"
    shutil.copy2(src, tmp_dst)
    os.replace(str(tmp_dst), str(dst))


def apply_portable_zip_update(
    zip_path: Path,
    base_dir: Path | None = None,
    progress_callback: Callable[[str], None] | None = None,
) -> dict:
    """
    Aplica una actualización portable desde un archivo ZIP ya descargado,
    preservando estrictamente .session_data/, cuadernos/, .venv/ y .git/.
    """
    root = (base_dir or BASE_DIR).resolve()
    req_file = root / "src" / "requirements.txt"
    old_req_hash = _sha256_file(req_file)

    with tempfile.TemporaryDirectory(prefix="bb_update_") as tmp_str:
        stage_root = _safe_extract_zip(zip_path, Path(tmp_str))

        if not (stage_root / "src" / "config.py").exists():
            raise ValueError("El paquete ZIP descargado no contiene una estructura válida de Blackboard CLI.")

        updated_files: list[str] = []
        new_launchers: set[str] = set()

        for item in stage_root.rglob("*"):
            rel = item.relative_to(stage_root)
            if not rel.parts:
                continue
            top = rel.parts[0]
            if top in PROTECTED_TOP_LEVEL:
                continue
            if item.is_dir():
                (root / rel).mkdir(parents=True, exist_ok=True)
                continue

            target = root / rel
            if len(rel.parts) == 1 and rel.name.startswith("BlackboardCLI-v"):
                new_launchers.add(rel.name)
            try:
                _atomic_copy_file(item, target)
                if sys.platform != "win32" and target.suffix in (".sh", ".command"):
                    try:
                        target.chmod(0o755)
                    except Exception:
                        pass
                updated_files.append(str(rel))
            except PermissionError:
                # Si un lanzador actual en Windows está en uso, continuar sin abortar toda la actualización
                if progress_callback:
                    progress_callback(f"Omitido archivo en uso: {rel}")

        # Limpiar lanzadores versionados antiguos (si Windows los deja borrar)
        removed_launchers: list[str] = []
        if new_launchers:
            for old_item in root.iterdir():
                if (
                    old_item.is_file()
                    and old_item.name.startswith("BlackboardCLI-v")
                    and old_item.name not in new_launchers
                ):
                    try:
                        old_item.unlink()
                        removed_launchers.append(old_item.name)
                    except OSError:
                        pass

    new_req_hash = _sha256_file(req_file)
    requirements_changed = bool(new_req_hash) and (old_req_hash != new_req_hash)
    return {
        "files_updated": len(updated_files),
        "new_launchers": sorted(new_launchers),
        "removed_launchers": sorted(removed_launchers),
        "requirements_changed": requirements_changed,
    }


def _reinstall_requirements(req_file: Path) -> bool:
    if not req_file.exists():
        return False
    proc = subprocess.run(
        [sys.executable, "-m", "pip", "install", "-r", str(req_file), "--quiet"],
        capture_output=True,
        text=True,
    )
    return proc.returncode == 0


def perform_self_update(
    *,
    force: bool = False,
    base_dir: Path | None = None,
    progress_callback: Callable[[str], None] | None = None,
    home: Path | None = None,
) -> dict:
    """
    Ejecuta el flujo completo de auto-actualización según el modo de instalación detectado.
    """
    root = (base_dir or BASE_DIR).resolve()
    mode = detect_install_mode(root)

    if progress_callback:
        progress_callback("Consultando última versión en GitHub Releases...")
    release = fetch_latest_release()

    if not release["has_update"] and not force:
        return {
            "updated": False,
            "already_latest": True,
            "install_mode": mode,
            "from_version": release["current_version"],
            "to_version": release["latest_version"],
            "url": release["url"],
            "deps_updated": False,
            "skills_refreshed": [],
        }

    deps_updated = False
    details: dict = {}

    if mode == "git":
        # Verificar que el árbol local esté limpio antes de hacer pull
        status_proc = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(root),
            capture_output=True,
            text=True,
        )
        if status_proc.returncode != 0:
            raise RuntimeError("No se pudo inspeccionar el estado de Git.")
        if status_proc.stdout.strip():
            raise RuntimeError(
                "El repositorio Git tiene cambios locales sin guardar. Haz commit o stash antes de actualizar."
            )

        req_file = root / "src" / "requirements.txt"
        old_hash = _sha256_file(req_file)
        if progress_callback:
            progress_callback("Actualizando repositorio con git pull --ff-only...")
        pull_proc = subprocess.run(
            ["git", "pull", "--ff-only"],
            cwd=str(root),
            capture_output=True,
            text=True,
        )
        if pull_proc.returncode != 0:
            raise RuntimeError(f"git pull falló: {pull_proc.stderr.strip() or pull_proc.stdout.strip()}")

        if _sha256_file(req_file) != old_hash:
            if progress_callback:
                progress_callback("Instalando nuevas dependencias...")
            deps_updated = _reinstall_requirements(req_file)
        details["git_output"] = pull_proc.stdout.strip()

    elif mode == "portable":
        zip_url = release.get("zip_url", "")
        if not zip_url or not zip_url.startswith(ALLOWED_DOWNLOAD_PREFIXES):
            raise RuntimeError(
                f"El release {release['latest_version']} no contiene un paquete ZIP oficial descargable."
            )

        with tempfile.TemporaryDirectory(prefix="bb_dl_") as dl_dir:
            zip_path = Path(dl_dir) / (release.get("zip_name") or "update.zip")
            if progress_callback:
                progress_callback(f"Descargando {zip_path.name}...")
            with httpx.stream(
                "GET",
                zip_url,
                headers={"User-Agent": f"Blackboard-CLI/{VERSION}"},
                follow_redirects=True,
                timeout=60.0,
            ) as resp:
                resp.raise_for_status()
                with open(zip_path, "wb") as f:
                    for chunk in resp.iter_bytes(chunk_size=16384):
                        f.write(chunk)

            if progress_callback:
                progress_callback("Aplicando actualización (conservando sesiones, cuadernos y .venv)...")
            details = apply_portable_zip_update(zip_path, base_dir=root, progress_callback=progress_callback)

            if details.get("requirements_changed"):
                if progress_callback:
                    progress_callback("Detectadas nuevas dependencias en requirements.txt; instalando...")
                deps_updated = _reinstall_requirements(root / "src" / "requirements.txt")

    else:
        # Modo paquete instalado en site-packages / uv tool / pipx
        if progress_callback:
            progress_callback("Actualizando paquete Python desde GitHub...")
        pkg_spec = f"git+{REPO_URL}.git@{release['latest_version']}"
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--upgrade", pkg_spec],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"pip upgrade falló: {proc.stderr.strip() or proc.stdout.strip()}")
        deps_updated = True

    skills_refreshed = refresh_installed_skills(
        home=home,
        source_path=root / "skills" / "blackboard-cli" / "SKILL.md",
    )

    return {
        "updated": True,
        "already_latest": False,
        "install_mode": mode,
        "from_version": release["current_version"],
        "to_version": release["latest_version"],
        "url": release["url"],
        "deps_updated": deps_updated,
        "skills_refreshed": skills_refreshed,
        "details": details,
    }
