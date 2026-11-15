"""AI 工具层第一批 5 个只读工具测试（docs/design/ai-intelligence-ruling.md §2）。

覆盖：正常输出与字段契约、参数非法、用户隔离/越权、超时、空结果、8KB 上限、
结构化错误与审计记录。工具在独立线程/独立会话中执行，断言读取落库后的真实数据。
"""
import json
import logging
import time
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import (
    Chunk,
    Course,
    CourseLesson,
    Document,
    KnowledgeEvidence,
    KnowledgePoint,
    KnowledgePointDocument,
    LearningEvent,
    LessonPoint,
    MistakeState,
    Question,
    Quiz,
    ReviewItem,
    Subject,
    now,
)
from app.services import ai_tools

TOOL_NAMES = {
    "search_knowledge_points",
    "search_chunks",
    "get_mastery",
    "get_mistakes",
    "get_review_due",
}


# ---------------------------------------------------------------------------
# 调用与造数
# ---------------------------------------------------------------------------

def call(client, name, arguments=None):
    response = client.post(f"/api/ai/tools/{name}", json={"arguments": arguments or {}})
    assert response.status_code == 200, response.text
    return response.json()


def ok(client, name, arguments=None):
    body = call(client, name, arguments)
    assert body["ok"] is True, body
    assert body["tool"] == name
    assert ai_tools._encode_size(body) <= ai_tools.MAX_OUTPUT_BYTES
    return body["data"]


def error(client, name, arguments=None):
    body = call(client, name, arguments)
    assert body["ok"] is False, body
    assert set(body["error"]) == {"code", "message"}
    assert body["error"]["message"]
    return body["error"]


def make_subject(db, name="数学", user_id="local"):
    row = Subject(user_id=user_id, name=name)
    db.add(row)
    db.commit()
    return row


def make_point(db, name, *, user_id="local", subject_id=None, status="没接触过", wrong=0):
    row = KnowledgePoint(user_id=user_id, name=name, subject_id=subject_id,
                         understanding_status=status, wrong_count=wrong)
    db.add(row)
    db.commit()
    return row


def make_question(db, stem="题干", *, user_id="local", document_id=None):
    quiz = Quiz(user_id=user_id, title="练习", document_ids=[])
    db.add(quiz)
    db.flush()
    question = Question(user_id=user_id, quiz_id=quiz.id, ordinal=1, type="single_choice",
                        stem=stem, options=[], answer="A",
                        source_document_id=document_id)
    db.add(question)
    db.commit()
    return question


def add_evidence(db, point, *, correct=True, independent=True, source="quiz",
                 created_at=None, user_id=None):
    row = KnowledgeEvidence(user_id=user_id or point.user_id,
                            knowledge_point_id=point.id, correct=correct,
                            independent=independent, source=source)
    if created_at is not None:
        row.created_at = created_at
    db.add(row)
    db.commit()
    return row


def add_mistake(db, *, user_id="local", item_key, question=None, subject_id=None,
                point_ids=(), status="pending", cause=None, cycle=1,
                updated_at=None, redo_at=None, origin_snapshot=None):
    row = MistakeState(user_id=user_id, item_key=item_key,
                       question_id=question.id if question is not None else None,
                       subject_id=subject_id, point_ids=list(point_ids),
                       status=status, cause=cause, cycle=cycle,
                       origin_snapshot=origin_snapshot or {})
    if updated_at is not None:
        row.updated_at = updated_at
    if redo_at is not None:
        row.redo_at = redo_at
    db.add(row)
    db.commit()
    return row


# ---------------------------------------------------------------------------
# 工具清单与信封
# ---------------------------------------------------------------------------

def test_registry_contains_exactly_five_readonly_tools(client):
    assert set(ai_tools.TOOLS) == TOOL_NAMES
    specs = ai_tools.specs()
    assert [spec["name"] for spec in specs] == list(ai_tools.TOOLS)
    assert all({"name", "description", "arguments"} <= set(spec) for spec in specs)
    assert all(spec["arguments"].get("type") == "object" for spec in specs)


def test_unknown_tool_is_structured_without_500(client):
    body = call(client, "no_such_tool", {"anything": 1})
    assert body["ok"] is False
    assert body["error"]["code"] == "TOOL_NOT_FOUND"
    assert body["meta"]["duration_ms"] >= 0


