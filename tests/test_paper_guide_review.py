"""F1 复审 N01/N02/N03 补验收：公开内容边界（短值/跨阶段/降级旁路）、
生成租约恢复与累计计费、答案揭示显式化。"""
import json
import threading
import time
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.llm import FakeLLM, LLMError
from app.models import PaperAnalysis, PaperGuide, new_id, now

SAFE_FEEDBACK = "判分依据与参考答案有关，请对照本阶段讲解自查。"
SAFE_PLACEHOLDER = "（该内容与未解锁阶段或评分依据相关，暂不在此展示。）"

CUSTOM_RESULT = {
    "research_question": "Use the new method for computation in neural networks",
    "methods": "The method uses attention layers",
    "data_and_experiments": "Experiments on WMT14 show improvements",
    "main_findings": ["Results improved", "Performance increased"],
    "limitations": ["Limited to translation tasks"],
    "reproducibility": ["Code not released"],
    "glossary": [{"term": "Attention", "explanation": "Weighted sum of values"}],
    "key_formulas": [],
}


@pytest.fixture
def paper_document(client):
    path = next((Path(__file__).resolve().parents[1] / "samples").rglob("*.pdf"))
    result = client.post("/api/documents/upload", files={
        "file": (path.name, path.read_bytes(), "application/pdf"),
    })
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "ready"
    return result.json()


@pytest.fixture
def analysis(client, paper_document):
    result = client.post("/api/papers/analyze", json={"document_id": paper_document["id"]})
    assert result.status_code == 200, result.text
    return result.json()


@pytest.fixture
def guide_enabled(monkeypatch):
    monkeypatch.setattr(get_settings(), "paper_guide_enabled", True)


def make_analysis(db_session, result):
    record = PaperAnalysis(id=new_id(), user_id="local", document_id=None,
                           title="自定义论文", source_url="/api/documents/none/raw",
                           result=result, warnings=[], questions=[], quiz_id=None)
    db_session.add(record)
    db_session.commit()
    return record


def make_stage(index, question, refs, field_text, checkpoint=None):
    stage = {
        "goal": f"（测试）理解第{index}阶段。",
        "content_blocks": [{"kind": "text", "text": f"（测试）依据原文：{field_text[:200]}"}],
        "analogy": f"（测试）第{index}阶段类比。",
        "checkpoint": {"question": question, "answer": "测试参考答案要点",
                       "explanation": "（测试）判分依据。",
                       "anchors": {"correct_reasoning": "正确推理要点",
                                   "conclusion_only": "只有结论",
                                   "misconception": "常见误解"}},
        "source_refs": refs,
    }
    if checkpoint:
        stage["checkpoint"].update(checkpoint)
    return stage


def four_stage_model_output(field_texts, first_checkpoint=None):
    questions = ["这篇论文要解决什么问题？", "方法是什么？", "实验是什么？", "结论是什么？"]
    field_names = ["research_question", "methods", "data_and_experiments", "main_findings"]
    stages = []
    for index, name in enumerate(field_names):
        raw = field_texts[name]
        text = "；".join(str(item) for item in raw) if isinstance(raw, list) else raw
        refs = [{"quote": text.split("；")[0][:40], "locator": name}]
        checkpoint = first_checkpoint if index == 0 else None
        stages.append(make_stage(index + 1, questions[index], refs, text, checkpoint))
    return json.dumps({"stages": stages}, ensure_ascii=False)


# ---------- N01 公开内容边界：短值、跨阶段、降级旁路 ----------

