"""Export the FastAPI OpenAPI schema without starting the web server."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DEFAULT_OUTPUT = ROOT / "docs" / "openapi_v4.4.json"


def main():
    sys.path.insert(0, str(ROOT))
    from api.main import app

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Fail if the saved snapshot differs from the live schema without writing it.",
    )
    args = parser.parse_args()
    schema = app.openapi()
    route_count = sum(
        len(methods)
        for methods in schema.get("paths", {}).values()
    )
    if route_count != 13:
        raise SystemExit(f"Expected 13 API operations, found {route_count}.")
    if "X-API-Key" not in json.dumps(schema.get("components", {}).get("securitySchemes", {})):
        raise SystemExit("OpenAPI schema does not declare X-API-Key.")
    if args.check:
        if not args.output.is_file():
            raise SystemExit(f"OpenAPI snapshot is missing: {args.output}")
        saved_schema = json.loads(args.output.read_text(encoding="utf-8"))
        if saved_schema != schema:
            raise SystemExit(f"OpenAPI snapshot is stale: {args.output}")
        print(f"OpenAPI snapshot in sync: {route_count} operations at {args.output.relative_to(ROOT)}.")
        return 0
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(schema, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Exported {route_count} API operations to {args.output.relative_to(ROOT)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
