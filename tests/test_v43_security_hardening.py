"""
v4.3.1 focused security and integrity integration tests.

All database mutations are performed in rollback-only transactions.
"""

import os
import tempfile
import unittest
from unittest.mock import patch

import psycopg2
from psycopg2 import sql
from fastapi.testclient import TestClient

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


class RollbackDatabaseTestCase(unittest.TestCase):
    """Base class for tests that always roll back database mutations."""

    def setUp(self):
        self.conn = psycopg2.connect(**_db_config())
        self.conn.autocommit = False
        self.cur = self.conn.cursor()

    def tearDown(self):
        try:
            self.conn.rollback()
        finally:
            self.cur.close()
            self.conn.close()

    def _one_stock_and_location(self):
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
        row = self.cur.fetchone()
        self.assertIsNotNone(row)
        return row

    def _insert_transaction(self, txn_type, txn_date, loc_id, wh_id, reference):
        self.cur.execute(
            """
            INSERT INTO transactions (
                txn_type, location_id, warehouse_id, user_id,
                reference_no, department_requestor, txn_date, remarks
            )
            VALUES (
                %s, %s, %s, 3, %s, 'Housekeeping', %s,
                'v4.3.1 rollback-only security test'
            )
            RETURNING txn_id;
            """,
            (txn_type, loc_id, wh_id, reference, txn_date),
        )
        return self.cur.fetchone()[0]


class TestFiscalPeriodBoundaryAndTypes(RollbackDatabaseTestCase):
    def test_closed_boundary_and_transaction_types(self):
        stock_id, item_id, wh_id, loc_id, batch_no, qty_before, uom, cost = (
            self._one_stock_and_location()
        )
        del item_id, batch_no, uom, cost

        for txn_type in ("ISSUE", "RECEIVING", "RETURN", "ADJUSTMENT"):
            savepoint = f"sp_closed_{txn_type.lower()}"
            self.cur.execute(
                sql.SQL("SAVEPOINT {}").format(sql.Identifier(savepoint))
            )
            with self.assertRaises(psycopg2.Error) as ctx:
                self._insert_transaction(
                    txn_type,
                    "2026-07-31 23:59:59",
                    loc_id,
                    wh_id,
                    f"UNITTEST-CLOSED-{txn_type}",
                )
            self.assertIn("ACCOUNTING PERIOD LOCK", str(ctx.exception))
            self.cur.execute(
                sql.SQL("ROLLBACK TO SAVEPOINT {}").format(sql.Identifier(savepoint))
            )

            self.cur.execute(
                "SELECT qty_on_hand FROM inventory_stock WHERE stock_id = %s;",
                (stock_id,),
            )
            self.assertEqual(self.cur.fetchone()[0], qty_before)

        self.cur.execute("SAVEPOINT sp_closed_last_day;")
        with self.assertRaises(psycopg2.Error) as ctx:
            self._insert_transaction(
                "ISSUE",
                "2026-07-31 23:59:59",
                loc_id,
                wh_id,
                "UNITTEST-CLOSED-JULY-LAST-DAY",
            )
        self.assertIn("ACCOUNTING PERIOD LOCK", str(ctx.exception))
        self.cur.execute("ROLLBACK TO SAVEPOINT sp_closed_last_day;")

        open_txn_id = self._insert_transaction(
            "ISSUE",
            "2026-08-01 00:00:00",
            loc_id,
            wh_id,
            "UNITTEST-OPEN-AUGUST-FIRST-DAY",
        )
        self.assertIsNotNone(open_txn_id)

    def test_soft_close_matches_actual_lock_behavior(self):
        _stock_id, _item_id, wh_id, loc_id, _batch_no, _qty, _uom, _cost = (
            self._one_stock_and_location()
        )

        self.cur.execute(
            """
            UPDATE accounting_periods
            SET period_status = 'SOFT_CLOSE'
            WHERE period_code = '2026-08';
            """
        )

        txn_id = self._insert_transaction(
            "ADJUSTMENT",
            "2026-08-15 12:00:00",
            loc_id,
            wh_id,
            "UNITTEST-SOFT-CLOSE-ADJUSTMENT",
        )
        self.assertIsNotNone(txn_id)

        self.cur.execute(
            "SELECT period_status FROM accounting_periods WHERE period_code = '2026-08';"
        )
        self.assertEqual(self.cur.fetchone()[0], "SOFT_CLOSE")


