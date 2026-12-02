"""R7 M1：due_service 三类到期事实归一化验收（设计 §6.2 中 M1 相关行）。

覆盖：三类到期边界（== as_of 入队、晚 1 微秒不入队）、用户隔离、空映射保留、
课堂 check 忽略、坏排期诊断不 500、redo 21+ 条不截断、读路径零写入，
以及固定时刻与旧 SRS / retention 集合的 ID 一致比对。
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.models import (
    Chapter, Course, CourseLesson, KnowledgePoint, KnowledgePointQuestion,
    LearningEvent, LectureBlock, LessonPoint, MistakeState, Question, Quiz,
    ReviewItem, Subject,
)
from app.services.review import retention, review_queue
from app.services.review.due_service import due_reviews, scan_due
from app.services.review.srs import review_date

FIXED = datetime(2026, 11, 14, 8, 0)  # 无时区 = UTC，与生产存储口径一致


# ---------------------------------------------------------------------------
# fixtures / helpers
# ---------------------------------------------------------------------------

@pytest.fixture
def world(db_session):
    """local 用户：学科 sub-math + 章节 + 题库 + 课程/课时/块 + 两个知识点。

    注意 FK 开启（PRAGMA foreign_keys=ON）：父行必须先 flush 再添加子行。
    """
    session = db_session
    session.add(Subject(id="sub-math", name="高数", user_id="local"))
    session.flush()
    session.add_all([
        KnowledgePoint(id="kp-1", name="极限", subject_id="sub-math", user_id="local"),
        KnowledgePoint(id="kp-2", name="导数", subject_id="sub-math", user_id="local"),
    ])
    session.flush()
    session.add(Chapter(id="ch-math", subject_id="sub-math", name="微积分", user_id="local"))
    session.add(Quiz(id="quiz-1", title="复习题库", user_id="local"))
    session.flush()
    session.add(Course(id="course-1", user_id="local", subject_id="sub-math", title="高数"))
    session.flush()
    session.add(CourseLesson(id="lesson-1", user_id="local", course_id="course-1",
                             title="第一讲", order_index=0))
    session.flush()
    session.add(LectureBlock(id="block-1", course_id="course-1", lesson_id="lesson-1",
                             title="块一", content_md="讲义内容", questions=[]))
    session.commit()
    return session


def add_review(session, item_id, *, due_at, chapter_id=None, doc_id=None,
               question_id=None, user_id="local", kp_id=None,
               last_review_date=None, reviews_today=0):
    if question_id is None:
        question_id = f"q-{item_id}"
    session.add(Question(id=question_id, quiz_id="quiz-1", ordinal=0,
                         type="short_answer", stem=f"题目 {item_id}", answer="答案",
                         chapter_id=chapter_id, source_document_id=doc_id,
                         user_id=user_id))
    session.flush()
    if kp_id is not None:
        session.add(KnowledgePointQuestion(id=f"kpq-{item_id}",
                                           question_id=question_id,
                                           knowledge_point_id=kp_id))
    session.add(ReviewItem(id=item_id, question_id=question_id, due_at=due_at,
                           user_id=user_id, last_review_date=last_review_date,
                           reviews_today=reviews_today))
    session.flush()


def add_check(session, event_id, *, detail, block_id=None, subject_id=None,
              user_id="local", kind="check", question_id=None, kp_id=None):
    session.add(LearningEvent(id=event_id, user_id=user_id, subject_id=subject_id,
                              kind=kind, block_id=block_id, question_id=question_id,
                              knowledge_point_id=kp_id, detail=detail))
    session.flush()


def add_redo(session, state_id, *, redo_at, status="corrected", cycle=1,
             user_id="local", subject_id=None, point_ids=None, question_id=None,
             block_id=None):
    session.add(MistakeState(id=state_id, user_id=user_id, item_key=f"item-{state_id}",
                             status=status, cycle=cycle, subject_id=subject_id,
                             point_ids=point_ids or [], question_id=question_id,
                             block_id=block_id,
                             corrected_at=redo_at - timedelta(days=1),
                             redo_at=redo_at))
    session.flush()


# ---------------------------------------------------------------------------
# 三类到期边界：due_at == as_of 入队、晚 1 微秒不入队
# ---------------------------------------------------------------------------

def test_srs_due_boundary(world):
    add_review(world, "r-on", due_at=FIXED, chapter_id="ch-math")
    add_review(world, "r-off", due_at=FIXED + timedelta(microseconds=1),
               chapter_id="ch-math")
    world.commit()
    items = due_reviews(world, "local", kinds={"srs"}, as_of=FIXED)
    assert [item.id for item in items] == ["srs:r-on"]
    assert items[0].due_at == "2026-11-14T08:00:00Z"
    assert items[0].priority == 0
    assert items[0].kind == "srs" and items[0].reason == "间隔复习已到期"
    # as_of 带时区时同样归一化为 UTC 后判定。
    aware = due_reviews(world, "local", kinds={"srs"},
                        as_of=FIXED.replace(tzinfo=timezone.utc))
    assert [item.id for item in aware] == ["srs:r-on"]


def test_retention_due_boundary_and_offset_parse(world):
    add_check(world, "e-on", detail={"question": "现在复测？", "block_id": "block-1",
                                     "due_at": "2026-11-14T08:00:00Z"},
              block_id="block-1", subject_id="sub-math")
    add_check(world, "e-off", detail={"question": "晚一微秒？", "block_id": "block-1",
                                      "due_at": "2026-11-14T08:00:00.000001Z"},
              block_id="block-1", subject_id="sub-math")
    add_check(world, "e-offset", detail={"question": "带时区？", "block_id": "block-1",
                                         "due_at": "2026-11-14T18:00:00+08:00"},
              block_id="block-1", subject_id="sub-math")
    world.commit()
    items = due_reviews(world, "local", kinds={"retention"}, as_of=FIXED)
    assert {item.id for item in items} == {"retention:e-on"}
    assert items[0].subject_id == "sub-math"
    assert items[0].due_at == "2026-11-14T08:00:00Z"
    # 东八区 18:00 == UTC 10:00，晚于 FIXED 两小时才到期；此时 e-off 也已到期。
    later = due_reviews(world, "local", kinds={"retention"},
                        as_of=datetime(2026, 11, 14, 10, 30))
    assert {item.id for item in later} == {"retention:e-on", "retention:e-off",
                                           "retention:e-offset"}
    offset = {item.id: item for item in later}["retention:e-offset"]
    assert offset.due_at == "2026-11-14T10:00:00Z"


def test_redo_due_boundary(world):
    add_redo(world, "m-on", redo_at=FIXED)
    add_redo(world, "m-off", redo_at=FIXED + timedelta(microseconds=1))
    world.commit()
    items = due_reviews(world, "local", kinds={"mistake_redo"}, as_of=FIXED)
    assert [item.id for item in items] == ["redo:m-on:1"]
    assert items[0].reason == "订正后等待期已结束"


# ---------------------------------------------------------------------------
# kinds / subject 参数语义
# ---------------------------------------------------------------------------

def test_kinds_validation_empty_and_all(world):
    with pytest.raises(HTTPException) as exc:
        due_reviews(world, "local", kinds={"srs", "nope"})
    assert exc.value.status_code == 422
    assert exc.value.detail["code"] == "INVALID_DUE_KIND"
    assert due_reviews(world, "local", kinds=set(), as_of=FIXED) == []
    add_review(world, "r-1", due_at=FIXED, chapter_id="ch-math")
    add_check(world, "e-1", detail={"question": "全选？", "block_id": "block-1",
                                    "due_at": "2026-11-14T08:00:00Z"},
              block_id="block-1", subject_id="sub-math")
    add_redo(world, "m-1", redo_at=FIXED)
    world.commit()
    assert {item.kind for item in due_reviews(world, "local", as_of=FIXED)} == {
        "srs", "retention", "mistake_redo"}


def test_subject_scope_and_404(world):
    add_review(world, "r-math", due_at=FIXED, chapter_id="ch-math")
    add_check(world, "e-math", detail={"question": "数学？", "block_id": "block-1",
                                       "due_at": "2026-11-14T08:00:00Z"},
              block_id="block-1", subject_id="sub-math")
    add_redo(world, "m-math", redo_at=FIXED, subject_id="sub-math")
    world.add(Subject(id="sub-other-owner", name="他人学科", user_id="other"))
    world.commit()
    expected = {"srs:r-math", "retention:e-math", "redo:m-math:1"}
    assert {item.id for item in due_reviews(world, "local", subject_id="sub-math",
                                            as_of=FIXED)} == expected
    with pytest.raises(HTTPException) as exc:
        due_reviews(world, "local", subject_id="missing", as_of=FIXED)
    assert exc.value.status_code == 404
    with pytest.raises(HTTPException) as exc:
        due_reviews(world, "local", subject_id="sub-other-owner", as_of=FIXED)
    assert exc.value.status_code == 404


def test_user_isolation_and_injected_context(world):
    world.add(Subject(id="sub-other", name="别的", user_id="other"))
    world.flush()
    world.add(Chapter(id="ch-other", subject_id="sub-other", name="他章", user_id="other"))
    world.flush()
    add_review(world, "r-local", due_at=FIXED, chapter_id="ch-math")
    add_review(world, "r-other", due_at=FIXED, chapter_id="ch-other", user_id="other",
               question_id="q-other", kp_id=None)
    add_check(world, "e-other", detail={"question": "别人的？", "block_id": "block-1",
                                        "due_at": "2026-11-14T08:00:00Z"},
              block_id="block-1", subject_id="sub-math", user_id="other")
    world.commit()
    assert [item.id for item in due_reviews(world, "local", as_of=FIXED)] == ["srs:r-local"]
    # 同刻按 kind_rank：srs=0 先于 retention=1。
    assert [item.id for item in due_reviews(world, "other", as_of=FIXED)] == [
        "srs:r-other", "retention:e-other"]
    # 服务端注入的 UserContext：带 user_id 属性的对象与字符串等价。
    context = SimpleNamespace(user_id="other")
    assert [item.id for item in due_reviews(world, context, as_of=FIXED)] == [
        "srs:r-other", "retention:e-other"]


def test_unmapped_srs_points_preserved(world):
    # §2.4 历史风险：缺映射不丢事实；不猜点，knowledge_point_id=None。
    for index in range(4):
        add_review(world, f"r-nomap-{index}", due_at=FIXED, chapter_id="ch-math")
    add_review(world, "r-mapped", due_at=FIXED, chapter_id="ch-math", kp_id="kp-1")
    world.commit()
    items = due_reviews(world, "local", kinds={"srs"}, as_of=FIXED)
    assert len(items) == 5
    by_id = {item.id: item for item in items}
    for index in range(4):
        assert by_id[f"srs:r-nomap-{index}"].knowledge_point_id is None
    assert by_id["srs:r-mapped"].knowledge_point_id == "kp-1"


# ---------------------------------------------------------------------------
# retention：课堂 check 忽略、坏排期诊断、来源诊断、知识点解析优先级
# ---------------------------------------------------------------------------

def test_classroom_checks_ignored_bad_schedule_diagnosed(world):
    for index in range(43):
        add_check(world, f"room-{index}",
                  detail={"checkpoint_id": f"cp-{index}", "answer": "答",
                          "result": {"correct": True}},
                  block_id="block-1", subject_id="sub-math")
    add_check(world, "room-answer-only", detail={"answer": "只有答案"},
              block_id="block-1", subject_id="sub-math")
    add_check(world, "e-due", detail={"question": "待复测", "block_id": "block-1",
                                      "due_at": "2026-11-14T08:00:00Z"},
              block_id="block-1", subject_id="sub-math")
    add_check(world, "e-answered", detail={"question": "已答", "block_id": "block-1",
                                           "due_at": "2026-11-14T08:00:00Z"},
              block_id="block-1", subject_id="sub-math")
    add_check(world, "e-answer", kind="retention",
              detail={"check_event_id": "e-answered", "question": "已答", "answer": "答"},
              block_id="block-1", subject_id="sub-math")
    add_check(world, "e-bad", detail={"question": "坏排期", "block_id": "block-1",
                                      "due_at": "bad"},
              block_id="block-1", subject_id="sub-math")
    add_check(world, "e-no-question", detail={"block_id": "block-1",
                                              "due_at": "2026-11-14T08:00:00Z"},
              block_id="block-1", subject_id="sub-math")
    add_check(world, "e-future", detail={"question": "未来", "block_id": "block-1",
                                         "due_at": "2026-11-15T08:00:00Z"},
              block_id="block-1", subject_id="sub-math")
    world.commit()
    result = scan_due(world, "local", as_of=FIXED)
    retention_items = [item for item in result.items if item.kind == "retention"]
    assert [item.id for item in retention_items] == ["retention:e-due"]
    issues = [issue for issue in result.issues if issue["kind"] == "retention"]
    assert {issue["source_id"] for issue in issues} == {"e-bad", "e-no-question"}
    assert all(issue["reason_code"] == "invalid_schedule" for issue in issues)
    assert all(issue["subject_id"] == "sub-math" for issue in issues)
    # 诊断不回显答案，也不伪造 due_at。
    assert all("answer" not in issue and "due_at" not in issue for issue in issues)


def test_retention_missing_block_kept_with_issue(world):
    # 真实形状：块删除后列被 ON DELETE SET NULL 置空，detail 仍留旧 block_id。
    add_check(world, "e-lost", detail={"question": "缺块", "block_id": "gone",
                                       "due_at": "2026-11-14T08:00:00Z"},
              block_id=None, subject_id="sub-math")
    world.commit()
    result = scan_due(world, "local", kinds={"retention"}, as_of=FIXED)
    assert [item.id for item in result.items] == ["retention:e-lost"]
    assert result.items[0].knowledge_point_id is None
    assert result.items[0].subject_id == "sub-math"
    assert {"kind": "retention", "source_id": "e-lost",
            "reason_code": "source_missing", "subject_id": "sub-math"} in result.issues


def test_retention_cross_user_block_source_mismatch(world):
    world.add(Subject(id="sub-x", name="他科", user_id="other"))
    world.flush()
    world.add(Course(id="course-x", user_id="other", subject_id="sub-x", title="他的课"))
    world.flush()
    world.add(CourseLesson(id="lesson-x", user_id="other", course_id="course-x",
                           title="他讲", order_index=0))
    world.flush()
    world.add(LectureBlock(id="block-x", course_id="course-x", lesson_id="lesson-x",
                           title="他的块"))
    world.flush()
    add_check(world, "e-alien", detail={"question": "越权块", "block_id": "block-x",
                                        "due_at": "2026-11-14T08:00:00Z"},
              block_id="block-x", subject_id="sub-math")
    world.commit()
    result = scan_due(world, "local", kinds={"retention"}, as_of=FIXED)
    assert [item.id for item in result.items] == ["retention:e-alien"]
    assert result.items[0].knowledge_point_id is None
    assert {"kind": "retention", "source_id": "e-alien",
            "reason_code": "source_mismatch",
            "subject_id": "sub-math"} in result.issues


def test_retention_point_resolution_priority(world):
    for lesson_id, block_id in (("lesson-a", "block-a"), ("lesson-b", "block-b")):
        world.add(CourseLesson(id=lesson_id, user_id="local", course_id="course-1",
                               title=lesson_id, order_index=1))
        world.flush()
        world.add(LectureBlock(id=block_id, course_id="course-1", lesson_id=lesson_id,
                               title=block_id, questions=[]))
        world.flush()
    world.add(LessonPoint(id="lp-a", lesson_id="lesson-a", point_id="kp-2"))
    world.add(LessonPoint(id="lp-b1", lesson_id="lesson-b", point_id="kp-1"))
    world.add(LessonPoint(id="lp-b2", lesson_id="lesson-b", point_id="kp-2"))
    world.flush()
    block_a = world.get(LectureBlock, "block-a")
    block_a.questions = [{"id": "bq-1", "knowledge_point_id": "kp-1"},
                         {"id": "bq-2", "knowledge_point_id": None}]
    schedule = {"due_at": "2026-11-14T08:00:00Z", "block_id": "block-a"}
    add_check(world, "e-unique", detail={**schedule, "question": "唯一课时点？"},
              block_id="block-a", subject_id="sub-math")
    add_check(world, "e-ambiguous", detail={"question": "歧义？", "block_id": "block-b",
                                            "due_at": "2026-11-14T08:00:00Z"},
              block_id="block-b", subject_id="sub-math")
    add_check(world, "e-top", detail={**schedule, "question": "顶层？"},
              block_id="block-a", subject_id="sub-math", kp_id="kp-1")
    add_check(world, "e-detail", detail={**schedule, "question": "detail？",
                                         "knowledge_point_id": "kp-2"},
              block_id="block-a", subject_id="sub-math")
    add_check(world, "e-bq", detail={**schedule, "question": "块题？"},
              block_id="block-a", subject_id="sub-math", question_id="bq-1")
    add_check(world, "e-bq-empty", detail={**schedule, "question": "块题无点？"},
              block_id="block-a", subject_id="sub-math", question_id="bq-2")
    world.commit()
    by_id = {item.id: item for item in
             due_reviews(world, "local", kinds={"retention"}, as_of=FIXED)}
    assert by_id["retention:e-top"].knowledge_point_id == "kp-1"
    assert by_id["retention:e-detail"].knowledge_point_id == "kp-2"
    assert by_id["retention:e-bq"].knowledge_point_id == "kp-1"
    assert by_id["retention:e-bq-empty"].knowledge_point_id == "kp-2"
    assert by_id["retention:e-unique"].knowledge_point_id == "kp-2"
    assert by_id["retention:e-ambiguous"].knowledge_point_id is None


# ---------------------------------------------------------------------------
# redo：21+ 条不截断、cycle 保留、只读零写入
# ---------------------------------------------------------------------------

def test_redo_21_no_truncation_and_cycles(world):
    for index in range(21):
        add_redo(world, f"m-{index:02d}", redo_at=FIXED - timedelta(hours=index))
    add_redo(world, "m-pending", redo_at=FIXED, status="pending")
    add_redo(world, "m-passed", redo_at=FIXED, status="redo_passed")
    add_redo(world, "m-cycle2", redo_at=FIXED, cycle=2)
    world.commit()
    items = due_reviews(world, "local", kinds={"mistake_redo"}, as_of=FIXED)
    identifiers = [item.id for item in items]
    assert len(identifiers) == 22  # 旧 redo_due 默认 20 条的截断不复存在
    assert len(set(identifiers)) == 22
    for index in range(21):
        assert f"redo:m-{index:02d}:1" in identifiers
    assert "redo:m-cycle2:2" in identifiers
    assert "redo:m-pending:1" not in identifiers
    assert "redo:m-passed:1" not in identifiers
    assert identifiers[0] == "redo:m-20:1"  # 逾期最久者排最前
    assert all(item.reason == "订正后等待期已结束" for item in items)
    assert all(item.due_at and item.priority >= 0 for item in items)


def test_readonly_scan_changes_no_rows(world):
    add_review(world, "r-1", due_at=FIXED, chapter_id="ch-math", kp_id="kp-1")
    add_check(world, "e-1", detail={"question": "只读？", "block_id": "block-1",
                                    "due_at": "2026-11-14T08:00:00Z"},
              block_id="block-1", subject_id="sub-math")
    add_redo(world, "m-1", redo_at=FIXED)
    world.commit()
    tables = {
        "review_items": ReviewItem, "questions": Question,
        "learning_events": LearningEvent, "mistake_states": MistakeState,
        "subjects": Subject, "knowledge_points": KnowledgePoint,
        "lecture_blocks": LectureBlock, "courses": Course,
        "kp_questions": KnowledgePointQuestion,
    }

    def counts():
        return {name: world.scalar(select(func.count()).select_from(model)) or 0
                for name, model in tables.items()}

    before = counts()
    for _ in range(3):
        scan_due(world, "local", as_of=FIXED)
        due_reviews(world, "local", as_of=FIXED)
    assert counts() == before
    assert before == {"review_items": 1, "questions": 1, "learning_events": 1,
                      "mistake_states": 1, "subjects": 1, "knowledge_points": 2,
                      "lecture_blocks": 1, "courses": 1, "kp_questions": 1}


# ---------------------------------------------------------------------------
# 固定时刻对比旧 SRS / retention 集合
# ---------------------------------------------------------------------------

def test_srs_set_matches_legacy_queue(world):
    world.add(Subject(id="sub-net", name="网络", user_id="local"))
    world.flush()
    world.add(Chapter(id="ch-net", subject_id="sub-net", name="网章", user_id="local"))
    world.flush()
    add_review(world, "r-a", due_at=FIXED - timedelta(days=2), chapter_id="ch-math")
    add_review(world, "r-b", due_at=FIXED - timedelta(hours=1), chapter_id="ch-net")
    add_review(world, "r-orphan", due_at=FIXED)  # 无学科归类项也保留
    add_review(world, "r-future", due_at=FIXED + timedelta(days=1), chapter_id="ch-math")
    add_review(world, "r-done", due_at=FIXED, chapter_id="ch-math",
               last_review_date=review_date(FIXED), reviews_today=2)
    world.commit()
    legacy = {row[0].id for row in review_queue.due_queue(
        world, ignore_quota=True, timestamp=FIXED)}
    merged = {item.id.split(":", 1)[1] for item in
              due_reviews(world, "local", kinds={"srs"}, as_of=FIXED)}
    assert legacy == merged == {"r-a", "r-b", "r-orphan"}


def test_retention_set_matches_legacy_due(world, monkeypatch):
    monkeypatch.setattr(retention, "now", lambda: FIXED)
    add_check(world, "e-a", detail={"question": "A？", "block_id": "block-1",
                                    "due_at": "2026-11-14T08:00:00Z"},
              block_id="block-1", subject_id="sub-math")
    add_check(world, "e-b", detail={"question": "B？", "block_id": "block-1",
                                    "due_at": "2026-11-13T08:00:00+08:00"},
              block_id="block-1", subject_id="sub-math")
    add_check(world, "e-answered", detail={"question": "C？", "block_id": "block-1",
                                           "due_at": "2026-11-14T08:00:00Z"},
              block_id="block-1", subject_id="sub-math")
    add_check(world, "e-answer", kind="retention",
              detail={"check_event_id": "e-answered", "question": "C？", "answer": "答"},
              block_id="block-1", subject_id="sub-math")
    add_check(world, "e-future", detail={"question": "D？", "block_id": "block-1",
                                         "due_at": "2026-11-15T08:00:00Z"},
              block_id="block-1", subject_id="sub-math")
    for index in range(5):
        add_check(world, f"e-room-{index}",
                  detail={"checkpoint_id": f"cp-{index}", "answer": "答", "result": {}},
                  block_id="block-1", subject_id="sub-math")
    world.commit()
    legacy = {item["event_id"] for item in retention.due_retention(world)}
    merged = {item.id.split(":", 1)[1] for item in
              due_reviews(world, "local", kinds={"retention"}, as_of=FIXED)}
    assert legacy == merged == {"e-a", "e-b"}


# ---------------------------------------------------------------------------
# priority 与全局排序
# ---------------------------------------------------------------------------

def test_priority_days_and_cap(world):
    add_review(world, "r-days", due_at=FIXED - timedelta(days=2, hours=3),
               chapter_id="ch-math")
    add_review(world, "r-cap", due_at=FIXED - timedelta(days=400), chapter_id="ch-math")
    world.commit()
    by_id = {item.id: item for item in
             due_reviews(world, "local", kinds={"srs"}, as_of=FIXED)}
    assert by_id["srs:r-days"].priority == 2
    assert by_id["srs:r-cap"].priority == 365


def test_kind_rank_and_global_sort(world):
    add_review(world, "r-early", due_at=FIXED - timedelta(minutes=1),
               chapter_id="ch-math")
    add_review(world, "r-same", due_at=FIXED, chapter_id="ch-math")
    add_check(world, "e-same", detail={"question": "同刻", "block_id": "block-1",
                                       "due_at": "2026-11-14T08:00:00Z"},
              block_id="block-1", subject_id="sub-math")
    add_redo(world, "m-same", redo_at=FIXED)
    world.commit()
    identifiers = [item.id for item in due_reviews(world, "local", as_of=FIXED)]
    # (due_at ASC, kind_rank ASC, id ASC)：srs=0 < retention=1 < mistake_redo=2。
    assert identifiers == ["srs:r-early", "srs:r-same", "retention:e-same",
                           "redo:m-same:1"]
