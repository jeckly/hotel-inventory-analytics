"""
analytics/forensic_math.py
==========================
Statistical Fraud Forensics Engine (Version 4.0).

Implements two non-parametric / distribution-based forensic methods:
  1. Modified Z-Score via Median Absolute Deviation (MAD):
     Robust against extreme hoarding outliers when profiling item/department consumption.
     Flags records with |modified_z| > 3.5 (Iglewicz & Hoaglin threshold).
  2. Benford's Law First-Digit Analysis:
     Extracts leading significant digits (1-9) from ISSUE and Minibar RETURN amounts,
     computes expected Benford proportions log10(1 + 1/d), Pearson Chi-Square (df=8),
     and Nigrini Mean Absolute Deviation (MAD) to classify conformity.

Outputs summary report to: reports/forensic_math_summary.json
"""

import json
import math
import os
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

import numpy as np
import pandas as pd
import psycopg2

# Theoretical Benford's Law probabilities for digits 1..9
BENFORD_EXPECTED: Dict[int, float] = {
    d: round(math.log10(1.0 + 1.0 / d), 6) for d in range(1, 10)
}

# Chi-Square critical values for df = 8 (digits 1..9 -> 9 - 1 = 8 degrees of freedom)
CHI_SQUARE_CRITICAL_95 = 15.5073
CHI_SQUARE_CRITICAL_99 = 20.0902


def get_db_connection():
    """Establish connection to PostgreSQL using env vars with local defaults."""
    return psycopg2.connect(
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        dbname=os.getenv("PGDATABASE", "inventory_db"),
        user=os.getenv("PGUSER", "postgres"),
        password=os.getenv("PGPASSWORD", "postgres"),
    )


def extract_first_digit(value: float) -> Optional[int]:
    """Return the first non-zero significant digit (1..9) of a positive number."""
    if value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num) or num <= 0:
        return None

    formatted = f"{num:.10f}".lstrip("0.")
    if not formatted:
        return None
    first_char = formatted[0]
    if first_char.isdigit() and first_char != "0":
        return int(first_char)
    return None


def compute_modified_z_scores(values: Iterable[float]) -> np.ndarray:
    """
    Calculate Modified Z-Scores using Median Absolute Deviation (MAD).

    Formula (Iglewicz & Hoaglin, 1993):
      M_i = 0.6745 * (x_i - median) / MAD
    When MAD == 0 (more than 50% of observations equal the median), falls back
    to Mean Absolute Deviation scaled by 1.253314 (or 0.0 if constant series).
    """
    arr = np.asarray(list(values), dtype=float)
    if arr.size == 0:
        return np.array([], dtype=float)

    median = float(np.median(arr))
    abs_dev = np.abs(arr - median)
    mad = float(np.median(abs_dev))

    if mad > 1e-12:
        return 0.6745 * (arr - median) / mad

    mean_ad = float(np.mean(abs_dev))
    if mean_ad > 1e-12:
        return (arr - median) / (1.253314 * mean_ad)

    return np.zeros_like(arr, dtype=float)


def detect_mad_anomalies(
    df: pd.DataFrame,
    threshold: float = 3.5,
    group_cols: Optional[List[str]] = None,
) -> pd.DataFrame:
    """
    Compute Modified Z-Scores for line quantities and monetary values per group,
    returning flagged outliers where |modified_z| > threshold.
    """
    if df.empty:
        return df.copy()

    work = df.copy()
    work["line_value_eur"] = (
        work["quantity"].astype(float) * work["unit_price"].astype(float)
    )

    if group_cols is None:
        group_cols = ["item_id"]

    z_qty = np.zeros(len(work), dtype=float)
    z_val = np.zeros(len(work), dtype=float)

    group_key: Any = group_cols[0] if len(group_cols) == 1 else group_cols
    for _, idx in work.groupby(group_key, dropna=False).groups.items():
        pos = work.index.get_indexer(idx)
        z_qty[pos] = compute_modified_z_scores(work.loc[idx, "quantity"].values)
        z_val[pos] = compute_modified_z_scores(work.loc[idx, "line_value_eur"].values)

    work["modified_z_qty"] = np.round(z_qty, 3)
    work["modified_z_value"] = np.round(z_val, 3)
    work["max_abs_modified_z"] = np.round(
        np.maximum(np.abs(z_qty), np.abs(z_val)), 3
    )
    work["is_mad_outlier"] = work["max_abs_modified_z"] > threshold

    outliers = work[work["is_mad_outlier"]].sort_values(
        by="max_abs_modified_z", ascending=False
    )
    return outliers


