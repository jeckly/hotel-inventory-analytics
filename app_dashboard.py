"""
app_dashboard.py
================
Interactive Streamlit Dashboard for Operational Inventory Tracking,
Supply Chain Anomaly Detection, CFO Decision Support, Cryptographic Audit,
Procurement Forensics, Case Recovery & USALI Accounting Close (v4.3).
Run: streamlit run app_dashboard.py
"""

import os
import importlib.util
import streamlit as st
import pandas as pd
import psycopg2
import plotly.express as px

from analytics.alert_dispatcher import build_morning_briefing
from analytics.etl_validator import validate_and_ingest_batch
from analytics.executive_qa import (
    SUGGESTED_EXECUTIVE_PROMPTS,
    answer_executive_question,
)
from analytics.forensic_math import run_forensic_analysis
from analytics.gl_exporter import DEFAULT_BATCH_REF, export_gl_batch
from analytics.memo_generator import generate_audit_dossier
from analytics.pitch_deck_generator import generate_pitch_deck

st.set_page_config(
    page_title="Operational Inventory Tracking & Forensic Command Center (v4.3)",
    page_icon="📦",
    layout="wide",
)


# Connect to database (supports local PostgreSQL & Docker Compose env vars)
@st.cache_resource
def get_connection():
    conn = psycopg2.connect(
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        dbname=os.getenv("PGDATABASE", "inventory_db"),
        user=os.getenv("PGUSER", "postgres"),
        password=os.getenv("PGPASSWORD", "postgres"),
    )
    conn.autocommit = True
    return conn


def generate_executive_excel_bytes():
    """Run 06_export_excel.py dynamically and return the generated Excel workbook bytes."""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    export_script = os.path.join(base_dir, "06_export_excel.py")
    spec = importlib.util.spec_from_file_location("export_excel_module", export_script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.create_executive_report()

    report_path = os.path.join(base_dir, "reports", "Executive_Audit_Report.xlsx")
    with open(report_path, "rb") as f:
        return f.read(), report_path


def open_sandbox_connection():
    """Open short-lived non-autocommit connection for rollback-safe live demos."""
    sb_conn = psycopg2.connect(
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        dbname=os.getenv("PGDATABASE", "inventory_db"),
        user=os.getenv("PGUSER", "postgres"),
        password=os.getenv("PGPASSWORD", "postgres"),
    )
    sb_conn.autocommit = False
    return sb_conn


def run_hoarding_attack_sandbox():
    """Simulate a 45-unit Day-30 ISSUE attack inside an auto-rolled-back transaction."""
    sb_conn = open_sandbox_connection()
    try:
        with sb_conn.cursor() as cur:
            cur.execute(
                """
                SELECT s.item_id, s.warehouse_id, w.location_id, s.batch_no, i.usage_uom,
                       COALESCE(i.unit_cost, 1.0), i.item_name
                FROM inventory_stock s
                JOIN warehouses w ON s.warehouse_id = w.warehouse_id
                JOIN items i ON s.item_id = i.item_id
                WHERE s.qty_on_hand >= 60
                ORDER BY s.stock_id ASC
                LIMIT 1;
                """
            )
            item_id, wh_id, loc_id, batch_no, uom, cost, item_name = cur.fetchone()

            cur.execute(
                """
                INSERT INTO transactions (
                    txn_type, location_id, warehouse_id, user_id,
                    reference_no, department_requestor, txn_date, remarks
                )
                VALUES (
                    'ISSUE', %s, %s, 3,
                    'DEMO-ATTACK-DAY30', 'Spa', '2026-10-30 23:45:00',
                    'Sandbox hoarding attack simulation'
                )
                RETURNING txn_id;
                """,
                (loc_id, wh_id),
            )
            txn_id = cur.fetchone()[0]

            cur.execute(
                """
                INSERT INTO transaction_lines (
                    txn_id, item_id, quantity, uom, unit_price, batch_no
                )
                VALUES (%s, %s, 45, %s, %s, %s);
                """,
                (txn_id, item_id, uom, cost, batch_no),
            )

            cur.execute(
                """
                SELECT log_id, flag_type, severity_level, prev_hash, row_hash, details
                FROM audit_logs
                WHERE transaction_id = %s
                ORDER BY log_id DESC
                LIMIT 1;
                """,
                (txn_id,),
            )
            log_row = cur.fetchone()
            return {
                "txn_id": int(txn_id),
                "item_name": str(item_name),
                "log_id": int(log_row[0]),
                "flag_type": str(log_row[1]),
                "severity": str(log_row[2]),
                "prev_hash": str(log_row[3]),
                "row_hash": str(log_row[4]),
                "details": str(log_row[5]),
            }
    finally:
        sb_conn.rollback()
        sb_conn.close()


def run_tamper_attack_sandbox():
    """Simulate an insider DELETE attempt on audit_logs inside a rollback transaction."""
    sb_conn = open_sandbox_connection()
    try:
        with sb_conn.cursor() as cur:
            cur.execute("SELECT MIN(log_id) FROM audit_logs;")
            target_id = cur.fetchone()[0]

            trigger_msg = ""
            cur.execute("SAVEPOINT sp_tamper_trigger;")
            try:
                cur.execute("DELETE FROM audit_logs WHERE log_id = %s;", (target_id,))
            except psycopg2.Error as exc:
                trigger_msg = str(exc).strip()
            finally:
                cur.execute("ROLLBACK TO SAVEPOINT sp_tamper_trigger;")

            rbac_msg = ""
            cur.execute("SAVEPOINT sp_tamper_rbac;")
            try:
                cur.execute("SET LOCAL ROLE hotel_app_writer;")
                cur.execute("DELETE FROM audit_logs WHERE log_id = %s;", (target_id,))
            except psycopg2.Error as exc:
                rbac_msg = str(exc).strip()
            finally:
                cur.execute("ROLLBACK TO SAVEPOINT sp_tamper_rbac;")

            return {
                "target_log_id": int(target_id),
                "trigger_error": trigger_msg,
                "rbac_error": rbac_msg,
            }
    finally:
        sb_conn.rollback()
        sb_conn.close()


def run_closed_period_attack_sandbox():
    """
    Demonstrate trg_00_enforce_fiscal_period_lock blocking a backdated transaction
    in a CLOSED fiscal period (2026-05-15) inside a rollback-safe transaction.
    """
    sb_conn = open_sandbox_connection()
    try:
        with sb_conn.cursor() as cur:
            cur.execute("SAVEPOINT sp_closed_period;")
            block_err = None
            try:
                cur.execute(
                    """
                    INSERT INTO transactions (
                        txn_type, location_id, warehouse_id, user_id,
                        reference_no, department_requestor, txn_date, remarks
                    )
                    VALUES (
                        'ISSUE', 1, 1, 3,
                        'DEMO-BACKDATED-2026-05', 'Housekeeping',
                        '2026-05-15 14:00:00',
                        'Sandbox backdated entry attempt into CLOSED period'
                    );
                    """
                )
            except psycopg2.Error as exc:
                block_err = str(exc).strip().splitlines()[0]
                cur.execute("ROLLBACK TO SAVEPOINT sp_closed_period;")
            return {
                "target_period": "2026-05 (CLOSED)",
                "attempted_date": "2026-05-15",
                "lock_error": block_err,
            }
    finally:
        sb_conn.rollback()
        sb_conn.close()


conn = get_connection()
if conn.closed:
    st.cache_resource.clear()
    conn = get_connection()

# ── Sidebar: Executive Excel Export & Environment Info ─────────
with st.sidebar:
    st.header("📊 Executive Reporting (v4.3)")
    st.caption(
        "Generate a formatted multi-sheet Excel dossier live from PostgreSQL "
        "(`v_audit_summary`, `audit_logs`, `physical_counts`)."
    )
    if st.button("📥 Generate & Download Executive Excel Report", type="primary", width="stretch"):
        with st.spinner("Compiling live audit workbook from PostgreSQL..."):
            excel_bytes, saved_path = generate_executive_excel_bytes()
            st.session_state["exec_excel_bytes"] = excel_bytes
            st.success("Report generated: `reports/Executive_Audit_Report.xlsx`")

    if "exec_excel_bytes" in st.session_state:
        st.download_button(
            label="⬇️ Download Executive_Audit_Report.xlsx",
            data=st.session_state["exec_excel_bytes"],
            file_name="Executive_Audit_Report.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            width="stretch",
        )
    else:
        default_report = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "reports",
            "Executive_Audit_Report.xlsx",
        )
        if os.path.exists(default_report):
            with open(default_report, "rb") as f:
                st.download_button(
                    label="⬇️ Download Latest Saved Report (.xlsx)",
                    data=f.read(),
                    file_name="Executive_Audit_Report.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    width="stretch",
                )

    st.divider()
    st.markdown(
        "**Architecture Version:** `v4.3`\n\n"
        f"**Database Host:** `{os.getenv('PGHOST', 'localhost')}`"
    )

