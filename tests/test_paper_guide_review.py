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


# ---------- F1 真实链路回归：合法教学文本通过、改写引用不杀生成、未解锁答案仍拒 ----------

REAL_LIKE_RESULT = {
    "research_question": (
        "论文旨在提出一种完全基于注意力机制（Transformer）的序列转换模型，以替代传统的"
        "循环神经网络（RNN）和卷积神经网络（CNN）在序列建模中的主导地位。动机在于RNN的"
        "顺序计算特性阻碍了训练时的并行化，而Transformer通过自注意力机制允许显著更多的"
        "并行化，并能在翻译质量上达到新的 state-of-the-art。"),
    "methods": (
        "Transformer模型采用编码器-解码器架构，编码器和解码器均由N=6个相同层堆叠而成。"
        "每层包含多头自注意力机制和逐位置全连接前馈网络，并辅以残差连接和层归一化。"
        "与已有方法（如RNN、CNN）的区别在于完全摒弃了循环和卷积结构，仅依赖注意力机制来捕捉全局依赖。"),
    "data_and_experiments": (
        "实验使用WMT 2014英德翻译任务（约450万句对）和英法翻译任务（约3600万句对）。"
        "评价指标为BLEU和F1。主要结果：英德任务上达到28.4 BLEU；英法任务上达到41.8 BLEU。"),
    "main_findings": [
        "Transformer是首个完全基于注意力机制的序列转换模型，在WMT 2014英德和英法翻译任务上均达到新的state-of-the-art。依据：英德28.4 BLEU，英法41.8 BLEU（big模型）。",
        "Transformer的训练速度显著快于基于RNN或CNN的架构。依据：基础模型在8块P100 GPU上训练12小时即可超越此前所有已发表模型。",
        "多头注意力机制允许模型同时关注不同表示子空间的信息，优于单头注意力。",
        "模型可成功泛化到英语成分句法分析任务，在仅使用WSJ训练集时优于BerkeleyParser。",
    ],
    "limitations": [
        "作者陈述：自注意力层通过加权平均降低了有效分辨率，需通过多头注意力来抵消。",
        "据资料推断：论文未报告在低资源语言或长序列上的性能，外推能力仅为假设。",
    ],
    "reproducibility": [
        "代码/数据链接：原文未说明。",
        "环境：训练使用8块NVIDIA P100 GPU，基础模型训练100,000步（12小时）。",
        "超参数：优化器Adam；学习率预热warmup_steps=4000；dropout率P_drop=0.1。",
        "随机种子：原文未说明。",
    ],
    "glossary": [
        {"term": "Transformer", "explanation": "一种完全基于注意力机制的序列转换模型架构，由编码器和解码器堆叠而成，摒弃了循环和卷积结构。"},
        {"term": "多头注意力 (Multi-head attention)", "explanation": "并行执行多个注意力头，每个头使用不同的线性投影，使模型能同时关注不同表示子空间的信息。"},
        {"term": "缩放点积注意力 (Scaled dot-product attention)", "explanation": "注意力函数的一种，计算查询与键的点积，除以√d_k后经softmax得到权重，再对值加权求和。"},
        {"term": "BLEU", "explanation": "机器翻译评价指标，衡量生成译文与参考译文之间的n-gram重叠程度。"},
    ],
    "key_formulas": [
        {"formula": r"\text{Attention}(Q,K,V)=\text{softmax}\left(\frac{QK^T}{\sqrt{d_k}}\right)V",
         "explanation": "缩放点积注意力，用于计算查询矩阵Q与键矩阵K的兼容性，经softmax归一化后对值矩阵V加权求和。",
         "variables": "Q: 查询矩阵，K: 键矩阵，V: 值矩阵，d_k: 键的维度"},
    ],
}


def _stage(goal, blocks, analogy, question, answer, anchors, refs):
    return {
        "goal": goal,
        "content_blocks": blocks,
        "analogy": analogy,
        "checkpoint": {"question": question, "answer": answer,
                       "explanation": "判分依据：对照本阶段讲解判断是否覆盖要点。",
                       "anchors": anchors},
        "source_refs": refs,
    }