def analyze_benford_distribution(values: Iterable[float]) -> Dict[str, Any]:
    """
    Perform First-Digit Benford's Law conformance test on positive numeric values.

    Computes per-digit (1..9) observed vs expected percentages, Pearson Chi-Square (df=8),
    Nigrini Mean Absolute Deviation (MAD), and overall forensic classification.
    """
    digits: List[int] = []
    for v in values:
        d = extract_first_digit(v)
        if d is not None:
            digits.append(d)

    total_n = len(digits)
    counts = {d: 0 for d in range(1, 10)}
    for d in digits:
        counts[d] += 1

    if total_n == 0:
        return {
            "sample_size": 0,
            "chi_square": 0.0,
            "chi_square_critical_95": CHI_SQUARE_CRITICAL_95,
            "benford_mad": 0.0,
            "nigrini_band": "Insufficient Data",
            "conformity_status": "CONFORMING",
            "digits": [],
        }

    chi_square = 0.0
    abs_devs: List[float] = []
    digit_rows: List[Dict[str, Any]] = []

    for d in range(1, 10):
        obs_cnt = counts[d]
        obs_pct = obs_cnt / total_n
        exp_pct = math.log10(1.0 + 1.0 / d)
        exp_cnt = total_n * exp_pct
        chi_contrib = ((obs_cnt - exp_cnt) ** 2) / exp_cnt if exp_cnt > 0 else 0.0
        dev_pct = abs(obs_pct - exp_pct)

        chi_square += chi_contrib
        abs_devs.append(dev_pct)

        digit_rows.append(
            {
                "digit": d,
                "observed_count": obs_cnt,
                "expected_count": round(exp_cnt, 2),
                "observed_pct": round(obs_pct * 100.0, 2),
                "expected_pct": round(exp_pct * 100.0, 2),
                "deviation_pct_pts": round((obs_pct - exp_pct) * 100.0, 2),
                "chi_square_component": round(chi_contrib, 3),
            }
        )

    benford_mad = float(np.mean(abs_devs))

    if benford_mad <= 0.006:
        nigrini_band = "Close Conformity"
    elif benford_mad <= 0.012:
        nigrini_band = "Acceptable Conformity"
    elif benford_mad <= 0.015:
        nigrini_band = "Marginally Acceptable Conformity"
    else:
        nigrini_band = "Non-Conformity"

    is_suspicious = (chi_square > CHI_SQUARE_CRITICAL_95) or (benford_mad > 0.015)
    conformity_status = "NON_CONFORMING_SUSPICIOUS" if is_suspicious else "CONFORMING"

    return {
        "sample_size": total_n,
        "chi_square": round(float(chi_square), 4),
        "chi_square_critical_95": CHI_SQUARE_CRITICAL_95,
        "benford_mad": round(benford_mad, 6),
        "nigrini_band": nigrini_band,
        "conformity_status": conformity_status,
        "digits": digit_rows,
    }


def fetch_transaction_lines_for_forensics(conn) -> pd.DataFrame:
    """Query ISSUE and RETURN (including Minibar) transaction line details."""
    query = """
        SELECT
            t.txn_id,
            t.txn_type,
            t.txn_date,
            COALESCE(t.department_requestor, 'Minibar / Warehouse') AS department_requestor,
            t.reference_no,
            l.location_name,
            tl.line_id,
            tl.item_id,
            i.item_code,
            i.item_name,
            ic.category_name,
            tl.quantity,
            tl.unit_price,
            ROUND(tl.quantity * COALESCE(tl.unit_price, 0), 2) AS line_value_eur
        FROM transactions t
        INNER JOIN transaction_lines tl ON t.txn_id = tl.txn_id
        INNER JOIN items i ON tl.item_id = i.item_id
        INNER JOIN item_categories ic ON i.category_id = ic.category_id
        INNER JOIN locations l ON t.location_id = l.location_id
        WHERE t.txn_type IN ('ISSUE', 'RETURN')
        ORDER BY t.txn_date DESC, tl.line_id DESC;
    """
    with conn.cursor() as cur:
        cur.execute(query)
        cols = [desc[0] for desc in cur.description]
        rows = cur.fetchall()
    df = pd.DataFrame(rows, columns=cols)
    if not df.empty:
        df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce").fillna(0).astype(int)
        df["unit_price"] = pd.to_numeric(df["unit_price"], errors="coerce").fillna(0.0).astype(float)
        df["line_value_eur"] = pd.to_numeric(df["line_value_eur"], errors="coerce").fillna(0.0).astype(float)
    return df


