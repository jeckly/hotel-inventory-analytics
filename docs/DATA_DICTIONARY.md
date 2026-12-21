# Live PostgreSQL Data Dictionary

- **Database:** `inventory_db`
- **Generated (UTC):** `2026-12-21T06:45:09.841454+00:00`
- **Source:** live `information_schema`, `pg_constraint`, `pg_views`, and `pg_matviews` catalog queries.
- **Access:** read-only transaction; row counts are live `COUNT(*)` snapshots.

Descriptions are concise business labels; catalog-derived names, types, nullability, defaults, keys, and row counts are live.

## `accounting_periods` — BASE TABLE

- **Rows at generation:** 9
- **Description:** Fiscal period dates, close state, and controller metadata.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| period_id | integer | NO | nextval('accounting_periods_period_id_seq'::regclass) | PK |
| period_code | character varying | NO | — |  |
| period_start | date | NO | — |  |
| period_end | date | NO | — |  |
| period_status | character varying | NO | — |  |
| closed_by | character varying | YES | — |  |
| closed_at | timestamp with time zone | YES | — |  |

## `alert_outbox` — BASE TABLE

- **Rows at generation:** 5
- **Description:** Queued operational alert messages and delivery state.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| alert_id | integer | NO | nextval('alert_outbox_alert_id_seq'::regclass) | PK |
| created_at | timestamp with time zone | YES | now() |  |
| channel | character varying | NO | — |  |
| severity | character varying | NO | — |  |
| subject | text | NO | — |  |
| message_body | text | NO | — |  |
| payload_json | jsonb | NO | '{}'::jsonb |  |
| delivery_status | character varying | NO | 'QUEUED'::character varying |  |

## `audit_case_resolutions` — BASE TABLE

- **Rows at generation:** 16
- **Description:** Mutable case workflow state kept separate from immutable audit evidence.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| case_id | integer | NO | nextval('audit_case_resolutions_case_id_seq'::regclass) | PK |
| log_id | integer | NO | — | FK → `audit_logs.log_id` |
| assigned_auditor | character varying | NO | — |  |
| case_status | character varying | NO | 'OPEN'::character varying |  |
| hr_action_taken | text | YES | — |  |
| recovered_amount_eur | numeric | YES | 0.00 |  |
| resolution_history | jsonb | NO | '[]'::jsonb |  |
| created_at | timestamp with time zone | NO | now() |  |
| updated_at | timestamp with time zone | NO | now() |  |

## `audit_logs` — BASE TABLE

- **Rows at generation:** 1,036
- **Description:** Append-only anomaly evidence with SHA-256 chain fields.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| log_id | bigint | NO | nextval('audit_logs_log_id_seq'::regclass) | PK |
| transaction_id | bigint | YES | — | FK → `transactions.txn_id` |
| item_id | integer | YES | — | FK → `items.item_id` |
| flag_type | character varying | NO | — |  |
| discrepancy_amount | numeric | NO | — |  |
| discrepancy_unit | character varying | YES | 'UNITS'::character varying |  |
| severity_level | character varying | YES | 'HIGH'::character varying |  |
| details | text | YES | — |  |
| log_timestamp | timestamp without time zone | NO | CURRENT_TIMESTAMP |  |
| prev_hash | character varying | YES | — |  |
| row_hash | character varying | YES | — |  |

## `etl_quarantine_logs` — BASE TABLE

- **Rows at generation:** 9
- **Description:** Rejected ingestion records retained for review and replay.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| quarantine_id | integer | NO | nextval('etl_quarantine_logs_quarantine_id_seq'::regclass) | PK |
| batch_id | character varying | NO | — |  |
| source_system | character varying | NO | 'POS_ERP_SYNC'::character varying |  |
| row_index | integer | NO | — |  |
| raw_payload | jsonb | NO | — |  |
| rejection_reason | text | NO | — |  |
| quarantined_at | timestamp with time zone | NO | now() |  |

## `gl_journal_entries` — BASE TABLE

