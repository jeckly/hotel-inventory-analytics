"""
tests/test_v43_accounting_close.py
==================================
Enterprise v4.3 Test Suite verifying:
  1. USALI Fiscal Period Close Lock (`trg_00_enforce_fiscal_period_lock` BEFORE stock deduction)
  2. Period Re-Open Audit Guard (`trg_audit_period_status_change` + RBAC protection)
  3. Idempotent Double-Entry USALI GL Sub-Ledger Exporter (`analytics/gl_exporter.py`)
  4. Multi-Property Governance Benchmark (`v_property_benchmark_scorecard`) & `cli.py`
  5. FastAPI v4.3 Accounting Close & Benchmark Endpoints (`api/main.py`)

All DB-mutating tests run inside isolated transactions rolled back in `tearDown()`.

Run:
  python -m unittest discover -s tests -v
"""

import contextlib
import csv
import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch

import openpyxl
import psycopg2
from fastapi.testclient import TestClient

import cli
from analytics.gl_exporter import DEFAULT_BATCH_REF, export_gl_batch
from api.main import app


def _db_config():
    return {
        "host": os.getenv("PGHOST", "localhost"),
        "port": int(os.getenv("PGPORT", "5432")),
        "dbname": os.getenv("PGDATABASE", "inventory_db"),
        "user": os.getenv("PGUSER", "postgres"),
        "password": os.getenv("PGPASSWORD", "postgres"),
    }