class TestCryptographicTamperAndRBAC(RollbackDatabaseTestCase):
    def test_tampering_disables_trigger_then_chain_verifier_detects_row(self):
        self.cur.execute("SELECT MIN(log_id) FROM audit_logs;")
        target_id = self.cur.fetchone()[0]
        self.assertIsNotNone(target_id)

        self.cur.execute(
            "ALTER TABLE audit_logs DISABLE TRIGGER trg_prevent_audit_tampering;"
        )
        try:
            self.cur.execute(
                """
                UPDATE audit_logs
                SET discrepancy_amount = COALESCE(discrepancy_amount, 0) + 12345.67
                WHERE log_id = %s;
                """,
                (target_id,),
            )
        finally:
            self.cur.execute(
                "ALTER TABLE audit_logs ENABLE TRIGGER trg_prevent_audit_tampering;"
            )

        self.cur.execute(
            """
            SELECT is_valid, total_checked, broken_at_log_id, verification_message
            FROM fn_verify_audit_chain();
            """
        )
        is_valid, _total_checked, broken_id, message = self.cur.fetchone()
        self.assertFalse(is_valid)
        self.assertEqual(broken_id, target_id)
        self.assertIn("TAMPER", message)

    def test_rbac_roles_cannot_mutate_audit_or_period_tables(self):
        roles = (
            "hotel_app_writer",
            "hotel_auditor_readonly",
            "hotel_audit_investigator",
        )

        for role in roles:
            operations = (
                "UPDATE audit_logs SET discrepancy_amount = 0 "
                "WHERE log_id = (SELECT MIN(log_id) FROM audit_logs);",
                "DELETE FROM audit_logs "
                "WHERE log_id = (SELECT MIN(log_id) FROM audit_logs);",
                "TRUNCATE TABLE audit_logs;",
                "UPDATE accounting_periods SET period_status = 'OPEN' "
                "WHERE period_code = '2026-04';",
            )
            for operation_index, operation in enumerate(operations):
                savepoint = f"sp_{role}_{operation_index}"
                self.cur.execute(
                    sql.SQL("SAVEPOINT {}").format(sql.Identifier(savepoint))
                )
                self.cur.execute(
                    sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role))
                )
                with self.assertRaises(psycopg2.Error):
                    self.cur.execute(operation)
                self.cur.execute(
                    sql.SQL("ROLLBACK TO SAVEPOINT {}").format(sql.Identifier(savepoint))
                )
                self.cur.execute("RESET ROLE;")


class TestGLIdempotency(RollbackDatabaseTestCase):
    def test_gl_batch_is_balanced_and_identical_when_exported_twice(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            first_csv = os.path.join(tmpdir, "first.csv")
            first_xlsx = os.path.join(tmpdir, "first.xlsx")
            second_csv = os.path.join(tmpdir, "second.csv")
            second_xlsx = os.path.join(tmpdir, "second.xlsx")

            first = export_gl_batch(
                batch_ref=DEFAULT_BATCH_REF,
                output_csv_path=first_csv,
                output_xlsx_path=first_xlsx,
                connection=self.conn,
            )
            second = export_gl_batch(
                batch_ref=DEFAULT_BATCH_REF,
                output_csv_path=second_csv,
                output_xlsx_path=second_xlsx,
                connection=self.conn,
            )

            self.assertTrue(first["is_balanced"])
            self.assertTrue(second["is_balanced"])
            self.assertEqual(first["line_count"], second["line_count"])
            self.assertEqual(first["total_debit_eur"], second["total_debit_eur"])
            self.assertEqual(first["total_credit_eur"], second["total_credit_eur"])

            self.cur.execute(
                "SELECT COUNT(*), COALESCE(SUM(debit_eur), 0), "
                "COALESCE(SUM(credit_eur), 0) "
                "FROM gl_journal_entries WHERE batch_ref = %s;",
                (DEFAULT_BATCH_REF,),
            )
            count, debit, credit = self.cur.fetchone()
            self.assertEqual(count, second["line_count"])
            self.assertAlmostEqual(float(debit), second["total_debit_eur"], places=2)
            self.assertAlmostEqual(float(credit), second["total_credit_eur"], places=2)
            self.assertAlmostEqual(float(debit), float(credit), places=2)


class TestFailClosedFastAPIAuth(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_missing_key_keeps_health_public_but_protected_routes_503(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AUDIT_API_KEY", None)
            health = self.client.get("/health")
            self.assertEqual(health.status_code, 200)

            for url in (
                "/api/v1/audit/verify-chain",
                "/api/v1/accounting/periods",
            ):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(
                    response.json()["detail"],
                    "AUDIT_API_KEY is not configured on the server.",
                )

    def test_configured_key_requires_correct_header(self):
        with patch.dict(
            os.environ,
            {"AUDIT_API_KEY": "ci-test-only-key"},
            clear=False,
        ):
            verify_url = "/api/v1/audit/verify-chain"
            self.assertEqual(self.client.get(verify_url).status_code, 401)
            self.assertEqual(
                self.client.get(
                    verify_url,
                    headers={"X-API-Key": "wrong-key"},
                ).status_code,
                401,
            )
            self.assertEqual(
                self.client.get(
                    verify_url,
                    headers={"X-API-Key": "ci-test-only-key"},
                ).status_code,
                200,
            )
