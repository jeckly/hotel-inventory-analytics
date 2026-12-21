"""Export a live PostgreSQL table, column, constraint, and row-count dictionary."""

import os
from datetime import datetime, timezone
from pathlib import Path

import psycopg2
from psycopg2 import sql


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "DATA_DICTIONARY.md"
DESCRIPTIONS = {
    "locations": "Hotels, facilities, and operational sites.",
    "suppliers": "Vendor contacts, status, and lead-time reference data.",
    "item_categories": "Controlled product category lookup.",
    "items": "Inventory product catalog and unit/cost attributes.",
    "item_suppliers": "Item-to-supplier relationship and last purchase terms.",
    "warehouses": "Storage areas associated with operational locations.",
    "users": "Application users and assigned operational roles.",
    "inventory_stock": "Current on-hand and reserved quantities by item, warehouse, and batch.",
    "transactions": "Inventory movement headers, references, dates, and actors.",
    "transaction_lines": "Itemized quantities, prices, and batches for each movement.",
    "physical_counts": "Physical inventory count sessions and reconciliation metadata.",
    "audit_logs": "Append-only anomaly evidence with SHA-256 chain fields.",
    "audit_case_resolutions": "Mutable case workflow state kept separate from immutable audit evidence.",
    "resolution_history": "Historical case state transitions captured by database triggers.",
    "alert_outbox": "Queued operational alert messages and delivery state.",
    "etl_quarantine_logs": "Rejected ingestion records retained for review and replay.",
    "accounting_periods": "Fiscal period dates, close state, and controller metadata.",
    "gl_journal_entries": "Balanced USALI adjustment journal lines by batch, property, and account.",
    "v_audit_summary": "Anomaly totals and estimated impact grouped by type and severity.",
    "v_department_staff_risk": "Staff risk scores and anomaly evidence aggregates.",
    "v_clean_reorder_recommendation": "Reorder guidance excluding flagged hoarding demand.",
    "v_security_governance_status": "Live role privileges and protection-trigger compliance.",
    "v_procurement_price_anomalies": "Historical-median price creep, split-voucher, and match exceptions.",
    "v_case_resolution_summary": "Case exposure, recovery, and resolution rates by status.",
    "v_property_benchmark_scorecard": "Cross-property leakage, recovery, and governance comparisons.",
    "mv_executive_kpi_cache": "Materialized executive anomaly KPIs refreshed from the live ledger.",
}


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


