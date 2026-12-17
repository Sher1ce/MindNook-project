"""AI 工具的响应契约、权限、泄漏隔离与执行预算测试。"""
import json
import logging
import time
from datetime import timedelta

import pytest
from sqlalchemy import func, select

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
from app.services.agent import ai_tools
from app.services.agent.ai_contract import SAFE_ERRORS, ToolBudget

TOOL_NAMES = {"search_knowledge_points", "search_chunks", "get_mastery",
              "get_mistakes", "get_review_due", "get_learning_path", "query_learner_memory",
              "list_documents", "list_courses", "get_document_outline", "read_document_section",
              "verify_math", "get_wisdom_status", "grade_english_essay", "lookup_vocab", "get_paper_summary",
              "pull_mistake_drill", "grade_and_record", "save_note_or_card_draft", "suggest_workspace_actions", "remember_learner_memory", "ocr_extract_image", "workspace_list", "workspace_read", "export_study_document", "workspace_write", "workspace_patch", "get_viz_template", "get_topic_snapshot", "run_code_sandbox",
              "create_english_study_plan", "navigate_to_page", "create_study_course", "save_text_to_library",
              "update_course_outline", "upsert_lesson_content", "list_knowledge_points", "web_search"}
ENVELOPE_KEYS = {"status", "data", "as_of_utc", "source_versions", "truncated"}
OPTIONAL_ENVELOPE_KEYS = {"reason_code", "retryable", "elapsed_ms"}


# ---- 调用与造数 ----

def call(client, name, arguments=None, budget_session_id=None):
    payload = {"arguments": arguments or {}}
    if budget_session_id is not None:
        payload["budget_session_id"] = budget_session_id
    response = client.post(f"/api/ai/tools/{name}", json=payload)
    assert response.status_code == 200, response.text
    return response.json()

def assert_envelope(body):
    assert ENVELOPE_KEYS <= set(body) <= ENVELOPE_KEYS | OPTIONAL_ENVELOPE_KEYS, body
    if "elapsed_ms" in body:
        assert isinstance(body["elapsed_ms"], float) and body["elapsed_ms"] >= 0
    if "retryable" in body:
        assert isinstance(body["retryable"], bool)
    assert body["as_of_utc"].endswith("Z")
    assert isinstance(body["source_versions"], list)
    assert isinstance(body["truncated"], bool)
    return body

def success(client, name, arguments=None, budget_session_id=None):
    body = assert_envelope(call(client, name, arguments, budget_session_id))
    assert body["status"] in {"ok", "empty"}, body
    assert "reason_code" not in body
    return body

def failure(client, name, arguments=None, *, status, code):
    body = assert_envelope(call(client, name, arguments))
    assert body["status"] == status, body
    assert body["reason_code"] == code, body
    assert body["retryable"] is (code in {"TIMEOUT", "UNAVAILABLE"})
    assert body["data"] is None
    assert body["source_versions"] == []
    assert body["truncated"] is False
    return body

def make_subject(db, name="数学", user_id="local"):
    row = Subject(user_id=user_id, name=name)
    db.add(row)
    db.commit()
    return row

def make_point(db, name, *, user_id="local", subject_id=None, status="没接触过", wrong=0,
               calibrated=True):
    row = KnowledgePoint(user_id=user_id, name=name, subject_id=subject_id,
                         understanding_status=status, wrong_count=wrong,
                         calibrated=calibrated)
    db.add(row)
    db.commit()
    return row

def make_question(db, stem="题干", *, user_id="local", document_id=None, answer="A"):
    quiz = Quiz(user_id=user_id, title="练习", document_ids=[])
    db.add(quiz)
    db.flush()
    question = Question(user_id=user_id, quiz_id=quiz.id, ordinal=1, type="single_choice",
                        stem=stem, options=[], answer=answer,
                        source_document_id=document_id)
    db.add(question)
    db.commit()
    return question

def make_evidence(db, point, *, correct=True, independent=True, source="quiz",
                  created_at=None, user_id=None, question=None):
    row = KnowledgeEvidence(user_id=user_id or point.user_id,
                            knowledge_point_id=point.id, correct=correct,
                            independent=independent, source=source,
                            question_id=question.id if question is not None else None)
    if created_at is not None:
        row.created_at = created_at
    db.add(row)
    db.commit()
    return row

