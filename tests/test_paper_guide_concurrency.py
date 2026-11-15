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
from app.services import paper_guide as guide_service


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


# ---------- F03 逐字校验：改写/跨元素引用被拒并降级 ----------

def test_guide_rejects_rewritten_and_cross_element_quotes(client, db_session,
                                                          guide_enabled, monkeypatch):
    analysis = make_analysis(db_session, json.loads(json.dumps(CUSTOM_RESULT)))

    def fabricated(self, messages, **kwargs):
        return json.dumps({"stages": [
            make_stage(1, "这篇论文要解决什么问题？",
                       [{"quote": "Use, the! new method", "locator": "research_question"}],
                       CUSTOM_RESULT["research_question"]),
            make_stage(2, "方法是什么？",
                       [{"quote": "The method uses attention", "locator": "methods"}],
                       CUSTOM_RESULT["methods"]),
            make_stage(3, "实验是什么？",
                       [{"quote": "Experiments on WMT14", "locator": "data_and_experiments"}],
                       CUSTOM_RESULT["data_and_experiments"]),
            make_stage(4, "结论是什么？",
                       [{"quote": "improvedPerformance", "locator": "main_findings"}],
                       "Results improved；Performance increased"),
        ]}, ensure_ascii=False)

    monkeypatch.setattr(FakeLLM, "chat_once", fabricated)
    result = client.post(f"/api/papers/{analysis.id}/guide")
    assert result.status_code == 201, result.text
    assert result.json()["degraded"] is True  # 两次校验失败后降级
    stored = db_session.scalar(select(PaperGuide))
    assert stored.llm_calls == 2
    # 降级引用逐字回查：必须是叶节点的连续子串
    stage1_ref = stored.result["stages"][0]["source_refs"][0]
    assert stage1_ref["quote"] in analysis.result["research_question"]
    stage4_ref = stored.result["stages"][3]["source_refs"][0]
    assert stage4_ref["quote"] in ("Results improved", "Performance increased")
    assert not any(ref["locator"] == "main_findings"
                   for ref in stored.result["stages"][0]["source_refs"])


def test_guide_accepts_verbatim_quotes(client, db_session, guide_enabled, monkeypatch):
    analysis = make_analysis(db_session, json.loads(json.dumps(CUSTOM_RESULT)))

    def verbatim(self, messages, **kwargs):
        return json.dumps({"stages": [
            make_stage(1, "这篇论文要解决什么问题？",
                       [{"quote": "Use the new method for computation",
                         "locator": "research_question"}],
                       CUSTOM_RESULT["research_question"]),
            make_stage(2, "方法是什么？",
                       [{"quote": "The method uses attention layers", "locator": "methods"}],
                       CUSTOM_RESULT["methods"]),
            make_stage(3, "实验是什么？",
                       [{"quote": "Experiments on WMT14 show improvements",
                         "locator": "data_and_experiments"}],
                       CUSTOM_RESULT["data_and_experiments"]),
            make_stage(4, "结论是什么？",
                       [{"quote": "Results improved", "locator": "main_findings"}],
                       "Results improved；Performance increased"),
        ]}, ensure_ascii=False)

    monkeypatch.setattr(FakeLLM, "chat", verbatim)
    result = client.post(f"/api/papers/{analysis.id}/guide")
    assert result.status_code == 201, result.text
    guide = result.json()
    assert guide["degraded"] is False  # 真实连续引文被接受
    assert guide["stages"][0]["source_refs"][0]["quote"] == "Use the new method for computation"


# ---------- F04 降级路径自身必须成功 ----------

def test_fallback_handles_max_formulas_and_long_fields(client, db_session, guide_enabled,
                                                       monkeypatch):
    result = {
        "research_question": "研究问题。" * 2000,
        "methods": "方法说明。" * 1000,
        "data_and_experiments": "数据与实验设置。",
        "main_findings": [f"结论 {index}。" * 500 for index in range(5)],
        "limitations": ["局限说明。" * 800],
        "reproducibility": ["可复现信息。"],
        "glossary": [{"term": f"术语{index}", "explanation": "解释。" * 1500}
                     for index in range(6)],
        "key_formulas": [{"formula": f"f_{index} = x + {index}", "explanation": "含义",
                          "variables": "x"} for index in range(20)],
    }
    analysis = make_analysis(db_session, result)

    def broken(*args, **kwargs):
        raise LLMError("service down")

    monkeypatch.setattr(FakeLLM, "chat", broken)
    response = client.post(f"/api/papers/{analysis.id}/guide")
    assert response.status_code == 201, response.text
    guide = response.json()
    assert guide["degraded"] is True
    first = guide["stages"][0]
    assert first["locked"] is False
    assert 1 <= len(first["content_blocks"]) <= 16
    assert all(0 < len(block["text"]) <= 12000 for block in first["content_blocks"])
    ref = first["source_refs"][0]
    assert ref["quote"] in result["research_question"] and len(ref["quote"]) <= 120
    # 20 条公式在块预算内合并，并给出截断提示
    stored = db_session.scalar(select(PaperGuide)).result
    stage2 = stored["stages"][1]
    assert 2 <= len(stage2["content_blocks"]) <= 16
    assert all(len(block["text"]) <= 12000 for block in stage2["content_blocks"])
    assert any("公式未展示" in block["text"] for block in stage2["content_blocks"])
    assert stage2["source_refs"][0]["quote"] in result["methods"]


