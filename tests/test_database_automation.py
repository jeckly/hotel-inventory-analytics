"""
tests/test_database_automation.py
=================================
Automated PostgreSQL Database Trigger & Stored Procedure Test Suite (v3.0).

Verifies:
  1. `trg_auto_deduct_stock`: Real-time qty_on_hand deduction on ISSUE + negative-stock guard.
  2. `trg_audit_anomaly_check`: Automatic audit_logs insertion on month-end (day >= 28) ISSUE.
  3. `sp_reconcile_physical_inventory`: Stock opname discrepancy logging & stock synchronization.

All tests execute inside an isolated transaction and end with `conn.rollback()`
so production/portfolio data in `inventory_db` remains completely untouched.

Run:
  python -m unittest discover -s tests -v
"""

import os
import unittest
import psycopg2


class TestDatabaseAutomation(unittest.TestCase):
    """Integration tests for PostgreSQL triggers and stored procedures."""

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

    def _get_sample_stock_record(self, min_qty=20):
        """Fetch an active stock batch with enough qty_on_hand for test consumption."""
        self.cur.execute(
            """
            SELECT
                s.stock_id,
                s.item_id,
                s.warehouse_id,
                w.location_id,
                s.batch_no,
                s.qty_on_hand,
                i.usage_uom,
                COALESCE(i.unit_cost, 1.00)
            FROM inventory_stock s
            JOIN warehouses w ON s.warehouse_id = w.warehouse_id
            JOIN items i ON s.item_id = i.item_id
            WHERE s.qty_on_hand >= %s
            ORDER BY s.stock_id ASC
            LIMIT 1;
            """,
            (min_qty,),
        )
        row = self.cur.fetchone()
        self.assertIsNotNone(row, "Fixture error: No stock record found with sufficient quantity.")
        return row

    def test_01_auto_deduct_stock_on_issue_and_guard(self):
        """Test 1: Verify trg_auto_deduct_stock deducts qty_on_hand accurately on ISSUE."""
        stock_id, item_id, warehouse_id, location_id, batch_no, qty_before, uom, unit_cost = (
            self._get_sample_stock_record(min_qty=20)
        )
        deduct_qty = 7

        # Insert ISSUE transaction header (day 15 = normal operating day)
        self.cur.execute(
            """
            INSERT INTO transactions (
                txn_type, location_id, warehouse_id, user_id,
                reference_no, department_requestor, txn_date, remarks
            )
            VALUES (
                'ISSUE', %s, %s, 1,
                'UNITTEST-ISSUE-001', 'Housekeeping', '2026-10-15 10:30:00',
                'Automated unit test stock deduction'
            )
            RETURNING txn_id;
            """,
            (location_id, warehouse_id),
        )
        txn_id = self.cur.fetchone()[0]

        # Insert ISSUE transaction line -> triggers trg_auto_deduct_stock
        self.cur.execute(
            """
            INSERT INTO transaction_lines (
                txn_id, item_id, quantity, uom, unit_price, batch_no, remarks
            )
            VALUES (%s, %s, %s, %s, %s, %s, 'Unit test deduction line');
            """,
            (txn_id, item_id, deduct_qty, uom, unit_cost, batch_no),
        )

        # Verify qty_on_hand decreased by deduct_qty
        self.cur.execute(
            "SELECT qty_on_hand FROM inventory_stock WHERE stock_id = %s;",
            (stock_id,),
        )
        qty_after = self.cur.fetchone()[0]
        self.assertEqual(
            qty_after,
            qty_before - deduct_qty,
            f"Expected qty_on_hand={qty_before - deduct_qty}, got {qty_after}",
        )

        # Verify negative stock safeguard raises Stock Depletion Breach inside savepoint
        self.cur.execute("SAVEPOINT sp_overdraw;")
        with self.assertRaises(psycopg2.Error) as ctx:
            self.cur.execute(
                """
                INSERT INTO transaction_lines (
                    txn_id, item_id, quantity, uom, unit_price, batch_no
                )
                VALUES (%s, %s, 999999, %s, %s, %s);
                """,
                (txn_id, item_id, uom, unit_cost, batch_no),
            )
        self.assertIn("Stock Depletion Breach", str(ctx.exception))
        self.cur.execute("ROLLBACK TO SAVEPOINT sp_overdraw;")

    def test_02_audit_anomaly_trigger_on_month_end_issue(self):
        """Test 2: Verify trg_audit_anomaly_check logs HOARDING_ALERT for day-30 ISSUE."""
        _, item_id, warehouse_id, location_id, batch_no, _, uom, unit_cost = (
            self._get_sample_stock_record(min_qty=20)
        )

        self.cur.execute(
            "SELECT COUNT(*) FROM audit_logs WHERE flag_type = 'HOARDING_ALERT';"
        )
        count_before = self.cur.fetchone()[0]

        # Insert massive ISSUE transaction on day 30 -> triggers trg_audit_anomaly_check
        self.cur.execute(
            """
            INSERT INTO transactions (
                txn_type, location_id, warehouse_id, user_id,
                reference_no, department_requestor, txn_date, remarks
            )
            VALUES (
                'ISSUE', %s, %s, 3,
                'UNITTEST-HOARD-DAY30', 'Spa', '2026-10-30 22:15:00',
                'Simulated month-end bulk requisition'
            )
            RETURNING txn_id;
            """,
            (location_id, warehouse_id),
        )
        txn_id = self.cur.fetchone()[0]

        # Insert valid line item
        self.cur.execute(
            """
            INSERT INTO transaction_lines (
                txn_id, item_id, quantity, uom, unit_price, batch_no
            )
            VALUES (%s, %s, 10, %s, %s, %s);
            """,
            (txn_id, item_id, uom, unit_cost, batch_no),
        )

        # Verify audit_logs received a new HOARDING_ALERT row for this txn_id
        self.cur.execute(
            "SELECT COUNT(*) FROM audit_logs WHERE flag_type = 'HOARDING_ALERT';"
        )
        count_after = self.cur.fetchone()[0]
        self.assertEqual(count_after, count_before + 1)

        self.cur.execute(
            """
            SELECT flag_type, severity_level, details
            FROM audit_logs
            WHERE transaction_id = %s AND flag_type = 'HOARDING_ALERT';
            """,
            (txn_id,),
        )
        audit_row = self.cur.fetchone()
        self.assertIsNotNone(audit_row, "Expected new HOARDING_ALERT row in audit_logs.")
        self.assertEqual(audit_row[0], "HOARDING_ALERT")
        self.assertEqual(audit_row[1], "HIGH")
        self.assertIn("UNITTEST-HOARD-DAY30", audit_row[2])

    def test_03_reconcile_physical_inventory_procedure(self):
        """Test 3: Verify sp_reconcile_physical_inventory logs STOCK_DISCREPANCY & syncs stock."""
        stock_id, item_id, warehouse_id, _, batch_no, qty_before, _, _ = (
            self._get_sample_stock_record(min_qty=25)
        )
        missing_units = 9
        physical_qty = qty_before - missing_units
        test_audit_date = "2026-11-30"

        self.cur.execute(
            "SELECT COUNT(*) FROM audit_logs WHERE flag_type = 'STOCK_DISCREPANCY';"
        )
        disc_before = self.cur.fetchone()[0]

        # Insert pending physical count with shrinkage variance
        self.cur.execute(
            """
            INSERT INTO physical_counts (
                count_date, warehouse_id, item_id, batch_no,
                physical_qty, counted_by, verified_by, remarks
            )
            VALUES (%s, %s, %s, %s, %s, 3, 1, 'Unit test opname discrepancy')
            RETURNING count_id;
            """,
            (test_audit_date, warehouse_id, item_id, batch_no, physical_qty),
        )
        count_id = self.cur.fetchone()[0]

        # Call reconciliation stored procedure
        self.cur.execute(
            "CALL sp_reconcile_physical_inventory(%s::DATE);",
            (test_audit_date,),
        )

        # Assert STOCK_DISCREPANCY logged in audit_logs
        self.cur.execute(
            "SELECT COUNT(*) FROM audit_logs WHERE flag_type = 'STOCK_DISCREPANCY';"
        )
        disc_after = self.cur.fetchone()[0]
        self.assertEqual(disc_after, disc_before + 1)

        self.cur.execute(
            """
            SELECT flag_type, discrepancy_amount, details
            FROM audit_logs
            WHERE flag_type = 'STOCK_DISCREPANCY' AND item_id = %s
            ORDER BY log_id DESC
            LIMIT 1;
            """,
            (item_id,),
        )
        log_row = self.cur.fetchone()
        self.assertIsNotNone(log_row)
        self.assertEqual(log_row[0], "STOCK_DISCREPANCY")
        self.assertEqual(float(log_row[1]), float(missing_units))
        self.assertIn("Unit test opname discrepancy", log_row[2])

        # Assert physical_counts status & discrepancy_qty updated
        self.cur.execute(
            """
            SELECT system_qty, physical_qty, discrepancy_qty, reconciliation_status
            FROM physical_counts
            WHERE count_id = %s;
            """,
            (count_id,),
        )
        pc_row = self.cur.fetchone()
        self.assertEqual(pc_row[0], qty_before)
        self.assertEqual(pc_row[1], physical_qty)
        self.assertEqual(pc_row[2], -missing_units)
        self.assertEqual(pc_row[3], "RECONCILED")

        # Assert inventory_stock synchronized to physical_qty
        self.cur.execute(
            "SELECT qty_on_hand FROM inventory_stock WHERE stock_id = %s;",
            (stock_id,),
        )
        synced_qty = self.cur.fetchone()[0]
        self.assertEqual(synced_qty, physical_qty)


if __name__ == "__main__":
    unittest.main(verbosity=2)
