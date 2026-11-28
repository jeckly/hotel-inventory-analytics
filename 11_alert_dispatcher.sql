-- ═══════════════════════════════════════════════════════════════
--  11_alert_dispatcher.sql
--  Operational Inventory Tracking — Version 4.1 Alert Outbox & GM Digest
--
--  Purpose:
--    Provides an auditable asynchronous outbox queue (`alert_outbox`) for
--    proactive executive notifications (Email GM Digest, Slack Finance Alerts,
--    Procurement Reorder Escalations) derived from live PostgreSQL state.
-- ═══════════════════════════════════════════════════════════════

DROP TABLE IF EXISTS alert_outbox CASCADE;

CREATE TABLE alert_outbox (
    alert_id        SERIAL       PRIMARY KEY,
    created_at      TIMESTAMPTZ  DEFAULT NOW(),
    channel         VARCHAR(30)  NOT NULL,
    severity        VARCHAR(20)  NOT NULL
                                 CHECK (severity IN ('INFO', 'MEDIUM', 'HIGH', 'CRITICAL')),
    subject         TEXT         NOT NULL,
    message_body    TEXT         NOT NULL,
    payload_json    JSONB        NOT NULL DEFAULT '{}'::jsonb,
    delivery_status VARCHAR(20)  NOT NULL DEFAULT 'QUEUED'
                                 CHECK (delivery_status IN ('QUEUED', 'DISPATCHED', 'FAILED'))
);

CREATE INDEX idx_alert_outbox_created  ON alert_outbox (created_at DESC);
CREATE INDEX idx_alert_outbox_status   ON alert_outbox (delivery_status);
CREATE INDEX idx_alert_outbox_severity ON alert_outbox (severity);

-- Seed initial operational alert history directly from live database findings
INSERT INTO alert_outbox (channel, severity, subject, message_body, payload_json, delivery_status)
SELECT
    'SLACK_FINANCE',
    'CRITICAL',
    FORMAT(
        '[ACTION REQUIRED] %s Staff Actors Flagged on CRITICAL_WATCHLIST',
        COUNT(*)
    ),
    FORMAT(
        'Internal Audit Alert: %s staff members exceeded risk score >= 70.0 (%s). '
        'Combined fiscal exposure across flagged transactions totals EUR %s. Dual-custody audit recommended.',
        COUNT(*),
        STRING_AGG(staff_name || ' (' || risk_score::TEXT || ')', ', ' ORDER BY risk_score DESC),
        ROUND(SUM(total_financial_loss_eur), 2)
    ),
    JSONB_BUILD_OBJECT(
        'watchlist_count', COUNT(*),
        'actors', JSONB_AGG(
            JSONB_BUILD_OBJECT(
                'staff_name', staff_name,
                'location', property_location,
                'risk_score', risk_score,
                'loss_eur', total_financial_loss_eur
            ) ORDER BY risk_score DESC
        )
    ),
    'DISPATCHED'
FROM v_department_staff_risk
WHERE risk_category = 'CRITICAL_WATCHLIST';

INSERT INTO alert_outbox (channel, severity, subject, message_body, payload_json, delivery_status)
SELECT
    'EMAIL_PROCUREMENT',
    'HIGH',
    FORMAT(
        '[URGENT REORDER] %s Core SKUs Below Clean Safety Threshold',
        COUNT(*)
    ),
    FORMAT(
        'Purchasing Notice: Using hoarding-adjusted baseline demand, %s items require immediate replenishment (%s). '
        'Total recommended clean order volume: %s units.',
        COUNT(*),
        STRING_AGG(item_code || ' ' || item_name || ' [Order ' || suggested_order_qty::TEXT || ']', '; ' ORDER BY item_id),
        SUM(suggested_order_qty)
    ),
    JSONB_BUILD_OBJECT(
        'reorder_sku_count', COUNT(*),
        'total_suggested_order_units', SUM(suggested_order_qty),
        'items', JSONB_AGG(
            JSONB_BUILD_OBJECT(
                'item_code', item_code,
                'item_name', item_name,
                'current_qty', current_qty_on_hand,
                'clean_rop', clean_reorder_point,
                'order_qty', suggested_order_qty
            ) ORDER BY item_id
        )
    ),
    'DISPATCHED'
FROM v_clean_reorder_recommendation
WHERE stock_status = 'REORDER_NOW';

INSERT INTO alert_outbox (channel, severity, subject, message_body, payload_json, delivery_status)
SELECT
    'EMAIL_GM',
    CASE WHEN is_valid THEN 'INFO' ELSE 'CRITICAL' END,
    FORMAT(
        '[SECURITY HEARTBEAT] SHA-256 Audit Chain %s (%s Records)',
        CASE WHEN is_valid THEN 'VERIFIED' ELSE 'COMPROMISED' END,
        total_checked
    ),
    verification_message,
    JSONB_BUILD_OBJECT(
        'is_valid', is_valid,
        'total_checked', total_checked,
        'broken_at_log_id', broken_at_log_id
    ),
    'QUEUED'
FROM fn_verify_audit_chain();

-- Maintain RBAC privileges for auditor & app writer
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hotel_auditor_readonly') THEN
        GRANT SELECT ON alert_outbox TO hotel_auditor_readonly;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hotel_app_writer') THEN
        GRANT SELECT, INSERT ON alert_outbox TO hotel_app_writer;
        GRANT USAGE, SELECT ON SEQUENCE alert_outbox_alert_id_seq TO hotel_app_writer;
    END IF;
END
$$;
