"""Run repository lint, syntax, artifact, hygiene, ledger, and GL release checks."""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

import psycopg2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api.main import app  # noqa: E402


LEGACY_KEY = "hotel-audit-dev-key-" + "2026"
MARKDOWN_LINK = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
HTTP_METHODS = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}


def tracked_python_files():
    tracked = subprocess.check_output(
        ["git", "ls-files", "--cached", "--", "*.py"],
        cwd=ROOT,
        text=True,
    ).splitlines()
    untracked = subprocess.check_output(
        ["git", "ls-files", "--others", "--exclude-standard", "--", "*.py"],
        cwd=ROOT,
        text=True,
    ).splitlines()
    return sorted({path for path in tracked + untracked if (ROOT / path).is_file()})


def local_markdown_link_errors():
    errors = []
    markdown_files = [ROOT / "README.md"]
    docs_dir = ROOT / "docs"
    if docs_dir.exists():
        markdown_files.extend(docs_dir.glob("*.md"))

    for markdown_file in markdown_files:
        content = markdown_file.read_text(encoding="utf-8")
        for match in MARKDOWN_LINK.finditer(content):
            target = match.group(1).strip().split()[0].strip("<>")
            if not target or target.startswith("#"):
                continue
            parsed = urlparse(target)
            if parsed.scheme or parsed.netloc:
                continue
            local_target = (markdown_file.parent / parsed.path).resolve()
            if not local_target.exists():
                errors.append(
                    f"{markdown_file.relative_to(ROOT)}: missing local link {parsed.path}"
                )
    return errors


def check_openapi_snapshot():
    snapshot_path = ROOT / "docs" / "openapi_v4.4.json"
    if not snapshot_path.is_file():
        raise RuntimeError("docs/openapi_v4.4.json is missing.")
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    live = app.openapi()

    def operations(schema):
        return {
            (path, method.lower())
            for path, methods in schema.get("paths", {}).items()
            for method in methods
            if method.lower() in HTTP_METHODS
        }

    if operations(snapshot) != operations(live):
        raise RuntimeError("OpenAPI snapshot paths/methods are stale.")
    if snapshot.get("info", {}).get("version") != app.version:
        raise RuntimeError("OpenAPI snapshot version differs from the running API version.")
    snapshot_scheme = snapshot.get("components", {}).get("securitySchemes", {})
    if not any(
        scheme.get("type") == "apiKey" and scheme.get("name") == "X-API-Key"
        for scheme in snapshot_scheme.values()
    ):
        raise RuntimeError("OpenAPI snapshot is missing the X-API-Key security scheme.")
    print(f"OpenAPI snapshot OK: {len(operations(live))} operations.")


def check_v44_artifacts():
    required = [
        "docs/DATA_DICTIONARY.md",
        "docs/FORENSIC_METHODOLOGY.md",
        "docs/SCALE_BENCHMARK.md",
        "docs/SHOWCASE.md",
        "docs/RELEASE_NOTES_v4.4.0.md",
        "reports/scale_benchmark_results.json",
        "reports/forensic_sensitivity.json",
    ]
    required.extend(
        f"docs/assets/{name}"
        for name in (
            "01_benford_1st_2nd_and_rounding.png",
            "02_property_benchmark_exposure.png",
            "03_staff_risk_scatter.png",
            "04_procurement_anomalies.png",
            "05_scale_benchmark_latency.png",
            "06_forensic_sensitivity_ablation.png",
        )
    )
    missing = [relative for relative in required if not (ROOT / relative).is_file()]
    if missing:
        raise RuntimeError("Missing v4.4 artifacts: " + ", ".join(missing))

    scale = json.loads((ROOT / "reports" / "scale_benchmark_results.json").read_text(encoding="utf-8"))
    forensic = json.loads(
        (ROOT / "reports" / "forensic_sensitivity.json").read_text(encoding="utf-8")
    )
    if scale["row_counts"]["scaled"]["transactions"] <= 10_000:
        raise RuntimeError("Scale benchmark does not include the required production-scale row count.")
    if not {"before", "after"}.issubset(scale["benchmark"]["simulated_hotel_scale"]):
        raise RuntimeError("Scale benchmark is missing its before/after comparison.")
    if not {"benford_second_digit", "rounding_bias", "mad_threshold_sensitivity"}.issubset(forensic):
        raise RuntimeError("Forensic sensitivity report is missing required analysis sections.")
    empty_charts = [
        relative for relative in required
        if relative.endswith(".png") and (ROOT / relative).stat().st_size <= 1_000
    ]
    if empty_charts:
        raise RuntimeError("Empty or undersized v4.4 charts: " + ", ".join(empty_charts))
    print("v4.4 artifact integrity OK: reports, documentation, and six non-empty charts.")