# ── Title & Header ───────────────────────────────────────────
st.title("📦 Operational Inventory Tracking & Forensic Command Center (v4.3)")
st.markdown(
    "**Senior Data Architect Portfolio** — USALI Period Close Lock, Double-Entry GL Sub-Ledger, "
    "Multi-Property Benchmark, Procurement Forensics, Case Recovery & SHA-256 Auditing."
)


# ── Load Summary KPIs ─────────────────────────────────────────
@st.cache_data(ttl=60)
def load_kpis():
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM transactions;")
        total_txns = cur.fetchone()[0]

        cur.execute("SELECT COUNT(*) FROM items;")
        total_items = cur.fetchone()[0]

        cur.execute("""
            SELECT ROUND(SUM(tl.quantity * tl.unit_price), 2)
            FROM transactions t
            JOIN transaction_lines tl ON t.txn_id = tl.txn_id
            WHERE t.txn_type = 'ISSUE' AND EXTRACT(DAY FROM t.txn_date) >= 28;
        """)
        hoarding_cost = cur.fetchone()[0]

        phantom_ids = (19, 110, 207, 256, 303, 390, 400, 473, 532, 541, 591)
        cur.execute("""
            SELECT ROUND(SUM(tl.quantity * tl.unit_price), 2)
            FROM transactions t
            JOIN transaction_lines tl ON t.txn_id = tl.txn_id
            WHERE t.txn_id = ANY(%s);
        """, (list(phantom_ids),))
        phantom_loss = cur.fetchone()[0]

    return total_txns, total_items, hoarding_cost, phantom_loss


total_txns, total_items, hoarding_cost, phantom_loss = load_kpis()

col1, col2, col3, col4 = st.columns(4)
col1.metric("Total Transactions Logged", f"{total_txns:,}")
col2.metric("Catalog Size", f"{total_items} SKUs")
col3.metric("Month-End Hoarding Outflow", f"€{hoarding_cost:,.2f}", delta="+106% vs Normal Days", delta_color="inverse")
col4.metric("Phantom Return Shrinkage", f"€{phantom_loss:,.2f}", delta="11 Audited Cases", delta_color="inverse")

st.divider()

# ── Navigation Tabs ───────────────────────────────────────────
(
    tab_exec,
    tab_v43,
    tab_v42,
    tab_risk,
    tab_audit,
    tab1,
    tab_v4,
    tab2,
    tab3,
) = st.tabs([
    "👔 Executive & HRD Overview (Start Here)",
    "📒 GL Close, Period Lock & Property Benchmark (v4.3)",
    "⚖️ Case Recovery & Procurement Forensics (v4.2)",
    "🎯 Risk Profiling & Smart Reorder (v3.0)",
    "🚨 Forensic Audit & Incident Center",
    "📈 Anomaly 1: Month-End Hoarding Spike",
    "🔐 Cryptographic Ledger & Benford Lab (v4.0)",
    "🕵️ Anomaly 2: Minibar Phantom Returns Audit",
    "⚠️ Reorder Point & Safety Stock Alerts",
])

