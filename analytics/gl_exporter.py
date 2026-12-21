"""
analytics/gl_exporter.py
========================
Version 4.3 — Idempotent USALI Double-Entry GL Sub-Ledger Exporter

Computes double-entry USALI audit adjustment journal lines per property_location,
replaces any existing draft batch with the same batch_ref inside an atomic
PostgreSQL transaction (idempotent), asserts exact Trial Balance parity
(Total Debit == Total Credit), and exports ERP-ready CSV + multi-sheet Excel.

Outputs:
  - DB table : gl_journal_entries
  - CSV      : reports/GL_Audit_Adjustment_Batch.csv
  - Excel    : reports/GL_Audit_Adjustment_Batch.xlsx (3 formatted sheets)

Usage:
    python analytics/gl_exporter.py
"""

import csv
import os
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    import psycopg2
    import psycopg2.extras
except ModuleNotFoundError as exc:
    raise SystemExit(f"Missing dependency: {exc}. Run: pip install -r requirements.txt")


DEFAULT_BATCH_REF = "GL-AUDIT-2026-11"
DEFAULT_PERIOD_CODE = "2026-11"
DEFAULT_POSTING_DATE = date(2026, 11, 30)

# USALI Standard Chart of Accounts used by Audit Adjustment Sub-Ledger
USALI_CHART_OF_ACCOUNTS: List[Dict[str, str]] = [
    {
        "account_code": "1010",
        "account_name": "Corporate Operating Cash & Payroll Clearing",
        "account_type": "Asset",
        "normal_balance": "Debit",
        "usali_usage": "Settled employee restitution & recovered audit cash receipts",
    },
    {
        "account_code": "1240",
        "account_name": "Employee & Vendor Audit Recovery Receivable",
        "account_type": "Asset",
        "normal_balance": "Debit",
        "usali_usage": "Recognized claims against staff fraud & vendor price overbilling",
    },
    {
        "account_code": "1310",
        "account_name": "Hotel Operating Inventory Asset",
        "account_type": "Asset",
        "normal_balance": "Debit",
        "usali_usage": "Balance sheet carrying value for hotel amenities, chemicals & minibar",
    },
    {
        "account_code": "2110",
        "account_name": "Vendor Overpayment Holdback & AP Credit",
        "account_type": "Liability / AP Contra",
        "normal_balance": "Credit",
        "usali_usage": "Supplier invoice credit memos for price creep & split-PO variances",
    },
    {
        "account_code": "5110",
        "account_name": "Departmental Cost of Goods Consumed",
        "account_type": "Expense",
        "normal_balance": "Debit (Credit on Reversal)",
        "usali_usage": "Cost offset credited upon substantiated internal fraud claim recovery",
    },
    {
        "account_code": "5210",
        "account_name": "Inventory Shrinkage & Spoilage Expense",
        "account_type": "Expense",
        "normal_balance": "Debit",
        "usali_usage": "Write-off for minibar phantom returns & stock-opname shrinkage",
    },
]

USALI_NAMES: Dict[str, str] = {
    row["account_code"]: row["account_name"] for row in USALI_CHART_OF_ACCOUNTS
}


def get_db_connection():
    """Open PostgreSQL connection using env vars or local defaults."""
    return psycopg2.connect(
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        dbname=os.getenv("PGDATABASE", "inventory_db"),
        user=os.getenv("PGUSER", "postgres"),
        password=os.getenv("PGPASSWORD", "postgres"),
    )


