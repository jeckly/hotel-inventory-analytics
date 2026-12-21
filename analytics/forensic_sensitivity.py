"""Read-only threshold sensitivity, second-digit Benford, and rounding analysis."""

import json
import math
import os
from decimal import Decimal, InvalidOperation
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg2

from analytics.forensic_math import detect_mad_anomalies


ROOT = Path(__file__).resolve().parents[1]
MAD_THRESHOLDS = (2.5, 3.0, 3.5, 4.0, 5.0)
PRICE_CREEP_THRESHOLDS = (10, 15, 20, 30, 40)
MONTH_END_CUTOFFS = (25, 26, 27, 28, 29, 30)
SPLIT_VOUCHER_THRESHOLDS_EUR = (1000, 1500, 2000, 2500, 3000)
SECOND_DIGIT_CHI_SQUARE_CRITICAL_95 = 16.919


def get_db_connection():
    return psycopg2.connect(
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        dbname=os.getenv("PGDATABASE", "inventory_db"),
        user=os.getenv("PGUSER", "postgres"),
        password=os.getenv("PGPASSWORD", "postgres"),
    )


def extract_second_digit(value):
    """Return the second significant decimal digit, or None when unavailable."""
    try:
        number = Decimal(str(value)).copy_abs()
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not number.is_finite() or number == 0:
        return None
    digits = number.as_tuple().digits
    if len(digits) < 2:
        return None
    return int(digits[1])


def second_digit_expected_distribution():
    expected = []
    for second_digit in range(10):
        probability = sum(
            math.log10(1.0 + 1.0 / (10 * first_digit + second_digit))
            for first_digit in range(1, 10)
        )
        expected.append(probability)
    total = sum(expected)
    return [probability / total for probability in expected]


def analyze_second_digit(values):
    digits = [digit for value in values if (digit := extract_second_digit(value)) is not None]
    sample_size = len(digits)
    counts = np.bincount(digits, minlength=10)
    expected = np.asarray(second_digit_expected_distribution(), dtype=float)
    if sample_size:
        observed = counts / sample_size
        expected_counts = expected * sample_size
        chi_square = float(np.sum((counts - expected_counts) ** 2 / expected_counts))
        mean_absolute_deviation = float(np.mean(np.abs(observed - expected)))
    else:
        observed = np.zeros(10, dtype=float)
        chi_square = 0.0
        mean_absolute_deviation = 0.0
    return {
        "sample_size": sample_size,
        "degrees_of_freedom": 9,
        "chi_square": round(chi_square, 6),
        "chi_square_critical_95": SECOND_DIGIT_CHI_SQUARE_CRITICAL_95,
        "mean_absolute_deviation": round(mean_absolute_deviation, 8),
        "digits": [
            {
                "digit": digit,
                "observed_count": int(counts[digit]),
                "observed_pct": round(float(observed[digit]) * 100, 4),
                "expected_pct": round(float(expected[digit]) * 100, 4),
            }
            for digit in range(10)
        ],
    }


def analyze_rounding_bias(values, value_kind):
    """Compare final decimal digits 0/5 with the uniform 20% expectation."""
    final_digits = []
    for value in values:
        try:
            number = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            continue
        if not number.is_finite() or number < 0:
            continue
        scaled = number * (100 if value_kind == "monetary_eur" else 1)
        final_digits.append(int(scaled.to_integral_value()) % 10)

    sample_size = len(final_digits)
    counts = np.bincount(final_digits, minlength=10)
    selected_count = int(counts[0] + counts[5])
    observed_pct = 100.0 * selected_count / sample_size if sample_size else 0.0
    uniform_chi_square = (
        float(np.sum((counts - sample_size / 10) ** 2 / (sample_size / 10)))
        if sample_size
        else 0.0
    )
    return {
        "value_kind": value_kind,
        "digit_basis": "quantity units" if value_kind == "quantity" else "euro cents",
        "sample_size": sample_size,
        "ending_0_or_5_count": selected_count,
        "ending_0_or_5_pct": round(observed_pct, 4),
        "uniform_expectation_pct": 20.0,
        "difference_from_uniform_pct_points": round(observed_pct - 20.0, 4),
        "chi_square_uniform_df9": round(uniform_chi_square, 6),
        "digit_counts": [int(count) for count in counts],
    }