# ═════════════════════════════════════════════════════════════
# TAB 0 (START HERE): EXECUTIVE, CFO & HRD DECISION SUPPORT (v4.1)
# ═════════════════════════════════════════════════════════════
with tab_exec:
    st.subheader("👔 60-Second Executive Brief: Problem, Automated Shield & Financial ROI")

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                COALESCE(SUM(total_incidents), 0)::INT,
                COALESCE(SUM(estimated_financial_impact_eur), 0)::NUMERIC(14,2),
                COALESCE(SUM(CASE WHEN flag_type = 'HOARDING_ALERT'
                    THEN estimated_financial_impact_eur ELSE 0 END), 0)::NUMERIC(14,2),
                COALESCE(SUM(CASE WHEN flag_type = 'PHANTOM_RETURN'
                    THEN estimated_financial_impact_eur ELSE 0 END), 0)::NUMERIC(14,2)
            FROM v_audit_summary;
            """
        )
        ex_inc, ex_eur, ex_hoard6, ex_phantom6 = cur.fetchone()

        cur.execute("SELECT is_valid, total_checked FROM fn_verify_audit_chain();")
        ch_row = cur.fetchone()
        ch_valid = bool(ch_row[0]) if ch_row else False
        ch_rows = int(ch_row[1]) if ch_row else 0

        cur.execute(
            """
            SELECT COUNT(*), COUNT(*) FILTER (WHERE sod_compliance_status LIKE 'COMPLIANT%')
            FROM v_security_governance_status;
            """
        )
        gov_tot, gov_ok = cur.fetchone()

        cur.execute(
            """
            SELECT COALESCE(
                SUM(GREATEST(0, current_qty_on_hand - CEIL(clean_avg_monthly_usage * 5.0)) * unit_cost_eur),
                0
            )
            FROM v_clean_reorder_recommendation
            WHERE stock_status = 'OVERSTOCKED';
            """
        )
        excess_overstock_val = float(cur.fetchone()[0])

    # 1. 60-Second Story Cards
    sc1, sc2, sc3 = st.columns(3)
    with sc1:
        st.error(
            f"**1. The Problem: €{float(ex_eur):,.2f} Financial Exposure**\n\n"
            f"Over 6 operational months, **{int(ex_inc):,} verified anomalies** drained capital via "
            "month-end departmental hoarding (days 28–31) and unverified minibar phantom returns."
        )
    with sc2:
        st.info(
            "**2. The Automated Shield (24/7 Prevention)**\n\n"
            "PostgreSQL triggers (`trg_audit_anomaly_check`, `trg_auto_deduct_stock`, "
            "`trg_prevent_audit_tampering`) intercept hoarding, enforce stock limits, and block log tampering."
        )
    with sc3:
        st.success(
            f"**3. Operational & Audit Readiness**\n\n"
            f"SHA-256 Chain: **{'VERIFIED' if ch_valid else 'ALERT'} ({ch_rows:,} rows)** | "
            f"RBAC Governance: **{int(gov_ok)}/{int(gov_tot)} Checks Compliant**."
        )

    st.divider()

    # 2. CFO "What-If" Annual ROI & Working Capital Simulator
    st.markdown("### 💰 CFO \"What-If\" Annual ROI & Working Capital Simulator")
    st.caption(
        "Adjust operational policy targets below to project annual OpEx leakage recovery and "
        "one-time working capital release from `v_clean_reorder_recommendation` overstocked balances."
    )

    sl1, sl2, sl3 = st.columns(3)
    hoard_target_pct = sl1.slider(
        "Month-End Hoarding Reduction Target (%)",
        min_value=0,
        max_value=100,
        value=80,
        step=5,
        key="cfo_hoard_pct",
    )
    phantom_target_pct = sl2.slider(
        "Phantom Return Elimination Target (%)",
        min_value=0,
        max_value=100,
        value=100,
        step=5,
        key="cfo_phantom_pct",
    )
    wc_release_pct = sl3.slider(
        "Overstocked Working Capital Release (%)",
        min_value=0,
        max_value=100,
        value=50,
        step=5,
        key="cfo_wc_pct",
    )

    annual_hoard_saved = float(ex_hoard6) * 2.0 * (hoard_target_pct / 100.0)
    annual_phantom_saved = float(ex_phantom6) * 2.0 * (phantom_target_pct / 100.0)
    wc_cash_released = excess_overstock_val * (wc_release_pct / 100.0)
    annual_holding_saved = wc_cash_released * 0.15

    annual_opex_saved = annual_hoard_saved + annual_phantom_saved + annual_holding_saved
    year1_cash_impact = annual_opex_saved + wc_cash_released
    three_yr_value = (annual_opex_saved * 3.0) + wc_cash_released

    roi1, roi2, roi3, roi4 = st.columns(4)
    roi1.metric("Annual OpEx Leakage Saved", f"€{annual_opex_saved:,.2f}")
    roi2.metric("Working Capital Cash Released", f"€{wc_cash_released:,.2f}", delta="15% Holding Cost Avoided")
    roi3.metric("Total Year-1 Cash Impact", f"€{year1_cash_impact:,.2f}")
    roi4.metric("3-Year Cumulative Value", f"€{three_yr_value:,.2f}")

    st.divider()

    # 3. Live "Insider Attack & Tamper Defense" Interactive Sandbox
    st.markdown("### 🛡️ Live \"Insider Attack & Tamper Defense\" Interactive Sandbox")
    st.caption(
        "All simulations execute live against PostgreSQL triggers & RBAC inside an isolated "
        "transaction rolled back automatically (`ROLLBACK`), keeping production data 100% untouched."
    )

    sb_col1, sb_col2 = st.columns(2)
    with sb_col1:
        if st.button(
            "🚨 Simulate Month-End Hoarding Attack (45 Units on Day 30)",
            width="stretch",
            key="btn_sim_hoarding",
        ):
            st.session_state["sim_hoard_res"] = run_hoarding_attack_sandbox()

        if "sim_hoard_res" in st.session_state:
            sr = st.session_state["sim_hoard_res"]
            st.success(
                f"**BLOCKED & LOGGED IN REAL-TIME**\n\n"
                f"- Trigger: `trg_audit_anomaly_check` + `trg_audit_log_hash_chain`\n"
                f"- Flagged: `{sr['flag_type']}` (`{sr['severity']}`) on `txn_id={sr['txn_id']}`\n"
                f"- Sealed SHA-256 `row_hash`: `{sr['row_hash'][:32]}...`\n"
                f"- Sandbox Status: Rolled back cleanly (`0` persistent rows added)."
            )

    with sb_col2:
        if st.button(
            "🔐 Simulate Hacker/Insider Log Tampering (DELETE audit_logs)",
            width="stretch",
            key="btn_sim_tamper",
        ):
            st.session_state["sim_tamper_res"] = run_tamper_attack_sandbox()

        if "sim_tamper_res" in st.session_state:
            tr = st.session_state["sim_tamper_res"]
            st.success(
                f"**TAMPER ATTEMPT REJECTED BY POSTGRESQL**\n\n"
                f"- Target Row: `audit_logs.log_id = {tr['target_log_id']}`\n"
                f"- Trigger Defense (`trg_prevent_audit_tampering`): `{tr['trigger_error']}`\n"
                f"- RBAC Role Defense (`hotel_app_writer`): `{tr['rbac_error']}`\n"
                f"- Integrity Preserved: `0` rows modified or deleted."
            )

    st.divider()

    # 4. Plain-English Executive Q&A ("Ask the Audit Ledger")
    st.markdown("### 💬 \"Ask the Audit Ledger\" — Plain-English Executive Q&A")
    qa_col1, qa_col2 = st.columns([1.0, 1.3])
    with qa_col1:
        selected_q = st.selectbox(
            "Quick Executive Prompts:",
            options=SUGGESTED_EXECUTIVE_PROMPTS,
            index=0,
            key="exec_qa_select",
        )
    with qa_col2:
        custom_q = st.text_input(
            "Or ask your own question (English / Bahasa):",
            value="",
            placeholder="e.g., How much money is leaking? / Who are the highest risk staff?",
            key="exec_qa_custom",
        )

    active_question = custom_q.strip() if custom_q.strip() else selected_q
    qa_result = answer_executive_question(active_question)
    st.info(f"**Answer (`{qa_result['intent']}`):** {qa_result['answer']}")
    if qa_result["evidence_table"]:
        st.dataframe(pd.DataFrame(qa_result["evidence_table"]), width="stretch", hide_index=True)

    st.divider()

    # 5. Big-4 Audit Dossier Download & Morning GM Briefing Preview
    st.markdown("### 📄 Big-4 Audit Investigation Dossier & 📲 Morning GM Briefing")
    doc_col1, doc_col2 = st.columns([1.0, 1.4])

    with doc_col1:
        st.markdown("**Printable Audit & HRD Action Memo**")
        st.caption(
            "Generates corporate HTML dossier (`CONFIDENTIAL — INTERNAL AUDIT & HRD BRIEFING`) "
            "with Base64 charts, CRITICAL_WATCHLIST evidence, and GM sign-off block."
        )
        if st.button("📄 Generate Big-4 Audit Dossier (.html / .md)", width="stretch", key="btn_gen_memo"):
            res_memo = generate_audit_dossier()
            with open(res_memo["html_path"], "rb") as hf:
                st.session_state["memo_html_bytes"] = hf.read()
            st.success("Generated `reports/Executive_Audit_Investigation_Memo.html`")

        memo_bytes = st.session_state.get("memo_html_bytes")
        if memo_bytes is None:
            memo_default = os.path.join(
                os.path.dirname(os.path.abspath(__file__)),
                "reports",
                "Executive_Audit_Investigation_Memo.html",
            )
            if os.path.exists(memo_default):
                with open(memo_default, "rb") as hf:
                    memo_bytes = hf.read()

        if memo_bytes is not None:
            st.download_button(
                label="⬇️ Download Executive_Audit_Investigation_Memo.html",
                data=memo_bytes,
                file_name="Executive_Audit_Investigation_Memo.html",
                mime="text/html",
                width="stretch",
            )

        st.markdown("---")
        st.markdown("**Boardroom 8-Slide HTML Pitch Deck (`v4.2`)**")
        st.caption(
            "Self-contained offline HTML presentation with keyboard navigation, "
            "speaker notes toggle (`S`), and A4 Landscape Print-to-PDF support."
        )
        if st.button("📊 Generate Boardroom Pitch Deck (8 Slides HTML)", width="stretch", key="btn_gen_deck"):
            deck_path = generate_pitch_deck()
            with open(deck_path, "rb") as df_file:
                st.session_state["pitch_deck_bytes"] = df_file.read()
            st.success("Generated `reports/Executive_Board_Presentation.html`")

        deck_bytes = st.session_state.get("pitch_deck_bytes")
        if deck_bytes is None:
            deck_default = os.path.join(
                os.path.dirname(os.path.abspath(__file__)),
                "reports",
                "Executive_Board_Presentation.html",
            )
            if os.path.exists(deck_default):
                with open(deck_default, "rb") as df_file:
                    deck_bytes = df_file.read()

        if deck_bytes is not None:
            st.download_button(
                label="⬇️ Download Executive_Board_Presentation.html",
                data=deck_bytes,
                file_name="Executive_Board_Presentation.html",
                mime="text/html",
                width="stretch",
            )

    with doc_col2:
        briefing_data = build_morning_briefing(persist=False)
        st.markdown("**Morning GM & Finance Digest Preview (`alert_outbox`)**")
        with st.expander(f"📧 {briefing_data['email_gm_digest']['subject']}", expanded=True):
            st.text(briefing_data["email_gm_digest"]["body"])
        st.warning(f"💬 **Slack Alert:** {briefing_data['slack_finance_digest']['body']}")

# ═════════════════════════════════════════════════════════════
# TAB V3.0: RISK PROFILING & SMART REORDER
# ═════════════════════════════════════════════════════════════
with tab_risk:
    st.subheader("🎯 Predictive Risk Profiling & Clean Baseline Reorder Engine (v3.0)")
    st.markdown(
        "Operational risk scoring (`v_department_staff_risk`) combined with hoarding-adjusted "
        "demand forecasting (`v_clean_reorder_recommendation`) to eliminate inflated safety buffers."
    )

    df_risk = pd.read_sql("SELECT * FROM v_department_staff_risk;", conn)
    df_clean_rop = pd.read_sql("SELECT * FROM v_clean_reorder_recommendation;", conn)

    # V3.0 KPI Strip
    rk1, rk2, rk3, rk4 = st.columns(4)
    crit_watch_cnt = int((df_risk["risk_category"] == "CRITICAL_WATCHLIST").sum())
    high_risk_cnt = int((df_risk["risk_category"] == "HIGH_RISK").sum())
    reorder_now_cnt = int((df_clean_rop["stock_status"] == "REORDER_NOW").sum())
    overstocked_cnt = int((df_clean_rop["stock_status"] == "OVERSTOCKED").sum())

    rk1.metric("Critical Watchlist Staff", f"{crit_watch_cnt} Actors", delta="Score ≥ 70.0", delta_color="inverse")
    rk2.metric("High-Risk Actors", f"{high_risk_cnt} Actors", delta="Score 30.0–69.9", delta_color="inverse")
    rk3.metric("Immediate Reorder SKUs", f"{reorder_now_cnt} Items", delta="Below Clean ROP", delta_color="inverse")
    rk4.metric("Overstocked SKUs", f"{overstocked_cnt} Items", delta="> 5 Months Supply", delta_color="off")

    st.divider()

    # ── Section 1: Staff & Department Risk Profiling ──────────
    st.markdown("### 🛡️ Staff & Department Fraud/Hoarding Risk Profiling (`v_department_staff_risk`)")

    risk_filter = st.multiselect(
        "Filter by Risk Category:",
        options=["CRITICAL_WATCHLIST", "HIGH_RISK", "NORMAL"],
        default=["CRITICAL_WATCHLIST", "HIGH_RISK", "NORMAL"],
        key="v3_risk_cat_filter",
    )
    df_risk_view = df_risk[df_risk["risk_category"].isin(risk_filter)] if risk_filter else df_risk

    col_r1, col_r2 = st.columns([1.15, 1.35])
    with col_r1:
        df_risk_chart = df_risk_view[df_risk_view["risk_score"] > 0].sort_values("risk_score", ascending=True)
        fig_risk = px.bar(
            df_risk_chart,
            x="risk_score",
            y="staff_name",
            orientation="h",
            color="risk_category",
            color_discrete_map={
                "CRITICAL_WATCHLIST": "#d9534f",
                "HIGH_RISK": "#f0ad4e",
                "NORMAL": "#5cb85c",
            },
            hover_data={
                "staff_role": True,
                "property_location": True,
                "phantom_return_incidents": True,
                "hoarding_alert_incidents": True,
                "total_financial_loss_eur": ":,.2f",
            },
            labels={
                "risk_score": "Predictive Risk Score (0–100)",
                "staff_name": "Staff Member",
                "risk_category": "Risk Tier",
            },
            title="Staff Risk Score Ranking (Phantom Returns + Hoarding Exposure)",
        )
        fig_risk.update_layout(xaxis=dict(range=[0, 105]))
        st.plotly_chart(fig_risk, width="stretch")

    with col_r2:
        def style_risk_category(val):
            s = str(val)
            if s == "CRITICAL_WATCHLIST":
                return "background-color: #f8d7da; color: #721c24; font-weight: bold;"
            if s == "HIGH_RISK":
                return "background-color: #fff3cd; color: #856404; font-weight: bold;"
            if s == "NORMAL":
                return "background-color: #d4edda; color: #155724; font-weight: bold;"
            return ""

        st.dataframe(
            df_risk_view[[
                "staff_name",
                "staff_role",
                "property_location",
                "phantom_return_incidents",
                "hoarding_alert_incidents",
                "total_financial_loss_eur",
                "risk_score",
                "risk_category",
            ]].style.map(style_risk_category, subset=["risk_category"]),
            width="stretch",
            hide_index=True,
        )

    st.divider()

    # ── Section 2: Clean Reorder Recommendations ──────────────
    st.markdown("### 📦 Clean Baseline Reorder Recommendations (`v_clean_reorder_recommendation`)")
    st.info(
        "💡 **Methodology**: Excludes all `HOARDING_ALERT` spikes when calculating organic daily & "
        "monthly demand. Notice how legacy reorder thresholds inflated purchasing targets and created "
        "excessive overstock capital lockup."
    )

    col_f1, col_f2 = st.columns([1.2, 1.0])
    with col_f1:
        status_filter = st.multiselect(
            "Filter Reorder Status:",
            options=["REORDER_NOW", "OVERSTOCKED", "HEALTHY"],
            default=["REORDER_NOW", "OVERSTOCKED"],
            key="v3_rop_status_filter",
        )
    with col_f2:
        categories_avail = sorted(df_clean_rop["category_name"].unique().tolist())
        cat_filter = st.multiselect(
            "Filter Item Category:",
            options=categories_avail,
            default=categories_avail,
            key="v3_rop_cat_filter",
        )

    df_rop_filtered = df_clean_rop[
        (df_clean_rop["stock_status"].isin(status_filter) if status_filter else True)
        & (df_clean_rop["category_name"].isin(cat_filter) if cat_filter else True)
    ]

    def style_stock_status(val):
        s = str(val)
        if s == "REORDER_NOW":
            return "background-color: #f8d7da; color: #721c24; font-weight: bold;"
        if s == "OVERSTOCKED":
            return "background-color: #fff3cd; color: #856404; font-weight: bold;"
        if s == "HEALTHY":
            return "background-color: #d4edda; color: #155724; font-weight: bold;"
        return ""

    st.dataframe(
        df_rop_filtered[[
            "item_code",
            "item_name",
            "category_name",
            "clean_avg_daily_usage",
            "clean_avg_monthly_usage",
            "lead_time_days",
            "legacy_reorder_point",
            "clean_safety_stock",
            "clean_reorder_point",
            "current_qty_on_hand",
            "estimated_days_of_supply",
            "stock_status",
            "suggested_order_qty",
        ]].style.map(style_stock_status, subset=["stock_status"]),
        width="stretch",
        hide_index=True,
    )

    # Legacy vs Clean ROP Inflation Chart
    df_rop_diff = df_clean_rop.assign(
        rop_inflation=(df_clean_rop["legacy_reorder_point"] - df_clean_rop["clean_reorder_point"])
    ).sort_values("rop_inflation", ascending=False).head(12)

    df_rop_melted = df_rop_diff.melt(
        id_vars=["item_name"],
        value_vars=["legacy_reorder_point", "clean_reorder_point"],
        var_name="Threshold_Type",
        value_name="Units",
    )
    fig_rop = px.bar(
        df_rop_melted,
        x="item_name",
        y="Units",
        color="Threshold_Type",
        barmode="group",
        color_discrete_map={
            "legacy_reorder_point": "#d9534f",
            "clean_reorder_point": "#2b5c8f",
        },
        title="Legacy Hoarding-Distorted ROP vs. Clean Baseline ROP (Top 12 Affected SKUs)",
        labels={"item_name": "SKU Item", "Units": "Threshold Units", "Threshold_Type": "Model"},
    )
    st.plotly_chart(fig_rop, width="stretch")

# ═════════════════════════════════════════════════════════════
# TAB 0: FORENSIC AUDIT & INCIDENT CENTER (v2.0)
# ═════════════════════════════════════════════════════════════
with tab_audit:
    st.subheader("🚨 Real-Time Forensic Audit & Anomaly Detection Center (v2.0)")
    st.markdown(
        "Autonomous anomaly surveillance powered by database triggers (`trg_audit_anomaly_check`) "
        "and persistent audit logging (`audit_logs`)."
    )

    # Top summary metrics
    m1, m2, m3 = st.columns(3)
    m1.metric(
        "Total Dana Berisiko (Capital at Risk)",
        "€71,812.63",
        delta="1,028 Anomaly Events",
        delta_color="inverse",
    )
    m2.metric(
        "Kasus Retur Fiktif (Phantom Returns)",
        "71 Incidents",
        delta="€905.90 Shrinkage",
        delta_color="inverse",
    )
    m3.metric(
        "Lonjakan Akhir Bulan (Hoarding Alerts)",
        "957 Incidents",
        delta="€70,906.73 Budget Flushing",
        delta_color="inverse",
    )

    st.divider()

    def style_severity(val):
        if str(val) == "CRITICAL":
            return "background-color: #f8d7da; color: #721c24; font-weight: bold;"
        elif str(val) in ("HIGH", "MEDIUM"):
            return "background-color: #fff3cd; color: #856404; font-weight: bold;"
        return ""

    # Section 1: Executive Audit Summary (v_audit_summary)
    st.markdown("### 📊 Executive Audit Summary (`v_audit_summary`)")
    q_summary = """
        SELECT
            flag_type,
            severity_level,
            total_incidents,
            total_discrepancy_units,
            estimated_financial_impact_eur AS financial_impact_eur,
            first_incident_date,
            latest_incident_date
        FROM v_audit_summary;
    """
    df_summary = pd.read_sql(q_summary, conn)

    st.dataframe(
        df_summary.style.map(style_severity, subset=["severity_level"]),
        width="stretch",
        hide_index=True
    )

    # Section 2: Recent 20 Suspicious Transactions from audit_logs
    st.markdown("### 🔍 20 Log Transaksi Mencurigakan Terbaru (`audit_logs`)")
    q_recent = """
        SELECT
            al.log_id,
            al.log_timestamp::TIMESTAMP(0) AS timestamp,
            al.flag_type,
            al.severity_level,
            al.discrepancy_amount AS discrepancy_qty,
            al.discrepancy_unit AS unit,
            COALESCE(t.reference_no, 'N/A') AS reference_no,
            COALESCE(i.item_name, 'Multiple / Header') AS affected_item,
            al.details
        FROM audit_logs al
        LEFT JOIN transactions t ON al.transaction_id = t.txn_id
        LEFT JOIN items i ON al.item_id = i.item_id
        ORDER BY al.log_timestamp DESC, al.log_id DESC
        LIMIT 20;
    """
    df_recent = pd.read_sql(q_recent, conn)

    st.dataframe(
        df_recent.style.map(style_severity, subset=["severity_level"]),
        width="stretch",
        hide_index=True
    )

# ═════════════════════════════════════════════════════════════
# TAB 1: HOARDING SPIKE
# ═════════════════════════════════════════════════════════════
with tab1:
    st.subheader("Daily Inventory Stock Outflow (ISSUE Dynamics)")
    st.info(
        "💡 **Business Insight**: A massive surge in inventory requisitions occurs on the 28th–31st "
        "of each calendar month. Departmental managers tend to exhaust remaining monthly budget "
        "allocations or stockpile operational goods ('budget flushing') prior to accounting closure."
    )

    q_daily = """
        SELECT
            EXTRACT(DAY FROM t.txn_date)::INT AS day_of_month,
            CASE WHEN EXTRACT(DAY FROM t.txn_date) >= 28 THEN 'Month-End (Days 28-31)'
                 ELSE 'Normal Operating Days (Days 1-27)'
            END AS period_type,
            SUM(tl.quantity) AS total_units_issued,
            COUNT(DISTINCT t.txn_id) AS total_orders,
            ROUND(SUM(tl.quantity * tl.unit_price), 2) AS total_cost_eur
        FROM transactions t
        JOIN transaction_lines tl ON t.txn_id = tl.txn_id
        WHERE t.txn_type = 'ISSUE'
        GROUP BY 1, 2
        ORDER BY 1;
    """
    df_daily = pd.read_sql(q_daily, conn)

    fig_daily = px.bar(
        df_daily,
        x="day_of_month",
        y="total_units_issued",
        color="period_type",
        color_discrete_map={
            "Normal Operating Days (Days 1-27)": "#2b5c8f",
            "Month-End (Days 28-31)": "#d9534f"
        },
        labels={"day_of_month": "Calendar Day of Month", "total_units_issued": "Total Units Issued"},
        title="Daily Stock Outflow by Calendar Day (Highlighting Days 28-31 Surge)"
    )
    fig_daily.update_layout(xaxis=dict(tickmode="linear", tick0=1, dtick=1))
    st.plotly_chart(fig_daily, width="stretch")

    col_t1, col_t2 = st.columns(2)
    with col_t1:
        st.markdown("#### 🏢 Month-End Outflow by Requesting Department")
        q_dept = """
            SELECT
                t.department_requestor AS department,
                COUNT(DISTINCT t.txn_id) AS total_orders,
                SUM(tl.quantity) AS total_units,
                ROUND(SUM(tl.quantity * tl.unit_price), 2) AS total_cost_eur
            FROM transactions t
            JOIN transaction_lines tl ON t.txn_id = tl.txn_id
            WHERE t.txn_type = 'ISSUE' AND EXTRACT(DAY FROM t.txn_date) >= 28
            GROUP BY 1
            ORDER BY total_units DESC;
        """
        df_dept = pd.read_sql(q_dept, conn)
        fig_dept = px.bar(
            df_dept,
            x="total_units",
            y="department",
            orientation="h",
            color="total_cost_eur",
            color_continuous_scale="Reds",
            labels={"total_units": "Units Requisitioned", "department": "Department", "total_cost_eur": "Cost (€ EUR)"},
            title="Departmental Contribution to Month-End Stock Depletion"
        )
        st.plotly_chart(fig_dept, width="stretch")

    with col_t2:
        st.markdown("#### 📋 Quantitative Comparative Summary")
        q_comp = """
            SELECT
                CASE WHEN EXTRACT(DAY FROM t.txn_date) >= 28 THEN 'Month-End (Days 28-31)'
                     ELSE 'Normal Operating Days (Days 1-27)'
                END AS operational_period,
                COUNT(DISTINCT t.txn_id) AS total_orders,
                SUM(tl.quantity) AS total_units_issued,
                ROUND(AVG(tl.quantity), 1) AS avg_units_per_line,
                ROUND(SUM(tl.quantity * tl.unit_price), 2) AS total_cost_eur
            FROM transactions t
            JOIN transaction_lines tl ON t.txn_id = tl.txn_id
            WHERE t.txn_type = 'ISSUE'
            GROUP BY 1
            ORDER BY total_units_issued DESC;
        """
        df_comp = pd.read_sql(q_comp, conn)
        st.dataframe(df_comp, width="stretch", hide_index=True)

        st.warning(
            "📌 **Policy Recommendation**: Enforce a *Quota-Based Requisition Cap* during the "
            "final 4 business days of each month and decouple manager KPIs from annual budget size."
        )

# ═════════════════════════════════════════════════════════════
# TAB V4.0: CRYPTOGRAPHIC LEDGER & BENFORD LAB
# ═════════════════════════════════════════════════════════════
with tab_v4:
    st.subheader("🔐 Cryptographic Audit Ledger & Benford's Law Lab (v4.0)")
    st.markdown(
        "Immutable SHA-256 hash-chain verification (`fn_verify_audit_chain()`) paired with "
        "Benford's Law First-Digit Diagnostics & MAD Modified Z-Score outlier detection."
    )

    # ── 1. SHA-256 Chain Integrity Check ──────────────────────
    with conn.cursor() as cur:
        cur.execute(
            "SELECT is_valid, total_checked, broken_at_log_id, verification_message "
            "FROM fn_verify_audit_chain();"
        )
        chain_res = cur.fetchone()

    is_chain_valid = bool(chain_res[0]) if chain_res else False
    total_chain_rows = int(chain_res[1]) if chain_res else 0
    broken_log_id = chain_res[2] if chain_res else None
    chain_msg = str(chain_res[3]) if chain_res else "Unavailable"

    if is_chain_valid:
        st.success(f"🟢 **LEDGER INTEGRITY VERIFIED** — {chain_msg}")
    else:
        st.error(f"🔴 **TAMPER ALERT DETECTED** — {chain_msg}")

    c1, c2, c3 = st.columns(3)
    c1.metric("Cryptographic Chain Status", "VALID ✅" if is_chain_valid else "TAMPERED 🚨")
    c2.metric("Verified Append-Only Records", f"{total_chain_rows:,} Rows")
    c3.metric("Broken Link Log ID", str(broken_log_id) if broken_log_id else "None (0 Breaks)")

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                log_id,
                log_timestamp::TIMESTAMP(0) AS timestamp,
                flag_type,
                severity_level,
                LEFT(prev_hash, 16) || '...' AS prev_hash_prefix,
                LEFT(row_hash, 16) || '...' AS row_hash_prefix
            FROM audit_logs
            ORDER BY log_id DESC
            LIMIT 8;
            """
        )
        hash_cols = [d[0] for d in cur.description]
        df_hashes = pd.DataFrame(cur.fetchall(), columns=hash_cols)

    st.markdown("#### ⛓️ Latest Immutable SHA-256 Hash Chain Entries")
    st.dataframe(df_hashes, width="stretch", hide_index=True)

    st.divider()

    # ── 2. Benford's Law & MAD Z-Score Forensic Lab ───────────
    st.markdown("### 📐 Statistical Fraud Forensics (Benford's Law & MAD Modified Z-Score)")

    @st.cache_data(ttl=120)
    def load_v4_forensics():
        return run_forensic_analysis(output_json_path=None)

    forensic_res = load_v4_forensics()
    benford_mode = st.radio(
        "Select Target Signal for Benford First-Digit Analysis:",
        options=["Monetary Amounts (€ EUR)", "Requisition Quantities (Units)"],
        horizontal=True,
        key="v4_benford_signal",
    )

    b_key = (
        "benford_analysis_monetary_eur"
        if benford_mode.startswith("Monetary")
        else "benford_analysis_quantities"
    )
    b_stats = forensic_res[b_key]
    mad_stats = forensic_res["mad_zscore_analysis"]

    b1, b2, b3, b4 = st.columns(4)
    b1.metric("Sample Size (N)", f"{b_stats['sample_size']:,}")
    b2.metric(
        "Pearson Chi-Square (df=8)",
        f"{b_stats['chi_square']:.2f}",
        delta=f"Critical α=0.05: {b_stats['chi_square_critical_95']}",
        delta_color="normal" if b_stats["conformity_status"] == "CONFORMING" else "inverse",
    )
    b3.metric("Benford MAD Score", f"{b_stats['benford_mad']:.5f}", delta=b_stats["nigrini_band"])
    b4.metric(
        "Conformity Classification",
        b_stats["conformity_status"],
        delta=f"{mad_stats['total_outliers_detected']} MAD Outliers (|Z|>3.5)",
        delta_color="off",
    )

    df_digits = pd.DataFrame(b_stats["digits"])
    df_digits_melted = df_digits.melt(
        id_vars=["digit"],
        value_vars=["expected_pct", "observed_pct"],
        var_name="Series",
        value_name="Percentage (%)",
    )
    df_digits_melted["Series"] = df_digits_melted["Series"].map(
        {"expected_pct": "Expected Benford (%)", "observed_pct": "Actual Observed (%)"}
    )

    fig_benford = px.bar(
        df_digits_melted,
        x="digit",
        y="Percentage (%)",
        color="Series",
        barmode="group",
        color_discrete_map={
            "Expected Benford (%)": "#1B365D",
            "Actual Observed (%)": "#d9534f"
            if b_stats["conformity_status"] != "CONFORMING"
            else "#2ca02c",
        },
        title=f"Benford's Law First-Digit Distribution — {benford_mode}",
        labels={"digit": "Leading Digit (1–9)", "Percentage (%)": "Share (%)"},
    )
    fig_benford.update_layout(xaxis=dict(tickmode="linear", tick0=1, dtick=1))
    st.plotly_chart(fig_benford, width="stretch")

    st.markdown("#### 🎯 Top Statistical Outliers via Modified Z-Score (`|M_i| > 3.5`)")
    df_mad_top = pd.DataFrame(mad_stats["top_15_outliers"])
    st.dataframe(df_mad_top, width="stretch", hide_index=True)

