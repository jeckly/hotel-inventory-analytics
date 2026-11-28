"""
analytics/alert_dispatcher.py
=============================
Proactive Daily Morning GM & Finance Controller Briefing Generator (v4.1).

Collects real-time intelligence from PostgreSQL views and security functions:
  - Cryptographic SHA-256 ledger status (`fn_verify_audit_chain()`)
  - Total active incidents & financial exposure (`mv_executive_kpi_cache` / `v_audit_summary`)
  - Urgent replenishment needs (`v_clean_reorder_recommendation` WHERE REORDER_NOW)
  - Working capital trapped in overstocked inventory (`OVERSTOCKED`)
  - High-risk watchlist personnel (`v_department_staff_risk` WHERE CRITICAL_WATCHLIST)

Formats GM Email & Finance Slack digests, persists new alerts into `alert_outbox`,
and returns a structured JSON-serializable briefing dictionary.
"""

import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List

import psycopg2


def get_db_connection():
    """Open PostgreSQL connection using env vars or local defaults."""
    return psycopg2.connect(
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        dbname=os.getenv("PGDATABASE", "inventory_db"),
        user=os.getenv("PGUSER", "postgres"),
        password=os.getenv("PGPASSWORD", "postgres"),
    )


def build_morning_briefing(persist: bool = True) -> Dict[str, Any]:
    """
    Assemble the live Morning GM & Finance Digest from PostgreSQL
    and optionally queue it into `alert_outbox`.
    """
    conn = get_db_connection()
    conn.autocommit = False
    try:
        with conn.cursor() as cur:
            # 1. SHA-256 Ledger integrity
            cur.execute(
                "SELECT is_valid, total_checked, broken_at_log_id, verification_message "
                "FROM fn_verify_audit_chain();"
            )
            chain_row = cur.fetchone()
            chain_valid = bool(chain_row[0]) if chain_row else False
            chain_checked = int(chain_row[1]) if chain_row else 0
            chain_msg = str(chain_row[3]) if chain_row else "Unavailable"

            # 2. Active incident metrics from v_audit_summary
            cur.execute(
                """
                SELECT
                    COALESCE(SUM(total_incidents), 0)::INT AS total_incidents,
                    COALESCE(SUM(total_discrepancy_units), 0)::NUMERIC(14,2) AS total_units,
                    COALESCE(SUM(estimated_financial_impact_eur), 0)::NUMERIC(14,2) AS total_eur,
                    COALESCE(
                        SUM(CASE WHEN severity_level = 'CRITICAL' THEN total_incidents ELSE 0 END),
                        0
                    )::INT AS critical_count
                FROM v_audit_summary;
                """
            )
            kpi_row = cur.fetchone()
            total_incidents = int(kpi_row[0])
            total_units = float(kpi_row[1])
            total_exposure_eur = float(kpi_row[2])
            critical_incidents = int(kpi_row[3])

            # 3. Urgent Reorder SKUs
            cur.execute(
                """
                SELECT
                    item_code,
                    item_name,
                    current_qty_on_hand,
                    clean_reorder_point,
                    suggested_order_qty,
                    unit_cost_eur
                FROM v_clean_reorder_recommendation
                WHERE stock_status = 'REORDER_NOW'
                ORDER BY current_qty_on_hand ASC, item_code ASC;
                """
            )
            reorder_rows = [
                {
                    "item_code": str(r[0]),
                    "item_name": str(r[1]),
                    "current_qty_on_hand": int(r[2]),
                    "clean_reorder_point": int(r[3]),
                    "suggested_order_qty": int(r[4]),
                    "estimated_po_cost_eur": round(int(r[4]) * float(r[5]), 2),
                }
                for r in cur.fetchall()
            ]

            # 4. Working Capital Trapped in OVERSTOCKED SKUs
            # Excess units above 5-month clean supply ceiling
            cur.execute(
                """
                SELECT
                    COUNT(*)::INT AS overstocked_sku_count,
                    COALESCE(
                        SUM(current_qty_on_hand * unit_cost_eur),
                        0
                    )::NUMERIC(14,2) AS total_overstocked_value_eur,
                    COALESCE(
                        SUM(
                            GREATEST(0, current_qty_on_hand - CEIL(clean_avg_monthly_usage * 5.0))
                            * unit_cost_eur
                        ),
                        0
                    )::NUMERIC(14,2) AS excess_trapped_capital_eur
                FROM v_clean_reorder_recommendation
                WHERE stock_status = 'OVERSTOCKED';
                """
            )
            ov_row = cur.fetchone()
            overstocked_skus = int(ov_row[0])
            total_overstocked_val = float(ov_row[1])
            excess_trapped_capital = float(ov_row[2])

            # 5. Critical Watchlist Staff
            cur.execute(
                """
                SELECT
                    staff_name,
                    staff_role,
                    property_location,
                    phantom_return_incidents,
                    hoarding_alert_incidents,
                    total_financial_loss_eur,
                    risk_score
                FROM v_department_staff_risk
                WHERE risk_category = 'CRITICAL_WATCHLIST'
                ORDER BY risk_score DESC, total_financial_loss_eur DESC;
                """
            )
            watchlist_rows = [
                {
                    "staff_name": str(r[0]),
                    "staff_role": str(r[1]),
                    "property_location": str(r[2]),
                    "phantom_return_incidents": int(r[3]),
                    "hoarding_alert_incidents": int(r[4]),
                    "total_financial_loss_eur": float(r[5]),
                    "risk_score": float(r[6]),
                }
                for r in cur.fetchall()
            ]

            today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            reorder_summary = ", ".join(
                (
                    f"{r['item_code']} ({r['item_name']}: "
                    f"{r['current_qty_on_hand']} left -> order {r['suggested_order_qty']})"
                )
                for r in reorder_rows
            ) or "None"
            watchlist_summary = ", ".join(
                f"{w['staff_name']} [{w['property_location']}, Score {w['risk_score']}]"
                for w in watchlist_rows
            ) or "None"

            gm_subject = (
                f"[Morning GM Digest {today_str}] Ledger {'OK' if chain_valid else 'ALERT'} | "
                f"EUR {total_exposure_eur:,.2f} Exposure | {len(reorder_rows)} Urgent Reorders"
            )
            gm_body = (
                f"Good morning General Manager & Finance Controller,\n\n"
                f"1. Security & Cryptographic Audit Integrity:\n"
                f"   - SHA-256 Audit Ledger: {'VERIFIED' if chain_valid else 'TAMPER ALERT'} "
                f"({chain_checked:,} immutable entries checked).\n"
                f"   - Active Forensic Incidents: {total_incidents:,} "
                f"({critical_incidents} CRITICAL) totaling {total_units:,.0f} discrepancy units "
                f"(EUR {total_exposure_eur:,.2f} historical leakage exposure).\n\n"
                f"2. Urgent Inventory Replenishment (Clean Baseline ROP):\n"
                f"   - {len(reorder_rows)} SKUs require immediate PO issue: {reorder_summary}.\n\n"
                f"3. Working Capital Optimization Opportunity:\n"
                f"   - {overstocked_skus} SKUs sit in OVERSTOCKED territory (total stock value "
                f"EUR {total_overstocked_val:,.2f}; excess capital above 5-month clean demand: "
                f"EUR {excess_trapped_capital:,.2f}).\n\n"
                f"4. HRD & Internal Audit Watchlist (CRITICAL_WATCHLIST):\n"
                f"   - {len(watchlist_rows)} priority personnel flagged: {watchlist_summary}."
            )

            slack_subject = (
                f"[Slack #finance-audit] {today_str}: {len(watchlist_rows)} Critical Staff | "
                f"EUR {excess_trapped_capital:,.2f} Trapped Excess Capital"
            )
            slack_body = (
                f":shield: *Ledger:* {'PASS' if chain_valid else 'FAIL'} ({chain_checked:,} rows) | "
                f":rotating_light: *Exposure:* EUR {total_exposure_eur:,.2f} ({total_incidents:,} events) | "
                f":package: *Reorder Now:* {', '.join(r['item_code'] for r in reorder_rows)} | "
                f":moneybag: *Excess Overstock Cash:* EUR {excess_trapped_capital:,.2f}"
            )

            payload_meta = {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "chain_valid": chain_valid,
                "chain_checked_rows": chain_checked,
                "total_incidents": total_incidents,
                "critical_incidents": critical_incidents,
                "total_exposure_eur": total_exposure_eur,
                "reorder_now_count": len(reorder_rows),
                "overstocked_sku_count": overstocked_skus,
                "total_overstocked_value_eur": total_overstocked_val,
                "excess_trapped_capital_eur": excess_trapped_capital,
                "critical_watchlist_count": len(watchlist_rows),
            }

            inserted_alert_ids: List[int] = []
            if persist:
                for channel, sev, subj, body in [
                    (
                        "EMAIL_GM",
                        "INFO" if chain_valid else "CRITICAL",
                        gm_subject,
                        gm_body,
                    ),
                    (
                        "SLACK_FINANCE",
                        "HIGH" if watchlist_rows or reorder_rows else "INFO",
                        slack_subject,
                        slack_body,
                    ),
                ]:
                    cur.execute(
                        """
                        INSERT INTO alert_outbox (
                            channel, severity, subject, message_body, payload_json, delivery_status
                        )
                        VALUES (%s, %s, %s, %s, %s::jsonb, 'QUEUED')
                        RETURNING alert_id;
                        """,
                        (channel, sev, subj, body, json.dumps(payload_meta)),
                    )
                    inserted_alert_ids.append(int(cur.fetchone()[0]))
                conn.commit()

            # Read recent outbox queue preview
            cur.execute(
                """
                SELECT alert_id, created_at, channel, severity, subject, delivery_status
                FROM alert_outbox
                ORDER BY alert_id DESC
                LIMIT 10;
                """
            )
            recent_outbox = [
                {
                    "alert_id": int(r[0]),
                    "created_at": r[1].isoformat() if r[1] else None,
                    "channel": str(r[2]),
                    "severity": str(r[3]),
                    "subject": str(r[4]),
                    "delivery_status": str(r[5]),
                }
                for r in cur.fetchall()
            ]

        return {
            "generated_at": payload_meta["generated_at"],
            "ledger_status": {
                "is_valid": chain_valid,
                "total_checked": chain_checked,
                "verification_message": chain_msg,
            },
            "metrics": payload_meta,
            "urgent_reorders": reorder_rows,
            "critical_watchlist": watchlist_rows,
            "email_gm_digest": {"subject": gm_subject, "body": gm_body},
            "slack_finance_digest": {"subject": slack_subject, "body": slack_body},
            "persisted_alert_ids": inserted_alert_ids,
            "recent_outbox": recent_outbox,
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    digest = build_morning_briefing(persist=True)
    print("=" * 76)
    print("DAILY MORNING GM & FINANCE DIGEST GENERATED & QUEUED TO alert_outbox")
    print("=" * 76)
    print(f"Persisted Alert IDs : {digest['persisted_alert_ids']}")
    print(f"Subject             : {digest['email_gm_digest']['subject']}\n")
    print(digest["email_gm_digest"]["body"])
    print("\nSlack Preview:")
    print(digest["slack_finance_digest"]["body"])
