"""
analytics/memo_generator.py
===========================
Big-4 Style Executive Forensic Audit & HRD Action Dossier Generator (Version 4.1).

Produces both Markdown and print-ready corporate HTML reports from live PostgreSQL:
  - reports/Executive_Audit_Investigation_Memo.md
  - reports/Executive_Audit_Investigation_Memo.html

Includes:
  - Official classification banner: CONFIDENTIAL — INTERNAL AUDIT & HRD BRIEFING
  - Executive Financial Summary & Cryptographic Chain Integrity Seal
  - Base64-embedded hoarding spike visualization (if present in reports/)
  - Full CRITICAL_WATCHLIST personnel dossier with concrete transaction evidence
  - SOP Remediation Matrix for HRD, Purchasing & Warehouse Operations
  - Formal Audit Sign-Off Block (Prepared by / Reviewed by Finance Controller / Approved by GM)
"""

import base64
import html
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


def _load_chart_base64(image_path: str) -> str:
    """Return Base64-encoded PNG data URI if chart asset exists, else empty string."""
    if not os.path.exists(image_path):
        return ""
    with open(image_path, "rb") as f:
        encoded = base64.b64encode(f.read()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def _fetch_dossier_context() -> Dict[str, Any]:
    """Query all financial, cryptographic, watchlist, and transaction evidence from PostgreSQL."""
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            # 1. Audit Summary
            cur.execute(
                """
                SELECT
                    flag_type,
                    severity_level,
                    total_incidents,
                    total_discrepancy_units,
                    estimated_financial_impact_eur
                FROM v_audit_summary
                ORDER BY estimated_financial_impact_eur DESC;
                """
            )
            audit_rows = [
                {
                    "flag_type": str(r[0]),
                    "severity_level": str(r[1]),
                    "total_incidents": int(r[2]),
                    "total_units": int(float(r[3])),
                    "impact_eur": float(r[4]),
                }
                for r in cur.fetchall()
            ]
            total_incidents = sum(r["total_incidents"] for r in audit_rows)
            total_units = sum(r["total_units"] for r in audit_rows)
            total_eur = round(sum(r["impact_eur"] for r in audit_rows), 2)

            # 2. Cryptographic Integrity Check
            cur.execute(
                "SELECT is_valid, total_checked, verification_message FROM fn_verify_audit_chain();"
            )
            ch = cur.fetchone()
            chain_valid = bool(ch[0]) if ch else False
            chain_rows = int(ch[1]) if ch else 0
            chain_msg = str(ch[2]) if ch else "Unavailable"

            # 3. CRITICAL_WATCHLIST Staff + Top Transaction Proof per Actor
            cur.execute(
                """
                SELECT
                    user_id,
                    staff_name,
                    staff_role,
                    property_location,
                    departments_involved,
                    phantom_return_incidents,
                    hoarding_alert_incidents,
                    total_discrepancy_units,
                    total_financial_loss_eur,
                    risk_score,
                    risk_category
                FROM v_department_staff_risk
                WHERE risk_category = 'CRITICAL_WATCHLIST'
                ORDER BY risk_score DESC, total_financial_loss_eur DESC;
                """
            )
            watchlist: List[Dict[str, Any]] = []
            for r in cur.fetchall():
                uid = int(r[0])
                cur.execute(
                    """
                    SELECT
                        al.log_id,
                        COALESCE(t.reference_no, 'N/A') AS reference_no,
                        t.txn_date::DATE AS txn_date,
                        al.flag_type,
                        al.discrepancy_amount,
                        LEFT(COALESCE(al.row_hash, ''), 12) AS hash_prefix
                    FROM audit_logs al
                    JOIN transactions t ON al.transaction_id = t.txn_id
                    WHERE t.user_id = %s
                    ORDER BY
                        CASE WHEN al.flag_type = 'PHANTOM_RETURN' THEN 0 ELSE 1 END,
                        al.discrepancy_amount DESC
                    LIMIT 3;
                    """,
                    (uid,),
                )
                proofs = [
                    (
                        f"Log #{int(p[0])} ({p[1]}, {p[2]}): "
                        f"{p[3]} {int(float(p[4]))}u [SHA:{p[5]}...]"
                    )
                    for p in cur.fetchall()
                ]
                watchlist.append(
                    {
                        "user_id": uid,
                        "staff_name": str(r[1]),
                        "staff_role": str(r[2]),
                        "property_location": str(r[3]),
                        "departments_involved": str(r[4]),
                        "phantom_incidents": int(r[5]),
                        "hoarding_incidents": int(r[6]),
                        "total_units": int(float(r[7])),
                        "loss_eur": float(r[8]),
                        "risk_score": float(r[9]),
                        "risk_category": str(r[10]),
                        "evidence_refs": " | ".join(proofs) if proofs else "None",
                    }
                )

            # 4. Working Capital Snapshot
            cur.execute(
                """
                SELECT
                    COUNT(*) FILTER (WHERE stock_status = 'REORDER_NOW')::INT,
                    COUNT(*) FILTER (WHERE stock_status = 'OVERSTOCKED')::INT,
                    COALESCE(
                        SUM(
                            GREATEST(0, current_qty_on_hand - CEIL(clean_avg_monthly_usage * 5.0))
                            * unit_cost_eur
                        ) FILTER (WHERE stock_status = 'OVERSTOCKED'),
                        0
                    )::NUMERIC(14,2)
                FROM v_clean_reorder_recommendation;
                """
            )
            rop_now_cnt, overstock_cnt, excess_capital_eur = cur.fetchone()

        return {
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "audit_rows": audit_rows,
            "total_incidents": total_incidents,
            "total_units": total_units,
            "total_eur": total_eur,
            "chain_valid": chain_valid,
            "chain_rows": chain_rows,
            "chain_msg": chain_msg,
            "watchlist": watchlist,
            "rop_now_cnt": int(rop_now_cnt),
            "overstock_cnt": int(overstock_cnt),
            "excess_capital_eur": float(excess_capital_eur),
        }
    finally:
        conn.close()


def _render_markdown(ctx: Dict[str, Any]) -> str:
    lines = [
        "# CONFIDENTIAL — INTERNAL AUDIT & HRD BRIEFING",
        "## Executive Forensic Audit & Working Capital Action Dossier",
        "",
        f"**Report Date:** {ctx['generated_at']}  ",
        "**Scope:** Multi-Facility Operations (Berlin, München, Frankfurt, Hamburg)  ",
        f"**Cryptographic Ledger Seal:** {'VERIFIED' if ctx['chain_valid'] else 'ALERT'} "
        f"({ctx['chain_rows']:,} SHA-256 hash-chained records)",
        "",
        "---",
        "",
        "## 1. Executive Financial Summary",
        "",
        f"- **Total Verified Financial Exposure:** **€{ctx['total_eur']:,.2f}** "
        f"({ctx['total_incidents']:,} anomaly incidents | {ctx['total_units']:,} units)",
        f"- **Urgent Replenishment Alerts (`REORDER_NOW`):** **{ctx['rop_now_cnt']} SKUs** below Clean ROP",
        f"- **Overstocked Working Capital Opportunity:** **{ctx['overstock_cnt']} SKUs** holding "
        f"**€{ctx['excess_capital_eur']:,.2f}** in excess inventory above 5-month organic demand",
        "",
        "| Anomaly Category | Severity | Incidents | Discrepancy Units | Exposure (€ EUR) |",
        "|---|:---:|---:|---:|---:|",
    ]
    for r in ctx["audit_rows"]:
        lines.append(
            f"| `{r['flag_type']}` | **{r['severity_level']}** | "
            f"{r['total_incidents']:,} | {r['total_units']:,} | €{r['impact_eur']:,.2f} |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 2. CRITICAL_WATCHLIST Personnel Investigation Table",
            "",
            "| Staff Name | Role | Property | Phantom Returns | Hoarding Alerts | Exposure (€) | "
            "Score | Concrete Evidence |",
            "|---|---|---|---:|---:|---:|---:|---|",
        ]
    )
    for w in ctx["watchlist"]:
        lines.append(
            f"| **{w['staff_name']}** | `{w['staff_role']}` | {w['property_location']} | "
            f"{w['phantom_incidents']} | {w['hoarding_incidents']} | €{w['loss_eur']:,.2f} | "
            f"{w['risk_score']:.1f} | {w['evidence_refs']} |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 3. Recommended SOP & Governance Remediation Matrix",
            "",
            "| Stakeholder | Action Item | Control Mechanism | Target Impact |",
            "|---|---|---|---|",
            "| **HRD & General Manager** | Dual-custody audit & interviews for CRITICAL_WATCHLIST | "
            "`v_department_staff_risk` + `audit_logs` SHA-256 chain | Eliminate 100% Phantom Return shrinkage |",
            "| **Purchasing & Finance** | 15% month-end requisition cap (Days 28–31) & Clean ROP | "
            "`v_clean_reorder_recommendation` + `trg_audit_anomaly_check` | Cut budget flushing 80% & release cash |",
            "| **IT & Internal Control** | Strict DB SoD (`hotel_app_writer` vs `hotel_auditor_readonly`) | "
            "`10_rbac_security.sql` + `trg_prevent_audit_tampering` | Zero unauthorized log delete/tamper |",
            "",
            "---",
            "",
            "## 4. Formal Sign-Off & Authorization",
            "",
            "| Role | Name / Title | Signature | Date |",
            "|---|---|---|---|",
            "| **Prepared by** | Lead Data Architect & Audit Analytics | ________________________ | ____________ |",
            "| **Reviewed by** | Finance Controller (Cost Control & CapEx) | ________________________ | ____________ |",
            "| **Approved by** | General Manager (Operations) | ________________________ | ____________ |",
        ]
    )
    return "\n".join(lines) + "\n"