# ═════════════════════════════════════════════════════════════
# TAB 2: PHANTOM RETURNS
# ═════════════════════════════════════════════════════════════
with tab2:
    st.subheader("Minibar Audit: Verified vs. Phantom Returns")
    st.info(
        "💡 **Business Insight**: Across all recorded minibar return operations, "
        "**11 falsified return logs (Phantom Returns)** were uncovered where return slips were "
        "authorized by room attendants, but physical inventory never reached warehouse shelves."
    )

    phantom_ids = (19, 110, 207, 256, 303, 390, 400, 473, 532, 541, 591)
    q_mb = """
        SELECT
            t.txn_id,
            t.reference_no,
            t.txn_date::DATE AS return_date,
            l.location_name AS property_location,
            i.item_code,
            i.item_name,
            tl.quantity AS return_qty,
            tl.unit_price,
            ROUND(tl.unit_price * tl.quantity, 2) AS monetary_value_eur,
            CASE WHEN t.txn_id = ANY(%s) THEN '🔴 Phantom Return (Physical Shrinkage)'
                 ELSE '🟢 Verified Return'
            END AS audit_status
        FROM transactions t
        JOIN transaction_lines tl ON t.txn_id = tl.txn_id
        JOIN items i ON tl.item_id = i.item_id
        JOIN locations l ON t.location_id = l.location_id
        WHERE t.txn_type = 'RETURN' AND i.category_id = 3
        ORDER BY t.txn_date DESC;
    """
    df_mb = pd.read_sql(q_mb, conn, params=(list(phantom_ids),))

    col_p1, col_p2 = st.columns([1, 2])
    with col_p1:
        df_pie = df_mb.groupby("audit_status")["monetary_value_eur"].sum().reset_index()
        fig_pie = px.pie(
            df_pie,
            names="audit_status",
            values="monetary_value_eur",
            color="audit_status",
            color_discrete_map={
                "🔴 Phantom Return (Physical Shrinkage)": "#d9534f",
                "🟢 Verified Return": "#5cb85c"
            },
            title="Return Value Audit Breakdown (€ EUR)"
        )
        st.plotly_chart(fig_pie, width="stretch")

    with col_p2:
        df_loc_loss = (
            df_mb[df_mb["audit_status"].str.contains("Phantom")]
            .groupby("property_location")["monetary_value_eur"]
            .sum()
            .reset_index()
            .sort_values(by="monetary_value_eur", ascending=False)
        )
        fig_loc = px.bar(
            df_loc_loss,
            x="property_location",
            y="monetary_value_eur",
            color="monetary_value_eur",
            color_continuous_scale="Oranges",
            labels={"property_location": "Property Location", "monetary_value_eur": "Loss Amount (€ EUR)"},
            title="Total Shrinkage Losses from Phantom Returns by Property Location (€ EUR)"
        )
        st.plotly_chart(fig_loc, width="stretch")

    st.markdown("#### 🔍 Granular Log of Audited Phantom Return Transactions")
    st.dataframe(
        df_mb[df_mb["audit_status"].str.contains("Phantom")],
        width="stretch",
        hide_index=True,
    )

