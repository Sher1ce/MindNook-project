from datetime import datetime, timedelta

import pytest

from app.models import Analogy, Course, CourseLesson, KnowledgePoint, LearningEvent, LectureBlock, Subject


STAMP = datetime(2026, 11, 2, 3)


@pytest.fixture
def plus_data(db_session):
    subject = Subject(name="报告增强")
    db_session.add(subject)
    db_session.flush()
    course = Course(subject_id=subject.id, title="基础课程")
    db_session.add(course)
    db_session.flush()
    lesson = CourseLesson(course_id=course.id, title="基础课时")
    db_session.add(lesson)
    db_session.flush()
    blocks = [LectureBlock(course_id=course.id, lesson_id=lesson.id, order_index=index, title=f"讲义{index}")
              for index in range(3)]
    db_session.add_all(blocks)
    db_session.commit()
    return subject, blocks


def add_event(db, subject, kind, **values):
    event = LearningEvent(subject_id=subject.id, kind=kind, created_at=values.pop("created_at", STAMP), **values)
    db.add(event)
    return event


def get_markdown(client, subject):
    response = client.get("/api/learning/report", params={
        "subject_id": subject.id, "since": "2026-11-01", "until": "2026-11-09",
    })
    assert response.status_code == 200, response.text
    return response.json()["markdown"]


def section(markdown, title):
    return markdown.split(f"## {title}\n", 1)[1].split("\n## ", 1)[0].strip()


def test_plus_counts_distinct_lecture_blocks_and_graded_checks(client, db_session, plus_data):
    subject, blocks = plus_data
    for block in (blocks[0], blocks[0], blocks[1]):
        add_event(db_session, subject, "lecture", block_id=block.id)
    add_event(db_session, subject, "lecture")  # 无 block_id 的事件不虚增讲义块。
    add_event(db_session, subject, "practice", block_id=blocks[2].id, correct=True)
    for correct in (True, True, False, None):
        add_event(db_session, subject, "check", correct=correct)
    for correct in (False, None):
        add_event(db_session, subject, "retention", correct=correct)
    # 汇总覆盖整个时间段，不受时间线仅展示最近 30 条的限制。
    for index in range(31):
        add_event(db_session, subject, "note", created_at=STAMP + timedelta(minutes=index + 1))
    db_session.commit()
    markdown = get_markdown(client, subject)
    checks = section(markdown, "讲解与理解检查")
    assert "讲义块数：2 个" in checks
    assert "理解检查：4 次，通过率：66.7%" in checks
    assert "复测：2 次，通过率：0%" in checks
    assert "未判定不计入分母" in checks
    assert "类比使用次数：0 次" in section(markdown, "类比使用")
    assert "复测通过率偏低" in section(markdown, "学习节奏建议")
    assert get_markdown(client, subject) == markdown


def test_plus_empty_copy_and_original_section_order(client, plus_data):
    subject, _ = plus_data
    markdown = get_markdown(client, subject)
    headings = [line[3:] for line in markdown.splitlines() if line.startswith("## ")]
    assert headings == ["概览", "知识点变化", "薄弱点", "练习记录", "讲解与理解检查", "类比使用",
                        "学习节奏建议", "学习事件时间线", "归纳师笔记", "下一步建议"]
    checks = section(markdown, "讲解与理解检查")
    assert "讲义块数：暂无" in checks
    assert "理解检查：暂无，通过率：暂无" in checks
    assert "复测：暂无，通过率：暂无" in checks
    analogies = section(markdown, "类比使用")
    assert "类比使用次数：0 次" in analogies
    assert "暂无。" in analogies
    advice = section(markdown, "学习节奏建议")
    assert len([line for line in advice.splitlines() if line.startswith("- ")]) == 2
    assert "建议每天先学习一个讲义块" in advice
    assert "本期暂无复测记录" in advice
    assert "通过率偏低" not in advice


def test_plus_analogy_usage_groups_concepts_and_lists_only_top_three(client, db_session, plus_data):
    subject, _ = plus_data
    rows = [Analogy(subject_id=subject.id, concept=concept, analogy=f"生活类比{index}")
            for index, concept in enumerate(("A|变量", "A|变量", "B对象", "C循环", "D分支"))]
    db_session.add_all(rows)
    db_session.flush()
    for row, count in zip(rows, (2, 2, 3, 2, 2)):
        for _ in range(count):
            add_event(db_session, subject, "note", detail={"analogy_id": row.id})
    add_event(db_session, subject, "note", detail={})
    add_event(db_session, subject, "note", detail=None)
    add_event(db_session, subject, "lecture", detail={"analogy_id": rows[2].id})
    db_session.commit()
    analogies = section(get_markdown(client, subject), "类比使用")
    assert "类比使用次数：11 次" in analogies
    assert [line for line in analogies.splitlines() if line.startswith("- ")] == [
        r"- A\|变量：4 次。", "- B对象：3 次。", "- C循环：2 次。",
    ]
    assert "D分支" not in analogies