def _verbatim_fields(result):
    return {"research_question": [result["research_question"]],
            "methods": [result["methods"]],
            "data_and_experiments": [result["data_and_experiments"]],
            "main_findings": result["main_findings"],
            "limitations": result["limitations"],
            "reproducibility": result["reproducibility"],
            "glossary": [value for item in result["glossary"] for value in item.values()],
            "key_formulas": [value for item in result["key_formulas"] for value in item.values()]}


def test_legal_teaching_text_with_common_words_and_rewritten_refs_passes(
        client, db_session, guide_enabled, monkeypatch):
    """F1 真实链路回归（P-A）：正常教学叙述——含'的/是/当'等短词、术语 Transformer/BLEU、
    含改写版引用与公式跨行引用——必须通过校验（degraded=False），不再误杀降级。"""
    result = json.loads(json.dumps(REAL_LIKE_RESULT))
    analysis = make_analysis(db_session, result)
    formula = result["key_formulas"][0]["formula"]

    def realistic(self, messages, **kwargs):
        return json.dumps({"stages": [
            _stage(
                "理解这篇论文要解决什么问题、为什么值得解决。",
                [{"kind": "text", "text": (
                    "Transformer 的作者要解决的是：当序列建模依赖 RNN 的时候，顺序计算是训练并行化的瓶颈。"
                    "这篇论文的答案是当模型只依赖注意力机制时，各位置可以并行计算。是的，这就是论文想解决的问题。")}],
                "就像把排队办事改成窗口同时受理，是同一件事但更快。",
                "这篇论文要解决什么问题？为什么值得解决？",
                "用自注意力机制取代循环与卷积结构，实现训练的并行化并保持翻译质量。",
                {"correct_reasoning": "指出并行化动机并提到注意力替代循环卷积",
                 "conclusion_only": "只说需要并行化",
                 "misconception": "把方法与实验结果混淆"},
                [{"quote": "论文想提出一种完全基于注意力机制（Transformer）的序列转换模型，用来替代传统的循环神经网络",
                  "locator": "research_question"}]),
            _stage(
                "理解方法、关键术语与公式。",
                [{"kind": "text", "text": (
                    "方法是这样的：多头注意力并行执行多个注意力头，每个头做不同的线性投影；"
                    "当序列很长时，缩放点积注意力先把点积除以√d_k再 softmax。")},
                 {"kind": "math", "text": formula}],
                "多头注意力像多个评委分别打分后汇总。",
                "多头注意力与单头注意力的区别是什么？",
                "多头并行使用多组投影，关注不同表示子空间。",
                {"correct_reasoning": "提到多组投影与不同子空间",
                 "conclusion_only": "只说多头更好",
                 "misconception": "把注意力与位置编码混淆"},
                [{"quote": "Attention(Q,K,V)=\nsoftmax(QK^T/√d_k)V", "locator": "key_formulas"},
                 {"quote": "多头注意力 (Multi-head attention)", "locator": "glossary"}]),
            _stage(
                "理解数据来源、实验设置与报告的结果数值。",
                [{"kind": "text", "text": (
                    "实验用的是 WMT 2014 英德和英法翻译任务，评价指标是 BLEU 和 F1；"
                    "当训练数据足够大时，big 模型在英德任务上达到 28.4 BLEU。")}],
                "证据像庭审中的证物，只有原文报告的数字才算数。",
                "实验用什么数据与指标验证方法？",
                "用WMT 2014英德与英法翻译任务，以BLEU和F1衡量翻译质量。",
                {"correct_reasoning": "提到WMT数据与BLEU指标",
                 "conclusion_only": "只给了一个数字",
                 "misconception": "把训练速度当成质量指标"},
                [{"quote": "实验使用 WMT 2014 英德翻译任务（约 450 万句对）和英法翻译任务，评价指标为 BLEU 和 F1。",
                  "locator": "data_and_experiments"}]),
            _stage(
                "理解主要结论及其边界（局限性）。",
                [{"kind": "text", "text": (
                    "结论是：Transformer 是首个完全基于注意力机制的序列转换模型，当它在 WMT 2014 上"
                    "达到新的 state-of-the-art 时，训练速度还比 RNN/CNN 更快。"
                    "它的局限是：低资源语言上的表现，论文没有报告。")}],
                "结论像法官宣判：必须被前面的证据支持，超出证据的部分就是局限。",
                "这篇论文的主要结论与局限是什么？",
                "结论：注意力模型达到新的state-of-the-art且训练更快；局限：低资源语言表现未报告。",
                {"correct_reasoning": "同时提到结论与局限边界",
                 "conclusion_only": "只说了结论",
                 "misconception": "把局限当成结论"},
                [{"quote": "Transformer 是首个完全基于注意力机制的序列转换模型，在 WMT 2014 英德和英法翻译任务上都达到了新的 state-of-the-art",
                  "locator": "main_findings"},
                 {"quote": "低资源语言场景表现未知", "locator": "limitations"}]),
        ]}, ensure_ascii=False)

    monkeypatch.setattr(FakeLLM, "chat_once", realistic)
    response = client.post(f"/api/papers/{analysis.id}/guide")
    assert response.status_code == 201, response.text
    guide = response.json()
    assert guide["degraded"] is False
    assert db_session.scalar(select(PaperGuide)).llm_calls == 1
    # 正常教学文本原样保留：术语与常见短词不被净化、不被占位符替换
    first_text = guide["stages"][0]["content_blocks"][0]["text"]
    assert "Transformer" in first_text and "当" in first_text and "是" in first_text
    assert SAFE_PLACEHOLDER not in response.text
    # 改写引用被锚回或置 missing，但绝不保留捏造引文
    stored = db_session.scalar(select(PaperGuide)).result
    for stage in stored["stages"]:
        for ref in stage["source_refs"]:
            if ref["quote"]:
                assert any(ref["quote"] in leaf
                           for leaf in _verbatim_fields(result)[ref["locator"]]), ref


