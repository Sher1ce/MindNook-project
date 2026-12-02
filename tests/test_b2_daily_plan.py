"""T41 / B2 每日任务理由链：字段合法性、预算硬约束、成对、档位与完成记账。"""
import json
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.models import (
    Course, CourseLesson, DailyTaskCompletion, KnowledgePoint,
    LearningEvent, LectureBlock, MistakeState, Question, Quiz, ReviewItem, Subject,
    UserSettings, now,
)
from app.services.teaching import daily_plan
from app.services.knowledge.knowledge import link_question
from app.services.review.srs import review_date

TODAY = review_date(now())
REASON_CODES = {"budget", "source_missing", "point_unmapped", "prerequisite", "stage", "quota"}


def set_budget(client, minutes):
    response = client.put("/api/profile", json={
        "goal": "期末", "level": "未设置", "preference": "先思路", "daily_minutes": minutes,
    })
    assert response.status_code == 200, response.text


def plan(client, **params):
    response = client.get("/api/learning/plan", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def make_point(db_session, name="极限定义", stage="没接触过", subject=None):
    point = KnowledgePoint(user_id="local", name=name, understanding_status=stage,
                           subject_id=subject.id if subject else None)
    db_session.add(point)
    db_session.commit()
    return point


def make_question(db_session, point=None, document_id=None, *, difficulty="easy",
                  answer="true", qtype="true_false", stem="判断命题", ordinal=1,
                  quiz=None):
    quiz = quiz or Quiz(title="计划测验", document_ids=[])
    db_session.add(quiz)
    db_session.flush()
    question = Question(user_id="local", quiz_id=quiz.id, ordinal=ordinal, type=qtype,
                        stem=stem, answer=answer, difficulty=difficulty,
                        source_document_id=document_id)
    db_session.add(question)
    db_session.flush()
    if point is not None:
        link_question(point, question.id)
    db_session.commit()
    return quiz, question


def make_review(db_session, question, *, due_hours_ago=1):
    item = ReviewItem(user_id="local", question_id=question.id, wrong_count=2,
                      interval_days=0, due_at=now() - timedelta(hours=due_hours_ago))
    db_session.add(item)
    db_session.commit()
    return item


def make_course(db_session, subject, *, lesson_status="not_started",
                blocks=(), title="微积分", lesson_title="极限"):
    course = Course(user_id="local", subject_id=subject.id, title=title,
                    total_lessons=1, status="active")
    db_session.add(course)
    db_session.flush()
    lesson = CourseLesson(user_id="local", course_id=course.id, title=lesson_title,
                          order_index=0, status=lesson_status, estimated_minutes=30)
    db_session.add(lesson)
    db_session.flush()
    created = []
    for index, spec in enumerate(blocks):
        block = LectureBlock(
            course_id=course.id, lesson_id=lesson.id, order_index=index,
            title=spec.get("title", f"讲义 {index}"), content_md=spec.get("content", "正文"),
            questions=spec.get("questions", []), source_doc_ids=spec.get("source_doc_ids", []),
            status=spec.get("status", "ready"),
        )
        db_session.add(block)
        created.append(block)
    db_session.commit()
    return course, lesson, created


def block_question(question_id, point_id, difficulty="easy"):
    return {"id": question_id, "stem": "讲义题", "type": "true_false",
            "answer": "true", "difficulty": difficulty, "knowledge_point_id": point_id}


@pytest.fixture
def subject(db_session):
    row = Subject(user_id="local", name="数学")
    db_session.add(row)
    db_session.commit()
    return row


# ---------------------------------------------------------------------------
# 结构与只读
# ---------------------------------------------------------------------------

def test_empty_plan_shape(client):
    body = plan(client)
    assert body["day"] == TODAY.isoformat()
    assert body["timezone"] == "Asia/Shanghai"
    assert body["minutes_budget"] == 30
    assert body["total_minutes"] == 0
    assert body["completed_minutes"] == 0
    assert body["remaining_minutes"] == 30
    assert body["tasks"] == [] and body["deferred"] == []


def test_plan_preview_does_not_write(client, db_session):
    first = plan(client)
    second = plan(client)
    assert first == second
    assert db_session.scalar(select(func.count()).select_from(DailyTaskCompletion)) == 0
    assert db_session.scalar(select(func.count()).select_from(LearningEvent)) == 0


# ---------------------------------------------------------------------------
# 到期复习优先
# ---------------------------------------------------------------------------

def test_review_task_has_reason_source_point_and_minutes(client, db_session, document, subject):
    point = make_point(db_session, subject=subject, stage="能跟做")
    _, question = make_question(db_session, point, document["id"])
    make_review(db_session, question)
    body = plan(client)
    assert len(body["tasks"]) == 1
    task = body["tasks"][0]
    assert task["kind"] == "review"
    assert 0 < len(task["reason"]) <= 160
    assert task["source"]["doc_id"] == document["id"]
    assert task["source"]["chunk_id"]
    assert task["target_point"] == point.id
    assert task["minutes"] == 3
    assert task["question_refs"][0]["id"]
    assert task["task_token"] and "." in task["task_token"]
    assert task["status"] == "pending"
    assert task["due_at"]
    assert body["total_minutes"] == 3 <= body["minutes_budget"]
    assert sum(item["minutes"] for item in body["tasks"]) == body["total_minutes"]


def test_review_without_point_is_deferred(client, db_session, document):
    _, question = make_question(db_session, None, document["id"])
    make_review(db_session, question)
    body = plan(client)
    assert body["tasks"] == []
    assert body["deferred"][0]["reason_code"] == "point_unmapped"
    assert body["deferred"][0]["required_minutes"] == 3


def test_review_without_source_is_deferred(client, db_session):
    point = make_point(db_session)
    _, question = make_question(db_session, point, None)
    make_review(db_session, question)
    body = plan(client)
    assert body["tasks"] == []
    assert body["deferred"][0]["reason_code"] == "source_missing"


def test_review_quota_overflow_is_deferred_with_reason(client, db_session, document):
    point = make_point(db_session)
    _, question = make_question(db_session, point, document["id"])
    make_review(db_session, question)
    db_session.add(UserSettings(user_id="local", review_daily_quota=0))
    db_session.commit()
    body = plan(client)
    quota = [row for row in body["deferred"] if row["reason_code"] == "quota"]
    assert quota and quota[0]["required_minutes"] == 3
    # 配额用完后不能再排复习；薄弱点补练是独立任务，可出现但不占复习配额。
    assert all(task["kind"] != "review" for task in body["tasks"])


def test_budget_one_minute_cannot_fit_one_review(client, db_session, document):
    set_budget(client, 1)
    point = make_point(db_session)
    _, question = make_question(db_session, point, document["id"])
    make_review(db_session, question)
    body = plan(client)
    assert body["minutes_budget"] == 1
    assert body["tasks"] == []
    assert body["total_minutes"] == 0
    assert body["deferred"][0]["reason_code"] == "budget"
    assert body["deferred"][0]["required_minutes"] == 3


def test_due_review_precedes_new_lesson(client, db_session, document, subject):
    set_budget(client, 9)
    point = make_point(db_session, subject=subject)
    _, question = make_question(db_session, point, document["id"])
    make_review(db_session, question)
    block_point = make_point(db_session, "导数", "能跟做", subject)
    make_course(db_session, subject, blocks=[{
        "questions": [block_question("q1", block_point.id)], "source_doc_ids": [document["id"]],
    }])
    body = plan(client)
    assert [task["kind"] for task in body["tasks"]] == ["review"]
    assert body["deferred"][0]["reason_code"] == "budget"
    assert body["deferred"][0]["required_minutes"] == 9


# ---------------------------------------------------------------------------
# 成对与档位
# ---------------------------------------------------------------------------

def test_watch_practice_pair_is_atomic_and_consistent(client, db_session, document, subject):
    set_budget(client, 20)
    point = make_point(db_session, "极限", "能跟做", subject)
    make_course(db_session, subject, blocks=[{
        "questions": [block_question("q1", point.id), block_question("q2", point.id)],
        "source_doc_ids": [document["id"]],
    }])
    body = plan(client)
    assert [task["kind"] for task in body["tasks"]] == ["watch", "practice"]
    watch, practice = body["tasks"]
    assert watch["pair_id"] == practice["pair_id"] and watch["pair_id"]
    assert watch["target_point"] == practice["target_point"] == point.id
    assert watch["lesson_id"] == practice["lesson_id"]
    assert watch["course_id"] == practice["course_id"]
    assert watch["minutes"] == 5 and practice["minutes"] == 6  # 3 分钟/题 × 2
    assert watch["level"] == practice["level"] == "guided"
    assert practice["question_refs"] and len(practice["question_refs"]) == 2
    for task in body["tasks"]:
        assert task["source"]["doc_id"] == document["id"]
        assert task["source"]["chunk_id"]
        assert 0 < len(task["reason"]) <= 160
        assert task["prerequisite_point_ids"] == []
    assert body["total_minutes"] == 11


def test_pair_is_deferred_together_when_budget_short(client, db_session, document, subject):
    set_budget(client, 8)
    point = make_point(db_session, "极限", "能跟做", subject)
    make_course(db_session, subject, blocks=[{
        "questions": [block_question("q1", point.id)], "source_doc_ids": [document["id"]],
    }])
    body = plan(client)
    assert body["tasks"] == []
    assert body["deferred"][0]["reason_code"] == "budget"
    assert body["deferred"][0]["required_minutes"] == 9


def test_block_practice_only_includes_target_point_questions(
        client, db_session, document, subject):
    set_budget(client, 30)
    first = make_point(db_session, "极限", "能跟做", subject)
    second = make_point(db_session, "导数", "能跟做", subject)
    make_course(db_session, subject, blocks=[{
        "questions": [block_question("q1", first.id), block_question("q2", second.id)],
        "source_doc_ids": [document["id"]],
    }])
    body = plan(client)
    assert [task["kind"] for task in body["tasks"]] == ["watch", "practice"]
    practice = body["tasks"][1]
    assert practice["target_point"] == first.id
    assert [ref["id"] for ref in practice["question_refs"]] == ["q1"]


def test_untouched_point_gets_basic_only(client, db_session, document, subject):
    set_budget(client, 20)
    point = make_point(db_session, "极限", "没见过" if False else "没接触过", subject)
    make_course(db_session, subject, blocks=[{
        "questions": [block_question("q1", point.id, "easy")],
        "source_doc_ids": [document["id"]],
    }])
    body = plan(client)
    assert body["tasks"][0]["level"] == "basic"
    assert body["tasks"][0]["stage"] == "没接触过"
    assert body["tasks"][0]["target_stage"] == "basic"


def test_hard_questions_are_not_offered_to_beginner(client, db_session, document, subject):
    set_budget(client, 20)
    point = make_point(db_session, "极限", "见过", subject)
    make_course(db_session, subject, blocks=[{
        "questions": [block_question("q1", point.id, "hard")],
        "source_doc_ids": [document["id"]],
    }])
    body = plan(client)
    assert body["tasks"] == []
    assert body["deferred"][0]["reason_code"] == "stage"


def test_unmapped_block_is_deferred(client, db_session, document, subject):
    set_budget(client, 20)
    make_course(db_session, subject, blocks=[{
        "questions": [{"id": "q1", "stem": "无点题", "difficulty": "easy", "answer": "true"}],
        "source_doc_ids": [document["id"]],
    }])
    body = plan(client)
    assert body["tasks"] == []
    assert body["deferred"][0]["reason_code"] == "point_unmapped"


def test_block_without_source_is_deferred(client, db_session, subject):
    set_budget(client, 20)
    point = make_point(db_session, "极限", "能跟做", subject)
    make_course(db_session, subject, blocks=[{
        "questions": [block_question("q1", point.id)], "source_doc_ids": [],
    }])
    body = plan(client)
    assert body["tasks"] == []
    assert body["deferred"][0]["reason_code"] == "source_missing"


def test_lesson_points_mapping_resolves_point(client, db_session, document, subject):
    from app.models import LessonPoint
    set_budget(client, 20)
    point = make_point(db_session, "极限", "能独立做", subject)
    _, lesson, blocks = make_course(db_session, subject, blocks=[{
        "questions": [{"id": "q1", "stem": "讲义题", "difficulty": "hard", "answer": "true"}],
        "source_doc_ids": [document["id"]],
    }])
    db_session.add(LessonPoint(lesson_id=lesson.id, point_id=point.id, order_index=0))
    db_session.commit()
    body = plan(client)
    assert [task["kind"] for task in body["tasks"]] == ["watch", "practice"]
    assert body["tasks"][0]["target_point"] == point.id
    assert body["tasks"][0]["level"] == "variant"


# ---------------------------------------------------------------------------
# 复做任务
# ---------------------------------------------------------------------------

def test_corrected_mistake_due_for_redo_becomes_task(client, db_session, document, subject):
    point = make_point(db_session, "极限", "能跟做", subject)
    _, question = make_question(db_session, point, document["id"])
    state = MistakeState(
        user_id="local", item_key=f"question:{question.id}", question_id=question.id,
        subject_id=subject.id, point_ids=[point.id], status="corrected", cycle=1,
        version=2, cause="记错定义", fix="重看定义", origin_snapshot={},
        corrected_at=now() - timedelta(days=2), redo_at=now() - timedelta(days=1),
    )
    db_session.add(state)
    db_session.commit()
    body = plan(client)
    assert [task["kind"] for task in body["tasks"]] == ["redo"]
    task = body["tasks"][0]
    assert task["minutes"] == 4
    assert task["question_refs"][0]["kind"] == "mistake"
    assert task["target_point"] == point.id
    assert "复做" in task["reason"]


def test_review_and_redo_on_same_question_merge_once(client, db_session, document, subject):
    point = make_point(db_session, "极限", "能跟做", subject)
    _, question = make_question(db_session, point, document["id"])
    make_review(db_session, question)
    state = MistakeState(
        user_id="local", item_key=f"question:{question.id}", question_id=question.id,
        subject_id=subject.id, point_ids=[point.id], status="corrected", cycle=1,
        version=2, cause="记错定义", fix="重看定义", origin_snapshot={},
        corrected_at=now() - timedelta(days=2), redo_at=now() - timedelta(days=1),
    )
    db_session.add(state)
    db_session.commit()
    body = plan(client)
    assert len(body["tasks"]) == 1  # 同题只出现一次
    task = body["tasks"][0]
    assert task["kind"] == "review"
    assert {ref["kind"] for ref in task["question_refs"]} == {"review_item", "mistake"}
    assert "复做" in task["reason"]
    assert body["total_minutes"] == 3


def test_weak_point_practice_respects_stage_and_source(client, db_session, document):
    point = make_point(db_session, "极限", "能跟做")
    _, question = make_question(db_session, point, document["id"], difficulty="medium")
    body = plan(client)
    assert [task["kind"] for task in body["tasks"]] == ["practice"]
    task = body["tasks"][0]
    assert task["target_point"] == point.id
    assert task["stage"] == "能跟做" and task["level"] == "guided"
    assert task["source"]["chunk_id"]
    assert task["question_refs"][0]["id"] == question.id
    assert body["total_minutes"] <= body["minutes_budget"]


# ---------------------------------------------------------------------------
# 过滤与隔离
# ---------------------------------------------------------------------------

def test_filter_keeps_whole_day_minutes(client, db_session, document):
    set_budget(client, 6)
    first = Subject(user_id="local", name="数学")
    second = Subject(user_id="local", name="物理")
    db_session.add_all([first, second])
    db_session.commit()
    for name, sub in (("极限", first), ("加速度", second)):
        point = make_point(db_session, name, "能跟做", sub)
        _, question = make_question(db_session, point, document["id"])
        make_review(db_session, question)
    whole = plan(client)
    assert whole["total_minutes"] == 6 and len(whole["tasks"]) == 2
    filtered = plan(client, subject_id=first.id)
    assert len(filtered["tasks"]) == 1
    assert filtered["total_minutes"] == 6
    assert sum(task["minutes"] for task in filtered["tasks"]) <= filtered["total_minutes"]
    assert filtered["minutes_budget"] == 6


def test_other_user_rows_are_invisible(client, db_session, document, subject, monkeypatch):
    point = make_point(db_session, "极限", "能跟做", subject)
    _, question = make_question(db_session, point, document["id"])
    make_review(db_session, question)
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    body = plan(client)
    assert body["tasks"] == []
    assert body["deferred"] == []


def test_suggest_and_plan_share_current_lesson(client, db_session, document, subject):
    point = make_point(db_session, "极限", "能跟做", subject)
    course, lesson, blocks = make_course(db_session, subject, blocks=[{
        "questions": [block_question("q1", point.id)], "source_doc_ids": [document["id"]],
    }])
    suggestion = client.get("/api/learning/suggest")
    assert suggestion.status_code == 200
    suggestion = suggestion.json()["suggestion"]
    body = plan(client)
    watch = next(task for task in body["tasks"] if task["kind"] == "watch")
    assert suggestion["course_id"] == watch["course_id"] == course.id
    assert suggestion["lesson_id"] == watch["lesson_id"] == lesson.id
    assert watch["block_id"] in {block.id for block in blocks}


# ---------------------------------------------------------------------------
# 完成记账
# ---------------------------------------------------------------------------

def _first_task(client, **params):
    body = plan(client, **params)
    assert body["tasks"], body
    return body["tasks"][0], body


def test_complete_task_writes_once_and_updates_plan(client, db_session, document, subject):
    set_budget(client, 20)
    point = make_point(db_session, "极限", "能跟做", subject)
    make_course(db_session, subject, blocks=[{
        "questions": [block_question("q1", point.id)], "source_doc_ids": [document["id"]],
    }])
    watch, body = _first_task(client)
    assert watch["kind"] == "watch"
    response = client.post(f"/api/learning/plan/tasks/{watch['id']}/complete", json={
        "task_token": watch["task_token"], "idempotency_key": "done-1",
    })
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["task_id"] == watch["id"]
    assert result["completed_minutes"] == 5
    assert result["remaining_minutes"] == 15
    again = client.post(f"/api/learning/plan/tasks/{watch['id']}/complete", json={
        "task_token": watch["task_token"], "idempotency_key": "done-2",
    })
    assert again.status_code == 200
    assert again.json()["completed_minutes"] == 5
    assert db_session.scalar(select(func.count()).select_from(DailyTaskCompletion)) == 1

    after = plan(client)
    assert after["completed_minutes"] == 5
    assert after["remaining_minutes"] == 15
    assert after["total_minutes"] == 5 + 4
    statuses = {task["kind"]: task["status"] for task in after["tasks"]}
    assert statuses == {"watch": "completed", "practice": "pending"}
    completed = next(task for task in after["tasks"] if task["kind"] == "watch")
    assert completed["completed_minutes"] == 5
    assert completed["pair_id"] == next(
        task for task in after["tasks"] if task["kind"] == "practice")["pair_id"]


def test_forged_and_cross_day_tokens_are_rejected(client, db_session, document, subject):
    point = make_point(db_session, "极限", "能跟做", subject)
    course, lesson, blocks = make_course(db_session, subject, blocks=[{
        "questions": [block_question("q1", point.id)], "source_doc_ids": [document["id"]],
    }])
    watch = next(task for task in plan(client)["tasks"] if task["kind"] == "watch")
    path = f"/api/learning/plan/tasks/{watch['id']}/complete"
    assert client.post(path, json={"task_token": "forged.token"}).status_code == 422
    tampered = watch["task_token"][:-2] + ("aa" if watch["task_token"][-2:] != "aa" else "bb")
    assert client.post(path, json={"task_token": tampered}).status_code == 422
    snapshot = {key: watch[key] for key in (
        "kind", "pair_id", "reason", "source", "target_point", "minutes")}
    yesterday = daily_plan.sign_task("local", TODAY - timedelta(days=1), watch["id"], 5, snapshot)
    response = client.post(path, json={"task_token": yesterday})
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "INVALID_TOKEN"
    foreign = daily_plan.sign_task("other", TODAY, watch["id"], 5, snapshot)
    assert client.post(path, json={"task_token": foreign}).status_code == 422


def test_completion_over_budget_is_rejected(client, db_session, document):
    set_budget(client, 6)
    subject = Subject(user_id="local", name="数学")
    db_session.add(subject)
    db_session.commit()
    for name in ("极限", "导数"):
        point = make_point(db_session, name, "能跟做", subject)
        _, question = make_question(db_session, point, document["id"])
        make_review(db_session, question)
    body = plan(client)
    assert len(body["tasks"]) == 2
    first, second = body["tasks"]
    ok = client.post(f"/api/learning/plan/tasks/{first['id']}/complete",
                     json={"task_token": first["task_token"]})
    assert ok.status_code == 200 and ok.json()["remaining_minutes"] == 3
    # 用户调低预算后，第二笔记账会超预算
    set_budget(client, 4)
    response = client.post(f"/api/learning/plan/tasks/{second['id']}/complete",
                           json={"task_token": second["task_token"]})
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "BUDGET_EXCEEDED"


def test_all_deferred_reasons_are_known_codes(client, db_session, document):
    body = plan(client)
    for row in body["deferred"]:
        assert row["reason_code"] in REASON_CODES
    assert json.dumps(body, ensure_ascii=False)  # 响应可序列化且中文不转义
