"""Generate the architecture/ERD document from live PostgreSQL catalogs."""

import argparse
import os
from pathlib import Path

import psycopg2


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "docs" / "ARCHITECTURE_AND_DATA_MODEL.md"
TRIGGER_TABLES = (
    "transactions",
    "audit_logs",
    "audit_case_resolutions",
    "accounting_periods",
)


def connect_readonly():
    conn = psycopg2.connect(
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        dbname=os.getenv("PGDATABASE", "inventory_db"),
        user=os.getenv("PGUSER", "postgres"),
        password=os.getenv("PGPASSWORD", "postgres"),
    )
    conn.set_session(readonly=True, autocommit=False)
    return conn


def build_document():
    conn = connect_readonly()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
                ORDER BY table_name;
                """
            )
            tables = [row[0] for row in cur.fetchall()]
            cur.execute(
                """
                SELECT table_name, column_name, data_type
                FROM information_schema.columns
                WHERE table_schema = 'public'
                ORDER BY table_name, ordinal_position;
                """
            )
            column_types = {
                (table, column): {
                    "smallint": "smallint",
                    "integer": "int",
                    "bigint": "bigint",
                    "character varying": "varchar",
                    "text": "text",
                    "numeric": "numeric",
                    "boolean": "boolean",
                    "date": "date",
                    "timestamp without time zone": "timestamp",
                    "timestamp with time zone": "timestamptz",
                }.get(data_type, data_type.replace(" ", "_"))
                for table, column, data_type in cur.fetchall()
            }

            cur.execute(
                """
                SELECT tc.table_name, kcu.column_name
                FROM information_schema.table_constraints tc
                JOIN information_schema.key_column_usage kcu
                  ON kcu.constraint_name = tc.constraint_name
                 AND kcu.table_schema = tc.table_schema
                WHERE tc.table_schema = 'public'
                  AND tc.constraint_type = 'PRIMARY KEY'
                ORDER BY tc.table_name, kcu.ordinal_position;
                """
            )
            primary_keys = {}
            for table, column in cur.fetchall():
                primary_keys.setdefault(table, []).append(column)

            cur.execute(
                """
                SELECT tc.table_name, kcu.column_name, ccu.table_name, ccu.column_name
                FROM information_schema.table_constraints tc
                JOIN information_schema.key_column_usage kcu
                  ON kcu.constraint_name = tc.constraint_name
                 AND kcu.table_schema = tc.table_schema
                JOIN information_schema.constraint_column_usage ccu
                  ON ccu.constraint_name = tc.constraint_name
                 AND ccu.table_schema = tc.table_schema
                WHERE tc.table_schema = 'public'
                  AND tc.constraint_type = 'FOREIGN KEY'
                ORDER BY tc.table_name, tc.constraint_name, kcu.ordinal_position;
                """
            )
            foreign_keys = cur.fetchall()

            cur.execute(
                """
                SELECT c.relname, t.tgname, pg_get_triggerdef(t.oid), t.tgenabled
                FROM pg_trigger t
                JOIN pg_class c ON c.oid = t.tgrelid
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE NOT t.tgisinternal
                  AND n.nspname = 'public'
                  AND c.relname = ANY(%s)
                ORDER BY c.relname, t.tgname;
                """,
                (list(TRIGGER_TABLES),),
            )
            triggers = cur.fetchall()

            cur.execute(
                """
                SELECT role_name, object_name, object_type, can_select, can_insert,
                       can_update, can_delete, can_truncate, active_protection_triggers,
                       sod_compliance_status
                FROM v_security_governance_status
                ORDER BY role_name, object_name;
                """
            )
            rbac_rows = cur.fetchall()
            cur.execute("SELECT COUNT(*) FROM v_security_governance_status;")
            rbac_row_count = cur.fetchone()[0]

            cur.execute(
                "SELECT period_code, period_status FROM accounting_periods ORDER BY period_code;"
            )
            periods = cur.fetchall()

        conn.rollback()
    finally:
        conn.close()

    fk_by_table = {}
    for source, source_column, target, target_column in foreign_keys:
        fk_by_table.setdefault(source, []).append((source_column, target, target_column))

    lines = [
        "# Architecture and data model",
        "",
        "> Generated from live PostgreSQL `information_schema`, `pg_trigger`,",
        "> `v_security_governance_status`, and `accounting_periods` reads.",
        "> No schema or business data was changed.",
        "",
        "## Live relational model",
        "",
        "```mermaid",
        "erDiagram",
    ]
    for table in tables:
        for column in primary_keys.get(table, []):
            lines.append(f"    {table} {{")
            data_type = column_types.get((table, column), "unknown")
            lines.append(f"        {data_type} {column} PK")
            for fk_column, _target, _target_column in fk_by_table.get(table, []):
                fk_type = column_types.get((table, fk_column), "unknown")
                lines.append(f"        {fk_type} {fk_column} FK")
            lines.append("    }")
            break
    for source, source_column, target, target_column in foreign_keys:
        lines.append(
            f'    {target} ||--o{{ {source} : "{source_column} to {target_column}"'
        )
    lines.extend(["```", "", "### Tables seen live", ""])
    lines.extend(f"- `{table}`" for table in tables)
    lines.extend(
        [
            "",
            "The model includes the operational inventory relations plus live tables such as "
            "`audit_case_resolutions`, `gl_journal_entries`, `accounting_periods`, "
            "`etl_quarantine_logs`, and `alert_outbox`. The ERD shows catalog-confirmed PK/FK "
            "columns; tables without catalog FKs remain standalone rather than implying links.",
            "",
            "## Trigger execution order observed live",
            "",
            "PostgreSQL orders same-event triggers alphabetically by name. `BEFORE` events run "
            "before `AFTER` events; the `trg_00_` prefix makes the fiscal lock visibly first "
            "among the transaction insert triggers, so a closed-period insert is rejected "
            "before anomaly logging or stock effects.",
            "",
            "| Table | Trigger | Enabled | Definition |",
            "|---|---|---:|---|",
        ]
    )
    for table, trigger, definition, enabled in triggers:
        lines.append(
            f"| `{table}` | `{trigger}` | `{enabled}` | "
            f"`{definition.replace('|', '&#124;')}` |"
        )
    lines.extend(
        [
            "",
            "The `accounting_periods` audit trigger runs after status updates; "
            "`audit_case_resolutions` uses its history trigger before insert/update. "
            "The `audit_logs` hash-chain trigger handles insert and its tamper guard "
            "blocks update/delete.",
            "",
            "## Live RBAC governance matrix",
            "",
            f"`v_security_governance_status` returned {rbac_row_count} rows at generation time.",
            "",
            "| Role | Object | SELECT | INSERT | UPDATE | DELETE | TRUNCATE | Protection | SoD status |",
            "|---|---|---:|---:|---:|---:|---:|---|---|",
        ]
    )
    for row in rbac_rows:
        role, obj, obj_type, select, insert, update, delete, truncate, protect, status = row
        flags = [select, insert, update, delete, truncate]
        lines.append(
            f"| `{role}` | `{obj}` ({obj_type}) | "
            + " | ".join("yes" if flag else "no" for flag in flags)
            + f" | {protect} | {status} |"
        )
    if not any(row[0] == "hotel_audit_investigator" for row in rbac_rows):
        lines.extend(
            [
                "",
                "The live governance view does not currently return a "
                "`hotel_audit_investigator` row; that role's grants are defined in "
                "`13_case_management.sql` and are not represented in this view's current scope.",
            ]
        )
    lines.extend(
        [
            "",
            "## Fiscal period state observed live",
            "",
            "| Period | Status |",
            "|---|---|",
        ]
    )
    lines.extend(f"| `{period}` | {status} |" for period, status in periods)
    lines.extend(
        [
            "",
            "## USALI double-entry flow",
            "",
            "Each positive adjustment amount is emitted as a debit/credit pair. Current mapping "
            "from `analytics/gl_exporter.py`:",
            "",
            "| Debit | Credit | Use |",
            "|---:|---:|---|",
            "| 5210 | 1310 | Phantom-return / physical-shrinkage write-off against inventory asset |",
            "| 1240 | 5110 | Internal fraud claim receivable against departmental consumption cost |",
            "| 1240 | 2110 | Vendor overpayment receivable/claim against AP holdback |",
            "| 1010 | 1240 | Verified cash restitution against recovery receivable |",
            "",
            "The exporter asserts trial-balance parity before replacing the target batch; "
            "all generated lines share the requested batch reference and are regenerated "
            "idempotently.",
            "",
            "Period statuses are live database state at generation time, not deployment defaults.",
            "",
        ]
    )
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    document = build_document()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(document, encoding="utf-8")
    print(f"Wrote live database architecture to {args.output.relative_to(ROOT)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
