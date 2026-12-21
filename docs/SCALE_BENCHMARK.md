# PostgreSQL Scale Benchmark

## Summary

The clean-room Compose seed contained **818 transactions**, **4,278 transaction
lines**, and **1,036 audit rows**. The transaction count is slightly above the
legacy 800-row CSV because later SQL initialization modules add valid accounting
workflow records. The deterministic load increased this to **20,450
transactions (25x)**, **63,174 transaction lines**, and **25,900 audit rows
(25x)** in `inventory_db_scale_v44`. The disposable database was dropped after
the benchmark; production `inventory_db` was not modified.

Each measurement used one discarded warm-up and the median of three
`EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` runs. The comparison removes only the
custom indexes and KPI materialized view from `09_performance_tuning.sql`; the
baseline schema indexes remain. `BEFORE` and `AFTER` results share one warm
database, so these are local comparative measurements, not portable SLAs.
Cache refresh latency is reported separately from repeated cache-read latency.

## Measured plans

`Shared hits` is the plan's `Shared Hit Blocks`; the delta is `AFTER - BEFORE`.
Scan labels show scan nodes found anywhere in the plan tree.

| Scale | Query | Before ms (scan) | After ms (scan) | Speedup | Shared hits before → after (delta) |
|---|---|---:|---:|---:|---:|
| Seed, 818 txns | Q1 Month-End Hoarding | 2.452 (Seq Scan) | 1.474 (Seq Scan) | 1.664x | 99 → 99 (0) |
| Seed, 818 txns | Q2 SKU Consumption | 0.428 (Bitmap Heap/Index, Seq) | 0.526 (Bitmap Heap/Index, Seq) | 0.814x | 61 → 61 (0) |
| Seed, 818 txns | Q3 Live Audit Summary | 5.168 (Index, Seq) | 3.415 (Index Only, Seq) | 1.513x | 3,227 → 3,155 (-72) |
| Seed, 818 txns | Q4 KPI Cache Read | 4.759 (Index, Seq) | 0.015 (Seq Scan) | 317.267x | 3,227 → 1 (-3,226) |
| Scale, 20,450 txns | Q1 Month-End Hoarding | 20.801 (Seq Scan) | 21.589 (Seq Scan) | 0.963x | 1,139 → 1,139 (0) |
| Scale, 20,450 txns | Q2 SKU Consumption | 13.939 (Bitmap Heap/Index, Seq) | 11.719 (Index Only, Seq) | 1.189x | 1,122 → 490 (-632) |
| Scale, 20,450 txns | Q3 Live Audit Summary | 47.175 (Seq Scan) | 75.451 (Index Only, Seq) | 0.625x | 1,650 → 644 (-1,006) |
| Scale, 20,450 txns | Q4 KPI Cache Read | 43.184 (Seq Scan) | 0.021 (Seq Scan) | 2,056.381x | 1,650 → 1 (-1,649) |

The median full materialized-view refresh was **10.837 ms** at seed scale and
**90.987 ms** at simulated scale. A cached read is therefore especially useful
when many dashboard/API reads amortize the refresh cost. Q3's scaled index-only
plan touched fewer shared buffers but ran slower in this sample; this is
evidence against claiming every custom index improves every aggregate.

## Why plans change

PostgreSQL chooses a sequential scan when the table is small, most rows qualify,
or index traversal plus heap visits costs more than reading the table once.
That is expected at seed scale. As row counts grow, a selective predicate can
make a covering index and index-only scan cheaper; the SKU query showed both a
lower buffer count and a modest latency improvement at scale. An aggregate
without a selective filter still has to process much of the source data, and
an index-only scan is not automatically faster than a sequential scan.

The KPI materialized view changes the work rather than merely the scan method:
it precomputes the grouped join, leaving a tiny result to read. Its refresh is
the write/compute trade-off and must be scheduled or triggered in a way that
matches freshness requirements.

## Reproducibility and limits

Run `python scripts/scale_benchmark.py` to replay the Compose SQL into a new
`inventory_db_scale_v44`, generate deterministic `generate_series` data, and
write `reports/scale_benchmark_results.json`. Transaction and line triggers
are disabled only in that isolated database during bulk inserts; the audit
hash-chain trigger remains enabled. The script validates row targets and the
cryptographic chain, then drops the temporary database in `finally`. Docker is
not required; the script adapts the nine server-side CSV `COPY` statements to
local client-side `STDIN`.

This is a synthetic workload measured on one local PostgreSQL instance with
warm-cache repeats. It does not model concurrent hotel traffic, disk-cold
latency, or multi-million-row distributions. Before approaching one million
transactions, benchmark monthly range partitioning on `txn_date`, retention
and archival boundaries, and the extra index/maintenance cost; partitioning
should be adopted only if representative query plans and operational needs
justify it.
