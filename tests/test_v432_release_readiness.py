"""Static release-readiness tests; this module never connects to or mutates a database."""

import ast
import json
import re
import unittest
from pathlib import Path

import yaml

from api.main import app
from scripts.release_check import local_markdown_link_errors, tracked_python_files
from scripts.verify_docker_bootstrap import inspect_compose


ROOT = Path(__file__).resolve().parents[1]
LEGACY_KEY = "hotel-audit-dev-key-" + "2026"


def operation_set(schema):
    methods = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}
    return {
        (path, method.lower())
        for path, items in schema.get("paths", {}).items()
        for method in items
        if method.lower() in methods
    }


class TestV432ReleaseReadiness(unittest.TestCase):
    def test_openapi_snapshot_is_valid_and_matches_live_operations(self):
        snapshot_path = ROOT / "docs" / "openapi_v4.3.json"
        snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
        live = app.openapi()
        self.assertEqual(operation_set(snapshot), operation_set(live))
        schemes = snapshot["components"]["securitySchemes"].values()
        self.assertTrue(
            any(
                scheme.get("type") == "apiKey"
                and scheme.get("name") == "X-API-Key"
                for scheme in schemes
            )
        )
        self.assertEqual(len(operation_set(live)), 13)

    def test_compose_yaml_and_init_mounts_are_valid(self):
        compose_path = ROOT / "docker-compose.yml"
        compose = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
        self.assertIn("postgres", compose["services"])
        self.assertIn("api", compose["services"])
        self.assertIn("dashboard", compose["services"])
        self.assertIn(
            "localhost:8000/health",
            " ".join(str(part) for part in compose["services"]["api"]["healthcheck"]["test"]),
        )
        self.assertNotIn(LEGACY_KEY, compose_path.read_text(encoding="utf-8"))
        _compose, mounts, _mock_data = inspect_compose()
        numbers = [number for number, _target, _source in mounts]
        self.assertEqual(numbers, list(range(1, len(numbers) + 1)))
        self.assertEqual(len({target for _number, target, _source in mounts}), len(mounts))
        self.assertEqual(len(mounts), 13)

    def test_readme_and_docs_markdown_links_resolve_locally(self):
        self.assertEqual(local_markdown_link_errors(), [])

    def test_tracked_python_parses_and_contains_no_legacy_key(self):
        python_paths = tracked_python_files()
        self.assertTrue(python_paths)
        for relative in python_paths:
            source = (ROOT / relative).read_text(encoding="utf-8")
            with self.subTest(path=relative):
                ast.parse(source, filename=relative)
                self.assertNotIn(LEGACY_KEY, source)

    def test_runtime_requirements_docs_and_repo_facts_are_current(self):
        requirements = {
            line.strip().lower().replace("_", "-")
            for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        }
        core = {"psycopg2-binary", "pandas", "numpy", "openpyxl", "streamlit", "plotly",
                "matplotlib", "seaborn", "fastapi", "uvicorn"}
        self.assertTrue(core.issubset(requirements))
        for relative in (
            "docs/ARCHITECTURE_AND_DATA_MODEL.md",
            "docs/CASE_STUDY_STAR.md",
            "docs/INTERVIEW_QA.md",
        ):
            self.assertGreater((ROOT / relative).stat().st_size, 0)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("4.3.2", readme)
        self.assertIn("docs/ARCHITECTURE_AND_DATA_MODEL.md", readme)
        self.assertIn("docs/CASE_STUDY_STAR.md", readme)
        self.assertIn("docs/INTERVIEW_QA.md", readme)
        self.assertIn("docs/openapi_v4.3.json", readme)

        route_count = sum(
            1
            for methods in app.openapi()["paths"].values()
            for method in methods
            if method in {"get", "put", "post", "delete", "options", "head", "patch", "trace"}
        )
        self.assertEqual(route_count, 13)
        test_modules = list((ROOT / "tests").glob("test_*.py"))
        self.assertEqual(len(test_modules), 7)
        dashboard = (ROOT / "app_dashboard.py").read_text(encoding="utf-8")
        tabs = re.search(r"st\.tabs\(\s*\[(.*?)\]\s*\)", dashboard, re.DOTALL)
        self.assertIsNotNone(tabs)
        self.assertEqual(tabs.group(1).count('"'), 18)