def _fetch_property_adjustments(cur) -> List[Dict[str, Any]]:
    """
    Aggregate audited financial adjustments cleanly per property_location
    using Pre-Aggregated CTEs so there is zero fan-out or double counting.
    """
    cur.execute(
        """
        WITH shrinkage_cte AS (
            SELECT
                COALESCE(t.location_id, wh_loc.location_id) AS location_id,
                ROUND(
                    COALESCE(
                        SUM(al.discrepancy_amount * COALESCE(tl.unit_price, i.unit_cost, 0)),
                        0
                    ),
                    2
                ) AS shrinkage_eur
            FROM audit_logs al
            LEFT JOIN transactions t ON al.transaction_id = t.txn_id
            LEFT JOIN transaction_lines tl
                ON al.transaction_id = tl.txn_id AND al.item_id = tl.item_id
            LEFT JOIN items i ON al.item_id = i.item_id
            LEFT JOIN LATERAL (
                SELECT wh.location_id
                FROM warehouses wh
                WHERE al.transaction_id IS NULL
                  AND al.details LIKE '%' || wh.warehouse_name || '%'
                ORDER BY LENGTH(wh.warehouse_name) DESC
                LIMIT 1
            ) wh_loc ON TRUE
            WHERE al.flag_type IN ('PHANTOM_RETURN', 'STOCK_DISCREPANCY')
              AND COALESCE(t.location_id, wh_loc.location_id) IS NOT NULL
            GROUP BY COALESCE(t.location_id, wh_loc.location_id)
        ),
        internal_claims_cte AS (
            SELECT
                COALESCE(t.location_id, wh_loc.location_id) AS location_id,
                ROUND(
                    COALESCE(
                        SUM(
                            GREATEST(
                                acr.recovered_amount_eur,
                                ROUND(
                                    al.discrepancy_amount
                                    * COALESCE(tl.unit_price, i.unit_cost, 0),
                                    2
                                )
                            )
                        ),
                        0
                    ),
                    2
                ) AS internal_claim_eur,
                ROUND(COALESCE(SUM(acr.recovered_amount_eur), 0), 2) AS recovered_cash_eur
            FROM audit_case_resolutions acr
            JOIN audit_logs al ON acr.log_id = al.log_id
            LEFT JOIN transactions t ON al.transaction_id = t.txn_id
            LEFT JOIN transaction_lines tl
                ON al.transaction_id = tl.txn_id AND al.item_id = tl.item_id
            LEFT JOIN items i ON al.item_id = i.item_id
            LEFT JOIN LATERAL (
                SELECT wh.location_id
                FROM warehouses wh
                WHERE al.transaction_id IS NULL
                  AND al.details LIKE '%' || wh.warehouse_name || '%'
                ORDER BY LENGTH(wh.warehouse_name) DESC
                LIMIT 1
            ) wh_loc ON TRUE
            WHERE acr.case_status IN ('CONFIRMED_FRAUD', 'RECOVERED')
              AND COALESCE(t.location_id, wh_loc.location_id) IS NOT NULL
            GROUP BY COALESCE(t.location_id, wh_loc.location_id)
        ),
        vendor_overpay_cte AS (
            SELECT
                t.location_id,
                ROUND(COALESCE(SUM(v.estimated_overpayment_eur), 0), 2) AS vendor_overpay_eur
            FROM v_procurement_price_anomalies v
            JOIN transactions t ON v.txn_id = t.txn_id
            WHERE v.anomaly_category <> 'NORMAL'
            GROUP BY t.location_id
        )
        SELECT
            l.location_name AS property_location,
            COALESCE(sh.shrinkage_eur, 0.00) AS shrinkage_eur,
            COALESCE(ic.internal_claim_eur, 0.00) AS internal_claim_eur,
            COALESCE(vo.vendor_overpay_eur, 0.00) AS vendor_overpay_eur,
            COALESCE(ic.recovered_cash_eur, 0.00) AS recovered_cash_eur
        FROM locations l
        LEFT JOIN shrinkage_cte sh ON sh.location_id = l.location_id
        LEFT JOIN internal_claims_cte ic ON ic.location_id = l.location_id
        LEFT JOIN vendor_overpay_cte vo ON vo.location_id = l.location_id
        ORDER BY l.location_id ASC;
        """
    )
    rows = cur.fetchall()
    return [
        {
            "property_location": str(r[0]),
            "shrinkage_eur": Decimal(str(r[1] or "0.00")).quantize(Decimal("0.01")),
            "internal_claim_eur": Decimal(str(r[2] or "0.00")).quantize(Decimal("0.01")),
            "vendor_overpay_eur": Decimal(str(r[3] or "0.00")).quantize(Decimal("0.01")),
            "recovered_cash_eur": Decimal(str(r[4] or "0.00")).quantize(Decimal("0.01")),
        }
        for r in rows
    ]


