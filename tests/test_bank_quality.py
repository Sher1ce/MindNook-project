"""教域: bank verifier recovery, private-field isolation and grounded fallback."""
from collections import Counter
import json
import logging
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from app import db
from app.models import TeachingSession
from app.services.teaching import session_machine as machine
from test_session_machine import block as block, fake as fake, start


def sequence_checks(fake, monkeypatch, responses):
    original = fake.chat
    pending = iter(responses)

    def chat(messages, **kwargs):
        if "隔离核验" in messages[0]["content"]:
            fake.calls.append(messages)
            result = next(pending)
            if isinstance(result, Exception):
                raise result
            return json.dumps(result) if not isinstance(result, str) else result
        return original(messages, **kwargs)

    monkeypatch.setattr(fake, "chat", chat)


def test_safe_private_answers_keep_model(client, block, fake):
    _, created = start(client, block)
    assert created["bank_quality"] == "model"
    check = next(call for call in fake.calls if "隔离核验" in call[0]["content"])
    payload = json.loads(check[1]["content"])
    assert len(payload["public_prompts"]) == len(payload["private_reference"]) == 14
    assert all("prompt" not in q for q in payload["private_reference"].values())
    assert all(set(q) == {"answer", "explanation", "anchors"} for q in payload["private_reference"].values())
    assert "私有评分对照" in check[0]["content"]
    assert "无答案值的公式符号是正常条件" in check[0]["content"]


def test_unsafe_reasons_target_second_generation(client, block, fake, monkeypatch):
    reason = "cross_question:diagnose:0:teach:0公开题面给出了本题完整结论"
    sequence_checks(fake, monkeypatch, [{"safe": False, "reasons": [reason]}, {"safe": True, "reasons": []}])
    _, created = start(client, block)
    assert created["bank_quality"] == "model"
    generations = [call for call in fake.calls if "冻结题库" in call[0]["content"]]
    assert len(generations) == 2
    assert reason in json.loads(generations[1][1]["content"])["validation_feedback"]


def test_second_unsafe_uses_private_grounded_template(client, block, fake, monkeypatch, caplog):
    monkeypatch.setattr(machine, "_BANK_COUNTS", Counter())
    fake.safe = False
    with caplog.at_level(logging.WARNING):
        _, created = start(client, block)
    assert created["bank_quality"] == "template"
    assert "model_ratio=0.000" in caplog.text and "reason:answer_leak" in caplog.text
    assert "需要隐藏结论" not in caplog.text
    with db.SessionLocal() as session:
        rubric = session.get(TeachingSession, created["session_id"]).rubric
        machine._check_public_surface(rubric["questions"])
        for q in rubric["questions"].values():
            assert len(q["anchors"]) == 3
            assert "赋值只改变" in q["answer"] and "赋值只改变" not in q["prompt"]


@pytest.mark.parametrize("bad", ["not JSON", {"safe": "true", "reasons": []},
    {"safe": 1, "reasons": []}, {"safe": True}, {"safe": True, "reasons": "none"},
    {"safe": False, "reasons": [1]}, {"safe": False, "reasons": []},
    {"safe": True, "reasons": ["contradiction"]}, {"safe": False, "reasons": [" "]},
    TimeoutError("private provider failure")])
def test_verifier_error_retries_same_candidate_as_llm_error(client, block, fake, monkeypatch, caplog, bad):
    sequence_checks(fake, monkeypatch, [bad, {"safe": True, "reasons": []}])
    with caplog.at_level(logging.WARNING):
        _, created = start(client, block)
    assert created["bank_quality"] == "model"
    assert sum("冻结题库" in c[0]["content"] for c in fake.calls) == 1
    assert sum("隔离核验" in c[0]["content"] for c in fake.calls) == 2
    assert "category=llm_error attempt=1" in caplog.text
    assert "private provider failure" not in caplog.text


def test_three_consecutive_unsafe_verdicts_emit_conclusion(client, block, fake, monkeypatch, caplog):
    monkeypatch.setattr(machine, "_BANK_COUNTS", Counter())
    fake.safe = False
    with caplog.at_level(logging.WARNING):
        start(client, block)
        start(client, block)
    assert "N=3 conclusion=repeated_content_rejections_check_generation_and_reasons" in caplog.text


def test_template_filters_markdown_and_prioritizes_action_sentence():
    text = "# 标题\n\n| 名称 | 定义 |\n| --- | --- |\n| 甲 | 乙 |\n```python\n修改代码不应成为正文。\n```\n背景描述只有说明文字。\n改变名字的指向不会修改此前引用的对象。"
    result = machine._template_bank(SimpleNamespace(content_md=text, version=1))
    for q in result["questions"].values():
        assert "讲义第10行" in q["prompt"]
        assert "改变名字" in q["answer"]
        assert "名称 | 定义" not in q["answer"] and "修改代码" not in q["answer"]
        machine.FrozenQuestion.model_validate({"phase": "diagnose", **q})
    machine._check_public_surface(result["questions"])


@pytest.mark.parametrize("source", ["赋值只修改名字指向，不修改原对象", "取绝对值 |x| 后可以比较大小"])
def test_template_plain_body_without_period_or_with_math_pipe_is_usable(source):
    bank = machine._template_bank(SimpleNamespace(content_md=source, version=1))
    assert source in bank["questions"]["diagnose:0"]["answer"]


def test_template_table_without_outer_pipes_does_not_use_header():
    text = "名称 | 定义\n--- | ---\n甲 | 乙\n\n赋值只改变名字指向"
    bank = machine._template_bank(SimpleNamespace(content_md=text, version=1))
    assert "讲义第5行" in bank["questions"]["diagnose:0"]["prompt"]
    assert "名称 | 定义" not in bank["questions"]["diagnose:0"]["answer"]


def test_structure_only_fallback_returns_422_without_partial_session(client, block, fake):
    from app.models import LectureBlock
    with db.SessionLocal() as session:
        session.get(LectureBlock, block["block_id"]).content_md = "# 标题\n| 表头 | 空栏 |\n| --- | --- |\n```\n代码\n```"
        session.commit()
    fake.safe = False
    response = client.post("/api/teaching/sessions", json=block)
    assert response.status_code == 422
    assert response.json()["detail"] == "讲义块缺少可用于出题的正文"
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(TeachingSession)) == 0
