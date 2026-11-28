"""
cli.py
======
Version 4.3 — Unified Enterprise CLI Orchestrator (100% Offline/Local)

Subcommands:
  python cli.py status [--json]
  python cli.py verify-ledger
  python cli.py export-gl
  python cli.py generate-reports
"""

import argparse
import importlib.util
import json
import os
import sys
from datetime import datetime, timezone
from typing import Any, Dict

import psycopg2

from analytics.forensic_math import run_forensic_analysis
from analytics.gl_exporter import DEFAULT_BATCH_REF, export_gl_batch
from analytics.memo_generator import generate_audit_dossier
from analytics.pitch_deck_generator import generate_pitch_deck


def get_db_connection():
    """Open PostgreSQL connection using env vars or local defaults."""
    return psycopg2.connect(
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        dbname=os.getenv("PGDATABASE", "inventory_db"),
        user=os.getenv("PGUSER", "postgres"),
        password=os.getenv("PGPASSWORD", "postgres"),
    )


def collect_system_status() -> Dict[str, Any]:
    """Gather comprehensive health, ledger, period, exposure & GL metrics."""
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT is_valid, total_checked, broken_at_log_id, verification_message "
                "FROM fn_verify_audit_chain();"
            )
            chain_row = cur.fetchone()

            cur.execute(
                """
                SELECT
                    COUNT(*) FILTER (WHERE period_status = 'CLOSED')::INT,
                    COUNT(*) FILTER (WHERE period_status = 'OPEN')::INT,
                    COUNT(*)::INT
                FROM accounting_periods;
                """
            )
            closed_cnt, open_cnt, total_periods = cur.fetchone()

            cur.execute(
                "SELECT COALESCE(SUM(estimated_financial_impact_eur), 0) FROM v_audit_summary;"
            )
            outbound_eur = float(cur.fetchone()[0])

            cur.execute(
                """
                SELECT COALESCE(SUM(estimated_overpayment_eur), 0)
                FROM v_procurement_price_anomalies
                WHERE anomaly_category <> 'NORMAL';
                """
            )
            inbound_eur = float(cur.fetchone()[0])

            cur.execute(
                "SELECT COALESCE(SUM(total_recovered_eur), 0) FROM v_case_resolution_summary;"
            )
            recovered_eur = float(cur.fetchone()[0])

            cur.execute(
                """
                SELECT
                    COUNT(*)::INT,
                    COALESCE(SUM(debit_eur), 0),
                    COALESCE(SUM(credit_eur), 0)
                FROM gl_journal_entries
                WHERE batch_ref = %s;
                """,
                (DEFAULT_BATCH_REF,),
            )
            gl_lines, gl_debit, gl_credit = cur.fetchone()

            cur.execute(
                """
                SELECT
                    COUNT(*)::INT,
                    COUNT(*) FILTER (WHERE sod_compliance_status LIKE 'COMPLIANT%%')::INT
                FROM v_security_governance_status;
                """
            )
            rbac_total, rbac_ok = cur.fetchone()

            cur.execute("SELECT COUNT(*)::INT FROM v_property_benchmark_scorecard;")
            prop_cnt = cur.fetchone()[0]
    finally:
        conn.close()

    gl_d = round(float(gl_debit or 0.0), 2)
    gl_c = round(float(gl_credit or 0.0), 2)
    return {
        "version": "4.3.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "ledger": {
            "is_valid": bool(chain_row[0]) if chain_row else False,
            "total_checked": int(chain_row[1]) if chain_row else 0,
            "broken_at_log_id": chain_row[2] if chain_row else None,
            "message": str(chain_row[3]) if chain_row else "",
        },
        "periods": {
            "closed_count": int(closed_cnt),
            "open_count": int(open_cnt),
            "total_count": int(total_periods),
        },
        "financial_exposure_eur": {
            "outbound_audit_eur": round(outbound_eur, 2),
            "inbound_procurement_eur": round(inbound_eur, 2),
            "combined_exposure_eur": round(outbound_eur + inbound_eur, 2),
            "recovered_cash_eur": round(recovered_eur, 2),
        },
        "gl_batch": {
            "batch_ref": DEFAULT_BATCH_REF,
            "line_count": int(gl_lines),
            "total_debit_eur": gl_d,
            "total_credit_eur": gl_c,
            "is_balanced": abs(gl_d - gl_c) < 0.01,
        },
        "governance": {
            "rbac_compliant_checks": int(rbac_ok),
            "rbac_total_checks": int(rbac_total),
            "all_compliant": (rbac_total > 0 and rbac_ok == rbac_total),
            "benchmarked_properties": int(prop_cnt),
        },
    }


