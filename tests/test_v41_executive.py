"""
tests/test_v41_executive.py
============================
Enterprise v4.1 Test Suite verifying:
  1. Defense-in-Depth RBAC Privilege Enforcement (`SET LOCAL ROLE` tests)
  2. Big-4 Printable Audit Dossier Generation (`HTML` & `Markdown`)
  3. Plain-English Executive Q&A Engine & Morning GM Briefing Dispatcher
  4. FastAPI v4.1 Executive Endpoints via `TestClient`

Database tests run inside isolated transactions rolled back in `tearDown()`.

Run:
  python -m unittest discover -s tests -v
"""

import os
import tempfile
import unittest
from unittest.mock import patch

import psycopg2
from fastapi.testclient import TestClient

from analytics.alert_dispatcher import build_morning_briefing
from analytics.executive_qa import (
    SUGGESTED_EXECUTIVE_PROMPTS,
    answer_executive_question,
)
from analytics.memo_generator import generate_audit_dossier
from api.main import app


class TestRBACGovernance(unittest.TestCase):
    """Verify PostgreSQL Segregation of Duties across writer and auditor roles."""

    @classmethod
    def setUpClass(cls):
        cls.db_config = {
            "host": os.getenv("PGHOST", "localhost"),
            "port": int(os.getenv("PGPORT", "5432")),
            "dbname": os.getenv("PGDATABASE", "inventory_db"),
            "user": os.getenv("PGUSER", "postgres"),
            "password": os.getenv("PGPASSWORD", "postgres"),
        }

    def setUp(self):
        self.conn = psycopg2.connect(**self.db_config)
        self.conn.autocommit = False
        self.cur = self.conn.cursor()

    def tearDown(self):
        if self.conn:
            self.conn.rollback()
            self.cur.close()
            self.conn.close()

    def test_01_hotel_app_writer_cannot_delete_audit_logs(self):
        """RBAC enforcement: SET LOCAL ROLE hotel_app_writer blocks DELETE on audit_logs."""
        self.cur.execute("SELECT MIN(log_id) FROM audit_logs;")
        target_id = self.cur.fetchone()[0]
        self.assertIsNotNone(target_id)

        self.cur.execute("SAVEPOINT sp_rbac_writer;")
        self.cur.execute("SET LOCAL ROLE hotel_app_writer;")
        with self.assertRaises(psycopg2.Error) as ctx:
            self.cur.execute(
                "DELETE FROM audit_logs WHERE log_id = %s;",
                (target_id,),
            )
        err_msg = str(ctx.exception).lower()
        self.assertTrue(
            ("permission denied" in err_msg) or ("security violation" in err_msg),
            f"Unexpected error message: {ctx.exception}",
        )
        self.cur.execute("ROLLBACK TO SAVEPOINT sp_rbac_writer;")

    def test_02_hotel_auditor_readonly_sod_compliance(self):
        """RBAC enforcement: hotel_auditor_readonly can verify chain but cannot write."""
        self.cur.execute("SAVEPOINT sp_rbac_auditor;")
        self.cur.execute("SET LOCAL ROLE hotel_auditor_readonly;")

        # Allowed: read governance view & verify hash chain
        self.cur.execute(
            "SELECT COUNT(*), COUNT(*) FILTER (WHERE sod_compliance_status LIKE 'COMPLIANT%') "
            "FROM v_security_governance_status;"
        )
        total_rules, compliant_rules = self.cur.fetchone()
        self.assertGreater(total_rules, 0)
        self.assertEqual(total_rules, compliant_rules)

        self.cur.execute("SELECT is_valid FROM fn_verify_audit_chain();")
        self.assertTrue(self.cur.fetchone()[0])

        # Blocked: write into transactions
        with self.assertRaises(psycopg2.Error) as ctx:
            self.cur.execute(
                "INSERT INTO transactions (txn_type, location_id, user_id) VALUES ('ISSUE', 1, 1);"
            )
        self.assertIn("permission denied", str(ctx.exception).lower())
        self.cur.execute("ROLLBACK TO SAVEPOINT sp_rbac_auditor;")


