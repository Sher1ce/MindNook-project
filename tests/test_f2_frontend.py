"""教域：复用项目 Node/esbuild 测试方式，不引入测试框架。"""
import shutil
import subprocess
from pathlib import Path


def test_f2_frontend_model_guard_and_shell():
    root = Path(__file__).resolve().parents[1]
    node = shutil.which("node")
    assert node, "F2 frontend tests require Node.js"
    result = subprocess.run([node, str(root / "tests/frontend_f2_visualization.cjs")],
                            cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
