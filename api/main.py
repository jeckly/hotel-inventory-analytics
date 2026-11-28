"""
api/main.py
===========
Production FastAPI Microservice for Hotel Inventory Audit, Cryptographic Ledger
Verification, Predictive Staff Risk Profiling, Benford Forensics, Procurement
Anomalies & Case Recovery Workflows (v4.2).

Run locally:
  uvicorn api.main:app --reload --port 8000
"""

import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import psycopg2
from fastapi import Depends, FastAPI, HTTPException, Query, Security, status
from fastapi.security.api_key import APIKeyHeader
from pydantic import BaseModel

from analytics.alert_dispatcher import build_morning_briefing
from analytics.executive_qa import answer_executive_question
from analytics.forensic_math import run_forensic_analysis

API_KEY_NAME = "X-API-Key"
api_key_header = APIKeyHeader(name=API_KEY_NAME, auto_error=False)


def get_expected_api_key() -> str:
    return os.getenv("AUDIT_API_KEY", "hotel-audit-dev-key-2026")


def verify_api_key(api_key: Optional[str] = Security(api_key_header)) -> str:
    """Validate X-API-Key header against configured AUDIT_API_KEY."""
    if not api_key or api_key != get_expected_api_key():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-API-Key header.",
        )
    return api_key


def get_db_connection():
    """Open short-lived PostgreSQL connection using env vars or local defaults."""
    return psycopg2.connect(
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        dbname=os.getenv("PGDATABASE", "inventory_db"),
        user=os.getenv("PGUSER", "postgres"),
        password=os.getenv("PGPASSWORD", "postgres"),
    )


# ─────────────────────────────────────────────────────────────
#  Pydantic Response Schemas
# ─────────────────────────────────────────────────────────────
class HealthResponse(BaseModel):
    status: str
    version: str
    database: str
    timestamp: str


class ChainVerificationResponse(BaseModel):
    is_valid: bool
    total_checked: int
    broken_at_log_id: Optional[int]
    verification_message: str
    checked_at: str


class StaffRiskRecord(BaseModel):
    user_id: int
    staff_name: str
    staff_role: str
    property_location: str
    departments_involved: str
    phantom_return_incidents: int
    hoarding_alert_incidents: int
    total_anomaly_incidents: int
    total_discrepancy_units: float
    total_financial_loss_eur: float
    risk_score: float
    risk_category: str


class StaffRiskListResponse(BaseModel):
    count: int
    category_filter: Optional[str]
    records: List[StaffRiskRecord]


class BenfordDigitStat(BaseModel):
    digit: int
    observed_count: int
    expected_count: float
    observed_pct: float
    expected_pct: float
    deviation_pct_pts: float
    chi_square_component: float


class BenfordDistributionModel(BaseModel):
    sample_size: int
    chi_square: float
    chi_square_critical_95: float
    benford_mad: float
    nigrini_band: str
    conformity_status: str
    digits: List[BenfordDigitStat]


class BenfordForensicsResponse(BaseModel):
    generated_at: str
    total_lines_analyzed: int
    monetary_eur_analysis: BenfordDistributionModel
    quantity_analysis: BenfordDistributionModel


class MorningBriefingResponse(BaseModel):
    generated_at: str
    ledger_status: Dict[str, Any]
    metrics: Dict[str, Any]
    urgent_reorders: List[Dict[str, Any]]
    critical_watchlist: List[Dict[str, Any]]
    email_gm_digest: Dict[str, str]
    slack_finance_digest: Dict[str, str]
    persisted_alert_ids: List[int]
    recent_outbox: List[Dict[str, Any]]


class ExecutiveQAResponse(BaseModel):
    question: str
    intent: str
    answer: str
    evidence_table: List[Dict[str, Any]]


