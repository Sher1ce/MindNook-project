"""Serve candidate code on a separate port against a snapshot of real data."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def main():
    with TemporaryDirectory(prefix="learning-report-") as folder:
        snapshot = Path(folder) / "study.db"
        with closing(sqlite3.connect((ROOT / "data/study.db").as_uri() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(snapshot)) as target:
                source.backup(target)
        os.environ["DATABASE_URL"] = f"sqlite:///{snapshot.as_posix()}"
        os.environ["TESTING"] = "1"
        os.environ["EMBEDDINGS"] = "off"
        os.environ["DEEPSEEK_API_KEY"] = ""
        os.environ["TAVILY_API_KEY"] = ""
        from fastapi.testclient import TestClient
        import uvicorn
        from app.main import app

        with TestClient(app) as client:
            subject = next(row for row in client.get("/api/subjects").json() if "红岩" in row["name"])
            path = f"/api/learning/report?subject_id={subject['id']}"
            response = client.get(path)
            assert response.status_code == 200, response.text
            report = response.json()
            for heading in ("概览", "薄弱点", "学习事件时间线"):
                assert f"## {heading}" in report["markdown"]
            print(json.dumps({"path": path, "status": response.status_code,
                              "filename": report["filename"], "stats": report["stats"]}, ensure_ascii=False), flush=True)
        uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]) if len(sys.argv) > 1 else 8014)


if __name__ == "__main__":
    main()
