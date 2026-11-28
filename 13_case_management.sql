-- ============================================================
-- 13_case_management.sql
-- Version 4.2 — Audit Case Resolution State Machine,
--               RBAC Investigator Role & ETL Quarantine Log
-- ============================================================

-- ─────────────────────────────────────────────────────────────
-- SECTION 1: audit_case_resolutions table
-- ─────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS audit_case_resolutions (
    case_id               SERIAL          PRIMARY KEY,
    log_id                INT             NOT NULL UNIQUE
                                          REFERENCES audit_logs(log_id) ON DELETE RESTRICT,
    assigned_auditor      VARCHAR(100)    NOT NULL,
    case_status           VARCHAR(30)     NOT NULL
                                          DEFAULT 'OPEN'
                                          CHECK (case_status IN (
                                              'OPEN',
                                              'UNDER_INVESTIGATION',
                                              'CONFIRMED_FRAUD',
                                              'FALSE_POSITIVE',
                                              'RECOVERED'
                                          )),
    hr_action_taken       TEXT,
    recovered_amount_eur  NUMERIC(12,2)   DEFAULT 0.00,
    resolution_history    JSONB           NOT NULL DEFAULT '[]'::JSONB,
    created_at            TIMESTAMPTZ     NOT NULL DEFAULT NOW(),
    updated_at            TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

DO $$ BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'uq_case_resolutions_log_id'
          AND conrelid = 'audit_case_resolutions'::regclass
    ) AND NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE contype = 'u'
          AND conrelid = 'audit_case_resolutions'::regclass
    ) THEN
        ALTER TABLE audit_case_resolutions
            ADD CONSTRAINT uq_case_resolutions_log_id UNIQUE (log_id);
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_case_resolutions_log_id
    ON audit_case_resolutions(log_id);
CREATE INDEX IF NOT EXISTS idx_case_resolutions_status
    ON audit_case_resolutions(case_status);


-- ─────────────────────────────────────────────────────────────
-- SECTION 2: State-machine trigger — tracks status transitions
-- ─────────────────────────────────────────────────────────────

CREATE OR REPLACE FUNCTION fn_track_case_resolution_history()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    v_entry JSONB;
BEGIN
    NEW.updated_at := NOW();

    IF TG_OP = 'INSERT' THEN
        v_entry := jsonb_build_object(
            'timestamp',     NOW(),
            'old_status',    NULL,
            'new_status',    NEW.case_status,
            'auditor',       NEW.assigned_auditor,
            'recovered_eur', NEW.recovered_amount_eur
        );
        NEW.resolution_history := '[]'::JSONB || v_entry;

    ELSIF TG_OP = 'UPDATE' AND OLD.case_status IS DISTINCT FROM NEW.case_status THEN
        v_entry := jsonb_build_object(
            'timestamp',     NOW(),
            'old_status',    OLD.case_status,
            'new_status',    NEW.case_status,
            'auditor',       NEW.assigned_auditor,
            'recovered_eur', NEW.recovered_amount_eur
        );
        NEW.resolution_history := OLD.resolution_history || v_entry;
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_track_case_history ON audit_case_resolutions;
CREATE TRIGGER trg_track_case_history
    BEFORE INSERT OR UPDATE ON audit_case_resolutions
    FOR EACH ROW EXECUTE FUNCTION fn_track_case_resolution_history();


-- ─────────────────────────────────────────────────────────────
-- SECTION 3: hotel_audit_investigator role (NOLOGIN)
-- ─────────────────────────────────────────────────────────────

DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hotel_audit_investigator') THEN
        CREATE ROLE hotel_audit_investigator NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
        RAISE NOTICE 'Role hotel_audit_investigator created.';
    ELSE
        RAISE NOTICE 'Role hotel_audit_investigator already exists, skipping.';
    END IF;
END $$;

-- Read access to all primary tables and views (zero write access to audit_logs)
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM hotel_audit_investigator;
GRANT USAGE ON SCHEMA public TO hotel_audit_investigator;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO hotel_audit_investigator;
GRANT SELECT ON ALL SEQUENCES IN SCHEMA public TO hotel_audit_investigator;
GRANT EXECUTE ON FUNCTION fn_verify_audit_chain() TO hotel_audit_investigator;

-- Explicit Defense-in-Depth: ensure zero writes on audit_logs
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON audit_logs FROM hotel_audit_investigator;

-- Write access ONLY to audit_case_resolutions
GRANT INSERT, UPDATE ON audit_case_resolutions TO hotel_audit_investigator;
GRANT USAGE, SELECT ON SEQUENCE audit_case_resolutions_case_id_seq TO hotel_audit_investigator;


