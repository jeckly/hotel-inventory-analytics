"""Benchmark tuning indexes against a deterministic, disposable PostgreSQL scale load."""

import json
import os
import statistics
import sys
import time
from pathlib import Path

import psycopg2
from psycopg2 import sql
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT

from verify_docker_bootstrap import _copy_server_csv_statements, inspect_compose


ROOT = Path(__file__).resolve().parents[1]
SCALE_DATABASE = "inventory_db_scale_v44"
TUNING_INDEXES = (
    "idx_txn_type_date_dept_cov",
    "idx_txn_issue_partial_cov",
    "idx_txnlines_txn_item_cov",
    "idx_txnlines_item_txn_cov",
    "idx_audit_flag_sev_item_cov",
)
QUERIES = {
    "Q1 Month-End Hoarding Breakdown": """
        SELECT t.department_requestor, COUNT(DISTINCT t.txn_id) AS orders,
               SUM(tl.quantity) AS total_units,
               ROUND(SUM(tl.quantity * tl.unit_price), 2) AS total_eur
        FROM transactions t
        JOIN transaction_lines tl ON tl.txn_id = t.txn_id
        WHERE t.txn_type = 'ISSUE'
          AND EXTRACT(DAY FROM t.txn_date) >= 28
        GROUP BY t.department_requestor
        ORDER BY total_eur DESC;
    """,
    "Q2 SKU Consumption Rollup": """
        SELECT tl.item_id, SUM(tl.quantity) AS total_qty,
               ROUND(SUM(tl.quantity * tl.unit_price), 2) AS total_eur
        FROM transaction_lines tl
        JOIN transactions t ON t.txn_id = tl.txn_id
        WHERE tl.item_id BETWEEN 15 AND 25 AND t.txn_type = 'ISSUE'
        GROUP BY tl.item_id
        ORDER BY tl.item_id;
    """,
    "Q3 Live Audit Summary Join": """
        SELECT al.flag_type, al.severity_level, COUNT(*) AS incidents,
               SUM(al.discrepancy_amount) AS total_units,
               ROUND(
                   SUM(al.discrepancy_amount * COALESCE(tl.unit_price, i.unit_cost, 0)),
                   2
               ) AS impact_eur
        FROM audit_logs al
        LEFT JOIN transaction_lines tl
          ON al.transaction_id = tl.txn_id AND al.item_id = tl.item_id
        LEFT JOIN items i ON al.item_id = i.item_id
        GROUP BY al.flag_type, al.severity_level
        ORDER BY incidents DESC;
    """,
}
RAW_KPI_QUERY = """
    SELECT al.flag_type, al.severity_level, COUNT(*)::INT AS total_incidents,
           COALESCE(SUM(al.discrepancy_amount), 0)::NUMERIC(14,2)
               AS total_discrepancy_units,
           ROUND(COALESCE(SUM(
               al.discrepancy_amount * COALESCE(tl.unit_price, i.unit_cost, 0)
           ), 0), 2)::NUMERIC(14,2) AS estimated_financial_impact_eur,
           MIN(al.log_timestamp)::DATE AS first_incident_date,
           MAX(al.log_timestamp)::DATE AS latest_incident_date
    FROM audit_logs al
    LEFT JOIN transaction_lines tl
      ON al.transaction_id = tl.txn_id AND al.item_id = tl.item_id
    LEFT JOIN items i ON al.item_id = i.item_id
    GROUP BY al.flag_type, al.severity_level
    ORDER BY total_incidents DESC;
"""
KPI_CACHE_QUERY = """
    SELECT flag_type, severity_level, total_incidents,
           total_discrepancy_units, estimated_financial_impact_eur,
           first_incident_date, latest_incident_date
    FROM mv_executive_kpi_cache
    ORDER BY total_incidents DESC;
"""


def connection_config():
    return {
        "host": os.getenv("PGHOST", "localhost"),
        "port": int(os.getenv("PGPORT", "5432")),
        "user": os.getenv("PGUSER", "postgres"),
        "password": os.getenv("PGPASSWORD", "postgres"),
    }


