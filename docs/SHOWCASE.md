# v4.4.0 Visual Reviewer Showcase

These six figures use current local PostgreSQL views and the deterministic
forensic and benchmark reports. They are descriptive review aids, not
stand-alone evidence of intent or proof that an index will improve every
workload.

## Forensic diagnostics

![Benford first/second digit and final-digit rounding diagnostics](assets/01_benford_1st_2nd_and_rounding.png)

**Executive takeaway:** The second-digit samples differ from their theoretical
reference, while EUR cents are heavily rounded to 0/5. These are dataset-level
signals; seeded prices and currency precision are plausible contributors.

## Property exposure

![Property outbound leakage, inbound overpayment, leakage rate, and governance grade](assets/02_property_benchmark_exposure.png)

**Executive takeaway:** The side-by-side view separates outbound inventory
exposure from inbound procurement overpayment and places both beside each
property's leakage rate and governance grade.

## Staff risk signals

![Staff hoarding and phantom-return risk scatter plot](assets/03_staff_risk_scatter.png)

**Executive takeaway:** Hoarding and phantom-return counts are distinct signals;
bubble size provides a view of estimated financial exposure, and the most
exposed critical watchlist records are labeled for follow-up.

## Procurement anomalies

![Procurement anomaly price deviation and estimated overpayment](assets/04_procurement_anomalies.png)

**Executive takeaway:** The 15% price-creep cutoff is visible alongside the
estimated overpayment for price creep, split-voucher, and combined-risk
records; split structuring can occur even without a positive price deviation.

## Scale benchmark

![Before/after query latency and buffer hits at seed and simulated scale](assets/05_scale_benchmark_latency.png)

**Executive takeaway:** The materialized KPI read is markedly faster in this
local sample, while the Q1 and Q3 results show why indexes must be measured
per query and data distribution rather than assumed to be universally faster.

## Forensic threshold sensitivity

![MAD outlier and price-creep threshold sensitivity](assets/06_forensic_sensitivity_ablation.png)

**Executive takeaway:** Tighter MAD thresholds and higher procurement price
cutoffs reduce the review population; the selected production thresholds
should be governed and interpreted with the documented false-positive risks.

## Supporting material

- [HTML investigation memo](../reports/Executive_Audit_Investigation_Memo.html)
- [HTML board pitch deck](../reports/Executive_Board_Presentation.html)
- [OpenAPI v4.4.0 snapshot](openapi_v4.4.json)
- [Architecture and data model](ARCHITECTURE_AND_DATA_MODEL.md)
- [STAR case study](CASE_STUDY_STAR.md)
- [Live data dictionary](DATA_DICTIONARY.md)
- [Forensic methodology](FORENSIC_METHODOLOGY.md)
- [Scale benchmark methodology](SCALE_BENCHMARK.md)
- [v4.4.0 release notes](RELEASE_NOTES_v4.4.0.md)
