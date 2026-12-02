"""T40 主讲教练：讲解块生成与缓存、题目判分、开始学习入口。

模型调用全部替换为 FakeTeachingLLM，离线测试不访问网络。
"""
import json
import uuid

import pytest

from orchestrator_test_helpers import approve_review
from sqlalchemy import func, select

from app import db
from app.config import get_settings
from app.models import (
    BlockAttempt, Course, CourseLesson, LearnerProfile, LearningEvent, LectureBlock,
    Subject, SubjectAssistant,
)
from app.services.teaching import teaching

LECTURE = """## 我们先把变量看成标签

我们先不急着背定义，先看一个画面：变量不是装着值的盒子，而是贴在对象上的一张标签。你觉得给同一个名字重新赋值时，是盒子里的东西变了，还是标签换了个位置？

（依据：原文“Python 的变量不是盒子，而是贴在对象上的标签”。）

## 重新绑定是怎么发生的

赋值语句只改变名字指向的对象。把新对象赋给同一个名字，旧对象本身不会改变，只是这个标签不再指向它。所以我们说“重新绑定”，而不是“修改对象”。

一句话小结：先记住标签画面，再用“重新绑定”解释赋值，下一步我们练一道判断题。
"""

QUESTIONS = [
    {
        "stem": "名字 n 先指向对象 o1，再被赋予对象 o2。此时 n 与 o2 的关系是什么？",
        "type": "single_choice",
        "options": [
            {"key": "A", "text": "装着值的盒子"},
            {"key": "B", "text": "n 与 o2 建立新关联"},
            {"key": "C", "text": "指向地址的指针"},
        ],
        "answer": "B",
        "reason": "原文明确说变量是贴在对象上的标签，不是盒子",
        "pitfall": "不要把变量当成装值的容器，赋值是重新绑定",
    },
    {
        "stem": "用自己的话说说：把新对象赋给同一个名字后，原来的对象会怎样？",
        "type": "short_answer",
        "options": [],
        "answer": "旧对象本身不会改变，只是这个名字不再指向它",
        "reason": "答出旧对象不变与名字重新绑定两个要点",
        "pitfall": "别把重新赋值说成修改了原对象",
    },
]

TEACHING_PAYLOAD = {"lecture_md": LECTURE, "questions": QUESTIONS}

LESSON_MD = """# 第一课 变量

## 变量是标签

Python 的变量不是盒子，而是贴在对象上的标签。赋值只是让名字指向另一个对象。

## 重新绑定

把新对象赋给同一个名字，旧对象不会改变，只是这个标签不再指向它。
"""


class FakeTeachingLLM:
    """按顺序返回预置内容；多次调用时最后一次内容会重复使用。"""

    def __init__(self):
        self.contents = [json.dumps(TEACHING_PAYLOAD, ensure_ascii=False)]
        self.calls: list[list[dict]] = []

    @approve_review
    def chat(self, messages, json_mode=False, temperature=0.3, max_tokens=2000):
        self.calls.append(messages)
        if len(self.contents) > 1:
            return self.contents.pop(0)
        return self.contents[0]


@pytest.fixture(autouse=True)
def fake_llm(monkeypatch):
    fake = FakeTeachingLLM()
    monkeypatch.setattr(teaching, "get_llm", lambda: fake)
    return fake


@pytest.fixture
def setup(db_session):
    subject = Subject(user_id="local", name="Python 入门")
    db_session.add(subject)
    db_session.flush()
    course = Course(user_id="local", subject_id=subject.id, title="红岩 Python",
                    total_lessons=2)
    db_session.add(course)
    db_session.flush()
    first = CourseLesson(user_id="local", course_id=course.id, order_index=1,
                         title="变量", content_md=LESSON_MD)
    second = CourseLesson(user_id="local", course_id=course.id, order_index=2,
                          title="函数", content_md="# 函数\n\n函数把一段逻辑命名后复用。")
    db_session.add_all([first, second])
    db_session.add(SubjectAssistant(
        subject_id=subject.id, user_id="local",
        persona="老周，先问思路再讲",
        style={"detail": "detailed", "answer_policy": "no_direct",
               "practice_mode": "interleaved"},
        contract="每次先提示，不直接给答案", version=3,
    ))
    db_session.add(LearnerProfile(user_id="local", goal="考研", level="能看懂 C 语言",
                                  preference="先思路", daily_minutes=45))
    db_session.commit()
    return {
        "subject_id": subject.id, "course_id": course.id,
        "lesson_id": first.id, "second_lesson_id": second.id,
    }