def cmd_status(args: argparse.Namespace) -> int:
    payload = collect_system_status()
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print("=== Hotel Inventory Analytics Enterprise Status (v4.3) ===")
        print(
            f"SHA-256 Ledger     : "
            f"{'VALID' if payload['ledger']['is_valid'] else 'BROKEN'} "
            f"({payload['ledger']['total_checked']} rows)"
        )
        print(
            f"Accounting Periods : {payload['periods']['closed_count']} CLOSED / "
            f"{payload['periods']['open_count']} OPEN "
            f"({payload['periods']['total_count']} total)"
        )
        fin = payload["financial_exposure_eur"]
        print(
            f"Financial Exposure : Outbound EUR {fin['outbound_audit_eur']:,.2f} + "
            f"Inbound EUR {fin['inbound_procurement_eur']:,.2f} = "
            f"EUR {fin['combined_exposure_eur']:,.2f}"
        )
        print(f"Cash Recovered     : EUR {fin['recovered_cash_eur']:,.2f}")
        gl = payload["gl_batch"]
        print(
            f"USALI GL Batch     : {gl['batch_ref']} ({gl['line_count']} lines | "
            f"D={gl['total_debit_eur']:,.2f} | C={gl['total_credit_eur']:,.2f} | "
            f"Balanced={gl['is_balanced']})"
        )
        gov = payload["governance"]
        print(
            f"RBAC Governance    : {gov['rbac_compliant_checks']}/{gov['rbac_total_checks']} "
            f"compliant | Properties={gov['benchmarked_properties']}"
        )
    return 0


def cmd_verify_ledger(_args: argparse.Namespace) -> int:
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT is_valid, total_checked, broken_at_log_id, verification_message "
                "FROM fn_verify_audit_chain();"
            )
            is_valid, total_checked, broken_id, msg = cur.fetchone()

            cur.execute(
                """
                SELECT
                    role_name,
                    COUNT(*)::INT AS checks,
                    COUNT(*) FILTER (WHERE sod_compliance_status LIKE 'COMPLIANT%%')::INT AS ok_cnt
                FROM v_security_governance_status
                GROUP BY role_name
                ORDER BY role_name;
                """
            )
            rbac_rows = cur.fetchall()
    finally:
        conn.close()

    print("=== Cryptographic Ledger & RBAC Integrity Check ===")
    print(f"Chain Valid   : {is_valid} (checked={total_checked}, broken_at={broken_id})")
    print(f"Message       : {msg}")
    all_ok = bool(is_valid)
    for role_name, checks, ok_cnt in rbac_rows:
        print(f"RBAC Role     : {role_name} -> {ok_cnt}/{checks} compliant")
        if ok_cnt != checks:
            all_ok = False
    return 0 if all_ok else 1


def cmd_export_gl(_args: argparse.Namespace) -> int:
    res = export_gl_batch()
    print("=== USALI GL Sub-Ledger Export ===")
    print(
        f"Batch {res['batch_ref']}: {res['line_count']} lines | "
        f"Total Debit EUR {res['total_debit_eur']:,.2f} == "
        f"Total Credit EUR {res['total_credit_eur']:,.2f} "
        f"(Balanced={res['is_balanced']})"
    )
    print(f"CSV  : {res['csv_path']}")
    print(f"XLSX : {res['xlsx_path']}")
    return 0 if res["is_balanced"] else 1


def cmd_generate_reports(_args: argparse.Namespace) -> int:
    print("=== Running Unified v4.3 Reporting Pipeline ===")
    root_dir = os.path.dirname(os.path.abspath(__file__))
    export_script = os.path.join(root_dir, "06_export_excel.py")
    spec = importlib.util.spec_from_file_location("export_excel_mod", export_script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.create_executive_report()

    math_out = os.path.join(root_dir, "reports", "forensic_math_summary.json")
    run_forensic_analysis(output_json_path=math_out)
    memo_res = generate_audit_dossier()
    deck_path = generate_pitch_deck()
    gl_res = export_gl_batch()

    print(f"[1/5] Executive Excel : {os.path.join(root_dir, 'reports', 'Executive_Audit_Report.xlsx')}")
    print(f"[2/5] Forensic JSON   : {math_out}")
    print(f"[3/5] Big-4 Dossier   : {memo_res['html_path']}")
    print(f"[4/5] Board Pitch Deck: {deck_path}")
    print(f"[5/5] USALI GL Batch  : {gl_res['xlsx_path']} (Balanced={gl_res['is_balanced']})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cli.py",
        description="Hotel Inventory Analytics Unified Enterprise CLI Orchestrator (v4.3)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_status = sub.add_parser("status", help="Show system, ledger, period & GL status")
    p_status.add_argument("--json", action="store_true", help="Print output as JSON")
    p_status.set_defaults(func=cmd_status)

    p_verify = sub.add_parser("verify-ledger", help="Verify SHA-256 chain & RBAC rules")
    p_verify.set_defaults(func=cmd_verify_ledger)

    p_gl = sub.add_parser("export-gl", help="Generate balanced USALI GL batch CSV & Excel")
    p_gl.set_defaults(func=cmd_export_gl)

    p_rep = sub.add_parser("generate-reports", help="Run all v2-v4.3 report pipelines")
    p_rep.set_defaults(func=cmd_generate_reports)

    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