class RBACRuleStatus(BaseModel):
    role_name: str
    object_name: str
    object_type: str
    can_select: bool
    can_insert: bool
    can_update: bool
    can_delete: bool
    can_truncate: bool
    active_trigger_count: int
    active_protection_triggers: str
    sod_compliance_status: str


class RBACGovernanceResponse(BaseModel):
    total_checks: int
    compliant_checks: int
    overall_compliant: bool
    records: List[RBACRuleStatus]


class ProcurementAnomalyRecord(BaseModel):
    line_id: int
    txn_id: int
    reference_no: str
    txn_date: str
    buyer_name: str
    item_id: int
    item_name: str
    quantity: int
    unit_price: float
    median_unit_price: float
    price_deviation_pct: float
    daily_voucher_count: int
    daily_total_eur: float
    estimated_overpayment_eur: float
    anomaly_category: str
    procurement_risk_level: str
    has_3way_match_variance: bool


class ProcurementAnomaliesResponse(BaseModel):
    count: int
    total_estimated_overpayment_eur: float
    records: List[ProcurementAnomalyRecord]


class CaseSummaryItem(BaseModel):
    case_status: str
    total_cases: int
    total_exposure_eur: float
    total_recovered_eur: float
    recovery_rate_pct: float


class CaseSummaryResponse(BaseModel):
    total_cases: int
    total_exposure_eur: float
    total_recovered_eur: float
    overall_recovery_rate_pct: float
    breakdown: List[CaseSummaryItem]


class CaseResolveRequest(BaseModel):
    log_id: int
    assigned_auditor: str
    case_status: str
    hr_action_taken: Optional[str] = None
    recovered_amount_eur: float = 0.0


class CaseResolveResponse(BaseModel):
    case_id: int
    log_id: int
    assigned_auditor: str
    case_status: str
    hr_action_taken: Optional[str]
    recovered_amount_eur: float
    resolution_history: List[Dict[str, Any]]
    updated_at: str


# ─────────────────────────────────────────────────────────────
#  FastAPI Application
# ─────────────────────────────────────────────────────────────
app = FastAPI(
    title="Hotel Inventory Audit & Forensic Analytics API",
    description=(
        "Enterprise v4.2 REST API exposing cryptographic audit-chain verification, "
        "predictive staff risk scoring, Benford forensics, GM briefings, Q&A, "
        "RBAC governance, procurement anomalies, and case recovery state management."
    ),
    version="4.2.0",
)


@app.get("/health", response_model=HealthResponse, tags=["System"])
def health_check():
    """Public health check verifying PostgreSQL availability."""
    try:
        conn = get_db_connection()
        with conn.cursor() as cur:
            cur.execute("SELECT 1;")
            cur.fetchone()
        conn.close()
        return HealthResponse(
            status="healthy",
            version="4.2.0",
            database="connected",
            timestamp=datetime.now(timezone.utc).isoformat(),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database connection failed: {exc}",
        ) from exc


@app.get(
    "/api/v1/audit/verify-chain",
    response_model=ChainVerificationResponse,
    tags=["Cryptographic Ledger"],
)
def verify_audit_chain(_api_key: str = Depends(verify_api_key)):
    """Execute SHA-256 hash chain verification on audit_logs via fn_verify_audit_chain()."""
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT is_valid, total_checked, broken_at_log_id, verification_message "
                "FROM fn_verify_audit_chain();"
            )
            row = cur.fetchone()
        if not row:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Verification function returned no result.",
            )
        return ChainVerificationResponse(
            is_valid=bool(row[0]),
            total_checked=int(row[1]),
            broken_at_log_id=int(row[2]) if row[2] is not None else None,
            verification_message=str(row[3]),
            checked_at=datetime.now(timezone.utc).isoformat(),
        )
    finally:
        conn.close()