def test_endpoint_request_shape(client):
    assert client.post("/api/ai/tools/get_mastery", json={"arguments": []}).status_code == 422
    missing = client.post("/api/ai/tools/get_mastery", json={})
    assert missing.status_code == 200
    assert missing.json()["error"]["code"] == "INVALID_ARGUMENTS"


# ---------------------------------------------------------------------------
# search_knowledge_points
# ---------------------------------------------------------------------------

def test_search_knowledge_points_contract(client, db_session):
    subject = make_subject(db_session, "数学")
    other_subject = make_subject(db_session, "物理")
    target = make_point(db_session, "二项式定理", subject_id=subject.id, status="能独立做")
    make_point(db_session, "二项式系数", subject_id=subject.id, status="见过")
    make_point(db_session, "动量守恒", subject_id=other_subject.id, status="熟练稳定")
    course = Course(user_id="local", subject_id=subject.id, title="组合数学基础")
    db_session.add(course)
    db_session.flush()
    lesson = CourseLesson(course_id=course.id, order_index=0, title="第一讲")
    db_session.add(lesson)
    db_session.flush()
    db_session.add(LessonPoint(lesson_id=lesson.id, point_id=target.id, order_index=0))
    db_session.commit()

    data = ok(client, "search_knowledge_points", {"query": "二项式"})
    assert {item["name"] for item in data} == {"二项式定理", "二项式系数"}
    assert all(set(item) == {"id", "name", "subject", "course", "stage"} for item in data)
    matched = next(item for item in data if item["id"] == target.id)
    assert matched == {"id": target.id, "name": "二项式定理", "subject": "数学",
                       "course": "组合数学基础", "stage": "能独立做"}
    assert ok(client, "search_knowledge_points",
              {"query": "二项式", "subject_id": other_subject.id}) == []
    assert ok(client, "search_knowledge_points", {"query": "不存在的主题"}) == []


def test_search_knowledge_points_user_isolation(client, db_session):
    foreign_subject = make_subject(db_session, "别人学科", user_id="other")
    foreign_point = make_point(db_session, "二项式定理", user_id="other",
                               subject_id=foreign_subject.id)
    assert ok(client, "search_knowledge_points", {"query": "二项式"}) == []
    assert error(client, "search_knowledge_points",
                 {"query": "二项式", "subject_id": foreign_subject.id})["code"] == "NOT_FOUND"
    result = ai_tools.call("search_knowledge_points", {"query": "二项式"}, user_id="other")
    assert result["ok"] is True
    assert [item["id"] for item in result["data"]] == [foreign_point.id]


# ---------------------------------------------------------------------------
# search_chunks
# ---------------------------------------------------------------------------

def test_search_chunks_returns_owned_locatable_snippets(client, db_session):
    subject = make_subject(db_session, "材料力学")
    document = client.post("/api/documents/text", json={
        "title": "应力集中讲义", "subject_id": subject.id,
        "text": "# 应力集中\n" + "应力集中是局部应力增大的现象，弹性材料遵循胡克定律。" * 60,
    }).json()
    assert document["status"] == "ready", document
    point = make_point(db_session, "应力集中", subject_id=subject.id, status="见过")
    db_session.add(KnowledgePointDocument(knowledge_point_id=point.id,
                                          document_id=document["id"]))
    db_session.commit()

    data = ok(client, "search_chunks", {"query": "应力集中", "limit": 3})
    assert 1 <= len(data) <= 3
    assert all(set(item) == {"chunk_id", "text", "locator", "doc_title"} for item in data)
    first = data[0]
    assert first["doc_title"] == "应力集中讲义"
    assert "应力集中" in first["text"]
    assert len(first["text"]) <= ai_tools.CHUNK_TEXT_CHARS
    own_chunks = {row.id for row in db_session.scalars(
        select(Chunk).where(Chunk.document_id == document["id"]))}
    assert {item["chunk_id"] for item in data} <= own_chunks

    scoped = ok(client, "search_chunks",
                {"query": "胡克定律", "knowledge_point_id": point.id, "limit": 8})
    assert scoped and {item["chunk_id"] for item in scoped} <= own_chunks


