"""Run API acceptance against a temporary snapshot of the real SQLite database."""
import json
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from datetime import timedelta

os.environ["TESTING"] = "1"
os.environ["EMBEDDINGS"] = "off"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker
from app import db
from app.routers.review import review as router_review, today as router_today
from app.config import get_settings
from app.main import app
from app.models import ReviewItem, now
from app.services.review import review_queue, srs


def main():
    source_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "data/study.db"
    with TemporaryDirectory(prefix="review-v2-") as folder:
        snapshot = Path(folder) / "study.db"
        with closing(sqlite3.connect(source_path.as_uri() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(snapshot)) as target:
                source.backup(target)
        db.engine = db.make_engine(f"sqlite:///{snapshot.as_posix()}")
        db.SessionLocal = sessionmaker(bind=db.engine, expire_on_commit=False)
        get_settings().deepseek_api_key = ""
        db.init_db()
        db.init_db()
        current = [now()]
        for module in (srs, review_queue, router_review, router_today):
            module.now = lambda: current[0]
        client = TestClient(app)
        stats = client.get("/api/review/stats").json()
        assert stats["due_today"] <= stats["quota"], stats
        all_items = client.get("/api/review/items?due=false&ignore_quota=true&limit=500").json()
        assert all_items, "The real database has no review items"
        checked = []
        for subject in client.get("/api/review/subjects").json():
            if subject["id"] is None:
                continue
            rows = client.get("/api/review/items", params={"subject_id": subject["id"], "ignore_quota": True, "due": False}).json()
            assert rows and all(row["subject_id"] == subject["id"] for row in rows)
            checked.append({"name": subject["name"], "count": len(rows)})
        selected = all_items[0]
        key = selected["id"]
        with db.SessionLocal() as session:
            item = session.get(ReviewItem, key)
            item.last_review_date = None
            item.reviews_today = item.consecutive_correct = 0
            session.commit()
        def attempt(answer="", quality=0):
            result = client.post(f"/api/review/items/{key}/attempt", json={"answer": answer, "quality": quality})
            assert result.status_code == 200, result.text
            return result.json()
        first = attempt()
        with db.SessionLocal() as session:
            assert session.get(ReviewItem, key).due_at == current[0] + timedelta(minutes=10)
        current[0] += timedelta(minutes=10)
        second = attempt()
        with db.SessionLocal() as session:
            assert session.get(ReviewItem, key).due_at == current[0] + timedelta(days=1)
        assert client.post(f"/api/review/items/{key}/attempt", json={"answer": "", "quality": 0}).status_code == 409
        ladder = []
        for index in range(4):
            current[0] += timedelta(days=31)
            result = attempt(selected["correct_answer"], 5)
            ladder.append({"streak": result["consecutive_correct"], "days": result["interval_days"], "status": result["status"]})
        assert [row["days"] for row in ladder] == [1, 3, 7, 14]
        assert ladder[-1]["status"] == "mastered"
        history = client.get(f"/api/review/items/{key}/history").json()
        assert len(history) >= 6
        print(json.dumps({"real_items": len(all_items), "stats": stats, "subjects_checked": checked,
                          "first_wrong_delay_minutes": 10, "second_wrong_delay_days": 1,
                          "third_attempt_blocked": True, "ladder": ladder,
                          "source_database_unchanged": True}, ensure_ascii=False, indent=2))
        client.close()
        db.engine.dispose()


if __name__ == "__main__":
    main()
