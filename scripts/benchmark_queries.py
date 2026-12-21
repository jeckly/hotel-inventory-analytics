"""
scripts/benchmark_queries.py
============================
PostgreSQL EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) Performance Benchmark (v4.0).

Measures real execution time (ms) and Shared Hit Buffers across heavy analytical
queries BEFORE vs. AFTER `09_performance_tuning.sql` composite indexes and
`mv_executive_kpi_cache` materialized view optimization.

Usage:
  python scripts/benchmark_queries.py
"""

import json
import os
from typing import Any, Dict, List, Tuple

import psycopg2
from psycopg2 import sql

TUNING_INDEXES = [
    "idx_txn_type_date_dept_cov",
    "idx_txn_issue_partial_cov",
    "idx_txnlines_txn_item_cov",
    "idx_txnlines_item_txn_cov",
    "idx_audit_flag_sev_item_cov",
]

BENCHMARK_QUERIES: List[Tuple[str, str]] = [
    (
        "Q1: Month-End Hoarding Breakdown (transactions x transaction_lines)",
        """
        SELECT
            CASE WHEN EXTRACT(DAY FROM t.txn_date) >= 28 THEN 'Month-End' ELSE 'Normal' END AS period,
            t.department_requestor,
            COUNT(DISTINCT t.txn_id) AS orders,
            SUM(tl.quantity) AS total_units,
            ROUND(SUM(tl.quantity * tl.unit_price), 2) AS total_eur
        FROM transactions t
        JOIN transaction_lines tl ON t.txn_id = tl.txn_id
        WHERE t.txn_type = 'ISSUE'
        GROUP BY 1, 2
        ORDER BY total_eur DESC;
        """,
    ),
    (
        "Q2: Specific SKU Consumption Rollup (Covering Index Scan)",
        """
        SELECT
            tl.item_id,
            SUM(tl.quantity) AS total_qty,
            ROUND(SUM(tl.quantity * tl.unit_price), 2) AS total_eur
        FROM transaction_lines tl
        JOIN transactions t ON tl.txn_id = t.txn_id
        WHERE tl.item_id BETWEEN 15 AND 25
          AND t.txn_type = 'ISSUE'
        GROUP BY tl.item_id
        ORDER BY tl.item_id;
        """,
    ),
    (
        "Q3: Audit Summary Aggregation (audit_logs x transaction_lines x items)",
        """
        SELECT
            al.flag_type,
            al.severity_level,
            COUNT(*) AS total_incidents,
            SUM(al.discrepancy_amount) AS total_units,
            ROUND(SUM(al.discrepancy_amount * COALESCE(tl.unit_price, i.unit_cost, 0)), 2) AS impact_eur
        FROM audit_logs al
        LEFT JOIN transaction_lines tl ON al.transaction_id = tl.txn_id AND al.item_id = tl.item_id
        LEFT JOIN items i ON al.item_id = i.item_id
        GROUP BY al.flag_type, al.severity_level
        ORDER BY total_incidents DESC;
        """,
    ),
]


def get_conn():
    return psycopg2.connect(
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        dbname=os.getenv("PGDATABASE", "inventory_db"),
        user=os.getenv("PGUSER", "postgres"),
        password=os.getenv("PGPASSWORD", "postgres"),
    )


