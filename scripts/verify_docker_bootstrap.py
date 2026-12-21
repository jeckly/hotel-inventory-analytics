"""Verify Docker Compose PostgreSQL init ordering and optionally bootstrap a temp DB."""

import argparse
import os
import re
import sys
from pathlib import Path

import psycopg2
import yaml
from psycopg2 import sql
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT


ROOT = Path(__file__).resolve().parents[1]
COMPOSE_FILE = ROOT / "docker-compose.yml"
DOCKERFILE = ROOT / "Dockerfile"
REQUIREMENTS_FILE = ROOT / "requirements.txt"
TEMP_DATABASE = "inventory_db_smoke_v432"
COPY_PATTERN = re.compile(
    r"COPY\s+(.+?)\s+FROM\s+'(/mock_data/[^']+)'\s+WITH\s*\(([^;]+)\);",
    re.IGNORECASE | re.DOTALL,
)


def fail(message):
    raise RuntimeError(message)


def _mount_parts(mount):
    parts = mount.split(":")
    if len(parts) < 2:
        return None, None
    return parts[0], parts[1]


def inspect_compose():
    if not COMPOSE_FILE.is_file():
        fail("docker-compose.yml is missing.")
    if not DOCKERFILE.is_file():
        fail("Dockerfile is missing.")
    if not REQUIREMENTS_FILE.is_file():
        fail("requirements.txt is missing.")

    with COMPOSE_FILE.open(encoding="utf-8") as file:
        compose = yaml.safe_load(file)
    if not isinstance(compose, dict) or not isinstance(compose.get("services"), dict):
        fail("Compose YAML must define a services mapping.")

    services = compose["services"]
    for service_name in ("postgres", "api", "dashboard"):
        if service_name not in services:
            fail(f"Required Compose service is missing: {service_name}")

    requirements = {
        line.strip().lower().replace("_", "-")
        for line in REQUIREMENTS_FILE.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    for package in ("streamlit", "fastapi", "uvicorn", "psycopg2-binary"):
        if not any(item.split("<")[0].split(">")[0].split("=")[0] == package for item in requirements):
            fail(f"requirements.txt does not declare {package}.")

    dockerfile_text = DOCKERFILE.read_text(encoding="utf-8")
    for marker in ("COPY requirements.txt", "pip install", '"streamlit"', '"app_dashboard.py"'):
        if marker not in dockerfile_text:
            fail(f"Dockerfile is missing expected runtime instruction: {marker}")

    for service_name in ("api", "dashboard"):
        build = services[service_name].get("build", {})
        if build.get("context") != "." or build.get("dockerfile") != "Dockerfile":
            fail(f"{service_name} must build from the repository Dockerfile.")

    api_command = services["api"].get("command", [])
    if not any("uvicorn" in str(part) for part in api_command):
        fail("API service must override the Dockerfile Streamlit command with Uvicorn.")
    api_healthcheck = services["api"].get("healthcheck", {})
    if "localhost:8000/health" not in " ".join(
        str(part) for part in api_healthcheck.get("test", [])
    ):
        fail("API service must override the inherited Streamlit healthcheck with /health.")

    api_environment = services["api"].get("environment", {})
    api_key_value = api_environment.get("AUDIT_API_KEY", "")
    if not isinstance(api_key_value, str) or "${AUDIT_API_KEY" not in api_key_value:
        fail("API service must receive AUDIT_API_KEY through Compose interpolation.")
    legacy_key = "hotel-audit-dev-key-" + "2026"
    if legacy_key in COMPOSE_FILE.read_text(encoding="utf-8"):
        fail("Compose contains a hardcoded legacy API key.")

    init_mounts = []
    for mount in services["postgres"].get("volumes", []):
        source, target = _mount_parts(mount)
        if not source or not target or not source.startswith("."):
            continue
        local_path = (ROOT / source).resolve()
        if not local_path.exists():
            fail(f"Compose bind mount source is missing: {source}")
        if target.startswith("/docker-entrypoint-initdb.d/"):
            init_name = Path(target).name
            match = re.match(r"^(\d+)_.*\.sql$", init_name)
            if not match:
                fail(f"Init SQL target must have a numeric prefix and .sql suffix: {target}")
            init_mounts.append((int(match.group(1)), target, local_path))

    init_mounts.sort(key=lambda row: row[0])
    numbers = [row[0] for row in init_mounts]
    if not init_mounts or numbers != list(range(1, len(numbers) + 1)):
        fail(f"Init SQL ordering has gaps or collisions: {numbers}")
    if len({row[1] for row in init_mounts}) != len(init_mounts):
        fail("Compose contains colliding init target paths.")

    mock_data_mounts = [
        (source, target)
        for source, target in (
            _mount_parts(mount) for mount in services["postgres"].get("volumes", [])
        )
        if source and target == "/mock_data"
    ]
    if not mock_data_mounts:
        fail("PostgreSQL Compose service does not mount /mock_data.")

    print(
        f"STATIC OK: Compose YAML valid; {len(init_mounts)} init SQL mounts are "
        f"contiguous and ordered; all bind sources exist."
    )
    print("Init order: " + " -> ".join(row[2].relative_to(ROOT).as_posix() for row in init_mounts))
    print("Compose initializes 13 numbered SQL files; the repository's 14th SQL file,")
    print("import_csv.sql, is a separate psql \\copy script and is not a Compose init mount.")
    return compose, init_mounts, (ROOT / mock_data_mounts[0][0]).resolve()


def _copy_server_csv_statements(script_text, mock_data_dir, cursor):
    """Run Compose COPY statements using client-side file reads for local smoke tests."""

    def replace(match):
        table_columns, server_path, options = match.groups()
        csv_name = Path(server_path).name
        csv_path = mock_data_dir / csv_name
        if not csv_path.is_file():
            fail(f"Server-side COPY references missing local CSV: {csv_path}")
        statement = f"COPY {table_columns} FROM STDIN WITH ({options});"
        with csv_path.open("r", encoding="utf-8", newline="") as csv_file:
            cursor.copy_expert(statement, csv_file)
        return ""

    rewritten, count = COPY_PATTERN.subn(replace, script_text)
    if count == 0:
        fail("No Docker COPY statements were found in the CSV init script.")
    return rewritten, count


def run_temp_database(init_mounts, mock_data_dir):
    config = {
        "host": os.getenv("PGHOST", "localhost"),
        "port": int(os.getenv("PGPORT", "5432")),
        "user": os.getenv("PGUSER", "postgres"),
        "password": os.getenv("PGPASSWORD", "postgres"),
    }
    configured_database = os.getenv("PGDATABASE", "inventory_db")
    if configured_database == TEMP_DATABASE:
        fail("Refusing to use the configured application database as the smoke database.")

    admin_conn = None
    created = False
    try:
        admin_conn = psycopg2.connect(dbname="postgres", **config)
        admin_conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
        with admin_conn.cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_database WHERE datname = %s;", (TEMP_DATABASE,))
            if cursor.fetchone():
                fail(
                    f"{TEMP_DATABASE} already exists; refusing to reuse or drop an "
                    "unowned database."
                )
            try:
                cursor.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(TEMP_DATABASE)))
            except psycopg2.errors.InsufficientPrivilege as exc:
                print(f"TEMP DB SKIPPED: PostgreSQL user lacks CREATEDB: {exc}")
                return
            created = True
        admin_conn.close()
        admin_conn = None

        conn = psycopg2.connect(dbname=TEMP_DATABASE, **config)
        try:
            with conn.cursor() as cursor:
                for _number, target, source in init_mounts:
                    content = source.read_text(encoding="utf-8")
                    if source.name == "02_docker_import_csv.sql":
                        content, copy_count = _copy_server_csv_statements(
                            content,
                            mock_data_dir,
                            cursor,
                        )
                        print(
                            f"LOCAL COPY ADAPTATION: {copy_count} Docker server-side "
                            "COPY statements read from local mock_data via STDIN."
                        )
                    if content.strip():
                        cursor.execute(content)
                    print(f"BOOTSTRAP OK: {target}")

                cursor.execute(
                    "SELECT is_valid, total_checked, broken_at_log_id "
                    "FROM fn_verify_audit_chain();"
                )
                ledger = cursor.fetchone()
                if not ledger[0]:
                    fail(f"Temporary DB audit chain is invalid: {ledger}")

                checks = {
                    "rbac": "SELECT COUNT(*), COUNT(*) FILTER "
                    "(WHERE sod_compliance_status LIKE 'COMPLIANT%') "
                    "FROM v_security_governance_status;",
                    "benchmark": "SELECT COUNT(*) FROM v_property_benchmark_scorecard;",
                    "procurement": "SELECT COUNT(*) FROM v_procurement_price_anomalies;",
                    "cases": "SELECT COUNT(*) FROM v_case_resolution_summary;",
                    "periods": "SELECT COUNT(*), COUNT(*) FILTER "
                    "(WHERE period_status = 'CLOSED') "
                    "FROM accounting_periods;",
                }
                results = {}
                for name, query in checks.items():
                    cursor.execute(query)
                    results[name] = cursor.fetchone()
                print(f"TEMP DB CHECKS: ledger={ledger}; views={results}")
        finally:
            conn.rollback()
            conn.close()
    except psycopg2.errors.InsufficientPrivilege as exc:
        print(f"TEMP DB SKIPPED: PostgreSQL privilege is insufficient: {exc}")
    finally:
        if admin_conn is not None:
            admin_conn.close()
        if created:
            cleanup_conn = psycopg2.connect(dbname="postgres", **config)
            cleanup_conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
            try:
                with cleanup_conn.cursor() as cursor:
                    try:
                        cursor.execute(
                            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                                sql.Identifier(TEMP_DATABASE)
                            )
                        )
                    except psycopg2.Error:
                        cursor.execute(
                            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                            "WHERE datname = %s AND pid <> pg_backend_pid();",
                            (TEMP_DATABASE,),
                        )
                        cursor.execute(
                            sql.SQL("DROP DATABASE IF EXISTS {}").format(
                                sql.Identifier(TEMP_DATABASE)
                            )
                        )
                print(f"TEMP DB CLEANUP: dropped {TEMP_DATABASE}.")
            finally:
                cleanup_conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--with-temp-db",
        action="store_true",
        help="Create a dedicated database and replay Compose init SQL, then drop it.",
    )
    args = parser.parse_args()
    try:
        _compose, init_mounts, mock_data_dir = inspect_compose()
        if args.with_temp_db:
            run_temp_database(init_mounts, mock_data_dir)
        else:
            print("TEMP DB NOT REQUESTED; no database connections or changes were made.")
    except Exception as exc:
        print(f"BOOTSTRAP VERIFICATION FAILED: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
