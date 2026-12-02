from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest
from sqlalchemy import func, inspect, select, text

from app import db
from app.config import get_settings
from app.models import (GoodQuestion, KnowledgeEvidence, KnowledgePoint, KnowledgePointQuestion,
                        Question, Quiz, Subject, now)
from app.services.teaching import good_questions as service
from app.services.teaching.answer_key import save_correction
from app.services.knowledge.knowledge import link_question


def make_question(session, stem="求函数 f(x)=x^2 的导数", *, user="local", count=1):
    subject = Subject(user_id=user, name=f"数学-{stem}")
    quiz = Quiz(user_id=user, title="好题核验")
    session.add_all([subject, quiz])
    session.flush()
    question = Question(user_id=user, quiz_id=quiz.id, ordinal=1, type="calculation",
                        stem=stem, answer="2x", explanation="应用幂函数求导公式，得2x。令x=1验算得2。",
                        kp_analysis="幂函数求导公式及其应用")
    session.add(question)
    session.flush()
    points = []
    for index in range(count):
        point = KnowledgePoint(user_id=user, subject_id=subject.id, name=f"求导方法{index}")
        session.add(point)
        session.flush()
        # link_question uses the attached session and does not depend on the active user.
        link_question(point, question.id)
        points.append(point)
    session.commit()
    return question, points, subject


def valid_check(points, **changes):
    return service.QualityCheck(**dict(dict(answer_correct=True, explanation_quality=0.9,
        knowledge_point_ids=[point.id for point in points], confidence="high",
        verification="独立求导得到2x，代入x=1核验。", reason="推导完整，考查幂函数求导。"), **changes))


@pytest.fixture
def verified(monkeypatch):
    monkeypatch.setattr(service, "validate_quality", lambda session, question, points: valid_check(points))


def scan(client):
    response = client.post("/api/good-questions/scan")
    assert response.status_code == 200, response.text
    return response.json()


def add_attempts(session, question, points, count, *, user="local", assisted=False, source="quiz"):
    for index in range(count):
        timestamp = now() + timedelta(seconds=index)
        for point in points:
            session.add(KnowledgeEvidence(user_id=user, question_id=question.id,
                knowledge_point_id=point.id, correct=False, source=source,
                used_answer=assisted, used_hint=False, created_at=timestamp))
    session.commit()


@pytest.mark.parametrize("coverage,samples,error,expected", [
    (1, 0, 0, 0.7), (1, 4, 1, 0.7), (1, 5, 1, 1.0),
    (0.5, 4, 1, 0.35), (0.5, 5, 1, 0.65), (0, 5, 1, 0.3),
])
def test_scoring_and_minimum_sample_threshold(coverage, samples, error, expected):
    assert service.selection_score(coverage, samples, error) == expected


@pytest.mark.parametrize("changes", [
    {"answer_correct": False}, {"confidence": "medium"}, {"verification": " "},
    {"explanation_quality": 0.7999}, {"knowledge_point_ids": []},
    {"knowledge_point_ids": ["unrelated"]}, {"reason": " "},
])
def test_quality_gates_precede_deduplication(client, db_session, monkeypatch, changes):
    _, points, _ = make_question(db_session)
    monkeypatch.setattr(service, "validate_quality", lambda *args: valid_check(points, **changes))
    monkeypatch.setattr(service, "stem_similarity", lambda *args: pytest.fail("未通过质量核验应直接跳过"))
    result = scan(client)
    assert result["suggested"] == 0
    assert result["decisions"][0]["reason"]
    assert client.get("/api/good-questions").json() == []


