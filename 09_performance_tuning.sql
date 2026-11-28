-- ═══════════════════════════════════════════════════════════════
--  09_performance_tuning.sql
--  Operational Inventory Tracking — Version 4.0 Performance Tuning
--
--  Purpose:
--    1. Strategic Covering & Composite Indexes (Index-Only Scan friendly)
--       on `transactions`, `transaction_lines`, and `audit_logs`.
--    2. Materialized View `mv_executive_kpi_cache` for sub-millisecond
--       Executive BI dashboard & API KPI reads.
--    3. Concurrent refresh helper function `fn_refresh_executive_kpi_cache()`.
-- ═══════════════════════════════════════════════════════════════

-- ─────────────────────────────────────────────────────────────
--  1. Strategic Composite & Covering Indexes
-- ─────────────────────────────────────────────────────────────

-- Covering index for ISSUE/period analytics & hoarding breakdown
CREATE INDEX IF NOT EXISTS idx_txn_type_date_dept_cov
    ON transactions (txn_type, txn_date, department_requestor)
    INCLUDE (warehouse_id, user_id, location_id);

-- Partial index targeting high-volume ISSUE surveillance scans
CREATE INDEX IF NOT EXISTS idx_txn_issue_partial_cov
    ON transactions (txn_date, department_requestor)
    INCLUDE (user_id, reference_no)
    WHERE txn_type = 'ISSUE';

-- Composite covering indexes for transaction_lines joins & item aggregation
CREATE INDEX IF NOT EXISTS idx_txnlines_txn_item_cov
    ON transaction_lines (txn_id, item_id)
    INCLUDE (quantity, unit_price);

CREATE INDEX IF NOT EXISTS idx_txnlines_item_txn_cov
    ON transaction_lines (item_id, txn_id)
    INCLUDE (quantity, unit_price);

-- Composite covering index for audit_logs executive summary & risk joins
CREATE INDEX IF NOT EXISTS idx_audit_flag_sev_item_cov
    ON audit_logs (flag_type, severity_level, transaction_id, item_id)
    INCLUDE (discrepancy_amount, log_timestamp);


-- ─────────────────────────────────────────────────────────────
--  2. Materialized View: Executive Audit KPI Cache
-- ─────────────────────────────────────────────────────────────
DROP MATERIALIZED VIEW IF EXISTS mv_executive_kpi_cache CASCADE;

CREATE MATERIALIZED VIEW mv_executive_kpi_cache AS
SELECT
    al.flag_type,
    al.severity_level,
    COUNT(*)::INT AS total_incidents,
    COALESCE(SUM(al.discrepancy_amount), 0)::NUMERIC(14,2) AS total_discrepancy_units,
    ROUND(COALESCE(SUM(al.discrepancy_amount * COALESCE(tl.unit_price, i.unit_cost, 0)), 0), 2)::NUMERIC(14,2)
        AS estimated_financial_impact_eur,
    MIN(al.log_timestamp)::DATE AS first_incident_date,
    MAX(al.log_timestamp)::DATE AS latest_incident_date,
    CURRENT_TIMESTAMP AS cache_refreshed_at
FROM audit_logs al
LEFT JOIN transaction_lines tl
       ON al.transaction_id = tl.txn_id
      AND al.item_id = tl.item_id
LEFT JOIN items i
       ON al.item_id = i.item_id
GROUP BY al.flag_type, al.severity_level
ORDER BY total_incidents DESC;

-- Unique index required to support REFRESH MATERIALIZED VIEW CONCURRENTLY
CREATE UNIQUE INDEX idx_mv_exec_kpi_unique
    ON mv_executive_kpi_cache (flag_type, severity_level);


-- ─────────────────────────────────────────────────────────────
--  3. Safe Concurrent Cache Refresh Function
-- ─────────────────────────────────────────────────────────────
CREATE OR REPLACE FUNCTION fn_refresh_executive_kpi_cache()
RETURNS TIMESTAMP AS $$
BEGIN
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_executive_kpi_cache;
    RETURN CURRENT_TIMESTAMP;
END;
$$ LANGUAGE plpgsql;
