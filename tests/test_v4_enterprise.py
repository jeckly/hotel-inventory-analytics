"""
tests/test_v4_enterprise.py
===========================
Enterprise v4.0 Test Suite covering:
  1. Cryptographic Tamper Resistance (`UPDATE` / `DELETE` blocked on `audit_logs`)
  2. SHA-256 Hash Chain Integrity (`fn_verify_audit_chain()` + live append check)
  3. Statistical Forensics (Benford's Law & MAD Modified Z-Score calculations)
  4. FastAPI Microservice Endpoints & `X-API-Key` Authentication (`TestClient`)

Database tests run inside isolated transactions rolled back in `tearDown()`.

Run:
  python -m unittest discover -s tests -v
"""

import math
import os
import unittest
from unittest.mock import patch

import pandas as pd
import psycopg2
from fastapi.testclient import TestClient

from analytics.forensic_math import (
    analyze_benford_distribution,
    compute_modified_z_scores,
    detect_mad_anomalies,
    extract_first_digit,
)
from api.main import app


class TestCryptographicAuditLedger(unittest.TestCase):
    """Verify tamper-evident SHA-256 chain and immutability triggers."""

    @classmethod
    def setUpClass(cls):
        cls.env_patch = patch.dict(
            os.environ,
            {"AUDIT_API_KEY": "ci-test-only-key"},
            clear=False,
        )
        cls.env_patch.start()
        cls.addClassCleanup(cls.env_patch.stop)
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

    def test_01_audit_logs_blocks_update_and_delete(self):
        """Tamper resistance: PostgreSQL must block UPDATE & DELETE on audit_logs."""
        self.cur.execute("SELECT MIN(log_id) FROM audit_logs;")
        target_id = self.cur.fetchone()[0]
        self.assertIsNotNone(target_id)

        # Attempt UPDATE inside savepoint
        self.cur.execute("SAVEPOINT sp_tamper_update;")
        with self.assertRaises(psycopg2.Error) as ctx_upd:
            self.cur.execute(
                "UPDATE audit_logs SET discrepancy_amount = 0 WHERE log_id = %s;",
                (target_id,),
            )
        self.assertIn("SECURITY VIOLATION", str(ctx_upd.exception))
        self.cur.execute("ROLLBACK TO SAVEPOINT sp_tamper_update;")

        # Attempt DELETE inside savepoint
        self.cur.execute("SAVEPOINT sp_tamper_delete;")
        with self.assertRaises(psycopg2.Error) as ctx_del:
            self.cur.execute(
                "DELETE FROM audit_logs WHERE log_id = %s;",
                (target_id,),
            )
        self.assertIn("SECURITY VIOLATION", str(ctx_del.exception))
        self.cur.execute("ROLLBACK TO SAVEPOINT sp_tamper_delete;")

    def test_02_hash_chain_verification_and_live_append(self):
        """Chain integrity: historical rows & newly appended entries verify cleanly."""
        self.cur.execute(
            "SELECT is_valid, total_checked, broken_at_log_id, verification_message "
            "FROM fn_verify_audit_chain();"
        )
        is_valid, total_checked, broken_id, msg = self.cur.fetchone()
        self.assertTrue(is_valid, f"Chain verification failed: {msg}")
        self.assertGreater(total_checked, 1000)
        self.assertIsNone(broken_id)

        # Fetch last hash before appending test row
        self.cur.execute(
            "SELECT row_hash FROM audit_logs ORDER BY log_id DESC LIMIT 1;"
        )
        tail_hash = self.cur.fetchone()[0]

        # Append synthetic audit entry inside rollback transaction
        self.cur.execute(
            """
            INSERT INTO audit_logs (
                transaction_id, item_id, flag_type, discrepancy_amount,
                discrepancy_unit, severity_level, details
            )
            VALUES (
                NULL, 1, 'STOCK_DISCREPANCY', 12.00,
                'UNITS', 'MEDIUM', 'v4 unittest hash chain append verification'
            )
            RETURNING log_id, prev_hash, row_hash;
            """
        )
        _, new_prev_hash, new_row_hash = self.cur.fetchone()
        self.assertEqual(new_prev_hash, tail_hash)
        self.assertEqual(len(new_row_hash), 64)

        # Verify chain integrity remains TRUE including the appended record
        self.cur.execute(
            "SELECT is_valid, total_checked, broken_at_log_id FROM fn_verify_audit_chain();"
        )
        is_valid_after, checked_after, broken_after = self.cur.fetchone()
        self.assertTrue(is_valid_after)
        self.assertEqual(checked_after, total_checked + 1)
        self.assertIsNone(broken_after)


