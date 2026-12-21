"""
tests/test_v42_workflow.py
==========================
Enterprise v4.2 Test Suite verifying:
  1. Inbound Procurement Forensics (`v_procurement_price_anomalies`: Price Creep & Split-PO)
  2. Case Resolution State Machine (`audit_case_resolutions`, JSONB history & RBAC role)
  3. Atomic ETL Quarantine Pipeline (`analytics/etl_validator.py`)
  4. Offline 8-Slide Boardroom Pitch Deck Generator (`analytics/pitch_deck_generator.py`)
  5. FastAPI v4.2 Procurement & Case Recovery Endpoints (`api/main.py`)

Database-mutating unit tests execute inside isolated transactions rolled back in
`tearDown()` or remove only their synthetic test rows so seeded data and the 1,036-row
immutable `audit_logs` ledger stay untouched.

Run:
  python -m unittest discover -s tests -v
"""

import os
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd
import psycopg2
from fastapi.testclient import TestClient

from analytics.etl_validator import validate_and_ingest_batch
from analytics.pitch_deck_generator import generate_pitch_deck
from api.main import app


def _db_config():
    return {
        "host": os.getenv("PGHOST", "localhost"),
        "port": int(os.getenv("PGPORT", "5432")),
        "dbname": os.getenv("PGDATABASE", "inventory_db"),
        "user": os.getenv("PGUSER", "postgres"),
        "password": os.getenv("PGPASSWORD", "postgres"),
    }


class TestProcurementForensics(unittest.TestCase):
    """Verify v_procurement_price_anomalies flags Price Creep & Split-Voucher Structuring."""

    def setUp(self):
        self.conn = psycopg2.connect(**_db_config())
        self.cur = self.conn.cursor()

    def tearDown(self):
        self.cur.close()
        self.conn.close()

    def test_01_price_creep_and_split_voucher_detected(self):
        """Query v_procurement_price_anomalies and verify anomalies & overpayments."""
        self.cur.execute(
            """
            SELECT
                anomaly_category,
                COUNT(*),
                COALESCE(SUM(estimated_overpayment_eur), 0)
            FROM v_procurement_price_anomalies
            WHERE anomaly_category <> 'NORMAL'
            GROUP BY anomaly_category;
            """
        )
        rows = self.cur.fetchall()
        categories = {r[0]: (int(r[1]), float(r[2])) for r in rows}

        self.assertIn("PRICE_CREEP", categories)
        self.assertIn("SPLIT_VOUCHER_STRUCTURING", categories)
        self.assertGreater(sum(v[1] for v in categories.values()), 0.0)

        # Verify 3-way match quantity variance flags exist
        self.cur.execute(
            "SELECT COUNT(*) FROM v_procurement_price_anomalies WHERE has_3way_match_variance;"
        )
        self.assertGreater(self.cur.fetchone()[0], 0)