-- ─────────────────────────────────────────────────────────────
-- SECTION 4: etl_quarantine_logs table
-- ─────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS etl_quarantine_logs (
    quarantine_id      SERIAL          PRIMARY KEY,
    batch_id           VARCHAR(64)     NOT NULL,
    source_system      VARCHAR(50)     NOT NULL DEFAULT 'POS_ERP_SYNC',
    row_index          INT             NOT NULL,
    raw_payload        JSONB           NOT NULL,
    rejection_reason   TEXT            NOT NULL,
    quarantined_at     TIMESTAMPTZ     NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_etl_quarantine_batch
    ON etl_quarantine_logs(batch_id);
CREATE INDEX IF NOT EXISTS idx_etl_quarantine_source
    ON etl_quarantine_logs(source_system);

GRANT SELECT ON etl_quarantine_logs TO hotel_audit_investigator;
GRANT SELECT ON etl_quarantine_logs TO hotel_auditor_readonly;
GRANT INSERT, SELECT ON etl_quarantine_logs TO hotel_app_writer;
GRANT USAGE, SELECT ON SEQUENCE etl_quarantine_logs_quarantine_id_seq TO hotel_app_writer;


-- ─────────────────────────────────────────────────────────────
-- SECTION 5: Seed 16 case resolutions from top audit_logs
-- ─────────────────────────────────────────────────────────────

DO $$
DECLARE
    r   RECORD;
    idx INT := 0;
    v_auditors  TEXT[] := ARRAY[
        'Klaus Mueller', 'Anna Schmidt', 'Franz Weber', 'Ingrid Bauer',
        'Horst Fischer', 'Renate Koch', 'Werner Wagner', 'Sigrid Braun'
    ];
    v_statuses  TEXT[] := ARRAY[
        'RECOVERED', 'CONFIRMED_FRAUD', 'UNDER_INVESTIGATION', 'FALSE_POSITIVE',
        'RECOVERED', 'UNDER_INVESTIGATION', 'CONFIRMED_FRAUD', 'RECOVERED',
        'UNDER_INVESTIGATION', 'RECOVERED', 'FALSE_POSITIVE', 'CONFIRMED_FRAUD',
        'RECOVERED', 'UNDER_INVESTIGATION', 'RECOVERED', 'CONFIRMED_FRAUD'
    ];
    v_recovered NUMERIC[] := ARRAY[
        100.00, 0.00, 0.00, 0.00,
        85.50,  0.00, 0.00, 92.75,
        0.00,   67.00, 0.00, 0.00,
        78.25,  0.00, 55.00, 0.00
    ];
    v_hr_actions TEXT[] := ARRAY[
        'Written warning issued; stock recovered', 'HR investigation open; employee suspended',
        'Pending review by GM', 'No action — false alarm confirmed by CCTV',
        'Formal reprimand; restitution agreement signed', 'Under HR review',
        'Terminated for cause; police report filed', 'Counselling session; stock returned',
        'Internal audit escalation pending', 'Verbal warning; amount deducted from salary',
        'Closed — system glitch confirmed', 'HR board convened; termination recommended',
        'Stock recovered; process improvement order issued', 'Department head review in progress',
        'Partial recovery via deduction; coaching initiated', 'Criminal referral to authorities'
    ];
BEGIN
    FOR r IN (
        SELECT log_id
        FROM   audit_logs
        WHERE  severity_level IN ('CRITICAL', 'HIGH')
        ORDER  BY discrepancy_amount DESC NULLS LAST, log_id
        LIMIT  16
    ) LOOP
        idx := idx + 1;
        IF NOT EXISTS (
            SELECT 1 FROM audit_case_resolutions WHERE log_id = r.log_id
        ) THEN
            INSERT INTO audit_case_resolutions
                (log_id, assigned_auditor, case_status,
                 hr_action_taken, recovered_amount_eur)
            VALUES (
                r.log_id,
                v_auditors[((idx - 1) % 8) + 1],
                v_statuses[idx],
                v_hr_actions[idx],
                v_recovered[idx]
            );
        END IF;
    END LOOP;
    RAISE NOTICE '16 case resolutions seeded (idempotent).';
END $$;


-- ─────────────────────────────────────────────────────────────
-- SECTION 6: v_case_resolution_summary view
-- ─────────────────────────────────────────────────────────────

CREATE OR REPLACE VIEW v_case_resolution_summary AS
SELECT
    acr.case_status,
    COUNT(*)                                            AS total_cases,
    SUM(al.discrepancy_amount)                          AS total_exposure_eur,
    SUM(acr.recovered_amount_eur)                       AS total_recovered_eur,
    ROUND(
        SUM(acr.recovered_amount_eur)
        / NULLIF(SUM(al.discrepancy_amount), 0) * 100, 2
    )                                                   AS recovery_rate_pct
FROM audit_case_resolutions acr
JOIN audit_logs al ON acr.log_id = al.log_id
GROUP BY acr.case_status
ORDER BY
    CASE acr.case_status
        WHEN 'RECOVERED'            THEN 1
        WHEN 'CONFIRMED_FRAUD'      THEN 2
        WHEN 'UNDER_INVESTIGATION'  THEN 3
        WHEN 'FALSE_POSITIVE'       THEN 4
        ELSE 5
    END;

GRANT SELECT ON v_case_resolution_summary TO hotel_auditor_readonly;
GRANT SELECT ON v_case_resolution_summary TO hotel_audit_investigator;
GRANT SELECT ON audit_case_resolutions TO hotel_auditor_readonly;
GRANT SELECT ON v_procurement_price_anomalies TO hotel_auditor_readonly;
GRANT SELECT ON v_procurement_price_anomalies TO hotel_audit_investigator;

-- Verification
SELECT * FROM v_case_resolution_summary;
SELECT
    'audit_case_resolutions' AS tbl,
    COUNT(*) AS rows,
    SUM(recovered_amount_eur) AS total_recovered_eur
FROM audit_case_resolutions;
