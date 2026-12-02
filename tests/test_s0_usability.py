import importlib.util
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, inspect, select, text
from sqlalchemy.orm import Session, sessionmaker

from app import db
from app.config import get_settings
from app.llm import FakeLLM
from app.models import (
    KnowledgePoint, KnowledgePointDocument, KnowledgePointQuestion, Question,
    QuizAttempt, ReviewItem, Subject, now,
)
from app.services.knowledge.knowledge import link_document, link_question, normalized_stem, similar_names, upsert_points

ROOT = Path(__file__).resolve().parents[1]
MERGER = ROOT / "scripts" / "tools" / "merge_knowledge_points.py"


@pytest.mark.parametrize("left,right,expected", [
    (" Ｆｕｎｃｔｉｏｎ　定义！", "function定义", True),
    ("函数的连续性与间断点", "函数连续性与间断点", True),
    ("abcdefghijklmnopqrst", "abcdefghijklmnopqxyz", True),  # 恰好 0.85
    ("abcdefghijklmnopqrst", "abcdefghijklmnopwxyz", False),
    ("函数极限", "数列极限", False),
    ("函数极限的定义", "数列极限的定义", False),
    ("知识点 1 的定义", "知识点 2 的定义", False),
    ("的", "的！", True),
    ("！", "!", False),
])
def test_name_similarity_threshold(left, right, expected):
    assert similar_names(left, right) is expected
    assert similar_names(right, left) is expected


def test_all_three_knowledge_entry_points_reuse_similar_names(client, document, monkeypatch):
    name = "函数连续性与间断点"
    variant = "函数的连续性与间断点"
    created = client.post("/api/knowledge-points", json={"name": name}).json()
    original_chat = FakeLLM.chat

    def generated(self, messages, **kwargs):
        data = json.loads(original_chat(self, messages, **kwargs))
        # 摘要抽取和错题判分归因分别返回同一名称的变体。
        for point in data.get("knowledge_points", []):
            point["name"] = variant
        return json.dumps(data)

    monkeypatch.setattr(FakeLLM, "chat", generated)
    summary = client.post(f"/api/documents/{document['id']}/summarize")
    assert summary.status_code == 200, summary.text
    assert [point["id"] for point in summary.json()["knowledge_points"]] == [created["id"]]
    mistake = client.post("/api/mistakes", json={"question_text": "判断函数是否连续"})
    assert mistake.status_code == 200, mistake.text
    assert [point["id"] for point in mistake.json()["knowledge_points"]] == [created["id"]]
    manual = client.post("/api/knowledge-points", json={"name": variant}).json()
    assert manual["id"] == created["id"] and manual["wrong_count"] == 1
    detail = client.get(f"/api/knowledge-points/{created['id']}").json()
    assert detail["document_ids"] == [document["id"]]
    assert detail["questions"][0]["id"] == mistake.json()["question"]["id"]


@pytest.fixture
def duplicate_points(document, quiz, db_session):
    subject = Subject(name="数学")
    db_session.add(subject)
    db_session.flush()
    first = KnowledgePoint(name="函数连续性与间断点", wrong_count=1,
                           created_at=now() - timedelta(days=1))
    second = KnowledgePoint(name="函数的连续性与间断点", wrong_count=2, importance=5,
                            summary="保留较长概述", review_count=2, review_correct=1)
    isolated = KnowledgePoint(name=first.name, subject_id=subject.id)
    other = KnowledgePoint(name=first.name, user_id="other")
    db_session.add_all([first, second, isolated, other])
    db_session.flush()
    link_document(second, document["id"])
    questions = [db_session.get(Question, item["id"]) for item in quiz["questions"]]
    questions[0].stem = "求函数 y=1/(x^2-4) 的定义域。"
    questions[1].stem = "求函数 y = 1/(x^2-4) 的定义域！"
    for point, question in zip((first, second), questions):
        link_question(point, question.id)
        db_session.add(ReviewItem(question_id=question.id, wrong_count=point.wrong_count, due_at=now()))
    db_session.commit()
    return first.id, second.id, isolated.id, other.id