def compute_mad_sensitivity(lines):
    results = []
    population = len(lines)
    for threshold in MAD_THRESHOLDS:
        outliers = detect_mad_anomalies(
            lines,
            threshold=threshold,
            group_cols=["department_requestor", "item_id"],
        )
        results.append(
            {
                "threshold": threshold,
                "outlier_lines": int(len(outliers)),
                "population_pct": round(
                    100.0 * len(outliers) / population if population else 0.0, 4
                ),
                "affected_line_value_eur": round(
                    float(outliers["line_value_eur"].sum()) if population else 0.0, 2
                ),
                "line_ids": sorted(int(line_id) for line_id in outliers["line_id"]),
            }
        )
    return results


def compute_price_creep_sensitivity(procurement):
    results = []
    for threshold in PRICE_CREEP_THRESHOLDS:
        flagged = procurement[procurement["price_deviation_pct"] > threshold]
        results.append(
            {
                "deviation_threshold_pct": threshold,
                "flagged_pos": int(flagged["reference_no"].nunique()),
                "flagged_lines": int(len(flagged)),
                "estimated_overpayment_eur": round(
                    float(flagged["estimated_overpayment_eur"].sum()), 2
                ),
            }
        )
    return results


def compute_month_end_sensitivity(issue_lines):
    work = issue_lines.copy()
    work["day_of_month"] = pd.to_datetime(work["txn_date"]).dt.day
    work["line_value_eur"] = work["quantity"].astype(float) * work["unit_price"].astype(float)
    normal = work[work["day_of_month"].between(1, 24)]
    baseline_units = float(normal["quantity"].sum())
    baseline_eur = float(normal["line_value_eur"].sum())
    results = []
    for cutoff in MONTH_END_CUTOFFS:
        flagged = work[work["day_of_month"] >= cutoff]
        units = float(flagged["quantity"].sum())
        amount = float(flagged["line_value_eur"].sum())
        results.append(
            {
                "day_cutoff": cutoff,
                "flagged_units": round(units, 2),
                "flagged_eur": round(amount, 2),
                "unit_share_vs_days_1_24_pct": round(
                    100.0 * units / (units + baseline_units)
                    if units + baseline_units
                    else 0.0,
                    4,
                ),
                "eur_share_vs_days_1_24_pct": round(
                    100.0 * amount / (amount + baseline_eur)
                    if amount + baseline_eur
                    else 0.0,
                    4,
                ),
                "units_vs_days_1_24_multiple": round(
                    units / baseline_units if baseline_units else 0.0, 6
                ),
                "eur_vs_days_1_24_multiple": round(
                    amount / baseline_eur if baseline_eur else 0.0, 6
                ),
            }
        )
    return results


def compute_split_voucher_sensitivity(procurement):
    work = procurement.copy()
    work["line_total_eur"] = work["quantity"].astype(float) * work["unit_price"].astype(float)
    results = []
    for threshold in SPLIT_VOUCHER_THRESHOLDS_EUR:
        flagged = work[
            (work["daily_voucher_count"] >= 2)
            & (work["daily_total_eur"] >= threshold)
            & (work["line_total_eur"] < threshold)
        ]
        results.append(
            {
                "approval_threshold_eur": threshold,
                "flagged_groups": int(
                    flagged[["user_id", "item_id", "txn_day"]].drop_duplicates().shape[0]
                ),
                "flagged_pos": int(flagged["reference_no"].nunique()),
                "flagged_lines": int(len(flagged)),
                "flagged_amount_eur": round(float(flagged["line_total_eur"].sum()), 2),
            }
        )
    return results


def compute_signal_overlap(rule_line_ids, mad_line_ids):
    rule_lines = set(rule_line_ids)
    mad_lines = set(mad_line_ids)
    overlap = rule_lines & mad_lines
    union = rule_lines | mad_lines
    return {
        "rule_hoarding_lines": len(rule_lines),
        "mad_outlier_lines_at_3_5": len(mad_lines),
        "intersection_lines": len(overlap),
        "union_lines": len(union),
        "jaccard_index": round(len(overlap) / len(union), 6) if union else 0.0,
    }


