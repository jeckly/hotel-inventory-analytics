"""
api/main.py
===========
Production FastAPI Microservice for Hotel Inventory Audit, Cryptographic Ledger
Verification, Predictive Staff Risk Profiling, Benford Forensics, Procurement
Anomalies, Case Recovery & USALI Accounting Period Close / GL Workflows (v4.3).

Run locally:
  uvicorn api.main:app --reload --port 8000
"""

import os
import json
import logging
import re
import secrets
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import psycopg2
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Security, status
from fastapi.responses import JSONResponse
from fastapi.security.api_key import APIKeyHeader
from pydantic import BaseModel, Field, confloat, constr

from analytics.alert_dispatcher import build_morning_briefing
from analytics.executive_qa import answer_executive_question
from analytics.forensic_math import run_forensic_analysis
from analytics.gl_exporter import DEFAULT_BATCH_REF

API_KEY_NAME = "X-API-Key"
api_key_header = APIKeyHeader(name=API_KEY_NAME, auto_error=False)
REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
logger = logging.getLogger("hotel_inventory.api")

AssignedAuditor = constr(strip_whitespace=True, min_length=1, max_length=120)
CaseStatusText = constr(strip_whitespace=True, min_length=1, max_length=32)
HRActionText = constr(strip_whitespace=True, min_length=1, max_length=2000)
RecoveredAmount = confloat(ge=0.0, le=10_000_000.0, allow_inf_nan=False)


def get_expected_api_key() -> str:
    configured_key = os.getenv("AUDIT_API_KEY")
    if configured_key is None or not configured_key.strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AUDIT_API_KEY is not configured on the server.",
        )
    return configured_key


def verify_api_key(api_key: Optional[str] = Security(api_key_header)) -> str:
    """Validate X-API-Key header against configured AUDIT_API_KEY."""
    expected_key = get_expected_api_key()
    if not api_key or not secrets.compare_digest(api_key, expected_key):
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
    log_id: int = Field(gt=0)
    assigned_auditor: AssignedAuditor
    case_status: CaseStatusText
    hr_action_taken: Optional[HRActionText] = None
    recovered_amount_eur: RecoveredAmount = 0.0


class CaseResolveResponse(BaseModel):
    case_id: int
    log_id: int
    assigned_auditor: str
    case_status: str
    hr_action_taken: Optional[str]
    recovered_amount_eur: float
    resolution_history: List[Dict[str, Any]]
    updated_at: str


class PropertyBenchmarkRecord(BaseModel):
    property_location: str
    total_issued_eur: float
    outbound_leakage_eur: float
    inbound_overpayment_eur: float
    total_leakage_eur: float
    leakage_rate_pct: float
    critical_staff_count: int
    recovered_eur: float
    governance_grade: str


class PropertyBenchmarkResponse(BaseModel):
    property_count: int
    total_leakage_eur: float
    total_recovered_eur: float
    records: List[PropertyBenchmarkRecord]


class GLJournalEntryRecord(BaseModel):
    journal_id: int
    batch_ref: str
    posting_date: str
    period_code: str
    property_location: str
    account_code: str
    account_name: str
    debit_eur: float
    credit_eur: float
    source_reference: Optional[str]
    narration: Optional[str]


class GLJournalListResponse(BaseModel):
    batch_ref: str
    line_count: int
    total_debit_eur: float
    total_credit_eur: float
    is_balanced: bool
    entries: List[GLJournalEntryRecord]


class AccountingPeriodRecord(BaseModel):
    period_id: int
    period_code: str
    period_start: str
    period_end: str
    period_status: str
    closed_by: Optional[str]
    closed_at: Optional[str]


class AccountingPeriodsResponse(BaseModel):
    closed_count: int
    open_count: int
    total_count: int
    periods: List[AccountingPeriodRecord]


# ─────────────────────────────────────────────────────────────
#  FastAPI Application
# ─────────────────────────────────────────────────────────────
app = FastAPI(
    title="Hotel Inventory Audit & Forensic Analytics API",
    description=(
        "Enterprise v4.4 REST API exposing cryptographic audit-chain verification, "
        "predictive staff risk scoring, Benford forensics, GM briefings, Q&A, "
        "RBAC governance, procurement anomalies, case recovery, USALI GL journals, "
        "fiscal period close locks, and multi-property benchmarks."
    ),
    version="4.4.0",
)


@app.middleware("http")
async def request_context_middleware(request: Request, call_next):
    supplied_id = request.headers.get("X-Request-ID", "")
    request_id = (
        supplied_id if REQUEST_ID_PATTERN.fullmatch(supplied_id) else str(uuid.uuid4())
    )
    request.state.request_id = request_id
    started = time.perf_counter()
    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    try:
        response = await call_next(request)
        status_code = response.status_code
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response
    finally:
        logger.info(
            json.dumps(
                {
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": status_code,
                    "latency_ms": round((time.perf_counter() - started) * 1000, 3),
                    "request_id": request_id,
                },
                separators=(",", ":"),
            )
        )


@app.exception_handler(psycopg2.Error)
async def database_exception_handler(request: Request, _exc: psycopg2.Error):
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "error": "database_unavailable",
            "message": "Database service is temporarily unavailable.",
            "request_id": request_id,
        },
        headers={"X-Request-ID": request_id},
    )