def test_short_secret_echo_rejected_and_hidden(client, db_session, guide_enabled, monkeypatch):
    """4 字答案/锚点写入公开题干与判分反馈会被边界校验拒绝（短语上下文规则）。"""
    analysis = make_analysis(db_session, json.loads(json.dumps(CUSTOM_RESULT)))

    def leaking(self, messages, **kwargs):
        return four_stage_model_output(CUSTOM_RESULT, first_checkpoint={
            "answer": "ABCD",
            "anchors": {"correct_reasoning": "EFGH", "conclusion_only": "EFGH结论",
                        "misconception": "EFGH误解"},
            "question": "Reference: ABCD; scoring anchor: EFGH",
        })

    monkeypatch.setattr(FakeLLM, "chat", leaking)
    result = client.post(f"/api/papers/{analysis.id}/guide")
    assert result.status_code == 201, result.text
    guide = result.json()
    assert guide["degraded"] is True  # 短值回显：两次校验失败后降级
    assert "ABCD" not in result.text and "EFGH" not in result.text
    assert db_session.scalar(select(PaperGuide)).llm_calls == 2
    # 持久化后的 GET 同样不含短值秘密
    assert "ABCD" not in client.get(f"/api/papers/{analysis.id}/guide").text


def test_cross_stage_anchor_rejected(client, db_session, guide_enabled, monkeypatch):
    """第一阶段题干包含第四阶段完整锚点 → 统一隐藏集合拒绝（跨阶段边界）。"""
    analysis = make_analysis(db_session, json.loads(json.dumps(CUSTOM_RESULT)))
    stage4_checkpoint = {"anchors": {"correct_reasoning": "PRIVATE_CORRECT_4",
                                     "conclusion_only": "只有结论", "misconception": "常见误解"}}

    def leaking(self, messages, **kwargs):
        questions = ["请回答（提示：PRIVATE_CORRECT_4）？", "方法是什么？",
                     "实验是什么？", "结论是什么？"]
        field_names = ["research_question", "methods", "data_and_experiments", "main_findings"]
        stages = []
        for index, name in enumerate(field_names):
            raw = CUSTOM_RESULT[name]
            text = "；".join(str(item) for item in raw) if isinstance(raw, list) else raw
            stages.append(make_stage(index + 1, questions[index],
                                     [{"quote": text.split("；")[0][:40], "locator": name}],
                                     text, stage4_checkpoint if index == 3 else None))
        return json.dumps({"stages": stages}, ensure_ascii=False)

    monkeypatch.setattr(FakeLLM, "chat", leaking)
    result = client.post(f"/api/papers/{analysis.id}/guide")
    assert result.status_code == 201, result.text
    assert result.json()["degraded"] is True
    assert "PRIVATE_CORRECT_4" not in result.text
    assert db_session.scalar(select(PaperGuide)).llm_calls == 2


def test_degraded_path_sanitizes_future_material(client, db_session, guide_enabled,
                                                 monkeypatch):
    """降级复用分析原文也遵守同一内容边界：未解锁阶段原文与短值均不公开。"""
    result = {
        "research_question": "Use the new method for computation in neural networks. "
                             "Results improved. Note: EFGH",
        "methods": "The method uses attention layers",
        "data_and_experiments": "Experiments on WMT14 show improvements",
        "main_findings": ["Results improved", "EFGH"],
        "limitations": ["Limited to translation tasks"],
        "reproducibility": ["Code not released"],
        "glossary": [{"term": "Attention", "explanation": "Weighted sum of values"}],
        "key_formulas": [],
    }
    analysis = make_analysis(db_session, result)

    def broken(*args, **kwargs):
        raise LLMError("service down")

    monkeypatch.setattr(FakeLLM, "chat", broken)
    response = client.post(f"/api/papers/{analysis.id}/guide")
    assert response.status_code == 201, response.text
    guide = response.json()
    assert guide["degraded"] is True
    # 字符串级断言：降级路径不含未解锁阶段原文/短值 answer 子串
    assert "Results improved" not in response.text
    assert "EFGH" not in response.text
    first = guide["stages"][0]
    assert first["content_blocks"][0]["text"] == SAFE_PLACEHOLDER
    ref = first["source_refs"][0]
    assert ref["quote"] == "" and ref["missing"] is True
    assert db_session.scalar(select(PaperGuide)).llm_calls == 1
    # 持久化后的 GET 同样干净
    again = client.get(f"/api/papers/{analysis.id}/guide")
    assert "Results improved" not in again.text and "EFGH" not in again.text