def test_search_chunks_empty_and_foreign_scope(client, db_session):
    bare = make_point(db_session, "没有资料的知识点")
    assert ok(client, "search_chunks",
              {"query": "应力集中", "knowledge_point_id": bare.id}) == []
    foreign_point = make_point(db_session, "别人的点", user_id="other")
    assert error(client, "search_chunks",
                 {"query": "应力", "knowledge_point_id": foreign_point.id})["code"] == "NOT_FOUND"
    assert ok(client, "search_chunks", {"query": "应力"}) == []


def test_search_chunks_does_not_leak_other_users_documents(client, db_session):
    foreign_subject = make_subject(db_session, "别人的材料", user_id="other")
    foreign_document = Document(user_id="other", subject_id=foreign_subject.id,
                                title="别人的讲义", source_type="text", status="ready")
    db_session.add(foreign_document)
    db_session.flush()
    db_session.add(Chunk(document_id=foreign_document.id, ordinal=0,
                         text="应力集中是别人的资料", locator="第1页"))
    db_session.commit()
    assert ok(client, "search_chunks", {"query": "应力"}) == []


# ---------------------------------------------------------------------------
# get_mastery
# ---------------------------------------------------------------------------

def test_get_mastery_contract(client, db_session):
    subject = make_subject(db_session, "数学")
    strong = make_point(db_session, "二项式定理", subject_id=subject.id, status="能独立做")
    add_evidence(db_session, strong, created_at=now() - timedelta(days=1))
    add_evidence(db_session, strong, created_at=now() - timedelta(hours=2))
    data = ok(client, "get_mastery", {"point_id": strong.id})
    assert set(data) == {"stage", "evidence_count", "last_at", "weak_reasons"}
    assert data["stage"] == "能独立做"
    assert data["evidence_count"] == 2
    assert data["last_at"].endswith("Z")
    assert data["weak_reasons"] == []
    # 服务层函数可直接调用（调试端点之外的第二入口）
    direct = ai_tools.get_mastery(db_session, "local",
                                  ai_tools.GetMasteryArgs(point_id=strong.id))
    assert direct == data


def test_get_mastery_weak_reasons(client, db_session):
    weak = make_point(db_session, "动量守恒", status="见过", wrong=2)
    reasons = ok(client, "get_mastery", {"point_id": weak.id})["weak_reasons"]
    assert any("见过" in reason for reason in reasons)
    assert any("答错 2" in reason for reason in reasons)
    assert any("尚无作答证据" in reason for reason in reasons)
    assert len(reasons) <= ai_tools.MAX_WEAK_REASONS

    supported = make_point(db_session, "机械能", status="能跟做")
    add_evidence(db_session, supported, correct=True, independent=False)
    supported_reasons = ok(client, "get_mastery", {"point_id": supported.id})["weak_reasons"]
    assert any("独立作答证据" in reason for reason in supported_reasons)


def test_get_mastery_missing_and_foreign_point(client, db_session):
    foreign = make_point(db_session, "别人的点", user_id="other")
    assert error(client, "get_mastery", {"point_id": "missing"})["code"] == "NOT_FOUND"
    assert error(client, "get_mastery", {"point_id": foreign.id})["code"] == "NOT_FOUND"
    foreign_result = ai_tools.call("get_mastery", {"point_id": foreign.id}, user_id="other")
    assert foreign_result["ok"] is True
    assert foreign_result["data"]["stage"] == "没接触过"


# ---------------------------------------------------------------------------
# get_mistakes
# ---------------------------------------------------------------------------

def test_get_mistakes_by_point_and_subject(client, db_session):
    subject = make_subject(db_session, "数学")
    point_a = make_point(db_session, "二项式定理", subject_id=subject.id)
    point_b = make_point(db_session, "二项式系数", subject_id=subject.id)
    question_a = make_question(db_session, stem="二项式定理展开式中常数项是？")
    question_b = make_question(db_session, stem="二项式系数之和是多少？")
    add_mistake(db_session, item_key="question:a", question=question_a,
                subject_id=subject.id, point_ids=[point_a.id], cause="符号错误",
                cycle=2, updated_at=now() - timedelta(days=3))
    add_mistake(db_session, item_key="question:b", question=question_b,
                subject_id=subject.id, point_ids=[point_b.id], cycle=1,
                updated_at=now())
    add_mistake(db_session, user_id="other", item_key="manual:1",
                point_ids=[point_a.id], subject_id=subject.id)

    by_point = ok(client, "get_mistakes", {"point_id": point_a.id})
    assert len(by_point) == 1
    item = by_point[0]
    assert set(item) == {"question", "wrong_count", "error_cause", "last_at"}
    assert item["question"] == question_a.stem
    assert item["wrong_count"] == 2
    assert item["error_cause"] == "符号错误"
    assert item["last_at"].endswith("Z")

    by_subject = ok(client, "get_mistakes", {"subject_id": subject.id})
    assert {row["question"] for row in by_subject} == {question_a.stem, question_b.stem}
    assert by_subject[0]["question"] == question_b.stem  # 最近更新优先
    assert by_subject[0]["error_cause"] is None

    empty_point = make_point(db_session, "没有错题的知识点")
    assert ok(client, "get_mistakes", {"point_id": empty_point.id}) == []


