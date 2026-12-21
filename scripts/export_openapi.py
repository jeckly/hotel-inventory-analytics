"""Export the FastAPI OpenAPI schema without starting the web server."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DEFAULT_OUTPUT = ROOT / "docs" / "openapi_v4.3.json"


def main():
    sys.path.insert(0, str(ROOT))
    from api.main import app

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    schema = app.openapi()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(schema, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    route_count = sum(
        len(methods)
        for methods in schema.get("paths", {}).values()
    )
    if route_count != 13:
        raise SystemExit(f"Expected 13 API operations, found {route_count}.")
    if "X-API-Key" not in json.dumps(schema.get("components", {}).get("securitySchemes", {})):
        raise SystemExit("OpenAPI schema does not declare X-API-Key.")
    print(f"Exported {route_count} API operations to {args.output.relative_to(ROOT)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
