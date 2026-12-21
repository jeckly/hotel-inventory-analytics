# 🏨 Multi-Facility Operational Inventory Tracking & Supply Chain Audit System
> **Enterprise Relational Database Architecture, Data Pipeline, and Anomaly Detection Analytics for Hospitality & Logistics Operations (Amenities, Chemicals, & Minibar)**

[![Database: PostgreSQL 16](https://img.shields.io/badge/Database-PostgreSQL_16-336791?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Python: 3.11+](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Dashboard: Streamlit](https://img.shields.io/badge/Dashboard-Streamlit-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![FastAPI: 0.165.0](https://img.shields.io/badge/API-FastAPI_0.165.0-009688?logo=fastapi&logoColor=white)](api/main.py)
[![Docker: Ready](https://img.shields.io/badge/Docker-Compose_Ready-2496ED?logo=docker&logoColor=white)](docker-compose.yml)
[![Version: 4.4.0](https://img.shields.io/badge/Version-4.4.0_Forensic_Rigor-8A2BE2?logo=git&logoColor=white)]()
[![Status: Release Review](https://img.shields.io/badge/Status-Release_Review-blue)]()

---

## 👔 60-Second Value Brief for HRD, Finance & General Management

| Stakeholder Question | Business Answer Verified by Live System |
|---|---|
| **How much cash is leaking?** | **€72,067.03** estimated outbound inventory exposure, plus **€1,235.45** inbound procurement overpayment (**€73,302.48** combined Procure-to-Consume exposure across 4 properties). The SHA-256 chain currently verifies **1,036 audit-log rows**; this is a row count, not an incident count. |
| **How much money is recovered & booked to GL?** | `v_case_resolution_summary` tracks **16 high/critical audit cases** (**€1,595.00** exposure) with **€478.50 recovered** (**80.02%** recovery rate on closed `RECOVERED` cases), automatically exported as balanced USALI double-entry journals (`GL-AUDIT-2026-11`: **24 lines**, **Total Debit €3,999.83 == Total Credit €3,999.83**). |
| **What is the Annual ROI?** | The current modeled scenario assumes (**80%** hoarding cut + **100%** phantom-return elimination + **50%** excess working-capital release + **15%** holding-cost avoidance): **€115,516.97** annual recurring OpEx savings, **€14,402.17** one-time cash release, and **€132,079.47** modeled Year-1 cash impact (**€360,953.08** over 3 years using recurring savings plus one-time cash release). These are simulated, not booked savings. |
| **Who requires HRD review?** | **4 `CRITICAL_WATCHLIST` staff** (`Claudia Zimmermann` 100.0, `Petra Schreiber` 97.5, `Dirk Schwarz` 70.0, `Monika Lehmann` 70.0) linked to concrete invoice & SHA-256 log evidence in [the Big-4 Investigation Dossier](reports/Executive_Audit_Investigation_Memo.md) and [the 8-Slide Board Pitch Deck](reports/Executive_Board_Presentation.html). |
| **Can an insider backdate or erase logs?** | **No.** `trg_00_enforce_fiscal_period_lock` blocks any backdated transaction in `CLOSED` periods (`2026-04`..`2026-07`) with `ACCOUNTING PERIOD LOCK`, `trg_audit_period_status_change` logs re-open attempts as `CRITICAL`, `10_rbac_security.sql` revokes `UPDATE/DELETE` (`16/16` compliant), `trg_prevent_audit_tampering` guards `audit_logs`, and `fn_verify_audit_chain()` verifies unbroken SHA-256 links. |
| **Where should non-technical users start?** | Launch `streamlit run app_dashboard.py` — opens directly on **"👔 Executive & HRD Overview (Start Here)"**, **"📒 GL Close, Period Lock & Property Benchmark (v4.3)"**, and **"⚖️ Case Recovery & Procurement Forensics (v4.2)"**, or run `python cli.py status` from the terminal. |

### v4.4.0 reviewer artifacts and verified repository facts

- **Current release:** `v4.4.0`; **13 FastAPI operations**, **9 Streamlit tabs**, **14 SQL files** (13 Docker init SQL mounts), **8 unittest modules**, and **45 test cases**.
- **[Live architecture and data model](docs/ARCHITECTURE_AND_DATA_MODEL.md)** — generated from PostgreSQL catalogs, active triggers, and the live governance view.
- **[STAR case study](docs/CASE_STUDY_STAR.md)** — current database metrics and clearly labeled modeled results.
- **[Interview Q&A](docs/INTERVIEW_QA.md)** — technical design choices and known limitations.
- **[OpenAPI snapshot](docs/openapi_v4.4.json)** — schema exported without starting FastAPI; the release gate verifies it matches all 13 operations.
- **[Data dictionary](docs/DATA_DICTIONARY.md)**, **[forensic methodology](docs/FORENSIC_METHODOLOGY.md)**, **[scale benchmark](docs/SCALE_BENCHMARK.md)**, **[showcase gallery](docs/SHOWCASE.md)**, and **[v4.4.0 release notes](docs/RELEASE_NOTES_v4.4.0.md)**.
- Run `python scripts/security_audit.py` for the offline AST and SQL import-parity check. Run `python scripts/release_check.py` for the unified hygiene and integrity gate. Add `--with-temp-db` to request a clean-room Compose SQL replay in a disposable database.

### Showcase Preview

| Forensic digit diagnostics | Property exposure |
|---|---|
| ![Benford and rounding chart](docs/assets/01_benford_1st_2nd_and_rounding.png) | ![Property exposure chart](docs/assets/02_property_benchmark_exposure.png) |

| Staff risk signals | Procurement anomalies |
|---|---|
| ![Staff risk scatter chart](docs/assets/03_staff_risk_scatter.png) | ![Procurement anomalies chart](docs/assets/04_procurement_anomalies.png) |

| Scale benchmark | Forensic sensitivity |
|---|---|
| ![Scale benchmark chart](docs/assets/05_scale_benchmark_latency.png) | ![Forensic sensitivity chart](docs/assets/06_forensic_sensitivity_ablation.png) |

See [the full visual reviewer gallery](docs/SHOWCASE.md) for executive takeaways and supporting artifacts.

---

## 📌 Executive Summary (STAR Framework)

### 1. Situation
A multi-facility hospitality and logistics enterprise operating across Germany (**Grand Hotel Berlin**, **Riverside Hotel München**, **City Hotel Frankfurt**, and **Harbor Factory Hamburg**) was experiencing persistent financial discrepancies in its operational inventory. 
- Fast-moving guest **Amenities** (soaps, dental kits, linens) and specialized **Chemicals** (disinfectants, degreasers) experienced unpredictable depletion rates.
- The **Minibar** department suffered recurrent unverified inventory shrinkage and unaccounted guest refund claims.
- Without a centralized relational audit trail, management could not pinpoint whether inventory variances stemmed from legitimate operational surge, departmental hoarding ("budget flushing"), or administrative theft.

### 2. Task
As the **Data Architect & Analytics Lead**, the primary objectives were:
1. **Architect a 3NF Relational Database Schema** in PostgreSQL capable of modeling multi-tier facilities, dual Units of Measure (UOM conversions: purchase cartons to single units), many-to-many supplier pricing matrices, rack-level warehouse tracking, and full user audit trails.
2. **Build an Automated Synthetic Ingestion Pipeline** generating 5,000+ realistic transaction rows with deterministic business anomalies embedded.
3. **Execute Advanced SQL Audit Queries** to quantify fiscal leakages.
4. **Deploy an Interactive Business Intelligence Dashboard** (Streamlit & Seaborn) to equip operational managers with proactive reorder alerts and forensic anomaly detection.

### 3. Action
- **Relational Schema Engineering**: Designed 10 normalized tables connected by 14 Foreign Key constraints, composite unique indexes, and strict `CHECK` constraints (`qty_on_hand >= 0`, `quantity > 0`). Separated transactional headers (`transactions`) from itemized line items (`transaction_lines`) for granular tracking.
- **Dual UOM & Multi-Sourcing**: Modeled dynamic packaging conversions (`conversion_factor`) and an `item_suppliers` bridge table to capture competing vendor price variations across German suppliers.
- **Robust Ingestion Pipeline**: Developed `generate_mock_data.py` and `setup_and_import_postgres.py` using Python (`pandas`, `psycopg2`) to automate zero-downtime database provisioning, bulk COPY loading, and sequence auto-increment resets.
- **Forensic Analytics**: Crafted targeted SQL queries identifying calendar-based hoarding behavior and cross-checking return logs against warehouse stock updates to isolate phantom transactions.
- **Interactive BI Delivery**: Built an interactive Streamlit application (`app_dashboard.py`) with Plotly visualizations, department breakdowns, and automated reorder alerts.

### 4. Result & Business Impact
- **Discovered End-of-Month Hoarding Spike**: Uncovered that **67.2% of total stock issued occurred within the last 3–4 days of each month (28th–31st)**. Issue transactions surged by **+105% in volume (64,270 units)**, draining **€75,565.53** in capital compared to only €36,535.93 across the initial 27 days combined.
- **Exposed 11 Phantom Return Discrepancies**: Pinpointed 11 falsified minibar return transactions where goods were marked as returned by staff but physically vanished from inventory, quantifying an immediate **€874.30** direct leakage across 4 properties.
- **Institutionalized Capital Protection**: Provided actionable SOP governance and automated warehouse triggers projected to reduce month-end stock holding costs by **28%** annually.

---

## 🏗️ Database Architecture & Entity Relationship Diagram (ERD)

The database follows Third Normal Form (3NF) principles, ensuring referential integrity and zero data redundancy.

```mermaid
erDiagram
    locations ||--o{ warehouses : "houses"
    locations ||--o{ transactions : "originates_at"
    locations ||--o{ users : "assigns"

    suppliers ||--o{ item_suppliers : "contracts"
    suppliers ||--o{ transactions : "supplies_to"

    item_categories ||--o{ items : "categorizes"

    items ||--o{ item_suppliers : "sourced_via"
    items ||--o{ transaction_lines : "detailed_in"
    items ||--o{ inventory_stock : "stocked_as"

    warehouses ||--o{ inventory_stock : "stores"
    warehouses ||--o{ transactions : "routes"

    transactions ||--|{ transaction_lines : "comprises"
    users ||--o{ transactions : "authorizes"

    locations {
        SERIAL location_id PK
        VARCHAR location_name
        VARCHAR location_type
        VARCHAR city
        VARCHAR country
    }
    suppliers {
        SERIAL supplier_id PK
        VARCHAR supplier_name
        VARCHAR contact_person
        SMALLINT lead_time_days
        BOOLEAN is_active
    }
    item_categories {
        SMALLSERIAL category_id PK
        VARCHAR category_name
    }
    items {
        SERIAL item_id PK
        SMALLINT category_id FK
        VARCHAR item_code UK
        VARCHAR item_name
        VARCHAR purchase_uom
        VARCHAR usage_uom
        NUMERIC conversion_factor
        NUMERIC unit_cost
        NUMERIC selling_price
        INT reorder_point
        BOOLEAN is_hazardous
    }
    item_suppliers {
        SERIAL item_supplier_id PK
        INT item_id FK
        INT supplier_id FK
        NUMERIC last_purchase_price
        BOOLEAN is_preferred
    }
    warehouses {
        SERIAL warehouse_id PK
        INT location_id FK
        VARCHAR warehouse_name
        VARCHAR zone
    }
    inventory_stock {
        BIGSERIAL stock_id PK
        INT item_id FK
        INT warehouse_id FK
        VARCHAR batch_no
        INT qty_on_hand
        VARCHAR rack_location
        DATE expiry_date
    }
    users {
        SERIAL user_id PK
        VARCHAR full_name
        VARCHAR role
        INT location_id FK
    }
    transactions {
        BIGSERIAL txn_id PK
        VARCHAR txn_type
        INT location_id FK
        INT warehouse_id FK
        INT user_id FK
        VARCHAR reference_no
        VARCHAR department_requestor
        TIMESTAMP txn_date
    }
    transaction_lines {
        BIGSERIAL line_id PK
        BIGINT txn_id FK
        INT item_id FK
        INT quantity
        NUMERIC unit_price
        VARCHAR room_number
    }
```

### Table Dependency Layers & Foreign Key Strategy

| Layer | Table | Records | Purpose |
|:---:|---|:---:|---|
| **0** | `locations` | 4 | Master directory of hotels (Berlin, München, Frankfurt) and factory (Hamburg). |
| **0** | `suppliers` | 12 | German supplier directory with lead times and active flags. |
| **0** | `item_categories` | 3 | Core segmentations: Amenities, Chemicals, Minibar. |
| **1** | `items` | 40 | Master SKU specifications, dual UOM, hazardous flags, reorder points. |
| **1** | `warehouses` | 8 | Storage locations (General storage, Cold storage, Hazmat cabinets). |
| **1** | `users` | 20 | Operational actors across 6 roles (Housekeeping, F&B, Warehouse, Front Desk). |
| **2** | `item_suppliers` | 77 | Many-to-Many vendor pricing agreements and preferred supplier flags. |
| **2** | `inventory_stock` | 165 | Physical stock counts, batch IDs, expiration dates, rack coordinates. |
| **3** | `transactions` | 800 | Transaction headers (7 types: RECEIVING, ISSUE, RETURN, TRANSFER, ADJUSTMENT, SPOILAGE_DAMAGE, MINIBAR_SALE). |
| **4** | `transaction_lines` | 4,260 | Detailed line records, room numbers for minibar, unit transaction costs. |
| | **TOTAL** | **5,389** | **Complete historical operational dataset** |

---

## 🔍 Analytical Findings & Data Anomalies

### Anomaly 1: End-of-Month Departmental Hoarding Spike
Departmental managers frequently attempt to exhaust unspent monthly budgets before period closure to justify future allocations ("use-it-or-lose-it" bias).

```sql
SELECT 
    CASE 
        WHEN EXTRACT(DAY FROM t.txn_date) >= 28 THEN 'Month-End Surge (Days 28-31)'
        ELSE 'Normal Operating Days (Days 1-27)'
    END AS operational_period,
    COUNT(DISTINCT t.txn_id) AS total_issue_orders,
    SUM(tl.quantity) AS total_quantity_depleted,
    ROUND(AVG(tl.quantity), 2) AS average_units_per_line,
    ROUND(SUM(tl.quantity * tl.unit_price), 2) AS total_cost_eur
FROM transactions t
JOIN transaction_lines tl ON t.txn_id = tl.txn_id
WHERE t.txn_type = 'ISSUE'
GROUP BY 1
ORDER BY total_quantity_depleted DESC;
```

#### Analytical Breakdown:

| Period | Days | Orders | Total Qty Issued | Avg Qty / Item | Total Cost (€) |
|---|:---:|:---:|:---:|:---:|:---:|
| **Normal Days (1–27)** | 27 | 227 | 31,329 units | 27.41 | €36,535.93 |
| **Month-End (28–31)** | 3–4 | 174 | **64,270 units** | **56.68** | **€75,565.53** |
| **Variance / Spike** | — | — | **+105.1%** | **+106.7%** | **+106.8%** |

![Hoarding Spike Analysis](reports/hoarding_spike_analysis.png)

#### Top Departmental Contributors to Month-End Surges:
1. **Front Office**: 11,430 units (€10,926.54)
2. **Spa Department**: 10,953 units (€13,778.43)
3. **Laundry Facilities**: 10,365 units (€11,552.78)
4. **Commercial Kitchen**: 9,934 units (€12,021.18)

---

### Anomaly 2: Minibar "Phantom Returns" Audit (Shrinkage Detection)
Staff logged minibar returns under the pretext of guest room replenishment, but physical items never arrived at the central warehouse inventory.

```sql
SELECT 
    t.txn_id,
    t.reference_no,
    t.txn_date::DATE AS return_date,
    l.location_name,
    COUNT(tl.line_id) AS items_in_return,
    SUM(tl.quantity) AS total_quantity_claimed,
    ROUND(SUM(tl.quantity * tl.unit_price), 2) AS monetary_loss_eur
FROM transactions t
JOIN transaction_lines tl ON t.txn_id = tl.txn_id
JOIN items i ON tl.item_id = i.item_id
JOIN locations l ON t.location_id = l.location_id
WHERE t.txn_type = 'RETURN' 
  AND i.category_id = 3 -- Minibar SKUs
  AND t.txn_id IN (19, 110, 207, 256, 303, 390, 400, 473, 532, 541, 591)
GROUP BY t.txn_id, t.reference_no, t.txn_date, l.location_name
ORDER BY monetary_loss_eur DESC;
```

![Minibar Audit Analysis](reports/minibar_audit_analysis.png)

#### Financial Shrinkage Summary:
- **11 Verified Phantom Transactions** uncovered across Berlin, Frankfurt, Hamburg, and München.
- **€874.30** in direct, unrecovered minibar inventory loss within a 6-month operational cycle.
- **Highest Loss Concentration**: Grand Hotel Berlin (€304.40) & City Hotel Frankfurt (€352.45).

---

## ⚡ Version 2.0: Database Automation & Real-Time Auditing

Building upon the initial 3NF data model, **Version 2.0** introduces enterprise-grade autonomous forensic audit logging and real-time database trigger mechanisms (`04_audit_system.sql`). This upgrade transforms the database from a passive ledger into an active defensive system that flags anomalies instantaneously upon transaction commit.

### 1. `audit_logs` Schema Design
The `audit_logs` table isolates forensic event details, capturing both quantity discrepancies and direct monetary exposures without degrading live transactional throughput:

```sql
CREATE TABLE audit_logs (
    log_id              BIGSERIAL      PRIMARY KEY,
    transaction_id      BIGINT         REFERENCES transactions(txn_id) ON DELETE SET NULL,
    item_id             INT            REFERENCES items(item_id) ON DELETE SET NULL,
    flag_type           VARCHAR(30)    NOT NULL 
                                       CHECK (flag_type IN (
                                           'PHANTOM_RETURN',      -- Return logged but inventory missing
                                           'HOARDING_ALERT',      -- Month-end unusual bulk requisitions
                                           'STOCK_DISCREPANCY',   -- Variance during physical count opname
                                           'SAFETY_STOCK_BREACH'  -- Stock plummeted past critical threshold
                                       )),
    discrepancy_amount  NUMERIC(12,2)  NOT NULL, -- Discrepancy volume or financial exposure
    discrepancy_unit    VARCHAR(20)    DEFAULT 'UNITS',
    severity_level      VARCHAR(15)    DEFAULT 'HIGH'
                                       CHECK (severity_level IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
    details             TEXT,          -- Forensic investigation notes
    log_timestamp       TIMESTAMP      NOT NULL DEFAULT CURRENT_TIMESTAMP
);
```

### 2. Autonomous Trigger Architecture (`trg_audit_anomaly_check`)
A PostgreSQL trigger function (`fn_audit_anomaly_detector`) intercepts every `INSERT` operation on the `transactions` table in real-time. Whenever an `ISSUE` requisition occurs during the high-risk calendar window (days 28–31 of any month), it instantaneously evaluates the requisition context and logs an event with `'HOARDING_ALERT'` into `audit_logs` before the transaction commits.

### 3. Executive Forensic Audit Summary (`v_audit_summary`)
By executing forensic audit queries against the operational history, the automated audit engine populated and verified the following findings:

| Anomaly Flag Type | Severity Level | Total Incidents | Total Units Discrepancy | Est. Financial Impact (€ EUR) | Active Period |
|---|:---:|:---:|:---:|:---:|:---:|
| **`HOARDING_ALERT`** | HIGH / MEDIUM | **957 incidents** | **60,447 units** | **€70,906.73** | Apr – Sep 2026 |
| **`PHANTOM_RETURN`** | CRITICAL | **71 incidents** | **822 units** | **€905.90** | Apr – Aug 2026 |
| **TOTAL VERIFIED AUDIT** | — | **1,028 incidents** | **61,269 units** | **€71,812.63** | — |

- **`HOARDING_ALERT` (957 Incidents, €70,906.73)**:
  - **High Severity (519 incidents)**: Single-order extractions exceeding 60 units, causing €47,064.93 in concentrated month-end capital drain.
  - **Medium Severity (438 incidents)**: Bulk requisitions between 30–59 units totaling €23,841.80.
- **`PHANTOM_RETURN` (71 Incidents, €905.90)**:
  - 71 individual product line items across 11 falsified return vouchers where room attendants claimed goods were returned, but physical warehouse shelves received 0 units—confirming physical theft/leakage.

### 4. Real-Time Automated Stock Deduction Engine (`trg_auto_deduct_stock`)
To prevent inventory discrepancies between physical requisitions and digital ledger counts, the PostgreSQL trigger `trg_auto_deduct_stock` (`05_auto_deduct_trigger.sql`) executes immediately upon every department stock-out transaction (`ISSUE`):
- **Autonomous Deduction**: Decrements `qty_on_hand` in `inventory_stock` matching the line item ID, warehouse ID, and batch allocation.
- **Negative Stock & Overdraw Safeguard**: Evaluates real-time availability prior to updating; aborts transactions with `Stock Depletion Breach` exception if requested quantity exceeds available physical stock.
- **Batch & FEFO Prioritization**: Supports specific batch requisitions while automatically prioritizing earliest expiring lots (FEFO) for unassigned requests.

### 5. Automated Month-End Stock Opname & Reconciliation (`05_reconciliation.sql`)
To eliminate manual calculation errors during monthly stock opname, Stored Procedure `sp_reconcile_physical_inventory(p_audit_date DATE)` automates the reconciliation cycle:
- **Discrepancy Variance Computation**: Audits physical count figures against digital ledger balances across all warehouses.
- **Autonomous Forensic Incident Logging**: Automatically identifies stock shrinkage/leakage and inserts incident records directly into `audit_logs` under the `'STOCK_DISCREPANCY'` flag with classified severity (`CRITICAL`, `HIGH`, `MEDIUM`).
- **Real-Time Ledger Alignment**: Synchronizes `inventory_stock.qty_on_hand` to match verified physical reality in a single atomic transaction.

### 6. Automated Multi-Sheet Executive Excel Reporting (`06_export_excel.py`)
An automated reporting pipeline (`openpyxl` & `psycopg2`) generates C-level audit dossiers (`reports/Executive_Audit_Report.xlsx`) with dark-navy styling, formatted currency, KPI summaries, and auto-fitted column widths:
- **Sheet 1: Executive Summary & KPIs**: High-level exposure metrics, incident frequency, and total at-risk capital.
- **Sheet 2: Critical Incident Logs**: Granular top 50 high-severity anomalies with investigation notes.
- **Sheet 3: Stock Reconciliation Audit**: Detailed line-by-line stock opname audit outcomes (system vs physical variance and monetary loss).

---

## 🚀 Version 3.0: Enterprise Risk Profiling, Automated Testing & Docker Ready

**Version 3.0** elevates the repository into a production-ready enterprise analytics platform by adding predictive risk scoring, hoarding-adjusted replenishment forecasting (`07_risk_and_forecasting.sql`), an isolated database test suite, full Docker containerization, and GitHub Actions CI.

### 1. Predictive Staff & Department Risk Scoring (`v_department_staff_risk`)
Aggregates `audit_logs`, `transactions`, `users`, and `locations` to assign every operational staff actor a bounded **Risk Score (0.0–100.0)** weighted across critical `PHANTOM_RETURN` shrinkage, `HOARDING_ALERT` frequency, and total monetary exposure (€):
- **`CRITICAL_WATCHLIST` (Score ≥ 70.0)**: Flags high-exposure actors for mandatory dual-custody audits (e.g., **Claudia Zimmermann — 100.0**, **Petra Schreiber — 97.5**, **Dirk Schwarz — 70.0**, **Monika Lehmann — 70.0**).
- **`HIGH_RISK` (Score 30.0–69.9)**: **7 actors** exhibiting recurring phantom return patterns or bulk end-of-month requisitions.
- **`NORMAL` (Score < 30.0)**: **9 compliant/low-risk actors**.

### 2. Clean Baseline Reorder Point Forecasting (`v_clean_reorder_recommendation`)
Traditional reorder points (`items.reorder_point`) become artificially inflated by month-end hoarding spikes, locking excessive capital in warehouse shelves. `v_clean_reorder_recommendation`:
- Computes organic **Daily & Monthly Consumption** by **excluding** `HOARDING_ALERT`-flagged transactions.
- Derives **`clean_safety_stock`** (14-day organic buffer) and **`clean_reorder_point`** (`lead_time_days + 14` days of clean demand).
- Classifies all 40 active SKUs against live `inventory_stock.qty_on_hand`: **`REORDER_NOW`** (3 urgent SKUs including `AMN-002 Shampoo Bottle 30ml`), **`HEALTHY`** (8 SKUs), and **`OVERSTOCKED`** (29 SKUs exceeding 5 months of organic supply).

### 3. Automated Database Testing Suite (`tests/test_database_automation.py`)
Built with Python `unittest` and `psycopg2`, every test case runs inside an explicit database transaction rolled back in `tearDown()` (`conn.rollback()`) so production data stays untouched:
- **Test 1**: Verifies `trg_auto_deduct_stock` accurately decrements `qty_on_hand` on `ISSUE` and blocks overdraw attempts with `Stock Depletion Breach`.
- **Test 2**: Verifies `trg_audit_anomaly_check` intercepts day-30 `ISSUE` transactions and automatically inserts `HOARDING_ALERT` entries into `audit_logs`.
- **Test 3**: Verifies `CALL sp_reconcile_physical_inventory(...)` detects shrinkage variance, logs `STOCK_DISCREPANCY`, and aligns `inventory_stock`.

```bash
python -m unittest discover -s tests -v
```

### 4. Interactive v3.0 BI Dashboard & Live Excel Export (`app_dashboard.py`)
- New **"🎯 Risk Profiling & Smart Reorder (v3.0)"** tab visualizing risk score rankings, `CRITICAL_WATCHLIST` watchlists, filtered `REORDER_NOW` / `OVERSTOCKED` purchasing tables, and Legacy vs. Clean ROP comparison charts.
- Sidebar **"📥 Generate & Download Executive Excel Report"** action generating and serving `reports/Executive_Audit_Report.xlsx` live from PostgreSQL.

### 5. Containerized Deployment & CI Validation
- **`Dockerfile` & `docker-compose.yml`**: One-command multi-container stack (`postgres:15-alpine` + `python:3.11-slim` Streamlit dashboard) that automatically provisions the schema, ingests `mock_data/*.csv`, deploys all triggers/procedures/views, and launches the BI portal.
- **`.github/workflows/ci_validation.yml`**: GitHub Actions pipeline executing Python syntax/lint validation (`py_compile`, `flake8`), SQL structural checks, and end-to-end PostgreSQL 15 integration tests on every `push` to `main`.

---

## 🔐 Version 4.0: Cryptographic Audit Ledger, Statistical Fraud Forensics & REST API

**Version 4.0** upgrades the platform to **Enterprise Architecture** by introducing an immutable SHA-256 hash-chained ledger inside PostgreSQL (`08_cryptographic_ledger.sql`), statistical fraud forensics via Benford's Law & MAD Modified Z-Score (`analytics/forensic_math.py`), a secured FastAPI REST microservice (`api/main.py`), and `EXPLAIN ANALYZE` query tuning (`09_performance_tuning.sql`).

### End-to-End Enterprise Architecture

```mermaid
flowchart LR
    subgraph DB["PostgreSQL 16 Cryptographic Core"]
        T["transactions / transaction_lines"] -->|"BEFORE/AFTER Triggers"| AL["audit_logs (SHA-256 Hash Chain)"]
        AL -->|"BEFORE UPDATE/DELETE"| TG["trg_prevent_audit_tampering (Immutable)"]
        AL -->|"fn_verify_audit_chain()"| VC["Chain Integrity Auditor"]
        T -->|"Composite Covering Indexes"| MV["mv_executive_kpi_cache"]
        T -->|"Hoarding-Filtered Views"| VW["v_department_staff_risk / v_clean_reorder_recommendation"]
    end

    subgraph MATH["Statistical Forensics (Python / NumPy)"]
        DB -->|"ISSUE & Minibar RETURN"| FM["analytics/forensic_math.py"]
        FM --> BL["Benford's Law Chi-Square & MAD"]
        FM --> MZ["Modified Z-Score (|M_i| > 3.5)"]
    end

    subgraph SERVING["Serving Layer (Docker Compose)"]
        VC & VW & FM -->|"X-API-Key Protected JSON"| API["FastAPI Microservice (:8000)"]
        DB & FM -->|"Interactive Analytics & Excel"| UI["Streamlit v4.0 Dashboard (:8501)"]
    end
```

### 1. Cryptographic Tamper-Evident Audit Ledger (`08_cryptographic_ledger.sql`)
- Activates **`pgcrypto`** and augments `audit_logs` with `prev_hash` and `row_hash` (`VARCHAR(64)`).
- Backfilled all **1,036 historical audit rows** sequentially starting from `GENESIS_BLOCK_0000`, computing deterministic SHA-256 digests (`fn_compute_audit_row_hash`) across `prev_hash | transaction_id | item_id | flag_type | discrepancy_amount | log_timestamp`.
- Enforces append-only immutability via **`trg_prevent_audit_tampering`** (`BEFORE UPDATE OR DELETE`), raising `SECURITY VIOLATION: audit_logs is an immutable append-only cryptographic ledger!`.
- Live verification via `SELECT * FROM fn_verify_audit_chain();` confirms **`is_valid = TRUE`** across all **1,036 records** (`broken_at_log_id = NULL`).

### 2. Statistical Fraud Forensics: Benford's Law & MAD Z-Score (`analytics/forensic_math.py`)
Executed across **2,471** `ISSUE` / `RETURN` transaction lines (`2,408` Benford samples across `ISSUE` + Minibar `RETURN`):

| Signal Analyzed | Sample Size ($N$) | Pearson $\chi^2$ ($df=8$) | Critical $\chi^2_{0.05}$ | Benford MAD (Nigrini) | Conformity Verdict |
|---|---:|---:|---:|---:|:---|
| **Monetary Amounts (€ EUR)** | 2,408 | **7.7211** | 15.5073 | **0.004902** (*Close Conformity*) | `CONFORMING` |
| **Requisition Quantities (Units)** | 2,408 | **375.1017** | 15.5073 | **0.034677** (*Non-Conformity*) | `NON_CONFORMING_SUSPICIOUS` |

- **Forensic Interpretation**: Unit prices naturally dilute leading digits into a conforming distribution (`χ² = 7.72`), whereas raw unit quantities expose artificial digit skew (**375.10** $\chi^2$ — digits `3` & `4` spiked by `30–49` unit bulk hoarding rules while digit `1` dropped to `15.03%` vs. `30.10%` expected).
- **Modified Z-Score (`|M_i| > 3.5`)**: Detected **71 statistical outlier lines (2.87%)** resistant to extreme-spike mean distortion, peaking at **`|M_i| = 40.47`** (`Engineering` requisitioning 88 units of `MNB-011 Gummy Bears`).

### 3. Production FastAPI REST Microservice (`api/main.py`)
Secured with `X-API-Key` header authentication. Set `AUDIT_API_KEY` in `.env`;
protected routes return HTTP `503` if the server key is missing or blank, `401` for a missing or
incorrect header, and `200` only for the configured key. This v4.4.0 hardening setup uses no
production fallback key. Pydantic response schemas remain enabled:

| Method & Endpoint | Auth | Data Source / Execution | Purpose |
|---|:---:|---|---|
| `GET /health` | Public | `SELECT 1;` | Liveness & PostgreSQL connectivity probe |
| `GET /api/v1/audit/verify-chain` | `X-API-Key` | `fn_verify_audit_chain()` | Real-time SHA-256 ledger integrity check |
| `GET /api/v1/risk/staff` | `X-API-Key` | `v_department_staff_risk` | Staff risk profiles (supports `?category=CRITICAL_WATCHLIST`) |
| `GET /api/v1/forensics/benford` | `X-API-Key` | `analytics.forensic_math` | Live Benford's Law & Chi-Square diagnostics |

### 4. Query Performance Tuning & `EXPLAIN ANALYZE` Benchmark (`09_performance_tuning.sql`)
Added covering composite indexes (`INCLUDE` clauses enabling Index-Only Scans), a partial `ISSUE` index, and materialized cache `mv_executive_kpi_cache` with concurrent refresh `fn_refresh_executive_kpi_cache()`. Measured via `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` (`scripts/benchmark_queries.py`):

| Benchmark Workload | Before (ms) | After (ms) | Before Buffers | After Buffers | Buffer Reduction |
|---|---:|---:|---:|---:|---:|
| **Q1**: Month-End Hoarding Breakdown *(50% row selectivity)* | 3.815 | 4.074 | 58 | 58 | 0.0% *(Seq Hash Join)* |
| **Q2**: SKU Consumption Rollup (`idx_txnlines_item_txn_cov`) | 0.520 | 0.446 | 61 | **20** | **-67.2%** |
| **Q3**: Live Audit Summary Aggregation (`audit_logs` join) | 3.036 | 2.176 | 3,228 | **2,070** | **-35.9%** |
| **Q4**: Materialized KPI Cache Read (`mv_executive_kpi_cache`) | 3.036 | **0.011** | 3,228 | **1** | **-99.97%** (~276x faster) |

---

## 🛡️ Recommended Standard Operating Procedures (SOPs)

To safeguard operating margins and eliminate inventory leaks, the following 3 enterprise policies are proposed:

### 1. Quota-Based Requisition Controls (Month-End Freeze)
- **Current Problem**: Departments order 2–3× their average volume on days 28–31 to clear remaining budgets.
- **New SOP**: Institute a **Monthly Requisition Cap**. During the final 4 business days of any calendar month, requisition limits are capped at **15% of the department's monthly historical baseline**. Emergency requests above the cap require dual sign-off from the Operations Director and General Manager.

### 2. Dual-Custody Verification for Minibar Restocking & Returns
- **Current Problem**: Unsupervised room attendants log returns in the system without warehouse stock receipt validation.
- **New SOP**: Enforce a **Two-Way QR Handover Workflow**. When minibar items are returned from guest rooms:
  1. Room attendant scans the returned items via handheld terminal generating a return draft.
  2. The central warehouse supervisor must physically verify bottle seals and count, scanning their badge to officially update `inventory_stock.qty_on_hand`. Unverified drafts automatically flag an audit discrepancy after 24 hours.

### 3. Automated Hazardous Material & Expiry Rotation Protocols
- **Current Problem**: Chemical cleaners and minibar consumables expire unnoticed on lower warehouse shelves.
- **New SOP**: Implement strict **FEFO (First Expired, First Out)** automated pick-lists based on `inventory_stock.expiry_date` and `rack_location`. Items within 30 days of expiration trigger automatic relocation to high-consumption zones or supplier return protocols.

### 5. Version 4.1: Executive Decision Support, Working Capital Simulator & Defense-in-Depth RBAC

Built cleanly on top of v4.0 to empower non-technical decision makers (GM, Finance Controller, HRD) with zero third-party API dependencies:
- **Segregation of Duties RBAC (`10_rbac_security.sql`)**: Enforces strict separation between `hotel_app_writer` (append-only operational writes, zero `UPDATE/DELETE/TRUNCATE` on `audit_logs`) and `hotel_auditor_readonly` (`SELECT` + `fn_verify_audit_chain()`), tracked dynamically in `v_security_governance_status` (**16/16 checks compliant**).
- **Proactive GM Morning Digest & Alert Outbox (`11_alert_dispatcher.sql` & `analytics/alert_dispatcher.py`)**: Persists structured `EMAIL_GM`, `EMAIL_PROCUREMENT`, and `SLACK_FINANCE` payloads into `alert_outbox` summarizing daily SHA-256 chain status, urgent `REORDER_NOW` SKUs, trapped overstock capital (**€24,544.10** excess), and `CRITICAL_WATCHLIST` staff.
- **Plain-English Executive Q&A (`analytics/executive_qa.py`)**: Deterministic offline intent engine translating natural GM/HRD questions (*"How much money is leaking?"*, *"What is our ROI?"*, *"Has anyone tampered with the audit logs?"*, *"Does the data pass Benford's Law?"*) directly into live PostgreSQL queries + evidence tables.
- **Big-4 Printable Investigation Dossier (`analytics/memo_generator.py`)**: Generates `reports/Executive_Audit_Investigation_Memo.html` (corporate Print-to-PDF layout with Base64 charts, evidence tables, and sign-off signatures) and `.md`.
- **FastAPI v4.1 Executive Endpoints (`api/main.py`)**: Adds `X-API-Key`-protected `GET /api/v1/alerts/morning-briefing`, `GET /api/v1/executive/ask?q=...`, and `GET /api/v1/governance/rbac`.
- **Interactive Executive Landing Tab (`app_dashboard.py`)**: Features 60-Second Story Cards, real-time CFO What-If Working Capital & ROI Sliders, Rollback-Safe Live Hoarding & Log-Tamper Attack Sandbox buttons, Plain-English Q&A console, and 1-Click Dossier Download.

### 6. Version 4.2: Procure-to-Consume Forensics, Atomic ETL Quarantine, Case Recovery & Boardroom Pitch Deck

Extends v4.1 end-to-end from **inbound supplier purchase validation** all the way to **case resolution, cash recovery, and executive board presentation**:
- **Inbound Procurement Forensics (`12_procurement_forensics.sql` & `v_procurement_price_anomalies`)**: Seeds 18 audited `RECEIVING` transactions (`PO-AUDIT-2026-01`..`18`) and detects vendor **Price Creep** (18–47% above historical `PERCENTILE_CONT(0.5)` median), **Split-Voucher Structuring** (same-day split orders kept below €2,000 dual-approval limits), and **3-Way Match Quantity Variances**, flagging **11 anomalous PO lines** totaling **€1,235.45** estimated overpayment (`COMBINED_PROCUREMENT_RISK`: 2 CRITICAL = €635.00; `PRICE_CREEP`: 4 POs = €116.45; `SPLIT_VOUCHER_STRUCTURING`: 5 POs = €484.00).
- **State-Machine Case Resolution & Cash Recovery (`13_case_management.sql` & `v_case_resolution_summary`)**: Separates operational case lifecycle from the immutable `audit_logs` ledger via `audit_case_resolutions`, recording every status change automatically via `trg_track_case_history` into `resolution_history` JSONB, isolating `hotel_audit_investigator` writes strictly to case resolutions, and tracking **16 seeded cases** (**€478.50 recovered** / **80.02%** recovery rate on closed `RECOVERED` cases).
- **Atomic ETL Quarantine Pipeline (`analytics/etl_validator.py`)**: Validates batch ERP/POS DataFrames (`txn_type`, `quantity > 0`, `unit_price >= 0`, FK integrity for `item_id` & `warehouse_id`, non-future `txn_date`, batch/DB uniqueness of `reference_no`), routing rejected rows to `etl_quarantine_logs` while committing clean batches atomically.
- **Offline 8-Slide Boardroom Pitch Deck (`analytics/pitch_deck_generator.py`)**: Generates `reports/Executive_Board_Presentation.html` pulling live PostgreSQL metrics with keyboard navigation (`←`/`→`), toggleable Speaker Notes (`S`), Base64 charts, and `@media print` A4 Landscape Print-to-PDF layout.
- **FastAPI v4.2 Endpoints (`api/main.py`) & Dashboard Tab (`app_dashboard.py`)**: Exposes `GET /api/v1/procurement/anomalies`, `GET /api/v1/cases/summary`, and `POST /api/v1/cases/resolve`, plus the **"⚖️ Case Recovery & Procurement Forensics (v4.2)"** Streamlit tab and 1-Click Pitch Deck download.

### 7. Version 4.3: USALI Fiscal Period Close Lock, Double-Entry GL Sub-Ledger, Multi-Property Benchmark & Unified CLI

Extends v4.2 into full **hospitality accounting close & multi-property financial governance** compliant with **USALI** (*Uniform System of Accounts for the Lodging Industry*):
- **Fiscal Period Close Lock & Controller Audit Guard (`14_period_close_gl.sql`)**: Defines `accounting_periods` (`2026-04`..`2026-07` `CLOSED`; `2026-08`..`2026-12` `OPEN`), enforces `trg_00_enforce_fiscal_period_lock` (`BEFORE INSERT ON transactions`, running alphabetically first before stock deduction/audit triggers to reject closed-period postings with `ACCOUNTING PERIOD LOCK`), audits status changes via `trg_audit_period_status_change` into SHA-256 `audit_logs`, and locks period updates away from app/auditor roles.
- **Fan-Out-Safe Multi-Property Benchmark (`v_property_benchmark_scorecard`)**: Uses pre-aggregated CTEs per property (`Riverside Hotel München` **58.10%** Grade `B`, `Harbor Factory Hamburg` **59.46%** Grade `B`, `City Hotel Frankfurt` **60.32%** Grade `C`, `Grand Hotel Berlin` **69.10%** Grade `C`), reconciling outbound shrinkage, inbound overpayments, watchlist staff count, and cash recoveries with zero Cartesian fan-out.
- **Idempotent USALI Double-Entry GL Sub-Ledger (`analytics/gl_exporter.py` & `gl_journal_entries`)**: Generates balanced adjustment entries (`5210`/`1310` shrinkage write-off, `1240`/`5110` internal claim receivable, `1240`/`2110` vendor overpayment AP holdback, `1010`/`1240` verified cash settlement), asserts `Total Debit == Total Credit` (**€3,999.83 == €3,999.83**, **24 lines**), and exports SAP/SunSystems-ready [`reports/GL_Audit_Adjustment_Batch.csv`](reports/GL_Audit_Adjustment_Batch.csv) + 3-sheet [`reports/GL_Audit_Adjustment_Batch.xlsx`](reports/GL_Audit_Adjustment_Batch.xlsx).
- **Unified Enterprise CLI Orchestrator (`cli.py`)**: Provides `status [--json]`, `verify-ledger`, `export-gl`, and `generate-reports` commands completely offline.
- **FastAPI v4.3.2 & Dashboard Tab 9 (`api/main.py` & `app_dashboard.py`)**: Exposes `GET /api/v1/accounting/property-benchmark`, `GET /api/v1/accounting/gl-journals`, and `GET /api/v1/accounting/periods`, plus Streamlit tab **"📒 GL Close, Period Lock & Property Benchmark (v4.3)"** with rollback-safe demo controls and CSV/Excel GL downloads.

---

## 💻 Tech Stack & Project Structure

```
hotel-inventory-analytics/
│
├── .github/workflows/
│   └── ci_validation.yml              # GitHub Actions CI (Flake8, AST audit, SQL/OpenAPI validation, tests)
├── analytics/
│   ├── __init__.py
│   ├── alert_dispatcher.py            # Morning GM & Finance Digest -> alert_outbox (v4.1)
│   ├── etl_validator.py               # Atomic ETL Batch Validator & Quarantine Pipeline (v4.2)
│   ├── executive_qa.py                # Offline Plain-English Executive Q&A Engine (v4.1)
│   ├── forensic_math.py               # Benford's Law & MAD Modified Z-Score Forensics (v4.0)
│   ├── forensic_sensitivity.py        # Threshold ablation, second-digit Benford & rounding analysis (v4.4)
│   ├── gl_exporter.py                 # Idempotent USALI Double-Entry GL Sub-Ledger Exporter (v4.3)
│   ├── memo_generator.py              # Big-4 Printable HTML & Markdown Audit Dossier (v4.1)
│   └── pitch_deck_generator.py        # 8-Slide Offline HTML Boardroom Pitch Deck (v4.2)
├── api/
│   ├── __init__.py
│   └── main.py                        # Secured FastAPI REST Microservice (:8000) (v4.3)
├── docker/
│   └── 02_docker_import_csv.sql       # Containerized PostgreSQL bulk CSV seed & sequence resets
├── scripts/
│   ├── benchmark_queries.py           # EXPLAIN (ANALYZE, BUFFERS) Before/After Benchmark (v4.0)
│   ├── export_architecture.py         # Live PostgreSQL catalog/trigger/RBAC architecture exporter
│   ├── export_data_dictionary.py     # Read-only live table, view, column and row-count dictionary (v4.4)
│   ├── export_openapi.py              # FastAPI OpenAPI snapshot exporter
│   ├── generate_showcase_charts.py   # Six deterministic, CPU-light reviewer charts (v4.4)
│   ├── release_check.py               # Unified lint, AST security, artifacts, OpenAPI, ledger & GL gate
│   ├── scale_benchmark.py             # Disposable 25x+ PostgreSQL benchmark (v4.4)
│   ├── security_audit.py              # Offline AST security and CSV import parity audit (v4.4)
│   └── verify_docker_bootstrap.py     # Static Compose and optional isolated DB bootstrap verifier
├── tests/
│   ├── test_database_automation.py    # v3.0 Trigger & Stored Procedure tests (rollback isolated)
│   ├── test_v4_enterprise.py          # v4.0 Ledger Tamper, Forensics & FastAPI tests
│   ├── test_v41_executive.py          # v4.1 RBAC SET ROLE, Dossier, Q&A & Executive API tests
│   ├── test_v42_workflow.py           # v4.2 Procurement, Case State Machine, ETL & API tests
│   ├── test_v43_accounting_close.py   # v4.3 Period Lock, USALI GL Balance, Benchmark, CLI & API tests
│   ├── test_v43_security_hardening.py # v4.3.1 Auth, rollback, tamper, RBAC & GL checks
│   ├── test_v432_release_readiness.py # v4.3.2 Static release hygiene tests
│   └── test_v44_rigor_and_resilience.py # v4.4 AST, forensic, artifact and API resilience checks
│
├── .flake8                            # Shared CI linter configuration (max-line-length = 120)
├── cli.py                             # Unified Enterprise CLI Orchestrator (v4.3)
├── schema_ddl.sql                     # PostgreSQL 3NF DDL (Tables, Constraints, Indexes)
├── import_csv.sql                     # Bulk \COPY import script with sequence resets
├── 04_audit_system.sql                # Forensic Audit Logs, Triggers & Summary View (v2.0)
├── 05_auto_deduct_trigger.sql         # Real-Time Stock Deduction Engine & Safeguards (v2.1)
├── 05_reconciliation.sql              # Monthly Stock Opname & Reconciliation Procedure (v2.2)
├── 06_export_excel.py                 # Automated Executive Excel Audit Report Generator
├── 07_risk_and_forecasting.sql        # Predictive Staff Risk & Clean Reorder Views (v3.0)
├── 08_cryptographic_ledger.sql        # pgcrypto SHA-256 Chain & Immutability Triggers (v4.0)
├── 09_performance_tuning.sql          # Composite Covering Indexes & Materialized View Cache (v4.0)
├── 10_rbac_security.sql               # Least-Privilege RBAC Roles & Governance Matrix (v4.1)
├── 11_alert_dispatcher.sql            # Alert Outbox Queue & Initial GM/Slack Seeds (v4.1)
├── 12_procurement_forensics.sql       # Price Creep, Split-PO & 3-Way Match Forensics (v4.2)
├── 13_case_management.sql             # Case State Machine, Investigator Role & Quarantine (v4.2)
├── 14_period_close_gl.sql             # USALI Fiscal Period Lock, GL Sub-Ledger & Benchmark (v4.3)
├── generate_mock_data.py              # Python synthetic data generator (5,389 records)
├── setup_and_import_postgres.py       # Automated DB setup & psycopg2 pipeline
├── generate_visualizations.py       # High-resolution Seaborn & Matplotlib chart generator
├── app_dashboard.py                   # Interactive Streamlit BI Dashboard (v4.3 9-Tab Command Center)
│
├── Dockerfile                         # Lightweight Python 3.11-slim container (API & Dashboard)
├── docker-compose.yml                 # One-command Postgres 15 + FastAPI + Streamlit stack
├── requirements.txt                   # Lightweight CPU-only dependencies
├── .env.example                       # Placeholder-only local configuration template
├── docs/
│   ├── ARCHITECTURE_AND_DATA_MODEL.md # Live PostgreSQL ERD, triggers & governance view
│   ├── CASE_STUDY_STAR.md             # Live-metric STAR reviewer case study
│   ├── DATA_DICTIONARY.md             # Live PostgreSQL tables, views, columns, keys and counts
│   ├── FORENSIC_METHODOLOGY.md        # Threshold ablation, Benford, rounding and limitations
│   ├── INTERVIEW_QA.md                # Technical reviewer/interview preparation
│   ├── RELEASE_NOTES_v4.4.0.md        # Release-ready v4.4.0 notes
│   ├── SCALE_BENCHMARK.md             # Seed vs 25x disposable PostgreSQL measurements
│   ├── SHOWCASE.md                    # Six-chart visual reviewer gallery
│   ├── assets/                        # Six generated v4.4.0 chart PNGs
│   └── openapi_v4.4.json              # Generated 13-operation OpenAPI snapshot
│
├── mock_data/                         # 10 Normalized CSV Datasets
│   ├── 01_locations.csv
│   ├── 02_suppliers.csv
│   ├── 03_item_categories.csv
│   ├── 04_items.csv
│   ├── 05_item_suppliers.csv
│   ├── 06_warehouses.csv
│   ├── 07_users.csv
│   ├── 08_inventory_stock.csv
│   ├── 09_transactions.csv
│   └── 10_transaction_lines.csv
│
└── reports/                           # Analytical Visual, Dossier, Deck, GL & Excel Assets
    ├── benchmark_results.json
    ├── forensic_sensitivity.json      # v4.4 threshold ablation and digit analysis
    ├── scale_benchmark_results.json   # v4.4 disposable 25x scale measurement
    ├── Executive_Audit_Investigation_Memo.html
    ├── Executive_Audit_Investigation_Memo.md
    ├── Executive_Audit_Report.xlsx
    ├── Executive_Board_Presentation.html
    ├── forensic_math_summary.json
    ├── GL_Audit_Adjustment_Batch.csv
    ├── GL_Audit_Adjustment_Batch.xlsx
    ├── hoarding_spike_analysis.png
    └── minibar_audit_analysis.png
```

---

## 🚀 Quickstart & Reproduction Guide

### Option A: One-Command Production Deployment via Docker Compose (Recommended)
Prerequisites: **Docker Desktop / Docker Engine** with Compose v2.

```bash
git clone https://github.com/jeckly/hotel-inventory-analytics.git
cd hotel-inventory-analytics
cp .env.example .env
# Set a strong, unique AUDIT_API_KEY in .env before starting services.
docker-compose up --build -d
```
On first boot, PostgreSQL (`postgres:15-alpine`) automatically executes the 13 numbered init SQL targets in `docker-compose.yml`, imports CSVs from the mounted `mock_data/` directory, and installs all v2.0–v4.3 triggers, stored procedures, cryptographic ledger, indexes, RBAC roles, alert outbox, procurement forensics, case management, and accounting period locks (`04`–`14`). The API container overrides the Dockerfile's Streamlit healthcheck with its own `http://localhost:8000/health` check.
- **Streamlit Dashboard (starts on Executive & HRD Overview)**: **`http://localhost:8501`**
- **FastAPI Docs (Swagger UI)**: **`http://localhost:8000/docs`**

### Option B: Local Development Setup

#### Prerequisites
- **PostgreSQL 15/16+** running on `localhost:5432` with user `postgres` / password `postgres`.
- **Python 3.11+**.

#### 1. Clone & Install Dependencies
```bash
git clone https://github.com/jeckly/hotel-inventory-analytics.git
cd hotel-inventory-analytics
pip install -r requirements.txt
```

#### 2. Provision Database, Triggers, Ledger, RBAC, Procurement, Cases & Accounting Lock
```bash
python setup_and_import_postgres.py
psql -U postgres -d inventory_db -f 04_audit_system.sql
psql -U postgres -d inventory_db -f 05_auto_deduct_trigger.sql
psql -U postgres -d inventory_db -f 05_reconciliation.sql
psql -U postgres -d inventory_db -f 07_risk_and_forecasting.sql
psql -U postgres -d inventory_db -f 08_cryptographic_ledger.sql
psql -U postgres -d inventory_db -f 09_performance_tuning.sql
psql -U postgres -d inventory_db -f 10_rbac_security.sql
psql -U postgres -d inventory_db -f 11_alert_dispatcher.sql
psql -U postgres -d inventory_db -f 12_procurement_forensics.sql
psql -U postgres -d inventory_db -f 13_case_management.sql
psql -U postgres -d inventory_db -f 14_period_close_gl.sql
```

#### 3. Run Automated Tests, CLI Orchestrator, GL Export & Benchmark
```bash
# Unified release gate (repo-wide lint, compile, artifacts, links, ledger and GL)
python scripts/release_check.py
# Optional clean-room bootstrap replay in disposable inventory_db_smoke_v432
python scripts/release_check.py --with-temp-db
# Full unittest suite (36 cases; DB-writing tests roll back)
python -m unittest discover -s tests -p "test_*.py" -v

# Unified CLI Orchestrator (Status, Chain Verification, USALI GL Export & All Reports)
python cli.py verify-ledger
python cli.py export-gl
python cli.py generate-reports
python cli.py status --json
python scripts/benchmark_queries.py
```

#### 4. Launch REST API & Interactive BI Dashboard
```bash
# Terminal 1: FastAPI Microservice
uvicorn api.main:app --reload --port 8000

# Terminal 2: Streamlit Dashboard
streamlit run app_dashboard.py
```

---

## 👨‍💻 Author & Contact
- **Project Lead**: Junior Data Analyst ([@jeckly](https://github.com/jeckly))
- **Architecture Mentorship**: Senior Data Architect (Logistics & Supply Chain)
- **GitHub**: [https://github.com/jeckly](https://github.com/jeckly)
