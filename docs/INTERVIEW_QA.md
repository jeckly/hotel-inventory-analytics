# Interview Q&A — Hotel Inventory Analytics

## SQL / PostgreSQL Internals

### 1. Why place the fiscal lock in a `BEFORE INSERT` trigger?

It rejects a transaction while it is still a header-only insert, before the
`AFTER INSERT` anomaly and stock triggers can run. PostgreSQL orders triggers by event
phase and then name; `trg_00_` makes the intended first check explicit among the
insert-time triggers. The lock currently rejects `CLOSED` only; `SOFT_CLOSE` is not
blocked by the function.

### 2. How is the audit chain formed and checked?

The insert trigger hashes a canonical payload together with the preceding row hash.
`fn_verify_audit_chain()` recomputes each row in `log_id` order and checks both the
stored row digest and link to the previous digest. The current live chain verifies
1,036 rows.

### 3. What did you do to avoid unsafe clean-room validation?

Compose init is replayed only into a dedicated temporary database. Local smoke
verification changes the container-only server-side `COPY /mock_data/...` statements
into client-side `COPY FROM STDIN`; the production Compose SQL remains unchanged. The
database is dropped in a `finally` cleanup path.

## Forensic Accounting / USALI

### 4. Why SHA-256 rather than blockchain?

The requirement is tamper evidence and append-only behavior inside a controlled
PostgreSQL application, not decentralized consensus. A SHA-256 chain plus database
triggers is simpler to operate and verify. It does not prevent a sufficiently privileged
administrator from disabling triggers or rewriting the database and is not a substitute
for external immutable backups or signed checkpoints.

### 5. Why does quantity fail Benford while EUR passes?

The quantity sample is intentionally adversarial and bounded by operational rules,
including typical and hoarding quantities. Those artificial bounds distort leading
digits. Price-times-quantity line values have a broader distribution and happen to fit
the first-digit expectation in this sample. Benford is only a screening heuristic; it
cannot establish intent or fraud.

### 6. How are the current USALI adjustments balanced?

Each nonzero adjustment is emitted as a debit/credit pair: 5210/1310 for shrinkage,
1240/5110 for internal claims, 1240/2110 for vendor overpayment, and 1010/1240 for
recovered cash. The live batch contains 24 rows and balances at €3,999.83 on each side.

### 7. What do the recovery rates mean?

The six `RECOVERED` cases show €478.50 recovered against €598.00 exposure (80.02%).
Across all 16 cases, €478.50 is 30.00% of €1,595.00 total exposure. The first is a
status-specific rate; the second includes open and other statuses in the denominator.

## Security / RBAC / API

### 8. What does fail-closed API authentication do?

The `AUDIT_API_KEY` is read when a protected request is handled. Missing or blank server
configuration returns 503; missing or wrong request credentials return 401; only the
configured key proceeds. Comparison uses `secrets.compare_digest`. `/health` remains
public and does not load the key at import time.

### 9. What can each database role do?

`hotel_app_writer` has scoped operational writes but cannot update, delete, or truncate
the audit log or change accounting periods. `hotel_auditor_readonly` is read-only.
`hotel_audit_investigator` has case-resolution permissions but cannot alter the audit
log. The live governance view currently reports only writer/auditor rows; investigator
permissions are defined by SQL grants and require a separate check.

### 10. Can the hash chain stop a PostgreSQL superuser?

No. A superuser can disable triggers and mutate data, as the rollback-only test
demonstrates the verifier will detect. A superuser could also recompute hashes or alter
the verifier. Stronger assurance requires operational separation plus externally
anchored digests, immutable backups, or independent audit copies.

## System Trade-offs / Known Limitations

### 11. Why use a deterministic generated dataset?

It makes tests repeatable and provides known anomalies for validating audit workflows.
The adversarial records deliberately stress month-end and minibar controls. The data
is synthetic; measured exposure and model outputs are not claims about a real hotel.

### 12. What are the limitations of these forensic scores?

Thresholds and sample composition affect both Benford and MAD results. A suspicious
score is a lead for investigation, not proof; a conforming score does not rule out
misconduct. The tested data is curated and the formulas are not calibrated on an
independent production population.

### 13. What does the release gate verify?

It runs repository-wide flake8, Python compilation, Docker Compose static checks,
OpenAPI synchronization, secret/legacy-key checks, Markdown link checks, the ledger
verification CLI, and read-only GL balance validation. Optional clean-room DB bootstrap
requires PostgreSQL `CREATEDB` permission and always targets a separate disposable DB.

### 14. What performance claims can you make?

Only the measured `EXPLAIN ANALYZE` observations in the case study for the live local
database snapshot. They are single-run results, sensitive to cache state, row counts,
and hardware; they are not service-level objectives or guarantees.
