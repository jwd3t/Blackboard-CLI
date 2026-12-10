"""
Pruebas unitarias para el motor de auto-actualización in-place (src/updater.py):
- Detección de modo de instalación (git, portable, package).
- Extracción segura de ZIP preservando .session_data/, cuadernos/ y .venv/.
- Protección contra Zip-Slip.
- Detección de cambios en requirements.txt.
- Auto-refresco de skills instaladas.
- Subcomando 'bb update --check --json'.
"""
import io
import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))

import config
import updater
from cli_parser import dispatch_cli


class TestSelfUpdater(unittest.TestCase):
    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_detect_install_mode(self):
        git_dir = self.temp_dir / "repo"
        (git_dir / ".git").mkdir(parents=True)
        self.assertEqual(updater.detect_install_mode(git_dir), "git")

        portable_dir = self.temp_dir / "portable"
        (portable_dir / "src").mkdir(parents=True)
        self.assertEqual(updater.detect_install_mode(portable_dir), "portable")

        pkg_dir = self.temp_dir / "site_pkg"
        pkg_dir.mkdir(parents=True)
        self.assertEqual(updater.detect_install_mode(pkg_dir), "package")

    def test_apply_portable_zip_preserves_user_data_and_detects_req_change(self):
        app_root = self.temp_dir / "app"
        (app_root / "src").mkdir(parents=True)
        (app_root / ".session_data").mkdir(parents=True)
        (app_root / "cuadernos" / "[CS101] Curso").mkdir(parents=True)
        (app_root / ".venv").mkdir(parents=True)

        # Archivos previos del usuario que JAMÁS deben tocarse
        cookie_file = app_root / ".session_data" / "cookies_upc.json"
        cookie_file.write_text('[{"name": "BbRouter", "value": "SECRET"}]', encoding="utf-8")
        nota_file = app_root / "cuadernos" / "[CS101] Curso" / "mi_nota.md"
        nota_file.write_text("# Apuntes privados", encoding="utf-8")
        (app_root / "src" / "config.py").write_text('VERSION = "3.2.0"\n', encoding="utf-8")
        (app_root / "src" / "requirements.txt").write_text("httpx>=0.27.0\n", encoding="utf-8")
        old_launcher = app_root / "BlackboardCLI-v3.2.0-Windows.bat"
        old_launcher.write_text("@echo old\n", encoding="utf-8")

        # Crear ZIP simulado de v4.0.0 (incluyendo intento malicioso o accidental de .session_data que debe ignorarse)
        zip_path = self.temp_dir / "Blackboard-CLI-v4.0.0.zip"
        with zipfile.ZipFile(zip_path, "w") as zf:
            zf.writestr("Blackboard-CLI-v4.0.0/src/config.py", 'VERSION = "4.0.0"\n')
            zf.writestr("Blackboard-CLI-v4.0.0/src/requirements.txt", "httpx>=0.27.0\nfirecrawl-anydoc>=0.2.0\n")
            zf.writestr("Blackboard-CLI-v4.0.0/skills/blackboard-cli/SKILL.md", "---\nname: blackboard-cli\n---\n# v4\n")
            zf.writestr("Blackboard-CLI-v4.0.0/BlackboardCLI-v4.0.0-Windows.bat", "@echo new\n")
            zf.writestr("Blackboard-CLI-v4.0.0/.session_data/cookies_upc.json", "[]")

        res = updater.apply_portable_zip_update(zip_path, base_dir=app_root)

        self.assertTrue(res["requirements_changed"])
        self.assertIn("BlackboardCLI-v4.0.0-Windows.bat", res["new_launchers"])
        self.assertIn("BlackboardCLI-v3.2.0-Windows.bat", res["removed_launchers"])
        self.assertFalse(old_launcher.exists())
        self.assertTrue((app_root / "BlackboardCLI-v4.0.0-Windows.bat").exists())

        # Verificar que el código se actualizó
        self.assertIn('VERSION = "4.0.0"', (app_root / "src" / "config.py").read_text(encoding="utf-8"))
        # Verificar que los datos privados del usuario quedaron intactos
        self.assertEqual(cookie_file.read_text(encoding="utf-8"), '[{"name": "BbRouter", "value": "SECRET"}]')
        self.assertEqual(nota_file.read_text(encoding="utf-8"), "# Apuntes privados")

        # Verificar auto-refresco de skills previamente instaladas
        fake_home = self.temp_dir / "home"
        antigravity_skill = fake_home / ".gemini" / "config" / "skills" / "blackboard-cli" / "SKILL.md"
        antigravity_skill.parent.mkdir(parents=True)
        antigravity_skill.write_text("# old skill", encoding="utf-8")

        refreshed = config.refresh_installed_skills(
            home=fake_home,
            source_path=app_root / "skills" / "blackboard-cli" / "SKILL.md",
        )
        self.assertEqual(refreshed, ["antigravity"])
        self.assertIn("# v4", antigravity_skill.read_text(encoding="utf-8"))

    def test_zip_slip_blocked(self):
        evil_zip = self.temp_dir / "evil.zip"
        with zipfile.ZipFile(evil_zip, "w") as zf:
            zf.writestr("../escape.txt", "pwned")

        with self.assertRaises(ValueError):
            updater._safe_extract_zip(evil_zip, self.temp_dir / "stage")

    def test_cli_update_check_json(self):
        fake_release = {
            "current_version": "v4.0.0",
            "latest_version": "v4.1.0",
            "has_update": True,
            "url": "https://github.com/jwd3t/Blackboard-CLI/releases/tag/v4.1.0",
            "zip_url": "https://github.com/jwd3t/Blackboard-CLI/releases/download/v4.1.0/Blackboard-CLI-v4.1.0.zip",
            "zip_name": "Blackboard-CLI-v4.1.0.zip",
            "release_notes": "Mejoras",
        }
        buf = io.StringIO()
        with patch("cli_headless.fetch_latest_release", return_value=fake_release), redirect_stdout(buf):
            code = dispatch_cli(["update", "--check", "--json"])

        self.assertEqual(code, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["data"]["has_update"])
        self.assertEqual(payload["data"]["latest_version"], "v4.1.0")


if __name__ == "__main__":
    unittest.main()