@app.get(
    "/api/v1/risk/staff",
    response_model=StaffRiskListResponse,
    tags=["Risk Analytics"],
)
def get_staff_risk(
    category: Optional[str] = Query(
        default=None,
        description="Optional filter: CRITICAL_WATCHLIST, HIGH_RISK, or NORMAL",
    ),
    _api_key: str = Depends(verify_api_key),
):
    """Fetch staff & department risk scores from v_department_staff_risk."""
    allowed_categories = {"CRITICAL_WATCHLIST", "HIGH_RISK", "NORMAL"}
    if category is not None and category not in allowed_categories:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid category '{category}'. Allowed: {sorted(allowed_categories)}",
        )

    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            base_sql = """
                SELECT
                    user_id,
                    staff_name,
                    staff_role,
                    property_location,
                    departments_involved,
                    phantom_return_incidents,
                    hoarding_alert_incidents,
                    total_anomaly_incidents,
                    total_discrepancy_units,
                    total_financial_loss_eur,
                    risk_score,
                    risk_category
                FROM v_department_staff_risk
            """
            if category:
                cur.execute(
                    base_sql + " WHERE risk_category = %s ORDER BY risk_score DESC, total_financial_loss_eur DESC;",
                    (category,),
                )
            else:
                cur.execute(
                    base_sql + " ORDER BY risk_score DESC, total_financial_loss_eur DESC;"
                )
            rows = cur.fetchall()

        records = [
            StaffRiskRecord(
                user_id=int(r[0]),
                staff_name=str(r[1]),
                staff_role=str(r[2]),
                property_location=str(r[3]),
                departments_involved=str(r[4]),
                phantom_return_incidents=int(r[5]),
                hoarding_alert_incidents=int(r[6]),
                total_anomaly_incidents=int(r[7]),
                total_discrepancy_units=float(r[8]),
                total_financial_loss_eur=float(r[9]),
                risk_score=float(r[10]),
                risk_category=str(r[11]),
            )
            for r in rows
        ]
        return StaffRiskListResponse(
            count=len(records),
            category_filter=category,
            records=records,
        )
    finally:
        conn.close()


@app.get(
    "/api/v1/forensics/benford",
    response_model=BenfordForensicsResponse,
    tags=["Statistical Forensics"],
)
def get_benford_forensics(_api_key: str = Depends(verify_api_key)):
    """Run live Benford's Law & Chi-Square forensic diagnostics on operational transactions."""
    summary = run_forensic_analysis(output_json_path=None)
    return BenfordForensicsResponse(
        generated_at=summary["generated_at"],
        total_lines_analyzed=summary["total_lines_analyzed"],
        monetary_eur_analysis=BenfordDistributionModel(
            **summary["benford_analysis_monetary_eur"]
        ),
        quantity_analysis=BenfordDistributionModel(
            **summary["benford_analysis_quantities"]
        ),
    )


@app.get(
    "/api/v1/alerts/morning-briefing",
    response_model=MorningBriefingResponse,
    tags=["Executive Briefing"],
)
def get_morning_briefing(
    persist: bool = Query(
        default=False,
        description="Set true to also queue generated GM/Slack digest into alert_outbox.",
    ),
    _api_key: str = Depends(verify_api_key),
):
    """Return live Daily Morning GM & Finance Controller Briefing."""
    payload = build_morning_briefing(persist=persist)
    return MorningBriefingResponse(**payload)


@app.get(
    "/api/v1/executive/ask",
    response_model=ExecutiveQAResponse,
    tags=["Executive Q&A"],
)
def ask_executive_assistant(
    q: str = Query(
        ...,
        min_length=2,
        description="Plain-English question for the audit ledger (e.g. 'How much money is leaking?')",
    ),
    _api_key: str = Depends(verify_api_key),
):
    """Translate a plain-English executive question into live SQL results."""
    result = answer_executive_question(q)
    return ExecutiveQAResponse(**result)