class TestExecutiveModules(unittest.TestCase):
    """Verify Dossier generator, Plain-English Q&A, and Alert Dispatcher."""

    def test_03_memo_generator_outputs_and_watchlist_evidence(self):
        """Big-4 Memo Generator creates HTML & MD dossiers with CRITICAL_WATCHLIST actors."""
        with tempfile.TemporaryDirectory() as tmpdir:
            res = generate_audit_dossier(output_dir=tmpdir)
            md_path = res["markdown_path"]
            html_path = res["html_path"]

            self.assertTrue(os.path.exists(md_path))
            self.assertTrue(os.path.exists(html_path))

            with open(md_path, "r", encoding="utf-8") as f:
                md_text = f.read()
            with open(html_path, "r", encoding="utf-8") as f:
                html_text = f.read()

            for expected in ("Claudia Zimmermann", "Petra Schreiber", "CONFIDENTIAL"):
                self.assertIn(expected, md_text)
                self.assertIn(expected, html_text)

            self.assertIn("Finance Controller", html_text)
            self.assertIn("General Manager", html_text)

    def test_04_plain_english_qa_and_morning_briefing(self):
        """Plain-English Q&A and Morning Alert Dispatcher return valid business summaries."""
        for prompt in SUGGESTED_EXECUTIVE_PROMPTS:
            ans = answer_executive_question(prompt)
            self.assertTrue(isinstance(ans["answer"], str) and len(ans["answer"]) > 30)
            self.assertIsInstance(ans["evidence_table"], list)
            self.assertGreater(len(ans["evidence_table"]), 0)

        brief = build_morning_briefing(persist=False)
        self.assertTrue(brief["ledger_status"]["is_valid"])
        self.assertIn("email_gm_digest", brief)
        self.assertIn("slack_finance_digest", brief)
        self.assertGreater(len(brief["critical_watchlist"]), 0)
        self.assertGreater(len(brief["urgent_reorders"]), 0)
        self.assertGreater(len(brief["recent_outbox"]), 0)


class TestFastAPIV41Executive(unittest.TestCase):
    """Verify FastAPI v4.1 executive endpoints and X-API-Key security."""

    @classmethod
    def setUpClass(cls):
        cls.env_patch = patch.dict(
            os.environ,
            {"AUDIT_API_KEY": "ci-test-only-key"},
            clear=False,
        )
        cls.env_patch.start()
        cls.addClassCleanup(cls.env_patch.stop)
        cls.client = TestClient(app)
        cls.valid_headers = {
            "X-API-Key": "ci-test-only-key"
        }

    def test_05_v41_executive_endpoints_security_and_payloads(self):
        """New v4.1 endpoints enforce X-API-Key and return HTTP 200 structured payloads."""
        urls = [
            "/api/v1/alerts/morning-briefing",
            "/api/v1/executive/ask?q=How%20much%20money%20is%20leaking%3F",
            "/api/v1/governance/rbac",
        ]
        for url in urls:
            self.assertIn(self.client.get(url).status_code, (401, 403))

        r_brief = self.client.get(urls[0], headers=self.valid_headers)
        self.assertEqual(r_brief.status_code, 200)
        self.assertTrue(r_brief.json()["ledger_status"]["is_valid"])

        r_ask = self.client.get(urls[1], headers=self.valid_headers)
        self.assertEqual(r_ask.status_code, 200)
        self.assertEqual(r_ask.json()["intent"], "leakage")
        self.assertGreater(len(r_ask.json()["evidence_table"]), 0)

        r_rbac = self.client.get(urls[2], headers=self.valid_headers)
        self.assertEqual(r_rbac.status_code, 200)
        self.assertTrue(r_rbac.json()["overall_compliant"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
