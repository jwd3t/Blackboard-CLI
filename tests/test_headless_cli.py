"""
Pruebas unitarias para el modo CLI headless (src/cli_parser.py y src/cli_headless.py):
- Contrato JSON puro en stdout (sin ANSI ni texto suelto).
- Códigos de salida semánticos (0, 1, 2 AUTH_EXPIRED, 3 NOT_FOUND/AMBIGUOUS, 4 CONFIG_REQUIRED).
- Resolución fuzzy sin tildes para cursos y secciones.
- Comandos status, courses, sections, agenda, announcements, sync, notebook, config, skill.
- Delta tracking en organizer.sync_course (new_files vs existing_files).
"""
import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))

import cli_headless
from cli_parser import dispatch_cli
import config
from organizer import CourseNotebookOrganizer


SAMPLE_COURSES = [
    {
        "id": "_101_1",
        "course_id": "1ACC0238-2620-4948",
        "name": "Aplicaciones para Dispositivos Móviles - Presencial",
    },
    {
        "id": "_102_1",
        "course_id": "1SI0732-2620-9090",
        "name": "Redes y Comunicaciones de Datos - Virtual",
    },
    {
        "id": "_103_1",
        "course_id": "1SI0733-2620-9091",
        "name": "Redes Avanzadas de Computadoras - Presencial",
    },
]


