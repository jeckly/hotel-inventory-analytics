"""Generate deterministic, offline showcase charts from live read-only data."""

import json
import os
from pathlib import Path
import sys

import matplotlib
import numpy as np
import psycopg2

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ASSET_DIR = ROOT / "docs" / "assets"
FORENSIC_REPORT = ROOT / "reports" / "forensic_sensitivity.json"
SCALE_REPORT = ROOT / "reports" / "scale_benchmark_results.json"
COLORS = {
    "navy": "#16324F",
    "blue": "#2878B5",
    "teal": "#2A9D8F",
    "orange": "#E69F00",
    "red": "#D1495B",
    "gray": "#75808A",
    "light": "#DCE6EF",
}


def load_json(path):
    with path.open(encoding="utf-8") as source:
        return json.load(source)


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


def query_rows(conn, query):
    with conn.cursor() as cursor:
        cursor.execute(query)
        columns = [column.name for column in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]


def style_axes(ax):
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="y", color=COLORS["light"], linewidth=0.8, zorder=0)
    ax.set_axisbelow(True)


def save_figure(fig, filename):
    fig.savefig(ASSET_DIR / filename, dpi=180, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def chart_benford_rounding(conn, forensic):
    from analytics.forensic_math import (
        analyze_benford_distribution,
        fetch_transaction_lines_for_forensics,
    )

    lines = fetch_transaction_lines_for_forensics(conn)
    target = lines[
        (lines["txn_type"] == "ISSUE")
        | ((lines["txn_type"] == "RETURN") & (lines["category_name"] == "Minibar"))
    ]
    first_eur = analyze_benford_distribution(target["line_value_eur"].tolist())["digits"]
    first_qty = analyze_benford_distribution(target["quantity"].tolist())["digits"]
    second_eur = forensic["benford_second_digit"]["monetary_eur"]["digits"]
    second_qty = forensic["benford_second_digit"]["requisition_quantity"]["digits"]

    fig, axes = plt.subplots(1, 3, figsize=(17, 5.7))
    digits = np.arange(1, 10)
    width = 0.24
    expected = [row["expected_pct"] for row in first_eur]
    axes[0].bar(digits - width, [row["observed_pct"] for row in first_eur], width, label="EUR", color=COLORS["blue"])
    axes[0].bar(digits, [row["observed_pct"] for row in first_qty], width, label="Quantity", color=COLORS["teal"])
    axes[0].bar(digits + width, expected, width, label="Benford expected", color=COLORS["gray"], alpha=0.65)
    axes[0].set(title="First significant digit", xlabel="Digit (1–9)", ylabel="Observed share (%)")
    axes[0].set_xticks(digits)
    axes[0].legend(frameon=False, fontsize=8)

    digits2 = np.arange(10)
    expected2 = [row["expected_pct"] for row in second_eur]
    axes[1].plot(digits2, [row["observed_pct"] for row in second_eur], "o-", color=COLORS["blue"], label="EUR")
    axes[1].plot(digits2, [row["observed_pct"] for row in second_qty], "o-", color=COLORS["teal"], label="Quantity")
    axes[1].plot(digits2, expected2, "--", color=COLORS["gray"], label="Nigrini expected")
    axes[1].set(title="Second significant digit", xlabel="Digit (0–9)", ylabel="Observed share (%)")
    axes[1].set_xticks(digits2)
    axes[1].legend(frameon=False, fontsize=8)

    rounding = forensic["rounding_bias"]
    labels = ["Quantity units", "EUR cents"]
    observed = [
        rounding["quantity"]["ending_0_or_5_pct"],
        rounding["monetary_eur"]["ending_0_or_5_pct"],
    ]
    bars = axes[2].bar(labels, observed, color=[COLORS["teal"], COLORS["orange"]], width=0.58)
    axes[2].axhline(20, linestyle="--", color=COLORS["red"], label="Uniform expectation (20%)")
    axes[2].set(title="Final digit 0 or 5", ylabel="Share (%)", ylim=(0, 100))
    axes[2].legend(frameon=False, fontsize=8)
    for bar, value in zip(bars, observed):
        axes[2].text(bar.get_x() + bar.get_width() / 2, value + 2, f"{value:.1f}%", ha="center", fontsize=9)

    for ax in axes:
        style_axes(ax)
    fig.suptitle("Forensic digit diagnostics — descriptive signals, not proof of intent", fontsize=15, weight="bold")
    fig.tight_layout()
    save_figure(fig, "01_benford_1st_2nd_and_rounding.png")


def chart_property_benchmark(properties):
    labels = [row["property_location"] for row in properties]
    outbound = np.asarray([float(row["outbound_leakage_eur"]) for row in properties])
    inbound = np.asarray([float(row["inbound_overpayment_eur"]) for row in properties])
    rates = [float(row["leakage_rate_pct"] or 0) for row in properties]
    grades = [row["governance_grade"] for row in properties]
    x = np.arange(len(labels))

    fig, ax = plt.subplots(figsize=(11, 6))
    ax.bar(x, outbound, label="Outbound leakage", color=COLORS["blue"])
    ax.bar(x, inbound, bottom=outbound, label="Inbound overpayment", color=COLORS["orange"])
    ax.set_ylabel("Exposure (€)")
    ax.set_xticks(x, labels, rotation=14, ha="right")
    ax.legend(frameon=False, loc="upper left")
    rate_ax = ax.twinx()
    rate_ax.plot(x, rates, color=COLORS["red"], marker="o", linewidth=2, label="Leakage rate")
    rate_ax.set_ylabel("Leakage rate (%)", color=COLORS["red"])
    rate_ax.spines["top"].set_visible(False)
    for index, (rate, grade) in enumerate(zip(rates, grades)):
        rate_ax.annotate(
            f"{rate:.1f}% · Grade {grade}",
            (index, rate),
            xytext=(0, 10),
            textcoords="offset points",
            ha="center",
            fontsize=8,
            color=COLORS["navy"],
        )
    style_axes(ax)
    fig.suptitle("Property benchmark exposure and leakage rate", fontsize=15, weight="bold")
    fig.tight_layout()
    save_figure(fig, "02_property_benchmark_exposure.png")


def chart_staff_risk(staff):
    categories = {
        "CRITICAL_WATCHLIST": COLORS["red"],
        "HIGH_RISK": COLORS["orange"],
        "NORMAL": COLORS["teal"],
    }
    fig, ax = plt.subplots(figsize=(10.5, 6.5))
    for category, color in categories.items():
        rows = [row for row in staff if row["risk_category"] == category]
        if not rows:
            continue
        x = [int(row["hoarding_alert_incidents"]) for row in rows]
        y = [int(row["phantom_return_incidents"]) for row in rows]
        sizes = [45 + np.sqrt(max(float(row["total_financial_loss_eur"]), 0)) * 4 for row in rows]
        ax.scatter(x, y, s=sizes, c=color, alpha=0.7, edgecolors="white", linewidths=0.6, label=category)
    top_staff = sorted(staff, key=lambda row: float(row["total_financial_loss_eur"]), reverse=True)
    for row in [candidate for candidate in top_staff if candidate["risk_category"] == "CRITICAL_WATCHLIST"][:5]:
        ax.annotate(
            row["staff_name"],
            (int(row["hoarding_alert_incidents"]), int(row["phantom_return_incidents"])),
            xytext=(5, 5),
            textcoords="offset points",
            fontsize=8,
        )
    ax.set_xlabel("Hoarding alert incidents")
    ax.set_ylabel("Phantom return incidents")
    ax.legend(frameon=False, title="Risk category")
    style_axes(ax)
    fig.suptitle("Staff risk signals — bubble size represents estimated EUR exposure", fontsize=14, weight="bold")
    fig.tight_layout()
    save_figure(fig, "03_staff_risk_scatter.png")


def chart_procurement(procurement):
    colors = {
        "PRICE_CREEP": COLORS["blue"],
        "SPLIT_VOUCHER_STRUCTURING": COLORS["orange"],
        "COMBINED_PROCUREMENT_RISK": COLORS["red"],
    }
    fig, ax = plt.subplots(figsize=(10.5, 6.5))
    for category, color in colors.items():
        rows = [row for row in procurement if row["anomaly_category"] == category]
        if not rows:
            continue
        sizes = [45 + np.sqrt(abs(float(row["estimated_overpayment_eur"] or 0))) * 3 for row in rows]
        ax.scatter(
            [float(row["price_deviation_pct"] or 0) for row in rows],
            [float(row["estimated_overpayment_eur"] or 0) for row in rows],
            s=sizes,
            c=color,
            alpha=0.72,
            edgecolors="white",
            linewidths=0.6,
            label=category.replace("_", " ").title(),
        )
    ax.axvline(15, color=COLORS["red"], linestyle="--", linewidth=1.5, label="15% price-creep cutoff")
    ax.axhline(0, color=COLORS["gray"], linewidth=0.8)
    ax.set_xlabel("Price deviation from item median (%)")
    ax.set_ylabel("Estimated overpayment (€)")
    ax.legend(frameon=False, fontsize=8)
    style_axes(ax)
    fig.suptitle(
        "Procurement anomalies — bubble size follows absolute estimated overpayment",
        fontsize=14,
        weight="bold",
    )
    fig.tight_layout()
    save_figure(fig, "04_procurement_anomalies.png")


def chart_scale_benchmark(scale):
    benchmark = scale["benchmark"]
    variants = [
        ("Baseline before", benchmark["seed_baseline"]["before"], COLORS["gray"]),
        ("Baseline after", benchmark["seed_baseline"]["after"], COLORS["teal"]),
        ("Scale before", benchmark["simulated_hotel_scale"]["before"], COLORS["orange"]),
        ("Scale after", benchmark["simulated_hotel_scale"]["after"], COLORS["blue"]),
    ]
    query_names = list(benchmark["simulated_hotel_scale"]["before"]["queries"])
    short_labels = [name.split()[0] for name in query_names]
    x = np.arange(len(query_names))
    width = 0.19
    fig, axes = plt.subplots(1, 2, figsize=(14, 6))
    for index, (label, variant, color) in enumerate(variants):
        offset = (index - 1.5) * width
        latency = [variant["queries"][name]["median_execution_time_ms"] for name in query_names]
        buffers = [variant["queries"][name]["shared_hit_buffers"] for name in query_names]
        latency_bars = axes[0].bar(x + offset, latency, width, label=label, color=color)
        axes[1].bar(x + offset, buffers, width, label=label, color=color)
        if index > 1:
            for bar, value in zip(latency_bars, latency):
                axes[0].annotate(
                    f"{value:.1f}",
                    (bar.get_x() + bar.get_width() / 2, bar.get_height()),
                    xytext=(0, 2),
                    textcoords="offset points",
                    ha="center",
                    fontsize=6,
                    rotation=90,
                )
    axes[0].set(title="Median execution time", ylabel="Milliseconds")
    axes[1].set(title="Shared buffer hits", ylabel="Buffers")
    for ax in axes:
        ax.set_xticks(x, short_labels)
        ax.set_xlabel("Query")
        ax.legend(frameon=False, fontsize=8)
        style_axes(ax)
    fig.suptitle("Measured seed vs simulated hotel scale — before and after tuning", fontsize=14, weight="bold")
    fig.tight_layout()
    save_figure(fig, "05_scale_benchmark_latency.png")


def chart_forensic_sensitivity(forensic):
    mad = forensic["mad_threshold_sensitivity"]
    creep = forensic["price_creep_sensitivity"]
    fig, ax = plt.subplots(figsize=(9.5, 6))
    mad_x = [float(row["threshold"]) for row in mad]
    mad_y = [int(row["outlier_lines"]) for row in mad]
    line1 = ax.plot(mad_x, mad_y, "o-", color=COLORS["blue"], linewidth=2, label="MAD outlier lines")
    ax.set_xlabel("Modified Z-score threshold")
    ax.set_ylabel("MAD outlier lines", color=COLORS["blue"])
    ax.tick_params(axis="y", labelcolor=COLORS["blue"])
    price_ax = ax.twinx()
    price_x = [int(row["deviation_threshold_pct"]) for row in creep]
    price_y = [int(row["flagged_pos"]) for row in creep]
    line2 = price_ax.plot(
        price_x,
        price_y,
        "s--",
        color=COLORS["orange"],
        linewidth=2,
        label="Price-creep flagged POs",
    )
    price_ax.set_ylabel("Price-creep flagged purchase orders", color=COLORS["orange"])
    price_ax.tick_params(axis="y", labelcolor=COLORS["orange"])
    price_ax.spines["top"].set_visible(False)
    ax.legend(line1 + line2, [line.get_label() for line in line1 + line2], frameon=False, loc="upper right")
    style_axes(ax)
    fig.suptitle("Detection sensitivity across threshold choices", fontsize=14, weight="bold")
    fig.tight_layout()
    save_figure(fig, "06_forensic_sensitivity_ablation.png")


def main():
    forensic = load_json(FORENSIC_REPORT)
    scale = load_json(SCALE_REPORT)
    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    conn = connect_readonly()
    try:
        properties = query_rows(
            conn,
            """
            SELECT property_location, outbound_leakage_eur, inbound_overpayment_eur,
                   leakage_rate_pct, governance_grade
            FROM v_property_benchmark_scorecard
            ORDER BY property_location;
            """,
        )
        staff = query_rows(
            conn,
            """
            SELECT staff_name, phantom_return_incidents, hoarding_alert_incidents,
                   total_financial_loss_eur, risk_category
            FROM v_department_staff_risk
            ORDER BY risk_score DESC, user_id;
            """,
        )
        procurement = query_rows(
            conn,
            """
            SELECT price_deviation_pct, estimated_overpayment_eur, anomaly_category
            FROM v_procurement_price_anomalies
            WHERE anomaly_category <> 'NORMAL'
            ORDER BY estimated_overpayment_eur DESC NULLS LAST;
            """,
        )
        chart_benford_rounding(conn, forensic)
    finally:
        conn.rollback()
        conn.close()
    chart_property_benchmark(properties)
    chart_staff_risk(staff)
    chart_procurement(procurement)
    chart_scale_benchmark(scale)
    chart_forensic_sensitivity(forensic)
    print(f"Generated six showcase charts in {ASSET_DIR.relative_to(ROOT)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