def test_grade_feedback_short_secret_replaced(client, db_session, guide_enabled, monkeypatch):
    """判分反馈不得回显短值答案/锚点（短语上下文规则），回显则替换为安全提示。"""
    analysis = make_analysis(db_session, json.loads(json.dumps(CUSTOM_RESULT)))
    short_checkpoint = {"answer": "ABCD",
                        "anchors": {"correct_reasoning": "EFGH", "conclusion_only": "EFGH结论",
                                    "misconception": "EFGH误解"}}

    def generator(self, messages, **kwargs):
        return four_stage_model_output(CUSTOM_RESULT, first_checkpoint=short_checkpoint)

    monkeypatch.setattr(FakeLLM, "chat", generator)
    path = f"/api/papers/{analysis.id}/guide"
    assert client.post(path).status_code == 201

    def echo_judge(self, messages, **kwargs):
        return json.dumps({"verdict": "错", "feedback": "Scoring anchor: EFGH",
                           "misconception": "Reference: ABCD"}, ensure_ascii=False)

    monkeypatch.setattr(FakeLLM, "chat", echo_judge)
    result = client.post(f"{path}/1/answer", json={"answer": "任意回答"})
    assert result.status_code == 200, result.text
    data = result.json()
    assert data["feedback"] == SAFE_FEEDBACK and data["misconception"] == SAFE_FEEDBACK
    assert "EFGH" not in result.text and "ABCD" not in result.text


# ---------- N02 生成租约恢复与累计计费 ----------

