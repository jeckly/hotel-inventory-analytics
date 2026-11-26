-- ═══════════════════════════════════════════════════════════════
--  07_risk_and_forecasting.sql
--  Operational Inventory Tracking — Version 3.0 Predictive Analytics
--
--  Defines:
--    1. View: v_department_staff_risk
--       - Aggregates audit_logs, transactions, users, and locations
--       - Computes PHANTOM_RETURN & HOARDING_ALERT counts, fiscal loss (€),
--         bounded Risk Score (0-100), and Risk Category
--         ('CRITICAL_WATCHLIST', 'HIGH_RISK', 'NORMAL')
--    2. View: v_clean_reorder_recommendation
--       - Excludes transactions flagged as HOARDING_ALERT to compute true
--         organic baseline demand (daily & monthly usage)
--       - Derives clean_safety_stock & clean_reorder_point using supplier lead time
--       - Classifies inventory into 'REORDER_NOW', 'HEALTHY', or 'OVERSTOCKED'
-- ═══════════════════════════════════════════════════════════════

DROP VIEW IF EXISTS v_department_staff_risk CASCADE;
DROP VIEW IF EXISTS v_clean_reorder_recommendation CASCADE;


-- ─────────────────────────────────────────────────────────────
--  1. View: v_department_staff_risk
-- ─────────────────────────────────────────────────────────────
CREATE OR REPLACE VIEW v_department_staff_risk AS
WITH audit_enriched AS (
    SELECT
        al.log_id,
        al.flag_type,
        al.discrepancy_amount,
        t.user_id,
        t.department_requestor,
        ROUND(al.discrepancy_amount * COALESCE(tl.unit_price, i.unit_cost, 0), 2) AS financial_loss_eur
    FROM audit_logs al
    INNER JOIN transactions t ON al.transaction_id = t.txn_id
    LEFT JOIN transaction_lines tl ON al.transaction_id = tl.txn_id AND al.item_id = tl.item_id
    LEFT JOIN items i ON al.item_id = i.item_id
),
staff_aggregated AS (
    SELECT
        u.user_id,
        u.full_name AS staff_name,
        u.role AS staff_role,
        COALESCE(l.location_name, 'Corporate / Unassigned') AS property_location,
        COALESCE(
            STRING_AGG(DISTINCT ae.department_requestor, ', ' ORDER BY ae.department_requestor)
                FILTER (WHERE ae.department_requestor IS NOT NULL),
            INITCAP(REPLACE(u.role, '_', ' '))
        ) AS departments_involved,
        COUNT(CASE WHEN ae.flag_type = 'PHANTOM_RETURN' THEN 1 END)::INT AS phantom_return_incidents,
        COUNT(CASE WHEN ae.flag_type = 'HOARDING_ALERT' THEN 1 END)::INT AS hoarding_alert_incidents,
        COUNT(ae.log_id)::INT AS total_anomaly_incidents,
        COALESCE(SUM(ae.discrepancy_amount), 0)::NUMERIC(12,2) AS total_discrepancy_units,
        COALESCE(SUM(ae.financial_loss_eur), 0)::NUMERIC(12,2) AS total_financial_loss_eur
    FROM users u
    LEFT JOIN locations l ON u.location_id = l.location_id
    LEFT JOIN audit_enriched ae ON u.user_id = ae.user_id
    GROUP BY u.user_id, u.full_name, u.role, l.location_name
),
scored AS (
    SELECT
        sa.*,
        -- Risk Score (0-100):
        --   Up to 45 pts from PHANTOM_RETURN (critical shrinkage weight)
        --   Up to 35 pts from HOARDING_ALERT frequency
        --   Up to 35 pts from total financial exposure (€), capped at 100 total
        ROUND(
            LEAST(
                100.0,
                LEAST(45.0, sa.phantom_return_incidents * 3.2)
                + LEAST(35.0, sa.hoarding_alert_incidents * 0.25)
                + LEAST(35.0, sa.total_financial_loss_eur / 300.0)
            )::NUMERIC,
            1
        ) AS risk_score
    FROM staff_aggregated sa
)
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
    CASE
        WHEN risk_score >= 70.0 THEN 'CRITICAL_WATCHLIST'
        WHEN risk_score >= 30.0 THEN 'HIGH_RISK'
        ELSE 'NORMAL'
    END AS risk_category
FROM scored
ORDER BY risk_score DESC, total_financial_loss_eur DESC, user_id ASC;