def make_blocks(client, setup, lesson_id=None):
    response = client.post(f"/api/courses/{setup['course_id']}/lessons/"
                           f"{lesson_id or setup['lesson_id']}/blocks")
    assert response.status_code == 200, response.text
    return response.json()


def teach(client, block_id):
    return client.post(f"/api/learning/blocks/{block_id}/teach")


def stored_questions(block_id):
    with db.SessionLocal() as session:
        row = session.get(LectureBlock, block_id)
        assert row is not None
        return row.teaching_md, [dict(item) for item in (row.questions or [])]


def submit(client, block_id, **body):
    return client.post(f"/api/learning/blocks/{block_id}/submit", json=body)


# ---------------------------------------------------------------------------
# teach：生成、缓存、不返回答案、提示词注入
# ---------------------------------------------------------------------------

def test_teach_generates_caches_and_injects_assistant_and_profile(
        client, setup, fake_llm):
    blocks = make_blocks(client, setup)
    first = teach(client, blocks[0]["id"])
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["block_id"] == blocks[0]["id"]
    assert body["cached"] is False
    assert body["lecture_md"] == LECTURE.strip()
    assert len(body["questions"]) == 2
    assert body["difficulty"] == "medium"
    for question in body["questions"]:
        assert set(question) == {"id", "stem", "type", "options", "difficulty"}
        assert question["difficulty"] == "medium"
        assert uuid.UUID(question["id"])
        assert question["stem"]
    assert [item["type"] for item in body["questions"]] == ["single_choice", "short_answer"]
    assert body["questions"][0]["options"][0] == {"key": "A", "text": "装着值的盒子"}
    assert body["questions"][1]["options"] == []

    assert len(fake_llm.calls) == 1
    system = fake_llm.calls[0][0]["content"]
    assert "老周，先问思路再讲" in system
    assert "每次先提示，不直接给答案" in system
    assert "no_direct" in system
    assert "考研" in system and "能看懂 C 语言" in system
    assert "贴在对象上的标签" in fake_llm.calls[0][1]["content"]

    teaching_md, questions = stored_questions(blocks[0]["id"])
    assert teaching_md == LECTURE.strip()
    assert questions[0]["answer"] == "B"
    assert questions[0]["reason"] and questions[0]["pitfall"]
    assert questions[1]["answer"].startswith("旧对象本身不会改变")
    assert len({item["id"] for item in questions}) == 2
    assert all(len(item["reason"]) <= 40 and len(item["pitfall"]) <= 40
               for item in questions)

    cached = teach(client, blocks[0]["id"])
    assert cached.status_code == 200, cached.text
    assert cached.json()["cached"] is True
    assert cached.json()["lecture_md"] == body["lecture_md"]
    assert cached.json()["questions"] == body["questions"]
    assert len(fake_llm.calls) == 1


def test_teach_retries_invalid_json_and_degrades_instead_of_failing(client, setup, fake_llm):
    """Beta 1.18：teach 不再因单次生成失败返回 502（修复重试后仍失败则降级 200 + degraded）。"""
    blocks = make_blocks(client, setup)
    fake_llm.contents = ["这不是 JSON"]
    degraded = teach(client, blocks[0]["id"])
    assert degraded.status_code == 200, degraded.text
    body = degraded.json()
    assert body["degraded"] is True
    assert body["lecture_md"].strip()
    assert body["checkpoints"]
    assert body["questions"] == []
    # 至少发生一次生成 + 修复尝试，不能只调用一次就放弃
    assert len(fake_llm.calls) >= 2
    # 降级内容不回写缓存，后续可重新生成
    teaching_md, questions = stored_questions(blocks[0]["id"])
    assert teaching_md == "" and questions == []

    fake_llm.calls.clear()
    fake_llm.contents = ["{}", json.dumps(TEACHING_PAYLOAD, ensure_ascii=False)]
    retried = teach(client, blocks[0]["id"])
    assert retried.status_code == 200, retried.text
    assert retried.json()["cached"] is False
    assert retried.json()["degraded"] is False


