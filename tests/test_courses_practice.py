"""Test course practice, grading, and lesson progress."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app import db
from app.llm import FakeLLM, LLMError
from app.models import Chunk, Course, CourseLesson, Document, KnowledgeEvidence, Quiz, QuizAttempt, now
from app.schemas import CourseGenerateIn
from app.services.teaching import courses
from test_courses import generate_course


def test_start_complete_and_progress(client, course_document):
    data = generate_course(client, course_document)
    course_id = data["id"]
    lessons = data["lessons"]

    started = client.post(f"/api/courses/{course_id}/lessons/{lessons[0]['id']}/start").json()
    assert started["lesson"]["status"] == "in_progress"
    assert started["progress"]["in_progress"] == 1
    assert started["progress"]["percent"] == 0
    assert client.get(f"/api/courses/{course_id}").json()["status"] == "active"
    assert client.get("/api/courses").json()[0]["status"] == "active"

    completed = client.post(f"/api/courses/{course_id}/lessons/{lessons[0]['id']}/complete",
                            json={"self_completed": True}).json()
    assert completed["lesson"]["status"] == "completed"
    assert completed["progress"]["completed"] == 1
    assert completed["progress"]["total"] == len(lessons)
    assert completed["progress"]["percent"] == round(100 / len(lessons), 1)
    assert completed["progress"]["next_lesson"]["id"] == lessons[1]["id"]
    assert client.get("/api/courses").json()[0]["completed_lessons"] == 1

    for lesson in lessons[1:]:
        response = client.post(f"/api/courses/{course_id}/lessons/{lesson['id']}/complete", json={"self_completed": True})
        assert response.status_code == 200, response.text
    progress = client.get(f"/api/courses/{course_id}/progress").json()
    assert progress["completed"] == progress["total"] == len(lessons)
    assert progress["percent"] == 100.0
    assert progress["status"] == "completed"
    assert progress["next_lesson"] is None
    assert client.get(f"/api/courses/{course_id}").json()["status"] == "completed"


def test_complete_low_score_marks_needs_review(client, document):
    data = generate_course(client, document)
    course_id = data["id"]
    lesson = data["lessons"][0]
    quiz_id = client.post(f"/api/courses/{course_id}/lessons/{lesson['id']}/exercise").json()["quiz_id"]
    with db.SessionLocal() as session:
        session.add(QuizAttempt(user_id="local", quiz_id=quiz_id, score=40))
        session.commit()
    result = client.post(f"/api/courses/{course_id}/lessons/{lesson['id']}/complete",
                         json={"score": 40}).json()
    assert result["lesson"]["status"] == "needs_review"
    assert result["progress"]["needs_review"] == 1
    assert result["progress"]["completed"] == 0
    assert result["progress"]["percent"] == 0
    # 下一课建议先回到需复习的课时。
    assert result["progress"]["next_lesson"]["id"] == lesson["id"]
    still_review = client.post(f"/api/courses/{course_id}/lessons/{lesson['id']}/complete",
                               json={"score": 85}).json()
    assert still_review["lesson"]["status"] == "needs_review"
    passed = client.post(f"/api/courses/{course_id}/lessons/{lesson['id']}/master").json()
    assert passed["lesson"]["status"] == "completed"
    assert passed["progress"]["needs_review"] == 0
    assert passed["progress"]["percent"] == round(100 / len(data["lessons"]), 1)


def test_exercise_generates_quiz_and_supports_grading(client, document):
    data = generate_course(client, document)
    course_id = data["id"]
    lesson = data["lessons"][0]
    response = client.post(f"/api/courses/{course_id}/lessons/{lesson['id']}/exercise")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["lesson_id"] == lesson["id"]
    quiz = body["quiz"]
    assert 3 <= len(quiz["questions"]) <= 5
    assert client.get(f"/api/courses/{course_id}").json()["lessons"][0]["quiz_id"] == quiz["id"]
    assert client.get(f"/api/quizzes/{quiz['id']}").status_code == 200

    answers = [{"question_id": question["id"],
                "answer": "A" if question["type"] == "single_choice" else "true"}
               for question in quiz["questions"]]
    submitted = client.post(f"/api/quizzes/{quiz['id']}/submit", json={"answers": answers})
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["score"] == 100
    assert submitted.json()["correct_count"] == submitted.json()["total"] == len(quiz["questions"])
    guidance = {"action": "transfer_practice", "question_id": quiz["questions"][0]["id"]}
    assert submitted.json()["lesson_guidance"] == guidance
    assert client.get(f"/api/quizzes/{quiz['id']}").json()["last_attempt"]["lesson_guidance"] == guidance
    assert client.get(f"/api/courses/{course_id}/progress").json()["completed"] == 0
    assert client.get("/api/review/items").json() == []
    transfer = client.post(f"/api/quizzes/{quiz['id']}/questions/{guidance['question_id']}/variant")
    assert transfer.status_code == 200, transfer.text
    assert "answer" not in transfer.json()["question"]

    again = client.post(f"/api/courses/{course_id}/lessons/{lesson['id']}/exercise")
    assert again.status_code == 200
    assert again.json()["quiz_id"] == quiz["id"]
    regenerated = client.post(f"/api/courses/{course_id}/lessons/{lesson['id']}/exercise",
                              json={"regenerate": True, "expected_quiz_id": quiz["id"]})
    assert regenerated.status_code == 200
    assert regenerated.json()["quiz_id"] != quiz["id"]
    old_quiz = client.get(f"/api/quizzes/{quiz['id']}")
    assert old_quiz.status_code == 200
    assert old_quiz.json()["last_attempt"]["lesson_guidance"] is None


def test_lesson_guidance_distinguishes_errors_and_assisted_success(client, document):
    data = generate_course(client, document)
    course_id, lesson_id = data["id"], data["lessons"][0]["id"]
    quiz = client.post(f"/api/courses/{course_id}/lessons/{lesson_id}/exercise").json()["quiz"]
    questions = quiz["questions"]
    correct = [{"question_id": question["id"], "answer": "A" if question["type"] == "single_choice" else "true"}
               for question in questions]
    incorrect = [{**answer, "answer": "B" if question["type"] == "single_choice" else "false"}
                 for question, answer in zip(questions, correct)]
    url = f"/api/quizzes/{quiz['id']}/submit"
    review = client.post(url, json={"answers": incorrect}).json()
    assert review["lesson_guidance"] == {"action": "review_concept", "question_id": questions[0]["id"]}
    example = client.post(url, json={"answers": [incorrect[0], *correct[1:]]}).json()
    assert example["lesson_guidance"] == {"action": "worked_example", "question_id": questions[0]["id"]}
    assisted = client.post(url, json={"answers": [*correct[:-1], {**correct[-1], "used_hint": True}]}).json()
    assert assisted["lesson_guidance"] == {"action": "worked_example", "question_id": questions[-1]["id"]}
    assert client.get(f"/api/courses/{course_id}/progress").json()["completed"] == 0


def test_topic_course_practice_uses_its_lecture_without_creating_a_document(client):
    generated = client.post("/api/courses/generate", json={
        "title": "Python 入门", "goal": "用条件和循环整理文件", "duration_hours": 4,
    })
    assert generated.status_code == 200, generated.text
    course = generated.json()
    lesson = course["lessons"][0]
    exercise = client.post(f"/api/courses/{course['id']}/lessons/{lesson['id']}/exercise")
    assert exercise.status_code == 200, exercise.text
    quiz = exercise.json()["quiz"]
    assert all(item["source_document_id"] is None for item in quiz["questions"])
    answers = [{"question_id": item["id"], "answer": "A" if item["type"] == "single_choice" else "true"}
               for item in quiz["questions"]]
    submit = client.post(f"/api/quizzes/{quiz['id']}/submit", json={"answers": answers})
    assert submit.status_code == 200, submit.text
    guidance = submit.json()["lesson_guidance"]
    assert guidance["action"] == "transfer_practice"
    variant = client.post(f"/api/quizzes/{quiz['id']}/questions/{guidance['question_id']}/variant")
    assert variant.status_code == 200, variant.text
    assert variant.json()["question"]["source_document_id"] is None
    variant_data = variant.json()
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(KnowledgeEvidence).where(
            KnowledgeEvidence.question_id == variant_data["question"]["id"],
        )) == 0
    answer = "A" if variant_data["question"]["type"] == "single_choice" else "true"
    graded = client.post(f"/api/quizzes/{variant_data['quiz_id']}/submit", json={
        "source": "variant", "answers": [{"question_id": variant_data["question"]["id"], "answer": answer}],
    })
    assert graded.status_code == 200, graded.text
    assert graded.json()["results"][0]["correct"] is True
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(Document)) == 0
        assert session.scalar(select(func.count()).select_from(KnowledgeEvidence).where(
            KnowledgeEvidence.question_id == variant_data["question"]["id"], KnowledgeEvidence.source == "variant",
        )) >= 1


def test_delete_course_cascades_lessons_and_keeps_quiz(client, document):
    data = generate_course(client, document)
    course_id = data["id"]
    lesson = data["lessons"][0]
    quiz_id = client.post(
        f"/api/courses/{course_id}/lessons/{lesson['id']}/exercise"
    ).json()["quiz"]["id"]
    assert client.delete(f"/api/courses/{course_id}").json() == {"ok": True}
    assert client.get(f"/api/courses/{course_id}").status_code == 404
    with db.SessionLocal() as session:
        assert session.scalars(select(Course).where(Course.id == course_id)).all() == []
        assert session.scalars(select(CourseLesson).where(
            CourseLesson.course_id == course_id)).all() == []
    # quiz 与知识点不属于课程，级联删除不应波及。
    assert client.get(f"/api/quizzes/{quiz_id}").status_code == 200
    assert client.get(f"/api/documents/{document['id']}").status_code == 200
    assert client.get("/api/courses").json() == []


def test_generation_models_run_without_transaction(client, document, monkeypatch):
    # 使用 SQLAlchemy 默认 expire_on_commit=True，捕获提交后隐式重开事务的回归。
    with Session(db.engine) as session:
        original = FakeLLM.chat
        calls = []

        def checked(self, messages, **kwargs):
            assert not session.in_transaction()
            calls.append(messages[0]["content"])
            return original(self, messages, **kwargs)

        monkeypatch.setattr(FakeLLM, "chat", checked)
        course = courses.generate_course(session, CourseGenerateIn(document_ids=[document["id"]]))
        lesson = courses.course_lessons(session, course)[0]
        quiz = courses.generate_exercise(session, course, lesson)
        assert quiz.id
        assert len(calls) == 3


@pytest.mark.parametrize("operation", ["course", "exercise"])
@pytest.mark.parametrize("change", ["chunk", "document"])
def test_generation_rechecks_archived_or_deleted_sources(client, document, monkeypatch, operation, change):
    data = generate_course(client, document) if operation == "exercise" else None
    original = FakeLLM.chat
    changed = False

    def changing(self, messages, **kwargs):
        nonlocal changed
        if not changed:
            changed = True
            with db.SessionLocal() as session:
                if change == "chunk":
                    chunk = session.scalar(select(Chunk).where(Chunk.document_id == document["id"]))
                    chunk.text = "Reindexed archive content"
                else:
                    session.delete(session.get(Document, document["id"]))
                session.commit()
        return original(self, messages, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat", changing)
    if operation == "course":
        response = client.post("/api/courses/generate", json={"document_ids": [document["id"]]})
    else:
        response = client.post(f"/api/courses/{data['id']}/lessons/{data['lessons'][0]['id']}/exercise")
    assert response.status_code == 409, response.text
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(Course)) == (1 if data else 0)
        assert session.scalar(select(func.count()).select_from(Quiz)) == 0


def test_concurrent_exercises_reuse_winner(client, document, monkeypatch):
    data = generate_course(client, document)
    path = f"/api/courses/{data['id']}/lessons/{data['lessons'][0]['id']}/exercise"
    barrier = Barrier(2)
    original = courses.generate_questions

    def synchronized(*args):
        barrier.wait(timeout=10)
        return original(*args)

    monkeypatch.setattr(courses, "generate_questions", synchronized)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: client.post(path), range(2)))
    assert [result.status_code for result in results] == [200, 200]
    assert results[0].json()["quiz_id"] == results[1].json()["quiz_id"]
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(Quiz)) == 1


@pytest.mark.parametrize("change", ["delete", "edit"])
def test_exercise_rechecks_course_after_model(client, document, monkeypatch, change):
    data = generate_course(client, document)
    path = f"/api/courses/{data['id']}"
    original = courses.generate_questions

    def changing(*args):
        if change == "delete":
            assert client.delete(path).status_code == 200
        else:
            assert client.patch(path, json={"title": "Changed"}).status_code == 200
        return original(*args)

    monkeypatch.setattr(courses, "generate_questions", changing)
    result = client.post(f"{path}/lessons/{data['lessons'][0]['id']}/exercise")
    assert result.status_code == (404 if change == "delete" else 409)
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(Quiz)) == 0


@pytest.mark.parametrize("regenerate", [False, True])
def test_exercise_write_failure_is_atomic(client, document, monkeypatch, regenerate):
    data = generate_course(client, document)
    path = f"/api/courses/{data['id']}/lessons/{data['lessons'][0]['id']}/exercise"
    old = client.post(path).json()["quiz_id"] if regenerate else None
    original = courses.Question

    def broken(**kwargs):
        raise LLMError("Exercise write interrupted")

    monkeypatch.setattr(courses, "Question", broken)
    result = client.post(path, json={"regenerate": regenerate, "expected_quiz_id": old})
    assert result.status_code == 502
    monkeypatch.setattr(courses, "Question", original)
    detail = client.get(f"/api/courses/{data['id']}").json()
    assert detail["lessons"][0]["quiz_id"] == old
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(Quiz)) == int(regenerate)


def test_complete_uses_latest_server_grade_and_review_exit(client, document):
    data = generate_course(client, document)
    path = f"/api/courses/{data['id']}/lessons/{data['lessons'][0]['id']}"
    quiz = client.post(f"{path}/exercise").json()["quiz"]
    assert client.post(f"/api/quizzes/{quiz['id']}/submit", json={"answers": []}).json()["score"] == 0
    failed = client.post(f"{path}/complete", json={"score": 100}).json()
    assert failed["lesson"]["status"] == "needs_review"
    assert failed["progress"]["percent"] == 0
    assert client.post(f"{path}/start").json()["lesson"]["status"] == "needs_review"
    assert client.post(f"{path}/complete").json()["lesson"]["status"] == "needs_review"
    answers = [{"question_id": item["id"], "answer": "A" if item["type"] == "single_choice" else "true"}
               for item in quiz["questions"]]
    assert client.post(f"/api/quizzes/{quiz['id']}/submit", json={"answers": answers}).json()["score"] == 100
    passed = client.post(f"{path}/complete", json={"score": 0}).json()
    assert passed["lesson"]["status"] == "completed"
    assert passed["progress"]["completed"] == 1
    assert client.post(f"/api/quizzes/{quiz['id']}/submit", json={"answers": []}).status_code == 200
    assert client.post(f"{path}/complete", json={"score": 100}).json()["lesson"]["status"] == "needs_review"
    assert client.post(f"{path}/master").json()["lesson"]["status"] == "completed"


def test_complete_filters_attempt_owner_and_old_quiz(client, document):
    data = generate_course(client, document)
    path = f"/api/courses/{data['id']}/lessons/{data['lessons'][0]['id']}"
    old = client.post(f"{path}/exercise").json()["quiz_id"]
    new = client.post(f"{path}/exercise", json={"regenerate": True, "expected_quiz_id": old}).json()["quiz_id"]
    with db.SessionLocal() as session:
        session.add_all([QuizAttempt(user_id="local", quiz_id=old, score=0),
                         QuizAttempt(user_id="other", quiz_id=new, score=0)])
        session.commit()
    assert client.post(f"{path}/complete", json={"score": 70}).status_code == 409


@pytest.mark.parametrize("client_score", [None, 0, 100])
def test_server_pass_threshold_is_sixty(client, document, client_score):
    data = generate_course(client, document)
    path = f"/api/courses/{data['id']}/lessons/{data['lessons'][0]['id']}"
    quiz_id = client.post(f"{path}/exercise").json()["quiz_id"]
    with db.SessionLocal() as session:
        session.add_all([
            QuizAttempt(user_id="local", quiz_id=quiz_id, score=0, submitted_at=now() - timedelta(days=1)),
            QuizAttempt(user_id="local", quiz_id=quiz_id, score=60),
        ])
        session.commit()
    body = {} if client_score is None else {"score": client_score}
    assert client.post(f"{path}/complete", json=body).json()["lesson"]["status"] == "completed"


def test_foreign_lesson_and_quiz_links_are_rejected(client, document):
    data = generate_course(client, document)
    lesson_id = data["lessons"][0]["id"]
    path = f"/api/courses/{data['id']}/lessons/{lesson_id}"
    with db.SessionLocal() as session:
        quiz = Quiz(user_id="other", title="Foreign")
        session.add(quiz)
        session.flush()
        session.get(CourseLesson, lesson_id).quiz_id = quiz.id
        session.commit()
    assert client.post(f"{path}/exercise").status_code == 404
    with db.SessionLocal() as session:
        session.get(CourseLesson, lesson_id).user_id = "other"
        session.commit()
    for action in ("exercise", "start", "complete", "master"):
        assert client.post(f"{path}/{action}").status_code == 404
    assert client.patch(path, json={"title": "Forbidden"}).status_code == 404
    assert client.post(f"/api/courses/{data['id']}/tutor", json={
        "lesson_id": lesson_id, "question": "Forbidden",
    }).status_code == 404


def test_stable_version_and_progress_snapshots(client, document):
    # Keep the list endpoint focused on progress by creating a course with its subject assigned.
    subject = client.post("/api/subjects", json={"name": "材料力学"})
    assert subject.status_code == 200
    data = generate_course(client, document, subject_id=subject.json()["id"])
    assert data["stable_version"] == data["progress"]["stable_version"] == 1
    path = f"/api/courses/{data['id']}"
    lesson_path = f"{path}/lessons/{data['lessons'][0]['id']}"
    responses = [client.patch(path, json={"goal": "New goal"}).json(),
                 client.patch(lesson_path, json={"title": "New lesson"}).json(),
                 client.post(f"{lesson_path}/exercise").json(),
                 client.post(f"{lesson_path}/start").json(),
                 client.post(f"{lesson_path}/complete", json={"self_completed": True}).json()]
    for version, result in enumerate(responses, 2):
        assert result["stable_version"] == result["progress"]["stable_version"] == version
    reused = client.post(f"{lesson_path}/exercise").json()
    assert reused["stable_version"] == responses[-1]["stable_version"]
    for result in (client.get(path).json(), client.get("/api/courses").json()[0]):
        assert result["progress"]["completed"] == 1
        assert result["stable_version"] == 6


def test_stale_course_write_rolls_back_lesson(client, document):
    data = generate_course(client, document)
    with db.SessionLocal() as first, db.SessionLocal() as second:
        a = first.get(Course, data["id"])
        b = second.get(Course, data["id"])
        lesson = second.get(CourseLesson, data["lessons"][0]["id"])
        a.title = "Winner"
        first.commit()
        b.title = "Stale"
        lesson.status = "completed"
        with pytest.raises(StaleDataError):
            second.commit()
        second.rollback()
    detail = client.get(f"/api/courses/{data['id']}").json()
    assert detail["title"] == "Winner"
    assert detail["lessons"][0]["status"] == "not_started"


@pytest.mark.parametrize("same_lesson", [False, True])
def test_concurrent_complete_conflict_can_be_retried(client, course_document, monkeypatch, same_lesson):
    data = generate_course(client, course_document)
    paths = [f"/api/courses/{data['id']}/lessons/{data['lessons'][index]['id']}/complete"
             for index in (0, 0 if same_lesson else 1)]
    original = courses.course_lessons
    barrier = Barrier(2)

    def synchronized(*args):
        lessons = original(*args)
        barrier.wait(timeout=10)
        return lessons

    monkeypatch.setattr(courses, "course_lessons", synchronized)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda path: client.post(path, json={"self_completed": True}), paths))
    assert sorted(result.status_code for result in results) == [200, 409]
    monkeypatch.setattr(courses, "course_lessons", original)
    for path, result in zip(paths, results):
        if result.status_code == 409:
            assert client.post(path, json={"self_completed": True}).status_code == 200
    current = client.get(f"/api/courses/{data['id']}/progress").json()
    assert current["completed"] == (1 if same_lesson else 2)
    assert current["status"] == "active"


def test_course_revision_advances_with_frozen_clock(client, document, monkeypatch):
    data = generate_course(client, document)
    with db.SessionLocal() as session:
        timestamp = session.get(Course, data["id"]).updated_at
    monkeypatch.setattr(courses, "now", lambda: timestamp)
    path = f"/api/courses/{data['id']}/lessons/{data['lessons'][0]['id']}"
    for version in (2, 3):
        result = client.patch(path, json={"title": f"Revision {version}"}).json()
        assert result["stable_version"] == version


def test_exercise_reuse_skips_model_and_unavailable_sources(client, document, monkeypatch):
    data = generate_course(client, document)
    path = f"/api/courses/{data['id']}/lessons/{data['lessons'][0]['id']}/exercise"
    quiz_id = client.post(path).json()["quiz_id"]
    with db.SessionLocal() as session:
        session.delete(session.get(Document, document["id"]))
        session.commit()

    def unavailable(*args):
        pytest.fail("Reusing an existing exercise must not call the model")

    monkeypatch.setattr(courses, "generate_questions", unavailable)
    assert client.post(path, json={"regenerate": False}).json()["quiz_id"] == quiz_id
    assert client.post(path, json={"regenerate": True, "expected_quiz_id": quiz_id}).status_code == 422


def test_exercise_rejects_insufficient_questions(client, document, monkeypatch):
    data = generate_course(client, document)
    original = courses.generate_questions
    monkeypatch.setattr(courses, "generate_questions", lambda *args: original(*args)[:1])
    path = f"/api/courses/{data['id']}/lessons/{data['lessons'][0]['id']}/exercise"
    assert client.post(path).status_code == 502
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(Quiz)) == 0


def test_regenerate_concurrent_requests_do_not_overwrite_winner(client, document, monkeypatch):
    data = generate_course(client, document)
    path = f"/api/courses/{data['id']}/lessons/{data['lessons'][0]['id']}/exercise"
    old = client.post(path).json()["quiz_id"]
    barrier = Barrier(2)
    original = courses.generate_questions

    def synchronized(*args):
        barrier.wait(timeout=10)
        return original(*args)

    monkeypatch.setattr(courses, "generate_questions", synchronized)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: client.post(path, json={"regenerate": True, "expected_quiz_id": old}), range(2)))
    assert sorted(result.status_code for result in results) == [200, 409]
    winner = next(result.json()["quiz_id"] for result in results if result.status_code == 200)
    detail = client.get(f"/api/courses/{data['id']}").json()
    assert detail["lessons"][0]["quiz_id"] == winner
    assert client.get(f"/api/quizzes/{old}").status_code == 200
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(Quiz)) == 2