- **Rows at generation:** 24
- **Description:** Balanced USALI adjustment journal lines by batch, property, and account.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| journal_id | integer | NO | nextval('gl_journal_entries_journal_id_seq'::regclass) | PK |
| batch_ref | character varying | NO | — |  |
| posting_date | date | NO | — |  |
| period_code | character varying | NO | — |  |
| property_location | character varying | NO | — |  |
| account_code | character varying | NO | — |  |
| account_name | character varying | NO | — |  |
| debit_eur | numeric | NO | 0.00 |  |
| credit_eur | numeric | NO | 0.00 |  |
| source_reference | character varying | YES | — |  |
| narration | text | YES | — |  |
| created_at | timestamp with time zone | NO | now() |  |

## `inventory_stock` — BASE TABLE

- **Rows at generation:** 165
- **Description:** Current on-hand and reserved quantities by item, warehouse, and batch.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| stock_id | bigint | NO | nextval('inventory_stock_stock_id_seq'::regclass) | PK |
| item_id | integer | NO | — | FK → `items.item_id` |
| warehouse_id | integer | NO | — | FK → `warehouses.warehouse_id` |
| batch_no | character varying | YES | — |  |
| qty_on_hand | integer | NO | 0 |  |
| qty_reserved | integer | NO | 0 |  |
| expiry_date | date | YES | — |  |
| rack_location | character varying | YES | — |  |
| last_counted | timestamp without time zone | YES | — |  |
| updated_at | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |

## `item_categories` — BASE TABLE

- **Rows at generation:** 3
- **Description:** Controlled product category lookup.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| category_id | smallint | NO | nextval('item_categories_category_id_seq'::regclass) | PK |
| category_name | character varying | NO | — |  |
| description | text | YES | — |  |

## `item_suppliers` — BASE TABLE

- **Rows at generation:** 77
- **Description:** Item-to-supplier relationship and last purchase terms.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| item_supplier_id | integer | NO | nextval('item_suppliers_item_supplier_id_seq'::regclass) | PK |
| item_id | integer | NO | — | FK → `items.item_id` |
| supplier_id | integer | NO | — | FK → `suppliers.supplier_id` |
| last_purchase_price | numeric | YES | — |  |
| last_supply_date | date | YES | — |  |
| is_preferred | boolean | YES | false |  |

## `items` — BASE TABLE

- **Rows at generation:** 40
- **Description:** Inventory product catalog and unit/cost attributes.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| item_id | integer | NO | nextval('items_item_id_seq'::regclass) | PK |
| category_id | smallint | NO | — | FK → `item_categories.category_id` |
| item_code | character varying | NO | — |  |
| item_name | character varying | NO | — |  |
| brand | character varying | YES | — |  |
| purchase_uom | character varying | NO | — |  |
| usage_uom | character varying | NO | — |  |
| conversion_factor | numeric | NO | 1 |  |
| unit_cost | numeric | YES | 0 |  |
| selling_price | numeric | YES | — |  |
| reorder_point | integer | YES | 0 |  |
| is_hazardous | boolean | YES | false |  |
| is_active | boolean | YES | true |  |
| created_at | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |
| updated_at | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |

## `locations` — BASE TABLE

- **Rows at generation:** 4
- **Description:** Hotels, facilities, and operational sites.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| location_id | integer | NO | nextval('locations_location_id_seq'::regclass) | PK |
| location_name | character varying | NO | — |  |
| location_type | character varying | NO | — |  |
| address | text | YES | — |  |
| city | character varying | YES | — |  |
| country | character varying | YES | 'Germany'::character varying |  |
| created_at | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |

## `physical_counts` — BASE TABLE

- **Rows at generation:** 14
- **Description:** Physical inventory count sessions and reconciliation metadata.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| count_id | bigint | NO | nextval('physical_counts_count_id_seq'::regclass) | PK |
| count_date | date | NO | — |  |
| warehouse_id | integer | NO | — | FK → `warehouses.warehouse_id` |
| item_id | integer | NO | — | FK → `items.item_id` |
| batch_no | character varying | YES | — |  |
| system_qty | integer | YES | 0 |  |
| physical_qty | integer | NO | — |  |
| discrepancy_qty | integer | YES | 0 |  |
| discrepancy_value | numeric | YES | 0.00 |  |
| reconciliation_status | character varying | YES | 'PENDING'::character varying |  |
| counted_by | integer | YES | — | FK → `users.user_id` |
| verified_by | integer | YES | — | FK → `users.user_id` |
| remarks | text | YES | — |  |
| created_at | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |
| reconciled_at | timestamp without time zone | YES | — |  |