def test_legacy_duplicates_display_merged_before_limit_without_mutation(client, db_session, duplicate_points):
    first, second, isolated, other = duplicate_points
    listing = client.get("/api/knowledge-points?sort=importance&limit=1").json()
    assert len(listing) == 1 and listing[0]["id"] == first
    assert listing[0]["wrong_count"] == 3 and listing[0]["importance"] == 5
    assert listing[0]["review_count"] == 2 and listing[0]["review_correct"] == 1
    assert listing[0]["summary"] == "保留较长概述"
    assert len(client.get("/api/knowledge-points").json()) == 2
    # 按别名搜索仍然返回合并后的入口和完整关联。
    assert client.get("/api/knowledge-points?q=函数的").json()[0]["id"] == first
    cram = client.get("/api/cram/today?limit=1").json()
    assert cram["summary"]["total"] == 2
    assert cram["items"][0]["knowledge_point"]["id"] == first
    detail = client.get(f"/api/knowledge-points/{second}").json()
    assert detail["id"] == first and len(detail["questions"]) == 1
    assert detail["questions"][0]["wrong_count"] == 2 and len(detail["documents"]) == 1
    assert db_session.scalar(select(func.count()).select_from(KnowledgePoint)) == 4


def test_duplicate_question_normalization_preserves_math():
    assert normalized_stem("求 y = 1/(x^2-4)。") == normalized_stem("求 y=1/(x^2-4)！")
    assert normalized_stem("求 x+1") != normalized_stem("求 x-1")
    assert normalized_stem("求 (x+1)*2") != normalized_stem("求 x+1*2")


def run_merger(url, *args):
    completed = subprocess.run([sys.executable, str(MERGER), "--database-url", url, *args],
                               capture_output=True, text=True, encoding="utf-8", cwd=ROOT)
    assert completed.returncode == 0, completed.stderr
    return json.loads(completed.stdout)


def test_merger_cli_dry_run_execute_idempotence_and_links(client, db_session, duplicate_points):
    first, second, isolated, other = duplicate_points
    url = str(db.engine.url)
    plan = run_merger(url, "--dry-run")
    assert plan["mode"] == "dry-run" and plan["merged_count"] == 1
    assert plan["merges"][0]["source_id"] == second and plan["merges"][0]["target_id"] == first
    assert db_session.get(KnowledgePoint, second) is not None
    assert run_merger(url, "--user-id", "other")["merged_count"] == 0
    assert run_merger(url, "--subject-id", "missing")["merged_count"] == 0
    db_session.rollback()  # 释放读取事务后让脚本提交写入。
    assert run_merger(url, "--execute")["merged_count"] == 1
    db_session.expire_all()
    assert db_session.get(KnowledgePoint, second) is None
    target = db_session.get(KnowledgePoint, first)
    assert target.wrong_count == 3 and target.review_count == 2 and target.review_correct == 1
    assert db_session.get(KnowledgePoint, isolated) and db_session.get(KnowledgePoint, other)
    assert db_session.scalar(select(func.count()).select_from(KnowledgePointQuestion).where(
        KnowledgePointQuestion.knowledge_point_id == first)) == 2
    assert db_session.scalar(select(func.count()).select_from(KnowledgePointDocument).where(
        KnowledgePointDocument.knowledge_point_id == first)) == 1
    assert db_session.scalar(select(func.count()).select_from(ReviewItem)) == 2
    assert run_merger(url, "--execute")["merged_count"] == 0


def test_merger_failure_rolls_back_all_merges(client, db_session, duplicate_points, monkeypatch):
    spec = importlib.util.spec_from_file_location("merge_knowledge_points", MERGER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    original_merge = module.merge_points

    def fail_after_merge(*args):
        original_merge(*args)
        raise RuntimeError("模拟中途失败")

    monkeypatch.setattr(module, "merge_points", fail_after_merge)
    with pytest.raises(RuntimeError), Session(db.engine) as session:
        module.merge_duplicates(session, execute=True)
    assert db_session.scalar(select(func.count()).select_from(KnowledgePoint)) == 4
    assert db_session.scalar(select(func.count()).select_from(KnowledgePointQuestion)) == 2


def test_merger_supports_legacy_schema_without_version(client, db_session, duplicate_points):
    db_session.close()
    with db.engine.begin() as connection:
        connection.execute(text("ALTER TABLE knowledge_points DROP COLUMN version"))
    url = str(db.engine.url)
    assert run_merger(url, "--dry-run")["merged_count"] == 1
    assert "version" not in {column["name"] for column in inspect(db.engine).get_columns("knowledge_points")}
    assert run_merger(url, "--execute")["merged_count"] == 1
    assert "version" in {column["name"] for column in inspect(db.engine).get_columns("knowledge_points")}


def test_concurrent_manual_creation_deduplicates(client):
    def create(name):
        with Session(db.engine) as session:
            point = upsert_points(session, "local", None, None, [{"name": name}])[0]
            session.commit()
            return point.id

    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(create, ["函数连续性与间断点", "函数的连续性与间断点"]))
    assert ids[0] == ids[1]


