"""
analytics/etl_validator.py
==========================
Version 4.2 — Atomic ETL Quarantine Pipeline

Validates and ingests transaction batches from external systems (POS, ERP).
Invalid rows are quarantined to etl_quarantine_logs; clean rows are
atomically committed to transactions + transaction_lines.

Usage (standalone):
    python analytics/etl_validator.py

Usage (as module):
    from analytics.etl_validator import validate_and_ingest_batch
"""

import math
import os
import uuid
from datetime import date
from typing import Any, Dict, List

try:
    import pandas as pd
    import psycopg2
    import psycopg2.extras
except ModuleNotFoundError as e:
    raise SystemExit(f"Missing dependency: {e}. Run: pip install pandas psycopg2-binary")


# ─────────────────────────────────────────────────────────────
# DB connection helper
# ─────────────────────────────────────────────────────────────

def _get_conn():
    return psycopg2.connect(
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        dbname=os.getenv("PGDATABASE", "inventory_db"),
        user=os.getenv("PGUSER", "postgres"),
        password=os.getenv("PGPASSWORD", "postgres"),
    )


# ─────────────────────────────────────────────────────────────
# Core validation & ingestion
# ─────────────────────────────────────────────────────────────

VALID_TXN_TYPES = {
    "ISSUE",
    "RECEIPT",
    "RECEIVING",
    "RETURN",
    "TRANSFER",
    "ADJUSTMENT",
    "SPOILAGE_DAMAGE",
    "MINIBAR_SALE",
}


