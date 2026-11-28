-- ═══════════════════════════════════════════════════════════════
--  10_rbac_security.sql
--  Operational Inventory Tracking — Version 4.1 Defense-in-Depth RBAC
--
--  Purpose:
--    Enforces accounting Segregation of Duties (SoD) inside PostgreSQL:
--      1. `hotel_app_writer`: Can record inventory/audit operations,
--         cannot UPDATE/DELETE/TRUNCATE immutable `audit_logs`.
--      2. `hotel_auditor_readonly`: Strict read-only inspection across
--         all tables, views, KPI caches, and hash-chain verification.
--      3. `v_security_governance_status`: Live privilege & trigger
--         compliance matrix built directly from pg_roles / pg_trigger.
-- ═══════════════════════════════════════════════════════════════

-- 1. Create least-privilege database roles idempotently
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hotel_app_writer') THEN
        CREATE ROLE hotel_app_writer NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hotel_auditor_readonly') THEN
        CREATE ROLE hotel_auditor_readonly NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
    END IF;
END
$$;


-- ─────────────────────────────────────────────────────────────
--  2. Privileges for hotel_app_writer (Operational Application)
-- ─────────────────────────────────────────────────────────────
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM hotel_app_writer;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM hotel_app_writer;

GRANT USAGE ON SCHEMA public TO hotel_app_writer;

-- Reference reads required for operational forms & FK context
GRANT SELECT ON
    locations,
    suppliers,
    item_categories,
    items,
    item_suppliers,
    warehouses,
    users,
    physical_counts
TO hotel_app_writer;

-- Transactional append + real-time stock adjustment
GRANT SELECT, INSERT ON transactions, transaction_lines, audit_logs TO hotel_app_writer;
GRANT SELECT, UPDATE ON inventory_stock TO hotel_app_writer;

-- Sequences for serial/bigserial primary keys
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO hotel_app_writer;

-- Explicit Defense-in-Depth: strip destructive writes on audit_logs from app role & PUBLIC
REVOKE UPDATE, DELETE, TRUNCATE ON audit_logs FROM hotel_app_writer;
REVOKE UPDATE, DELETE, TRUNCATE ON audit_logs FROM PUBLIC;


-- ─────────────────────────────────────────────────────────────
--  3. Privileges for hotel_auditor_readonly (Audit / BI / GM)
-- ─────────────────────────────────────────────────────────────
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM hotel_auditor_readonly;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM hotel_auditor_readonly;

GRANT USAGE ON SCHEMA public TO hotel_auditor_readonly;

-- Read-only access across all tables, analytics views, and KPI cache
GRANT SELECT ON ALL TABLES IN SCHEMA public TO hotel_auditor_readonly;
GRANT SELECT ON
    v_audit_summary,
    v_department_staff_risk,
    v_clean_reorder_recommendation,
    mv_executive_kpi_cache
TO hotel_auditor_readonly;

-- Allow auditor to run cryptographic hash-chain integrity check
GRANT EXECUTE ON FUNCTION fn_verify_audit_chain() TO hotel_auditor_readonly;
GRANT EXECUTE ON FUNCTION fn_compute_audit_row_hash(TEXT, BIGINT, INT, VARCHAR, NUMERIC, TIMESTAMP)
    TO hotel_auditor_readonly;

-- Guarantee zero write privileges
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA public FROM hotel_auditor_readonly;


-- ─────────────────────────────────────────────────────────────
--  4. View: Live RBAC & Trigger Security Governance Matrix
-- ─────────────────────────────────────────────────────────────
DROP VIEW IF EXISTS v_security_governance_status CASCADE;

CREATE OR REPLACE VIEW v_security_governance_status AS
WITH target_roles AS (
    SELECT rolname
    FROM pg_roles
    WHERE rolname IN ('hotel_app_writer', 'hotel_auditor_readonly')
),
target_objects AS (
    SELECT
        c.oid,
        c.relname AS object_name,
        CASE c.relkind
            WHEN 'r' THEN 'BASE TABLE'
            WHEN 'v' THEN 'VIEW'
            WHEN 'm' THEN 'MATERIALIZED VIEW'
            ELSE c.relkind::TEXT
        END AS object_type,
        c.relkind
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public'
      AND c.relname IN (
          'audit_logs',
          'transactions',
          'transaction_lines',
          'inventory_stock',
          'v_audit_summary',
          'v_department_staff_risk',
          'v_clean_reorder_recommendation',
          'mv_executive_kpi_cache'
      )
),
trigger_summary AS (
    SELECT
        tgrelid,
        STRING_AGG(tgname, ', ' ORDER BY tgname) AS trigger_names,
        COUNT(*)::INT AS enabled_trigger_count
    FROM pg_trigger
    WHERE NOT tgisinternal
      AND tgenabled IN ('O', 'A')
    GROUP BY tgrelid
),
matrix AS (
    SELECT
        tr.rolname AS role_name,
        obj.object_name,
        obj.object_type,
        has_table_privilege(tr.rolname, obj.oid, 'SELECT') AS can_select,
        has_table_privilege(tr.rolname, obj.oid, 'INSERT') AS can_insert,
        has_table_privilege(tr.rolname, obj.oid, 'UPDATE') AS can_update,
        has_table_privilege(tr.rolname, obj.oid, 'DELETE') AS can_delete,
        has_table_privilege(tr.rolname, obj.oid, 'TRUNCATE') AS can_truncate,
        COALESCE(ts.enabled_trigger_count, 0) AS active_trigger_count,
        COALESCE(ts.trigger_names, 'None') AS active_protection_triggers
    FROM target_roles tr
    CROSS JOIN target_objects obj
    LEFT JOIN trigger_summary ts ON ts.tgrelid = obj.oid
)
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
    CASE
        WHEN object_name = 'audit_logs'
             AND role_name = 'hotel_app_writer'
             AND can_select AND can_insert
             AND NOT can_update AND NOT can_delete AND NOT can_truncate
             AND active_protection_triggers LIKE '%trg_prevent_audit_tampering%'
            THEN 'COMPLIANT (Immutable Append-Only + Trigger)'
        WHEN role_name = 'hotel_auditor_readonly'
             AND can_select
             AND NOT can_insert AND NOT can_update AND NOT can_delete AND NOT can_truncate
            THEN 'COMPLIANT (Strict Read-Only SoD)'
        WHEN role_name = 'hotel_app_writer'
             AND object_name IN ('transactions', 'transaction_lines')
             AND can_select AND can_insert AND NOT can_delete
            THEN 'COMPLIANT (Segregated Write)'
        WHEN role_name = 'hotel_app_writer'
             AND object_name = 'inventory_stock'
             AND can_select AND can_update AND NOT can_delete
            THEN 'COMPLIANT (Controlled Stock Sync)'
        WHEN role_name = 'hotel_app_writer'
             AND object_type IN ('VIEW', 'MATERIALIZED VIEW')
             AND NOT can_insert AND NOT can_update AND NOT can_delete
            THEN 'COMPLIANT (Read/Restricted)'
        ELSE 'REVIEW_REQUIRED'
    END AS sod_compliance_status
FROM matrix
ORDER BY
    CASE object_name
        WHEN 'audit_logs' THEN 1
        WHEN 'transactions' THEN 2
        WHEN 'transaction_lines' THEN 3
        WHEN 'inventory_stock' THEN 4
        ELSE 5
    END,
    role_name;


-- Grant read access on the new governance view to auditor role
GRANT SELECT ON v_security_governance_status TO hotel_auditor_readonly;
