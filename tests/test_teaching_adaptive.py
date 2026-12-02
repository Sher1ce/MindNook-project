"""难度自适应：按学科薄弱点与近期正确率决定讲义配题的难度、题量与反馈。

模型调用全部替换为 FakeAdaptiveLLM，离线测试不访问网络。
"""
import json
from datetime import timedelta

import pytest

from orchestrator_test_helpers import approve_review

from app import db
from app.models import (
    Course, CourseLesson, KnowledgeEvidence, KnowledgePoint, LectureBlock, Subject, now,
)
from app.services.teaching import adaptive, teaching
from app.services.teaching.quiz import Grade

LECTURE = """## 我们先把变量看成标签

我们先不急着背定义，先看一个画面：变量不是装着值的盒子，而是贴在对象上的一张标签。你觉得给同一个名字重新赋值时，是盒子里的东西变了，还是标签换了个位置？

（依据：原文“Python 的变量不是盒子，而是贴在对象上的标签”。）

## 重新绑定是怎么发生的

赋值语句只改变名字指向的对象。把新对象赋给同一个名字，旧对象本身不会改变，只是这个标签不再指向它。所以我们说“重新绑定”，而不是“修改对象”。

一句话小结：先记住标签画面，再用“重新绑定”解释赋值，下一步我们练一道题。
"""

# 故意不带 difficulty，验证服务端会按难度方案补齐每题字段。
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


class FakeAdaptiveLLM:
    def __init__(self):
        self.contents = [json.dumps(TEACHING_PAYLOAD, ensure_ascii=False)]
        self.calls: list[list[dict]] = []

    @approve_review
    def chat(self, messages, json_mode=False, temperature=0.3, max_tokens=2000):
        self.calls.append(messages)
        return self.contents[0]


@pytest.fixture(autouse=True)
def fake_llm(monkeypatch):
    fake = FakeAdaptiveLLM()
    monkeypatch.setattr(teaching, "get_llm", lambda: fake)
    return fake


@pytest.fixture
def setup(db_session):
    subject = Subject(user_id="local", name="Python 入门")
    db_session.add(subject)
    db_session.flush()
    course = Course(user_id="local", subject_id=subject.id, title="红岩 Python",
                    total_lessons=1)
    db_session.add(course)
    db_session.flush()
    lesson = CourseLesson(user_id="local", course_id=course.id, order_index=1,
                          title="变量", content_md=LESSON_MD)
    db_session.add(lesson)
    db_session.commit()
    return {"subject_id": subject.id, "course_id": course.id, "lesson_id": lesson.id}


def make_blocks(client, setup):
    response = client.post(f"/api/courses/{setup['course_id']}/lessons/"
                           f"{setup['lesson_id']}/blocks")
    assert response.status_code == 200, response.text
    return response.json()


def add_points(subject_id, statuses):
    with db.SessionLocal() as session:
        points = []
        for index, status in enumerate(statuses):
            point = KnowledgePoint(user_id="local", subject_id=subject_id,
                                   name=f"知识点{index}", understanding_status=status)
            session.add(point)
            points.append(point)
        session.commit()
        return [point.id for point in points]


def add_evidence(point_ids, verdicts, days_ago=1):
    with db.SessionLocal() as session:
        for index, verdict in enumerate(verdicts):
            session.add(KnowledgeEvidence(
                user_id="local", knowledge_point_id=point_ids[index % len(point_ids)],
                correct=verdict, source="quiz", difficulty="medium",
                created_at=now() - timedelta(days=days_ago),
            ))
        session.commit()


def start(client, setup):
    response = client.get(f"/api/learning/start?subject_id={setup['subject_id']}")
    assert response.status_code == 200, response.text
    return response.json()


def teach(client, block_id):
    return client.post(f"/api/learning/blocks/{block_id}/teach")


def stored_questions(block_id):
    with db.SessionLocal() as session:
        row = session.get(LectureBlock, block_id)
        return [dict(item) for item in (row.questions or [])]


# ---------------------------------------------------------------------------
# 难度判定：薄弱点 → easy；高正确率无薄弱点 → hard；证据不足 → medium
# ---------------------------------------------------------------------------