class TestStatisticalFraudForensics(unittest.TestCase):
    """Verify Benford's Law & MAD Modified Z-Score math calculations."""

    def test_03_extract_first_digit_and_mad_zscore_outliers(self):
        """MAD Modified Z-Score flags extreme spikes while resisting distortion."""
        self.assertEqual(extract_first_digit(123.45), 1)
        self.assertEqual(extract_first_digit(0.48), 4)
        self.assertEqual(extract_first_digit(0.089), 8)
        self.assertIsNone(extract_first_digit(0))
        self.assertIsNone(extract_first_digit(-5.2))
        self.assertIsNone(extract_first_digit(None))

        # Majority normal quantities around 5..7, plus one extreme spike of 200
        series = [5, 6, 5, 7, 6, 5, 6, 7, 5, 6, 200]
        scores = compute_modified_z_scores(series)
        self.assertEqual(len(scores), len(series))
        self.assertGreater(abs(scores[-1]), 3.5)
        self.assertTrue(all(abs(s) < 3.5 for s in scores[:-1]))

        # Constant series safely returns zeros without NaN or ZeroDivisionError
        const_scores = compute_modified_z_scores([10, 10, 10, 10])
        self.assertTrue(all(s == 0.0 for s in const_scores))

        # DataFrame outlier helper integration
        df_test = pd.DataFrame(
            {
                "line_id": list(range(1, 12)),
                "item_id": [10] * 11,
                "quantity": series,
                "unit_price": [2.0] * 11,
            }
        )
        outliers = detect_mad_anomalies(df_test, threshold=3.5, group_cols=["item_id"])
        self.assertEqual(len(outliers), 1)
        self.assertEqual(int(outliers.iloc[0]["quantity"]), 200)

    def test_04_benford_conforming_vs_suspicious(self):
        """Benford test passes conforming data and flags fabricated digit skew."""
        # Build synthetic dataset closely matching log10(1 + 1/d) across 1,000 items
        conforming_vals = []
        for d in range(1, 10):
            cnt = round(1000 * math.log10(1.0 + 1.0 / d))
            conforming_vals.extend([float(d * 10 + 2)] * cnt)

        res_conf = analyze_benford_distribution(conforming_vals)
        self.assertEqual(res_conf["conformity_status"], "CONFORMING")
        self.assertLess(res_conf["chi_square"], res_conf["chi_square_critical_95"])

        # Fabricated dataset clustered heavily on digits 5 and 8 (manual threshold gaming)
        suspicious_vals = [52.0] * 400 + [85.0] * 400 + [11.0] * 50
        res_susp = analyze_benford_distribution(suspicious_vals)
        self.assertEqual(res_susp["conformity_status"], "NON_CONFORMING_SUSPICIOUS")
        self.assertGreater(res_susp["chi_square"], res_susp["chi_square_critical_95"])


class TestFastAPIMicroservice(unittest.TestCase):
    """Verify FastAPI REST endpoints, Pydantic payloads & API key security."""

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

    def test_05_health_and_api_key_security(self):
        """Health endpoint is public (200); protected routes reject missing/invalid keys."""
        resp_health = self.client.get("/health")
        self.assertEqual(resp_health.status_code, 200)
        self.assertEqual(resp_health.json()["status"], "healthy")

        protected_urls = [
            "/api/v1/audit/verify-chain",
            "/api/v1/risk/staff",
            "/api/v1/forensics/benford",
        ]
        for url in protected_urls:
            resp_no_key = self.client.get(url)
            self.assertIn(resp_no_key.status_code, (401, 403), f"Expected 401/403 for {url}")

            resp_bad_key = self.client.get(url, headers={"X-API-Key": "wrong-key"})
            self.assertIn(resp_bad_key.status_code, (401, 403), f"Expected 401/403 for {url}")

    def test_06_protected_enterprise_endpoints(self):
        """Protected endpoints return HTTP 200 & valid schemas with X-API-Key."""
        resp_chain = self.client.get(
            "/api/v1/audit/verify-chain", headers=self.valid_headers
        )
        self.assertEqual(resp_chain.status_code, 200)
        chain_data = resp_chain.json()
        self.assertTrue(chain_data["is_valid"])
        self.assertGreater(chain_data["total_checked"], 1000)

        resp_risk = self.client.get(
            "/api/v1/risk/staff?category=CRITICAL_WATCHLIST",
            headers=self.valid_headers,
        )
        self.assertEqual(resp_risk.status_code, 200)
        risk_data = resp_risk.json()
        self.assertEqual(risk_data["category_filter"], "CRITICAL_WATCHLIST")
        self.assertGreaterEqual(risk_data["count"], 1)
        for rec in risk_data["records"]:
            self.assertEqual(rec["risk_category"], "CRITICAL_WATCHLIST")

        resp_benford = self.client.get(
            "/api/v1/forensics/benford", headers=self.valid_headers
        )
        self.assertEqual(resp_benford.status_code, 200)
        benford_data = resp_benford.json()
        self.assertIn("monetary_eur_analysis", benford_data)
        self.assertEqual(len(benford_data["monetary_eur_analysis"]["digits"]), 9)


if __name__ == "__main__":
    unittest.main(verbosity=2)
