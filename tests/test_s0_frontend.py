import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize("scenario", ["quiz", "writing"])
def test_s0_frontend_components(scenario):
    root = Path(__file__).resolve().parents[1]
    node = shutil.which("node")
    if node is None or not (root / "frontend/node_modules/typescript").is_dir():
        pytest.skip("前端组件测试需要 Node.js 和已安装的 frontend 依赖")
    result = subprocess.run([node, str(root / "tests/frontend_s0.cjs"), scenario],
                            capture_output=True, text=True, encoding="utf-8", cwd=root)
    assert result.returncode == 0, result.stdout + result.stderr
