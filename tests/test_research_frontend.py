import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize("scenario", ["markdown", "sse"])
def test_research_frontend(scenario):
    root = Path(__file__).resolve().parents[1]
    node = shutil.which("node")
    assert node is not None, "Frontend regression tests require Node.js"
    result = subprocess.run(
        [node, str(root / "tests/frontend_research.cjs"), scenario],
        capture_output=True, text=True, encoding="utf-8", cwd=root, timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
