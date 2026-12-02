"""B3 结构化错因标签：枚举、关键词归类、订正/新轮、迁移与按需聚合。"""
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

import app.db as db_mod
from app.db import init_db
from app.models import KnowledgeEvidence, KnowledgePoint, MistakeState, Question, Quiz, Subject
from app.services.knowledge.knowledge import link_question
from app.services.review.mistake_states import resolve_error_tag


def test_resolve_error_tag_explicit_and_fallback():
    assert resolve_error_tag("formula", "随便写的") == "formula"
    assert resolve_error_tag(None, "牛顿第二定律公式记错了") == "formula"
    assert resolve_error_tag(None, "最后一步算错符号了") == "calculation"
    assert resolve_error_tag(None, "审题漏看了单位") == "reading"
    assert resolve_error_tag(None, "极限概念混淆") == "concept"
    assert resolve_error_tag(None, "辅助线方法卡壳") == "method"
    assert resolve_error_tag(None, "完全无关的描述") == "other"


def test_correction_and_new_cycle_error_tag(client, db_session):
    subject = Subject(user_id="local", name="高数")
    db_session.add(subject)
    db_session.flush()
    point = KnowledgePoint(user_id="local", name="导数", subject_id=subject.id, understanding_status="见过")
    quiz = Quiz(title="错因测试", document_ids=[])
    db_session.add_all([point, quiz])
    db_session.flush()
    question = Question(quiz_id=quiz.id, ordinal=1, type="true_false", stem="判断", answer="true")
    db_session.add(question)
    db_session.flush()
    link_question(point, question.id)
    db_session.add(KnowledgeEvidence(
        user_id="local", knowledge_point_id=point.id, source="quiz",
        dedupe_key="seed:1", correct=False, independent=True,
    ))
    db_session.commit()

    wrong = client.post(f"/api/quizzes/{quiz.id}/submit", json={
        "answers": [{"question_id": question.id, "answer": "false"}], "allow_ai": False,
    })
    assert wrong.status_code == 200
    state = db_session.query(MistakeState).filter_by(question_id=question.id).one()

    # 1. 不传 error_tag 时按关键词自动归类
    res = client.post(f"/api/mistakes/{state.id}/correction", json={
        "cause": "求导公式记错了", "fix": "默写基本求导公式表", "version": 1, "idempotency_key": "c1",
    })
    assert res.status_code == 200, res.text
    assert res.json()["mistake"]["error_tag"] == "formula"

    # 2. 显式传入不同 error_tag 使用同一幂等键触发 409
    conflict = client.post(f"/api/mistakes/{state.id}/correction", json={
        "cause": "求导公式记错了", "fix": "默写基本求导公式表", "error_tag": "concept",
        "version": 1, "idempotency_key": "c1",
    })
    assert conflict.status_code == 409

    # 3. /api/mastery/weak 默认不破坏原有键集，include_error_tags=true 返回聚合标签
    default_weak = client.get("/api/mastery/weak").json()
    item_default = default_weak["groups"][0]["items"][0]
    assert "error_tags" not in item_default

    tagged_weak = client.get("/api/mastery/weak", params={"include_error_tags": "true"}).json()
    group = tagged_weak["groups"][0]
    assert group["top_error_tags"][0]["tag"] == "formula"
    assert group["items"][0]["error_tags"][0]["count"] >= 1


def test_init_db_adds_error_tag_to_old_mistake_states(tmp_path, monkeypatch):
    db_file = tmp_path / "legacy.db"
    eng = create_engine(f"sqlite:///{db_file}")
    with eng.begin() as conn:
        conn.execute(text(
            "CREATE TABLE mistake_states (id VARCHAR(36) PRIMARY KEY, user_id VARCHAR(64), "
            "item_key VARCHAR(200), question_id VARCHAR(36), status VARCHAR(20), cause TEXT, "
            "fix TEXT, cycle INTEGER, version INTEGER, redo_at DATETIME)"
        ))
    monkeypatch.setattr(db_mod, "engine", eng)
    monkeypatch.setattr(db_mod, "SessionLocal", sessionmaker(autocommit=False, autoflush=False, bind=eng))
    init_db()
    init_db()  # 幂等运行两次
    with eng.connect() as conn:
        cols = {row[1] for row in conn.execute(text("PRAGMA table_info(mistake_states)"))}
    assert "error_tag" in cols