def make_mistake(db, *, user_id="local", item_key, question=None, subject_id=None,
                 point_ids=(), status="pending", cause=None, cycle=1, updated_at=None,
                 redo_at=None, origin_snapshot=None):
    row = MistakeState(user_id=user_id, item_key=item_key,
                       question_id=question.id if question is not None else None,
                       subject_id=subject_id, point_ids=list(point_ids), status=status,
                       cause=cause, cycle=cycle, origin_snapshot=origin_snapshot or {})
    if updated_at is not None:
        row.updated_at = updated_at
    if redo_at is not None:
        row.redo_at = redo_at
    db.add(row)
    db.commit()
    return row


def make_document(db, *, title="未命名资料", text="正文", subject_id=None,
                  user_id="local", locator="第1页#1"):
    document = Document(user_id=user_id, subject_id=subject_id, title=title,
                        source_type="text", status="ready")
    db.add(document)
    db.flush()
    chunk = Chunk(document_id=document.id, ordinal=1, text=text, locator=locator)
    db.add(chunk)
    db.commit()
    return document, chunk


def make_due(db, subject, *, offset_days=2):
    """一条 SRS 到期事实（题源文档归属 subject）。"""
    document, _ = make_document(db, title=f"到期资料{offset_days}", subject_id=subject.id)
    question = make_question(db, stem=f"到期题{offset_days}", document_id=document.id)
    db.add(ReviewItem(user_id="local", question_id=question.id,
                      due_at=now() - timedelta(days=offset_days)))
    db.commit()
    return question


# ---- 契约与信封 ----

def test_registry_envelope_and_unknown_tool(client, db_session):
    assert set(ai_tools.TOOLS) == TOOL_NAMES
    specs = ai_tools.specs()
    assert [spec["name"] for spec in specs] == list(ai_tools.TOOLS)
    assert all(spec["arguments"].get("type") == "object" for spec in specs)
    point = make_point(db_session, "信封点")
    body = success(client, "get_mastery", {"point_id": point.id})
    assert body["status"] == "ok"
    assert body["elapsed_ms"] >= 0
    assert body["truncated"] is False and body["source_versions"] == []
    empty = success(client, "get_review_due", {})
    assert empty["status"] == "empty" and empty["data"]["total"] == 0
    failure(client, "no_such_tool", {"anything": 1},
            status="unavailable", code="TOOL_NOT_FOUND")


def test_search_knowledge_points_contract(client, db_session):
    subject = make_subject(db_session, "数学")
    other = make_subject(db_session, "物理")
    target = make_point(db_session, "二项式定理", subject_id=subject.id,
                        status="能独立做", calibrated=False)
    for index in range(6):
        make_point(db_session, f"二项式练习{index}", subject_id=subject.id)
    make_point(db_session, "二项式物理模型", subject_id=other.id, status="熟练稳定")
    course = Course(user_id="local", subject_id=subject.id, title="组合数学基础")
    db_session.add(course)
    db_session.flush()
    lesson = CourseLesson(course_id=course.id, order_index=0, title="第一讲")
    db_session.add(lesson)
    db_session.flush()
    db_session.add(LessonPoint(lesson_id=lesson.id, point_id=target.id, order_index=0))
    db_session.commit()

    data = success(client, "search_knowledge_points", {"query": "二项式"})["data"]
    assert set(data) == {"items", "total_returned"}
    assert data["total_returned"] == len(data["items"]) == 5
    assert success(client, "search_knowledge_points",
                   {"query": "二项式", "limit": 1})["data"]["total_returned"] == 1
    items = success(client, "search_knowledge_points",
                    {"query": "二项式定理"})["data"]["items"]
    matched = next(item for item in items if item["id"] == target.id)
    assert set(matched) == {"id", "name", "subject_id", "subject", "stage",
                            "calibrated", "course_id", "lesson_id"}
    assert (matched["subject"], matched["subject_id"], matched["stage"],
            matched["calibrated"]) == ("数学", subject.id, "能独立做", False)
    assert (matched["course_id"], matched["lesson_id"]) == (course.id, lesson.id)
    plain = success(client, "search_knowledge_points",
                    {"query": "二项式练习0"})["data"]["items"][0]
    assert "course_id" not in plain and "lesson_id" not in plain
    filtered = success(client, "search_knowledge_points",
                       {"query": "二项式", "subject_id": other.id})["data"]
    assert [item["name"] for item in filtered["items"]] == ["二项式物理模型"]
    assert success(client, "search_knowledge_points",
                   {"query": "不存在的主题"})["status"] == "empty"


