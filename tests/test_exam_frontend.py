"""共享域：考试模式前端契约；复用项目 Node/esbuild 测试方式，不引入测试框架。"""
import shutil
import subprocess
from pathlib import Path


def test_exam_mode_frontend_contract():
    root = Path(__file__).resolve().parents[1]
    node = shutil.which("node")
    assert node, "考试模式前端测试需要 Node.js"
    result = subprocess.run([node, str(root / "tests/frontend_exam_mode.cjs")],
                            cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