def run_forensic_analysis(
    output_json_path: Optional[str] = None,
    mad_threshold: float = 3.5,
) -> Dict[str, Any]:
    """
    Execute complete Benford's Law & MAD Z-Score forensic suite against PostgreSQL
    and optionally persist summary JSON to reports/forensic_math_summary.json.
    """
    conn = get_db_connection()
    try:
        df = fetch_transaction_lines_for_forensics(conn)
    finally:
        conn.close()

    # 1. Benford's Law Analysis (on ISSUE outflows + Minibar RETURN line values)
    benford_target = df[
        (df["txn_type"] == "ISSUE")
        | ((df["txn_type"] == "RETURN") & (df["category_name"] == "Minibar"))
    ]
    benford_amounts = analyze_benford_distribution(benford_target["line_value_eur"].tolist())
    benford_quantities = analyze_benford_distribution(benford_target["quantity"].tolist())

    # 2. MAD Modified Z-Score Anomaly Detection per (department_requestor, item_id)
    mad_outliers = detect_mad_anomalies(
        df,
        threshold=mad_threshold,
        group_cols=["department_requestor", "item_id"],
    )

    dept_summary = (
        mad_outliers.groupby("department_requestor")
        .agg(
            outlier_lines=("line_id", "count"),
            total_flagged_qty=("quantity", "sum"),
            total_flagged_value_eur=("line_value_eur", "sum"),
            peak_modified_z=("max_abs_modified_z", "max"),
        )
        .reset_index()
        .sort_values(by="total_flagged_value_eur", ascending=False)
    )

    top_outliers = mad_outliers.head(15)[
        [
            "txn_id",
            "txn_type",
            "reference_no",
            "department_requestor",
            "item_code",
            "item_name",
            "quantity",
            "line_value_eur",
            "modified_z_qty",
            "modified_z_value",
            "max_abs_modified_z",
        ]
    ].copy()
    top_outliers["line_value_eur"] = top_outliers["line_value_eur"].round(2)

    summary_payload: Dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_lines_analyzed": int(len(df)),
        "benford_analysis_monetary_eur": benford_amounts,
        "benford_analysis_quantities": benford_quantities,
        "mad_zscore_analysis": {
            "threshold": mad_threshold,
            "grouping": ["department_requestor", "item_id"],
            "total_outliers_detected": int(len(mad_outliers)),
            "outlier_rate_pct": round((len(mad_outliers) / len(df)) * 100.0, 2) if len(df) else 0.0,
            "department_breakdown": [
                {
                    "department": str(row["department_requestor"]),
                    "outlier_lines": int(row["outlier_lines"]),
                    "total_flagged_qty": int(row["total_flagged_qty"]),
                    "total_flagged_value_eur": round(float(row["total_flagged_value_eur"]), 2),
                    "peak_modified_z": round(float(row["peak_modified_z"]), 3),
                }
                for _, row in dept_summary.iterrows()
            ],
            "top_15_outliers": top_outliers.to_dict(orient="records"),
        },
    }

    if output_json_path:
        os.makedirs(os.path.dirname(output_json_path), exist_ok=True)
        with open(output_json_path, "w", encoding="utf-8") as f:
            json.dump(summary_payload, f, indent=2, default=str)

    return summary_payload


if __name__ == "__main__":
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_path = os.path.join(base_dir, "reports", "forensic_math_summary.json")
    result = run_forensic_analysis(output_json_path=out_path)

    bm = result["benford_analysis_monetary_eur"]
    mad = result["mad_zscore_analysis"]
    print("=" * 72)
    print("FORENSIC MATH REPORT: BENFORD'S LAW & MAD MODIFIED Z-SCORE")
    print("=" * 72)
    print(f"Total Lines Analyzed   : {result['total_lines_analyzed']:,}")
    print(f"Benford Monetary Sample: {bm['sample_size']:,} rows")
    print(f"Chi-Square (df=8)      : {bm['chi_square']} (Critical a=0.05: {bm['chi_square_critical_95']})")
    print(f"Benford MAD            : {bm['benford_mad']} ({bm['nigrini_band']})")
    print(f"Conformity Verdict     : {bm['conformity_status']}")
    print(f"MAD Z-Score Outliers   : {mad['total_outliers_detected']} rows ({mad['outlier_rate_pct']}%)")
    print(f"Summary JSON Saved     : {out_path}")