def test_weak_points_choose_easy_with_fewer_questions(client, setup, fake_llm):
    add_points(setup["subject_id"], ["没接触过", "见过"])
    blocks = make_blocks(client, setup)

    entry = start(client, setup)
    assert entry["difficulty"] == "easy"
    assert [item["difficulty"] for item in entry["blocks"]] == ["easy", "easy"]

    response = teach(client, blocks[0]["id"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["difficulty"] == "easy"
    assert len(body["questions"]) == 1  # easy 只出一道基础题
    assert body["questions"][0]["difficulty"] == "easy"

    stored = stored_questions(blocks[0]["id"])
    assert len(stored) == 1
    assert stored[0]["difficulty"] == "easy"
    assert stored[0]["pitfall"]

    system = fake_llm.calls[0][0]["content"]
    assert "难度：easy" in system
    assert "按 easy 出题，禁止超纲" in system
    assert "2 个没接触过/见过/能跟做的知识点" in system


def test_high_accuracy_without_weak_points_chooses_hard(client, setup, fake_llm):
    point_ids = add_points(setup["subject_id"], ["熟练稳定", "能独立做"])
    add_evidence(point_ids, [True, True, True, True, False])  # 5 题对了 4 题 = 80%
    blocks = make_blocks(client, setup)

    assert start(client, setup)["difficulty"] == "hard"

    response = teach(client, blocks[0]["id"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["difficulty"] == "hard"
    assert len(body["questions"]) == 2
    assert {item["difficulty"] for item in body["questions"]} == {"hard"}
    assert "short_answer" in {item["type"] for item in body["questions"]}

    stored = stored_questions(blocks[0]["id"])
    assert [item["difficulty"] for item in stored] == ["hard", "hard"]
    assert all(item["pitfall"] for item in stored)

    system = fake_llm.calls[0][0]["content"]
    assert "难度：hard" in system
    assert "按 hard 出题，禁止超纲" in system
    assert "正确率 80%" in system


def test_insufficient_evidence_safely_defaults_to_medium(client, setup, fake_llm):
    # 证据为空时不报错，默认 medium。
    blocks = make_blocks(client, setup)
    entry = start(client, setup)
    assert entry["difficulty"] == "medium"
    assert [item["difficulty"] for item in entry["blocks"]] == ["medium", "medium"]
    empty = teach(client, blocks[0]["id"])
    assert empty.status_code == 200, empty.text
    assert empty.json()["difficulty"] == "medium"
    assert all(item["difficulty"] == "medium" for item in empty.json()["questions"])

    # 无薄弱点但只有 2 次证据（低于最小样本），仍保持 medium。
    point_ids = add_points(setup["subject_id"], ["能独立做"])
    add_evidence(point_ids, [True, True])
    assert start(client, setup)["difficulty"] == "medium"


def test_plan_from_state_rule_order_and_aliases():
    weak = adaptive.plan_from_state(weak_points=1, evidence_count=10, accuracy=1.0)
    assert weak.difficulty == "easy" and weak.question_count == 1
    assert weak.hint_level == "high"

    hard = adaptive.plan_from_state(weak_points=0, evidence_count=5, accuracy=0.8)
    assert hard.difficulty == "hard" and hard.question_count == 2
    assert "80%" in hard.reason

    medium = adaptive.plan_from_state(weak_points=0, evidence_count=0, accuracy=None)
    assert medium.difficulty == "medium" and medium.question_count == 2
    assert "暂无近期练习证据" in medium.reason

    assert adaptive.normalize_difficulty("基础") == "easy"
    assert adaptive.normalize_difficulty("HARD") == "hard"
    assert adaptive.normalize_difficulty("unknown") is None


# ---------------------------------------------------------------------------
# 反馈：按难度与是否用提示调整措辞
# ---------------------------------------------------------------------------

def make_question(difficulty, pitfall="忘了先看题干条件"):
    return {"stem": "示例题", "type": "short_answer", "answer": "示例答案",
            "reason": "答出关键要点", "pitfall": pitfall, "difficulty": difficulty}


def test_wrong_feedback_varies_by_difficulty():
    wrong = Grade(False, 0.0, "")
    easy = teaching.teaching_feedback(make_question("easy"), wrong,
                                      difficulty="easy", block_title="变量是标签")
    assert "别急" in easy and "基础题" in easy
    assert "忘了先看题干条件" in easy
    assert "回看" not in easy and "思路" not in easy
    assert "答案" not in easy.replace("答案还不对", "")  # 不直接泄答案

    medium = teaching.teaching_feedback(make_question("medium"), wrong,
                                        difficulty="medium", block_title="变量是标签")
    assert "答案还不对" in medium and "忘了先看题干条件" in medium
    assert "回看" not in medium

    hard = teaching.teaching_feedback(make_question("hard"), wrong,
                                      difficulty="hard", block_title="变量是标签")
    assert "思路" in hard and "回看" in hard and "变量是标签" in hard
    assert "忘了先看题干条件" in hard

    hinted = teaching.teaching_feedback(make_question("easy"), wrong,
                                        difficulty="easy", used_hint=True)
    assert "提示已经看过了" in hinted


def test_correct_feedback_gives_next_step_and_counts_hints():
    right = Grade(True, 1.0, "")
    easy = teaching.teaching_feedback(make_question("easy"), right, difficulty="easy")
    assert easy.startswith("回答正确") and "下一步" in easy and "中等难度" in easy

    medium = teaching.teaching_feedback(make_question("medium"), right, difficulty="medium")
    assert "下一步" in medium and "继续下一块" in medium

    hard = teaching.teaching_feedback(make_question("hard"), right, difficulty="hard")
    assert "下一步" in hard and "复习" in hard

    hinted = teaching.teaching_feedback(make_question("hard"), right,
                                        difficulty="hard", used_hint=True)
    assert "借助提示" in hinted


def test_submit_uses_question_difficulty_for_hard_feedback(client, setup):
    point_ids = add_points(setup["subject_id"], ["熟练稳定"])
    add_evidence(point_ids, [True, True, True])
    blocks = make_blocks(client, setup)
    assert teach(client, blocks[0]["id"]).status_code == 200
    stored = stored_questions(blocks[0]["id"])
    objective = next(item for item in stored if item["type"] == "single_choice")
    wrong_key = next(item["key"] for item in objective["options"]
                     if item["key"] != objective["answer"])

    response = client.post(f"/api/learning/blocks/{blocks[0]['id']}/submit", json={
        "answer": wrong_key, "question_id": objective["id"],
    })
    assert response.status_code == 200, response.text
    feedback = response.json()["feedback"]
    assert "思路" in feedback and "回看" in feedback
    assert blocks[0]["title"] in feedback
    assert "参考答案" not in feedback