def test_quality_boundary_reason_version_and_idempotent_scan(client, db_session, monkeypatch):
    question, points, subject = make_question(db_session)
    monkeypatch.setattr(service, "validate_quality", lambda *args: valid_check(points, explanation_quality=0.8))
    assert scan(client)["suggested"] == 1
    entries = client.get("/api/good-questions").json()
    entry = entries[0]
    assert entry["question_id"] == question.id and entry["quiz_id"] == question.quiz_id
    assert entry["knowledge_point_id"] == points[0].id and entry["subject_id"] == subject.id
    assert entry["score"] == 0.7 and entry["category"] == "classic" and entry["status"] == "suggested"
    assert entry["version"] == service.VERSION
    assert "不足5" in entry["reason"] and "0.80" in entry["reason"] and "验算" in entry["reason"]
    assert scan(client)["suggested"] == 0
    assert client.get("/api/good-questions").json() == entries


@pytest.mark.parametrize("similarity,expected", [(0.9, 1), (0.90001, 0), (1.0, 0)])
def test_strict_similarity_threshold(client, db_session, monkeypatch, verified, similarity, expected):
    make_question(db_session)
    assert scan(client)["suggested"] == 1
    make_question(db_session, "求三角函数 y=sin(x) 的导数")
    monkeypatch.setattr(service, "stem_similarity", lambda *args: similarity)
    assert scan(client)["suggested"] == expected


def test_real_stem_similarity_preserves_math_and_ignores_whitespace():
    assert service.stem_similarity("计算 f(x) = x²？", "计算f(x)=x^2?") == 1
    assert service.stem_similarity("x+1", "x-1") < 0.9
    assert service.stem_similarity("大写A", "大写a") < 0.9


def test_rejection_survives_scan_accept_and_reimport(client, db_session, verified, monkeypatch):
    question, _, _ = make_question(db_session)
    scan(client)
    entry = client.get("/api/good-questions").json()[0]
    path = f"/api/good-questions/{entry['id']}"
    assert client.post(path + "/accept").json()["status"] == "accepted"
    assert client.post(path + "/reject").json()["status"] == "rejected"
    assert client.post(path + "/reject").json()["status"] == "rejected"
    assert client.post(path + "/accept").json()["status"] == "rejected"
    monkeypatch.setattr(service, "validate_quality", lambda *args: pytest.fail("否决题不能重新核验"))
    assert scan(client)["suggested"] == 0
    assert client.get("/api/good-questions").json() == []
    db_session.expire_all()
    saved = db_session.get(GoodQuestion, entry["id"])
    assert saved.status == "rejected" and saved.question_id == question.id
    monkeypatch.setattr(service, "validate_quality", lambda session, q, points: valid_check(points))
    make_question(db_session, "求函数 f(x) = x^2 的导数？")
    result = scan(client)
    assert result["suggested"] == 0
    assert any("否决相似题" in row["reason"] for row in result["decisions"])


@pytest.mark.parametrize("count,expected", [(4, "comprehensive"), (5, "trap")])
def test_categories_and_multilink_attempt_deduplication(client, db_session, verified, count, expected):
    question, points, _ = make_question(db_session, count=2)
    add_attempts(db_session, question, points, count)
    assert scan(client)["suggested"] == 1
    entry = client.get("/api/good-questions").json()[0]
    assert entry["category"] == expected
    assert f"有效样本{count}" in entry["reason"]


@pytest.mark.parametrize("source,assisted", [("correction", False), ("quiz", True)])
def test_assistance_and_corrections_are_excluded_from_error_rate(client, db_session, verified, source, assisted):
    question, points, _ = make_question(db_session)
    add_attempts(db_session, question, points, 5, source=source, assisted=assisted)
    scan(client)
    entry = client.get("/api/good-questions").json()[0]
    assert entry["category"] == "classic" and "有效样本0" in entry["reason"]


def test_coverage_gain_controls_selection(client, db_session, verified):
    first, points, _ = make_question(db_session)
    scan(client)
    second = Question(user_id="local", quiz_id=first.quiz_id, ordinal=2, type="calculation",
                      stem="用导数定义计算正弦函数在原点的变化率", answer="1", explanation="由正弦极限求出变化率为1。")
    db_session.add(second)
    db_session.flush()
    link_question(points[0], second.id)
    db_session.commit()
    result = scan(client)
    assert result["suggested"] == 0 and any("综合分" in row["reason"] for row in result["decisions"])