def test_search_knowledge_points_forbidden_scope(client, db_session):
    foreign_subject = make_subject(db_session, "别人学科", user_id="other")
    make_point(db_session, "二项式定理", user_id="other", subject_id=foreign_subject.id)
    assert success(client, "search_knowledge_points",
                   {"query": "二项式"})["status"] == "empty"
    failure(client, "search_knowledge_points",
            {"query": "二项式", "subject_id": foreign_subject.id},
            status="forbidden", code="FORBIDDEN")
    failure(client, "search_knowledge_points",
            {"query": "二项式", "subject_id": "missing"},
            status="forbidden", code="FORBIDDEN")


def test_search_chunks_contract(client, db_session):
    subject = make_subject(db_session, "材料力学")
    document = client.post("/api/documents/text", json={
        "title": "应力集中讲义", "subject_id": subject.id,
        "text": "# 应力集中\n" + "应力集中是局部应力增大的现象，弹性材料遵循胡克定律。" * 120,
    }).json()
    assert document["status"] == "ready", document
    point = make_point(db_session, "应力集中", subject_id=subject.id, status="见过")
    db_session.add(KnowledgePointDocument(knowledge_point_id=point.id,
                                          document_id=document["id"]))
    db_session.commit()

    body = success(client, "search_chunks", {"query": "应力集中"})
    data = body["data"]
    assert set(data) == {"items", "total_returned"}
    assert 1 <= data["total_returned"] <= 4
    item = data["items"][0]
    assert set(item) - {"parent_context"} == {"chunk_id", "text", "locator", "doc_id", "title",
                                             "version", "source_ref"}
    assert (item["doc_id"], item["title"]) == (document["id"], "应力集中讲义")
    assert item["locator"] and "应力集中" in item["text"]
    assert item["source_ref"] == f"chunk:{item['chunk_id']}"
    assert item["version"]
    assert body["source_versions"] == [item["version"]]
    scoped = success(client, "search_chunks", {
        "query": "胡克定律", "subject_id": subject.id,
        "knowledge_point_id": point.id, "document_id": document["id"], "limit": 8,
    })["data"]
    assert scoped["total_returned"] >= 1
    failure(client, "search_chunks", {"query": "应力集中", "limit": 9},
            status="unavailable", code="INVALID_ARGS")


def test_search_chunks_scope_intersection_and_leakage(client, db_session):
    first = make_subject(db_session, "力学")
    second = make_subject(db_session, "热学")
    document = client.post("/api/documents/text", json={
        "title": "力学正文", "subject_id": first.id,
        "text": "应力集中与弹性模量。" * 80,
    }).json()
    answer_document = client.post("/api/documents/text", json={
        "title": "答案与解析", "subject_id": first.id,
        "text": "应力集中答案：应力集中系数为 3。" * 40,
    }).json()
    point = make_point(db_session, "应力集中", subject_id=first.id)
    db_session.add(KnowledgePointDocument(knowledge_point_id=point.id,
                                          document_id=document["id"]))
    bare = make_point(db_session, "无资料点", subject_id=first.id)
    db_session.commit()

    # 交集为空必须 empty：绝不退到全库。
    empty = success(client, "search_chunks",
                    {"query": "应力集中", "knowledge_point_id": bare.id})
    assert empty["status"] == "empty" and empty["data"]["total_returned"] == 0
    empty = success(client, "search_chunks", {
        "query": "应力集中", "subject_id": second.id, "document_id": document["id"]})
    assert empty["status"] == "empty"
    empty = success(client, "search_chunks", {
        "query": "应力集中", "subject_id": second.id, "knowledge_point_id": point.id})
    assert empty["status"] == "empty"
    # P0 防剧透：答案类资料不出现在引用里。
    items = success(client, "search_chunks", {"query": "应力集中"})["data"]["items"]
    doc_ids = {item["doc_id"] for item in items}
    assert document["id"] in doc_ids
    assert answer_document["id"] not in doc_ids
    foreign = make_point(db_session, "别人的点", user_id="other")
    failure(client, "search_chunks",
            {"query": "应力", "knowledge_point_id": foreign.id},
            status="forbidden", code="FORBIDDEN")


