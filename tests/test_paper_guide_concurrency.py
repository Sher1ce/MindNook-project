"""F1 论文四阶段导读 F01–F07 修复验收：并发生成只计一次费、供应商请求预算、
逐字引用、降级必成、终态拒绝、并发判分版本校验、公开文本内容边界。"""
import json
import threading
import time
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.config import get_settings
from app.llm import FakeLLM, LLMError
from app.models import PaperGuide, PaperAnalysis, new_id, now
from app.services.materials import paper_guide as guide_service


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


def stored_answer(db_session, analysis_id, stage):
    guide = db_session.scalar(select(PaperGuide).where(PaperGuide.analysis_id == analysis_id))
    return guide.result["stages"][stage - 1]["checkpoint"]["answer"]


def make_analysis(db_session, result, title="自定义论文"):
    """绕过上传直接构造八字段分析，用于注入极端输入与伪造模型输出。"""
    record = PaperAnalysis(id=new_id(), user_id="local", document_id=None,
                           title=title, source_url="/api/documents/none/raw",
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


def leaf_fields(result):
    """八字段原始叶节点：非空 quote 必须逐字来自这里的某个连续子串。"""
    return {"research_question": [result["research_question"]],
            "methods": [result["methods"]],
            "data_and_experiments": [result["data_and_experiments"]],
            "main_findings": result["main_findings"],
            "limitations": result["limitations"],
            "reproducibility": result["reproducibility"],
            "glossary": [value for item in result["glossary"] for value in item.values()],
            "key_formulas": [value for item in result["key_formulas"] for value in item.values()]}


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

SAFE_FEEDBACK = "判分依据与参考答案有关，请对照本阶段讲解自查。"


# ---------- F01 并发重复生成：只生成一次、只计一次费 ----------

def test_concurrent_guide_posts_generate_once(client, analysis, db_session,
                                              guide_enabled, monkeypatch):
    original = FakeLLM.chat
    entered = threading.Event()
    release = threading.Event()
    generation_calls = []

    def gated(self, messages, **kwargs):
        if "任务：论文四阶段导读" in messages[0]["content"]:
            generation_calls.append(messages)
            entered.set()
            if not release.wait(timeout=15):
                raise AssertionError("并发测试未按时释放生成调用")
        return original(self, messages, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat", gated)
    path = f"/api/papers/{analysis['id']}/guide"
    results = {}

    def post():
        results[threading.get_ident()] = client.post(path)

    first = threading.Thread(target=post)
    first.start()
    assert entered.wait(timeout=10), "生成调用未开始"
    second = threading.Thread(target=post)
    second.start()
    time.sleep(0.5)  # 让第二个请求进入有界等待
    release.set()
    first.join(timeout=20)
    second.join(timeout=20)
    assert not first.is_alive() and not second.is_alive()
    responses = list(results.values())
    assert len(responses) == 2
    assert all(item.status_code == 201 for item in responses), [item.text for item in responses]
    ids = {item.json()["id"] for item in responses}
    assert len(ids) == 1
    assert len(generation_calls) == 1
    stored = db_session.scalar(select(PaperGuide))
    assert stored.llm_calls == 1
    # 等待方拿到的是同一份防剧透投影
    assert responses[0].json()["stages"][1]["locked"] is True


def test_guide_recovers_expired_generation_placeholder(client, analysis, db_session,
                                                       guide_enabled):
    placeholder = PaperGuide(id=new_id(), user_id="local", analysis_id=analysis["id"],
                             result={"status": "generating"}, degraded=False, llm_calls=0,
                             status="generating",
                             lease_expires_at=now() - timedelta(seconds=5))
    db_session.add(placeholder)
    db_session.commit()
    result = client.post(f"/api/papers/{analysis['id']}/guide")
    assert result.status_code == 201, result.text
    guide = result.json()
    assert guide["degraded"] is False and guide["id"] == placeholder.id
    db_session.expire_all()  # API 在另一会话提交，刷新本地缓存
    stored = db_session.scalar(select(PaperGuide))
    assert stored.status == "ready" and stored.llm_calls == 1


# ---------- F02 供应商请求预算：生成≤2、每次判分≤1 ----------

def test_provider_request_budget_generation_and_grading(client, analysis, db_session,
                                                        guide_enabled, monkeypatch):
    provider_calls = []

    def counting_once(self, messages, **kwargs):
        provider_calls.append(messages)
        kwargs.pop("timeout", None)
        return FakeLLM.chat(self, messages, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat_once", counting_once)
    path = f"/api/papers/{analysis['id']}/guide"
    first = client.post(path)
    assert first.status_code == 201, first.text
    assert len(provider_calls) == 1  # 成功生成：恰 1 次供应商请求
    assert db_session.scalar(select(PaperGuide)).llm_calls == 1
    answer = stored_answer(db_session, analysis["id"], 1)
    wrong = client.post(f"{path}/1/answer", json={"answer": "无关回答"})
    assert wrong.status_code == 200 and wrong.json()["passed"] is False
    assert len(provider_calls) == 2  # 判分恰 1 次
    ok = client.post(f"{path}/1/answer", json={"answer": answer})
    assert ok.status_code == 200 and ok.json()["passed"] is True
    assert len(provider_calls) == 3  # 每次判分恰 1 次


def test_generation_format_errors_stop_at_two_requests_then_degrade(
        client, analysis, db_session, guide_enabled, monkeypatch):
    provider_calls = []

    def broken_once(self, messages, **kwargs):
        provider_calls.append(messages)
        return "{}"

    monkeypatch.setattr(FakeLLM, "chat_once", broken_once)
    result = client.post(f"/api/papers/{analysis['id']}/guide")
    assert result.status_code == 201, result.text
    assert result.json()["degraded"] is True
    assert len(provider_calls) == 2
    assert db_session.scalar(select(PaperGuide)).llm_calls == 2


def test_generation_network_error_bills_once_and_degrades(
        client, analysis, db_session, guide_enabled, monkeypatch):
    provider_calls = []

    def flaky_once(self, messages, **kwargs):
        provider_calls.append(messages)
        raise LLMError("network down")

    monkeypatch.setattr(FakeLLM, "chat_once", flaky_once)
    result = client.post(f"/api/papers/{analysis['id']}/guide")
    assert result.status_code == 201, result.text
    assert result.json()["degraded"] is True
    assert len(provider_calls) == 1
    assert db_session.scalar(select(PaperGuide)).llm_calls == 1


def test_generation_busy_rejection_degrades_without_billing(
        client, analysis, db_session, guide_enabled, monkeypatch):
    def busy(action, timeout):
        raise HTTPException(503, "论文分析服务繁忙，请稍后重试")

    monkeypatch.setattr(guide_service, "bounded_call", busy)
    result = client.post(f"/api/papers/{analysis['id']}/guide")
    assert result.status_code == 201, result.text
    assert result.json()["degraded"] is True
    assert db_session.scalar(select(PaperGuide)).llm_calls == 0  # 未提交请求，不计费


# ---------- F03 逐字校验：改写引用锚回/置 missing，跨元素引用整条剔除，阶段无引用才降级 ----------

