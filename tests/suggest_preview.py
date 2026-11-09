"""在独立端口使用真实数据快照验收，避免写入运行中的数据库。"""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


if __name__ == "__main__":
    with TemporaryDirectory(prefix="learning-suggest-") as folder:
        snapshot = Path(folder) / "study.db"
        with closing(sqlite3.connect((ROOT / "data/study.db").as_uri() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(snapshot)) as target:
                source.backup(target)
        os.environ.update({
            "DATABASE_URL": f"sqlite:///{snapshot.as_posix()}", "TESTING": "1",
            "EMBEDDINGS": "off", "DEEPSEEK_API_KEY": "", "TAVILY_API_KEY": "",
        })
        import uvicorn
        from app.main import create_app

        app = create_app(dist_dir=sys.argv[1])
        uvicorn.run(app, host="127.0.0.1", port=8015)