@app.get("/health", response_model=HealthResponse, tags=["System"])
def health_check():
    """Public health check verifying PostgreSQL availability."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor() as cur:
            cur.execute("SELECT 1;")
            cur.fetchone()
        return HealthResponse(
            status="healthy",
            version="4.4.0",
            database="connected",
            timestamp=datetime.now(timezone.utc).isoformat(),
        )
    except psycopg2.Error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "status": "degraded",
                "database": "unavailable",
                "message": "Database service is temporarily unavailable.",
            },
        )
    finally:
        if conn is not None:
            conn.close()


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
        max_length=500,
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
    except psycopg2.Error:
        conn.rollback()
        raise
    except Exception:
        conn.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to upsert case resolution.",
        )
    finally:
        conn.close()


@app.get(
    "/api/v1/accounting/property-benchmark",
    response_model=PropertyBenchmarkResponse,
    tags=["USALI Accounting & Benchmark"],
)
def get_property_benchmark(_api_key: str = Depends(verify_api_key)):
    """Return multi-property leakage & governance scorecard from v_property_benchmark_scorecard."""
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    property_location,
                    total_issued_eur,
                    outbound_leakage_eur,
                    inbound_overpayment_eur,
                    total_leakage_eur,
                    leakage_rate_pct,
                    critical_staff_count,
                    recovered_eur,
                    governance_grade
                FROM v_property_benchmark_scorecard;
                """
            )
            rows = cur.fetchall()

        records = [
            PropertyBenchmarkRecord(
                property_location=str(r[0]),
                total_issued_eur=float(r[1] or 0.0),
                outbound_leakage_eur=float(r[2] or 0.0),
                inbound_overpayment_eur=float(r[3] or 0.0),
                total_leakage_eur=float(r[4] or 0.0),
                leakage_rate_pct=float(r[5] or 0.0),
                critical_staff_count=int(r[6] or 0),
                recovered_eur=float(r[7] or 0.0),
                governance_grade=str(r[8]),
            )
            for r in rows
        ]
        return PropertyBenchmarkResponse(
            property_count=len(records),
            total_leakage_eur=round(sum(rec.total_leakage_eur for rec in records), 2),
            total_recovered_eur=round(sum(rec.recovered_eur for rec in records), 2),
            records=records,
        )
    finally:
        conn.close()


@app.get(
    "/api/v1/accounting/gl-journals",
    response_model=GLJournalListResponse,
    tags=["USALI Accounting & Benchmark"],
)
def get_gl_journals(
    batch_ref: str = Query(
        default=DEFAULT_BATCH_REF,
        description="GL batch reference to inspect (default GL-AUDIT-2026-11).",
    ),
    _api_key: str = Depends(verify_api_key),
):
    """Return USALI double-entry GL journal lines with live Trial Balance verification."""
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    journal_id,
                    batch_ref,
                    posting_date::TEXT,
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
                (batch_ref,),
            )
            rows = cur.fetchall()

        entries = [
            GLJournalEntryRecord(
                journal_id=int(r[0]),
                batch_ref=str(r[1]),
                posting_date=str(r[2]),
                period_code=str(r[3]),
                property_location=str(r[4]),
                account_code=str(r[5]),
                account_name=str(r[6]),
                debit_eur=float(r[7] or 0.0),
                credit_eur=float(r[8] or 0.0),
                source_reference=str(r[9]) if r[9] is not None else None,
                narration=str(r[10]) if r[10] is not None else None,
            )
            for r in rows
        ]
        tot_d = round(sum(e.debit_eur for e in entries), 2)
        tot_c = round(sum(e.credit_eur for e in entries), 2)
        return GLJournalListResponse(
            batch_ref=batch_ref,
            line_count=len(entries),
            total_debit_eur=tot_d,
            total_credit_eur=tot_c,
            is_balanced=(len(entries) > 0 and abs(tot_d - tot_c) < 0.01),
            entries=entries,
        )
    finally:
        conn.close()


@app.get(
    "/api/v1/accounting/periods",
    response_model=AccountingPeriodsResponse,
    tags=["USALI Accounting & Benchmark"],
)
def get_accounting_periods(_api_key: str = Depends(verify_api_key)):
    """Return fiscal period lock status from accounting_periods."""
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    period_id,
                    period_code,
                    period_start::TEXT,
                    period_end::TEXT,
                    period_status,
                    closed_by,
                    closed_at
                FROM accounting_periods
                ORDER BY period_code ASC;
                """
            )
            rows = cur.fetchall()

        periods = [
            AccountingPeriodRecord(
                period_id=int(r[0]),
                period_code=str(r[1]),
                period_start=str(r[2]),
                period_end=str(r[3]),
                period_status=str(r[4]),
                closed_by=str(r[5]) if r[5] is not None else None,
                closed_at=r[6].isoformat() if r[6] is not None else None,
            )
            for r in rows
        ]
        closed_cnt = sum(1 for p in periods if p.period_status == "CLOSED")
        open_cnt = sum(1 for p in periods if p.period_status == "OPEN")
        return AccountingPeriodsResponse(
            closed_count=closed_cnt,
            open_count=open_cnt,
            total_count=len(periods),
            periods=periods,
        )
    finally:
        conn.close()
