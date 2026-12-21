# Forensic Methodology and Sensitivity

This note records the read-only analysis in
`analytics/forensic_sensitivity.py`. The generated values are in
`reports/forensic_sensitivity.json` and reflect the local `inventory_db` read
at generation time. They are descriptive signals for review, not findings of
misconduct.

## Formulas and operating thresholds

For line value or quantity \(x_i\) within each `(department_requestor, item_id)`
group, the modified Z-score is

\[
M_i = 0.6745\,\frac{x_i-\operatorname{median}(x)}{\operatorname{MAD}(x)}
\]

where `MAD = median(|x - median(x)|)`. The current analytical threshold is
`|M_i| > 3.5`, following the commonly used Iglewicz–Hoaglin robust-outlier
screen. A lower threshold is more sensitive and yields more review candidates;
it is not a probability that a row is fraudulent. Constant or zero-MAD groups
use the existing engine's mean-absolute-deviation fallback.

Price deviation is `100 × (unit_price - historical item median) / median`.
The deployed procurement view currently identifies price creep above **15%**.
The grid also recalculates the candidates at 10%, 20%, 30%, and 40%; only
positive overpayment estimates on qualifying lines are included.

Split-voucher sensitivity follows the deployed view's grouping
`(user_id, item_id, transaction date)`: at least two vouchers, combined daily
value at or above the candidate approval limit, and each flagged PO line below
that limit. The current example limit is **€2,000**. This rule is a heuristic,
not proof that orders were intentionally split.

Month-end candidates are ISSUE lines on or after each tested calendar-day
cutoff. Reported shares compare those candidate units/value with the combined
candidate amount plus the day 1–24 baseline. Ratios against that baseline are
also included.

For each positive value, the second significant digit is compared with the
Nigrini second-digit probabilities
\[
P(d)=\sum_{k=1}^{9}\log_{10}\!\left(1+\frac{1}{10k+d}\right), \quad d=0,\ldots,9.
\]
The report uses Pearson chi-square with 9 degrees of freedom and the requested
95% critical value **16.919**, plus mean absolute deviation (MAD) of observed
and expected proportions. The rounding screen measures quantity-unit and
euro-cent final digits; a uniform-digit reference would put 20% in digits 0
and 5 combined. Neither test assumes the operational data should actually be
uniform or Benford-distributed.

## Live sensitivity results

### MAD Z-score grid

Population: 2,471 ISSUE/RETURN transaction lines; affected value is the sum of
the full flagged line values, not an estimated loss.

| `|M_i|` cutoff | Outlier lines | Population | Flagged line value |
|---:|---:|---:|---:|
| 2.5 | 162 | 6.5561% | €13,033.94 |
| 3.0 | 104 | 4.2088% | €8,008.92 |
| 3.5 | 71 | 2.8733% | €4,624.12 |
| 4.0 | 46 | 1.8616% | €2,515.86 |
| 5.0 | 28 | 1.1331% | €1,645.62 |

### Procurement price-creep grid

| Price deviation cutoff | Distinct POs | Lines | Estimated overpayment |
|---:|---:|---:|---:|
| >10% | 6 | 6 | €751.45 |
| >15% | 6 | 6 | €751.45 |
| >20% | 4 | 4 | €116.45 |
| >30% | 3 | 3 | €96.45 |
| >40% | 2 | 2 | €64.45 |

### Month-end and split-voucher sensitivity

| Day cutoff | Candidate unit share vs days 1–24 | Candidate EUR share vs days 1–24 |
|---:|---:|---:|
| ≥25 | 70.3804% | 70.3337% |
| ≥26 | 70.0971% | 70.0445% |
| ≥27 | 69.5232% | 69.5020% |
| ≥28 | 69.4165% | 69.4396% |
| ≥29 | 57.4330% | 56.9881% |
| ≥30 | 45.1559% | 45.6918% |

The selected day cutoff changes capture substantially, so a month-end alert
should retain the threshold and comparison population in its evidence.

| Candidate approval limit | Groups | Distinct POs | Flagged line amount |
|---:|---:|---:|---:|
| €1,000 | 0 | 0 | €0.00 |
| €1,500 | 0 | 0 | €0.00 |
| €2,000 | 3 | 6 | €11,409.00 |
| €2,500 | 3 | 7 | €13,509.00 |
| €3,000 | 3 | 7 | €13,509.00 |

### Second-digit Benford and last-digit screen

| Population | N | Chi-square (df=9) | 95% critical | MAD |
|---|---:|---:|---:|---:|
| Monetary line values (EUR) | 2,408 | 35.910570 | 16.919 | 0.01066688 |
| ISSUE quantities | 2,223 | 34.050647 | 16.919 | 0.00976919 |

Both samples exceed the stated chi-square critical value. This means the
observed distributions differ from the theoretical second-digit distribution
in this dataset; it does not identify a cause or establish anomalous intent.

| Values | Ending in 0 or 5 | Uniform reference | Chi-square vs 10 uniform digits |
|---|---:|---:|---:|
| Quantity units, N=2,408 | 21.5532% | 20.0% | 21.576412 |
| EUR cents, N=2,408 | 93.4801% | 20.0% | 14,712.124585 |

Monetary values are heavily rounded to 0/5 euro cents. That pattern is
consistent with the synthetic price/quantity construction and currency
rounding; it should not be treated as an independent fraud signal.

### Rule/MAD overlap

The linked `HOARDING_ALERT` rule identified 957 distinct transaction lines;
the MAD 3.5 screen identified 71. Their intersection is 48 lines, with a
Jaccard index of **0.048980** (48 / 980 union lines). The low overlap is
expected from different definitions: one is a calendar/quantity rule and the
other is a within-group robust outlier screen.

## Limitations

- The synthetic dataset is intentionally adversarial and contains seeded
  month-end spikes, phantom returns, procurement price patterns, and rounded
  amounts. It is not a representative hotel population.
- Promo pricing, seasonality, holidays, package-size changes, inventory
  conversions, and genuine large events can produce false positives.
- Benford expectations are not universal. Quantities are bounded and
  operationally discrete; monetary amounts are constrained by unit prices
  and currency precision. Sample size and data-generation choices affect the
  chi-square statistic.
- Threshold results are deterministic for the current database state but
  change as records change. Re-run `python -m analytics.forensic_sensitivity`
  to regenerate the JSON. The script opens the database read-only and rolls
  back its read transaction; it does not overwrite the legacy
  `reports/forensic_math_summary.json`.