def test_search_chunks_truncation_and_version(client, db_session):
    subject = make_subject(db_session, "力学")
    document, _ = make_document(db_session, title="长片段",
                                text="应力" + "很长的正文" * 300, subject_id=subject.id)
    from app.models.curation_models import DocumentVersion
    version = DocumentVersion(user_id="local", document_id=document.id,
                              reason="reindex", content_hash="hash", snapshot={})
    db_session.add(version)
    db_session.commit()
    body = success(client, "search_chunks", {"query": "应力"})
    item = body["data"]["items"][0]
    assert len(item["text"]) == ai_tools.CHUNK_TEXT_CHARS
    assert body["truncated"] is True
    assert item["version"] == version.id
    assert body["source_versions"] == [version.id]


def test_search_points_preserves_patched_projection_limit(client, db_session, monkeypatch):
    point = make_point(db_session, "abcdef")
    monkeypatch.setattr(ai_tools, "POINT_NAME_CHARS", 4)
    body = success(client, "search_knowledge_points", {"query": "abcdef"})
    item, = body["data"]["items"]
    assert (item["id"], item["name"], body["truncated"]) == (point.id, "abc…", True)

def test_get_mastery_contract_and_weak_reasons(client, db_session):
    subject = make_subject(db_session, "数学")
    strong = make_point(db_session, "二项式定理", subject_id=subject.id,
                        status="能独立做")
    make_evidence(db_session, strong, correct=True, independent=True,
                  created_at=now() - timedelta(days=1))
    make_evidence(db_session, strong, correct=True, independent=False)
    data = success(client, "get_mastery", {"point_id": strong.id})["data"]
    assert set(data) == {"point_id", "stage", "calibrated", "evidence_count",
                         "independent_correct_count", "last_activity", "weak_reasons"}
    assert (data["stage"], data["calibrated"], data["evidence_count"],
            data["independent_correct_count"]) == ("能独立做", True, 2, 1)
    assert data["last_activity"].endswith("Z") and data["weak_reasons"] == []

    weak = make_point(db_session, "二项式系数", subject_id=subject.id, status="见过")
    make_mistake(db_session, item_key="a", point_ids=[weak.id], cause="符号运算错误")
    make_mistake(db_session, item_key="b", point_ids=[weak.id], cause="符号运算错误")
    make_mistake(db_session, item_key="c", point_ids=[weak.id], cause="条件漏看")
    make_mistake(db_session, item_key="d", point_ids=[weak.id], cause="概念混淆")
    make_mistake(db_session, item_key="e", point_ids=[weak.id], cause="随手写的")
    reasons = success(client, "get_mastery", {"point_id": weak.id})["data"]["weak_reasons"]
    assert len(reasons) <= 3 and all(code in SAFE_ERRORS for code in reasons)
    assert reasons[0] == "calculation"
    assert set(reasons) <= {"calculation", "concept", "condition", "unknown"}
    no_cause = make_point(db_session, "机械能", status="能跟做")
    assert success(client, "get_mastery",
                   {"point_id": no_cause.id})["data"]["weak_reasons"] == []
    failure(client, "get_mastery", {"point_id": "missing"},
            status="forbidden", code="FORBIDDEN")