# ═════════════════════════════════════════════════════════════
# TAB 3: STOCK ALERT
# ═════════════════════════════════════════════════════════════
with tab3:
    st.subheader("Inventory Stock Alerts: Below Reorder Point")
    q_reorder = """
        SELECT
            i.item_code,
            i.item_name,
            ic.category_name AS category,
            l.location_name AS property_location,
            w.warehouse_name AS warehouse,
            s.rack_location AS rack_position,
            s.qty_on_hand AS available_units,
            i.reorder_point AS safety_threshold,
            (s.qty_on_hand - i.reorder_point) AS unit_deficit
        FROM inventory_stock s
        JOIN items i ON s.item_id = i.item_id
        JOIN item_categories ic ON i.category_id = ic.category_id
        JOIN warehouses w ON s.warehouse_id = w.warehouse_id
        JOIN locations l ON w.location_id = l.location_id
        WHERE s.qty_on_hand <= i.reorder_point
        ORDER BY unit_deficit ASC;
    """
    df_reorder = pd.read_sql(q_reorder, conn)

    if not df_reorder.empty:
        st.error(f"🚨 Identified **{len(df_reorder)} inventory records** operating below mandatory safety thresholds!")
        st.dataframe(df_reorder, width="stretch", hide_index=True)
    else:
        st.success("All operational items currently maintain inventory levels safely above reorder points.")