def _build_double_entry_lines(
    adjustments: List[Dict[str, Any]],
    batch_ref: str,
    period_code: str,
    posting_date: date,
) -> List[Dict[str, Any]]:
    """Construct balanced USALI Debit/Credit pairs for every property."""
    lines: List[Dict[str, Any]] = []

    def add_pair(
        prop: str,
        debit_acct: str,
        credit_acct: str,
        amount: Decimal,
        source_ref: str,
        narration: str,
    ) -> None:
        if amount <= Decimal("0.00"):
            return
        lines.append(
            {
                "batch_ref": batch_ref,
                "posting_date": posting_date,
                "period_code": period_code,
                "property_location": prop,
                "account_code": debit_acct,
                "account_name": USALI_NAMES[debit_acct],
                "debit_eur": amount,
                "credit_eur": Decimal("0.00"),
                "source_reference": source_ref,
                "narration": narration,
            }
        )
        lines.append(
            {
                "batch_ref": batch_ref,
                "posting_date": posting_date,
                "period_code": period_code,
                "property_location": prop,
                "account_code": credit_acct,
                "account_name": USALI_NAMES[credit_acct],
                "debit_eur": Decimal("0.00"),
                "credit_eur": amount,
                "source_reference": source_ref,
                "narration": narration,
            }
        )

    for adj in adjustments:
        prop = adj["property_location"]
        add_pair(
            prop,
            "5210",
            "1310",
            adj["shrinkage_eur"],
            "AUDIT-OPNAME-PHANTOM",
            f"USALI Entry 1: Minibar phantom returns & physical shrinkage write-off ({prop})",
        )
        add_pair(
            prop,
            "1240",
            "5110",
            adj["internal_claim_eur"],
            "CASE-INTERNAL-CLAIM",
            f"USALI Entry 2A: Substantiated internal fraud recovery receivable ({prop})",
        )
        add_pair(
            prop,
            "1240",
            "2110",
            adj["vendor_overpay_eur"],
            "PO-VENDOR-OVERPAY",
            f"USALI Entry 2B: Vendor price-creep & split-PO overpayment holdback ({prop})",
        )
        add_pair(
            prop,
            "1010",
            "1240",
            adj["recovered_cash_eur"],
            "CASE-CASH-SETTLE",
            f"USALI Entry 3: Verified cash restitution & payroll clearing settlement ({prop})",
        )

    return lines


