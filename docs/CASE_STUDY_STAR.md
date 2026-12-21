# Hotel Inventory Analytics — STAR Case Study

*Live PostgreSQL snapshot reviewed 2026-12-21. Financial impact and controls below
come from the repository's current `inventory_db`; projections are modeled scenarios,
not booked savings or proof of employee misconduct.*

## Situation

A four-property hospitality and logistics operation needed stronger visibility over
inventory movements, suspicious month-end issues, procurement pricing, case recovery,
and accounting-period close. The live audit summary records **€72,067.03** in outbound
operational exposure; the procurement anomaly view adds **€1,235.45** in inbound
overpayment, for **€73,302.48** combined Procure-to-Consume exposure. The live
cryptographic ledger currently verifies **1,036** audit rows.

The forensic sample includes 2,408 monetary line values and 2,408 quantities. First-digit
analysis reports monetary EUR **χ²=7.7211, MAD=0.004902** (`CONFORMING`) and quantity
**χ²=375.1017, MAD=0.034677** (`NON_CONFORMING_SUSPICIOUS`). The grouped Modified
Z-Score/MAD scan flags **71 lines (2.87%)**, with a peak absolute score of **40.47**.
These are screening signals, not determinations of fraud.

## Task

Build a reproducible, local-first inventory analytics system that could preserve an
append-only audit trail, stop backdated postings in closed fiscal periods, separate
operational writing from audit oversight, and reconcile supported adjustments into
balanced USALI journal entries. Keep the system inspectable through tests, SQL,
OpenAPI, and documentation without adding business endpoints or dashboard tabs.

## Action

- Modeled inventory, suppliers, locations, transaction lines, physical counts, alert
  outbox, audit cases, quarantine records, accounting periods, and GL journals in
  PostgreSQL.
- Added SHA-256 row chaining and an immutable `audit_logs` trigger, with
  `fn_verify_audit_chain()` for verification. A separate period lock rejects inserts
  in `CLOSED` months before `AFTER INSERT` anomaly/stock triggers run.
- Defined role boundaries for the operational writer, read-only auditor, and case
  investigator; the live `v_security_governance_status` currently reports 16 checks,
  all compliant. The view currently lists writer and auditor checks only, so it does
  not independently evidence the investigator role.
- Applied rule-based Benford and robust MAD diagnostics; exported accounting
  adjustments as debit/credit pairs. For the live `GL-AUDIT-2026-11` batch, the trial
  balance is **24 lines, €3,999.83 debit = €3,999.83 credit**.
- Added a fail-closed API key configuration, static OpenAPI artifact, live schema and
  trigger inventory, clean-room bootstrap verifier, and release hygiene gate.
- Captured three read-only `EXPLAIN (ANALYZE, BUFFERS)` observations on 2026-12-21:
  the month-end aggregation took **3.579 ms / 60 shared-hit blocks**, a SKU rollup
  **1.702 ms / 18 hit + 7 read blocks**, and the audit aggregation
  **2.571 ms / 2,107 hit blocks**. These are one-run measurements on this database,
  not a portable performance guarantee.

## Result

The current case-resolution view reports **16 cases** with **€1,595.00** exposure and
**€478.50** recorded recovery, a **30.00%** recovery-to-total-exposure rate. Among the
six cases specifically in `RECOVERED`, **€478.50 / €598.00 = 80.02%**. The measures use
different denominators and should not be conflated.

The live executive scenario estimates **€115,516.97** annual recurring OpEx savings,
**€14,402.17** one-time working-capital release, and **€2,160.33** modeled
holding/spoilage avoidance, for **€132,079.47 Year-1 modeled cash impact**. A simple
three-year scenario of three years of recurring savings plus one one-time capital
release is **€360,953.08**. The model assumes prescribed intervention effectiveness;
it is not a forecast backed by observed post-control results.

At this release snapshot the repository has **13 API operations**, **9 Streamlit tabs**,
**14 SQL files** (13 Compose init SQL targets), **7 unittest modules**, and **36 test
cases**. The release gate confirms repository-wide lint and static artifact checks; the
test suite exercises fail-closed auth, fiscal boundaries, RBAC, GL idempotency, and
tamper detection in rollback-isolated transactions.