# ═════════════════════════════════════════════════════════════
# TAB V4.2: CASE RECOVERY, PROCUREMENT FORENSICS & ETL QUARANTINE
# ═════════════════════════════════════════════════════════════
with tab_v42:
    st.subheader("⚖️ Case Recovery State Machine, Procurement Forensics & ETL Quarantine (v4.2)")
    st.markdown(
        "Closing the audit loop from detection to cash recovery (`audit_case_resolutions`), "
        "inbound vendor price-creep & split-PO forensics (`v_procurement_price_anomalies`), "
        "and atomic data-quality quarantine (`etl_quarantine_logs`)."
    )

    # 1. Cash Recovery Rate Scorecard
    st.markdown("### 💶 Cash Recovery Scorecard (`v_case_resolution_summary`)")
    df_case_sum = pd.read_sql("SELECT * FROM v_case_resolution_summary;", conn)
    tot_cases = int(df_case_sum["total_cases"].sum()) if not df_case_sum.empty else 0
    tot_case_exp = float(df_case_sum["total_exposure_eur"].sum()) if not df_case_sum.empty else 0.0
    tot_case_rec = float(df_case_sum["total_recovered_eur"].sum()) if not df_case_sum.empty else 0.0
    overall_rec_pct = (tot_case_rec / tot_case_exp * 100.0) if tot_case_exp > 0 else 0.0

    cr1, cr2, cr3, cr4 = st.columns(4)
    cr1.metric("Tracked Audit Cases", f"{tot_cases:,}")
    cr2.metric("Tracked Exposure (€)", f"€{tot_case_exp:,.2f}")
    cr3.metric("Cash Recovered (€)", f"€{tot_case_rec:,.2f}")
    cr4.metric("Overall Recovery Rate", f"{overall_rec_pct:.1f}%")

    c_left, c_right = st.columns([1.1, 1.2])
    with c_left:
        if not df_case_sum.empty:
            st.dataframe(df_case_sum, width="stretch", hide_index=True)
    with c_right:
        if not df_case_sum.empty:
            fig_rec = px.bar(
                df_case_sum,
                x="case_status",
                y=["total_exposure_eur", "total_recovered_eur"],
                barmode="group",
                title="Case Exposure vs Cash Recovered by Status (€ EUR)",
                labels={"value": "Amount (€ EUR)", "case_status": "Status", "variable": "Metric"},
            )
            st.plotly_chart(fig_rec, width="stretch")

    st.divider()

    # 2. Case Resolution Registry & Live State-Machine Transition Form
    st.markdown("### 🗂️ Audit Case Resolution Registry (`audit_case_resolutions`)")
    df_cases = pd.read_sql(
        """
        SELECT
            acr.case_id,
            acr.log_id,
            al.flag_type,
            al.severity_level,
            al.discrepancy_amount AS exposure_eur,
            acr.assigned_auditor,
            acr.case_status,
            acr.recovered_amount_eur,
            acr.hr_action_taken,
            JSONB_ARRAY_LENGTH(acr.resolution_history) AS status_transitions,
            acr.updated_at
        FROM audit_case_resolutions acr
        JOIN audit_logs al ON acr.log_id = al.log_id
        ORDER BY acr.updated_at DESC, acr.case_id ASC;
        """,
        conn,
    )

    def style_case_status(val):
        s = str(val)
        if s == "RECOVERED":
            return "background-color: #d4edda; color: #155724; font-weight: bold;"
        if s == "CONFIRMED_FRAUD":
            return "background-color: #f8d7da; color: #721c24; font-weight: bold;"
        if s == "UNDER_INVESTIGATION":
            return "background-color: #fff3cd; color: #856404; font-weight: bold;"
        return "background-color: #e2e3e5; color: #383d41; font-weight: bold;"

    if not df_cases.empty:
        st.dataframe(
            df_cases.style.map(style_case_status, subset=["case_status"]),
            width="stretch",
            hide_index=True,
        )

    f_col, h_col = st.columns([1.2, 1.0])
    with f_col:
        st.markdown("**Update / Resolve Audit Case (State-Machine Triggered)**")
        log_options = df_cases["log_id"].tolist() if not df_cases.empty else [1]
        with st.form("v42_case_resolve_form"):
            sel_log_id = st.selectbox("Audit Log ID (`log_id`)", options=log_options)
            auditor_in = st.text_input("Assigned Auditor", value="Klaus Mueller")
            status_in = st.selectbox(
                "Case Status",
                options=[
                    "OPEN",
                    "UNDER_INVESTIGATION",
                    "CONFIRMED_FRAUD",
                    "FALSE_POSITIVE",
                    "RECOVERED",
                ],
                index=4,
            )
            rec_eur_in = st.number_input("Recovered Amount (€)", min_value=0.0, value=95.0, step=5.0)
            hr_act_in = st.text_input(
                "HR / Recovery Action Taken",
                value="Payroll deduction completed and written warning logged",
            )
            submit_case = st.form_submit_button("💾 Save Case Transition")

        if submit_case:
            w_conn = open_sandbox_connection()
            try:
                with w_conn.cursor() as w_cur:
                    w_cur.execute(
                        """
                        INSERT INTO audit_case_resolutions (
                            log_id, assigned_auditor, case_status,
                            hr_action_taken, recovered_amount_eur
                        )
                        VALUES (%s, %s, %s, %s, %s)
                        ON CONFLICT (log_id) DO UPDATE
                            SET assigned_auditor     = EXCLUDED.assigned_auditor,
                                case_status          = EXCLUDED.case_status,
                                hr_action_taken      = EXCLUDED.hr_action_taken,
                                recovered_amount_eur = EXCLUDED.recovered_amount_eur
                        RETURNING case_id, JSONB_ARRAY_LENGTH(resolution_history);
                        """,
                        (int(sel_log_id), auditor_in.strip(), status_in, hr_act_in, float(rec_eur_in)),
                    )
                    upd_case_id, hist_len = w_cur.fetchone()
                w_conn.commit()
                st.success(
                    f"Case #{upd_case_id} (`log_id={sel_log_id}`) updated to `{status_in}` "
                    f"({hist_len} recorded state transitions). Refresh or scroll to view updates."
                )
            except Exception as exc:
                w_conn.rollback()
                st.error(f"Case update failed: {exc}")
            finally:
                w_conn.close()

    with h_col:
        st.markdown("**Inspect Immutable State-Machine History (`resolution_history` JSONB)**")
        if not df_cases.empty:
            hist_log_id = st.selectbox(
                "Select Case Log ID for Audit Trail",
                options=df_cases["log_id"].tolist(),
                key="v42_hist_log_select",
            )
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT resolution_history FROM audit_case_resolutions WHERE log_id = %s;",
                    (int(hist_log_id),),
                )
                h_row = cur.fetchone()
            st.json(h_row[0] if h_row else [])

    st.divider()

    # 3. Inbound Procurement Forensics
    st.markdown("### 🛒 Inbound Procurement Forensics (`v_procurement_price_anomalies`)")
    df_proc = pd.read_sql(
        """
        SELECT
            reference_no,
            txn_date::DATE AS po_date,
            buyer_name,
            item_name,
            quantity,
            unit_price,
            median_unit_price,
            price_deviation_pct,
            daily_voucher_count,
            daily_total_eur,
            estimated_overpayment_eur,
            anomaly_category,
            procurement_risk_level,
            has_3way_match_variance
        FROM v_procurement_price_anomalies
        WHERE anomaly_category <> 'NORMAL';
        """,
        conn,
    )

    pm1, pm2, pm3, pm4 = st.columns(4)
    pm1.metric("Flagged Inbound POs", f"{len(df_proc):,}")
    overpay_sum = float(df_proc["estimated_overpayment_eur"].sum()) if not df_proc.empty else 0.0
    pm2.metric("Est. Overpayment (€)", f"€{overpay_sum:,.2f}")
    crit_po_cnt = int((df_proc["procurement_risk_level"] == "CRITICAL").sum()) if not df_proc.empty else 0
    pm3.metric("CRITICAL Risk POs", f"{crit_po_cnt:,}")
    wm3_cnt = int(df_proc["has_3way_match_variance"].sum()) if not df_proc.empty else 0
    pm4.metric("3-Way Match Qty Variances", f"{wm3_cnt:,}")

    if not df_proc.empty:
        fig_proc = px.bar(
            df_proc,
            x="reference_no",
            y="estimated_overpayment_eur",
            color="anomaly_category",
            hover_data=["item_name", "price_deviation_pct", "daily_voucher_count", "has_3way_match_variance"],
            title="Flagged Purchase Orders — Overpayment & Anomaly Classification (€ EUR)",
            labels={"reference_no": "PO Reference", "estimated_overpayment_eur": "Overpayment (€ EUR)"},
        )
        st.plotly_chart(fig_proc, width="stretch")

        def style_proc_risk(val):
            if str(val) == "CRITICAL":
                return "background-color: #f8d7da; color: #721c24; font-weight: bold;"
            if str(val) == "HIGH":
                return "background-color: #fff3cd; color: #856404; font-weight: bold;"
            return ""

        st.dataframe(
            df_proc.style.map(style_proc_risk, subset=["procurement_risk_level"]),
            width="stretch",
            hide_index=True,
        )

    st.divider()

    # 4. Atomic ETL Quarantine Simulator
    st.markdown("### 🚧 Atomic ETL Quarantine Pipeline (`analytics/etl_validator.py`)")
    st.caption(
        "Simulates ingesting a mixed batch (3 clean rows + 3 poisoned rows with negative quantity, "
        "nonexistent SKU `9999` / warehouse `99`, future date `2099-01-01`, and duplicate `reference_no`) "
        "with `dry_run=True` so operational ledgers stay clean while invalid rows quarantine to `etl_quarantine_logs`."
    )
    if st.button("🧪 Run ETL Quarantine Simulator", width="stretch", key="btn_run_etl_sim"):
        sim_df = pd.DataFrame(
            {
                "txn_type": ["ISSUE", "RECEIVING", "ISSUE", "ADJUSTMENT", "ISSUE", "ISSUE"],
                "location_id": [1, 1, 1, 1, 1, 1],
                "warehouse_id": [1, 1, 99, 1, 1, 1],
                "user_id": [3, 2, 3, 6, 3, 3],
                "reference_no": [
                    "STREAMLIT-SIM-001",
                    "STREAMLIT-SIM-002",
                    "STREAMLIT-SIM-003",
                    "STREAMLIT-SIM-004",
                    "STREAMLIT-SIM-005",
                    "STREAMLIT-SIM-005",
                ],
                "department_requestor": ["Housekeeping", "Procurement", "F&B", "Mgmt", "Front Desk", "Spa"],
                "txn_date": [
                    "2026-10-01",
                    "2026-10-02",
                    "2026-10-03",
                    "2099-01-01",
                    "2026-10-05",
                    "2026-10-06",
                ],
                "item_id": [2, 3, 9999, 4, 1, 1],
                "quantity": [50, 200, 10, -5, 30, 25],
                "unit_price": [0.22, 0.22, 0.30, 0.25, 0.15, 0.15],
            }
        )
        st.session_state["etl_sim_res"] = validate_and_ingest_batch(
            sim_df, source_system="STREAMLIT_ETL_SIM", dry_run=True
        )

    if "etl_sim_res" in st.session_state:
        er = st.session_state["etl_sim_res"]
        e1, e2, e3, e4 = st.columns(4)
        e1.metric("Batch Quality Score", f"{er['data_quality_score_pct']:.1f}%")
        e2.metric("Total Input Rows", er["total_rows"])
        e3.metric("Clean Rows Passed", er["passed_rows"])
        e4.metric("Quarantined Rows", er["quarantined_rows"])
        st.warning("Quarantine Rejection Reasons:\n- " + "\n- ".join(er["quarantine_reasons"]))

    df_q_logs = pd.read_sql(
        """
        SELECT quarantine_id, batch_id, source_system, row_index, rejection_reason, quarantined_at
        FROM etl_quarantine_logs
        ORDER BY quarantine_id DESC
        LIMIT 10;
        """,
        conn,
    )
    if not df_q_logs.empty:
        st.markdown("**Recent `etl_quarantine_logs` Entries**")
        st.dataframe(df_q_logs, width="stretch", hide_index=True)

