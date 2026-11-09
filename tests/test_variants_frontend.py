import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize("case", ["practice", "recovery", "entries", "payload"])
def test_variant_frontend(case):
    root = Path(__file__).resolve().parents[1]
    node = shutil.which("node")
    assert node, "变式题前端测试需要 Node.js"
    result = subprocess.run([node, str(root / "tests/frontend_variants.cjs"), case], cwd=root,
                            capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