def test_get_mistakes_requires_scope_and_isolates(client, db_session):
    subject = make_subject(db_session, "数学")
    point = make_point(db_session, "二项式定理", subject_id=subject.id)
    add_mistake(db_session, item_key="question:x", point_ids=[point.id],
                subject_id=subject.id)
    assert error(client, "get_mistakes", {})["code"] == "INVALID_ARGUMENTS"
    assert error(client, "get_mistakes", {"point_id": point.id, "limit": 11})["code"] == "INVALID_ARGUMENTS"
    foreign_subject = make_subject(db_session, "别人学科", user_id="other")
    foreign_point = make_point(db_session, "别人的点", user_id="other")
    assert error(client, "get_mistakes", {"subject_id": foreign_subject.id})["code"] == "NOT_FOUND"
    assert error(client, "get_mistakes", {"point_id": foreign_point.id})["code"] == "NOT_FOUND"
    other_view = ai_tools.call("get_mistakes", {"subject_id": subject.id}, user_id="other")
    assert other_view["ok"] is False
    assert other_view["error"]["code"] == "NOT_FOUND"


# ---------------------------------------------------------------------------
# get_review_due
# ---------------------------------------------------------------------------

def test_get_review_due_counts_three_kinds(client, db_session):
    subject = make_subject(db_session, "数学")
    document = Document(user_id="local", subject_id=subject.id, title="讲义",
                        source_type="text", status="ready")
    db_session.add(document)
    db_session.flush()
    review_question = make_question(db_session, stem="到期复习题", document_id=document.id)
    db_session.add(ReviewItem(user_id="local", question_id=review_question.id,
                              due_at=now() - timedelta(days=2)))
    db_session.add(LearningEvent(
        user_id="local", subject_id=subject.id, kind="check",
        detail={"question": "延迟复测题",
                "due_at": (now() - timedelta(days=1)).isoformat()}))
    redo_question = make_question(db_session, stem="复做题")
    add_mistake(db_session, item_key="question:redo", question=redo_question,
                subject_id=subject.id, status="corrected", redo_at=now() - timedelta(hours=1),
                origin_snapshot={"stem": "复做题"})
    db_session.commit()

    data = ok(client, "get_review_due", {})
    assert data["count"] == 3
    assert [item["kind"] for item in data["top5"]] == ["srs", "retention", "mistake_redo"]
    for item in data["top5"]:
        assert {"id", "kind", "subject_id", "knowledge_point_id", "due_at",
                "priority", "reason", "title"} <= set(item)
        assert item["due_at"].endswith("Z")
    titles = {item["kind"]: item["title"] for item in data["top5"]}
    assert titles == {"srs": "到期复习题", "retention": "延迟复测题",
                      "mistake_redo": "复做题"}
    assert ok(client, "get_review_due", {"subject_id": subject.id})["count"] == 3
    empty_subject = make_subject(db_session, "空学科")
    assert ok(client, "get_review_due", {"subject_id": empty_subject.id}) == {
        "count": 0, "top5": []}


def test_get_review_due_empty_and_isolated(client, db_session):
    assert ok(client, "get_review_due", {}) == {"count": 0, "top5": []}
    other = ai_tools.call("get_review_due", {}, user_id="other")
    assert other["ok"] is True and other["data"] == {"count": 0, "top5": []}
    foreign_subject = make_subject(db_session, "别人学科", user_id="other")
    assert error(client, "get_review_due", {"subject_id": foreign_subject.id})["code"] == "NOT_FOUND"


