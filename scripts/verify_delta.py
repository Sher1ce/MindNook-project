"""Fast incremental verification mapped from changed files in study-agent."""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
VENV_PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
PY_BIN = str(VENV_PYTHON if VENV_PYTHON.is_file() else sys.executable)
NPM_BIN = "npm.cmd" if sys.platform == "win32" else "npm"

PROMPT_OR_AGENT_TRIGGERS = {
    "prompts.py",
    "agent_engine.py",
    "ai_tools.py",
    "ai_tool_code.py",
    "ai_tool_router.py",
    "eval_golden_20.py",
}


def changed_files(base_ref: str | None) -> list[str]:
    if base_ref:
        cmd = ["git", "diff", "--name-only", base_ref]
        res = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=False)
        if res.returncode != 0:
            raise RuntimeError(res.stderr.strip() or f"git diff failed for {base_ref}")
        return sorted({line.strip().replace("\\", "/") for line in res.stdout.splitlines() if line.strip()})

    res = subprocess.run(["git", "-c", "core.quotePath=false", "status", "--porcelain=v1", "-uall"], cwd=ROOT, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or "git status failed")
    paths: set[str] = set()
    for line in res.stdout.splitlines():
        if len(line) < 4:
            continue
        item = line[3:].strip()
        if " -> " in item:
            item = item.split(" -> ", 1)[1]
        paths.add(item.replace("\\", "/"))
    return sorted(paths)


def map_tests(paths: list[str]) -> list[str]:
    tests_dir = ROOT / "tests"
    all_tests = sorted(tests_dir.glob("test_*.py"))
    selected: set[str] = set()
    for rel in paths:
        p = Path(rel)
        if rel.startswith("tests/") and p.name.startswith("test_") and p.suffix == ".py" and (ROOT / rel).is_file():
            selected.add(rel)
            continue
        if rel.startswith("backend/app/") and p.suffix == ".py":
            stem = p.stem.lower()
            if stem in {"main", "config", "auth_service", "router_system", "system"}:
                for extra in ("tests/test_s3_cloud_auth.py", "tests/test_v30_cloud_hardening.py"):
                    if (ROOT / extra).is_file():
                        selected.add(extra)
            for candidate in all_tests:
                cname = candidate.stem.lower()
                if stem in cname or stem.replace("_helpers", "") in cname:
                    selected.add(candidate.relative_to(ROOT).as_posix())
    return sorted(selected)


def _run_step(label: str, cmd: list[str], cwd: Path = ROOT) -> tuple[str, bool]:
    print(f"\n=== RUN {label} ===")
    print("$", " ".join(cmd))
    res = subprocess.run(cmd, cwd=cwd, check=False)
    ok = res.returncode == 0
    print(f"[{'PASS' if ok else 'FAIL'}] {label} (exit={res.returncode})")
    return label, ok


def main() -> int:
    parser = argparse.ArgumentParser(description="MindNook 增量变更快速验证脚本")
    parser.add_argument("--base", help="对比指定 Git 引用（默认读取工作区当前未提交改动）")
    parser.add_argument("--skip-gate", action="store_true", help="跳过末尾 scripts/quality_gate.py --fast")
    parser.add_argument("--dry-run", action="store_true", help="仅打印受影响文件和待执行步骤")
    args = parser.parse_args()

    files = changed_files(args.base)
    if not files:
        print("工作区无未提交改动（如需对比提交请使用 --base HEAD~1）。")

    matched_tests = map_tests(files)
    needs_frontend = any(f.startswith("frontend/") for f in files)
    needs_golden = any(Path(f).name in PROMPT_OR_AGENT_TRIGGERS for f in files)

    print(f"Changed files ({len(files)}): {', '.join(files[:12])}{' ...' if len(files) > 12 else ''}")
    print(f"Matched pytest ({len(matched_tests)}): {', '.join(matched_tests) or 'none'}")
    print(f"Golden-20 mock: {'yes' if needs_golden else 'no'} | Frontend build: {'yes' if needs_frontend else 'no'} | Fast gate: {'no' if args.skip_gate else 'yes'}")

    if args.dry_run:
        return 0

    results: list[tuple[str, bool]] = []
    if matched_tests:
        cache = ROOT / ".pytest_cache"
        cache.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="mn-delta-", dir=cache) as tmp:
            base = Path(tmp) / "pytest"
            results.append(_run_step("Targeted pytest", [PY_BIN, "-m", "pytest", *matched_tests, "-q", f"--basetemp={base}"]))
    if needs_golden:
        results.append(_run_step("Golden-20 mock (--diff-last)", [PY_BIN, "scripts/eval_golden_20.py", "--mock", "--diff-last"]))
    if needs_frontend:
        results.append(_run_step("Frontend build", [NPM_BIN, "run", "build"], cwd=ROOT / "frontend"))
    if not args.skip_gate:
        results.append(_run_step("Quality gate (--fast)", [PY_BIN, "scripts/quality_gate.py", "--fast"]))

    print("\n=== VERIFY DELTA SUMMARY ===")
    for label, ok in results:
        print(f"  {'PASS' if ok else 'FAIL'}  {label}")
    return 0 if all(ok for _, ok in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