class TestHeadlessCLI(unittest.TestCase):
    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp())
        self.orig_out_cfg = config.OUTPUT_DIR_CONFIG_FILE
        self.orig_out_dir = config.OUTPUT_DIR
        config.OUTPUT_DIR_CONFIG_FILE = self.temp_dir / "output_dir.json"
        config.set_output_dir(self.temp_dir / "cuadernos", create_dir=True)

    def tearDown(self):
        config.OUTPUT_DIR_CONFIG_FILE = self.orig_out_cfg
        config.OUTPUT_DIR = self.orig_out_dir
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out_buf = io.StringIO()
        err_buf = io.StringIO()
        with redirect_stdout(out_buf), redirect_stderr(err_buf):
            code = dispatch_cli(argv)
        return code, out_buf.getvalue(), err_buf.getvalue()

    def test_fuzzy_course_resolution(self):
        # Sin tildes ('moviles' -> 'Móviles')
        c, err, _ = cli_headless.resolve_course(SAMPLE_COURSES, "moviles")
        self.assertIsNone(err)
        self.assertEqual(c["id"], "_101_1")

        # Prefijo de código
        c2, err2, _ = cli_headless.resolve_course(SAMPLE_COURSES, "1ACC0238")
        self.assertIsNone(err2)
        self.assertEqual(c2["id"], "_101_1")

        # ID interno exacto
        c3, err3, _ = cli_headless.resolve_course(SAMPLE_COURSES, "_102_1")
        self.assertIsNone(err3)
        self.assertEqual(c3["id"], "_102_1")

        # Ambiguo ('redes' coincide con 2 cursos)
        c4, err4, cands4 = cli_headless.resolve_course(SAMPLE_COURSES, "redes")
        self.assertIsNone(c4)
        self.assertEqual(err4, "AMBIGUOUS_MATCH")
        self.assertEqual(len(cands4), 2)

        # No encontrado
        c5, err5, cands5 = cli_headless.resolve_course(SAMPLE_COURSES, "astronomia")
        self.assertIsNone(c5)
        self.assertEqual(err5, "NOT_FOUND")
        self.assertEqual(len(cands5), 3)

    def test_fuzzy_section_resolution(self):
        sections = [
            {"id": "_s1", "title": "Unidad 1", "parent_title": "", "level": 0},
            {"id": "_s2", "title": "Semana 05 - Protocolos", "parent_title": "Unidad 1", "level": 1},
            {"id": "_s3", "title": "Semana 06 - Ruteo", "parent_title": "Unidad 1", "level": 1},
        ]
        s, err, _ = cli_headless.resolve_section(sections, "semana 5")
        self.assertIsNone(err)
        self.assertEqual(s["id"], "_s2")

        s2, err2, _ = cli_headless.resolve_section(sections, "ruteo")
        self.assertIsNone(err2)
        self.assertEqual(s2["id"], "_s3")

    def test_status_json_pure_stdout(self):
        with patch("cli_headless.is_institution_configured", return_value=True), \
             patch("cli_headless.verify_session", return_value={"id": "_u1", "name": {"given": "Juan", "family": "Perez"}, "studentId": "u20201234"}):
            code, stdout, _ = self._run_cli(["status", "--json"])

        self.assertEqual(code, cli_headless.EXIT_OK)
        self.assertNotIn("\x1b[", stdout)
        payload = json.loads(stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["command"], "status")
        self.assertTrue(payload["data"]["authenticated"])
        self.assertEqual(payload["data"]["user"]["student_id"], "u20201234")

    def test_auth_expired_returns_exit_code_2_without_hanging(self):
        with patch("cli_headless.is_institution_configured", return_value=True), \
             patch("cli_headless.verify_session", return_value=None):
            code, stdout, _ = self._run_cli(["courses", "--json"])

        self.assertEqual(code, cli_headless.EXIT_AUTH_REQUIRED)
        payload = json.loads(stdout)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error_code"], "AUTH_EXPIRED")

    def test_config_required_returns_exit_code_4(self):
        with patch("cli_headless.is_institution_configured", return_value=False):
            code, stdout, _ = self._run_cli(["courses", "--json"])

        self.assertEqual(code, cli_headless.EXIT_CONFIG_REQUIRED)
        payload = json.loads(stdout)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error_code"], "CONFIG_REQUIRED")

    def test_sync_requires_all_or_course_in_headless(self):
        code, stdout, _ = self._run_cli(["sync", "--json"])
        self.assertEqual(code, cli_headless.EXIT_ERROR)
        payload = json.loads(stdout)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error_code"], "INVALID_ARGS")

    def test_announcements_and_agenda_json(self):
        future_iso = (datetime.now(timezone.utc) + timedelta(days=5)).isoformat()
        past_iso = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()

        mock_client = MagicMock()
        mock_client.get_courses.return_value = SAMPLE_COURSES[:1]
        mock_client.get_course_evaluations.return_value = [
            {"id": "e1", "title": "Examen Parcial", "due_date": future_iso, "description_md": "Entra semanas 1-7", "points_possible": 20},
            {"id": "e2", "title": "PC1 Pasada", "due_date": past_iso, "description_md": "Pasada", "points_possible": 20},
        ]
        mock_client.get_course_announcements.return_value = [
            {"id": "a1", "title": "Cambio de aula", "body_md": "Nos vemos en B-302", "created": future_iso},
        ]

        with patch("cli_headless.is_institution_configured", return_value=True), \
             patch("cli_headless.verify_session", return_value={"id": "_u1"}), \
             patch("cli_headless.UltraClient", return_value=mock_client):
            code_ag, out_ag, _ = self._run_cli(["agenda", "--upcoming", "--days", "14", "--json"])
            code_an, out_an, _ = self._run_cli(["announcements", "--course", "moviles", "--limit", "5", "--json"])

        self.assertEqual(code_ag, cli_headless.EXIT_OK)
        ag_json = json.loads(out_ag)
        self.assertEqual(ag_json["data"]["count"], 1)
        self.assertEqual(ag_json["data"]["evaluations"][0]["title"], "Examen Parcial")
        self.assertEqual(ag_json["data"]["evaluations"][0]["description_md"], "Entra semanas 1-7")

        self.assertEqual(code_an, cli_headless.EXIT_OK)
        an_json = json.loads(out_an)
        self.assertEqual(an_json["data"]["count"], 1)
        self.assertEqual(an_json["data"]["announcements"][0]["body_md"], "Nos vemos en B-302")

    def test_sync_course_delta_tracking(self):
        mock_client = MagicMock()
        mock_client.get_course_evaluations.return_value = []
        mock_client.get_course_announcements.return_value = []
        mock_client.get_course_contents_tree.return_value = [
            {
                "id": "_n1",
                "title": "Semana 01",
                "handler": "resource/x-bb-folder",
                "has_children": True,
                "description_md": "",
                "raw_body": "",
                "attachments": [],
                "embedded_files": [],
                "external_url": None,
                "children": [
                    {
                        "id": "_n2",
                        "title": "Datos",
                        "handler": "resource/x-bb-file",
                        "has_children": False,
                        "description_md": "",
                        "raw_body": "",
                        "attachments": [
                            {"id": "att1", "fileName": "notas.csv", "downloadUrl": "/dl/notas.csv"}
                        ],
                        "embedded_files": [],
                        "external_url": None,
                        "children": [],
                    }
                ],
            }
        ]

        def fake_download(url, dest_path: Path):
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            dest_path.write_text("col1,col2\n1,2\n", encoding="utf-8")
            return True

        mock_client.download_file.side_effect = fake_download

        org = CourseNotebookOrganizer(mock_client, output_dir=self.temp_dir / "sync_out")
        first = org.sync_course(SAMPLE_COURSES[0])
        self.assertEqual(len(first["new_files"]), 1)
        self.assertEqual(len(first["existing_files"]), 0)
        self.assertEqual(len(first["converted_md_files"]), 1)
        self.assertTrue(Path(first["skill_md"]).exists())

        # Segunda sincronización: el archivo ya existe -> 0 nuevos, 1 existente
        second = org.sync_course(SAMPLE_COURSES[0])
        self.assertEqual(len(second["new_files"]), 0)
        self.assertEqual(len(second["existing_files"]), 1)

    def test_skill_install_and_path(self):
        fake_home = self.temp_dir / "fake_home"
        fake_home.mkdir()
        results = config.install_operator_skill(target="all", home=fake_home)
        self.assertEqual(len(results), 3)
        for r in results:
            p = Path(r["path"])
            self.assertTrue(p.exists())
            self.assertIn("name: blackboard-cli", p.read_text(encoding="utf-8"))

        code, stdout, _ = self._run_cli(["skill", "path", "--json"])
        self.assertEqual(code, cli_headless.EXIT_OK)
        payload = json.loads(stdout)
        self.assertTrue(payload["ok"])
        self.assertTrue(Path(payload["data"]["path"]).exists())

    def test_config_folder_json(self):
        custom_dir = self.temp_dir / "custom_notebooks"
        code, stdout, _ = self._run_cli(["config", "folder", "--set", str(custom_dir), "--json"])
        self.assertEqual(code, cli_headless.EXIT_OK)
        payload = json.loads(stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(Path(payload["data"]["output_dir"]), custom_dir.resolve())


if __name__ == "__main__":
    unittest.main()