@pytest.mark.parametrize("link_after_selection", [False, True])
def test_coverage_uses_only_points_verified_at_selection(client, db_session, monkeypatch, link_after_selection):
    first, points, subject = make_question(db_session, count=2)
    if link_after_selection:
        relation = db_session.scalar(select(KnowledgePointQuestion).where(
            KnowledgePointQuestion.question_id == first.id,
            KnowledgePointQuestion.knowledge_point_id == points[1].id))
        db_session.delete(relation)
        db_session.commit()
    monkeypatch.setattr(service, "validate_quality", lambda session, question, linked:
                        valid_check([points[0]] if question.id == first.id else linked))
    assert scan(client)["suggested"] == 1
    if link_after_selection:
        link_question(points[1], first.id)
    second = Question(user_id="local", quiz_id=first.quiz_id, ordinal=2, type="calculation",
                      stem="证明可导函数在闭区间上满足罗尔定理的条件", answer="满足连续可导和端点相等",
                      explanation="先验证连续性与可导性，再比较端点函数值。")
    db_session.add(second)
    db_session.flush()
    link_question(points[1], second.id)
    db_session.commit()
    assert scan(client)["suggested"] == 1
    assert len(client.get("/api/good-questions", params={"subject_id": subject.id}).json()) == 2


def test_comprehensive_coverage_snapshot_survives_unlinking(client, db_session, verified):
    first, points, _ = make_question(db_session, count=2)
    assert scan(client)["suggested"] == 1
    entry = db_session.scalar(select(GoodQuestion))
    assert set(entry.verified_knowledge_point_ids) == {point.id for point in points}
    relation = db_session.scalar(select(KnowledgePointQuestion).where(
        KnowledgePointQuestion.question_id == first.id,
        KnowledgePointQuestion.knowledge_point_id == points[1].id))
    db_session.delete(relation)
    second = Question(user_id="local", quiz_id=first.quiz_id, ordinal=2, type="calculation",
                      stem="判断自然对数函数的凹凸性", answer="凹函数",
                      explanation="二阶导数为负，故为凹函数。")
    db_session.add(second)
    db_session.flush()
    link_question(points[1], second.id)
    db_session.commit()
    assert scan(client)["suggested"] == 0


def test_snapshot_migration_preserves_existing_veto(client, db_session, verified, monkeypatch):
    question, _, _ = make_question(db_session)
    scan(client)
    entry = client.get("/api/good-questions").json()[0]
    assert client.post(f"/api/good-questions/{entry['id']}/reject").status_code == 200
    db_session.commit()
    with db.engine.begin() as connection:
        connection.execute(text("ALTER TABLE good_questions DROP COLUMN verified_knowledge_point_ids"))
    db.init_db()
    db.init_db()
    db_session.expire_all()
    saved = db_session.get(GoodQuestion, entry["id"])
    assert saved.verified_knowledge_point_ids is None
    assert saved.question_id == question.id and saved.status == "rejected"
    assert saved.reason == entry["reason"] and saved.version == entry["version"]
    monkeypatch.setattr(service, "validate_quality", lambda *args: pytest.fail("迁移后应保留否决"))
    assert scan(client)["suggested"] == 0


@pytest.mark.parametrize("score,expected", [(0.5999, 0), (0.6, 1)])
def test_admission_score_boundary(client, db_session, verified, monkeypatch, score, expected):
    make_question(db_session)
    monkeypatch.setattr(service, "selection_score", lambda *args: score)
    assert scan(client)["suggested"] == expected