def test_quiz_attempt_snapshot_roundtrip_partial_unanswered_and_latest(client, document, db_session, monkeypatch):
    quiz = client.post("/api/quizzes/generate", json={"count": 2, "types": ["short_answer"]}).json()
    assert quiz["last_attempt"] is None
    answers = [{"question_id": quiz["questions"][0]["id"], "answer": "测试",
                "used_hint": True, "used_answer": False, "duration_ms": 4321, "difficulty": "easy"}]
    response = client.post(f"/api/quizzes/{quiz['id']}/submit", json={"answers": answers})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["score"] == 25
    attempt = client.get(f"/api/quizzes/{quiz['id']}").json()["last_attempt"]
    assert attempt["snapshot_available"] and attempt["results"] == result["results"]
    assert attempt["answers"] == {quiz["questions"][0]["id"]: "测试", quiz["questions"][1]["id"]: ""}
    assert attempt["results"][0]["my_answer"] == "测试" and attempt["results"][0]["score"] == 50
    assert attempt["results"][1]["score"] == 0 and attempt["results"][1]["my_answer"] == ""
    stored = db_session.get(QuizAttempt, attempt["id"])
    assert stored.answers == attempt["answers"]
    assert len(stored.results) == len(result["results"])
    assert [{key: saved[key] for key in public} for saved, public in zip(stored.results, result["results"])] == result["results"]
    metadata_fields = ("used_hint", "used_answer", "duration_ms", "difficulty", "evidence_source")
    assert [{key: saved.get(key) for key in metadata_fields} for saved in stored.results] == [
        {"used_hint": True, "used_answer": False, "duration_ms": 4321,
         "difficulty": "easy", "evidence_source": "quiz"},
        {"used_hint": False, "used_answer": False, "duration_ms": None,
         "difficulty": None, "evidence_source": "quiz"},
    ]
    question = db_session.get(Question, quiz["questions"][0]["id"])
    question.answer = "修改后的参考答案"
    question.source_quote = "修改后的引用"
    stored.submitted_at = now() - timedelta(days=1)
    db_session.commit()
    assert client.get(f"/api/quizzes/{quiz['id']}").json()["last_attempt"]["results"] == result["results"]
    latest = client.post(f"/api/quizzes/{quiz['id']}/submit", json={"answers": []}).json()
    reopened = client.get(f"/api/quizzes/{quiz['id']}").json()["last_attempt"]
    assert reopened["id"] != attempt["id"] and reopened["results"] == latest["results"]
    assert reopened["score"] == 0
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert client.get(f"/api/quizzes/{quiz['id']}").status_code == 404


def test_quiz_attempt_legacy_migration_and_score_only_history(tmp_path, monkeypatch):
    engine = db.make_engine(f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE quiz_attempts (id VARCHAR(36) PRIMARY KEY, user_id VARCHAR(100), "
                                "quiz_id VARCHAR(36), score FLOAT, submitted_at DATETIME)"))
        connection.execute(text("INSERT INTO quiz_attempts VALUES ('attempt', 'local', 'quiz', 87, '2026-11-07')"))
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(db, "SessionLocal", sessionmaker(bind=engine, expire_on_commit=False))
    try:
        db.init_db()
        db.init_db()
        assert {"answers", "results"}.issubset({column["name"] for column in inspect(engine).get_columns("quiz_attempts")})
        with Session(engine) as session:
            legacy = session.get(QuizAttempt, "attempt")
            assert legacy.score == 87 and legacy.answers is None and legacy.results is None
    finally:
        engine.dispose()


def test_legacy_quiz_attempt_returns_score_without_fabricated_results(client, quiz, db_session):
    db_session.add(QuizAttempt(quiz_id=quiz["id"], score=87))
    db_session.commit()
    attempt = client.get(f"/api/quizzes/{quiz['id']}").json()["last_attempt"]
    assert attempt["score"] == 87 and attempt["correct_count"] is None
    assert attempt["results"] == [] and attempt["answers"] == {} and not attempt["snapshot_available"]