def bootstrap_temp_database(init_mounts, mock_data_dir, config):
    conn = psycopg2.connect(dbname=SCALE_DATABASE, **config)
    try:
        with conn.cursor() as cursor:
            for _number, target, source in init_mounts:
                content = source.read_text(encoding="utf-8")
                if source.name == "02_docker_import_csv.sql":
                    content, copied = _copy_server_csv_statements(
                        content, mock_data_dir, cursor
                    )
                    print(f"Bootstrap used local STDIN for {copied} CSV COPY commands.")
                if content.strip():
                    cursor.execute(content)
                print(f"Applied {target}")
        conn.commit()
        return conn
    except Exception:
        conn.rollback()
        conn.close()
        raise


def drop_tuning_objects(cursor):
    for index_name in TUNING_INDEXES:
        cursor.execute(
            sql.SQL("DROP INDEX IF EXISTS {}").format(sql.Identifier(index_name))
        )
    cursor.execute("DROP MATERIALIZED VIEW IF EXISTS mv_executive_kpi_cache CASCADE;")


def install_tuning(conn):
    tuning_path = ROOT / "09_performance_tuning.sql"
    with conn.cursor() as cursor:
        cursor.execute(tuning_path.read_text(encoding="utf-8"))
    conn.commit()


def count_rows(cursor):
    counts = {}
    for table in ("transactions", "transaction_lines", "audit_logs"):
        cursor.execute(sql.SQL("SELECT COUNT(*) FROM {};").format(sql.Identifier(table)))
        counts[table] = int(cursor.fetchone()[0])
    return counts