def run_explain(cur, sql_text: str, runs: int = 3) -> Dict[str, Any]:
    """Execute EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) and take median timing cleanly."""
    explain_sql = f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql_text}"
    samples = []
    for _ in range(runs):
        cur.execute(explain_sql)  # nosec: sql_text is selected from fixed benchmark queries.
        payload = cur.fetchone()[0][0]
        plan = payload["Plan"]
        exec_ms = float(payload["Execution Time"])
        shared_hit = int(plan.get("Shared Hit Blocks", 0))
        shared_read = int(plan.get("Shared Read Blocks", 0))
        samples.append(
            {
                "execution_time_ms": round(exec_ms, 3),
                "shared_hit_buffers": shared_hit,
                "shared_read_buffers": shared_read,
                "node_type": plan.get("Node Type", "Unknown"),
            }
        )
    samples.sort(key=lambda x: x["execution_time_ms"])
    return samples[len(samples) // 2]


def run_benchmark(output_json_path: str = None) -> List[Dict[str, Any]]:
    """Compare query plans & buffer usage before vs after 09_performance_tuning.sql."""
    # Ensure tuning objects exist first & refresh visibility map for Index-Only Scans
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    tuning_path = os.path.join(base_dir, "09_performance_tuning.sql")

    conn = get_conn()
    conn.autocommit = True
    with conn.cursor() as cur:
        with open(tuning_path, "r", encoding="utf-8") as f:
            cur.execute(f.read())
        cur.execute("VACUUM ANALYZE transactions;")
        cur.execute("VACUUM ANALYZE transaction_lines;")
        cur.execute("VACUUM ANALYZE audit_logs;")
        cur.execute("VACUUM ANALYZE mv_executive_kpi_cache;")
    conn.close()

    # 1. Measure BEFORE (drop v4 tuning indexes temporarily inside rollback txn)
    before_metrics: Dict[str, Dict[str, Any]] = {}
    conn_before = get_conn()
    conn_before.autocommit = False
    try:
        with conn_before.cursor() as cur:
            for idx_name in TUNING_INDEXES:
                cur.execute(
                    sql.SQL("DROP INDEX IF EXISTS {}").format(sql.Identifier(idx_name))
                )
            cur.execute("ANALYZE;")
            for label, sql_text in BENCHMARK_QUERIES:
                before_metrics[label] = run_explain(cur, sql_text)
    finally:
        conn_before.rollback()
        conn_before.close()

    # 2. Measure AFTER (with composite covering indexes + Materialized View active)
    after_metrics: Dict[str, Dict[str, Any]] = {}
    conn_after = get_conn()
    conn_after.autocommit = True
    try:
        with conn_after.cursor() as cur:
            cur.execute("ANALYZE;")
            for label, sql_text in BENCHMARK_QUERIES:
                after_metrics[label] = run_explain(cur, sql_text)
            mv_label = "Q4: Materialized KPI Cache Read (mv_executive_kpi_cache)"
            after_metrics[mv_label] = run_explain(
                cur,
                "SELECT flag_type, severity_level, total_incidents, "
                "total_discrepancy_units, estimated_financial_impact_eur "
                "FROM mv_executive_kpi_cache ORDER BY total_incidents DESC;",
            )
            before_metrics[mv_label] = before_metrics[BENCHMARK_QUERIES[2][0]]
    finally:
        conn_after.close()

    results = []
    for label in list(before_metrics.keys()):
        b = before_metrics[label]
        a = after_metrics[label]
        b_ms = b["execution_time_ms"]
        a_ms = a["execution_time_ms"]
        speedup = round(((b_ms - a_ms) / b_ms) * 100.0, 1) if b_ms > 0 else 0.0
        b_buf = b["shared_hit_buffers"] + b["shared_read_buffers"]
        a_buf = a["shared_hit_buffers"] + a["shared_read_buffers"]
        buf_red = round(((b_buf - a_buf) / b_buf) * 100.0, 1) if b_buf > 0 else 0.0
        results.append(
            {
                "query": label,
                "before_ms": b_ms,
                "after_ms": a_ms,
                "speedup_pct": speedup,
                "before_buffers": b_buf,
                "after_buffers": a_buf,
                "buffer_reduction_pct": buf_red,
            }
        )

    if output_json_path:
        os.makedirs(os.path.dirname(output_json_path), exist_ok=True)
        with open(output_json_path, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2)

    return results


if __name__ == "__main__":
    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_file = os.path.join(root_dir, "reports", "benchmark_results.json")
    rows = run_benchmark(output_json_path=out_file)
    print("=" * 94)
    print("POSTGRESQL EXPLAIN (ANALYZE, BUFFERS) BENCHMARK — BEFORE vs AFTER v4.0 TUNING")
    print("=" * 94)
    print(f"{'Workload':<52} | {'Before (ms)':>11} | {'After (ms)':>10} | {'Before Buf':>10} | {'After Buf':>9}")
    print("-" * 94)
    for r in rows:
        print(
            f"{r['query'][:52]:<52} | {r['before_ms']:>11.3f} | {r['after_ms']:>10.3f} | "
            f"{r['before_buffers']:>10} | {r['after_buffers']:>9}"
        )
    print("=" * 94)
    print(f"Benchmark JSON saved: {out_file}")