def _read_frame(conn, query):
    with conn.cursor() as cursor:
        cursor.execute(query)
        names = [column[0] for column in cursor.description]
        return pd.DataFrame(cursor.fetchall(), columns=names)


def load_inputs(conn):
    lines = _read_frame(
        conn,
        """
        SELECT t.txn_id, t.txn_type, t.txn_date, ic.category_name,
               COALESCE(t.department_requestor, 'Minibar / Warehouse') AS department_requestor,
               t.reference_no, tl.line_id, tl.item_id, tl.quantity, tl.unit_price,
               ROUND(tl.quantity * COALESCE(tl.unit_price, 0), 2) AS line_value_eur
        FROM transactions t
        JOIN transaction_lines tl ON tl.txn_id = t.txn_id
        JOIN items i ON i.item_id = tl.item_id
        JOIN item_categories ic ON ic.category_id = i.category_id
        WHERE t.txn_type IN ('ISSUE', 'RETURN')
        ORDER BY t.txn_date, tl.line_id;
        """,
    )
    procurement = _read_frame(
        conn,
        """
        SELECT line_id, txn_id, reference_no, txn_date::DATE AS txn_day,
               user_id, item_id, quantity, unit_price, price_deviation_pct,
               daily_voucher_count, daily_total_eur, estimated_overpayment_eur
        FROM v_procurement_price_anomalies;
        """,
    )
    issue_lines = _read_frame(
        conn,
        """
        SELECT t.txn_date, tl.quantity, tl.unit_price
        FROM transactions t
        JOIN transaction_lines tl ON tl.txn_id = t.txn_id
        WHERE t.txn_type = 'ISSUE';
        """,
    )
    rule_flags = _read_frame(
        conn,
        """
        SELECT DISTINCT tl.line_id
        FROM audit_logs al
        JOIN transaction_lines tl
          ON tl.txn_id = al.transaction_id AND tl.item_id = al.item_id
        WHERE al.flag_type = 'HOARDING_ALERT';
        """,
    )
    return lines, procurement, issue_lines, set(rule_flags["line_id"].astype(int))


def run_sensitivity_analysis(conn=None):
    owns_connection = conn is None
    if owns_connection:
        conn = get_db_connection()
        conn.set_session(readonly=True, autocommit=False)
    try:
        lines, procurement, issue_lines, rule_line_ids = load_inputs(conn)
        mad_grid = compute_mad_sensitivity(lines)
        mad_35 = next(row for row in mad_grid if row["threshold"] == 3.5)
        target = lines[
            (lines["txn_type"] == "ISSUE")
            | (
                (lines["txn_type"] == "RETURN")
                & (lines["category_name"] == "Minibar")
            )
        ]
        result = {
            "population": {
                "forensic_lines": int(len(lines)),
                "procurement_lines": int(len(procurement)),
                "issue_lines": int(len(issue_lines)),
            },
            "mad_threshold_sensitivity": mad_grid,
            "price_creep_sensitivity": compute_price_creep_sensitivity(procurement),
            "month_end_sensitivity": compute_month_end_sensitivity(issue_lines),
            "split_voucher_sensitivity": compute_split_voucher_sensitivity(procurement),
            "benford_second_digit": {
                "monetary_eur": analyze_second_digit(target["line_value_eur"]),
                "requisition_quantity": analyze_second_digit(target["quantity"]),
            },
            "rounding_bias": {
                "quantity": analyze_rounding_bias(target["quantity"], "quantity"),
                "monetary_eur": analyze_rounding_bias(
                    target["line_value_eur"], "monetary_eur"
                ),
            },
            "signal_overlap": compute_signal_overlap(
                rule_line_ids,
                mad_35["line_ids"],
            ),
        }
        return result
    finally:
        if owns_connection:
            conn.rollback()
            conn.close()


def write_report(result, output_path=None):
    output = Path(output_path) if output_path else ROOT / "reports" / "forensic_sensitivity.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(result, indent=2, sort_keys=True, default=str) + "\n",
        encoding="utf-8",
    )
    return output


if __name__ == "__main__":
    report_path = write_report(run_sensitivity_analysis())
    print(f"Forensic sensitivity results saved: {report_path}")
