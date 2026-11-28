-- ============================================================
-- 14_period_close_gl.sql
-- Version 4.3 — USALI Fiscal Period Close Lock, Tamper Guard,
--               Double-Entry GL Sub-Ledger & Property Benchmark
-- ============================================================

-- ─────────────────────────────────────────────────────────────
-- SECTION 1: accounting_periods table & idempotent fiscal seed
-- ─────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS accounting_periods (
    period_id      SERIAL       PRIMARY KEY,
    period_code    VARCHAR(7)   UNIQUE NOT NULL,  -- format 'YYYY-MM'
    period_start   DATE         NOT NULL,
    period_end     DATE         NOT NULL,
    period_status  VARCHAR(20)  NOT NULL
                                CHECK (period_status IN ('OPEN', 'SOFT_CLOSE', 'CLOSED')),
    closed_by      VARCHAR(100),
    closed_at      TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_acc_periods_status
    ON accounting_periods(period_status);

INSERT INTO accounting_periods (
    period_code, period_start, period_end, period_status, closed_by, closed_at
) VALUES
    ('2026-04', '2026-04-01', '2026-04-30', 'CLOSED', 'Finance Controller', '2026-05-05 18:00:00+02'),
    ('2026-05', '2026-05-01', '2026-05-31', 'CLOSED', 'Finance Controller', '2026-06-05 18:00:00+02'),
    ('2026-06', '2026-06-01', '2026-06-30', 'CLOSED', 'Finance Controller', '2026-07-05 18:00:00+02'),
    ('2026-07', '2026-07-01', '2026-07-31', 'CLOSED', 'Finance Controller', '2026-08-05 18:00:00+02'),
    ('2026-08', '2026-08-01', '2026-08-31', 'OPEN',   NULL, NULL),
    ('2026-09', '2026-09-01', '2026-09-30', 'OPEN',   NULL, NULL),
    ('2026-10', '2026-10-01', '2026-10-31', 'OPEN',   NULL, NULL),
    ('2026-11', '2026-11-01', '2026-11-30', 'OPEN',   NULL, NULL),
    ('2026-12', '2026-12-01', '2026-12-31', 'OPEN',   NULL, NULL)
ON CONFLICT (period_code) DO NOTHING;


-- ─────────────────────────────────────────────────────────────
-- SECTION 2: trg_00_enforce_fiscal_period_lock
--            Prefix 'trg_00_' ensures it fires FIRST before
--            stock deduction or anomaly logging triggers.
-- ─────────────────────────────────────────────────────────────

CREATE OR REPLACE FUNCTION fn_enforce_fiscal_period_lock()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    v_period_code    VARCHAR(7);
    v_period_status  VARCHAR(20);
BEGIN
    v_period_code := TO_CHAR(NEW.txn_date, 'YYYY-MM');

    SELECT period_status
    INTO v_period_status
    FROM accounting_periods
    WHERE period_code = v_period_code;

    IF v_period_status = 'CLOSED' THEN
        RAISE EXCEPTION
            'ACCOUNTING PERIOD LOCK: Fiscal period % is CLOSED. Post an adjustment in an OPEN period.',
            v_period_code;
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_00_enforce_fiscal_period_lock ON transactions;
CREATE TRIGGER trg_00_enforce_fiscal_period_lock
    BEFORE INSERT ON transactions
    FOR EACH ROW EXECUTE FUNCTION fn_enforce_fiscal_period_lock();


-- ─────────────────────────────────────────────────────────────
-- SECTION 3: Period Status Change Audit Guard + Strict RBAC
--            Allow 'PERIOD_STATUS_CHANGE' in audit_logs CHECK
--            constraint without mutating any existing rows.
-- ─────────────────────────────────────────────────────────────

DO $$
DECLARE
    v_conname TEXT;
BEGIN
    SELECT conname
    INTO v_conname
    FROM pg_constraint
    WHERE conrelid = 'audit_logs'::regclass
      AND contype = 'c'
      AND pg_get_constraintdef(oid) LIKE '%flag_type%';

    IF v_conname IS NOT NULL THEN
        EXECUTE FORMAT('ALTER TABLE audit_logs DROP CONSTRAINT %I;', v_conname);
    END IF;

    ALTER TABLE audit_logs
        ADD CONSTRAINT audit_logs_flag_type_check CHECK (
            flag_type IN (
                'PHANTOM_RETURN',
                'HOARDING_ALERT',
                'STOCK_DISCREPANCY',
                'SAFETY_STOCK_BREACH',
                'PERIOD_STATUS_CHANGE'
            )
        );
END $$;

CREATE OR REPLACE FUNCTION fn_audit_period_status_change()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    v_severity VARCHAR(15);
BEGIN
    IF OLD.period_status IS DISTINCT FROM NEW.period_status THEN
        v_severity := CASE
            WHEN OLD.period_status = 'CLOSED' AND NEW.period_status <> 'CLOSED'
                THEN 'CRITICAL'
            ELSE 'MEDIUM'
        END;

        INSERT INTO audit_logs (
            transaction_id,
            item_id,
            flag_type,
            discrepancy_amount,
            discrepancy_unit,
            severity_level,
            details,
            log_timestamp
        ) VALUES (
            NULL,
            NULL,
            'PERIOD_STATUS_CHANGE',
            0.00,
            'PERIOD',
            v_severity,
            FORMAT(
                'Fiscal period %s status changed from %s to %s by %s.',
                NEW.period_code,
                OLD.period_status,
                NEW.period_status,
                COALESCE(NULLIF(NEW.closed_by, ''), CURRENT_USER)
            ),
            CURRENT_TIMESTAMP
        );
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_audit_period_status_change ON accounting_periods;
CREATE TRIGGER trg_audit_period_status_change
    AFTER UPDATE OF period_status ON accounting_periods
    FOR EACH ROW EXECUTE FUNCTION fn_audit_period_status_change();

-- Enforce read-only period access for operational, auditor, and investigator roles
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON accounting_periods
    FROM hotel_app_writer, hotel_auditor_readonly, hotel_audit_investigator, PUBLIC;
GRANT SELECT ON accounting_periods
    TO hotel_app_writer, hotel_auditor_readonly, hotel_audit_investigator;


-- ─────────────────────────────────────────────────────────────
-- SECTION 4: gl_journal_entries (USALI Double-Entry Sub-Ledger)
-- ─────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS gl_journal_entries (
    journal_id         SERIAL          PRIMARY KEY,
    batch_ref          VARCHAR(50)     NOT NULL,
    posting_date       DATE            NOT NULL,
    period_code        VARCHAR(7)      NOT NULL,
    property_location  VARCHAR(100)    NOT NULL,
    account_code       VARCHAR(20)     NOT NULL,
    account_name       VARCHAR(100)    NOT NULL,
    debit_eur          NUMERIC(12,2)   NOT NULL DEFAULT 0.00 CHECK (debit_eur >= 0),
    credit_eur         NUMERIC(12,2)   NOT NULL DEFAULT 0.00 CHECK (credit_eur >= 0),
    source_reference   VARCHAR(100),
    narration          TEXT,
    created_at         TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_gl_batch_ref
    ON gl_journal_entries(batch_ref);
CREATE INDEX IF NOT EXISTS idx_gl_period_code
    ON gl_journal_entries(period_code);
CREATE INDEX IF NOT EXISTS idx_gl_property
    ON gl_journal_entries(property_location);
CREATE INDEX IF NOT EXISTS idx_gl_account
    ON gl_journal_entries(account_code);

GRANT SELECT ON gl_journal_entries
    TO hotel_auditor_readonly, hotel_audit_investigator;


-- ─────────────────────────────────────────────────────────────
-- SECTION 5: v_property_benchmark_scorecard
--            Pre-Aggregated CTEs per property prevent fan-out
-- ─────────────────────────────────────────────────────────────

CREATE OR REPLACE VIEW v_property_benchmark_scorecard AS
WITH issued_cte AS (
    SELECT
        t.location_id,
        ROUND(COALESCE(SUM(tl.quantity * tl.unit_price), 0), 2) AS total_issued_eur
    FROM transactions t
    JOIN transaction_lines tl ON t.txn_id = tl.txn_id
    WHERE t.txn_type IN ('ISSUE', 'MINIBAR_SALE')
    GROUP BY t.location_id
),
outbound_cte AS (
    SELECT
        COALESCE(t.location_id, wh_loc.location_id) AS location_id,
        ROUND(
            COALESCE(
                SUM(al.discrepancy_amount * COALESCE(tl.unit_price, i.unit_cost, 0)),
                0
            ),
            2
        ) AS outbound_leakage_eur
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
    WHERE COALESCE(t.location_id, wh_loc.location_id) IS NOT NULL
    GROUP BY COALESCE(t.location_id, wh_loc.location_id)
),
inbound_cte AS (
    SELECT
        t.location_id,
        ROUND(COALESCE(SUM(v.estimated_overpayment_eur), 0), 2) AS inbound_overpayment_eur
    FROM v_procurement_price_anomalies v
    JOIN transactions t ON v.txn_id = t.txn_id
    WHERE v.anomaly_category <> 'NORMAL'
    GROUP BY t.location_id
),
staff_cte AS (
    SELECT
        property_location,
        COUNT(*)::INT AS critical_staff_count
    FROM v_department_staff_risk
    WHERE risk_category = 'CRITICAL_WATCHLIST'
    GROUP BY property_location
),
recovery_cte AS (
    SELECT
        COALESCE(t.location_id, wh_loc.location_id) AS location_id,
        ROUND(COALESCE(SUM(acr.recovered_amount_eur), 0), 2) AS recovered_eur
    FROM audit_case_resolutions acr
    JOIN audit_logs al ON acr.log_id = al.log_id
    LEFT JOIN transactions t ON al.transaction_id = t.txn_id
    LEFT JOIN LATERAL (
        SELECT wh.location_id
        FROM warehouses wh
        WHERE al.transaction_id IS NULL
          AND al.details LIKE '%' || wh.warehouse_name || '%'
        ORDER BY LENGTH(wh.warehouse_name) DESC
        LIMIT 1
    ) wh_loc ON TRUE
    WHERE COALESCE(t.location_id, wh_loc.location_id) IS NOT NULL
    GROUP BY COALESCE(t.location_id, wh_loc.location_id)
),
combined AS (
    SELECT
        l.location_name AS property_location,
        COALESCE(iss.total_issued_eur, 0.00)::NUMERIC(14,2)        AS total_issued_eur,
        COALESCE(ob.outbound_leakage_eur, 0.00)::NUMERIC(14,2)     AS outbound_leakage_eur,
        COALESCE(ib.inbound_overpayment_eur, 0.00)::NUMERIC(14,2)  AS inbound_overpayment_eur,
        ROUND(
            COALESCE(ob.outbound_leakage_eur, 0.00)
            + COALESCE(ib.inbound_overpayment_eur, 0.00),
            2
        )::NUMERIC(14,2)                                           AS total_leakage_eur,
        ROUND(
            (
                COALESCE(ob.outbound_leakage_eur, 0.00)
                + COALESCE(ib.inbound_overpayment_eur, 0.00)
            ) / NULLIF(COALESCE(iss.total_issued_eur, 0.00), 0) * 100.0,
            2
        )::NUMERIC(6,2)                                            AS leakage_rate_pct,
        COALESCE(sc.critical_staff_count, 0)                       AS critical_staff_count,
        COALESCE(rc.recovered_eur, 0.00)::NUMERIC(14,2)            AS recovered_eur
    FROM locations l
    LEFT JOIN issued_cte   iss ON iss.location_id = l.location_id
    LEFT JOIN outbound_cte ob  ON ob.location_id  = l.location_id
    LEFT JOIN inbound_cte  ib  ON ib.location_id  = l.location_id
    LEFT JOIN staff_cte    sc  ON sc.property_location = l.location_name
    LEFT JOIN recovery_cte rc  ON rc.location_id  = l.location_id
)
SELECT
    property_location,
    total_issued_eur,
    outbound_leakage_eur,
    inbound_overpayment_eur,
    total_leakage_eur,
    leakage_rate_pct,
    critical_staff_count,
    recovered_eur,
    CASE
        WHEN COALESCE(leakage_rate_pct, 0) < 25.0
             AND critical_staff_count = 0 THEN 'A'
        WHEN COALESCE(leakage_rate_pct, 0) < 60.0 THEN 'B'
        ELSE 'C'
    END AS governance_grade
FROM combined
ORDER BY leakage_rate_pct ASC NULLS LAST, property_location ASC;

GRANT SELECT ON v_property_benchmark_scorecard
    TO hotel_auditor_readonly, hotel_audit_investigator;

-- Verification output
SELECT * FROM v_property_benchmark_scorecard;
SELECT period_code, period_status, closed_by
FROM accounting_periods
ORDER BY period_code;