def validate_and_ingest_batch(
    df: "pd.DataFrame",
    source_system: str = "POS_ERP_SYNC",
    dry_run: bool = False,
) -> Dict[str, Any]:
    """
    Validate a batch DataFrame and optionally ingest clean rows atomically.

    Required columns in df:
        txn_type, location_id, warehouse_id, user_id, reference_no,
        txn_date, item_id, quantity, unit_price

    Optional columns:
        department_requestor, uom, batch_no, remarks

    Returns a summary dict:
        batch_id, total_rows, passed_rows, quarantined_rows,
        data_quality_score_pct, quarantine_reasons
    """
    batch_id = str(uuid.uuid4())
    today = date.today()

    quarantine_rows: List[Dict[str, Any]] = []
    clean_rows: List[Dict[str, Any]] = []

    conn = _get_conn()
    conn.autocommit = False
    cur = conn.cursor()

    try:
        # Pre-load valid item_ids and warehouse_ids for fast lookup
        cur.execute("SELECT item_id FROM items")
        valid_item_ids = {r[0] for r in cur.fetchall()}

        cur.execute("SELECT warehouse_id FROM warehouses")
        valid_warehouse_ids = {r[0] for r in cur.fetchall()}

        cur.execute("SELECT reference_no FROM transactions")
        existing_refs = {r[0] for r in cur.fetchall()}

        seen_refs_in_batch: set = set()

        for idx, row in df.iterrows():
            reasons: List[str] = []

            # --- Validate required fields ---
            txn_type = str(row.get("txn_type", "")).strip().upper()
            if txn_type not in VALID_TXN_TYPES:
                reasons.append(
                    f"Invalid txn_type '{txn_type}' "
                    f"(must be one of {sorted(VALID_TXN_TYPES)})"
                )

            try:
                quantity = float(row.get("quantity", 0))
                if math.isnan(quantity) or quantity <= 0:
                    reasons.append(f"quantity must be > 0, got {quantity}")
            except (TypeError, ValueError):
                reasons.append(f"quantity is not numeric: {row.get('quantity')}")
                quantity = 0

            try:
                unit_price = float(row.get("unit_price", -1))
                if math.isnan(unit_price) or unit_price < 0:
                    reasons.append(f"unit_price must be >= 0, got {unit_price}")
            except (TypeError, ValueError):
                reasons.append(f"unit_price is not numeric: {row.get('unit_price')}")
                unit_price = -1

            try:
                item_id = int(row.get("item_id", 0))
                if item_id not in valid_item_ids:
                    reasons.append(
                        f"item_id {item_id} does not exist in items table"
                    )
            except (TypeError, ValueError):
                reasons.append(f"item_id is not an integer: {row.get('item_id')}")
                item_id = 0

            try:
                warehouse_id = int(row.get("warehouse_id", 0))
                if warehouse_id not in valid_warehouse_ids:
                    reasons.append(
                        f"warehouse_id {warehouse_id} does not exist in warehouses"
                    )
            except (TypeError, ValueError):
                reasons.append(
                    f"warehouse_id is not an integer: {row.get('warehouse_id')}"
                )
                warehouse_id = 0

            try:
                txn_date = pd.to_datetime(row.get("txn_date")).date()
                if txn_date > today:
                    reasons.append(
                        f"txn_date {txn_date} is in the future (> {today})"
                    )
            except Exception:
                reasons.append(f"txn_date is invalid: {row.get('txn_date')}")
                txn_date = None

            ref_no = str(row.get("reference_no", "")).strip()
            if not ref_no:
                reasons.append("reference_no must not be empty")
            elif ref_no in existing_refs:
                reasons.append(
                    f"reference_no '{ref_no}' already exists in transactions table"
                )
            elif ref_no in seen_refs_in_batch:
                reasons.append(
                    f"reference_no '{ref_no}' is duplicated within this batch"
                )
            else:
                seen_refs_in_batch.add(ref_no)

            # Route row
            raw_payload = {str(k): str(v) for k, v in row.to_dict().items()}
            if reasons:
                quarantine_rows.append({
                    "batch_id": batch_id,
                    "source_system": source_system,
                    "row_index": int(idx),
                    "raw_payload": psycopg2.extras.Json(raw_payload),
                    "rejection_reason": "; ".join(reasons),
                })
            else:
                db_txn_type = "RECEIVING" if txn_type == "RECEIPT" else txn_type
                clean_rows.append({
                    "txn_type":             db_txn_type,
                    "location_id":          int(row.get("location_id", 1)),
                    "warehouse_id":         warehouse_id,
                    "user_id":              int(row.get("user_id", 1)),
                    "reference_no":         ref_no,
                    "department_requestor": str(row.get("department_requestor", "ETL")),
                    "txn_date":             txn_date,
                    "remarks":              str(row.get("remarks", f"ETL batch {batch_id[:8]}")),
                    "item_id":              item_id,
                    "quantity":             int(quantity),
                    "unit_price":           round(unit_price, 2),
                    "uom":                  str(row.get("uom", "PCS")),
                    "batch_no":             str(row.get("batch_no", f"ETL-{batch_id[:8]}")),
                })

        # ── Write quarantine logs (always, even on dry_run) ──────────────────
        if quarantine_rows:
            psycopg2.extras.execute_batch(
                cur,
                """
                INSERT INTO etl_quarantine_logs
                    (batch_id, source_system, row_index, raw_payload, rejection_reason)
                VALUES (%(batch_id)s, %(source_system)s, %(row_index)s,
                        %(raw_payload)s, %(rejection_reason)s)
                """,
                quarantine_rows,
            )

        # ── Atomically ingest clean rows (skip on dry_run) ───────────────────
        if clean_rows and not dry_run:
            for row_data in clean_rows:
                cur.execute(
                    """
                    INSERT INTO transactions
                        (txn_type, location_id, warehouse_id, user_id,
                         reference_no, department_requestor, txn_date, remarks)
                    VALUES (%(txn_type)s, %(location_id)s, %(warehouse_id)s,
                            %(user_id)s, %(reference_no)s,
                            %(department_requestor)s, %(txn_date)s, %(remarks)s)
                    RETURNING txn_id
                    """,
                    row_data,
                )
                txn_id = cur.fetchone()[0]
                cur.execute(
                    """
                    INSERT INTO transaction_lines
                        (txn_id, item_id, quantity, uom, unit_price, batch_no)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (
                        txn_id,
                        row_data["item_id"],
                        row_data["quantity"],
                        row_data["uom"],
                        row_data["unit_price"],
                        row_data["batch_no"],
                    ),
                )

        conn.commit()

    except Exception as exc:
        conn.rollback()
        raise RuntimeError(f"ETL ingestion failed, rolled back: {exc}") from exc
    finally:
        cur.close()
        conn.close()

    total = len(df)
    passed = len(clean_rows)
    quarantined = len(quarantine_rows)
    quality_score = round(passed / total * 100, 2) if total > 0 else 0.0

    return {
        "batch_id": batch_id,
        "total_rows": total,
        "passed_rows": passed,
        "quarantined_rows": quarantined,
        "data_quality_score_pct": quality_score,
        "dry_run": dry_run,
        "quarantine_reasons": [r["rejection_reason"] for r in quarantine_rows],
    }


# ─────────────────────────────────────────────────────────────
# Standalone test with mixed data
# ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    test_data = {
        "txn_type":             ["ISSUE",    "RECEIVING", "ISSUE",   "ADJUSTMENT", "ISSUE",  "ISSUE"],
        "location_id":          [1,           1,          1,          1,            1,         1],
        "warehouse_id":         [1,           1,          99,         1,            1,         1],
        "user_id":              [3,           2,          3,          6,            3,         3],
        "reference_no":         [
            "ETL-TEST-V42-001",
            "ETL-TEST-V42-002",
            "ETL-TEST-V42-003",
            "ETL-TEST-V42-004",
            "ETL-TEST-V42-005",
            "ETL-TEST-V42-005",  # duplicate reference_no
        ],
        "department_requestor": ["Housekeeping", "Procurement", "F&B", "Mgmt", "Front Desk", "Spa"],
        "txn_date":             [
            "2026-10-01",
            "2026-10-02",
            "2026-10-03",
            "2099-01-01",  # future date
            "2026-10-05",
            "2026-10-06",
        ],
        "item_id":              [2, 3, 9999, 4, 1, 1],  # 9999 = invalid item
        "quantity":             [50, 200, 10, -5, 30, 25],  # -5 = invalid quantity
        "unit_price":           [0.22, 0.22, 0.30, 0.25, 0.15, 0.15],
        "uom":                  ["PCS"] * 6,
        "batch_no":             ["BT-T01", "BT-T02", "BT-T03", "BT-T04", "BT-T05", "BT-T06"],
        "remarks":              ["ETL import"] * 6,
    }

    df_test = pd.DataFrame(test_data)

    print("=== ETL Validator Standalone Test (dry_run=True) ===")
    result = validate_and_ingest_batch(df_test, source_system="STANDALONE_TEST", dry_run=True)

    print(f"Batch ID           : {result['batch_id']}")
    print(f"Total rows         : {result['total_rows']}")
    print(f"Passed rows        : {result['passed_rows']}")
    print(f"Quarantined rows   : {result['quarantined_rows']}")
    print(f"Data quality score : {result['data_quality_score_pct']}%")
    print(f"Dry run            : {result['dry_run']}")
    print("\nQuarantine reasons:")
    for i, reason in enumerate(result["quarantine_reasons"], 1):
        print(f"  {i}. {reason}")