class TestCaseStateMachine(unittest.TestCase):
    """Verify state-machine trigger history, RBAC investigator role, and audit_logs immutability."""

    def setUp(self):
        self.conn = psycopg2.connect(**_db_config())
        self.conn.autocommit = False
        self.cur = self.conn.cursor()

    def tearDown(self):
        if self.conn:
            self.conn.rollback()
            self.cur.close()
            self.conn.close()

    def test_02_case_lifecycle_history_and_rbac(self):
        """INSERT/UPDATE case status updates JSONB history; investigator cannot touch audit_logs."""
        # Pick an audit_log entry not currently in audit_case_resolutions
        self.cur.execute(
            """
            SELECT log_id
            FROM audit_logs
            WHERE log_id NOT IN (SELECT log_id FROM audit_case_resolutions)
            ORDER BY log_id ASC
            LIMIT 1;
            """
        )
        row = self.cur.fetchone()
        self.assertIsNotNone(row)
        target_log_id = int(row[0])

        # Enforce RBAC role: hotel_audit_investigator can manage cases but NOT audit_logs
        self.cur.execute("SAVEPOINT sp_investigator;")
        self.cur.execute("SET LOCAL ROLE hotel_audit_investigator;")

        self.cur.execute(
            """
            INSERT INTO audit_case_resolutions (
                log_id, assigned_auditor, case_status, hr_action_taken, recovered_amount_eur
            )
            VALUES (%s, 'Test Investigator', 'OPEN', 'Initial triage', 0.00)
            RETURNING case_id, resolution_history;
            """,
            (target_log_id,),
        )
        case_id, hist1 = self.cur.fetchone()
        self.assertEqual(len(hist1), 1)
        self.assertIsNone(hist1[0]["old_status"])
        self.assertEqual(hist1[0]["new_status"], "OPEN")

        self.cur.execute(
            """
            UPDATE audit_case_resolutions
            SET case_status = 'RECOVERED', recovered_amount_eur = 42.50
            WHERE case_id = %s
            RETURNING resolution_history;
            """,
            (case_id,),
        )
        hist2 = self.cur.fetchone()[0]
        self.assertEqual(len(hist2), 2)
        self.assertEqual(hist2[1]["old_status"], "OPEN")
        self.assertEqual(hist2[1]["new_status"], "RECOVERED")

        # Investigator must be blocked from modifying audit_logs
        self.cur.execute("SAVEPOINT sp_audit_block;")
        with self.assertRaises(psycopg2.Error) as ctx:
            self.cur.execute(
                "DELETE FROM audit_logs WHERE log_id = %s;",
                (target_log_id,),
            )
        err_msg = str(ctx.exception).lower()
        self.assertTrue(
            ("permission denied" in err_msg) or ("security violation" in err_msg),
            f"Unexpected DB error: {ctx.exception}",
        )
        self.cur.execute("ROLLBACK TO SAVEPOINT sp_audit_block;")
        self.cur.execute("ROLLBACK TO SAVEPOINT sp_investigator;")

        # SHA-256 chain remains valid
        self.cur.execute("SELECT is_valid FROM fn_verify_audit_chain();")
        self.assertTrue(self.cur.fetchone()[0])


class TestETLValidator(unittest.TestCase):
    """Verify atomic batch validation & quarantine logging in etl_quarantine_logs."""

    def setUp(self):
        self.created_batches = []

    def tearDown(self):
        if self.created_batches:
            conn = psycopg2.connect(**_db_config())
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM etl_quarantine_logs WHERE batch_id = ANY(%s);",
                    (self.created_batches,),
                )
            conn.close()

    def test_03_mixed_batch_quarantine_dry_run(self):
        """Mixed valid + invalid DataFrame quarantines poisoned rows with <100% quality."""
        mixed_df = pd.DataFrame(
            {
                "txn_type": ["ISSUE", "RECEIVING", "ISSUE", "ADJUSTMENT", "ISSUE", "ISSUE"],
                "location_id": [1, 1, 1, 1, 1, 1],
                "warehouse_id": [1, 1, 99, 1, 1, 1],
                "user_id": [3, 2, 3, 6, 3, 3],
                "reference_no": [
                    "UNITTEST-ETL-001",
                    "UNITTEST-ETL-002",
                    "UNITTEST-ETL-003",
                    "UNITTEST-ETL-004",
                    "UNITTEST-ETL-005",
                    "UNITTEST-ETL-005",
                ],
                "txn_date": [
                    "2026-10-01",
                    "2026-10-02",
                    "2026-10-03",
                    "2099-01-01",
                    "2026-10-05",
                    "2026-10-06",
                ],
                "item_id": [2, 3, 9999, 4, 1, 1],
                "quantity": [50, 100, 10, -5, 20, 15],
                "unit_price": [0.22, 0.22, 0.30, 0.25, 0.15, 0.15],
            }
        )

        res = validate_and_ingest_batch(
            mixed_df, source_system="UNITTEST_ETL_V42", dry_run=True
        )
        self.created_batches.append(res["batch_id"])

        self.assertEqual(res["total_rows"], 6)
        self.assertEqual(res["passed_rows"], 3)
        self.assertEqual(res["quarantined_rows"], 3)
        self.assertLess(res["data_quality_score_pct"], 100.0)

        conn = psycopg2.connect(**_db_config())
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM etl_quarantine_logs WHERE batch_id = %s;",
                (res["batch_id"],),
            )
            db_q_count = cur.fetchone()[0]
        conn.close()
        self.assertEqual(db_q_count, 3)