-- ─────────────────────────────────────────────────────────────
--  2. View: v_clean_reorder_recommendation
-- ─────────────────────────────────────────────────────────────
CREATE OR REPLACE VIEW v_clean_reorder_recommendation AS
WITH hoarding_txns AS (
    SELECT DISTINCT transaction_id
    FROM audit_logs
    WHERE flag_type = 'HOARDING_ALERT'
      AND transaction_id IS NOT NULL
),
date_horizon AS (
    SELECT
        GREATEST((MAX(txn_date)::DATE - MIN(txn_date)::DATE) + 1, 1) AS active_days,
        GREATEST(ROUND(((MAX(txn_date)::DATE - MIN(txn_date)::DATE) + 1) / 30.0, 2), 1.0) AS active_months
    FROM transactions
),
demand_metrics AS (
    SELECT
        tl.item_id,
        SUM(tl.quantity)::INT AS raw_total_consumed_qty,
        SUM(CASE WHEN ht.transaction_id IS NULL THEN tl.quantity ELSE 0 END)::INT AS clean_total_consumed_qty
    FROM transactions t
    INNER JOIN transaction_lines tl ON t.txn_id = tl.txn_id
    LEFT JOIN hoarding_txns ht ON t.txn_id = ht.transaction_id
    WHERE t.txn_type IN ('ISSUE', 'MINIBAR_SALE')
    GROUP BY tl.item_id
),
stock_totals AS (
    SELECT
        item_id,
        COALESCE(SUM(qty_on_hand), 0)::INT AS current_qty_on_hand
    FROM inventory_stock
    GROUP BY item_id
),
supplier_lead_times AS (
    SELECT
        isup.item_id,
        COALESCE(
            MAX(CASE WHEN isup.is_preferred THEN s.lead_time_days END),
            ROUND(AVG(s.lead_time_days)),
            7
        )::INT AS lead_time_days
    FROM item_suppliers isup
    INNER JOIN suppliers s ON isup.supplier_id = s.supplier_id
    WHERE s.is_active = TRUE
    GROUP BY isup.item_id
),
base_calc AS (
    SELECT
        i.item_id,
        i.item_code,
        i.item_name,
        ic.category_name,
        i.usage_uom,
        COALESCE(i.unit_cost, 0.00) AS unit_cost_eur,
        COALESCE(slt.lead_time_days, 7) AS lead_time_days,
        COALESCE(dm.raw_total_consumed_qty, 0) AS raw_total_consumed_qty,
        COALESCE(dm.clean_total_consumed_qty, 0) AS clean_total_consumed_qty,
        ROUND(COALESCE(dm.clean_total_consumed_qty, 0)::NUMERIC / dh.active_days, 2) AS clean_avg_daily_usage,
        ROUND(COALESCE(dm.clean_total_consumed_qty, 0)::NUMERIC / dh.active_months, 2) AS clean_avg_monthly_usage,
        COALESCE(i.reorder_point, 0) AS legacy_reorder_point,
        -- Clean Safety Stock = 14 days of true non-hoarding demand
        CEIL((COALESCE(dm.clean_total_consumed_qty, 0)::NUMERIC / dh.active_days) * 14)::INT AS clean_safety_stock,
        -- Clean Reorder Point = Lead-time demand + 14-day clean safety stock
        CEIL((COALESCE(dm.clean_total_consumed_qty, 0)::NUMERIC / dh.active_days) * (COALESCE(slt.lead_time_days, 7) + 14))::INT AS clean_reorder_point,
        COALESCE(st.current_qty_on_hand, 0) AS current_qty_on_hand
    FROM items i
    INNER JOIN item_categories ic ON i.category_id = ic.category_id
    CROSS JOIN date_horizon dh
    LEFT JOIN demand_metrics dm ON i.item_id = dm.item_id
    LEFT JOIN stock_totals st ON i.item_id = st.item_id
    LEFT JOIN supplier_lead_times slt ON i.item_id = slt.item_id
    WHERE i.is_active = TRUE
)
SELECT
    item_id,
    item_code,
    item_name,
    category_name,
    usage_uom,
    unit_cost_eur,
    lead_time_days,
    raw_total_consumed_qty,
    clean_total_consumed_qty,
    clean_avg_daily_usage,
    clean_avg_monthly_usage,
    legacy_reorder_point,
    clean_safety_stock,
    clean_reorder_point,
    current_qty_on_hand,
    ROUND(current_qty_on_hand / NULLIF(clean_avg_daily_usage, 0), 1) AS estimated_days_of_supply,
    CASE
        WHEN current_qty_on_hand <= clean_reorder_point THEN 'REORDER_NOW'
        WHEN current_qty_on_hand > CEIL(clean_avg_monthly_usage * 5.0) THEN 'OVERSTOCKED'
        ELSE 'HEALTHY'
    END AS stock_status,
    CASE
        WHEN current_qty_on_hand <= clean_reorder_point
            THEN GREATEST(0, (clean_reorder_point + CEIL(clean_avg_monthly_usage)::INT) - current_qty_on_hand)
        ELSE 0
    END AS suggested_order_qty
FROM base_calc
ORDER BY
    CASE
        WHEN current_qty_on_hand <= clean_reorder_point THEN 1
        WHEN current_qty_on_hand > CEIL(clean_avg_monthly_usage * 5.0) THEN 2
        ELSE 3
    END,
    estimated_days_of_supply ASC NULLS FIRST,
    item_id ASC;


-- ─────────────────────────────────────────────────────────────
--  Verification Queries
-- ─────────────────────────────────────────────────────────────
-- SELECT * FROM v_department_staff_risk LIMIT 5;
-- SELECT * FROM v_clean_reorder_recommendation LIMIT 5;