class TestFiscalPeriodCloseLock(unittest.TestCase):
    """Verify CLOSED fiscal periods block backdated inserts & period changes are audited."""

    def setUp(self):
        self.conn = psycopg2.connect(**_db_config())
        self.conn.autocommit = False
        self.cur = self.conn.cursor()

    def tearDown(self):
        if self.conn:
            self.conn.rollback()
            self.cur.close()
            self.conn.close()

    def test_01_closed_period_blocks_insert_before_stock_deduction_and_open_succeeds(self):
        """CLOSED period 2026-05 raises ACCOUNTING PERIOD LOCK; OPEN period 2026-09 succeeds."""
        self.cur.execute(
            """
            SELECT s.stock_id, s.item_id, s.warehouse_id, w.location_id,
                   s.batch_no, s.qty_on_hand, i.usage_uom, COALESCE(i.unit_cost, 1.00)
            FROM inventory_stock s
            JOIN warehouses w ON s.warehouse_id = w.warehouse_id
            JOIN items i ON s.item_id = i.item_id
            WHERE s.qty_on_hand >= 25
            ORDER BY s.stock_id ASC
            LIMIT 1;
            """
        )
        stock_id, item_id, wh_id, loc_id, batch_no, qty_before, uom, cost = self.cur.fetchone()

        self.cur.execute("SELECT COUNT(*) FROM audit_logs;")
        audit_cnt_before = self.cur.fetchone()[0]

        # 1. Backdated insert in CLOSED period 2026-05 must fail immediately on trg_00_
        self.cur.execute("SAVEPOINT sp_closed_insert;")
        with self.assertRaises(psycopg2.Error) as ctx:
            self.cur.execute(
                """
                INSERT INTO transactions (
                    txn_type, location_id, warehouse_id, user_id,
                    reference_no, department_requestor, txn_date, remarks
                )
                VALUES (
                    'ISSUE', %s, %s, 3,
                    'UNITTEST-CLOSED-MAY', 'Housekeeping', '2026-05-15 10:00:00',
                    'Closed period backdate test'
                );
                """,
                (loc_id, wh_id),
            )
        self.assertIn("ACCOUNTING PERIOD LOCK", str(ctx.exception))
        self.cur.execute("ROLLBACK TO SAVEPOINT sp_closed_insert;")

        # Stock and audit_logs remain untouched
        self.cur.execute("SELECT qty_on_hand FROM inventory_stock WHERE stock_id = %s;", (stock_id,))
        self.assertEqual(self.cur.fetchone()[0], qty_before)
        self.cur.execute("SELECT COUNT(*) FROM audit_logs;")
        self.assertEqual(self.cur.fetchone()[0], audit_cnt_before)

        # 2. Insert in OPEN period 2026-09 succeeds and deducts stock normally
        self.cur.execute(
            """
            INSERT INTO transactions (
                txn_type, location_id, warehouse_id, user_id,
                reference_no, department_requestor, txn_date, remarks
            )
            VALUES (
                'ISSUE', %s, %s, 3,
                'UNITTEST-OPEN-SEP', 'Housekeeping', '2026-09-15 10:00:00',
                'Open period adjustment test'
            )
            RETURNING txn_id;
            """,
            (loc_id, wh_id),
        )
        txn_id = self.cur.fetchone()[0]
        self.cur.execute(
            """
            INSERT INTO transaction_lines (txn_id, item_id, quantity, uom, unit_price, batch_no)
            VALUES (%s, %s, 5, %s, %s, %s);
            """,
            (txn_id, item_id, uom, cost, batch_no),
        )
        self.cur.execute("SELECT qty_on_hand FROM inventory_stock WHERE stock_id = %s;", (stock_id,))
        self.assertEqual(self.cur.fetchone()[0], qty_before - 5)

    def test_02_period_status_change_logged_and_non_controller_blocked(self):
        """Non-controller role cannot update accounting_periods; status toggle logs CRITICAL audit."""
        self.cur.execute("SAVEPOINT sp_rbac_period;")
        self.cur.execute("SET LOCAL ROLE hotel_app_writer;")
        with self.assertRaises(psycopg2.Error) as ctx:
            self.cur.execute(
                "UPDATE accounting_periods SET period_status = 'OPEN' WHERE period_code = '2026-05';"
            )
        self.assertIn("permission denied", str(ctx.exception).lower())
        self.cur.execute("ROLLBACK TO SAVEPOINT sp_rbac_period;")

        # Controller re-opening CLOSED period triggers PERIOD_STATUS_CHANGE + intact SHA-256 chain
        self.cur.execute(
            """
            UPDATE accounting_periods
            SET period_status = 'OPEN', closed_by = 'Test Controller'
            WHERE period_code = '2026-05';
            """
        )
        self.cur.execute(
            """
            SELECT flag_type, severity_level, details
            FROM audit_logs
            WHERE flag_type = 'PERIOD_STATUS_CHANGE'
            ORDER BY log_id DESC
            LIMIT 1;
            """
        )
        row = self.cur.fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row[0], "PERIOD_STATUS_CHANGE")
        self.assertEqual(row[1], "CRITICAL")
        self.assertIn("2026-05", row[2])

        self.cur.execute("SELECT is_valid FROM fn_verify_audit_chain();")
        self.assertTrue(self.cur.fetchone()[0])


class TestUSALIGLExporter(unittest.TestCase):
    """Verify idempotent USALI double-entry GL export & Trial Balance equality."""

    def test_03_gl_exporter_balanced_csv_and_excel(self):
        """export_gl_batch creates balanced journals (D == C > 0) and valid CSV/XLSX outputs."""
        conn = psycopg2.connect(**_db_config())
        conn.autocommit = False
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                csv_file = os.path.join(tmpdir, "GL_Batch.csv")
                xlsx_file = os.path.join(tmpdir, "GL_Batch.xlsx")

                summary = export_gl_batch(
                    output_csv_path=csv_file,
                    output_xlsx_path=xlsx_file,
                    connection=conn,
                )

                self.assertTrue(summary["is_balanced"])
                self.assertGreater(summary["line_count"], 0)
                self.assertGreater(summary["total_debit_eur"], 0.0)
                self.assertAlmostEqual(
                    summary["total_debit_eur"],
                    summary["total_credit_eur"],
                    places=2,
                )
                self.assertTrue(os.path.exists(csv_file))
                self.assertTrue(os.path.exists(xlsx_file))

                # Verify CSV parses cleanly and sums balance
                with open(csv_file, "r", encoding="utf-8") as f:
                    rows = list(csv.DictReader(f))
                self.assertEqual(len(rows), summary["line_count"])
                csv_d = round(sum(float(r["debit_eur"]) for r in rows), 2)
                csv_c = round(sum(float(r["credit_eur"]) for r in rows), 2)
                self.assertAlmostEqual(csv_d, csv_c, places=2)

                # Verify Excel workbook contains all 3 USALI sheets
                wb = openpyxl.load_workbook(xlsx_file)
                self.assertEqual(
                    wb.sheetnames,
                    ["GL_Journal_Lines", "Trial_Balance_Summary", "USALI_Chart_of_Accounts"],
                )
        finally:
            conn.rollback()
            conn.close()