def test_plus_deleted_or_invalid_analogy_ids_still_count_without_inventing_concepts(client, db_session, plus_data):
    subject, _ = plus_data
    deleted = Analogy(subject_id=subject.id, concept="已删除概念", analogy="已删除类比")
    db_session.add(deleted)
    db_session.flush()
    for identifier in (deleted.id, "missing", None, ["legacy"]):
        add_event(db_session, subject, "note", detail={"analogy_id": identifier})
    db_session.delete(deleted)
    db_session.commit()
    analogies = section(get_markdown(client, subject), "类比使用")
    assert "类比使用次数：4 次" in analogies
    assert "暂无。" in analogies
    assert "已删除概念" not in analogies


def test_plus_isolates_event_users_subjects_and_analogy_ownership(client, db_session, plus_data):
    subject, blocks = plus_data
    other = Subject(name="其他学科")
    db_session.add(other)
    db_session.flush()
    private = Analogy(user_id="intruder", subject_id=subject.id, concept="私有概念", analogy="私有类比")
    unrelated = Analogy(subject_id=other.id, concept="跨学科概念", analogy="跨学科类比")
    db_session.add_all([private, unrelated])
    db_session.flush()
    # 本用户事件即使引用了其他人的类比，也不能从关联查询泄漏概念。
    for row in (private, unrelated):
        add_event(db_session, subject, "note", detail={"analogy_id": row.id})
    db_session.commit()
    baseline = get_markdown(client, subject)
    for owner, target in (("intruder", subject), ("local", other)):
        for kind in ("lecture", "check", "retention", "note"):
            add_event(db_session, target, kind, user_id=owner, block_id=blocks[0].id,
                      correct=False, detail={"analogy_id": private.id, "text": "私有事件"})
        db_session.add(KnowledgePoint(user_id=owner, subject_id=target.id, name="私有薄弱点",
                                      understanding_status="未接触"))
    db_session.commit()
    markdown = get_markdown(client, subject)
    assert markdown == baseline
    for secret in ("私有概念", "跨学科概念", "私有事件", "私有薄弱点"):
        assert secret not in markdown


def test_plus_uses_inclusive_beijing_days_and_exclusive_end(client, db_session, plus_data):
    subject, blocks = plus_data
    analogy = Analogy(subject_id=subject.id, concept="边界概念", analogy="边界类比")
    db_session.add(analogy)
    db_session.flush()
    start = datetime(2026, 10, 31, 16)
    end = datetime(2026, 11, 9, 16)
    for stamp, correct in ((start - timedelta(microseconds=1), False), (start, True),
                           (end - timedelta(microseconds=1), True), (end, False)):
        for kind in ("lecture", "check", "retention", "note"):
            add_event(db_session, subject, kind, created_at=stamp, correct=correct,
                      block_id=blocks[0 if correct else 1].id, detail={"analogy_id": analogy.id})
    db_session.commit()
    markdown = get_markdown(client, subject)
    checks = section(markdown, "讲解与理解检查")
    assert "讲义块数：1 个" in checks
    assert "理解检查：2 次，通过率：100%" in checks
    assert "复测：2 次，通过率：100%" in checks
    assert "类比使用次数：2 次" in section(markdown, "类比使用")


@pytest.mark.parametrize("check_results,retention_results,has_weak,has_analogy,expected", [
    ([False, True, False], [False], True, False, ("理解检查通过率偏低", "优先复习「变量」", "复测通过率偏低")),
    ([True], [True], True, False, ("优先复习「变量」", "生活类比")),
    ([], [], False, False, ("已有讲义学习记录", "安排隔日复测")),
    ([None], [None], False, False, ("理解检查尚无判定结果", "复测尚无判定结果")),
    ([True], [True], False, True, ("理解检查通过率较稳", "复用常用类比")),
    ([True, True, True, False, False], [True], False, False, ("理解检查通过率较稳", "生活类比")),
])
def test_plus_generates_two_actionable_pacing_suggestions(
    client, db_session, plus_data, check_results, retention_results, has_weak, has_analogy, expected,
):
    subject, blocks = plus_data
    add_event(db_session, subject, "lecture", block_id=blocks[0].id)
    for kind, results in (("check", check_results), ("retention", retention_results)):
        for correct in results:
            add_event(db_session, subject, kind, correct=correct)
    if has_weak:
        db_session.add(KnowledgePoint(subject_id=subject.id, name="变量", understanding_status="初步理解"))
    if has_analogy:
        analogy = Analogy(subject_id=subject.id, concept="变量", analogy="标签")
        db_session.add(analogy)
        db_session.flush()
        add_event(db_session, subject, "note", detail={"analogy_id": analogy.id})
    db_session.commit()
    markdown = get_markdown(client, subject)
    advice = section(markdown, "学习节奏建议")
    assert len([line for line in advice.splitlines() if line.startswith("- ")]) == 2
    for text in expected:
        assert text in advice
    if check_results and all(result is None for result in check_results):
        assert "理解检查：1 次，通过率：暂无" in section(markdown, "讲解与理解检查")
        assert "复测：1 次，通过率：暂无" in section(markdown, "讲解与理解检查")
        assert "通过率偏低" not in advice