def _write_csv(lines: List[Dict[str, Any]], output_csv_path: str) -> str:
    p = Path(output_csv_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "batch_ref",
        "posting_date",
        "period_code",
        "property_location",
        "account_code",
        "account_name",
        "debit_eur",
        "credit_eur",
        "source_reference",
        "narration",
    ]
    with open(p, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in lines:
            writer.writerow(
                {
                    **row,
                    "posting_date": row["posting_date"].isoformat(),
                    "debit_eur": f"{row['debit_eur']:.2f}",
                    "credit_eur": f"{row['credit_eur']:.2f}",
                }
            )
    return str(p.resolve())


def _write_excel(
    lines: List[Dict[str, Any]],
    batch_ref: str,
    period_code: str,
    output_xlsx_path: str,
) -> str:
    p = Path(output_xlsx_path)
    p.parent.mkdir(parents=True, exist_ok=True)

    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    navy = "1B365D"
    zebra = "F8FAFC"
    border_clr = "CBD5E1"
    green_fill = PatternFill(start_color="D1E7DD", end_color="D1E7DD", fill_type="solid")
    hdr_fill = PatternFill(start_color=navy, end_color=navy, fill_type="solid")
    zebra_fill = PatternFill(start_color=zebra, end_color=zebra, fill_type="solid")
    thin = Side(border_style="thin", color=border_clr)
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    hdr_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=10, color="0F172A")
    bold_font = Font(name="Calibri", size=10, bold=True, color="0F172A")
    title_font = Font(name="Calibri", size=13, bold=True, color=navy)

    # Sheet 1: GL_Journal_Lines
    ws1 = wb.create_sheet("GL_Journal_Lines")
    ws1.merge_cells("A1:J1")
    ws1["A1"] = f"USALI DOUBLE-ENTRY GL JOURNAL LINES — BATCH {batch_ref} (PERIOD {period_code})"
    ws1["A1"].font = title_font
    headers1 = [
        "Batch Ref",
        "Posting Date",
        "Period",
        "Property Location",
        "Account Code",
        "Account Name",
        "Debit (EUR)",
        "Credit (EUR)",
        "Source Ref",
        "Narration",
    ]
    for idx, h in enumerate(headers1, 1):
        cell = ws1.cell(row=3, column=idx, value=h)
        cell.font = hdr_font
        cell.fill = hdr_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border

    tot_d = Decimal("0.00")
    tot_c = Decimal("0.00")
    r_idx = 4
    for i, row in enumerate(lines):
        tot_d += row["debit_eur"]
        tot_c += row["credit_eur"]
        vals = [
            row["batch_ref"],
            row["posting_date"].isoformat(),
            row["period_code"],
            row["property_location"],
            row["account_code"],
            row["account_name"],
            float(row["debit_eur"]),
            float(row["credit_eur"]),
            row["source_reference"],
            row["narration"],
        ]
        for c_idx, val in enumerate(vals, 1):
            cell = ws1.cell(row=r_idx, column=c_idx, value=val)
            cell.font = body_font
            cell.border = border
            if i % 2 == 1:
                cell.fill = zebra_fill
            if c_idx in (7, 8):
                cell.number_format = "#,##0.00"
                cell.alignment = Alignment(horizontal="right", vertical="center")
        r_idx += 1

    # Totals row
    ws1.cell(row=r_idx, column=6, value="TRIAL BALANCE TOTAL").font = bold_font
    c_td = ws1.cell(row=r_idx, column=7, value=float(tot_d))
    c_tc = ws1.cell(row=r_idx, column=8, value=float(tot_c))
    for c in (c_td, c_tc):
        c.font = bold_font
        c.fill = green_fill
        c.number_format = "#,##0.00"
        c.border = border
    ws1.freeze_panes = "A4"

    widths1 = [18, 14, 10, 26, 14, 42, 15, 15, 22, 54]
    for i, w in enumerate(widths1, 1):
        ws1.column_dimensions[get_column_letter(i)].width = w

    # Sheet 2: Trial_Balance_Summary
    ws2 = wb.create_sheet("Trial_Balance_Summary")
    ws2.merge_cells("A1:E1")
    ws2["A1"] = f"TRIAL BALANCE BY USALI ACCOUNT — {batch_ref}"
    ws2["A1"].font = title_font
    headers2 = ["Account Code", "Account Name", "Total Debit (EUR)", "Total Credit (EUR)", "Net Balance (EUR)"]
    for idx, h in enumerate(headers2, 1):
        cell = ws2.cell(row=3, column=idx, value=h)
        cell.font = hdr_font
        cell.fill = hdr_fill
        cell.border = border

    acct_totals: Dict[str, Dict[str, Any]] = {}
    for row in lines:
        code = row["account_code"]
        if code not in acct_totals:
            acct_totals[code] = {
                "name": row["account_name"],
                "debit": Decimal("0.00"),
                "credit": Decimal("0.00"),
            }
        acct_totals[code]["debit"] += row["debit_eur"]
        acct_totals[code]["credit"] += row["credit_eur"]

    r_idx = 4
    for code in sorted(acct_totals.keys()):
        d_val = acct_totals[code]["debit"]
        c_val = acct_totals[code]["credit"]
        net_val = d_val - c_val
        for col_i, v in enumerate(
            [code, acct_totals[code]["name"], float(d_val), float(c_val), float(net_val)], 1
        ):
            cell = ws2.cell(row=r_idx, column=col_i, value=v)
            cell.font = body_font
            cell.border = border
            if col_i >= 3:
                cell.number_format = "#,##0.00"
        r_idx += 1

    ws2.cell(row=r_idx, column=2, value="PROOF OF BALANCE (D == C)").font = bold_font
    for col_i, val in [(3, float(tot_d)), (4, float(tot_c)), (5, float(tot_d - tot_c))]:
        cell = ws2.cell(row=r_idx, column=col_i, value=val)
        cell.font = bold_font
        cell.fill = green_fill
        cell.number_format = "#,##0.00"
        cell.border = border

    for i, w in enumerate([16, 44, 18, 18, 18], 1):
        ws2.column_dimensions[get_column_letter(i)].width = w

    # Sheet 3: USALI_Chart_of_Accounts
    ws3 = wb.create_sheet("USALI_Chart_of_Accounts")
    ws3.merge_cells("A1:E1")
    ws3["A1"] = "USALI HOSPITALITY AUDIT CHART OF ACCOUNTS"
    ws3["A1"].font = title_font
    headers3 = ["Account Code", "Account Name", "Category", "Normal Balance", "Audit & Control Purpose"]
    for idx, h in enumerate(headers3, 1):
        cell = ws3.cell(row=3, column=idx, value=h)
        cell.font = hdr_font
        cell.fill = hdr_fill
        cell.border = border

    for r_off, acct in enumerate(USALI_CHART_OF_ACCOUNTS, 4):
        vals = [
            acct["account_code"],
            acct["account_name"],
            acct["account_type"],
            acct["normal_balance"],
            acct["usali_usage"],
        ]
        for col_i, v in enumerate(vals, 1):
            cell = ws3.cell(row=r_off, column=col_i, value=v)
            cell.font = body_font
            cell.border = border

    for i, w in enumerate([16, 42, 20, 26, 56], 1):
        ws3.column_dimensions[get_column_letter(i)].width = w

    wb.save(p)
    return str(p.resolve())


