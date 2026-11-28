"""
analytics package — Statistical Fraud Forensics (Benford's Law & MAD Z-Score)
for Hotel Inventory Analytics (v4.0).
"""

from analytics.forensic_math import (
    BENFORD_EXPECTED,
    CHI_SQUARE_CRITICAL_95,
    analyze_benford_distribution,
    compute_modified_z_scores,
    detect_mad_anomalies,
    extract_first_digit,
    run_forensic_analysis,
)

__all__ = [
    "BENFORD_EXPECTED",
    "CHI_SQUARE_CRITICAL_95",
    "analyze_benford_distribution",
    "compute_modified_z_scores",
    "detect_mad_anomalies",
    "extract_first_digit",
    "run_forensic_analysis",
]