def test_teach_rejects_empty_block_and_cross_user(client, setup, db_session, monkeypatch):
    empty = LectureBlock(course_id=setup["course_id"], lesson_id=setup["lesson_id"],
                         order_index=9, title="空块", content_md="", questions=[])
    db_session.add(empty)
    db_session.commit()
    response = teach(client, empty.id)
    assert response.status_code == 422
    assert "无法生成讲解" in response.json()["detail"]

    blocks = make_blocks(client, setup)
    monkeypatch.setattr(get_settings(), "default_user_id", "intruder")
    assert teach(client, blocks[0]["id"]).status_code == 404


# ---------------------------------------------------------------------------
# submit：命中讲解题 → 判分 / 错因提示 / 事件；不命中 → 旧行为
# ---------------------------------------------------------------------------

def test_submit_objective_question_returns_grading_and_event(client, setup):
    blocks = make_blocks(client, setup)
    assert teach(client, blocks[0]["id"]).status_code == 200
    _lecture, questions = stored_questions(blocks[0]["id"])
    objective = questions[0]
    path_id = blocks[0]["id"]

    right = submit(client, path_id, answer=objective["answer"],
                   question_id=objective["id"], used_hint=False, duration_ms=1200)
    assert right.status_code == 200, right.text
    graded = right.json()
    assert graded["correct"] is True
    assert graded["feedback"].startswith("回答正确")
    assert objective["reason"] in graded["feedback"]
    assert graded["reason"] == objective["reason"]
    assert graded["pitfall"] == objective["pitfall"]
    assert graded["explanation"].startswith("参考答案：B")
    assert graded["event_id"] and graded["attempt_id"]
    assert graded["next_block_id"] == blocks[1]["id"]
    assert graded["question_id"] == objective["id"]

    wrong_key = next(item["key"] for item in objective["options"]
                     if item["key"] != objective["answer"])
    wrong = submit(client, path_id, answer=wrong_key, question_id=objective["id"])
    assert wrong.status_code == 200, wrong.text
    failed = wrong.json()
    assert failed["correct"] is False
    assert "答案还不对" in failed["feedback"]
    assert objective["pitfall"] in failed["feedback"]
    assert "参考答案" not in failed["feedback"]
    assert "回答正确" not in failed["feedback"]

    events = client.get(f"/api/learning/events?subject_id={setup['subject_id']}").json()["items"]
    assert [event["correct"] for event in events] == [False, True]
    assert [event["score"] for event in events] == [0.0, 1.0]
    assert all(event["kind"] == "practice" for event in events)
    assert all(event["block_id"] == blocks[0]["id"] for event in events)
    latest = events[0]["detail"]
    assert latest["reason"] == objective["reason"]
    assert latest["pitfall"] == objective["pitfall"]
    assert latest["next_block_id"] == blocks[1]["id"]
    assert latest["graded"] is True


def test_submit_short_answer_uses_keyword_grading(client, setup):
    blocks = make_blocks(client, setup)
    assert teach(client, blocks[0]["id"]).status_code == 200
    _lecture, questions = stored_questions(blocks[0]["id"])
    subjective = questions[1]
    path_id = blocks[0]["id"]

    exact = submit(client, path_id, answer=subjective["answer"],
                   question_id=subjective["id"]).json()
    assert exact["correct"] is True
    assert "判分依据" in exact["feedback"]

    partial = submit(client, path_id, answer="旧对象本身不会改变",
                     question_id=subjective["id"]).json()
    assert partial["correct"] is False
    assert "要点还不够完整" in partial["feedback"]
    assert subjective["pitfall"] in partial["feedback"]

    wrong = submit(client, path_id, answer="盒子里的值换成了一个新对象",
                   question_id=subjective["id"]).json()
    assert wrong["correct"] is False
    assert "答案还不对" in wrong["feedback"]

    empty = submit(client, path_id, answer="", question_id=subjective["id"]).json()
    assert empty["correct"] is False
    assert "还没有作答" in empty["feedback"]

    with db.SessionLocal() as session:
        events = list(session.scalars(select(LearningEvent).order_by(
            LearningEvent.created_at, LearningEvent.id)))
        assert [event.correct for event in events] == [True, False, False, False]
        assert [event.score for event in events] == [1.0, 0.5, 0.0, 0.0]