class TestPropertyBenchmarkAndCLI(unittest.TestCase):
    """Verify multi-property scorecard accuracy & Unified CLI JSON output."""

    def test_04_property_benchmark_and_cli_status_json(self):
        """v_property_benchmark_scorecard reconciles without fan-out; cli.py status returns JSON."""
        conn = psycopg2.connect(**_db_config())
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM v_property_benchmark_scorecard;")
                rows = cur.fetchall()
                props = {r[0]: r for r in rows}
                self.assertIn("Grand Hotel Berlin", props)
                self.assertIn("City Hotel Frankfurt", props)
                self.assertIn("Riverside Hotel München", props)

                for r in rows:
                    self.assertIn(r[8], ("A", "B", "C"))
                    self.assertGreater(float(r[1]), 0.0)

                total_recovered_bench = round(sum(float(r[7]) for r in rows), 2)
                cur.execute("SELECT COALESCE(SUM(total_recovered_eur), 0) FROM v_case_resolution_summary;")
                total_recovered_cases = round(float(cur.fetchone()[0]), 2)
                self.assertAlmostEqual(total_recovered_bench, total_recovered_cases, places=2)
        finally:
            conn.close()

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli.main(["status", "--json"])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertEqual(data["version"], "4.3.2")
        self.assertTrue(data["ledger"]["is_valid"])
        self.assertTrue(data["gl_batch"]["is_balanced"])
        self.assertEqual(data["gl_batch"]["batch_ref"], DEFAULT_BATCH_REF)
        self.assertEqual(data["periods"]["closed_count"], 4)
        self.assertGreaterEqual(data["periods"]["open_count"], 5)
        self.assertTrue(data["governance"]["all_compliant"])


class TestFastAPIV43Accounting(unittest.TestCase):
    """Verify v4.3 FastAPI accounting endpoints & X-API-Key security."""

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

    def test_05_v43_accounting_endpoints_security_and_payloads(self):
        """All 3 v4.3 endpoints enforce X-API-Key and return structured accounting payloads."""
        urls = [
            "/api/v1/accounting/property-benchmark",
            "/api/v1/accounting/gl-journals",
            "/api/v1/accounting/periods",
        ]
        for url in urls:
            self.assertIn(self.client.get(url).status_code, (401, 403))
            self.assertIn(
                self.client.get(url, headers={"X-API-Key": "invalid-key"}).status_code,
                (401, 403),
            )

        r_bench = self.client.get(urls[0], headers=self.valid_headers)
        self.assertEqual(r_bench.status_code, 200)
        bench_data = r_bench.json()
        self.assertGreaterEqual(bench_data["property_count"], 3)
        self.assertGreater(bench_data["total_leakage_eur"], 0.0)

        r_gl = self.client.get(urls[1], headers=self.valid_headers)
        self.assertEqual(r_gl.status_code, 200)
        gl_data = r_gl.json()
        self.assertTrue(gl_data["is_balanced"])
        self.assertGreater(gl_data["line_count"], 0)
        self.assertAlmostEqual(
            gl_data["total_debit_eur"], gl_data["total_credit_eur"], places=2
        )

        r_per = self.client.get(urls[2], headers=self.valid_headers)
        self.assertEqual(r_per.status_code, 200)
        per_data = r_per.json()
        self.assertEqual(per_data["closed_count"], 4)
        self.assertGreaterEqual(per_data["open_count"], 5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
