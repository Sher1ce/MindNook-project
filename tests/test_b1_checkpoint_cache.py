"""历史检查点缓存应校验、修复并保持已发出的检查点 ID。"""
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from app.models import Course, CourseLesson, LectureBlock, Subject, SubjectAssistant
from app.services.teaching import teaching


LECTURE = "概念说明。\n\n```python\nx = 1\n\nx += 1\n\nprint(x)\n```\n\n结论说明。"
CHECKPOINTS = [
    {"id": "cached-first", "after_paragraph": 1, "prompt": "如何理解这个概念？",
     "expect": "仅服务端可见的概念参考要点", "hint": "观察概念间的联系。"},
    {"id": "cached-last", "after_paragraph": 5, "prompt": "怎样解释这项结论？",
     "expect": "仅服务端可见的结论参考要点", "hint": "比较结论的适用条件。"},
]


@pytest.fixture
def cached_block(db_session, monkeypatch):
    def no_model():
        raise AssertionError("缓存修复不应调用模型")

    monkeypatch.setattr(teaching, "get_llm", no_model)
    subject = Subject(user_id="local", name="缓存校验")
    db_session.add(subject)
    db_session.flush()
    db_session.add(SubjectAssistant(user_id="local", subject_id=subject.id))
    course = Course(user_id="local", subject_id=subject.id, title="缓存课程", total_lessons=1)
    db_session.add(course)
    db_session.flush()
    lesson = CourseLesson(user_id="local", course_id=course.id, title="缓存讲义", order_index=1)
    db_session.add(lesson)
    db_session.flush()
    row = LectureBlock(
        course_id=course.id, lesson_id=lesson.id, title="缓存检查", order_index=0,
        content_md="原文概念说明。\n\n原文结论说明。", teaching_md=LECTURE,
        questions=[{
            "id": "cached-question", "stem": "条件变化是否一定改变对象？",
            "type": "true_false", "answer": "false", "options": [], "difficulty": "medium",
            "reason": "服务端判分依据", "pitfall": "服务端易错点",
            "_teaching": {"depth": "standard", "style": "default", "analogy_hit_version": 1,
                          "used_analogies": [], "checkpoints": deepcopy(CHECKPOINTS)},
        }],
    )
    db_session.add(row)
    db_session.commit()
    return row


def set_checkpoints(db_session, block, checkpoints):
    questions = deepcopy(block.questions)
    questions[0]["_teaching"]["checkpoints"] = checkpoints
    block.questions = questions
    db_session.commit()


def teach(client, block, **kwargs):
    response = client.post(f"/api/learning/blocks/{block.id}/teach", json={
        "depth": "standard", **kwargs,
    })
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("index", [2, 3, 4])
def test_cached_code_checkpoints_move_to_prose_without_changing_ids(
    client, db_session, cached_block, index,
):
    raw = deepcopy(CHECKPOINTS)
    raw[0]["after_paragraph"] = index
    # 缓存未知字段也不能穿透响应或保留为检查点字段。
    raw[0]["answer"] = "不能外泄的答案"
    set_checkpoints(db_session, cached_block, raw)

    result = teach(client, cached_block)
    assert result["cached"] is True and result["degraded"] is False
    assert result["lecture_md"] == LECTURE
    assert [item["after_paragraph"] for item in result["checkpoints"]] == [5, 5]
    assert [item["id"] for item in result["checkpoints"]] == ["cached-first", "cached-last"]
    assert teach(client, cached_block) == result

    db_session.refresh(cached_block)
    stored = teaching.teaching_metadata(cached_block)["checkpoints"]
    assert all(set(item) == {"id", "after_paragraph", "prompt", "expect", "hint"} for item in stored)
    assert [item["expect"] for item in stored] == [item["expect"] for item in CHECKPOINTS]
    assert all(set(item) == {"id", "after_paragraph", "prompt", "hint"}
               for item in result["checkpoints"])
    assert set(result["questions"][0]) == {"id", "stem", "type", "options", "difficulty"}
    for secret in ["仅服务端可见", "服务端判分依据", "服务端易错点", "不能外泄的答案"]:
        assert secret not in str(result)


@pytest.mark.parametrize("invalid", [
    None, {}, "坏缓存", 12, [], [{}], [{}, {}, {}, {}], [None, None], [[], {}],
    [{**item, "after_paragraph": 99} for item in CHECKPOINTS],
    [{**item, "after_paragraph": True} for item in CHECKPOINTS],
    [{**item, "after_paragraph": "1"} for item in CHECKPOINTS],
    [{**item, "expect": None} for item in CHECKPOINTS],
    [{**item, "prompt": []} for item in CHECKPOINTS],
    [{**item, "hint": " "} for item in CHECKPOINTS],
])
def test_invalid_cached_checkpoints_are_rebuilt_and_persisted(
    client, db_session, cached_block, invalid,
):
    set_checkpoints(db_session, cached_block, deepcopy(invalid))
    result = teach(client, cached_block)
    assert result["cached"] is True and result["degraded"] is False
    assert result["lecture_md"] == LECTURE
    assert result["questions"][0]["id"] == "cached-question"
    assert [item["after_paragraph"] for item in result["checkpoints"]] == [1, 5]
    assert len({item["id"] for item in result["checkpoints"]}) == 2
    assert teach(client, cached_block) == result
    db_session.refresh(cached_block)
    stored = teaching.teaching_metadata(cached_block)["checkpoints"]
    assert [teaching.checkpoint_out(item) for item in stored] == result["checkpoints"]
    assert [item["expect"] for item in stored] == ["概念说明。", "结论说明。"]