def test_get_mistakes_contract(client, db_session):
    subject = make_subject(db_session, "数学")
    point_a = make_point(db_session, "二项式定理", subject_id=subject.id)
    point_b = make_point(db_session, "二项式系数", subject_id=subject.id)
    question_a = make_question(db_session, stem="二项式定理常数项？", answer="SECRET_ANSWER_42")
    question_b = make_question(db_session, stem="二项式系数之和？")
    make_mistake(db_session, item_key="question:a", question=question_a, subject_id=subject.id,
                 point_ids=[point_a.id], cause="符号错误", cycle=2,
                 origin_snapshot={"stem": "二项式定理常数项？",
                                  "answer": "SECRET_STUDENT_ANSWER"})
    make_mistake(db_session, item_key="question:b", question=question_b,
                 subject_id=subject.id, point_ids=[point_b.id], status="corrected")
    make_mistake(db_session, item_key="manual:topic", subject_id=subject.id,
                 point_ids=[point_b.id], cause="条件漏看")
    for _ in range(3):
        make_evidence(db_session, point_a, correct=False, independent=False,
                      source="quiz", question=question_a)

    failure(client, "get_mistakes", {}, status="unavailable", code="INVALID_ARGS")
    failure(client, "get_mistakes", {"point_id": point_a.id, "subject_id": subject.id},
            status="unavailable", code="INVALID_ARGS")
    body = success(client, "get_mistakes", {"point_id": point_a.id})
    data = body["data"]
    assert set(data) == {"count_window", "items"} and data["count_window"] == "lifetime"
    assert len(data["items"]) == 1
    item = data["items"][0]
    assert set(item) == {"mistake_id", "question_id", "prompt", "point_ids",
                         "wrong_count", "error_cause", "last_at", "state",
                         "source_ref"}
    assert item["prompt"] == {"question": "二项式定理常数项？"}
    assert item["point_ids"] == [point_a.id] and item["state"] == "pending"
    assert item["error_cause"] == "calculation"
    assert item["wrong_count"] == 3  # 3 次原始错答 attempt 计数，大于 cycle=2
    assert item["source_ref"] == f"mistake:{item['mistake_id']}"
    assert item["last_at"].endswith("Z")
    by_subject = success(client, "get_mistakes", {"subject_id": subject.id})["data"]
    assert len(by_subject["items"]) == 3
    one = success(client, "get_mistakes", {"subject_id": subject.id, "limit": 1})["data"]
    assert len(one["items"]) == 1
    topic = next(row for row in by_subject["items"]
                 if row["mistake_id"] != item["mistake_id"]
                 and "topic_summary" in row["prompt"])
    assert topic["prompt"]["topic_summary"]
    empty = success(client, "get_mistakes",
                    {"point_id": make_point(db_session, "无错题").id})
    assert empty["status"] == "empty" and empty["data"]["items"] == []
    failure(client, "get_mistakes", {"point_id": "missing"},
            status="forbidden", code="FORBIDDEN")


def test_get_mistakes_never_leaks_answers_or_free_text(client, db_session):
    subject = make_subject(db_session, "数学")
    point = make_point(db_session, "二项式定理", subject_id=subject.id)
    question = make_question(db_session, stem="安全题干", answer="ANSWER_SENTINEL_99")
    make_mistake(db_session, item_key="question:leak", question=question,
                 subject_id=subject.id, point_ids=[point.id], cause="符号错误",
                 origin_snapshot={"stem": "安全题干",
                                  "answer": "STUDENT_SENTINEL_77",
                                  "reference_answer": "REF_SENTINEL_88",
                                  "explanation": "EXPLAIN_SENTINEL_66"})
    payload = json.dumps(success(client, "get_mistakes", {"point_id": point.id}),
                         ensure_ascii=False)
    for sentinel in ("ANSWER_SENTINEL_99", "STUDENT_SENTINEL_77",
                     "REF_SENTINEL_88", "EXPLAIN_SENTINEL_66", "符号错误"):
        assert sentinel not in payload