def export_gl_batch(
    batch_ref: str = DEFAULT_BATCH_REF,
    period_code: str = DEFAULT_PERIOD_CODE,
    posting_date: date = DEFAULT_POSTING_DATE,
    output_csv_path: str = "reports/GL_Audit_Adjustment_Batch.csv",
    output_xlsx_path: str = "reports/GL_Audit_Adjustment_Batch.xlsx",
    connection: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Generate balanced USALI double-entry GL journal lines idempotently in PostgreSQL
    and export ERP-ready CSV + multi-sheet Excel workbooks.
    """
    conn = connection or get_db_connection()
    owns_connection = connection is None
    if owns_connection:
        conn.autocommit = False
    try:
        with conn.cursor() as cur:
            adjustments = _fetch_property_adjustments(cur)
            lines = _build_double_entry_lines(
                adjustments, batch_ref, period_code, posting_date
            )

            total_debit = float(round(sum(r["debit_eur"] for r in lines), 2))
            total_credit = float(round(sum(r["credit_eur"] for r in lines), 2))

            # Mandatory Trial Balance Assertion before commit
            assert abs(total_debit - total_credit) < 0.01, (
                f"Trial Balance failure: Debit={total_debit:.2f} != Credit={total_credit:.2f}"
            )

            # Idempotent replace for target batch_ref
            cur.execute(
                "DELETE FROM gl_journal_entries WHERE batch_ref = %s;",
                (batch_ref,),
            )
            psycopg2.extras.execute_batch(
                cur,
                """
                INSERT INTO gl_journal_entries (
                    batch_ref, posting_date, period_code, property_location,
                    account_code, account_name, debit_eur, credit_eur,
                    source_reference, narration
                ) VALUES (
                    %(batch_ref)s, %(posting_date)s, %(period_code)s, %(property_location)s,
                    %(account_code)s, %(account_name)s, %(debit_eur)s, %(credit_eur)s,
                    %(source_reference)s, %(narration)s
                );
                """,
                lines,
            )
        if owns_connection:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        if owns_connection:
            conn.close()

    csv_abs = _write_csv(lines, output_csv_path)
    xlsx_abs = _write_excel(lines, batch_ref, period_code, output_xlsx_path)

    return {
        "batch_ref": batch_ref,
        "period_code": period_code,
        "posting_date": posting_date.isoformat(),
        "line_count": len(lines),
        "total_debit_eur": total_debit,
        "total_credit_eur": total_credit,
        "is_balanced": abs(total_debit - total_credit) < 0.01,
        "csv_path": csv_abs,
        "xlsx_path": xlsx_abs,
    }


if __name__ == "__main__":
    summary = export_gl_batch()
    print("=== USALI Double-Entry GL Trial Balance Summary ===")
    print(f"Batch Ref        : {summary['batch_ref']}")
    print(f"Period           : {summary['period_code']} (Posting: {summary['posting_date']})")
    print(f"Journal Lines    : {summary['line_count']}")
    print(f"Total Debit EUR  : {summary['total_debit_eur']:,.2f}")
    print(f"Total Credit EUR : {summary['total_credit_eur']:,.2f}")
    print(f"Trial Balance    : {'BALANCED (Total Debit == Total Credit)' if summary['is_balanced'] else 'UNBALANCED'}")
    print(f"CSV Export       : {summary['csv_path']}")
    print(f"Excel Export     : {summary['xlsx_path']}")
