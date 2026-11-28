-- ═══════════════════════════════════════════════════════════════
--  08_cryptographic_ledger.sql
--  Operational Inventory Tracking — Version 4.0 Cryptographic Audit Ledger
--
--  Purpose:
--    Transforms `audit_logs` into an immutable, tamper-evident append-only
--    hash chain (blockchain-style ledger) inside PostgreSQL using pgcrypto SHA-256.
--
--  Components:
--    1. Extension: pgcrypto
--    2. Schema Upgrade: prev_hash VARCHAR(64), row_hash VARCHAR(64) on audit_logs
--    3. Deterministic Hash Helper: fn_compute_audit_row_hash(...)
--    4. Backfill Engine: Links all historical rows in log_id ASC order
--    5. Append-Only Hash Chain Trigger: trg_audit_log_hash_chain (BEFORE INSERT)
--    6. Immutability Guard Trigger: trg_prevent_audit_tampering (BEFORE UPDATE/DELETE)
--    7. Integrity Auditor Function: fn_verify_audit_chain()
-- ═══════════════════════════════════════════════════════════════

-- 1. Activate pgcrypto extension
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 2. Safety cleanup of existing ledger triggers (allows clean re-execution / backfill)
DROP TRIGGER IF EXISTS trg_prevent_audit_tampering ON audit_logs;
DROP TRIGGER IF EXISTS trg_audit_log_hash_chain ON audit_logs;

-- 3. Add cryptographic hash columns if absent
ALTER TABLE audit_logs
    ADD COLUMN IF NOT EXISTS prev_hash VARCHAR(64),
    ADD COLUMN IF NOT EXISTS row_hash  VARCHAR(64);

CREATE INDEX IF NOT EXISTS idx_audit_row_hash ON audit_logs(row_hash);


-- ─────────────────────────────────────────────────────────────
--  4. Shared Deterministic SHA-256 Computation Helper
-- ─────────────────────────────────────────────────────────────
CREATE OR REPLACE FUNCTION fn_compute_audit_row_hash(
    p_prev_hash          TEXT,
    p_transaction_id     BIGINT,
    p_item_id            INT,
    p_flag_type          VARCHAR,
    p_discrepancy_amount NUMERIC,
    p_log_timestamp      TIMESTAMP
)
RETURNS VARCHAR(64) AS $$
DECLARE
    v_payload TEXT;
BEGIN
    v_payload := CONCAT_WS('|',
        COALESCE(p_prev_hash, 'GENESIS_BLOCK_0000'),
        COALESCE(p_transaction_id::TEXT, 'NULL'),
        COALESCE(p_item_id::TEXT, 'NULL'),
        COALESCE(p_flag_type, ''),
        ROUND(COALESCE(p_discrepancy_amount, 0.00), 2)::TEXT,
        TO_CHAR(COALESCE(p_log_timestamp, '1970-01-01 00:00:00'::TIMESTAMP), 'YYYY-MM-DD HH24:MI:SS.US')
    );

    RETURN encode(digest(convert_to(v_payload, 'UTF8'), 'sha256'), 'hex');
END;
$$ LANGUAGE plpgsql IMMUTABLE;


-- ─────────────────────────────────────────────────────────────
--  5. Backfill Historical audit_logs into a Continuous Hash Chain
-- ─────────────────────────────────────────────────────────────
DO $$
DECLARE
    r            RECORD;
    v_prev_hash  VARCHAR(64) := 'GENESIS_BLOCK_0000';
    v_curr_hash  VARCHAR(64);
    v_row_count  BIGINT := 0;
BEGIN
    FOR r IN
        SELECT
            log_id,
            transaction_id,
            item_id,
            flag_type,
            discrepancy_amount,
            log_timestamp
        FROM audit_logs
        ORDER BY log_id ASC
    LOOP
        v_curr_hash := fn_compute_audit_row_hash(
            v_prev_hash,
            r.transaction_id,
            r.item_id,
            r.flag_type,
            r.discrepancy_amount,
            r.log_timestamp
        );

        UPDATE audit_logs
        SET prev_hash = v_prev_hash,
            row_hash  = v_curr_hash
        WHERE log_id = r.log_id;

        v_prev_hash := v_curr_hash;
        v_row_count := v_row_count + 1;
    END LOOP;

    RAISE NOTICE 'Cryptographic backfill completed for % audit_logs rows.', v_row_count;
END;
$$;


