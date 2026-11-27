"""MindNook 核心后端覆盖率基线脚本（支持 pytest-cov 优先，缺失时自动退回 Python trace 统计）。"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import trace

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
OUT_DIR = ROOT / "docs" / "ops" / "eval_runs"
DEFAULT_TESTS = [
    "tests/test_ai_tools.py",
    "tests/test_s2a_agent_engine.py",
    "tests/test_v30_tool_coordination.py",
    "tests/test_v26_s1_nervous_system.py",
    "tests/test_v295_experience_upgrades.py",
    "tests/test_v30_memory_lifecycle.py",
    "tests/test_s3_cloud_auth.py",
    "tests/test_s4_checkin.py",
]


def _run_with_pytest_cov(test_files: list[str]) -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    json_out = OUT_DIR / "coverage-latest.json"
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        *test_files,
        "--cov=backend/app/services",
        "--cov-report=term-missing:skip-covered",
        f"--cov-report=json:{json_out}",
        "-q",
    ]
    proc = subprocess.run(cmd, cwd=ROOT)
    print(f"Coverage JSON -> {json_out}")
    return proc.returncode


def _run_with_trace_fallback(test_files: list[str]) -> int:
    import pytest

    tracer = trace.Trace(count=True, trace=False)
    exit_code = tracer.runfunc(pytest.main, [*test_files, "-q"])
    results = tracer.results()
    service_dir = (ROOT / "backend" / "app" / "services").resolve()
    executed_by_file: dict[str, set[int]] = {}
    for (filename, lineno), count in results.counts.items():
        if count <= 0:
            continue
        p = Path(filename).resolve()
        if p.parent == service_dir and p.suffix == ".py":
            executed_by_file.setdefault(p.name, set()).add(lineno)

    rows = []
    for py_file in sorted(service_dir.glob("*.py")):
        if py_file.name == "__init__.py":
            continue
        non_empty = [
            idx for idx, line in enumerate(py_file.read_text(encoding="utf-8", errors="ignore").splitlines(), 1)
            if line.strip() and not line.strip().startswith("#")
        ]
        hit = len(executed_by_file.get(py_file.name, set()) & set(non_empty))
        total = len(non_empty)
        pct = round((hit / total * 100.0), 1) if total else 100.0
        rows.append({"module": py_file.name, "hit_lines": hit, "code_lines": total, "approx_pct": pct})

    covered_modules = [r for r in rows if r["hit_lines"] > 0]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / "coverage-latest.json"
    payload = {
        "engine": "stdlib_trace_fallback",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "test_files": test_files,
        "pytest_exit_code": exit_code,
        "touched_modules": len(covered_modules),
        "total_service_modules": len(rows),
        "top_covered": sorted(covered_modules, key=lambda r: (-r["hit_lines"], r["module"]))[:25],
    }
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Coverage (stdlib trace fallback, install pytest-cov for branch precision) -> {out}")
    print(f"Touched {len(covered_modules)}/{len(rows)} service modules; pytest exit={exit_code}")
    return int(exit_code)


def main() -> int:
    parser = argparse.ArgumentParser(description="MindNook 核心后端覆盖率采集基线")
    parser.add_argument("tests", nargs="*", help="指定 pytest 测试文件（默认核心子系统回归集）")
    args = parser.parse_args()
    test_files = [t for t in (args.tests or DEFAULT_TESTS) if (ROOT / t).exists()]
    if not test_files:
        print("未找到任何有效测试文件")
        return 2
    if importlib.util.find_spec("pytest_cov") is not None:
        return _run_with_pytest_cov(test_files)
    return _run_with_trace_fallback(test_files)


if __name__ == "__main__":
    raise SystemExit(main())
