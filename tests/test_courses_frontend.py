import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize("case", ["normalization", "races", "pagination", "generation", "exerciseRecovery", "fallback", "scrolling", "keyboard"])
def test_course_frontend_regression(case):
    root = Path(__file__).resolve().parents[1]
    node = shutil.which("node")
    assert node, "Course frontend regression tests require Node.js"
    result = subprocess.run([node, str(root / "tests/frontend_courses.cjs"), case], cwd=root,
                            capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