def _render_html(ctx: Dict[str, Any], chart_data_uri: str) -> str:
    audit_trs = "\n".join(
        f"<tr><td><code>{html.escape(r['flag_type'])}</code></td>"
        f"<td><span class='badge badge-{html.escape(r['severity_level'].lower())}'>"
        f"{html.escape(r['severity_level'])}</span></td>"
        f"<td class='num'>{r['total_incidents']:,}</td>"
        f"<td class='num'>{r['total_units']:,}</td>"
        f"<td class='num'>&euro;{r['impact_eur']:,.2f}</td></tr>"
        for r in ctx["audit_rows"]
    )

    watchlist_trs = "\n".join(
        f"<tr><td><strong>{html.escape(w['staff_name'])}</strong><br>"
        f"<small>{html.escape(w['staff_role'])}</small></td>"
        f"<td>{html.escape(w['property_location'])}</td>"
        f"<td class='num'>{w['phantom_incidents']}</td>"
        f"<td class='num'>{w['hoarding_incidents']}</td>"
        f"<td class='num'>&euro;{w['loss_eur']:,.2f}</td>"
        f"<td class='num'><span class='badge badge-critical'>{w['risk_score']:.1f}</span></td>"
        f"<td class='evidence'>{html.escape(w['evidence_refs'])}</td></tr>"
        for w in ctx["watchlist"]
    )

    chart_section = ""
    if chart_data_uri:
        chart_section = (
            "<div class='section'>"
            "<h2>2. Visual Forensic Evidence: Month-End Hoarding Spike</h2>"
            "<div class='chart-box'>"
            f"<img src='{chart_data_uri}' alt='Hoarding Spike Forensic Chart'/>"
            "</div></div>"
        )

    seal_cls = "seal-ok" if ctx["chain_valid"] else "seal-err"
    seal_txt = "VERIFIED IMMUTABLE" if ctx["chain_valid"] else "INTEGRITY BREACH"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<title>Executive Forensic Audit Investigation Memo</title>
