"""Check the architecture inventory without importing the application or opening its DB.

Run from any directory: python path/to/scripts/check_architecture.py.
Exit 0 means complete inventory and resolvable router registrations; 1 means drift.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter
from pathlib import Path
import sys


DOMAINS = {"教", "知", "复", "资", "入", "聊", "shared"}
KINDS = {"router", "service", "migration", "package"}
START = "<!-- architecture-inventory:start -->"
END = "<!-- architecture-inventory:end -->"
ROOT = Path(__file__).resolve().parents[1]


def scan(root: Path) -> dict[str, str]:
    """Inventory router and service packages, including any stray flat routers."""
    app = root / "backend/app"
    files = {p: "router" for p in app.glob("router_*.py")}
    files.update({p: "router" for p in (app / "routers").rglob("*.py")})
    files.update({p: "service" for p in (app / "services").rglob("*.py")})
    return {p.relative_to(root).as_posix(): kind for p, kind in files.items()}


def inventory(document: str) -> tuple[dict[str, tuple[str, str]], list[str]]:
    errors = []
    rows = {}
    if document.count(START) != 1 or document.count(END) != 1:
        return rows, ["Inventory must have exactly one start/end marker pair"]
    begin, finish = document.index(START), document.index(END)
    if begin >= finish:
        return rows, ["Inventory markers are reversed"]
    for line in document[begin + len(START):finish].splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
        if cells[0] in {"模块全路径", "---"}:
            continue
        if len(cells) != 4:
            errors.append(f"Malformed inventory row: {line}")
            continue
        path, domain, kind, responsibility = cells
        if not path.startswith("backend/app/") or "\\" in path or ".." in Path(path).parts:
            errors.append(f"Non-canonical module path: {path}")
        if path in rows:
            errors.append(f"Duplicate mapping: {path}")
        if domain not in DOMAINS:
            errors.append(f"Invalid domain {domain!r}: {path}")
        if kind not in KINDS:
            errors.append(f"Invalid kind {kind!r}: {path}")
        if not responsibility or responsibility in {"TODO", "待定"}:
            errors.append(f"Missing responsibility: {path}")
        rows[path] = (domain, kind)
    return rows, errors


def parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))


def router_objects(tree: ast.Module) -> set[str]:
    constructors = {"APIRouter"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "fastapi":
            constructors.update(a.asname or a.name for a in node.names if a.name == "APIRouter")
    result = set()
    for node in tree.body:
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        value = node.value
        if not isinstance(value, ast.Call):
            continue
        constructor = ast.unparse(value.func)
        if constructor not in constructors and constructor != "fastapi.APIRouter":
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        result.update(t.id for t in targets if isinstance(t, ast.Name))
    return result


def registrations(root: Path, declared: set[tuple[str, str]]) -> tuple[list[tuple[str, str]], list[str]]:
    """Resolve main.py's imported router objects, direct includes and tuple/list loops.

    Unsupported dynamic expressions fail explicitly instead of guessing a count.
    This is an AST audit, not execution of FastAPI startup or endpoint counting.
    """
    tree = parse(root / "backend/app/main.py")
    bindings = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 1:
            path = "backend/app/" + node.module.replace(".", "/") + ".py"
            for alias in node.names:
                if (path, alias.name) in declared:
                    bindings[alias.asname or alias.name] = [(path, alias.name)]
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    assignments = {target.id: node.value for node in ast.walk(tree) if isinstance(node, ast.Assign)
                   for target in node.targets if isinstance(target, ast.Name)}

    def resolve(expression, trail=frozenset()):
        if isinstance(expression, (ast.Tuple, ast.List)):
            return [item for element in expression.elts for item in resolve(element, trail)]
        if isinstance(expression, ast.Name):
            if expression.id in bindings:
                return bindings[expression.id]
            if expression.id in assignments and expression.id not in trail:
                return resolve(assignments[expression.id], trail | {expression.id})
        raise ValueError(f"Unresolved router expression: {ast.unparse(expression)}")

    result, errors = [], []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        if node.func.attr != "include_router":
            continue
        expression = node.args[0] if node.args else next(
            (kw.value for kw in node.keywords if kw.arg == "router"), None)
        if expression is None:
            errors.append("include_router without a router argument")
            continue
        parent = parents.get(node)
        while parent is not None:
            if isinstance(parent, ast.For) and isinstance(parent.target, ast.Name):
                if isinstance(expression, ast.Name) and expression.id == parent.target.id:
                    expression = parent.iter
                    break
            parent = parents.get(parent)
        try:
            result.extend(resolve(expression))
        except ValueError as exc:
            errors.append(str(exc))
    return result, errors


BASELINE = {
    ("backend/app/services/materials/papers.py", "app.routers.teaching.quizzes.quiz_out"),
}
EVIDENCE_WRITERS = {
    "backend/app/services/knowledge/knowledge_evidence.py",
    "backend/app/services/knowledge/evidence_policy.py",
}


def boundary_errors(path: str, tree: ast.Module, kind: str) -> list[str]:
    errors = []
    names = {"KnowledgeEvidence"}
    allowed = BASELINE.copy()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        prefix = ""
        if isinstance(node, ast.ImportFrom):
            if node.level:
                prefix = ".".join(Path(path).parts[1:-node.level]) + "."
            if node.module:
                prefix += node.module + "."
        for alias in node.names:
            if alias.name == "KnowledgeEvidence":
                names.add(alias.asname or alias.name)
            target = (prefix + alias.name).removeprefix("backend.")
            if not path.startswith("backend/app/services/"):
                continue
            if target == "app.routers" or target.startswith("app.routers."):
                if (path, target) in allowed:
                    allowed.remove((path, target))
                else:
                    errors.append(f"{path}:{node.lineno}: service imports router {target}")
    if path in EVIDENCE_WRITERS or kind == "migration":
        return errors
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        if ((isinstance(fn, ast.Name) and fn.id in names)
                or (isinstance(fn, ast.Attribute) and fn.attr == "KnowledgeEvidence")):
            errors.append(f"{path}:{node.lineno}: use knowledge_evidence.add_evidence "
                          "instead of constructing KnowledgeEvidence directly")
    return errors


def check(root: Path, doc: Path) -> int:
    actual = scan(root)
    rows, errors = inventory(doc.read_text(encoding="utf-8-sig"))
    for path in sorted(actual.keys() - rows.keys()):
        errors.append(f"Unmapped module: {path}")
    for path in sorted(rows.keys() - actual.keys()):
        reason = "Outside inventory scope" if (root / path).is_file() else "Nonexistent module"
        errors.append(f"{reason}: {path}")
    trees = {}
    for path, group in sorted(actual.items()):
        try:
            trees[path] = parse(root / path)
        except (SyntaxError, UnicodeError) as exc:
            errors.append(f"Cannot parse {path}: {exc}")
        if path not in rows:
            continue
        kind = rows[path][1]
        if Path(path).name == "__init__.py":
            if kind != "package":
                errors.append(f"Package marker must use kind=package: {path}")
        elif group == "router" and kind != "router":
            errors.append(f"Router module must use kind=router: {path}")
        elif group == "service" and kind not in {"service", "migration"}:
            errors.append(f"Service module must use kind=service/migration: {path}")
        if kind == "migration" and path in trees:
            has_cli = any(isinstance(n, ast.If) and "__name__" in ast.unparse(n.test)
                          and "__main__" in ast.unparse(n.test) for n in trees[path].body)
            if not has_cli:
                errors.append(f"Migration module has no explicit CLI entry: {path}")
    for file in (root / "backend/app").rglob("*.py"):
        path = file.relative_to(root).as_posix()
        if path in actual and path not in trees:
            continue
        try:
            tree = trees.get(path) or parse(file)
        except (SyntaxError, UnicodeError) as exc:
            errors.append(f"Cannot parse {path}: {exc}")
            continue
        errors.extend(boundary_errors(path, tree, rows.get(path, ("", ""))[1]))
    declared = {(p, name) for p, tree in trees.items() if actual[p] == "router"
                for name in router_objects(tree)}
    registered, registration_errors = registrations(root, declared)
    errors.extend(registration_errors)
    for item in sorted(declared - set(registered)):
        errors.append(f"Unregistered APIRouter: {item[0]}:{item[1]}")
    for item, count in Counter(registered).items():
        if count > 1:
            errors.append(f"Duplicate router registration ({count}): {item[0]}:{item[1]}")
    router_count = sum(g == "router" and Path(p).name != "__init__.py" for p, g in actual.items())
    service_count = sum(g == "service" for g in actual.values())
    kinds = Counter(kind for path, (_, kind) in rows.items() if path in actual)
    print(f"Inventory coverage: {len(actual.keys() & rows.keys())}/{len(actual)} Python modules")
    print(f"Router files: {router_count}; APIRouter objects: {len(declared)}; "
          f"registered objects: {len(registered)} from {len({p for p, _ in registered})} files")
    service_packages = sum(group == "service" and Path(path).name == "__init__.py"
                           for path, group in actual.items())
    print(f"Service Python files: {service_count}; non-package modules: {service_count - service_packages}; "
          f"regular services: {kinds['service']}; "
          f"offline migrations: {kinds['migration']}; package markers: {kinds['package']}")
    print("Domains: " + ", ".join(f"{d}={sum(domain == d for domain, _ in rows.values())}"
                                  for d in ("教", "知", "复", "资", "入", "聊", "shared")))
    for error in errors:
        print(f"ERROR: {error}", file=sys.stderr)
    print(f"Architecture check {'FAILED' if errors else 'PASSED'} ({len(errors)} errors)")
    return int(bool(errors))


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="Repository root (default: script parent)")
    parser.add_argument("--doc", type=Path, help="Inventory document (default: ROOT/docs/ARCHITECTURE.md)")
    args = parser.parse_args()
    try:
        return check(args.root.resolve(), args.doc or args.root / "docs/ARCHITECTURE.md")
    except (OSError, UnicodeError, SyntaxError) as exc:
        print(f"ERROR: Architecture check could not finish: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