def scale_data(conn, base_counts):
    target_transactions = max(20_000, base_counts["transactions"] * 25)
    target_logs = max(25_000, base_counts["audit_logs"] * 25)
    extra_transactions = target_transactions - base_counts["transactions"]
    extra_logs = target_logs - base_counts["audit_logs"]
    extra_lines = max(60_000 - base_counts["transaction_lines"], extra_transactions * 3)

    with conn.cursor() as cursor:
        cursor.execute("ALTER TABLE transactions DISABLE TRIGGER USER;")
        cursor.execute("ALTER TABLE transaction_lines DISABLE TRIGGER USER;")
        cursor.execute(
            """
            INSERT INTO transactions (
                txn_type, location_id, warehouse_id, supplier_id, user_id,
                reference_no, department_requestor, txn_date, remarks
            )
            SELECT
                CASE WHEN mod(n, 5) = 0 THEN 'RECEIVING' ELSE 'ISSUE' END,
                mod(n, 4) + 1,
                mod(n, 8) + 1,
                CASE WHEN mod(n, 5) = 0 THEN mod(n, 12) + 1 ELSE NULL END,
                mod(n, 20) + 1,
                'V44-SCALE-' || lpad(n::TEXT, 8, '0'),
                CASE mod(n, 3)
                    WHEN 0 THEN 'Housekeeping'
                    WHEN 1 THEN 'Kitchen'
                    ELSE 'Front Office'
                END,
                TIMESTAMP '2026-08-01' + (mod(n, 150) * INTERVAL '1 day'),
                'Deterministic v4.4 scale benchmark row'
            FROM generate_series(1, %s) AS source(n);
            """,
            (extra_transactions,),
        )
        cursor.execute(
            """
            INSERT INTO transaction_lines (
                txn_id, item_id, quantity, uom, unit_price, batch_no
            )
            SELECT
                txn.txn_id,
                mod(txn.txn_id + line_number.n, 40) + 1,
                mod(txn.txn_id + line_number.n, 50) + 1,
                'unit',
                5.00 + mod(txn.txn_id + line_number.n, 75),
                'V44-SCALE-BATCH'
            FROM generate_series(%s, %s) AS txn(txn_id)
            CROSS JOIN LATERAL generate_series(1, %s) AS line_number(n);
            """,
            (
                base_counts["transactions"] + 1,
                target_transactions,
                max(3, (extra_lines + extra_transactions - 1) // extra_transactions),
            ),
        )
        cursor.execute("ALTER TABLE transactions ENABLE TRIGGER USER;")
        cursor.execute("ALTER TABLE transaction_lines ENABLE TRIGGER USER;")
        cursor.execute(
            """
            INSERT INTO audit_logs (
                transaction_id, item_id, flag_type, discrepancy_amount,
                discrepancy_unit, severity_level, details, log_timestamp
            )
            SELECT
                mod(n, %s) + %s,
                mod(n, 40) + 1,
                CASE mod(n, 4)
                    WHEN 0 THEN 'HOARDING_ALERT'
                    WHEN 1 THEN 'PHANTOM_RETURN'
                    WHEN 2 THEN 'STOCK_DISCREPANCY'
                    ELSE 'SAFETY_STOCK_BREACH'
                END,
                mod(n, 100) + 1,
                'UNITS',
                CASE WHEN mod(n, 10) = 0 THEN 'CRITICAL' ELSE 'HIGH' END,
                'Deterministic v4.4 scale benchmark audit row',
                TIMESTAMP '2026-08-01' + (mod(n, 150) * INTERVAL '1 day')
            FROM generate_series(1, %s) AS source(n);
            """,
            (
                extra_transactions,
                base_counts["transactions"] + 1,
                extra_logs,
            ),
        )
    conn.commit()
    return target_transactions, target_logs


def explain_median(cursor, query):
    explain_sql = "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + query
    samples = []
    for _run in range(4):
        cursor.execute(explain_sql)  # nosec: query is selected from the fixed benchmark map.
        payload = cursor.fetchone()[0][0]
        if _run == 0:
            continue
        plan = payload["Plan"]
        scan_nodes = []
        stack = [plan]
        while stack:
            current = stack.pop()
            node_type = current.get("Node Type", "")
            if "Scan" in node_type:
                scan_nodes.append(node_type)
            stack.extend(current.get("Plans", []))
        samples.append(
            {
                "execution_time_ms": float(payload["Execution Time"]),
                "shared_hit_buffers": int(plan.get("Shared Hit Blocks", 0)),
                "shared_read_buffers": int(plan.get("Shared Read Blocks", 0)),
                "scan_types": sorted(set(scan_nodes)),
            }
        )
    return {
        "median_execution_time_ms": round(
            statistics.median(sample["execution_time_ms"] for sample in samples), 3
        ),
        "shared_hit_buffers": int(
            statistics.median(sample["shared_hit_buffers"] for sample in samples)
        ),
        "shared_read_buffers": int(
            statistics.median(sample["shared_read_buffers"] for sample in samples)
        ),
        "scan_types": sorted(
            {scan for sample in samples for scan in sample["scan_types"]}
        ),
    }


def measure_variant(conn, scale_label, variant):
    measurements = {}
    with conn.cursor() as cursor:
        for label, query in QUERIES.items():
            measurements[label] = explain_median(cursor, query)
        q4 = KPI_CACHE_QUERY if variant == "after" else RAW_KPI_QUERY
        measurements["Q4 KPI Cache Read"] = explain_median(cursor, q4)

        refresh_ms = None
        if variant == "after":
            refresh_samples = []
            for _run in range(4):
                started = time.perf_counter()
                cursor.execute("REFRESH MATERIALIZED VIEW mv_executive_kpi_cache;")
                conn.commit()
                elapsed = (time.perf_counter() - started) * 1000
                if _run:
                    refresh_samples.append(elapsed)
            refresh_ms = round(statistics.median(refresh_samples), 3)
    return {"scale": scale_label, "variant": variant, "queries": measurements,
            "materialized_view_refresh_median_ms": refresh_ms}


def compare_variants(before, after):
    comparisons = {}
    for query_name, before_metrics in before["queries"].items():
        after_metrics = after["queries"][query_name]
        before_ms = before_metrics["median_execution_time_ms"]
        after_ms = after_metrics["median_execution_time_ms"]
        comparisons[query_name] = {
            "before": before_metrics,
            "after": after_metrics,
            "speedup_factor": round(before_ms / after_ms, 3) if after_ms else None,
            "shared_hit_buffers_delta": (
                after_metrics["shared_hit_buffers"] - before_metrics["shared_hit_buffers"]
            ),
        }
    return comparisons


def benchmark_scale(conn, label):
    with conn.cursor() as cursor:
        drop_tuning_objects(cursor)
    conn.commit()
    with conn.cursor() as cursor:
        cursor.execute("ANALYZE;")
    conn.commit()
    before = measure_variant(conn, label, "before")
    install_tuning(conn)
    with conn.cursor() as cursor:
        cursor.execute("ANALYZE;")
    conn.commit()
    after = measure_variant(conn, label, "after")
    return {
        "before": before,
        "after": after,
        "comparisons": compare_variants(before, after),
    }


def run():
    compose, init_mounts, mock_data_dir = inspect_compose()
    del compose
    config = connection_config()
    configured_db = os.getenv("PGDATABASE", "inventory_db")
    if configured_db == SCALE_DATABASE:
        raise RuntimeError("PGDATABASE points to the reserved scale database.")

    conn = None
    database_created = False
    admin = None
    try:
        admin = psycopg2.connect(dbname="postgres", **config)
        admin.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
        with admin.cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_database WHERE datname = %s;", (SCALE_DATABASE,))
            if cursor.fetchone():
                raise RuntimeError(
                    f"{SCALE_DATABASE} already exists; refusing to reuse or drop it."
                )
            cursor.execute(
                sql.SQL("CREATE DATABASE {}").format(sql.Identifier(SCALE_DATABASE))
            )
            database_created = True
        admin.close()
        admin = None

        conn = bootstrap_temp_database(init_mounts, mock_data_dir, config)
        with conn.cursor() as cursor:
            base_counts = count_rows(cursor)
        baseline = benchmark_scale(conn, "seed baseline")

        with conn.cursor() as cursor:
            drop_tuning_objects(cursor)
        conn.commit()
        target_transactions, target_logs = scale_data(conn, base_counts)
        conn.commit()
        conn.autocommit = True
        with conn.cursor() as cursor:
            for table in ("transactions", "transaction_lines", "audit_logs"):
                cursor.execute(
                    sql.SQL("VACUUM ANALYZE {}").format(sql.Identifier(table))
                )
        conn.autocommit = False

        with conn.cursor() as cursor:
            scaled_counts = count_rows(cursor)
            cursor.execute("SELECT is_valid, total_checked FROM fn_verify_audit_chain();")
            chain_valid, checked_rows = cursor.fetchone()
            if not chain_valid:
                raise RuntimeError("Scale load produced an invalid audit hash chain.")
            if scaled_counts["transactions"] < target_transactions:
                raise RuntimeError("Transaction scale target was not reached.")
            if scaled_counts["transaction_lines"] < 60_000:
                raise RuntimeError("Transaction-line scale target was not reached.")
            if scaled_counts["audit_logs"] < target_logs:
                raise RuntimeError("Audit-log scale target was not reached.")

        scaled = benchmark_scale(conn, "simulated hotel scale")
        result = {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "database": SCALE_DATABASE,
            "method": {
                "baseline": "Compose clean-room seed; custom 09 tuning indexes and MV removed.",
                "scale_load": (
                    "Deterministic INSERT/SELECT generate_series; transaction and line user "
                    "triggers disabled only during temporary bulk load; audit hash trigger "
                    "remained enabled."
                ),
                "warmup_runs": 1,
                "measured_runs": 3,
                "scale_targets": {
                    "transactions": target_transactions,
                    "transaction_lines": 60_000,
                    "audit_logs": target_logs,
                },
                "audit_chain": {"is_valid": chain_valid, "rows_checked": checked_rows},
            },
            "row_counts": {"baseline": base_counts, "scaled": scaled_counts},
            "benchmark": {
                "seed_baseline": baseline,
                "simulated_hotel_scale": scaled,
            },
        }
        output = ROOT / "reports" / "scale_benchmark_results.json"
        output.parent.mkdir(exist_ok=True)
        output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(
            f"Scale benchmark saved: {output.relative_to(ROOT)} "
            f"({scaled_counts['transactions']:,} transactions, "
            f"{scaled_counts['transaction_lines']:,} lines, "
            f"{scaled_counts['audit_logs']:,} audit rows)."
        )
        return result
    finally:
        if conn is not None:
            conn.rollback()
            conn.close()
        if admin is not None:
            admin.close()
        if database_created:
            cleanup = psycopg2.connect(dbname="postgres", **config)
            cleanup.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
            try:
                with cleanup.cursor() as cursor:
                    try:
                        cursor.execute(
                            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                                sql.Identifier(SCALE_DATABASE)
                            )
                        )
                    except psycopg2.Error:
                        cursor.execute(
                            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                            "WHERE datname = %s AND pid <> pg_backend_pid();",
                            (SCALE_DATABASE,),
                        )
                        cursor.execute(
                            sql.SQL("DROP DATABASE IF EXISTS {}").format(
                                sql.Identifier(SCALE_DATABASE)
                            )
                        )
                print(f"Scale database cleanup: dropped {SCALE_DATABASE}.")
            finally:
                cleanup.close()


if __name__ == "__main__":
    try:
        run()
    except Exception as error:
        print(f"Scale benchmark failed: {error}", file=sys.stderr)
        raise