def load_dictionary(conn):
    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT table_schema, table_name, table_type
            FROM information_schema.tables
            WHERE table_schema = 'public'
              AND table_type IN ('BASE TABLE', 'VIEW')
            ORDER BY table_type, table_name;
            """
        )
        objects = {
            (schema, name): {"name": name, "type": object_type}
            for schema, name, object_type in cursor.fetchall()
        }

        cursor.execute(
            """
            SELECT schemaname, matviewname
            FROM pg_matviews
            WHERE schemaname = 'public'
            ORDER BY matviewname;
            """
        )
        for schema, name in cursor.fetchall():
            objects[(schema, name)] = {"name": name, "type": "MATERIALIZED VIEW"}

        cursor.execute(
            """
            SELECT table_schema, table_name, column_name, ordinal_position,
                   data_type, udt_name, is_nullable, column_default
            FROM information_schema.columns
            WHERE table_schema = 'public'
            ORDER BY table_name, ordinal_position;
            """
        )
        for schema, name, column, ordinal, data_type, udt_name, nullable, default in cursor.fetchall():
            obj = objects.setdefault(
                (schema, name),
                {"name": name, "type": "DATABASE OBJECT"},
            )
            obj.setdefault("columns", []).append(
                {
                    "name": column,
                    "ordinal": ordinal,
                    "type": data_type if data_type != "USER-DEFINED" else udt_name,
                    "nullable": nullable,
                    "default": default,
                }
            )

        cursor.execute(
            """
            SELECT c.conrelid::regclass::TEXT AS table_name,
                   c.conname,
                   c.contype,
                   ARRAY(
                       SELECT a.attname
                       FROM unnest(c.conkey) WITH ORDINALITY AS k(attnum, position)
                       JOIN pg_attribute a
                         ON a.attrelid = c.conrelid AND a.attnum = k.attnum
                       ORDER BY k.position
                   ) AS local_columns,
                   ref.relname AS referenced_table,
                   ARRAY(
                       SELECT a.attname
                       FROM unnest(c.confkey) WITH ORDINALITY AS k(attnum, position)
                       JOIN pg_attribute a
                         ON a.attrelid = c.confrelid AND a.attnum = k.attnum
                       ORDER BY k.position
                   ) AS referenced_columns
            FROM pg_constraint c
            JOIN pg_class rel ON rel.oid = c.conrelid
            JOIN pg_namespace n ON n.oid = rel.relnamespace
            LEFT JOIN pg_class ref ON ref.oid = c.confrelid
            WHERE n.nspname = 'public' AND c.contype IN ('p', 'f')
            ORDER BY rel.relname, c.conname;
            """
        )
        for table_name, name, kind, columns, ref_table, ref_columns in cursor.fetchall():
            relation = table_name.split(".")[-1].strip('"')
            obj = objects.get(("public", relation))
            if obj is None:
                continue
            constraint = {
                "name": name,
                "kind": "PK" if kind == "p" else "FK",
                "columns": list(columns or []),
            }
            if kind == "f":
                constraint["referenced_table"] = ref_table
                constraint["referenced_columns"] = list(ref_columns or [])
            obj.setdefault("constraints", []).append(constraint)

        cursor.execute(
            """
            SELECT schemaname, viewname
            FROM pg_views
            WHERE schemaname = 'public'
            ORDER BY viewname;
            """
        )
        view_names = {name for _schema, name in cursor.fetchall()}

        for (schema, name), obj in objects.items():
            cursor.execute(
                sql.SQL("SELECT COUNT(*) FROM {}.{};").format(
                    sql.Identifier(schema),
                    sql.Identifier(name),
                )
            )
            obj["row_count"] = int(cursor.fetchone()[0])
            if obj["type"] == "VIEW" and name not in view_names:
                obj["type"] = "VIEW"
            obj["description"] = DESCRIPTIONS.get(
                name,
                "Live PostgreSQL object; review its columns and constraints for business context.",
            )
    return list(objects.values())


def markdown_cell(value):
    if value is None:
        return "—"
    return str(value).replace("|", "\\|").replace("\n", " ")


def render_markdown(objects, database_name):
    generated_at = datetime.now(timezone.utc).isoformat()
    lines = [
        "# Live PostgreSQL Data Dictionary",
        "",
        f"- **Database:** `{database_name}`",
        f"- **Generated (UTC):** `{generated_at}`",
        "- **Source:** live `information_schema`, `pg_constraint`, `pg_views`, and `pg_matviews` catalog queries.",
        "- **Access:** read-only transaction; row counts are live `COUNT(*)` snapshots.",
        "",
        (
            "Descriptions are concise business labels; catalog-derived names, types, nullability, "
            "defaults, keys, and row counts are live."
        ),
        "",
    ]
    ordered = sorted(objects, key=lambda obj: (obj["type"], obj["name"]))
    for obj in ordered:
        lines.extend(
            [
                f"## `{obj['name']}` — {obj['type']}",
                "",
                f"- **Rows at generation:** {obj['row_count']:,}",
                f"- **Description:** {obj['description']}",
                "",
                "| Column | PostgreSQL type | Nullable | Default | Key |",
                "|---|---|---|---|---|",
            ]
        )
        key_labels = {}
        for constraint in obj.get("constraints", []):
            for column in constraint["columns"]:
                label = constraint["kind"]
                if constraint["kind"] == "FK":
                    paired = dict(
                        zip(constraint["columns"], constraint["referenced_columns"])
                    )
                    label += (
                        f" → `{constraint['referenced_table']}.{paired[column]}`"
                    )
                key_labels.setdefault(column, []).append(label)

        for column in obj.get("columns", []):
            lines.append(
                "| "
                + " | ".join(
                    (
                        markdown_cell(column["name"]),
                        markdown_cell(column["type"]),
                        markdown_cell(column["nullable"]),
                        markdown_cell(column["default"]),
                        markdown_cell(", ".join(key_labels.get(column["name"], []))),
                    )
                )
                + " |"
            )
        if not obj.get("columns"):
            lines.append("| *(no visible columns)* | — | — | — | — |")
        lines.append("")
    return "\n".join(lines)


def main():
    conn = connect_readonly()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT current_database();")
            database_name = cursor.fetchone()[0]
        objects = load_dictionary(conn)
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_text(render_markdown(objects, database_name), encoding="utf-8")
        print(f"Exported {len(objects)} live tables/views to {OUTPUT.relative_to(ROOT)}.")
    finally:
        conn.rollback()
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
