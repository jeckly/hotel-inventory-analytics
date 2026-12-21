"""Audit tracked Python sources for unsafe SQL construction and dangerous APIs."""

import argparse
import ast
import json
import re
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LEGACY_KEY_PATTERN = re.compile(r"hotel-audit-dev-key-\d{4}")
COPY_PATTERN = re.compile(
    r"(?im)^\s*(?:\\COPY|COPY)\s+([A-Za-z_]\w*)\s*\(([^)]*)\)\s+FROM\b"
)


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
    return sorted(
        {
            ROOT / filename
            for filename in tracked + untracked
            if (ROOT / filename).is_file()
        }
    )


def qualified_name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = qualified_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return ""


def is_sql_call(call, canonical_name=qualified_name):
    if not isinstance(call.func, ast.Attribute):
        return False
    method = call.func.attr.lower()
    if method in {"execute", "executemany"}:
        return True
    return method.startswith("read_sql") and canonical_name(call.func.value) in {
        "pd",
        "pandas",
    }


def is_safe_sql_composition(node):
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return False
    if node.func.attr != "format":
        return False
    template = node.func.value
    if not isinstance(template, ast.Call) or qualified_name(template.func).split(".")[-1] != "SQL":
        return False
    if not template.args or not isinstance(template.args[0], ast.Constant):
        return False
    if not isinstance(template.args[0].value, str):
        return False
    for argument in node.args:
        if not isinstance(argument, ast.Call):
            return False
        if qualified_name(argument.func).split(".")[-1] not in {"Identifier", "Literal"}:
            return False
    return True


def dynamic_sql_reason(node, bindings):
    if isinstance(node, ast.Name):
        return bindings.get(node.id)
    if isinstance(node, ast.JoinedStr):
        if any(isinstance(part, ast.FormattedValue) for part in node.values):
            return "f-string interpolation"
    if isinstance(node, ast.BinOp):
        if isinstance(node.op, ast.Add):
            if is_static_string(node, bindings):
                return None
            return "string concatenation"
        if isinstance(node.op, ast.Mod) and isinstance(node.left, ast.Constant):
            if is_static_string(node, bindings):
                return None
            return "percent formatting"
    if isinstance(node, ast.Call):
        if is_safe_sql_composition(node):
            return None
        if isinstance(node.func, ast.Attribute) and node.func.attr == "format":
            if is_static_string(node, bindings):
                return None
            return "str.format() interpolation"
        if qualified_name(node.func).split(".")[-1] == "SQL" and node.args:
            if not isinstance(node.args[0], ast.Constant):
                return "dynamic psycopg SQL template"
    return None


