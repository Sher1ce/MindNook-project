"""Beta 1.18 类比双命中与 HTTP 展示，复用既有离线类比测试夹具。"""
from types import SimpleNamespace

import pytest

from app.services.teaching import teaching
from test_teaching_analogy import (
    ANALOGY, LECTURE, QUESTION, add_analogy, block, fake_llm, usage_events,
)


@pytest.mark.parametrize(("lecture", "matched_by"), [
    (LECTURE + "\n\n" + ANALOGY, "verbatim"),
    (LECTURE + "\n\n就像物品上的姓名标签，重新赋值会将它换个位置。", "keyword"),
    (LECTURE, None),
])
def test_http_analogy_hits_and_cache(
        client, db_session, block, fake_llm, add_analogy, lecture, matched_by):
    row = add_analogy()
    fake_llm.payload["lecture_md"] = lecture
    path = f"/api/learning/blocks/{block.id}/teach"
    expected = ([{"id": row.id, "concept": row.concept, "matched_by": matched_by}]
                if matched_by else [])
    for cached in (False, True):
        response = client.post(path, json={"depth": "standard"})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["used_analogies"] == expected
        assert body["cached"] is cached
        assert body["lecture_md"] == lecture
        assert all("answer" not in item for item in body["questions"])
        assert all("expect" not in item for item in body["checkpoints"])
    assert len(fake_llm.calls) == 1
    system = fake_llm.calls[0][0]["content"]
    assert "原样引用该类比的核心句子" in system
    assert "不要改写类比本身" in system
    assert "不相关则不用" in system
    db_session.refresh(block)
    assert teaching.teaching_metadata(block)["used_analogies"] == expected
    assert len(usage_events(db_session)) == bool(matched_by)


def test_http_no_analogies(client, block, fake_llm):
    response = client.post(f"/api/learning/blocks/{block.id}/teach",
                           json={"depth": "standard"})
    assert response.status_code == 200, response.text
    assert response.json()["used_analogies"] == []
    assert "可用类比" not in fake_llm.calls[0][0]["content"]


@pytest.mark.parametrize(("concept", "analogy", "lecture", "matched_by"), [
    ("补码范围计算中最大正数为何要减1",
     "7位能组合2^7=128种状态；从0开始编号发苹果，最后一个人拿到127。",
     "补码的最大正数可以理解为给同学发苹果，从零编号会占用一个名额。", "keyword"),
    ("IEEE 754单精度浮点数结构",
     "32个比特位切成三部分：符号位是帽子，阶码是鞋子，尾数是衣服。",
     "浮点数的符号位就像一顶帽子，阶码就像一双鞋子，尾数就像一件衣服。", "keyword"),
    ("补码", "补码像从零编号发苹果。", "今天我们给同学发苹果，再统计一共发出多少个。", None),
    ("补码", "补码像从零编号发苹果。", "补码能够统一加减运算，最大正数比状态数少一。", None),
    ("IEEE 754单精度浮点数结构",
     "32个比特位切成三部分：符号位是帽子，阶码是鞋子，尾数是衣服。",
     "浮点数分为三个部分，符号位一位，阶码八位，尾数二十三位。", None),
    ("变量", "", LECTURE, None),
    ("变量", "的了是在和与及或等这那", LECTURE, None),
    ("", "从零编号发苹果。", "给同学发苹果，从零开始编号。", None),
    ("数据库", "数据库就像图书馆，索引帮助快速找到书。", "数据库可以想成一座图书馆。", "keyword"),
    ("判断溢出的本质", "想象8位水表，两个大负数相加绝对值超过128，最高位被撑爆。",
     "溢出发生在两个大负数相加绝对值超过128时，应检查最高位。", None),
])
def test_double_hit_requires_both_concept_and_analogy(concept, analogy, lecture, matched_by):
    row = SimpleNamespace(concept=concept, analogy=analogy)
    assert teaching._analogy_match(lecture, row) == matched_by


def test_extracts_two_or_three_distinct_nontrivial_keywords():
    keywords = teaching._analogy_keywords(
        "32个比特位切成三部分：符号位是帽子，阶码是鞋子，尾数是衣服。",
        "IEEE 754单精度浮点数结构",
    )
    assert 2 <= len(keywords) <= 3
    assert len(keywords) == len(set(keywords))
    assert all(len(word) >= 3 for word in keywords)
    assert all(word not in teaching.CHINESE_STOP_WORDS for word in keywords)


@pytest.mark.parametrize("metadata", [None, {"depth": "standard", "used_analogies": []}])
def test_old_cache_backfills_matches_without_model_call(
        client, db_session, block, fake_llm, add_analogy, metadata):
    row = add_analogy()
    block.teaching_md = LECTURE + "\n\n就像物品上的姓名标签，赋值会把它移个位置。"
    block.questions = [dict(QUESTION)]
    if metadata is not None:
        block.questions[0]["_teaching"] = metadata
    db_session.commit()
    for _ in range(2):
        response = client.post(f"/api/learning/blocks/{block.id}/teach",
                               json={"depth": "standard"})
        assert response.status_code == 200, response.text
        assert response.json()["cached"] is True
        assert response.json()["used_analogies"] == [
            {"id": row.id, "concept": row.concept, "matched_by": "keyword"},
        ]
    assert fake_llm.calls == []
    assert len(usage_events(db_session)) == 1


def test_analogy_in_question_only_is_unused(client, block, fake_llm, add_analogy):
    add_analogy()
    fake_llm.payload["questions"][0]["stem"] += ANALOGY
    response = client.post(f"/api/learning/blocks/{block.id}/teach",
                           json={"depth": "standard"})
    assert response.status_code == 200, response.text
    assert response.json()["used_analogies"] == []