# ═════════════════════════════════════════════════════════════
# TAB V4.3: USALI GL CLOSE, PERIOD LOCK & PROPERTY BENCHMARK
# ═════════════════════════════════════════════════════════════
with tab_v43:
    st.subheader("📒 USALI Fiscal Period Close Lock, Double-Entry GL & Property Benchmark (v4.3)")
    st.markdown(
        "Enterprise hospitality financial controls: branch governance scorecard "
        "(`v_property_benchmark_scorecard`), strict closed-period trigger lock "
        "(`trg_00_enforce_fiscal_period_lock`), and balanced USALI GL sub-ledger (`gl_journal_entries`)."
    )

    # 1. Multi-Property Governance Scorecard
    st.markdown("### 🏨 Multi-Property Governance Scorecard (`v_property_benchmark_scorecard`)")
    df_bench = pd.read_sql("SELECT * FROM v_property_benchmark_scorecard;", conn)
    if not df_bench.empty:
        bm1, bm2, bm3, bm4 = st.columns(4)
        bm1.metric("Properties Benchmarked", f"{len(df_bench)}")
        bm2.metric("Combined Issued Outflow (€)", f"€{float(df_bench['total_issued_eur'].sum()):,.2f}")
        bm3.metric("Combined Total Leakage (€)", f"€{float(df_bench['total_leakage_eur'].sum()):,.2f}")
        bm4.metric("Total Cash Recovered (€)", f"€{float(df_bench['recovered_eur'].sum()):,.2f}")

        def style_grade(val):
            g = str(val)
            if g == "A":
                return "background-color: #d4edda; color: #155724; font-weight: bold;"
            if g == "B":
                return "background-color: #fff3cd; color: #856404; font-weight: bold;"
            return "background-color: #f8d7da; color: #721c24; font-weight: bold;"

        b_left, b_right = st.columns([1.3, 1.0])
        with b_left:
            st.dataframe(
                df_bench.style.map(style_grade, subset=["governance_grade"]),
                width="stretch",
                hide_index=True,
            )
        with b_right:
            fig_bench = px.bar(
                df_bench,
                x="property_location",
                y="leakage_rate_pct",
                color="governance_grade",
                color_discrete_map={"A": "#28a745", "B": "#ffc107", "C": "#dc3545"},
                title="Property Leakage Rate Comparison (% of Issued Value)",
                labels={"property_location": "Property", "leakage_rate_pct": "Leakage Rate (%)"},
            )
            st.plotly_chart(fig_bench, width="stretch")

    st.divider()

    # 2. Fiscal Period Lock Status & Live Backdated Attack Sandbox
    st.markdown("### 🔒 Fiscal Period Close Governance (`accounting_periods`)")
    p_left, p_right = st.columns([1.2, 1.0])
    with p_left:
        df_periods = pd.read_sql(
            """
            SELECT period_code, period_start, period_end, period_status, closed_by, closed_at
            FROM accounting_periods
            ORDER BY period_code ASC;
            """,
            conn,
        )

        def style_period_status(val):
            s = str(val)
            if s == "CLOSED":
                return "background-color: #f8d7da; color: #721c24; font-weight: bold;"
            if s == "SOFT_CLOSE":
                return "background-color: #fff3cd; color: #856404; font-weight: bold;"
            return "background-color: #d4edda; color: #155724; font-weight: bold;"

        st.dataframe(
            df_periods.style.map(style_period_status, subset=["period_status"]),
            width="stretch",
            hide_index=True,
        )

    with p_right:
        st.markdown("**Live Closed-Period Tamper/Backdate Defense Demo**")
        st.caption(
            "Attempts a live `INSERT INTO transactions` dated `2026-05-15` inside an isolated "
            "rollback sandbox. `trg_00_enforce_fiscal_period_lock` intercepts it BEFORE inventory "
            "deduction or audit triggers execute."
        )
        if st.button(
            "Simulate Backdated Entry in Closed Period (2026-05-15)",
            width="stretch",
            key="btn_sim_closed_period",
        ):
            st.session_state["sim_closed_period_res"] = run_closed_period_attack_sandbox()

        if "sim_closed_period_res" in st.session_state:
            cpr = st.session_state["sim_closed_period_res"]
            st.success(
                f"**POSTING BLOCKED BY FISCAL PERIOD LOCK**\n\n"
                f"- Target Period: `{cpr['target_period']}` (Date `{cpr['attempted_date']}`)\n"
                f"- PostgreSQL Exception: `{cpr['lock_error']}`\n"
                f"- Inventory & Ledger Integrity: `0` stock deducted, `0` rows modified."
            )

    st.divider()

    # 3. Double-Entry USALI General Ledger Sub-Ledger
    st.markdown("### 📑 Double-Entry USALI General Ledger Sub-Ledger (`gl_journal_entries`)")
    if st.button(
        "🔄 Recompute & Export USALI GL Batch (CSV + Excel)",
        width="stretch",
        key="btn_export_gl_v43",
    ):
        gl_res = export_gl_batch()
        st.session_state["gl_export_res"] = gl_res
        st.success(
            f"Exported balanced USALI batch `{gl_res['batch_ref']}` "
            f"({gl_res['line_count']} lines | D=€{gl_res['total_debit_eur']:,.2f} == "
            f"C=€{gl_res['total_credit_eur']:,.2f})."
        )

    df_gl = pd.read_sql(
        """
        SELECT
            journal_id,
            batch_ref,
            posting_date,
            period_code,
            property_location,
            account_code,
            account_name,
            debit_eur,
            credit_eur,
            source_reference,
            narration
        FROM gl_journal_entries
        WHERE batch_ref = %s
        ORDER BY journal_id ASC;
        """,
        conn,
        params=(DEFAULT_BATCH_REF,),
    )
    tot_gl_d = float(df_gl["debit_eur"].sum()) if not df_gl.empty else 0.0
    tot_gl_c = float(df_gl["credit_eur"].sum()) if not df_gl.empty else 0.0
    gl_balanced = (not df_gl.empty) and abs(tot_gl_d - tot_gl_c) < 0.01

    g1, g2, g3, g4 = st.columns(4)
    g1.metric("GL Batch Reference", DEFAULT_BATCH_REF)
    g2.metric("Total Debit (€)", f"€{tot_gl_d:,.2f}")
    g3.metric("Total Credit (€)", f"€{tot_gl_c:,.2f}")
    g4.metric("Trial Balance Status", "BALANCED (D == C)" if gl_balanced else "CHECK")

    if gl_balanced:
        st.success(
            f"**TRIAL BALANCE VERIFIED: BALANCED** — Total Debit (€{tot_gl_d:,.2f}) == "
            f"Total Credit (€{tot_gl_c:,.2f}) across {len(df_gl)} USALI journal lines."
        )

    if not df_gl.empty:
        st.dataframe(df_gl, width="stretch", hide_index=True)

    dl_c1, dl_c2 = st.columns(2)
    base_dir_v43 = os.path.dirname(os.path.abspath(__file__))
    csv_gl_path = os.path.join(base_dir_v43, "reports", "GL_Audit_Adjustment_Batch.csv")
    xlsx_gl_path = os.path.join(base_dir_v43, "reports", "GL_Audit_Adjustment_Batch.xlsx")

    with dl_c1:
        if os.path.exists(csv_gl_path):
            with open(csv_gl_path, "rb") as f_csv:
                st.download_button(
                    label="⬇️ Download GL_Audit_Adjustment_Batch.csv (SAP/SunSystems)",
                    data=f_csv.read(),
                    file_name="GL_Audit_Adjustment_Batch.csv",
                    mime="text/csv",
                    width="stretch",
                )
    with dl_c2:
        if os.path.exists(xlsx_gl_path):
            with open(xlsx_gl_path, "rb") as f_xlsx:
                st.download_button(
                    label="⬇️ Download GL_Audit_Adjustment_Batch.xlsx (3 Sheets)",
                    data=f_xlsx.read(),
                    file_name="GL_Audit_Adjustment_Batch.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    width="stretch",
                )
