"""v4.4 static security, forensic, artifact, and API resilience checks."""

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path
from urllib.parse import urlparse
from unittest.mock import patch

from fastapi.testclient import TestClient
from psycopg2 import OperationalError

from analytics.forensic_sensitivity import (
    analyze_rounding_bias,
    analyze_second_digit,
    compute_mad_sensitivity,
)
from api.main import app


ROOT = Path(__file__).resolve().parents[1]
LINK_PATTERN = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
SHOWCASE_CHARTS = (
    "01_benford_1st_2nd_and_rounding.png",
    "02_property_benchmark_exposure.png",
    "03_staff_risk_scatter.png",
    "04_procurement_anomalies.png",
    "05_scale_benchmark_latency.png",
    "06_forensic_sensitivity_ablation.png",
)


class TestSecurityAuditAndReports(unittest.TestCase):
    def test_ast_security_audit_has_no_high_findings(self):
        result = subprocess.run(
            [sys.executable, "scripts/security_audit.py", "--json"],
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        summary = json.loads(result.stdout)
        self.assertEqual(summary["high_findings"], 0)
        self.assertEqual(summary["parse_errors"], [])
        self.assertTrue(summary["sql_import_parity"]["ok"])

    def test_scale_and_forensic_reports_have_expected_release_shapes(self):
        scale = json.loads((ROOT / "reports" / "scale_benchmark_results.json").read_text(encoding="utf-8"))
        forensic = json.loads(
            (ROOT / "reports" / "forensic_sensitivity.json").read_text(encoding="utf-8")
        )
        self.assertGreater(scale["row_counts"]["scaled"]["transactions"], 10_000)
        self.assertGreater(scale["row_counts"]["scaled"]["transaction_lines"], 10_000)
        self.assertIn("before", scale["benchmark"]["simulated_hotel_scale"])
        self.assertIn("after", scale["benchmark"]["simulated_hotel_scale"])
        self.assertEqual(len(forensic["benford_second_digit"]["monetary_eur"]["digits"]), 10)
        self.assertEqual(len(forensic["mad_threshold_sensitivity"]), 5)
        self.assertIn("signal_overlap", forensic)

    def test_showcase_charts_and_document_links_exist(self):
        for filename in SHOWCASE_CHARTS:
            path = ROOT / "docs" / "assets" / filename
            with self.subTest(chart=filename):
                self.assertTrue(path.is_file())
                self.assertGreater(path.stat().st_size, 1_000)

        documents = (
            "docs/SHOWCASE.md",
            "docs/DATA_DICTIONARY.md",
            "docs/FORENSIC_METHODOLOGY.md",
            "docs/SCALE_BENCHMARK.md",
        )
        for relative in documents:
            markdown = ROOT / relative
            self.assertTrue(markdown.is_file(), relative)
            for match in LINK_PATTERN.finditer(markdown.read_text(encoding="utf-8")):
                target = match.group(1).strip().split()[0].strip("<>")
                parsed = urlparse(target)
                if not target or parsed.scheme or parsed.netloc or target.startswith("#"):
                    continue
                self.assertTrue(
                    (markdown.parent / parsed.path).resolve().exists(),
                    f"{relative} links to missing {parsed.path}",
                )


class TestForensicSensitivityFunctions(unittest.TestCase):
    def test_second_digit_distribution_is_deterministic_for_zero_through_nine(self):
        values = [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 0]
        first = analyze_second_digit(values)
        second = analyze_second_digit(values)
        self.assertEqual(first, second)
        self.assertEqual(first["sample_size"], 10)
        self.assertEqual([row["observed_count"] for row in first["digits"]], [1] * 10)
        self.assertAlmostEqual(first["digits"][0]["expected_pct"], 11.9679, places=4)
        self.assertAlmostEqual(first["digits"][-1]["expected_pct"], 8.4997, places=4)

    def test_rounding_bias_detects_multiples_of_ten_but_not_uniform_digits(self):
        biased = analyze_rounding_bias([value * 10 for value in range(1, 101)], "quantity")
        uniform = analyze_rounding_bias(list(range(10)), "quantity")
        self.assertEqual(biased["ending_0_or_5_pct"], 100.0)
        self.assertEqual(uniform["ending_0_or_5_pct"], 20.0)
        self.assertEqual(uniform["digit_counts"], [1] * 10)

    def test_mad_threshold_grid_is_monotonic(self):
        import pandas as pd

        lines = pd.DataFrame(
            [
                {
                    "line_id": line_id,
                    "department_requestor": "Housekeeping",
                    "item_id": 1,
                    "quantity": quantity,
                    "unit_price": 1.0,
                }
                for line_id, quantity in enumerate([10] * 19 + [11, 12, 13, 14, 15, 16], start=1)
            ]
        )
        results = compute_mad_sensitivity(lines)
        counts = [result["outlier_lines"] for result in results]
        self.assertEqual(counts, sorted(counts, reverse=True))
        self.assertTrue(all(result["threshold"] for result in results))


class TestAPIResilience(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.api_key = "v44-ci-test-only"

    def test_security_headers_request_id_and_api_no_store(self):
        key_value = "do-not-log-this-key"
        with self.assertLogs("hotel_inventory.api", level="INFO") as captured:
            response = self.client.get(
                "/api/v1/not-a-route?sensitive-query=do-not-log-this-query",
                headers={
                    "X-Request-ID": "review-run-44",
                    "X-API-Key": key_value,
                },
            )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.headers["x-request-id"], "review-run-44")
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")
        self.assertEqual(response.headers["x-frame-options"], "DENY")
        self.assertEqual(response.headers["referrer-policy"], "no-referrer")
        self.assertEqual(response.headers["cache-control"], "no-store")
        log_entry = "".join(captured.output)
        self.assertIn('"latency_ms":', log_entry)
        self.assertNotIn(key_value, log_entry)
        self.assertNotIn("do-not-log-this-query", log_entry)

        invalid = self.client.get("/health", headers={"X-Request-ID": "bad id"})
        self.assertRegex(invalid.headers["x-request-id"], r"^[0-9a-f-]{36}$")

    def test_database_errors_are_sanitized_and_health_is_degraded(self):
        headers = {"X-API-Key": self.api_key, "X-Request-ID": "db-outage-test"}
        with patch.dict("os.environ", {"AUDIT_API_KEY": self.api_key}):
            with patch(
                "api.main.get_db_connection",
                side_effect=OperationalError("password=secret host=db.internal"),
            ):
                failed_route = self.client.get(
                    "/api/v1/audit/verify-chain",
                    headers=headers,
                )
                failed_health = self.client.get("/health")
        self.assertEqual(failed_route.status_code, 503)
        self.assertEqual(failed_route.json()["request_id"], "db-outage-test")
        self.assertNotIn("password", failed_route.text.lower())
        self.assertNotIn("db.internal", failed_route.text)
        self.assertNotIn("traceback", failed_route.text.lower())
        self.assertEqual(failed_health.status_code, 503)
        self.assertIn("degraded", failed_health.text)
        self.assertNotIn("db.internal", failed_health.text)

    def test_resolve_and_executive_question_inputs_are_bounded(self):
        headers = {"X-API-Key": self.api_key}
        base_payload = {
            "log_id": 1,
            "assigned_auditor": "Auditor",
            "case_status": "OPEN",
        }
        with patch.dict("os.environ", {"AUDIT_API_KEY": self.api_key}):
            invalid_payloads = (
                {**base_payload, "recovered_amount_eur": -1},
                {**base_payload, "assigned_auditor": ""},
                {**base_payload, "hr_action_taken": ""},
            )
            for payload in invalid_payloads:
                with self.subTest(payload=payload):
                    response = self.client.post(
                        "/api/v1/cases/resolve",
                        headers=headers,
                        json=payload,
                    )
                    self.assertEqual(response.status_code, 422)
            oversized_question = self.client.get(
                "/api/v1/executive/ask",
                headers=headers,
                params={"q": "x" * 501},
            )
        self.assertEqual(oversized_question.status_code, 422)


if __name__ == "__main__":
    unittest.main()
