# v4.4.0 — Forensic Rigor, Scale Proof, and API Resilience

## Highlights

- Adds an offline Python AST security audit and a parity check for the two CSV
  import scripts.
- Adds a disposable PostgreSQL scale benchmark and a documented comparison of
  the clean seed (818 transactions) with a deterministic 25x workload (20,450
  transactions, 63,174 transaction lines, and 25,900 audit rows).
- Adds threshold ablation, second-digit Benford analysis, last-digit rounding
  analysis, and signal-overlap reporting without overwriting the legacy
  forensic summary.
- Hardens the existing 13 FastAPI operations with request tracing, response
  security headers, structured request logs, sanitized database failures, and
  bounded user input. The dashboard remains at nine tabs.
- Adds a live read-only catalog data dictionary, six visual reviewer charts,
  and a gallery linking the existing HTML memo, pitch deck, OpenAPI snapshot,
  architecture, and STAR case study.

## Quantified Proof

- At 20,450 transactions, the SKU query improved from **13.939 ms** to
  **11.719 ms** and shared hits fell from **1,122** to **490**. The KPI cache
  read improved from **43.184 ms** to **0.021 ms**; its refresh median was
  **90.987 ms**.
- Results are mixed: the scaled Q1 stayed on sequential scans and was slightly
  slower after tuning; Q3 used fewer shared buffers but took longer. These
  local warm-cache results are not service-level guarantees.
- Second-digit chi-square values were **35.910570** for monetary values
  (`N=2,408`) and **34.050647** for requisition quantities (`N=2,223`), above
  the 9-df 95% reference of **16.919**. The EUR-cent 0/5 ending rate was
  **93.4801%**, likely influenced by seeded prices and currency rounding.
- The MAD `|M_i| > 3.5` screen flagged **71** lines; a `>15%` price-creep
  cutoff flagged **6** POs with **€751.45** estimated overpayment. The
  analysis is descriptive and does not establish misconduct.

## Security & Hardening

- `scripts/security_audit.py` scans tracked Python sources for dynamic SQL
  construction, unsafe APIs, suspicious embedded credentials, and SQL import
  drift. Findings at HIGH severity fail the gate.
- API database errors return sanitized HTTP 503 responses with a request ID;
  health returns degraded status when PostgreSQL is unavailable. Request logs
  omit API-key values and query strings.
- Static analysis, bootstrap verification, API snapshot parity, and artifact
  integrity are part of the release/CI checks.

## Upgrade Verification

- API version: **4.4.0**. Existing route paths and success payloads remain
  unchanged.
- Python dependencies remain local/offline-friendly; no GPU or container
  daemon is required for analysis or chart generation.
- The scale benchmark operates only on the dedicated
  `inventory_db_scale_v44` database and drops it in `finally`. Forensic and
  catalog exports use read-only transactions; do not run the scale workload
  against production.
- Run `python scripts/release_check.py`, `flake8 .`, and
  `python -m unittest discover -s tests -p "test_*.py" -v` before release.

## Known Limitations

- The scale workload is deterministic synthetic data measured on one local
  PostgreSQL instance; results do not model concurrency, cold storage, or a
  multi-million-row production workload.
- A materialized view trades refresh cost and data freshness for fast reads.
  At larger volumes, evaluate date partitioning and retention/archive policies
  with representative queries before adoption.
- Benford, rounding, MAD, procurement, and month-end rules can produce false
  positives due to seasonality, promotions, holidays, package sizes, and the
  intentionally adversarial synthetic dataset.
- The data dictionary row counts are point-in-time values from the local
  `inventory_db` and should be regenerated when the schema or data changes.