class TestPitchDeckGenerator(unittest.TestCase):
    """Verify 8-slide offline HTML pitch deck generation."""

    def test_04_pitch_deck_contains_eight_slides_notes_and_print_css(self):
        """generate_pitch_deck writes valid 8-slide HTML with speaker notes and print CSS."""
        with tempfile.TemporaryDirectory() as tmpdir:
            out_file = os.path.join(tmpdir, "Executive_Board_Presentation.html")
            saved_path = generate_pitch_deck(output_path=out_file)
            self.assertTrue(os.path.exists(saved_path))

            with open(saved_path, "r", encoding="utf-8") as f:
                html = f.read()

            self.assertEqual(
                sum(1 for i in range(1, 9) if f'id="slide-{i}"' in html), 8
            )
            self.assertIn("@media print", html)
            self.assertIn("speaker-notes", html)
            self.assertIn("ArrowRight", html)
            self.assertIn("Claudia Zimmermann", html)
            self.assertIn("SPLIT_VOUCHER_STRUCTURING", html)


class TestFastAPIV42(unittest.TestCase):
    """Verify v4.2 FastAPI procurement & case recovery endpoints and X-API-Key security."""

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

    def test_05_v42_procurement_and_cases_endpoints(self):
        """v4.2 endpoints enforce X-API-Key, return procurement/case data, and upsert cleanly."""
        for url in ("/api/v1/procurement/anomalies", "/api/v1/cases/summary"):
            self.assertIn(self.client.get(url).status_code, (401, 403))
        self.assertIn(
            self.client.post(
                "/api/v1/cases/resolve",
                json={
                    "log_id": 1,
                    "assigned_auditor": "Unauthorized",
                    "case_status": "OPEN",
                },
            ).status_code,
            (401, 403),
        )

        # GET /api/v1/procurement/anomalies
        r_proc = self.client.get(
            "/api/v1/procurement/anomalies", headers=self.valid_headers
        )
        self.assertEqual(r_proc.status_code, 200)
        proc_json = r_proc.json()
        self.assertGreaterEqual(proc_json["count"], 6)
        self.assertGreater(proc_json["total_estimated_overpayment_eur"], 0.0)

        # GET /api/v1/cases/summary
        r_cases = self.client.get("/api/v1/cases/summary", headers=self.valid_headers)
        self.assertEqual(r_cases.status_code, 200)
        case_json = r_cases.json()
        self.assertGreaterEqual(case_json["total_cases"], 16)
        self.assertGreater(case_json["total_recovered_eur"], 0.0)

        # POST /api/v1/cases/resolve on an unused log_id, then remove synthetic test row
        conn = psycopg2.connect(**_db_config())
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT log_id FROM audit_logs
                WHERE log_id NOT IN (SELECT log_id FROM audit_case_resolutions)
                ORDER BY log_id ASC LIMIT 1;
                """
            )
            test_log_id = int(cur.fetchone()[0])
        conn.close()

        created_case_id = None
        try:
            r_res = self.client.post(
                "/api/v1/cases/resolve",
                headers=self.valid_headers,
                json={
                    "log_id": test_log_id,
                    "assigned_auditor": "API Integration Tester",
                    "case_status": "UNDER_INVESTIGATION",
                    "hr_action_taken": "Automated test check",
                    "recovered_amount_eur": 0.0,
                },
            )
            self.assertEqual(r_res.status_code, 200)
            res_data = r_res.json()
            created_case_id = res_data["case_id"]
            self.assertEqual(res_data["case_status"], "UNDER_INVESTIGATION")
            self.assertEqual(len(res_data["resolution_history"]), 1)
        finally:
            if created_case_id is not None:
                c_clean = psycopg2.connect(**_db_config())
                c_clean.autocommit = True
                with c_clean.cursor() as cur_c:
                    cur_c.execute(
                        "DELETE FROM audit_case_resolutions WHERE case_id = %s;",
                        (created_case_id,),
                    )
                c_clean.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
