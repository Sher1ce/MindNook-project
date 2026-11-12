"""Live acceptance against a read-only production snapshot; no port or DB writes.

Run directly, outside pytest: .venv/Scripts/python.exe tests/manual_session_machine_live.py
Creates three sessions using the configured real LLM, then asks a separate real
model call to answer from the public question and source lecture. The answer
endpoint grades that response normally; no private anchor is replayed.
"""
import json
import argparse
import os
from pathlib import Path
import sqlite3
import sys
import time


def main(subject_limit=3):
    sys.stdout.reconfigure(encoding="utf-8")
    os.environ.pop("TESTING", None)
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "backend"))

    from fastapi.testclient import TestClient
    from sqlalchemy import select
    from sqlalchemy.orm import sessionmaker
    from app import db
    from app.config import get_settings
    from app.llm import get_llm
    from app.main import app
    from app.models import Course, LectureBlock, SessionTurn, Subject, TeachingSession

    settings = get_settings()
    assert settings.deepseek_api_key.strip(), "Real model credentials are required"
    original_engine, original_sessions = db.engine, db.SessionLocal
    snapshot = db.make_engine("sqlite:///:memory:")
    try:
        source_url = settings.resolved_database_url()
        from sqlalchemy.engine import make_url
        database = Path(make_url(source_url).database).resolve()
        source = sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)
        target = snapshot.raw_connection()
        try:
            source.backup(target.driver_connection)
        finally:
            source.close()
            target.close()
        db.engine = snapshot
        db.SessionLocal = sessionmaker(bind=snapshot, expire_on_commit=False)
        with db.SessionLocal() as session:
            old_rows = list(session.scalars(select(TeachingSession).where(
                TeachingSession.user_id == settings.default_user_id)))
            old_rubrics = {row.id: json.dumps(row.rubric, sort_keys=True) for row in old_rows}
            candidates = session.execute(
                select(Subject.name, Subject.id, LectureBlock.id, LectureBlock.content_md)
                .join(Course, Course.subject_id == Subject.id)
                .join(LectureBlock, LectureBlock.course_id == Course.id)
                .where(Subject.user_id == settings.default_user_id,
                       Course.user_id == settings.default_user_id)
                .order_by(Subject.name, LectureBlock.order_index)
            ).all()
        picked = {}
        for name, subject_id, block_id, content in candidates:
            if content and content.strip():
                picked.setdefault(subject_id, (name, subject_id, block_id))
        assert len(picked) >= subject_limit, "Not enough subjects with non-empty lecture blocks"
        results = []
        # Deliberately omit lifespan: the existing snapshot needs no migrations,
        # background archive recovery, seeding, or production startup actions.
        client = TestClient(app)
        try:
            for old_id in old_rubrics:
                response = client.get(f"/api/teaching/sessions/{old_id}")
                assert response.status_code == 200, response.text
                assert response.json()["bank_quality"] in {"model", "template"}
            print(json.dumps({"old_sessions_readable": len(old_rubrics),
                              "real_model": settings.deepseek_model}, ensure_ascii=False), flush=True)
            for name, subject_id, block_id in list(picked.values())[:subject_limit]:
                started = time.perf_counter()
                response = client.post("/api/teaching/sessions", json={
                    "subject_id": subject_id, "block_id": block_id})
                elapsed = round(time.perf_counter() - started, 2)
                assert response.status_code == 200, f"{name}: {response.status_code} {response.text}"
                created = response.json()
                print(json.dumps({"subject": name, "seconds": elapsed,
                                  "bank_quality": created["bank_quality"],
                                  "create_status": response.status_code}, ensure_ascii=False), flush=True)
                path = "/api/teaching/sessions/" + created["session_id"]
                detail = client.get(path)
                assert detail.status_code == 200, detail.text
                assert detail.json()["bank_quality"] == created["bank_quality"]
                with db.SessionLocal() as session:
                    source_content = session.get(LectureBlock, block_id).content_md
                answer = get_llm().chat([
                    {"role": "system", "content": (
                        "你是学生。依据讲义独立回答题目，给出实质答案，不要复述评分标准。"
                        "明确写出结论、逐步推理及适用条件；需要自拟情境时给出具体例子并作出判断。"
                        "只输出作答正文。")},
                    {"role": "user", "content": json.dumps({
                        "lecture": source_content, "question": created["question"]["prompt"]
                    }, ensure_ascii=False)},
                ], temperature=0, max_tokens=1800)
                advanced = client.post(path + "/answer", json={"answer": answer})
                assert advanced.status_code == 200, advanced.text
                # A genuine wrong answer correctly enters remediation. The
                # integration contract is durable submission and the matching
                # controller branch, not a promise that an LLM student is right.
                verdict = advanced.json()["verdict"]
                expected = {"independent": "teach", "wrong": "error_remedy",
                            "hint_dependent": "diagnose", "unknown": "diagnose"}
                assert advanced.json()["next_phase"] == expected[verdict], advanced.text
                with db.SessionLocal() as session:
                    submitted = list(session.scalars(select(SessionTurn).where(
                        SessionTurn.session_id == created["session_id"], SessionTurn.role == "student")))
                    assert len(submitted) == 1 and submitted[0].payload["answer"] == answer
                assert client.get(path).json()["phase"] == expected[verdict]
                result = {"subject": name, "seconds": elapsed,
                          "bank_quality": created["bank_quality"],
                          "create_status": response.status_code,
                          "answer_status": advanced.status_code,
                          "verdict": verdict,
                          "next_phase": advanced.json()["next_phase"],
                          "answer_mode": "public_question_real_model_answer"}
                results.append(result)
                print(json.dumps(result, ensure_ascii=False), flush=True)
            with db.SessionLocal() as session:
                for old_id, original in old_rubrics.items():
                    assert json.dumps(session.get(TeachingSession, old_id).rubric, sort_keys=True) == original
            phase_changed = sum(r["next_phase"] != "diagnose" for r in results)
            print(json.dumps({"created": f"{len(results)}/{subject_limit}", "answered": f"{len(results)}/{subject_limit}",
                              "phase_changed": phase_changed,
                              "old_rubrics_unchanged": len(old_rubrics)}, ensure_ascii=False), flush=True)
            assert phase_changed, "Submission passed but no genuine phase transition was verified"
        finally:
            client.close()
    finally:
        db.engine, db.SessionLocal = original_engine, original_sessions
        snapshot.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--subjects", type=int, choices=(1, 2, 3), default=3)
    args = parser.parse_args()
    main(args.subjects)