-- ─────────────────────────────────────────────────────────────
--  6. Trigger: Auto-Chain New Entries on INSERT
-- ─────────────────────────────────────────────────────────────
CREATE OR REPLACE FUNCTION fn_audit_log_hash_chain()
RETURNS TRIGGER AS $$
DECLARE
    v_prev_hash VARCHAR(64);
BEGIN
    -- Normalize timestamp before hashing so stored value matches computed digest
    IF NEW.log_timestamp IS NULL THEN
        NEW.log_timestamp := CURRENT_TIMESTAMP;
    END IF;

    -- Fetch hash of the most recent ledger record
    SELECT row_hash
    INTO v_prev_hash
    FROM audit_logs
    ORDER BY log_id DESC
    LIMIT 1;

    IF NOT FOUND OR v_prev_hash IS NULL THEN
        v_prev_hash := 'GENESIS_BLOCK_0000';
    END IF;

    NEW.prev_hash := v_prev_hash;
    NEW.row_hash  := fn_compute_audit_row_hash(
        NEW.prev_hash,
        NEW.transaction_id,
        NEW.item_id,
        NEW.flag_type,
        NEW.discrepancy_amount,
        NEW.log_timestamp
    );

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_audit_log_hash_chain
BEFORE INSERT ON audit_logs
FOR EACH ROW
EXECUTE FUNCTION fn_audit_log_hash_chain();


-- ─────────────────────────────────────────────────────────────
--  7. Trigger: Block Any UPDATE or DELETE on audit_logs
-- ─────────────────────────────────────────────────────────────
CREATE OR REPLACE FUNCTION fn_prevent_audit_tampering()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'SECURITY VIOLATION: audit_logs is an immutable append-only cryptographic ledger!';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_prevent_audit_tampering
BEFORE UPDATE OR DELETE ON audit_logs
FOR EACH ROW
EXECUTE FUNCTION fn_prevent_audit_tampering();


-- ─────────────────────────────────────────────────────────────
--  8. Chain Integrity Verification Function
-- ─────────────────────────────────────────────────────────────
CREATE OR REPLACE FUNCTION fn_verify_audit_chain()
RETURNS TABLE (
    is_valid             BOOLEAN,
    total_checked        BIGINT,
    broken_at_log_id     BIGINT,
    verification_message TEXT
) AS $$
DECLARE
    r               RECORD;
    v_expected_prev VARCHAR(64) := 'GENESIS_BLOCK_0000';
    v_expected_hash VARCHAR(64);
    v_checked       BIGINT := 0;
BEGIN
    FOR r IN
        SELECT
            log_id,
            transaction_id,
            item_id,
            flag_type,
            discrepancy_amount,
            log_timestamp,
            prev_hash,
            row_hash
        FROM audit_logs
        ORDER BY log_id ASC
    LOOP
        v_checked := v_checked + 1;

        IF r.prev_hash IS DISTINCT FROM v_expected_prev THEN
            RETURN QUERY SELECT
                FALSE,
                v_checked,
                r.log_id,
                FORMAT(
                    'CHAIN BROKEN at log_id %s: expected prev_hash %s but found %s.',
                    r.log_id, v_expected_prev, COALESCE(r.prev_hash, 'NULL')
                );
            RETURN;
        END IF;

        v_expected_hash := fn_compute_audit_row_hash(
            v_expected_prev,
            r.transaction_id,
            r.item_id,
            r.flag_type,
            r.discrepancy_amount,
            r.log_timestamp
        );

        IF r.row_hash IS DISTINCT FROM v_expected_hash THEN
            RETURN QUERY SELECT
                FALSE,
                v_checked,
                r.log_id,
                FORMAT(
                    'TAMPER DETECTED at log_id %s: stored row_hash %s != computed SHA-256 %s.',
                    r.log_id, COALESCE(r.row_hash, 'NULL'), v_expected_hash
                );
            RETURN;
        END IF;

        v_expected_prev := r.row_hash;
    END LOOP;

    RETURN QUERY SELECT
        TRUE,
        v_checked,
        NULL::BIGINT,
        FORMAT(
            'VERIFIED: Continuous SHA-256 ledger integrity confirmed across %s records.',
            v_checked
        );
END;
$$ LANGUAGE plpgsql;


-- ─────────────────────────────────────────────────────────────
--  Verification Query
-- ─────────────────────────────────────────────────────────────
-- SELECT * FROM fn_verify_audit_chain();