## `suppliers` — BASE TABLE

- **Rows at generation:** 12
- **Description:** Vendor contacts, status, and lead-time reference data.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| supplier_id | integer | NO | nextval('suppliers_supplier_id_seq'::regclass) | PK |
| supplier_name | character varying | NO | — |  |
| contact_person | character varying | YES | — |  |
| phone | character varying | YES | — |  |
| email | character varying | YES | — |  |
| address | text | YES | — |  |
| city | character varying | YES | — |  |
| country | character varying | YES | 'Germany'::character varying |  |
| lead_time_days | smallint | YES | 0 |  |
| is_active | boolean | YES | true |  |
| created_at | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |

## `transaction_lines` — BASE TABLE

- **Rows at generation:** 4,278
- **Description:** Itemized quantities, prices, and batches for each movement.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| line_id | bigint | NO | nextval('transaction_lines_line_id_seq'::regclass) | PK |
| txn_id | bigint | NO | — | FK → `transactions.txn_id` |
| item_id | integer | NO | — | FK → `items.item_id` |
| quantity | integer | NO | — |  |
| uom | character varying | NO | — |  |
| unit_price | numeric | YES | 0 |  |
| batch_no | character varying | YES | — |  |
| expiry_date | date | YES | — |  |
| room_number | character varying | YES | — |  |
| remarks | text | YES | — |  |

## `transactions` — BASE TABLE

- **Rows at generation:** 818
- **Description:** Inventory movement headers, references, dates, and actors.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| txn_id | bigint | NO | nextval('transactions_txn_id_seq'::regclass) | PK |
| txn_type | character varying | NO | — |  |
| location_id | integer | NO | — | FK → `locations.location_id` |
| warehouse_id | integer | YES | — | FK → `warehouses.warehouse_id` |
| supplier_id | integer | YES | — | FK → `suppliers.supplier_id` |
| user_id | integer | NO | — | FK → `users.user_id` |
| reference_no | character varying | YES | — |  |
| department_requestor | character varying | YES | — |  |
| txn_date | timestamp without time zone | NO | CURRENT_TIMESTAMP |  |
| remarks | text | YES | — |  |
| created_at | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |

## `users` — BASE TABLE

- **Rows at generation:** 20
- **Description:** Application users and assigned operational roles.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| user_id | integer | NO | nextval('users_user_id_seq'::regclass) | PK |
| full_name | character varying | NO | — |  |
| role | character varying | NO | — |  |
| location_id | integer | YES | — | FK → `locations.location_id` |
| is_active | boolean | YES | true |  |
| created_at | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |

## `warehouses` — BASE TABLE

- **Rows at generation:** 8
- **Description:** Storage areas associated with operational locations.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| warehouse_id | integer | NO | nextval('warehouses_warehouse_id_seq'::regclass) | PK |
| location_id | integer | NO | — | FK → `locations.location_id` |
| warehouse_name | character varying | NO | — |  |
| zone | character varying | YES | — |  |
| created_at | timestamp without time zone | YES | CURRENT_TIMESTAMP |  |

## `mv_executive_kpi_cache` — MATERIALIZED VIEW

- **Rows at generation:** 6
- **Description:** Materialized executive anomaly KPIs refreshed from the live ledger.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| *(no visible columns)* | — | — | — | — |

## `v_audit_summary` — VIEW

- **Rows at generation:** 6
- **Description:** Anomaly totals and estimated impact grouped by type and severity.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| flag_type | character varying | YES | — |  |
| severity_level | character varying | YES | — |  |
| total_incidents | bigint | YES | — |  |
| total_discrepancy_units | numeric | YES | — |  |
| estimated_financial_impact_eur | numeric | YES | — |  |
| first_incident_date | date | YES | — |  |
| latest_incident_date | date | YES | — |  |

## `v_case_resolution_summary` — VIEW

- **Rows at generation:** 4
- **Description:** Case exposure, recovery, and resolution rates by status.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| case_status | character varying | YES | — |  |
| total_cases | bigint | YES | — |  |
| total_exposure_eur | numeric | YES | — |  |
| total_recovered_eur | numeric | YES | — |  |
| recovery_rate_pct | numeric | YES | — |  |