@pytest.mark.parametrize("bad_output", ["", None, "{}", '{"stages": []}', "not json"])
def test_fallback_never_raises_on_bad_model_outputs(client, db_session, guide_enabled,
                                                    monkeypatch, bad_output):
    analysis = make_analysis(db_session, json.loads(json.dumps(CUSTOM_RESULT)))

    def broken(self, messages, *args, bad_output=bad_output, **kwargs):
        return bad_output

    monkeypatch.setattr(FakeLLM, "chat", broken)
    result = client.post(f"/api/papers/{analysis.id}/guide")
    assert result.status_code == 201, result.text
    guide = result.json()
    assert guide["degraded"] is True
    assert len(guide["stages"]) == 4
    assert guide["stages"][0]["source_refs"][0]["quote"]  # 降级仍给出有效引用


# ---------- F05 完成后拒绝再答，不再调用模型 ----------

def test_completed_guide_rejects_further_answers_without_model(
        client, analysis, db_session, guide_enabled, monkeypatch):
    path = f"/api/papers/{analysis['id']}/guide"
    client.post(path)
    for stage in range(1, 5):
        answer = stored_answer(db_session, analysis["id"], stage)
        assert client.post(f"{path}/{stage}/answer", json={"answer": answer}).status_code == 200
    original = FakeLLM.chat
    calls = []

    def counting(self, messages, **kwargs):
        calls.append(messages)
        return original(self, messages, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat", counting)
    for stage in (4, 1, 2, 3):
        result = client.post(f"{path}/{stage}/answer", json={"answer": "任意回答"})
        assert result.status_code == 422, result.text
    assert calls == []  # 终态不再调用模型
    stored = db_session.scalar(select(PaperGuide)).result
    assert stored["completed"] is True and stored["current_stage"] == 4
    assert all(item["passed"] and item["answered"] for item in stored["stages"])
    assert all(item["attempts"] == 1 for item in stored["stages"])  # 逐字段不变


# ---------- F06 并发判分：后者被版本校验拒绝，进度不被覆盖 ----------

def test_concurrent_answers_one_judged_one_409(client, analysis, db_session,
                                               guide_enabled, monkeypatch):
    path = f"/api/papers/{analysis['id']}/guide"
    assert client.post(path).status_code == 201
    answer = stored_answer(db_session, analysis["id"], 1)
    original = FakeLLM.chat
    judge_calls = []
    entered = threading.Event()
    release = threading.Event()

    def gated(self, messages, **kwargs):
        if "任务：论文导读检查点判分" in messages[0]["content"]:
            judge_calls.append(messages)
            entered.set()
            if not release.wait(timeout=15):
                raise AssertionError("并发测试未按时释放判分调用")
        return original(self, messages, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat", gated)
    results = {}

    def submit(correct):
        body = {"answer": answer if correct else "无关回答"}
        results[correct] = client.post(f"{path}/1/answer", json=body)

    first = threading.Thread(target=submit, args=(True,))
    first.start()
    assert entered.wait(timeout=10), "判分调用未开始"
    second = threading.Thread(target=submit, args=(False,))
    second.start()
    time.sleep(0.5)
    release.set()
    first.join(timeout=20)
    second.join(timeout=20)
    assert not first.is_alive() and not second.is_alive()
    assert results[True].status_code == 200, results[True].text
    assert results[True].json()["passed"] is True
    assert results[False].status_code == 409, results[False].text
    assert len(judge_calls) == 1  # 同一次作答只计一次费
    current = client.get(path).json()
    assert current["current_stage"] == 2
    assert current["stages"][0]["passed"] is True  # 进度单调，未被覆盖


# ---------- F07 公开文本内容边界 ----------

def test_generated_public_text_cannot_echo_answer_or_anchors(client, db_session,
                                                             guide_enabled, monkeypatch):
    secret = "SECRET_ANCHOR_XYZ"
    analysis = make_analysis(db_session, json.loads(json.dumps(CUSTOM_RESULT)))

    def leaking(self, messages, **kwargs):
        secret_anchor = f"{secret}完整推理"
        return json.dumps({"stages": [
            make_stage(1, f"请回答（提示：{secret_anchor}）？",
                       [{"quote": CUSTOM_RESULT["research_question"][:40],
                         "locator": "research_question"}],
                       CUSTOM_RESULT["research_question"],
                       checkpoint={"anchors": {"correct_reasoning": secret_anchor,
                                               "conclusion_only": f"{secret}结论",
                                               "misconception": f"{secret}误解"}}),
            make_stage(2, "方法是什么？",
                       [{"quote": "The method uses attention layers", "locator": "methods"}],
                       CUSTOM_RESULT["methods"]),
            make_stage(3, "实验是什么？",
                       [{"quote": "Experiments on WMT14", "locator": "data_and_experiments"}],
                       CUSTOM_RESULT["data_and_experiments"]),
            make_stage(4, "结论是什么？",
                       [{"quote": "Results improved", "locator": "main_findings"}],
                       "Results improved；Performance increased"),
        ]}, ensure_ascii=False)

    monkeypatch.setattr(FakeLLM, "chat", leaking)
    result = client.post(f"/api/papers/{analysis.id}/guide")
    assert result.status_code == 201, result.text
    assert result.json()["degraded"] is True  # 公开文本回显锚点：重试失败后降级
    assert secret not in result.text  # 字符串级断言：响应不含锚点原文
    assert db_session.scalar(select(PaperGuide)).llm_calls == 2


def test_stage1_cannot_cite_future_conclusions(client, db_session, guide_enabled,
                                               monkeypatch):
    analysis = make_analysis(db_session, json.loads(json.dumps(CUSTOM_RESULT)))

    def leaking(self, messages, **kwargs):
        return json.dumps({"stages": [
            make_stage(1, "这篇论文要解决什么问题？",
                       [{"quote": "Results improved", "locator": "main_findings"}],
                       CUSTOM_RESULT["research_question"]),
            make_stage(2, "方法是什么？",
                       [{"quote": "The method uses attention layers", "locator": "methods"}],
                       CUSTOM_RESULT["methods"]),
            make_stage(3, "实验是什么？",
                       [{"quote": "Experiments on WMT14", "locator": "data_and_experiments"}],
                       CUSTOM_RESULT["data_and_experiments"]),
            make_stage(4, "结论是什么？",
                       [{"quote": "Results improved", "locator": "main_findings"}],
                       "Results improved；Performance increased"),
        ]}, ensure_ascii=False)

    monkeypatch.setattr(FakeLLM, "chat", leaking)
    result = client.post(f"/api/papers/{analysis.id}/guide")
    assert result.status_code == 201, result.text
    assert result.json()["degraded"] is True  # 阶段越界引用：重试失败后降级
    assert "Results improved" not in result.text


def test_stage1_content_cannot_contain_future_conclusions(client, db_session,
                                                          guide_enabled, monkeypatch):
    analysis = make_analysis(db_session, json.loads(json.dumps(CUSTOM_RESULT)))

    def leaking(self, messages, **kwargs):
        return json.dumps({"stages": [
            make_stage(1, "这篇论文要解决什么问题？",
                       [{"quote": CUSTOM_RESULT["research_question"][:40],
                         "locator": "research_question"}],
                       f"{CUSTOM_RESULT['research_question'][:100]}；未来结论：Results improved"),
            make_stage(2, "方法是什么？",
                       [{"quote": "The method uses attention layers", "locator": "methods"}],
                       CUSTOM_RESULT["methods"]),
            make_stage(3, "实验是什么？",
                       [{"quote": "Experiments on WMT14", "locator": "data_and_experiments"}],
                       CUSTOM_RESULT["data_and_experiments"]),
            make_stage(4, "结论是什么？",
                       [{"quote": "Results improved", "locator": "main_findings"}],
                       "Results improved；Performance increased"),
        ]}, ensure_ascii=False)

    monkeypatch.setattr(FakeLLM, "chat", leaking)
    result = client.post(f"/api/papers/{analysis.id}/guide")
    assert result.status_code == 201, result.text
    assert result.json()["degraded"] is True  # 讲解夹带未解锁结论：降级
    assert "Results improved" not in result.text


def test_grade_feedback_cannot_echo_answer_or_anchors(client, analysis, db_session,
                                                      guide_enabled, monkeypatch):
    path = f"/api/papers/{analysis['id']}/guide"
    assert client.post(path).status_code == 201

    def echo_judge(self, messages, **kwargs):
        payload = json.loads(messages[1]["content"])
        secret = payload["anchors"]["correct_reasoning"]
        return json.dumps({"verdict": "错", "feedback": f"依据 {secret} 判定不完整",
                           "misconception": f"误解：{secret}"}, ensure_ascii=False)

    monkeypatch.setattr(FakeLLM, "chat", echo_judge)
    result = client.post(f"{path}/1/answer", json={"answer": "任意回答"})
    assert result.status_code == 200, result.text
    data = result.json()
    assert data["passed"] is False and data["verdict"] == "错"
    assert data["feedback"] == SAFE_FEEDBACK
    assert data["misconception"] == SAFE_FEEDBACK
    assert "正确推理要点" not in result.text  # 锚点原文不出现在公开响应
    current = client.get(path).json()
    assert current["stages"][0]["checkpoint"]["misconception"] == SAFE_FEEDBACK
