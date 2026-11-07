import shutil
import subprocess
from pathlib import Path


def test_paper_frontend_note_and_api():
    root = Path(__file__).resolve().parents[1]
    node = shutil.which("node")
    assert node is not None, "Frontend regression tests require Node.js"
    result = subprocess.run([node, str(root / "tests/frontend_papers.cjs")], cwd=root,
                            capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