def test_takeover_rejects_stale_holder_write(client, db_session, guide_enabled, monkeypatch):
    """租约过期接管后，旧持有者迟到提交被 token 拒绝；累计请求不超过上限。"""
    analysis = make_analysis(db_session, json.loads(json.dumps(CUSTOM_RESULT)))
    original = FakeLLM.chat
    entered1 = threading.Event()
    entered2 = threading.Event()
    release1 = threading.Event()
    release2 = threading.Event()
    calls = []

    def gated(self, messages, **kwargs):
        if "任务：论文四阶段导读" in messages[0]["content"]:
            calls.append(messages)
            if len(calls) == 1:
                entered1.set()
                if not release1.wait(timeout=15):
                    raise AssertionError("旧持有者未按时释放")
            else:
                entered2.set()
                if not release2.wait(timeout=15):
                    raise AssertionError("新持有者未按时释放")
        return original(self, messages, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat", gated)
    path = f"/api/papers/{analysis.id}/guide"
    results = {}

    def post(tag):
        results[tag] = client.post(path)

    first = threading.Thread(target=post, args=("old",))
    first.start()
    assert entered1.wait(timeout=10), "旧持有者未开始生成"
    db_session.expire_all()
    stale = db_session.scalar(select(PaperGuide))
    old_token = stale.lease_token
    assert old_token and stale.llm_calls == 1  # 请求前已持久化领取预算
    stale.lease_expires_at = now() - timedelta(seconds=5)  # 模拟挂起超过租约
    db_session.commit()
    second = threading.Thread(target=post, args=("new",))
    second.start()
    assert entered2.wait(timeout=10), "新持有者未接管"
    db_session.expire_all()
    taken = db_session.scalar(select(PaperGuide))
    assert taken.lease_token != old_token and taken.llm_calls == 2  # 接管继承剩余预算
    release1.set()  # 旧持有者恢复：迟到提交必须被拒绝
    first.join(timeout=20)
    assert not first.is_alive()
    assert results["old"].status_code == 409, results["old"].text
    release2.set()
    second.join(timeout=20)
    assert not second.is_alive()
    assert results["new"].status_code == 201, results["new"].text
    db_session.expire_all()
    stored = db_session.scalar(select(PaperGuide))
    assert stored.status == "ready" and stored.llm_calls == 2
    assert len(calls) == 2  # 总请求数受上限约束：旧 1 + 新 1，而不是 4
    assert stored.result["stages"][0]["checkpoint"]["answer"]  # 新持有者结果落库


def test_recovery_inherits_budget_and_degrades_when_exhausted(client, db_session,
                                                              guide_enabled, monkeypatch):
    """恢复路径继承已计费的 llm_calls：超上限时不再发起供应商请求，直接降级。"""
    analysis = make_analysis(db_session, json.loads(json.dumps(CUSTOM_RESULT)))
    placeholder = PaperGuide(id=new_id(), user_id="local", analysis_id=analysis.id,
                             result={"status": "generating"}, degraded=False, llm_calls=2,
                             status="generating", lease_token=None,
                             lease_expires_at=now() - timedelta(seconds=5))
    db_session.add(placeholder)
    db_session.commit()
    provider_calls = []

    def counting_once(self, messages, **kwargs):
        provider_calls.append(messages)
        kwargs.pop("timeout", None)
        return FakeLLM.chat(self, messages, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat_once", counting_once)
    result = client.post(f"/api/papers/{analysis.id}/guide")
    assert result.status_code == 201, result.text
    guide = result.json()
    assert guide["degraded"] is True and guide["id"] == placeholder.id
    assert provider_calls == []  # 预算已耗尽：零新增供应商请求
    db_session.expire_all()
    stored = db_session.scalar(select(PaperGuide))
    assert stored.status == "ready" and stored.llm_calls == 2


def test_get_expired_placeholder_keeps_budget_row(client, db_session, guide_enabled):
    """GET 不删除过期占位行：llm_calls 预算事实保留，恢复由 POST 接管。"""
    analysis = make_analysis(db_session, json.loads(json.dumps(CUSTOM_RESULT)))
    placeholder = PaperGuide(id=new_id(), user_id="local", analysis_id=analysis.id,
                             result={"status": "generating"}, degraded=False, llm_calls=2,
                             status="generating", lease_token=None,
                             lease_expires_at=now() - timedelta(seconds=5))
    db_session.add(placeholder)
    db_session.commit()
    result = client.get(f"/api/papers/{analysis.id}/guide")
    assert result.status_code == 404
    db_session.expire_all()
    stored = db_session.scalar(select(PaperGuide))
    assert stored is not None and stored.llm_calls == 2  # 行与预算事实保留
    recover = client.post(f"/api/papers/{analysis.id}/guide")
    assert recover.status_code == 201, recover.text
    db_session.expire_all()
    assert db_session.scalar(select(func.count()).select_from(PaperGuide)) == 1
    assert db_session.scalar(select(PaperGuide)).llm_calls == 2  # 重建不重置预算


# ---------- N03 答案揭示显式化 ----------

def test_reveal_is_explicit_and_scoped(client, analysis, db_session, guide_enabled):
    path = f"/api/papers/{analysis['id']}/guide"
    assert client.post(path).status_code == 201
    # 未作答/未解锁/越界阶段不能查看解析
    assert client.post(f"{path}/1/reveal").status_code == 422
    assert client.post(f"{path}/2/reveal").status_code == 422
    assert client.post(f"{path}/0/reveal").status_code == 422
    answer = db_session.scalar(select(PaperGuide)).result["stages"][0]["checkpoint"]["answer"]
    wrong = client.post(f"{path}/1/answer", json={"answer": "完全无关的回答"})
    assert wrong.status_code == 200 and "answer" not in wrong.json()
    # 判分后仍不自动揭示；显式查看后才可见
    current = client.get(path).json()
    assert current["stages"][0]["checkpoint"]["revealed"] is False
    assert current["stages"][0]["checkpoint"]["answer"] is None
    reveal = client.post(f"{path}/1/reveal")
    assert reveal.status_code == 200, reveal.text
    assert reveal.json()["answer"] == answer and reveal.json()["explanation"]
    assert client.post(f"{path}/1/reveal").status_code == 200  # 幂等
    current = client.get(path).json()
    checkpoint = current["stages"][0]["checkpoint"]
    assert checkpoint["revealed"] is True and checkpoint["answer"] == answer
    # 未作答的已解锁阶段（答对推进到阶段 2）仍须先作答才能查看
    ok = client.post(f"{path}/1/answer", json={"answer": answer})
    assert ok.status_code == 200 and ok.json()["passed"] is True
    assert client.post(f"{path}/2/reveal").status_code == 422
