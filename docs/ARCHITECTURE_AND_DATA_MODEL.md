# Architecture and data model

> Generated from live PostgreSQL `information_schema`, `pg_trigger`,
> `v_security_governance_status`, and `accounting_periods` reads.
> No schema or business data was changed.

## Live relational model

```mermaid
erDiagram
    accounting_periods {
        int period_id PK
    }
    alert_outbox {
        int alert_id PK
    }
    audit_case_resolutions {
        int case_id PK
        int log_id FK
    }
    audit_logs {
        bigint log_id PK
        int item_id FK
        bigint transaction_id FK
    }
    etl_quarantine_logs {
        int quarantine_id PK
    }
    gl_journal_entries {
        int journal_id PK
    }
    inventory_stock {
        bigint stock_id PK
        int item_id FK
        int warehouse_id FK
    }
    item_categories {
        smallint category_id PK
    }
    item_suppliers {
        int item_supplier_id PK
        int item_id FK
        int supplier_id FK
    }
    items {
        int item_id PK
        smallint category_id FK
    }
    locations {
        int location_id PK
    }
    physical_counts {
        bigint count_id PK
        int counted_by FK
        int item_id FK
        int verified_by FK
        int warehouse_id FK
    }
    suppliers {
        int supplier_id PK
    }
    transaction_lines {
        bigint line_id PK
        int item_id FK
        bigint txn_id FK
    }
    transactions {
        bigint txn_id PK
        int location_id FK
        int supplier_id FK
        int user_id FK
        int warehouse_id FK
    }
    users {
        int user_id PK
        int location_id FK
    }
    warehouses {
        int warehouse_id PK
        int location_id FK
    }
    audit_logs ||--o{ audit_case_resolutions : "log_id to log_id"
    items ||--o{ audit_logs : "item_id to item_id"
    transactions ||--o{ audit_logs : "transaction_id to txn_id"
    items ||--o{ inventory_stock : "item_id to item_id"
    warehouses ||--o{ inventory_stock : "warehouse_id to warehouse_id"
    items ||--o{ item_suppliers : "item_id to item_id"
    suppliers ||--o{ item_suppliers : "supplier_id to supplier_id"
    item_categories ||--o{ items : "category_id to category_id"
    users ||--o{ physical_counts : "counted_by to user_id"
    items ||--o{ physical_counts : "item_id to item_id"
    users ||--o{ physical_counts : "verified_by to user_id"
    warehouses ||--o{ physical_counts : "warehouse_id to warehouse_id"
    items ||--o{ transaction_lines : "item_id to item_id"
    transactions ||--o{ transaction_lines : "txn_id to txn_id"
    locations ||--o{ transactions : "location_id to location_id"
    suppliers ||--o{ transactions : "supplier_id to supplier_id"
    users ||--o{ transactions : "user_id to user_id"
    warehouses ||--o{ transactions : "warehouse_id to warehouse_id"
    locations ||--o{ users : "location_id to location_id"
    locations ||--o{ warehouses : "location_id to location_id"
```

### Tables seen live

- `accounting_periods`
- `alert_outbox`
- `audit_case_resolutions`
- `audit_logs`
- `etl_quarantine_logs`
- `gl_journal_entries`
- `inventory_stock`
- `item_categories`
- `item_suppliers`
- `items`
- `locations`
- `physical_counts`
- `suppliers`
- `transaction_lines`
- `transactions`
- `users`
- `warehouses`

The model includes the operational inventory relations plus live tables such as `audit_case_resolutions`, `gl_journal_entries`, `accounting_periods`, `etl_quarantine_logs`, and `alert_outbox`. The ERD shows catalog-confirmed PK/FK columns; tables without catalog FKs remain standalone rather than implying links.

## Trigger execution order observed live

PostgreSQL orders same-event triggers alphabetically by name. `BEFORE` events run before `AFTER` events; the `trg_00_` prefix makes the fiscal lock visibly first among the transaction insert triggers, so a closed-period insert is rejected before anomaly logging or stock effects.

| Table | Trigger | Enabled | Definition |
|---|---|---:|---|
| `accounting_periods` | `trg_audit_period_status_change` | `O` | `CREATE TRIGGER trg_audit_period_status_change AFTER UPDATE OF period_status ON public.accounting_periods FOR EACH ROW EXECUTE FUNCTION fn_audit_period_status_change()` |
| `audit_case_resolutions` | `trg_track_case_history` | `O` | `CREATE TRIGGER trg_track_case_history BEFORE INSERT OR UPDATE ON public.audit_case_resolutions FOR EACH ROW EXECUTE FUNCTION fn_track_case_resolution_history()` |
| `audit_logs` | `trg_audit_log_hash_chain` | `O` | `CREATE TRIGGER trg_audit_log_hash_chain BEFORE INSERT ON public.audit_logs FOR EACH ROW EXECUTE FUNCTION fn_audit_log_hash_chain()` |
| `audit_logs` | `trg_prevent_audit_tampering` | `O` | `CREATE TRIGGER trg_prevent_audit_tampering BEFORE DELETE OR UPDATE ON public.audit_logs FOR EACH ROW EXECUTE FUNCTION fn_prevent_audit_tampering()` |
| `transactions` | `trg_00_enforce_fiscal_period_lock` | `O` | `CREATE TRIGGER trg_00_enforce_fiscal_period_lock BEFORE INSERT ON public.transactions FOR EACH ROW EXECUTE FUNCTION fn_enforce_fiscal_period_lock()` |
| `transactions` | `trg_audit_anomaly_check` | `O` | `CREATE TRIGGER trg_audit_anomaly_check AFTER INSERT ON public.transactions FOR EACH ROW EXECUTE FUNCTION fn_audit_anomaly_detector()` |
| `transactions` | `trg_auto_deduct_stock` | `O` | `CREATE TRIGGER trg_auto_deduct_stock AFTER INSERT ON public.transactions FOR EACH ROW EXECUTE FUNCTION fn_auto_deduct_stock_header()` |

