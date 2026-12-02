"""Q9 白名单/体积/所有权/隔离合同（临时库，禁网络）。"""
import json
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.models import (
    AiNote, Chunk, Course, CourseLesson, Document, KnowledgeEvidence, KnowledgePoint,
    KnowledgePointDocument, KnowledgePointQuestion, LessonPoint, MistakeState,
    Question, Quiz, QuizAttempt, ReviewHistory, ReviewItem, Subject, now,
)
from app.services.agent.assistant_context import Builder, build_context
from app.services.agent.ai_contract import encode_size


@pytest.fixture
def assistant_data(db_session):
    db = db_session
    subject = Subject(id="as-sub", name="微积分")
    db.add(subject)
    db.flush()
    document = Document(id="as-doc", subject_id=subject.id, title="公开定义",
        source_type="text", status="ready", file_path="SECRET_PATH", error="SECRET_ERROR",
        clean_stats={"unknown_glyphs": 0, "internal": "SECRET_STATS"})
    point = KnowledgePoint(id="as-point", subject_id=subject.id, name="极限",
        understanding_status="见过", wrong_count=2, detail="SECRET_INTERNAL")
    course = Course(id="as-course", subject_id=subject.id, title="高数",
                    source_document_ids=[document.id], total_lessons=1)
    quiz = Quiz(id="as-quiz", title="已交测验", document_ids=[document.id])
    db.add_all([document, point, course, quiz])
    db.flush()
    lesson = CourseLesson(id="as-lesson", course_id=course.id, title="极限讲次",
        order_index=1, objectives=["掌握定义"], content_md="SECRET_CHECKPOINT_EXPECT")
    question = Question(id="as-question", quiz_id=quiz.id, ordinal=1, type="single_choice",
        stem="极限的条件是什么？", options=["条件一", "条件二"], answer="SECRET_REFERENCE_ANSWER",
        explanation="SECRET_EXPLANATION", kp_analysis="SECRET_KP_ANALYSIS", source_document_id=document.id)
    db.add_all([lesson, question])
    db.flush()
    db.add_all([
        Chunk(id="as-chunk", document_id=document.id, ordinal=0, text="极限描述趋近时的函数行为。", locator="第 1 页"),
        LessonPoint(lesson_id=lesson.id, point_id=point.id, order_index=0),
        KnowledgePointDocument(knowledge_point_id=point.id, document_id=document.id),
        KnowledgePointQuestion(knowledge_point_id=point.id, question_id=question.id),
        QuizAttempt(quiz_id=quiz.id, score=0, answers={question.id: "SECRET_QUIZ_JSON"}, results=[]),
        MistakeState(id="as-mistake", item_key="question:" + question.id, question_id=question.id,
            subject_id=subject.id, point_ids=[point.id], cause="条件 SECRET_CAUSE", fix="SECRET_FIX",
            origin_snapshot={"answer": "SECRET_SNAPSHOT"}),
    ])
    note = AiNote(id="as-note", subject_id=subject.id, course_id=course.id, lesson_id=lesson.id,
        chapter_key="lesson:" + lesson.id, title="极限章节笔记", status="draft", citations_json=[],
        scope_json={"point_ids": [point.id], "document_ids": [document.id]}, content_json={
            "summary": "核心定义摘要", "points": ["趋近与函数行为", {"kp_analysis": "SECRET_NESTED"}],
            "why_it_matters": "帮助分析", "how_to_use": "核对条件", "pitfalls": ["注意条件"],
            "example": {"question": "例子", "answer": "SECRET_NOTE_ANSWER"},
            "self_check": [{"q": "自测", "a": "SECRET_SELF_ANSWER"}], "kp_analysis": "SECRET_NOTE_INTERNAL"})
    db.add(note)
    item = ReviewItem(id="as-review", question_id=question.id, document_id=document.id,
                      due_at=now() - timedelta(days=2))
    db.add(item)
    db.flush()
    db.add(ReviewHistory(id="as-history", review_item_id=item.id, answer="学生提交内容",
        correct=False, interval_days=1, due_at=item.due_at, status="learning"))
    for i in range(2):
        db.add(KnowledgeEvidence(knowledge_point_id=point.id, question_id=question.id,
            correct=False, independent=True, source="quiz", dedupe_key=f"q9:{i}",
            created_at=now() - timedelta(minutes=2-i), detail={"kp_analysis": "SECRET_EVIDENCE_JSON"}))
    db.commit()
    return {"db": db, "subject": subject, "document": document, "point": point,
            "course": course, "lesson": lesson, "question": question, "note": note, "item": item}


