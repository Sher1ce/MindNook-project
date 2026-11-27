#!/usr/bin/env python
"""Run all S0 checks and collect failures without stopping at the first one.

Usage: python scripts/quality_gate.py [--fast | --no-tests]
The default also runs pytest; both shortcuts still enforce file-size governance.
Exit 0 = PASS (possibly with explicit SKIP/WARN), 1 = FAIL, 2 = bad CLI usage.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parents[1]
WARN_LINES = 600
BLOCK_LINES = 900
SOURCE_EXTENSIONS = {
    ".py", ".pyi", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx",
    ".css", ".scss", ".sass", ".less", ".html", ".json", ".toml",
    ".ini", ".cfg", ".yaml", ".yml", ".ps1", ".bat", ".cmd", ".sh", ".sql",
}
SKIP_DIRS = {
    ".git", ".hg", ".svn", ".venv", "venv", "node_modules", "dist", "build",
    "data", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache",
    ".cache", ".next", ".vite", ".tox", ".nox", "coverage", "htmlcov",
    ".agent-collab", ".taste-skill", ".b2_tmp", ".idea", ".vscode",
    "vendor", "vendored", "third_party", "third-party",
}
SKIP_ROOT_DIRS = {"docs", "samples", "logs"}
LOCK_FILES = {"package-lock.json", "npm-shrinkwrap.json", "bun.lockb", "uv.lock"}
TABLE_START = "<!-- quality-exemptions:start -->"
TABLE_END = "<!-- quality-exemptions:end -->"


@dataclass
class Result:
    name: str
    status: str
    detail: str


@dataclass
class Exemption:
    baseline: int
    maximum: int
    owner: str
    review: date


def source_counts(root: Path) -> dict[str, int]:
    """Scan authored source/config, including untracked files and all test code."""
    counts = {}
    for base, dirs, files in os.walk(root, onerror=lambda error: _raise(error)):
        relative = Path(base).relative_to(root)
        dirs[:] = sorted(
            directory for directory in dirs
            if directory not in SKIP_DIRS
            and not directory.endswith(".egg-info")
            and not directory.startswith(".pytest-")
            and not (relative == Path(".") and directory in SKIP_ROOT_DIRS)
            and (relative / directory).as_posix() != "tests/artifacts"
            and not (Path(base) / directory).is_symlink()
        )
        for filename in sorted(files):
            path = Path(base) / filename
            if (
                path.is_symlink()
                or path.suffix.lower() not in SOURCE_EXTENSIONS
                or filename in LOCK_FILES
                or filename.endswith((".lock", ".min.js", ".min.css", ".map"))
            ):
                continue
            # Physical lines include blank lines and comments, including a final
            # unterminated line. Opening in binary accepts any source encoding.
            with path.open("rb") as stream:
                counts[path.relative_to(root).as_posix()] = sum(1 for _ in stream)
    return counts


def _raise(error: OSError) -> None:
    raise error


def read_exemptions(path: Path) -> dict[str, Exemption]:
    content = path.read_text(encoding="utf-8-sig")
    if content.count(TABLE_START) != 1 or content.count(TABLE_END) != 1:
        raise ValueError("Expected exactly one delimited exemption table")
    table = content.split(TABLE_START, 1)[1].split(TABLE_END, 1)[0]
    exemptions = {}
    for row in table.splitlines():
        if not row.strip().startswith("|"):
            continue
        cells = [cell.strip().strip("`") for cell in row.strip().strip("|").split("|")]
        if cells[0] == "Path" or set(cells[0]) <= {"-", ":"}:
            continue
        if len(cells) != 7 or not all(cells):
            raise ValueError(f"Invalid exemption row: {row}")
        name, baseline, maximum, owner, review, _reason, _plan = cells
        pure = PurePosixPath(name)
        if pure.is_absolute() or ".." in pure.parts or "\\" in name or ":" in name:
            raise ValueError(f"Exemption must use a relative POSIX path: {name}")
        if name in exemptions:
            raise ValueError(f"Duplicate exemption: {name}")
        entry = Exemption(int(baseline), int(maximum), owner, date.fromisoformat(review))
        if not WARN_LINES < entry.maximum <= entry.baseline:
            raise ValueError(f"Invalid ceiling/baseline for {name}; growth is forbidden")
        exemptions[name] = entry
    return exemptions


def check_lines(root: Path = ROOT, today: date | None = None) -> Result:
    today = today or date.today()
    counts = source_counts(root)
    exemptions = read_exemptions(root / "docs/QUALITY-EXEMPTIONS.md")
    failures = []
    messages = []
    for name, entry in sorted(exemptions.items()):
        if name not in counts:
            failures.append(f"STALE/OUT-OF-SCOPE exemption: {name}")
        elif counts[name] <= WARN_LINES:
            failures.append(f"Remove completed exemption (now <=600 lines): {name}")
        if today >= entry.review:
            failures.append(f"EXPIRED {name}: owner={entry.owner}, review={entry.review}")
    oversized = {name: size for name, size in counts.items() if size > WARN_LINES}
    for name, size in sorted(oversized.items()):
        entry = exemptions.get(name)
        level = "BLOCK>900" if size > BLOCK_LINES else "WARN>600"
        if entry is None:
            failures.append(f"{level} UNREGISTERED {name}: {size} lines; governance review required")
        elif size > entry.maximum:
            failures.append(f"{level} GROWTH {name}: {size} > ceiling {entry.maximum}")
        else:
            messages.append(
                f"WARN EXEMPT {level} {name}: {size}/{entry.maximum}; "
                f"owner={entry.owner}; review={entry.review}"
            )
    summary = (
        f"scanned={len(counts)}, >600={len(oversized)}, "
        f">900={sum(size > BLOCK_LINES for size in counts.values())}, "
        f"registered={len(exemptions)}, violations={len(failures)}"
    )
    return Result("Line limits", "FAIL" if failures else "PASS", "\n".join([summary, *messages, *failures]))


def command(args: list[str], cwd: Path) -> tuple[int, str]:
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    # Missing frontend executables must fail instead of silently downloading packages.
    env["npm_config_yes"] = "false"
    try:
        result = subprocess.run(
            args, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", check=False,
        )
        return result.returncode, result.stdout.rstrip()
    except OSError as error:
        return 1, str(error)


def checked_command(name: str, args: list[str], cwd: Path) -> Result:
    code, output = command(args, cwd)
    invocation = subprocess.list2cmdline(args)
    return Result(name, "PASS" if code == 0 else "FAIL", f"cwd={cwd}\n$ {invocation}\nexit={code}\n{output}")


def venv_python(root: Path = ROOT) -> Path:
    choices = [root / ".venv/Scripts/python.exe", root / ".venv/bin/python"]
    for candidate in choices:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError("Project .venv Python is missing; create the project environment first")


def check_ruff() -> Result:
    python = str(venv_python())
    code, probe = command([python, "-c", "import importlib.util; raise SystemExit(0 if importlib.util.find_spec('ruff') else 3)"], ROOT)
    install_detail = ""
    if code == 3:
        installed = checked_command("Install Ruff", [python, "-m", "pip", "install", "ruff"], ROOT)
        install_detail = f"Ruff missing: installed using project .venv.\n{installed.detail}\n"
        if installed.status == "FAIL":
            installed.name = "Backend Ruff"
            return installed
    elif code:
        return Result("Backend Ruff", "FAIL", f"Project Python probe failed (exit={code}): {probe}")
    result = checked_command("Backend Ruff", [python, "-m", "ruff", "check", "backend", "--output-format", "concise"], ROOT)
    result.detail = install_detail + result.detail
    return result


def eslint_configured() -> bool:
    for directory in (ROOT / "frontend", ROOT):
        if any(directory.glob("eslint.config.*")) or any(directory.glob(".eslintrc*")):
            return True
        package = directory / "package.json"
        if package.exists() and "eslintConfig" in json.loads(package.read_text(encoding="utf-8-sig")):
            return True
    return False


def check_eslint() -> Result:
    if not eslint_configured():
        return Result("Frontend ESLint", "SKIP", "No ESLint config in frontend/root; degraded coverage: frontend lint is NOT validated. Add config/dependency to enable npx eslint src.")
    npx = shutil.which("npx")
    if npx is None:
        return Result("Frontend ESLint", "FAIL", "npx is missing from PATH")
    return checked_command("Frontend ESLint", [npx, "eslint", "src"], ROOT / "frontend")


def check_typescript() -> Result:
    npx = shutil.which("npx")
    if npx is None:
        return Result("Frontend TypeScript", "FAIL", "npx is missing from PATH")
    if not (ROOT / "frontend/node_modules/typescript/package.json").is_file():
        return Result("Frontend TypeScript", "FAIL", "Local TypeScript is missing; install frontend dependencies before running the gate")
    return checked_command("Frontend TypeScript", [npx, "tsc", "--noEmit"], ROOT / "frontend")


def check_architecture() -> Result:
    return checked_command("Architecture map", [str(venv_python()), str(ROOT / "scripts" / "check_architecture.py")], ROOT)


def check_tests() -> Result:
    args = [str(venv_python()), "-m", "pytest", "-q", "--tb=no"]
    probe = command([str(venv_python()), "-c", "import importlib.util; raise SystemExit(0 if importlib.util.find_spec('xdist') else 3)"], ROOT)
    if probe[0] == 0:
        # CPU 纪律：默认只用一半核心（可用 QG_PYTEST_WORKERS 覆盖），避免满载影响其他工作
        import os as _os
        workers = _os.environ.get("QG_PYTEST_WORKERS") or str(max(2, (_os.cpu_count() or 4) // 2))
        args += ["-n", workers]
    return checked_command("Backend pytest", args, ROOT / "backend")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fast", action="store_true", help="Lint + tsc + mandatory line governance; skip pytest")
    parser.add_argument("--no-tests", action="store_true", help="Skip pytest explicitly; all other checks remain mandatory")
    options = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print("S0 quality gate (report only; no automatic code fixes)", flush=True)
    checks = [("Backend Ruff", check_ruff), ("Frontend ESLint", check_eslint),
              ("Frontend TypeScript", check_typescript), ("Line limits", check_lines),
              ("Architecture map", check_architecture)]
    if not options.fast and not options.no_tests:
        checks.append(("Backend pytest", check_tests))
    results = []
    for name, check in checks:
        print(f"RUN {name}", flush=True)
        started = time.monotonic()
        try:
            result = check()
        except Exception as error:
            result = Result(name, "FAIL", f"{type(error).__name__}: {error}")
        results.append(result)
        print(f"[{result.status}] {result.name} ({time.monotonic() - started:.1f}s)\n{result.detail}\n", flush=True)
    if options.fast or options.no_tests:
        results.append(Result("Backend pytest", "SKIP", "--fast" if options.fast else "--no-tests"))
    print("=== SUMMARY ===")
    for result in results:
        print(f"{result.status:4}  {result.name}" + (f": {result.detail}" if result.status == "SKIP" else ""))
    failures = [result for result in results if result.status == "FAIL"]
    if failures:
        print("Failures: " + ", ".join(result.name for result in failures))
    exit_code = 1 if failures else 0
    print(f"OVERALL {'FAIL' if failures else 'PASS'}; exit={exit_code}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