## `v_clean_reorder_recommendation` — VIEW

- **Rows at generation:** 40
- **Description:** Reorder guidance excluding flagged hoarding demand.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| item_id | integer | YES | — |  |
| item_code | character varying | YES | — |  |
| item_name | character varying | YES | — |  |
| category_name | character varying | YES | — |  |
| usage_uom | character varying | YES | — |  |
| unit_cost_eur | numeric | YES | — |  |
| lead_time_days | integer | YES | — |  |
| raw_total_consumed_qty | integer | YES | — |  |
| clean_total_consumed_qty | integer | YES | — |  |
| clean_avg_daily_usage | numeric | YES | — |  |
| clean_avg_monthly_usage | numeric | YES | — |  |
| legacy_reorder_point | integer | YES | — |  |
| clean_safety_stock | integer | YES | — |  |
| clean_reorder_point | integer | YES | — |  |
| current_qty_on_hand | integer | YES | — |  |
| estimated_days_of_supply | numeric | YES | — |  |
| stock_status | text | YES | — |  |
| suggested_order_qty | integer | YES | — |  |

## `v_department_staff_risk` — VIEW

- **Rows at generation:** 20
- **Description:** Staff risk scores and anomaly evidence aggregates.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| user_id | integer | YES | — |  |
| staff_name | character varying | YES | — |  |
| staff_role | character varying | YES | — |  |
| property_location | character varying | YES | — |  |
| departments_involved | text | YES | — |  |
| phantom_return_incidents | integer | YES | — |  |
| hoarding_alert_incidents | integer | YES | — |  |
| total_anomaly_incidents | integer | YES | — |  |
| total_discrepancy_units | numeric | YES | — |  |
| total_financial_loss_eur | numeric | YES | — |  |
| risk_score | numeric | YES | — |  |
| risk_category | text | YES | — |  |

## `v_procurement_price_anomalies` — VIEW

- **Rows at generation:** 549
- **Description:** Historical-median price creep, split-voucher, and match exceptions.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| line_id | bigint | YES | — |  |
| txn_id | bigint | YES | — |  |
| reference_no | character varying | YES | — |  |
| txn_date | timestamp without time zone | YES | — |  |
| user_id | integer | YES | — |  |
| buyer_name | character varying | YES | — |  |
| item_id | integer | YES | — |  |
| item_name | character varying | YES | — |  |
| quantity | integer | YES | — |  |
| unit_price | numeric | YES | — |  |
| median_unit_price | double precision | YES | — |  |
| price_deviation_pct | numeric | YES | — |  |
| daily_voucher_count | bigint | YES | — |  |
| daily_total_eur | numeric | YES | — |  |
| estimated_overpayment_eur | numeric | YES | — |  |
| anomaly_category | text | YES | — |  |
| procurement_risk_level | text | YES | — |  |
| has_3way_match_variance | boolean | YES | — |  |
| remarks | text | YES | — |  |

## `v_property_benchmark_scorecard` — VIEW

- **Rows at generation:** 4
- **Description:** Cross-property leakage, recovery, and governance comparisons.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| property_location | character varying | YES | — |  |
| total_issued_eur | numeric | YES | — |  |
| outbound_leakage_eur | numeric | YES | — |  |
| inbound_overpayment_eur | numeric | YES | — |  |
| total_leakage_eur | numeric | YES | — |  |
| leakage_rate_pct | numeric | YES | — |  |
| critical_staff_count | integer | YES | — |  |
| recovered_eur | numeric | YES | — |  |
| governance_grade | text | YES | — |  |

## `v_security_governance_status` — VIEW

- **Rows at generation:** 16
- **Description:** Live role privileges and protection-trigger compliance.

| Column | PostgreSQL type | Nullable | Default | Key |
|---|---|---|---|---|
| role_name | name | YES | — |  |
| object_name | name | YES | — |  |
| object_type | text | YES | — |  |
| can_select | boolean | YES | — |  |
| can_insert | boolean | YES | — |  |
| can_update | boolean | YES | — |  |
| can_delete | boolean | YES | — |  |
| can_truncate | boolean | YES | — |  |
| active_trigger_count | integer | YES | — |  |
| active_protection_triggers | text | YES | — |  |
| sod_compliance_status | text | YES | — |  |