# ---------------------------------------------------------------------------
# 参数、超时、体积与审计
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("name,arguments", [
    ("search_knowledge_points", {}),
    ("search_knowledge_points", {"query": "   "}),
    ("search_knowledge_points", {"query": "矩阵", "unexpected": 1}),
    ("search_knowledge_points", {"query": "矩阵", "subject_id": ""}),
    ("search_chunks", {"query": "矩阵", "limit": 9}),
    ("search_chunks", {"query": "", "limit": 3}),
    ("get_mastery", {}),
    ("get_mastery", {"point_id": "x" * 65}),
    ("get_mistakes", {}),
    ("get_mistakes", {"point_id": "p", "limit": 0}),
    ("get_mistakes", {"subject_id": "s", "limit": "abc"}),
    ("get_review_due", {"subject_id": 123}),
])
def test_invalid_arguments_are_structured(client, name, arguments):
    assert error(client, name, arguments)["code"] == "INVALID_ARGUMENTS"


def test_timeout_is_structured_and_not_500(client, monkeypatch):
    def slow(_db, _user_id, _args):
        time.sleep(0.5)
        return {}

    monkeypatch.setitem(ai_tools.TOOLS, "get_mastery",
                        ai_tools.Tool("get_mastery", "slow", ai_tools.GetMasteryArgs, slow))
    result = ai_tools.call("get_mastery", {"point_id": "missing"},
                           user_id="local", timeout=0.05)
    assert result["ok"] is False
    assert result["error"]["code"] == "TIMEOUT"
    assert result["meta"]["duration_ms"] >= 50


def test_unexpected_failure_is_structured_not_500(client, monkeypatch):
    def broken(_db, _user_id, _args):
        raise RuntimeError("模拟工具内部异常")

    monkeypatch.setitem(ai_tools.TOOLS, "get_mastery",
                        ai_tools.Tool("get_mastery", "broken", ai_tools.GetMasteryArgs, broken))
    result = ai_tools.call("get_mastery", {"point_id": "missing"}, user_id="local")
    assert result["ok"] is False
    assert result["error"]["code"] == "INTERNAL_ERROR"
    assert result["error"]["message"]
    assert ai_tools._encode_size(result) <= ai_tools.MAX_OUTPUT_BYTES


def test_output_size_is_capped(client, monkeypatch):
    def flood(_db, _user_id, _args):
        return [{"text": "y" * 400} for _ in range(40)]

    monkeypatch.setitem(ai_tools.TOOLS, "get_mastery",
                        ai_tools.Tool("get_mastery", "flood", ai_tools.GetMasteryArgs, flood))
    body = call(client, "get_mastery", {"point_id": "missing"})
    assert body["ok"] is True
    assert len(body["data"]) < 40
    assert ai_tools._encode_size(body) <= ai_tools.MAX_OUTPUT_BYTES

    def oversized(_db, _user_id, _args):
        return {"text": "y" * (ai_tools.MAX_OUTPUT_BYTES * 3)}

    monkeypatch.setitem(ai_tools.TOOLS, "get_mastery",
                        ai_tools.Tool("get_mastery", "huge", ai_tools.GetMasteryArgs, oversized))
    rejected = ai_tools.call("get_mastery", {"point_id": "missing"}, user_id="local")
    assert rejected["error"]["code"] == "OUTPUT_TOO_LARGE"
    assert ai_tools._encode_size(rejected) <= ai_tools.MAX_OUTPUT_BYTES


def test_audit_log_records_required_fields(client, db_session, caplog):
    point = make_point(db_session, "审计点")
    with caplog.at_level(logging.INFO, logger="app.services.ai_tools"):
        ok(client, "get_mastery", {"point_id": point.id})
    messages = [record.getMessage() for record in caplog.records
                if "ai_tool_call" in record.getMessage()]
    assert messages
    payload = json.loads(messages[-1].split(" ", 1)[1])
    assert set(payload) == {"tool", "user_id", "args_hash", "ok", "duration_ms",
                            "result_size"}
    assert payload["tool"] == "get_mastery"
    assert payload["user_id"] == "local"
    assert payload["ok"] is True
    assert len(payload["args_hash"]) == 16
    assert payload["result_size"] > 0