The `accounting_periods` audit trigger runs after status updates; `audit_case_resolutions` uses its history trigger before insert/update. The `audit_logs` hash-chain trigger handles insert and its tamper guard blocks update/delete.

## Live RBAC governance matrix

`v_security_governance_status` returned 16 rows at generation time.

| Role | Object | SELECT | INSERT | UPDATE | DELETE | TRUNCATE | Protection | SoD status |
|---|---|---:|---:|---:|---:|---:|---|---|
| `hotel_app_writer` | `audit_logs` (BASE TABLE) | yes | yes | no | no | no | trg_audit_log_hash_chain, trg_prevent_audit_tampering | COMPLIANT (Immutable Append-Only + Trigger) |
| `hotel_app_writer` | `inventory_stock` (BASE TABLE) | yes | no | yes | no | no | None | COMPLIANT (Controlled Stock Sync) |
| `hotel_app_writer` | `mv_executive_kpi_cache` (MATERIALIZED VIEW) | no | no | no | no | no | None | COMPLIANT (Read/Restricted) |
| `hotel_app_writer` | `transaction_lines` (BASE TABLE) | yes | yes | no | no | no | trg_auto_deduct_stock | COMPLIANT (Segregated Write) |
| `hotel_app_writer` | `transactions` (BASE TABLE) | yes | yes | no | no | no | trg_00_enforce_fiscal_period_lock, trg_audit_anomaly_check, trg_auto_deduct_stock | COMPLIANT (Segregated Write) |
| `hotel_app_writer` | `v_audit_summary` (VIEW) | no | no | no | no | no | None | COMPLIANT (Read/Restricted) |
| `hotel_app_writer` | `v_clean_reorder_recommendation` (VIEW) | no | no | no | no | no | None | COMPLIANT (Read/Restricted) |
| `hotel_app_writer` | `v_department_staff_risk` (VIEW) | no | no | no | no | no | None | COMPLIANT (Read/Restricted) |
| `hotel_auditor_readonly` | `audit_logs` (BASE TABLE) | yes | no | no | no | no | trg_audit_log_hash_chain, trg_prevent_audit_tampering | COMPLIANT (Strict Read-Only SoD) |
| `hotel_auditor_readonly` | `inventory_stock` (BASE TABLE) | yes | no | no | no | no | None | COMPLIANT (Strict Read-Only SoD) |
| `hotel_auditor_readonly` | `mv_executive_kpi_cache` (MATERIALIZED VIEW) | yes | no | no | no | no | None | COMPLIANT (Strict Read-Only SoD) |
| `hotel_auditor_readonly` | `transaction_lines` (BASE TABLE) | yes | no | no | no | no | trg_auto_deduct_stock | COMPLIANT (Strict Read-Only SoD) |
| `hotel_auditor_readonly` | `transactions` (BASE TABLE) | yes | no | no | no | no | trg_00_enforce_fiscal_period_lock, trg_audit_anomaly_check, trg_auto_deduct_stock | COMPLIANT (Strict Read-Only SoD) |
| `hotel_auditor_readonly` | `v_audit_summary` (VIEW) | yes | no | no | no | no | None | COMPLIANT (Strict Read-Only SoD) |
| `hotel_auditor_readonly` | `v_clean_reorder_recommendation` (VIEW) | yes | no | no | no | no | None | COMPLIANT (Strict Read-Only SoD) |
| `hotel_auditor_readonly` | `v_department_staff_risk` (VIEW) | yes | no | no | no | no | None | COMPLIANT (Strict Read-Only SoD) |

The live governance view does not currently return a `hotel_audit_investigator` row; that role's grants are defined in `13_case_management.sql` and are not represented in this view's current scope.

## Fiscal period state observed live

| Period | Status |
|---|---|
| `2026-04` | CLOSED |
| `2026-05` | CLOSED |
| `2026-06` | CLOSED |
| `2026-07` | CLOSED |
| `2026-08` | OPEN |
| `2026-09` | OPEN |
| `2026-10` | OPEN |
| `2026-11` | OPEN |
| `2026-12` | OPEN |

## USALI double-entry flow

Each positive adjustment amount is emitted as a debit/credit pair. Current mapping from `analytics/gl_exporter.py`:

| Debit | Credit | Use |
|---:|---:|---|
| 5210 | 1310 | Phantom-return / physical-shrinkage write-off against inventory asset |
| 1240 | 5110 | Internal fraud claim receivable against departmental consumption cost |
| 1240 | 2110 | Vendor overpayment receivable/claim against AP holdback |
| 1010 | 1240 | Verified cash restitution against recovery receivable |

The exporter asserts trial-balance parity before replacing the target batch; all generated lines share the requested batch reference and are regenerated idempotently.

Period statuses are live database state at generation time, not deployment defaults.