@pytest.mark.parametrize("wrong_count,category", [(2, "classic"), (3, "trap")])
def test_error_rate_category_boundary(client, db_session, verified, wrong_count, category):
    question, points, _ = make_question(db_session)
    add_attempts(db_session, question, points, 5)
    evidence = db_session.scalars(select(KnowledgeEvidence).order_by(KnowledgeEvidence.created_at)).all()
    for row in evidence[wrong_count:]:
        row.correct = True
    db_session.commit()
    scan(client)
    assert client.get("/api/good-questions").json()[0]["category"] == category


def test_changes_during_validation_are_rechecked(client, db_session, monkeypatch):
    question, points, _ = make_question(db_session)

    def validate(*args):
        with db.SessionLocal() as session:
            point = session.get(KnowledgePoint, points[0].id)
            point.summary = "核验期间修改了知识点定义"
            session.commit()
        return valid_check(points)

    monkeypatch.setattr(service, "validate_quality", validate)
    result = scan(client)
    assert result["suggested"] == 0 and "已更新" in result["decisions"][0]["reason"]


def test_database_failure_in_optional_scan_keeps_submission_saved(client, db_session, monkeypatch):
    from sqlalchemy.exc import SQLAlchemyError

    def fail(*args):
        raise SQLAlchemyError("temporary failure")

    monkeypatch.setattr(service, "scan_questions", fail)
    subject = client.post("/api/subjects", json={"name": "数学"}).json()
    response = client.post("/api/mistakes", json={"question_text": "计算导数", "subject_id": subject["id"]})
    assert response.status_code == 200, response.text
    assert db_session.get(Question, response.json()["question"]["id"])
    assert response.json()["good_question_scan"]["suggested"] == 0


def test_filters_user_isolation_and_foreign_evidence(client, db_session, verified, monkeypatch):
    local, points, subject = make_question(db_session)
    foreign, _, _ = make_question(db_session, user="other")
    # A different learner cannot contribute their evidence to local error rates.
    add_attempts(db_session, local, points, 5, user="other")
    result = scan(client)
    assert result["scanned"] == 1
    entry = client.get("/api/good-questions", params={"subject_id": subject.id, "category": "classic"}).json()[0]
    assert client.get("/api/good-questions", params={"category": "trap"}).json() == []
    assert client.get("/api/good-questions", params={"subject_id": "foreign"}).json() == []
    assert client.get("/api/good-questions", params={"category": "invalid"}).status_code == 422
    settings = get_settings()
    monkeypatch.setattr(settings, "default_user_id", "other")
    assert client.get("/api/good-questions").json() == []
    assert client.post(f"/api/good-questions/{entry['id']}/reject").status_code == 404
    assert client.post(f"/api/good-questions/{entry['id']}/accept").status_code == 404
    assert scan(client)["suggested"] == 1  # Foreign learner's identical stem is allowed.
    assert client.get("/api/good-questions").json()[0]["question_id"] == foreign.id


def test_correction_loop_reference_precedence(client, db_session, monkeypatch):
    question, points, _ = make_question(db_session)
    save_correction(db_session, question, "经用户确认的正确答案", "纠正旧答案")
    db_session.commit()
    payloads = []

    def generate(prompt, payload, model):
        payloads.append(payload)
        return valid_check(points)

    monkeypatch.setattr(service, "generate_object", generate)
    assert scan(client)["suggested"] == 1
    assert payloads[0]["reference"]["source"] == "user"
    assert payloads[0]["candidate_answer"] == "经用户确认的正确答案"


@pytest.mark.parametrize("previous", [None, "旧纠正答案"])
def test_correction_changed_during_validation_requires_rescan(client, db_session, monkeypatch, previous):
    question, points, _ = make_question(db_session)
    if previous:
        save_correction(db_session, question, previous)
        db_session.commit()

    def validate(*args):
        with db.SessionLocal() as session:
            save_correction(session, session.get(Question, question.id), "新纠正答案")
            session.commit()
        return valid_check(points)

    monkeypatch.setattr(service, "validate_quality", validate)
    result = scan(client)
    assert result["suggested"] == 0
    assert "已更新" in result["decisions"][0]["reason"]
    assert client.get("/api/good-questions").json() == []