@pytest.mark.parametrize("invalid_id", [None, "", "  ", 17, {}, [], "cached-first"])
def test_cached_checkpoint_ids_are_unique_strings_and_stable_after_repair(
    client, db_session, cached_block, invalid_id,
):
    raw = deepcopy(CHECKPOINTS)
    raw[1]["id"] = invalid_id
    set_checkpoints(db_session, cached_block, raw)
    first = teach(client, cached_block)
    ids = [item["id"] for item in first["checkpoints"]]
    assert ids[0] == "cached-first"
    assert all(isinstance(value, str) and value.strip() for value in ids)
    assert len(set(ids)) == 2
    assert teach(client, cached_block) == first


def test_cached_checkpoint_id_remains_answerable_after_revalidation(
    client, db_session, cached_block, monkeypatch,
):
    verdict = {"correct": True, "feedback": "理解正确。", "hint": "继续观察结论。"}
    monkeypatch.setattr(teaching, "grade_checkpoint", lambda *args: verdict)
    checkpoint = teach(client, cached_block)["checkpoints"][0]
    path = f"/api/learning/blocks/{cached_block.id}/checkpoint/answer"
    payload = {"checkpoint_id": checkpoint["id"], "answer": "我的推理"}
    first = client.post(path, json=payload)
    assert first.status_code == 200, first.text
    assert teach(client, cached_block)["checkpoints"][0]["id"] == checkpoint["id"]
    repeated = client.post(path, json=payload)
    assert repeated.status_code == 200 and repeated.json() == first.json()


@pytest.mark.parametrize("checkpoints", [None, CHECKPOINTS, [None, None]])
@pytest.mark.parametrize("lecture", ["```python\nx = 1\n```", "```python\nx = 1\n\nx += 1"])
def test_all_code_cached_lecture_degrades_without_500_or_cache_write(
    client, db_session, cached_block, checkpoints, lecture,
):
    cached_block.teaching_md = lecture
    set_checkpoints(db_session, cached_block, deepcopy(checkpoints))
    before = deepcopy(cached_block.questions)
    version = cached_block.version
    result = teach(client, cached_block)
    assert result["degraded"] is True and result["cached"] is False
    assert result["questions"] == [] and len(result["checkpoints"]) == 2
    assert teaching.DEGRADED_NOTICE in result["lecture_md"]
    db_session.refresh(cached_block)
    assert cached_block.teaching_md == lecture
    assert cached_block.questions == before and cached_block.version == version


def test_inactive_style_variant_is_validated_when_reused(client, db_session, cached_block):
    questions = deepcopy(cached_block.questions)
    metadata = questions[0]["_teaching"]
    metadata["style"] = "example_first"
    default_questions = deepcopy(cached_block.questions)
    default_questions[0]["_teaching"]["checkpoints"][0]["after_paragraph"] = 3
    metadata["teaching_variants"] = {
        "standard:default": {"lecture_md": LECTURE, "questions": default_questions},
    }
    cached_block.questions = questions
    db_session.commit()
    result = teach(client, cached_block)
    assert result["style"] == "default" and result["cached"] is True
    assert [item["after_paragraph"] for item in result["checkpoints"]] == [5, 5]
    assert [item["id"] for item in result["checkpoints"]] == ["cached-first", "cached-last"]
    assert teach(client, cached_block) == result


@pytest.mark.parametrize("checkpoints", [None, [None, None], [
    {**CHECKPOINTS[0], "id": None}, {**CHECKPOINTS[1], "id": None},
]])
def test_concurrent_cache_repairs_reuse_first_saved_ids(
    client, db_session, cached_block, monkeypatch, checkpoints,
):
    set_checkpoints(db_session, cached_block, checkpoints)
    barrier = Barrier(2)
    save = teaching._save_teaching_variant

    def save_together(*args, **kwargs):
        # 两个请求都先完成缓存修复，确保各自已生成不同的补齐 ID。
        barrier.wait(timeout=10)
        return save(*args, **kwargs)

    monkeypatch.setattr(teaching, "_save_teaching_variant", save_together)
    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(teach, client, cached_block) for _ in range(2)]
        results = [request.result(timeout=20) for request in requests]
    assert results[0] == results[1]
    db_session.refresh(cached_block)
    stored = teaching.teaching_metadata(cached_block)["checkpoints"]
    assert [teaching.checkpoint_out(item) for item in stored] == results[0]["checkpoints"]