def test_unreleased_stage_answer_leak_still_rejected(client, db_session, guide_enabled,
                                                     monkeypatch):
    """F1 真实链路回归（P-A）：防剧透核心规则保留——公开文本含未解锁阶段参考答案原文
    必须拒绝（降级），且响应不含该答案原文。"""
    result = json.loads(json.dumps(REAL_LIKE_RESULT))
    analysis = make_analysis(db_session, result)
    leaked_answer = "注意力机制让序列建模摆脱循环结构的顺序依赖，训练速度显著快于RNN或CNN架构。"

    def leaking(self, messages, **kwargs):
        return json.dumps({"stages": [
            _stage(
                "理解这篇论文要解决什么问题。",
                [{"kind": "text", "text": f"先剧透：{leaked_answer}"}],
                "类比：靶心与证据。",
                "这篇论文要解决什么问题？",
                "用自注意力机制取代循环与卷积结构，实现训练的并行化。",
                {"correct_reasoning": "指出并行化动机", "conclusion_only": "只说并行化",
                 "misconception": "把方法与结果混淆"},
                [{"quote": result["research_question"][:40], "locator": "research_question"}]),
            _stage("理解方法。", [{"kind": "text", "text": result["methods"][:60]}],
                   "类比二。", "方法是什么？", "多头注意力并行投影。",
                   {"correct_reasoning": "提到多头投影", "conclusion_only": "只说多头",
                    "misconception": "与位置编码混淆"},
                   [{"quote": result["methods"][:40], "locator": "methods"}]),
            _stage("理解证据。", [{"kind": "text", "text": result["data_and_experiments"][:60]}],
                   "类比三。", "实验是什么？", "用WMT数据与BLEU指标。",
                   {"correct_reasoning": "提到WMT与BLEU", "conclusion_only": "只说数字",
                    "misconception": "与训练速度混淆"},
                   [{"quote": result["data_and_experiments"][:40], "locator": "data_and_experiments"}]),
            _stage("理解结论。", [{"kind": "text", "text": result["main_findings"][0][:60]}],
                   "类比四。", "结论是什么？", leaked_answer,
                   {"correct_reasoning": "提到结论与依据", "conclusion_only": "只说结论",
                    "misconception": "把局限当结论"},
                   [{"quote": result["main_findings"][0][:40], "locator": "main_findings"}]),
        ]}, ensure_ascii=False)

    monkeypatch.setattr(FakeLLM, "chat_once", leaking)
    response = client.post(f"/api/papers/{analysis.id}/guide")
    assert response.status_code == 201, response.text
    assert response.json()["degraded"] is True  # 未解锁阶段答案原文：仍必须拒绝
    assert db_session.scalar(select(PaperGuide)).llm_calls == 2
    assert leaked_answer not in response.text
    assert leaked_answer not in client.get(f"/api/papers/{analysis.id}/guide").text