@app.get(
    "/api/v1/governance/rbac",
    response_model=RBACGovernanceResponse,
    tags=["Security & Governance"],
)
def get_rbac_governance_status(_api_key: str = Depends(verify_api_key)):
    """Return PostgreSQL Segregation of Duties compliance matrix from v_security_governance_status."""
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    role_name,
                    object_name,
                    object_type,
                    can_select,
                    can_insert,
                    can_update,
                    can_delete,
                    can_truncate,
                    active_trigger_count,
                    active_protection_triggers,
                    sod_compliance_status
                FROM v_security_governance_status;
                """
            )
            rows = cur.fetchall()

        records = [
            RBACRuleStatus(
                role_name=str(r[0]),
                object_name=str(r[1]),
                object_type=str(r[2]),
                can_select=bool(r[3]),
                can_insert=bool(r[4]),
                can_update=bool(r[5]),
                can_delete=bool(r[6]),
                can_truncate=bool(r[7]),
                active_trigger_count=int(r[8]),
                active_protection_triggers=str(r[9]),
                sod_compliance_status=str(r[10]),
            )
            for r in rows
        ]
        compliant = sum(1 for rec in records if rec.sod_compliance_status.startswith("COMPLIANT"))
        return RBACGovernanceResponse(
            total_checks=len(records),
            compliant_checks=compliant,
            overall_compliant=(len(records) > 0 and compliant == len(records)),
            records=records,
        )
    finally:
        conn.close()


@app.get(
    "/api/v1/procurement/anomalies",
    response_model=ProcurementAnomaliesResponse,
    tags=["Procurement Forensics"],
)
def get_procurement_anomalies(
    risk_level: Optional[str] = Query(
        default=None,
        description="Optional filter: CRITICAL or HIGH",
    ),
    _api_key: str = Depends(verify_api_key),
):
    """Return flagged inbound procurement anomalies (price creep & split-PO structuring)."""
    allowed_levels = {"CRITICAL", "HIGH"}
    if risk_level is not None and risk_level not in allowed_levels:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid risk_level '{risk_level}'. Allowed: {sorted(allowed_levels)}",
        )

    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            base_sql = """
                SELECT
                    line_id,
                    txn_id,
                    reference_no,
                    txn_date::TEXT,
                    buyer_name,
                    item_id,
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
                WHERE anomaly_category <> 'NORMAL'
            """
            if risk_level:
                cur.execute(
                    base_sql + " AND procurement_risk_level = %s "
                    "ORDER BY estimated_overpayment_eur DESC NULLS LAST;",
                    (risk_level,),
                )
            else:
                cur.execute(
                    base_sql + " ORDER BY estimated_overpayment_eur DESC NULLS LAST;"
                )
            rows = cur.fetchall()

        records = [
            ProcurementAnomalyRecord(
                line_id=int(r[0]),
                txn_id=int(r[1]),
                reference_no=str(r[2]),
                txn_date=str(r[3]),
                buyer_name=str(r[4]),
                item_id=int(r[5]),
                item_name=str(r[6]),
                quantity=int(r[7]),
                unit_price=float(r[8]),
                median_unit_price=float(r[9]),
                price_deviation_pct=float(r[10]),
                daily_voucher_count=int(r[11]),
                daily_total_eur=float(r[12]),
                estimated_overpayment_eur=float(r[13] or 0.0),
                anomaly_category=str(r[14]),
                procurement_risk_level=str(r[15]),
                has_3way_match_variance=bool(r[16]),
            )
            for r in rows
        ]
        total_overpay = round(sum(rec.estimated_overpayment_eur for rec in records), 2)
        return ProcurementAnomaliesResponse(
            count=len(records),
            total_estimated_overpayment_eur=total_overpay,
            records=records,
        )
    finally:
        conn.close()


@app.get(
    "/api/v1/cases/summary",
    response_model=CaseSummaryResponse,
    tags=["Case Recovery"],
)
def get_cases_summary(_api_key: str = Depends(verify_api_key)):
    """Return cash recovery and case status breakdown from v_case_resolution_summary."""
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    case_status,
                    total_cases,
                    total_exposure_eur,
                    total_recovered_eur,
                    recovery_rate_pct
                FROM v_case_resolution_summary;
                """
            )
            rows = cur.fetchall()

        breakdown = [
            CaseSummaryItem(
                case_status=str(r[0]),
                total_cases=int(r[1]),
                total_exposure_eur=float(r[2] or 0.0),
                total_recovered_eur=float(r[3] or 0.0),
                recovery_rate_pct=float(r[4] or 0.0),
            )
            for r in rows
        ]
        tot_cases = sum(item.total_cases for item in breakdown)
        tot_exp = round(sum(item.total_exposure_eur for item in breakdown), 2)
        tot_rec = round(sum(item.total_recovered_eur for item in breakdown), 2)
        overall_rate = round((tot_rec / tot_exp) * 100.0, 2) if tot_exp > 0 else 0.0
        return CaseSummaryResponse(
            total_cases=tot_cases,
            total_exposure_eur=tot_exp,
            total_recovered_eur=tot_rec,
            overall_recovery_rate_pct=overall_rate,
            breakdown=breakdown,
        )
    finally:
        conn.close()


