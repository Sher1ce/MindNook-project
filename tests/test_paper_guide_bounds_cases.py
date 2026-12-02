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

def test_guide_rejects_rewritten_and_cross_element_quotes(client, db_session,
                                                          guide_enabled, monkeypatch):
    """F1 真实链路回归（拒绝路径）：跨元素引用（引用本阶段不允许的字段）与空 quote 被整条
    剔除，改写引用改为锚回/置 missing；当某阶段因此一条可保留引用都不剩时，两次校验失败后
    如实降级（degraded=True、计费 2 次），且降级引用仍必须逐字可溯源。"""
    analysis = make_analysis(db_session, json.loads(json.dumps(CUSTOM_RESULT)))

    def fabricated(self, messages, **kwargs):
        return json.dumps({"stages": [
            make_stage(1, "这篇论文要解决什么问题？",
                       [{"quote": "Results improved", "locator": "main_findings"},
                        {"quote": "", "locator": "research_question"}],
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

    monkeypatch.setattr(FakeLLM, "chat_once", fabricated)
    result = client.post(f"/api/papers/{analysis.id}/guide")
    assert result.status_code == 201, result.text
    # 阶段 1 的跨元素引用被整条剔除、空 quote 被丢弃 → 无可保留引用 → 两次校验失败后降级
    assert result.json()["degraded"] is True
    stored = db_session.scalar(select(PaperGuide))
    assert stored.llm_calls == 2
    # 跨元素引用绝不以原串保留：阶段 1 只能引用本阶段允许的字段
    stage1_refs = stored.result["stages"][0]["source_refs"]
    assert stage1_refs and all(ref["locator"] == "research_question" for ref in stage1_refs)
    assert not any(ref["quote"] == "Results improved" for ref in stage1_refs)
    # 降级引用仍逐字可溯源；空 quote 一律以 missing 标注（不捏造来源）
    fields = leaf_fields(analysis.result)
    for stage in stored.result["stages"]:
        for ref in stage["source_refs"]:
            if ref["quote"]:
                assert any(ref["quote"] in leaf for leaf in fields[ref["locator"]])
            else:
                assert ref["missing"] is True


def test_guide_salvages_rewritten_and_cross_element_quotes(client, db_session,
                                                           guide_enabled, monkeypatch):
    """F1 真实链路回归（锚回路径）：改写/跨元素拼接引用不再判整次生成失败——逐字引用原样
    保留，改写引用锚回叶节点最长可溯源连续片段（片段必须同时来自原 quote 与叶节点），无法
    锚回则 quote="" 并置 missing=True；任何非空 quote 必须是叶节点连续子串。"""
    analysis = make_analysis(db_session, json.loads(json.dumps(CUSTOM_RESULT)))
    rewritten = "Use, the! new method"
    concat = "improvedPerformance"
    fabricated_quote = "完全捏造的引用内容"

    def fabricated(self, messages, **kwargs):
        return json.dumps({"stages": [
            make_stage(1, "这篇论文要解决什么问题？",
                       [{"quote": rewritten, "locator": "research_question"}],
                       CUSTOM_RESULT["research_question"]),
            make_stage(2, "方法是什么？",
                       [{"quote": "The method uses attention", "locator": "methods"}],
                       CUSTOM_RESULT["methods"]),
            make_stage(3, "实验是什么？",
                       [{"quote": "Experiments on WMT14", "locator": "data_and_experiments"}],
                       CUSTOM_RESULT["data_and_experiments"]),
            make_stage(4, "结论是什么？",
                       [{"quote": concat, "locator": "main_findings"},
                        {"quote": fabricated_quote, "locator": "main_findings"}],
                       "Results improved；Performance increased"),
        ]}, ensure_ascii=False)

    monkeypatch.setattr(FakeLLM, "chat_once", fabricated)
    result = client.post(f"/api/papers/{analysis.id}/guide")
    assert result.status_code == 201, result.text
    assert result.json()["degraded"] is False  # 改写引用不杀生成（F1 真实链路回归）
    stored = db_session.scalar(select(PaperGuide))
    assert stored.llm_calls == 1
    stages = stored.result["stages"]
    # 改写引用锚回：片段必须同时来自原 quote 与叶节点（不凭空补原文）
    stage1_ref = stages[0]["source_refs"][0]
    assert stage1_ref["quote"] and stage1_ref["quote"] in rewritten
    assert stage1_ref["quote"] in analysis.result["research_question"]
    # 逐字引用原样保留，不被截断或改写
    assert stages[1]["source_refs"][0]["quote"] == "The method uses attention"
    assert stages[2]["source_refs"][0]["quote"] == "Experiments on WMT14"
    # 跨元素拼接引用锚回单一叶节点片段；无法溯源的引用清空 quote 并置 missing
    stage4_refs = stages[3]["source_refs"]
    salvaged = [ref for ref in stage4_refs if ref["quote"]]
    assert salvaged and all(ref["quote"] in concat for ref in salvaged)
    assert any(any(ref["quote"] in leaf
                   for leaf in ("Results improved", "Performance increased"))
               for ref in salvaged)
    assert any(ref["quote"] == "" and ref["missing"] is True for ref in stage4_refs)
    assert not any(ref["locator"] == "main_findings" for ref in stages[0]["source_refs"])
    # 原串绝不保留：跨元素拼接串、改写原串与捏造引文都不出现在存储结果里
    stored_text = json.dumps(stored.result, ensure_ascii=False)
    assert concat not in stored_text and fabricated_quote not in stored_text
    assert rewritten not in stored_text
    # 任何非空 quote 必须逐字来自允许字段叶节点；空 quote 必须标 missing
    fields = leaf_fields(analysis.result)
    for stage in stages:
        for ref in stage["source_refs"]:
            if ref["quote"]:
                assert any(ref["quote"] in leaf for leaf in fields[ref["locator"]])
            else:
                assert ref["missing"] is True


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
