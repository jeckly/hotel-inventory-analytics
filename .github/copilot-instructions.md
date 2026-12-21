# Copilot repository instructions

## Project and runtime

- This is the hotel inventory analytics project, currently identified as version 4.4.0.
- Core entry points are `cli.py`, `app_dashboard.py`, and `api/main.py`.
- PostgreSQL is the database: the CLI, API, and dashboard default to `inventory_db` on `localhost:5432`.
- Keep the implementation lightweight and local/offline-capable. Prefer the existing Python dependencies and avoid adding large or cloud-only packages.
- CI uses Python 3.11. The lint configuration is `.flake8`, with `max-line-length = 120`.
- CI and local validation use repo-wide `flake8 .`; do not narrow lint scope to only application directories.

## Verified repository structure

- `cli.py` exposes the unified local command-line interface.
- `api/main.py` declares 13 FastAPI route handlers in the current repository.
- `app_dashboard.py` declares 9 Streamlit tabs.
- There are 14 `.sql` files in the current repository: the numbered modules plus `schema_ddl.sql`, `import_csv.sql`, and `docker/02_docker_import_csv.sql`.
- `tests/` contains `test_*.py` modules; use unittest discovery rather than a fixed test count.
- Keep API route paths/success contracts and the nine dashboard tabs stable unless explicitly requested; do not add business features or endpoints as incidental scope.
- `docs/openapi_v4.4.json` is the generated 13-operation OpenAPI snapshot; regenerate with `python scripts/export_openapi.py` after API schema changes.

## Database and security invariants

- Preserve the append-only, SHA-256 hash-chain audit model in `audit_logs`. Do not remove or weaken `trg_audit_log_hash_chain`, `trg_prevent_audit_tampering`, or `fn_verify_audit_chain()`.
- Preserve the fiscal-period lock `trg_00_enforce_fiscal_period_lock`. SQL deploys seed 2026-04 through 2026-07 as `CLOSED` and later periods as open.
- Preserve RBAC compatibility for `hotel_app_writer`, `hotel_auditor_readonly`, and `hotel_audit_investigator`, including their existing read/write boundaries.
- Do not run migrations or alter ledger, accounting-period, RBAC, or audit state during routine code validation.
- `AUDIT_API_KEY` has no hardcoded fallback. Protected API routes fail closed with HTTP 503 when the environment variable is missing or blank, and fail with HTTP 401 for missing or mismatched headers.
- Run `python scripts/security_audit.py` for the offline AST security and SQL import-parity gate; fix real findings rather than silencing them.
- `scripts/scale_benchmark.py` may only create and populate `inventory_db_scale_v44`; it must drop that disposable database in a `finally` block. Never point scale or mutation tests at production.
- `analytics/forensic_sensitivity.py`, `scripts/export_data_dictionary.py`, and `scripts/generate_showcase_charts.py` must remain read-only against `inventory_db`; preserve `reports/forensic_math_summary.json` and legacy `reports/*.png`.

## Validation

After Python code edits, run:

```bash
flake8 .
python -m unittest discover -s tests -p "test_*.py" -v
```

Use `python scripts/release_check.py` for the unified release gate, with
`--with-temp-db` to replay the Compose bootstrap in an isolated disposable database.
Use targeted tests for focused changes when possible, but preserve the full unittest command.
The release gate also checks the static security audit, OpenAPI parity, and
v4.4.0 artifacts; it must not rerun the large scale database workload.

## Local and generated files

- Never modify or delete ignored local files. Preserve `.env` and `Buku_Besar_Evaluasi_dan_Refleksi_Kerja.xlsx`.
- Preserve other ignored, local, generated, report, and database-state files unless the user explicitly requests their change.
- Do not install dependencies or provision or mutate a production database during repository setup or baseline review.