@app.post(
    "/api/v1/cases/resolve",
    response_model=CaseResolveResponse,
    tags=["Case Recovery"],
)
def resolve_audit_case(
    payload: CaseResolveRequest,
    _api_key: str = Depends(verify_api_key),
):
    """Upsert an audit case resolution and record immutable state-machine transition."""
    allowed_statuses = {
        "OPEN",
        "UNDER_INVESTIGATION",
        "CONFIRMED_FRAUD",
        "FALSE_POSITIVE",
        "RECOVERED",
    }
    if payload.case_status not in allowed_statuses:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid case_status '{payload.case_status}'. Allowed: {sorted(allowed_statuses)}",
        )
    if not payload.assigned_auditor.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="assigned_auditor must not be empty.",
        )
    if payload.recovered_amount_eur < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="recovered_amount_eur must be >= 0.",
        )

    conn = get_db_connection()
    conn.autocommit = False
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM audit_logs WHERE log_id = %s;",
                (payload.log_id,),
            )
            if cur.fetchone() is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"audit_logs.log_id={payload.log_id} not found.",
                )

            cur.execute(
                """
                INSERT INTO audit_case_resolutions (
                    log_id,
                    assigned_auditor,
                    case_status,
                    hr_action_taken,
                    recovered_amount_eur
                )
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (log_id) DO UPDATE
                    SET assigned_auditor     = EXCLUDED.assigned_auditor,
                        case_status          = EXCLUDED.case_status,
                        hr_action_taken      = EXCLUDED.hr_action_taken,
                        recovered_amount_eur = EXCLUDED.recovered_amount_eur
                RETURNING
                    case_id,
                    log_id,
                    assigned_auditor,
                    case_status,
                    hr_action_taken,
                    recovered_amount_eur,
                    resolution_history,
                    updated_at;
                """,
                (
                    payload.log_id,
                    payload.assigned_auditor.strip(),
                    payload.case_status,
                    payload.hr_action_taken,
                    round(float(payload.recovered_amount_eur), 2),
                ),
            )
            r = cur.fetchone()
        conn.commit()
        return CaseResolveResponse(
            case_id=int(r[0]),
            log_id=int(r[1]),
            assigned_auditor=str(r[2]),
            case_status=str(r[3]),
            hr_action_taken=str(r[4]) if r[4] is not None else None,
            recovered_amount_eur=float(r[5] or 0.0),
            resolution_history=list(r[6]) if r[6] else [],
            updated_at=r[7].isoformat(),
        )
    except HTTPException:
        conn.rollback()
        raise
    except Exception as exc:
        conn.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to upsert case resolution: {exc}",
        ) from exc
    finally:
        conn.close()