@pytest.mark.parametrize("surface,anchors,keys", [
    ("home", {}, {"today", "progress", "weak_points", "review_due", "learning_paths"}),
    ("course", {"lesson_id": "as-lesson", "point_id": "as-point"}, {"point", "course", "lesson", "chunks", "mistakes"}),
    ("document", {"doc_id": "as-doc"}, {"document"}),
    ("notes", {"note_id": "as-note"}, {"note", "mistakes", "chapter_sources"}),
    ("review", {"review_item_id": "as-review"}, {"current", "submission", "mastery", "mistakes"}),
])
def test_surface_allowlist(assistant_data, surface, anchors, keys):
    db = assistant_data["db"]
    before = db.scalar(select(func.count()).select_from(KnowledgeEvidence))
    context = build_context(db, "local", surface, anchors)
    assert set(context["facts"]) == keys
    serialized = json.dumps(context, ensure_ascii=False)
    assert "SECRET_" not in serialized
    for forbidden in ("kp_analysis", '"expect"', '"answer"', '"rubric"', '"_teaching"', '"file_path"'):
        assert forbidden not in serialized
    assert context["context_meta"]["bytes"] == encode_size(context) <= 8192
    refs = [s["source"] for s in context["context_meta"]["sources"]]
    assert len(refs) == len(set(refs))
    assert db.scalar(select(func.count()).select_from(KnowledgeEvidence)) == before


def test_budget_priority_and_atomic_sources(db_session):
    builder = Builder(db_session, "local", "home")
    builder.add("priority", {"text": "关键事实"}, "task", "first")
    builder.add("small", {"text": "重复来源"}, "task", "first")
    for i in range(12):
        builder.add("chunks", {"text": "资料" * 500}, "chunk", str(i))
    result = builder.finish()
    assert result["facts"]["priority"][0]["text"] == "关键事实"
    assert result["context_meta"]["truncated"] is True
    assert result["context_meta"]["bytes"] == encode_size(result) <= 8192
    assert len(result["context_meta"]["sources"]) == 1 + len(result["facts"]["chunks"])


@pytest.mark.parametrize("surface,anchors", [
    ("course", {"point_id": "missing"}), ("document", {"doc_id": "missing"}),
    ("notes", {"note_id": "missing"}), ("review", {"review_item_id": "missing"}),
])
def test_missing_owned(db_session, surface, anchors):
    with pytest.raises(HTTPException) as exc:
        build_context(db_session, "local", surface, anchors)
    assert exc.value.status_code == 404


def test_cross_relationship(assistant_data):
    db = assistant_data["db"]
    other = Course(id="other-course", subject_id="as-sub", title="另一门课")
    db.add(other)
    db.commit()
    with pytest.raises(HTTPException) as exc:
        build_context(db, "local", "course", {"course_id": other.id, "lesson_id": "as-lesson"})
    assert exc.value.status_code == 404


def test_empty_course_never_searches_all(assistant_data):
    db = assistant_data["db"]
    assistant_data["course"].source_document_ids = []
    db.commit()
    context = build_context(db, "local", "course", {"course_id": "as-course"})
    assert "chunks" not in context["facts"]


def test_answer_source_filtered(assistant_data):
    db = assistant_data["db"]
    db.get(Chunk, "as-chunk").text = "答案 SECRET_CHUNK_ANSWER"
    db.commit()
    context = build_context(db, "local", "course", {"course_id": "as-course"})
    assert "chunks" not in context["facts"]
    assert "SECRET" not in json.dumps(context)


def test_review_contains_only_submitted_student_text(assistant_data):
    result = build_context(assistant_data["db"], "local", "review", {"review_item_id": "as-review"})
    assert result["facts"]["submission"][0]["student_answer"] == "学生提交内容"


def test_home_ignores_recent_assessment(assistant_data):
    # P1：首页/资料/笔记入口不再被进行中作答拦截；只有课程/复习入口拦近期作答。
    db = assistant_data["db"]
    db.add(Quiz(title="未提交题组"))
    db.commit()
    context = build_context(db, "local", "home", {})
    assert "review_due" in context["facts"]


def test_nested_options_are_not_stringified(assistant_data):
    db = assistant_data["db"]
    assistant_data["question"].options = ["公开选项", {"expect": "SECRET_OPTION"}]
    assistant_data["lesson"].objectives = ["公开目标", {"kp_analysis": "SECRET_OBJECTIVE"}]
    db.commit()
    review = build_context(db, "local", "review", {"review_item_id": "as-review"})
    course = build_context(db, "local", "course", {"lesson_id": "as-lesson"})
    assert review["facts"]["current"][0]["options"] == ["公开选项"]
    assert course["facts"]["lesson"][0]["objectives"] == ["公开目标"]
    assert "SECRET_" not in json.dumps([review, course])


def test_tools_stop_before_executing_over_budget(assistant_data):
    builder = Builder(assistant_data["db"], "local", "course")
    for _ in range(9):
        builder.tool("get_mastery", {"point_id": "as-point"})
    meta = builder.finish()["context_meta"]
    assert meta["tool_calls"] == 5 <= 8
    assert len(meta["used_tools"]) == 5
    assert meta["budget_exceeded"]