def test_get_review_due_contract(client, db_session):
    subject = make_subject(db_session, "数学")
    for days in (6, 5, 4):
        make_due(db_session, subject, offset_days=days)
    db_session.add(LearningEvent(user_id="local", subject_id=subject.id, kind="check",
                                 detail={"question": "延迟复测",
                                         "due_at": (now() - timedelta(days=3)).isoformat()}))
    redo_question = make_question(db_session, stem="复做题")
    make_mistake(db_session, item_key="question:redo", question=redo_question,
                 subject_id=subject.id, status="corrected",
                 redo_at=now() - timedelta(days=2))
    make_mistake(db_session, item_key="manual:redo", subject_id=subject.id,
                 status="corrected", redo_at=now() - timedelta(days=1))
    db_session.commit()

    body = success(client, "get_review_due", {})
    data = body["data"]
    assert set(data) == {"total", "by_kind", "oldest_due_at", "items", "has_more"}
    assert data["total"] == 6 and sum(data["by_kind"].values()) == 6
    assert data["by_kind"]["srs"] == 3 and data["by_kind"]["retention"] == 1
    assert data["by_kind"]["mistake_redo"] == 2
    assert len(data["items"]) == 5 and data["has_more"] is True
    assert body["truncated"] is True
    item = data["items"][0]
    assert set(item) == {"id", "kind", "subject_id", "knowledge_point_id",
                         "due_at", "reason"}
    assert item["due_at"].endswith("Z") and data["oldest_due_at"] == item["due_at"]
    assert len(item["reason"]) <= 120
    full = success(client, "get_review_due", {"limit": 10})["data"]
    assert len(full["items"]) == 6 and full["has_more"] is False
    failure(client, "get_review_due", {"limit": 11},
            status="unavailable", code="INVALID_ARGS")
    assert success(client, "get_review_due",
                   {"subject_id": subject.id})["data"]["total"] == 6
    other = make_subject(db_session, "空学科")
    assert success(client, "get_review_due",
                   {"subject_id": other.id})["status"] == "empty"
    failure(client, "get_review_due", {"subject_id": "missing"},
            status="forbidden", code="FORBIDDEN")


# ---- 参数、超时、预算、错误与体积 ----

@pytest.mark.parametrize("name,arguments", [
    ("search_knowledge_points", {}),
    ("search_knowledge_points", {"query": "   "}),
    ("search_knowledge_points", {"query": "矩阵", "unexpected": 1}),
    ("search_knowledge_points", {"query": "矩阵", "limit": 6}),
    ("search_knowledge_points", {"query": "矩阵", "limit": 0}),
    ("search_knowledge_points", {"query": "矩阵", "subject_id": ""}),
    ("search_chunks", {"query": ""}),
    ("search_chunks", {"query": "矩阵", "limit": 9}),
    ("search_chunks", {"query": "矩阵", "user_id": "other"}),
    ("get_mastery", {}),
    ("get_mastery", {"point_id": ""}),
    ("get_mastery", {"point_id": "x" * 65}),
    ("get_mastery", {"point_id": 123}),
    ("get_mistakes", {}),
    ("get_mistakes", {"point_id": "p", "subject_id": "s"}),
    ("get_mistakes", {"point_id": "p", "limit": 11}),
    ("get_mistakes", {"point_id": "p", "limit": "abc"}),
    ("get_review_due", {"limit": 0}),
    ("get_review_due", {"subject_id": 123}),
])
def test_invalid_arguments_are_structured(client, name, arguments):
    failure(client, name, arguments, status="unavailable", code="INVALID_ARGS")


def test_timeout_is_structured_not_500(client, monkeypatch):
    def slow(_db, _user_id, _args):
        time.sleep(0.5)
        return ai_tools.ToolOutput({})

    monkeypatch.setitem(ai_tools.TOOLS, "get_mastery",
                        ai_tools.Tool("get_mastery", "slow",
                                      ai_tools.GetMasteryArgs, slow))
    result = ai_tools.call("get_mastery", {"point_id": "missing"},
                           user_id="local", timeout=0.05)
    assert result["status"] == "unavailable"
    assert result["reason_code"] == "TIMEOUT"
    assert result["retryable"] is True
    assert result["data"] is None


def test_budget_session_and_turn_limits(client, db_session):
    budget = ToolBudget(session_limit=2)
    for _ in range(2):
        body = ai_tools.call("get_review_due", {}, user_id="local", budget=budget)
        assert body["status"] == "empty"
    exceeded = ai_tools.call("get_review_due", {}, user_id="local", budget=budget)
    assert exceeded["status"] == "budget_exceeded"
    assert exceeded["reason_code"] == "BUDGET_EXCEEDED"

    turn_budget = ToolBudget(session_limit=8, turn_limit=1)
    assert ai_tools.call("get_review_due", {}, user_id="local",
                         budget=turn_budget)["status"] == "empty"
    assert ai_tools.call("get_review_due", {}, user_id="local",
                         budget=turn_budget)["status"] == "budget_exceeded"
    turn_budget.new_turn()
    assert ai_tools.call("get_review_due", {}, user_id="local",
                         budget=turn_budget)["status"] == "empty"