def is_static_string(node, bindings):
    if isinstance(node, ast.Constant):
        return isinstance(node.value, str) or isinstance(node.value, (int, float))
    if isinstance(node, ast.Name):
        return node.id in bindings and bindings[node.id] is None
    if isinstance(node, ast.JoinedStr):
        return all(isinstance(part, ast.Constant) for part in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
        return is_static_string(node.left, bindings) and is_static_string(
            node.right, bindings
        )
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        return (
            node.func.attr == "format"
            and is_static_string(node.func.value, bindings)
            and all(is_static_string(argument, bindings) for argument in node.args)
        )
    return False


class SecurityVisitor(ast.NodeVisitor):
    def __init__(self, path, source):
        self.path = path
        self.source_lines = source.splitlines()
        self.findings = []
        self.bindings = [{}]
        self.aliases = {
            "pickle": "pickle",
            "subprocess": "subprocess",
            "yaml": "yaml",
            "os": "os",
        }

    def canonical_name(self, node):
        name = qualified_name(node)
        if not name:
            return ""
        root, separator, suffix = name.partition(".")
        canonical_root = self.aliases.get(root, root)
        canonical = canonical_root + (separator + suffix if separator else "")
        imported = self.aliases.get(name)
        return imported or canonical

    @property
    def current_bindings(self):
        return self.bindings[-1]

    def add_finding(self, node, message):
        start = max(node.lineno - 1, 0)
        end = min(getattr(node, "end_lineno", node.lineno), len(self.source_lines))
        lines = self.source_lines[start:end]
        if any("# nosec:" in line for line in lines):
            return
        self.findings.append(
            {
                "severity": "HIGH",
                "file": self.path.relative_to(ROOT).as_posix(),
                "line": node.lineno,
                "message": message,
            }
        )

    def visit_FunctionDef(self, node):
        for decorator in node.decorator_list:
            self.visit(decorator)
        self.bindings.append(dict(self.current_bindings))
        for statement in node.body:
            self.visit(statement)
        self.bindings.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node):
        self.bindings.append(dict(self.current_bindings))
        for statement in node.body:
            self.visit(statement)
        self.bindings.pop()

    def visit_Import(self, node):
        for alias in node.names:
            local_name = alias.asname or alias.name.split(".", 1)[0]
            self.aliases[local_name] = alias.name

    def visit_ImportFrom(self, node):
        if node.module:
            for alias in node.names:
                local_name = alias.asname or alias.name
                self.aliases[local_name] = f"{node.module}.{alias.name}"

    def visit_Assign(self, node):
        self.visit(node.value)
        reason = dynamic_sql_reason(node.value, self.current_bindings)
        for target in node.targets:
            self.check_secret_assignment(target, node.value)
            if isinstance(target, ast.Name):
                if reason:
                    self.current_bindings[target.id] = reason
                elif is_static_string(node.value, self.current_bindings):
                    self.current_bindings[target.id] = None
                else:
                    self.current_bindings.pop(target.id, None)

    def visit_AnnAssign(self, node):
        if node.value is not None:
            self.visit(node.value)
            self.check_secret_assignment(node.target, node.value)
            reason = dynamic_sql_reason(node.value, self.current_bindings)
            if isinstance(node.target, ast.Name):
                if reason:
                    self.current_bindings[node.target.id] = reason
                elif is_static_string(node.value, self.current_bindings):
                    self.current_bindings[node.target.id] = None
                else:
                    self.current_bindings.pop(node.target.id, None)

    def visit_Call(self, node):
        name = self.canonical_name(node.func)
        leaf = name.rsplit(".", 1)[-1]
        if leaf in {"eval", "exec"}:
            self.add_finding(node, f"unsafe dynamic code execution via {leaf}()")
        if name in {"pickle.load", "pickle.loads"}:
            self.add_finding(node, f"unsafe deserialization via {name}()")
        if name == "yaml.load":
            safe_loader = any(
                keyword.arg == "Loader"
                and qualified_name(keyword.value).split(".")[-1]
                in {"SafeLoader", "CSafeLoader"}
                for keyword in node.keywords
            )
            if not safe_loader:
                self.add_finding(node, "yaml.load() without SafeLoader")
        if name.startswith("subprocess.") and any(
            keyword.arg == "shell"
            and isinstance(keyword.value, ast.Constant)
            and keyword.value.value is True
            for keyword in node.keywords
        ):
            self.add_finding(node, "subprocess call enables shell=True")
        if is_sql_call(node, self.canonical_name) and node.args:
            reason = dynamic_sql_reason(node.args[0], self.current_bindings)
            if reason:
                self.add_finding(node, f"dynamic SQL passed to {leaf}(): {reason}")
        if name in {"os.getenv", "getenv"} and node.args:
            key = node.args[0]
            if isinstance(key, ast.Constant) and key.value == "AUDIT_API_KEY" and len(node.args) > 1:
                if not isinstance(node.args[1], ast.Constant) or node.args[1].value:
                    self.add_finding(node, "AUDIT_API_KEY has a hardcoded environment fallback")
        self.generic_visit(node)

    def check_secret_assignment(self, target, value):
        for child in ast.walk(value):
            if not isinstance(child, ast.Dict):
                continue
            for key, item in zip(child.keys, child.values):
                if (
                    isinstance(key, ast.Constant)
                    and key.value == "AUDIT_API_KEY"
                    and isinstance(item, ast.Constant)
                    and isinstance(item.value, str)
                    and "test-only" not in item.value.lower()
                ):
                    self.add_finding(item, "AUDIT_API_KEY mock contains a hardcoded string value")
        key_name = None
        if isinstance(target, ast.Name):
            key_name = target.id
        elif isinstance(target, ast.Subscript):
            target_name = self.canonical_name(target.value)
            if target_name == "os.environ" and isinstance(target.slice, ast.Constant):
                key_name = target.slice.value
        if key_name != "AUDIT_API_KEY":
            return
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            if "test-only" not in value.value.lower():
                self.add_finding(target, "AUDIT_API_KEY assigned a hardcoded string value")

    def visit_Constant(self, node):
        if isinstance(node.value, str) and LEGACY_KEY_PATTERN.search(node.value):
            self.add_finding(node, "literal legacy API key pattern found")


def import_copy_targets(path):
    source = path.read_text(encoding="utf-8")
    targets = []
    for table, columns in COPY_PATTERN.findall(source):
        targets.append(
            (
                table.lower(),
                tuple(column.strip().lower() for column in columns.split(",")),
            )
        )
    return targets


def check_import_parity():
    interactive = import_copy_targets(ROOT / "import_csv.sql")
    docker = import_copy_targets(ROOT / "docker" / "02_docker_import_csv.sql")
    if not interactive or not docker:
        return {"ok": False, "message": "Could not parse active COPY targets."}
    if interactive != docker:
        return {
            "ok": False,
            "message": "Active table/column COPY order differs between import scripts.",
            "import_csv_targets": interactive,
            "docker_targets": docker,
        }
    return {
        "ok": True,
        "message": f"{len(interactive)} active COPY targets match in order and columns.",
    }


def audit():
    files = tracked_python_files()
    findings = []
    parse_errors = []
    for path in files:
        try:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(path))
        except (OSError, UnicodeDecodeError, SyntaxError) as error:
            parse_errors.append({"file": str(path.relative_to(ROOT)), "message": str(error)})
            continue
        visitor = SecurityVisitor(path, source)
        visitor.visit(tree)
        findings.extend(visitor.findings)

    parity = check_import_parity()
    if not parity["ok"]:
        findings.append(
            {
                "severity": "HIGH",
                "file": "import_csv.sql / docker/02_docker_import_csv.sql",
                "line": 1,
                "message": parity["message"],
            }
        )
    return {
        "files_scanned": len(files),
        "high_findings": len(findings),
        "findings": findings,
        "parse_errors": parse_errors,
        "sql_import_parity": parity,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    args = parser.parse_args()
    result = audit()
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Python files scanned: {result['files_scanned']}")
        print(f"High findings: {result['high_findings']}")
        print("SQL import parity: " + result["sql_import_parity"]["message"])
        for finding in result["findings"]:
            print(
                f"{finding['severity']} {finding['file']}:{finding['line']}: "
                f"{finding['message']}"
            )
        for error in result["parse_errors"]:
            print(f"PARSE ERROR {error['file']}: {error['message']}")
    return 1 if result["high_findings"] or result["parse_errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
