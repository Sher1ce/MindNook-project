"""Single-command quality verification gate: line check, architecture, ruff, pytest, frontend, optional deploy."""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV_PY = ROOT / ".venv" / "Scripts" / "python.exe"
PY = str(VENV_PY if VENV_PY.exists() else Path(sys.executable))
MAX_LINES = 600
CORE_TESTS = [
    "tests/test_agent_harness_p0.py",
    "tests/test_chat.py::test_chat_citations_and_session_crud",
    "tests/test_chat.py::test_scope_inheritance_explicit_empty_and_override",
    "tests/test_chat.py::test_invalid_citations_are_removed",
    "tests/test_documents.py",
    "tests/test_pdf_ocr_workflow.py",
    "tests/test_phase_one.py",
]


def _run(cmd: list[str], cwd: Path = ROOT) -> tuple[bool, str]:
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (proc.stdout + "\n" + proc.stderr).rstrip()
    return proc.returncode == 0, out


def _changed_files() -> list[str]:
    ok, out = _run(["git", "status", "--short"])
    if not ok:
        return []
    files: list[str] = []
    for line in out.splitlines():
        if len(line) < 4 or line[:2].strip() == "D":
            continue
        path = line[3:].strip().split(" -> ")[-1].strip('"')
        if (ROOT / path).is_file():
            files.append(path)
    return files


def _check_lines(files: list[str]) -> tuple[bool, str]:
    bad: list[str] = []
    for rel in files:
        if rel.startswith(("backend/", "frontend/src/")) and rel.endswith((".py", ".ts", ".tsx")):
            count = len((ROOT / rel).read_text(encoding="utf-8", errors="replace").splitlines())
            if count > MAX_LINES:
                bad.append(f"{rel}:{count}")
    return (not bad), ("all<=600" if not bad else "over_600=" + ",".join(bad))


def main() -> int:
    parser = argparse.ArgumentParser(description="Compact project verification gate")
    parser.add_argument("--files", nargs="*", default=[])
    parser.add_argument("--tests", nargs="*", default=[])
    parser.add_argument("--frontend", action="store_true")
    parser.add_argument("--deploy", action="store_true")
    args = parser.parse_args()

    if args.deploy and not args.tests:
        args.tests = CORE_TESTS
    targets = args.files or _changed_files()
    py_files = [f for f in targets if f.endswith(".py") and (ROOT / f).is_file()]
    need_fe = args.frontend or any(f.startswith("frontend/") for f in targets)
    steps: list[tuple[str, bool, str]] = []

    ok_lines, msg_lines = _check_lines(targets)
    steps.append(("lines", ok_lines, msg_lines))
    ok_arch, out_arch = _run([PY, "scripts/check_architecture.py"])
    steps.append(("arch", ok_arch, out_arch.splitlines()[-1] if out_arch else ""))
    if py_files:
        ok_ruff, out_ruff = _run([PY, "-m", "ruff", "check", *py_files])
        steps.append(("ruff", ok_ruff, out_ruff.splitlines()[-1] if out_ruff else "ok"))
    if args.tests:
        ok_pt, out_pt = _run([PY, "-m", "pytest", "-p", "no:cacheprovider", *args.tests, "-q"])
        if args.deploy:
            ok_pt = ok_pt and bool(re.search(r"\b[1-9]\d* passed\b", out_pt))
        tail = [line for line in out_pt.splitlines() if line.strip()][-1:] or ["ok"]
        if not ok_pt:
            print(out_pt)
        steps.append(("pytest", ok_pt, tail[0]))
    if need_fe:
        fe = ROOT / "frontend"
        for name, cmd in [("tsc", ["npx.cmd", "tsc", "--noEmit"]), ("lint", ["npm.cmd", "run", "lint"]), ("build", ["npm.cmd", "run", "build"])]:
            ok_f, out_f = _run(cmd, cwd=fe)
            tail = [line for line in out_f.splitlines() if line.strip()][-1:] or ["ok"]
            steps.append((name, ok_f, tail[0]))
            if not ok_f:
                break

    all_ok = all(ok for _, ok, _ in steps)
    if all_ok and args.deploy:
        ok_dep, out_dep = _run([PY, "scripts/deploy_cloud.py"])
        tail = [line for line in out_dep.splitlines() if line.strip()][-2:] or ["ok"]
        steps.append(("deploy", ok_dep, " | ".join(tail)))
        all_ok = ok_dep

    for name, ok, info in steps:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {info}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