<style>
  @page {{ size: A4; margin: 18mm; }}
  body {{ font-family: 'Segoe UI', Arial, sans-serif; color: #1f2937; margin: 0; padding: 24px; background: #fff; }}
  .banner {{ background: #7f1d1d; color: #fff; text-align: center; padding: 8px 14px; font-weight: 700;
             letter-spacing: 1.5px; font-size: 12px; border-radius: 3px; }}
  .header {{ border-bottom: 3px solid #1b365d; padding: 16px 0 12px 0; margin-bottom: 18px;
             display: flex; justify-content: space-between; align-items: flex-end; }}
  .header h1 {{ margin: 0; color: #1b365d; font-size: 22px; }}
  .meta {{ font-size: 12px; color: #4b5563; line-height: 1.5; }}
  .kpi-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin: 16px 0 22px 0; }}
  .kpi-card {{ background: #f8fafc; border: 1px solid #cbd5e1; border-left: 4px solid #1b365d;
               padding: 12px; border-radius: 4px; }}
  .kpi-lbl {{ font-size: 11px; text-transform: uppercase; color: #64748b; font-weight: 700; }}
  .kpi-val {{ font-size: 20px; font-weight: 800; color: #0f172a; margin-top: 4px; }}
  .seal-ok {{ color: #166534; }}
  .seal-err {{ color: #991b1b; }}
  h2 {{ color: #1b365d; font-size: 15px; border-bottom: 1px solid #e2e8f0; padding-bottom: 5px; margin-top: 22px; }}
  table {{ width: 100%; border-collapse: collapse; margin: 10px 0 18px 0; font-size: 12px; }}
  th {{ background: #1b365d; color: #fff; text-align: left; padding: 8px; font-weight: 600; }}
  td {{ border: 1px solid #e2e8f0; padding: 7px 8px; vertical-align: top; }}
  tr:nth-child(even) td {{ background: #f8fafc; }}
  .num {{ text-align: right; white-space: nowrap; }}
  .evidence {{ font-size: 11px; color: #334155; }}
  .badge {{ padding: 2px 6px; border-radius: 3px; font-size: 10px; font-weight: 700; display: inline-block; }}
  .badge-critical {{ background: #fee2e2; color: #991b1b; }}
  .badge-high {{ background: #fef3c7; color: #92400e; }}
  .badge-medium {{ background: #e0f2fe; color: #075985; }}
  .chart-box {{ text-align: center; margin: 12px 0; page-break-inside: avoid; }}
  .chart-box img {{ max-width: 100%; max-height: 360px; border: 1px solid #cbd5e1; border-radius: 4px; }}
  .signoff {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 20px; margin-top: 28px;
              page-break-inside: avoid; }}
  .sig-box {{ border-top: 1px solid #334155; padding-top: 8px; font-size: 12px; margin-top: 44px; }}
  .footer {{ margin-top: 24px; font-size: 10px; color: #64748b; text-align: center;
             border-top: 1px solid #e2e8f0; padding-top: 8px; }}
</style>
</head>
<body>
  <div class="banner">CONFIDENTIAL — INTERNAL AUDIT &amp; HRD BRIEFING</div>
  <div class="header">
    <div>
      <h1>Executive Forensic Audit &amp; HRD Investigation Dossier</h1>
      <div class="meta">
        Multi-Facility Operations: Grand Hotel Berlin, Riverside München, City Hotel Frankfurt, Harbor Hamburg
      </div>
    </div>
    <div class="meta" style="text-align:right;">
      <strong>Generated:</strong> {html.escape(ctx['generated_at'])}<br/>
      <strong>Ledger Status:</strong> <span class="{seal_cls}">{seal_txt} ({ctx['chain_rows']:,} SHA-256 rows)</span>
    </div>
  </div>

  <div class="kpi-grid">
    <div class="kpi-card">
      <div class="kpi-lbl">Verified Financial Exposure</div>
      <div class="kpi-val">&euro;{ctx['total_eur']:,.2f}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-lbl">Flagged Incidents</div>
      <div class="kpi-val">{ctx['total_incidents']:,} Events</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-lbl">Critical Watchlist Staff</div>
      <div class="kpi-val">{len(ctx['watchlist'])} Actors</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-lbl">Trapped Excess Capital</div>
      <div class="kpi-val">&euro;{ctx['excess_capital_eur']:,.2f}</div>
    </div>
  </div>

  <div class="section">
    <h2>1. Executive Financial Exposure Breakdown</h2>
    <table>
      <thead>
        <tr><th>Anomaly Category</th><th>Severity</th><th class="num">Incidents</th>
        <th class="num">Discrepancy Units</th><th class="num">Financial Impact (&euro;)</th></tr>
      </thead>
      <tbody>{audit_trs}</tbody>
    </table>
  </div>

  {chart_section}

  <div class="section">
    <h2>3. HRD Action Watchlist (CRITICAL_WATCHLIST Personnel &amp; Transaction Evidence)</h2>
    <table>
      <thead>
        <tr><th>Staff &amp; Role</th><th>Property Location</th><th class="num">Phantom Returns</th>
        <th class="num">Hoarding Alerts</th><th class="num">Exposure (&euro;)</th>
        <th class="num">Risk Score</th><th>Verified Audit Ledger Evidence</th></tr>
      </thead>
      <tbody>{watchlist_trs}</tbody>
    </table>
  </div>

  <div class="section">
    <h2>4. SOP Remediation Action Plan (Purchasing, HRD &amp; Governance)</h2>
    <table>
      <thead><tr><th>Owner</th><th>Mandatory Control Action</th><th>Database Guardrail</th></tr></thead>
      <tbody>
        <tr><td><strong>HRD &amp; GM</strong></td>
        <td>Formal investigation &amp; dual-custody sign-off for all CRITICAL_WATCHLIST actors</td>
        <td><code>v_department_staff_risk</code> + SHA-256 <code>audit_logs</code></td></tr>
        <tr><td><strong>Purchasing &amp; Finance</strong></td>
        <td>Cap Days 28–31 requisitions at 15% baseline &amp; adopt Clean ROP
        ({ctx['rop_now_cnt']} urgent SKUs)</td>
        <td><code>v_clean_reorder_recommendation</code> + <code>trg_audit_anomaly_check</code></td></tr>
        <tr><td><strong>IT &amp; Internal Audit</strong></td>
        <td>Maintain strict RBAC Segregation of Duties
        (<code>hotel_app_writer</code> vs <code>hotel_auditor_readonly</code>)</td>
        <td><code>10_rbac_security.sql</code> + <code>trg_prevent_audit_tampering</code></td></tr>
      </tbody>
    </table>
  </div>

  <div class="signoff">
    <div class="sig-box"><strong>Prepared by:</strong><br/>Lead Data Architect &amp; Audit Analytics</div>
    <div class="sig-box"><strong>Reviewed by:</strong><br/>Finance Controller</div>
    <div class="sig-box"><strong>Approved by:</strong><br/>General Manager (GM)</div>
  </div>

  <div class="footer">
    Generated autonomously by Hotel Inventory Analytics v4.1 &bull;
    Cryptographically Verified: {html.escape(ctx['chain_msg'])}
  </div>
</body>
</html>
"""


def generate_audit_dossier(output_dir: str = None) -> Dict[str, str]:
    """Generate Markdown & printable HTML Executive Audit Dossiers and return file paths."""
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    reports_dir = output_dir or os.path.join(base_dir, "reports")
    os.makedirs(reports_dir, exist_ok=True)

    ctx = _fetch_dossier_context()
    chart_path = os.path.join(base_dir, "reports", "hoarding_spike_analysis.png")
    chart_uri = _load_chart_base64(chart_path)

    md_path = os.path.join(reports_dir, "Executive_Audit_Investigation_Memo.md")
    html_path = os.path.join(reports_dir, "Executive_Audit_Investigation_Memo.html")

    md_content = _render_markdown(ctx)
    html_content = _render_html(ctx, chart_uri)

    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md_content)
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html_content)

    return {
        "markdown_path": md_path,
        "html_path": html_path,
        "chart_embedded": bool(chart_uri),
        "watchlist_count": len(ctx["watchlist"]),
    }


if __name__ == "__main__":
    res = generate_audit_dossier()
    print("[SUCCESS] Executive Audit Investigation Dossier generated:")
    print(f"  - Markdown : {res['markdown_path']}")
    print(f"  - HTML     : {res['html_path']}")
    print(f"  - Chart B64: {res['chart_embedded']} | Watchlist rows: {res['watchlist_count']}")