def test_correction_supplies_missing_original_answer(client, db_session, verified):
    question, _, _ = make_question(db_session)
    question.answer = ""
    save_correction(db_session, question, "2x")
    db_session.commit()
    assert scan(client)["suggested"] == 1


def test_original_quiz_history_subject_filter(client, db_session):
    question, _, subject = make_question(db_session)
    make_question(db_session, "另一个学科的题目")
    make_question(db_session, "其他用户的题目", user="other")
    rows = client.get("/api/quizzes", params={"subject_id": subject.id}).json()
    assert [row["id"] for row in rows] == [question.quiz_id]
    assert client.get("/api/quizzes", params={"subject_id": "unknown"}).json() == []


def test_mistake_and_quiz_submission_automatically_suggest(client, db_session, verified, monkeypatch):
    subject = client.post("/api/subjects", json={"name": "数学"}).json()
    response = client.post("/api/mistakes", json={"question_text": "计算函数f(x)=x^2的导数",
        "correct_answer": "2x", "subject_id": subject["id"]})
    assert response.status_code == 200, response.text
    assert response.json()["good_question_scan"]["suggested"] == 1
    question, _, _ = make_question(db_session, "解释拉格朗日中值定理的适用条件")
    from app.routers.teaching import quizzes as router_quizzes
    from app.services.teaching.quiz import Grade
    monkeypatch.setattr(router_quizzes, "resolve_answer", lambda *args: dict(
        answer="2x", source="user", confidence="high", steps=[], citations=[], warnings=[]))
    monkeypatch.setattr(router_quizzes, "grade_question", lambda *args: Grade(False, 0, "回答错误"))
    response = client.post(f"/api/quizzes/{question.quiz_id}/submit", json={
        "answers": [{"question_id": question.id, "answer": "错误答案"}]})
    assert response.status_code == 200, response.text
    assert len(client.get("/api/good-questions").json()) == 2


def test_unavailable_checker_keeps_mistake_saved(client, db_session, monkeypatch):
    from app.llm import LLMError
    def fail(*args):
        raise LLMError("模型暂不可用")
    monkeypatch.setattr(service, "validate_quality", fail)
    subject = client.post("/api/subjects", json={"name": "数学"}).json()
    response = client.post("/api/mistakes", json={"question_text": "求导数", "subject_id": subject["id"]})
    assert response.status_code == 200, response.text
    assert response.json()["good_question_scan"]["suggested"] == 0
    assert db_session.get(Question, response.json()["question"]["id"])


def test_idempotent_migration_and_foreign_key_cleanup(client, db_session, verified):
    # Simulate an existing correction-loop installation before good_questions existed.
    GoodQuestion.__table__.drop(db.engine)
    db.init_db()
    db.init_db()
    assert {column["name"] for column in inspect(db.engine).get_columns("good_questions")} >= {
        "user_id", "question_id", "subject_id", "knowledge_point_id", "category", "reason",
        "score", "version", "status", "created_at"}
    question, _, _ = make_question(db_session)
    scan(client)
    assert client.delete(f"/api/quizzes/{question.quiz_id}").status_code == 200
    assert client.get("/api/good-questions").json() == []


def test_concurrent_scans_serialize_similar_stems(client, db_session, monkeypatch):
    first, _, _ = make_question(db_session)
    second, _, _ = make_question(db_session, "求函数 f(x) = x^2 的导数？")
    barrier = Barrier(2)

    def check(session, question, points):
        barrier.wait(timeout=10)
        return valid_check(points)

    monkeypatch.setattr(service, "validate_quality", check)

    def suggest(identifier):
        with db.SessionLocal() as session:
            result = service.suggest_question(session, identifier)
            session.commit()
            return result

    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(suggest, [first.id, second.id]))
    assert sum(row["outcome"] == "suggested" for row in results) == 1
    assert db_session.scalar(select(func.count()).select_from(GoodQuestion)) == 1