def test_submit_legacy_and_unmatched_questions_keep_old_behavior(client, setup):
    blocks = make_blocks(client, setup)
    with db.SessionLocal() as session:
        row = session.get(LectureBlock, blocks[0]["id"])
        row.questions = [{
            "id": "q-legacy", "type": "single_choice", "stem": "变量是什么？",
            "options": ["盒子", "标签"], "answer": "标签",
            "explanation": "变量是贴在对象上的标签",
        }]
        session.commit()

    legacy = submit(client, blocks[0]["id"], answer="标签", question_id="q-legacy").json()
    assert legacy["correct"] is True
    assert legacy["feedback"] == "变量是贴在对象上的标签"
    assert legacy["explanation"] == "变量是贴在对象上的标签"
    assert legacy["reason"] is None and legacy["pitfall"] is None
    assert legacy["next_block_id"] == blocks[1]["id"]

    missing = submit(client, blocks[0]["id"], answer="随便写", question_id="q-unknown").json()
    assert missing["correct"] is None
    assert missing["feedback"] == "已记录，等待批改"
    assert missing["explanation"] == ""
    assert missing["next_block_id"] is None


def test_submit_teaching_is_idempotent(client, setup):
    blocks = make_blocks(client, setup)
    assert teach(client, blocks[0]["id"]).status_code == 200
    _lecture, questions = stored_questions(blocks[0]["id"])
    question = questions[0]
    first = submit(client, blocks[0]["id"], answer=question["answer"],
                   question_id=question["id"], idempotency_key="teach-key-1")
    second = submit(client, blocks[0]["id"], answer="完全不同的重试答案",
                    question_id=question["id"], idempotency_key="teach-key-1")
    assert first.status_code == 200 and second.status_code == 200
    assert first.json() == second.json()
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(BlockAttempt)) == 1
        assert session.scalar(select(func.count()).select_from(LearningEvent)) == 1


# ---------------------------------------------------------------------------
# start：入口结构、has_teaching 与进度、404
# ---------------------------------------------------------------------------

def test_start_returns_subject_course_lesson_blocks_and_progress(client, setup):
    blocks = make_blocks(client, setup)
    response = client.get(f"/api/learning/start?subject_id={setup['subject_id']}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["subject"]["id"] == setup["subject_id"]
    assert body["subject"]["name"] == "Python 入门"
    assert body["course"]["id"] == setup["course_id"]
    assert body["lesson"]["id"] == setup["lesson_id"]
    assert body["assistant"]["persona"] == "老周，先问思路再讲"
    assert [item["id"] for item in body["blocks"]] == [item["id"] for item in blocks]
    assert [item["has_teaching"] for item in body["blocks"]] == [False, False]
    assert body["progress"] == {"done": 0, "total": 2}

    assert teach(client, blocks[0]["id"]).status_code == 200
    after = client.get(f"/api/learning/start?subject_id={setup['subject_id']}").json()
    assert [item["has_teaching"] for item in after["blocks"]] == [True, False]

    with db.SessionLocal() as session:
        session.get(CourseLesson, setup["lesson_id"]).status = "completed"
        session.commit()
    next_up = client.get(f"/api/learning/start?subject_id={setup['subject_id']}").json()
    assert next_up["lesson"]["id"] == setup["second_lesson_id"]
    assert next_up["progress"] == {"done": 1, "total": 2}


def test_start_404_without_course_or_lessons_and_does_not_create_assistant(
        client, db_session):
    empty_subject = Subject(user_id="local", name="没有课程")
    db_session.add(empty_subject)
    db_session.commit()
    missing_course = client.get(f"/api/learning/start?subject_id={empty_subject.id}")
    assert missing_course.status_code == 404
    assert "课程" in missing_course.json()["detail"]

    subject = Subject(user_id="local", name="没有课时")
    db_session.add(subject)
    db_session.flush()
    course = Course(user_id="local", subject_id=subject.id, title="空课程",
                    total_lessons=0)
    db_session.add(course)
    db_session.commit()
    missing_lessons = client.get(f"/api/learning/start?subject_id={subject.id}")
    assert missing_lessons.status_code == 404
    assert "课时" in missing_lessons.json()["detail"]
    assert db_session.scalar(select(func.count()).select_from(SubjectAssistant)) == 0

    assert client.get("/api/learning/start?subject_id=missing").status_code == 404