def test_budget_survives_debug_endpoint_session(client):
    ai_tools.reset_budgets()
    statuses = [call(client, "get_review_due", {},
                     budget_session_id="debug-budget")["status"] for _ in range(9)]
    assert statuses[:8] == ["empty"] * 8
    assert statuses[8] == "budget_exceeded"
    ai_tools.reset_budgets()


def test_internal_error_is_unavailable(client, monkeypatch):
    def broken(_db, _user_id, _args):
        raise RuntimeError("模拟工具内部异常")

    monkeypatch.setitem(ai_tools.TOOLS, "get_mastery",
                        ai_tools.Tool("get_mastery", "broken",
                                      ai_tools.GetMasteryArgs, broken))
    result = ai_tools.call("get_mastery", {"point_id": "missing"}, user_id="local")
    assert result["status"] == "unavailable"
    assert result["reason_code"] == "INTERNAL"


def test_output_size_is_capped_and_marked(client, monkeypatch):
    def flood(_db, _user_id, _args):
        return ai_tools.ToolOutput([{"text": "y" * 400} for _ in range(40)])

    monkeypatch.setitem(ai_tools.TOOLS, "get_mastery",
                        ai_tools.Tool("get_mastery", "flood",
                                      ai_tools.GetMasteryArgs, flood))
    body = success(client, "get_mastery", {"point_id": "missing"})
    assert len(body["data"]) < 40 and body["truncated"] is True
    assert ai_tools.encode_size(body) <= ai_tools.MAX_OUTPUT_BYTES

    def oversized(_db, _user_id, _args):
        return ai_tools.ToolOutput({"text": "y" * (ai_tools.MAX_OUTPUT_BYTES * 3)})

    monkeypatch.setitem(ai_tools.TOOLS, "get_mastery",
                        ai_tools.Tool("get_mastery", "huge",
                                      ai_tools.GetMasteryArgs, oversized))
    rejected = ai_tools.call("get_mastery", {"point_id": "missing"}, user_id="local")
    assert rejected["status"] == "unavailable"
    assert rejected["reason_code"] == "OUTPUT_TOO_LARGE"


def test_p0_tool_calls_do_not_write_business_tables(client, db_session):
    subject = make_subject(db_session, "数学")
    point = make_point(db_session, "二项式定理", subject_id=subject.id, status="见过")
    make_evidence(db_session, point)
    make_mistake(db_session, item_key="question:p0", subject_id=subject.id,
                 point_ids=[point.id], cause="符号错误")
    make_due(db_session, subject, offset_days=2)
    models = (KnowledgePoint, KnowledgeEvidence, MistakeState, ReviewItem, LearningEvent)
    before = {model.__name__: db_session.scalar(
        select(func.count()).select_from(model)) for model in models}
    assert success(client, "search_knowledge_points",
                   {"query": "二项式"})["status"] == "ok"
    assert success(client, "search_chunks",
                   {"query": "二项式"})["status"] in {"ok", "empty"}
    assert success(client, "get_mastery", {"point_id": point.id})["status"] == "ok"
    assert success(client, "get_mistakes", {"point_id": point.id})["status"] == "ok"
    assert success(client, "get_review_due", {})["status"] == "ok"
    after = {model.__name__: db_session.scalar(
        select(func.count()).select_from(model)) for model in models}
    assert after == before


def test_audit_log_has_contract_fields(client, db_session, caplog):
    point = make_point(db_session, "审计点")
    with caplog.at_level(logging.INFO, logger="app.services.agent.ai_tools"):
        success(client, "get_mastery", {"point_id": point.id})
    messages = [record.getMessage() for record in caplog.records
                if "ai_tool_call" in record.getMessage()]
    assert messages
    payload = json.loads(messages[-1].split(" ", 1)[1])
    assert payload["tool"] == "get_mastery" and payload["user_id"] == "local"
    assert payload["status"] == "ok" and payload["truncated"] is False
    assert len(payload["args_hash"]) == 16
    assert payload["result_size"] > 0 and payload["budget_uses"] >= 1
    assert "reason_code" not in payload