def check_secret_hygiene():
    tracked = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        text=True,
    ).splitlines()
    matches = []
    for relative in tracked:
        path = ROOT / relative
        if not path.is_file():
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if LEGACY_KEY in content:
            matches.append(relative)
    if matches:
        raise RuntimeError(f"Legacy API key literal found in: {', '.join(matches)}")
    print("Secret hygiene OK: no legacy API key literal found.")


def check_database_metrics():
    result = subprocess.run(
        [sys.executable, "cli.py", "verify-ledger"],
        cwd=ROOT,
        text=True,
    )
    if result.returncode:
        raise RuntimeError("python cli.py verify-ledger failed.")

    conn = psycopg2.connect(
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        dbname=os.getenv("PGDATABASE", "inventory_db"),
        user=os.getenv("PGUSER", "postgres"),
        password=os.getenv("PGPASSWORD", "postgres"),
    )
    conn.set_session(readonly=True, autocommit=False)
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT COUNT(*), COALESCE(SUM(debit_eur), 0),
                       COALESCE(SUM(credit_eur), 0)
                FROM gl_journal_entries
                WHERE batch_ref = 'GL-AUDIT-2026-11';
                """
            )
            count, debit, credit = cursor.fetchone()
        if count == 0 or round(float(debit), 2) != round(float(credit), 2):
            raise RuntimeError(
                f"GL batch is unbalanced or empty: lines={count}, debit={debit}, credit={credit}"
            )
        print(
            f"GL check OK: {count} lines, debit={float(debit):.2f}, "
            f"credit={float(credit):.2f}."
        )
    finally:
        conn.rollback()
        conn.close()


def run_command(label, command):
    print(f"\n== {label} ==")
    result = subprocess.run(command, cwd=ROOT)
    if result.returncode:
        raise RuntimeError(f"{label} exited with code {result.returncode}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--with-temp-db", action="store_true")
    args = parser.parse_args()
    try:
        run_command("Repository-wide flake8", ["flake8", "."])
        run_command(
            "Static security AST audit",
            [sys.executable, "scripts/security_audit.py"],
        )
        python_files = tracked_python_files()
        if not python_files:
            raise RuntimeError("No tracked Python files were found.")
        run_command(
            "Tracked Python syntax compilation",
            [sys.executable, "-m", "py_compile", *python_files],
        )
        bootstrap_command = [sys.executable, "scripts/verify_docker_bootstrap.py"]
        if args.with_temp_db:
            bootstrap_command.append("--with-temp-db")
        run_command("Docker bootstrap verification", bootstrap_command)
        check_openapi_snapshot()
        check_v44_artifacts()
        check_secret_hygiene()

        link_errors = local_markdown_link_errors()
        if link_errors:
            raise RuntimeError("Broken local Markdown links:\n" + "\n".join(link_errors))
        print("Markdown link check OK.")
        run_command("pip check", [sys.executable, "-m", "pip", "check"])
        check_database_metrics()
        print("\nRELEASE CHECK PASSED.")
        return 0
    except Exception as exc:
        print(f"\nRELEASE CHECK FAILED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
