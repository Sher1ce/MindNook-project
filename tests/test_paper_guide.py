"""F1 论文四阶段导读：阶段推进/回退、幂等计费、用户隔离、开关兼容、降级与 404/422。
F01–F07 修复验收在 test_paper_guide_concurrency.py。"""
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.llm import FakeLLM, LLMError
from app.models import PaperAnalysis, PaperGuide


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


def test_create_guide_structure_and_anti_spoiler(client, analysis, db_session, guide_enabled):
    path = f"/api/papers/{analysis['id']}/guide"
    result = client.post(path)
    assert result.status_code == 201, result.text
    guide = result.json()
    assert guide["analysis_id"] == analysis["id"]
    assert guide["current_stage"] == 1 and guide["completed"] is False
    assert guide["degraded"] is False
    stages = guide["stages"]
    assert [item["stage"] for item in stages] == [1, 2, 3, 4]
    assert [item["title"] for item in stages] == [
        "问题：论文要解决什么", "方法：作者怎么做", "证据：实验凭什么支持", "结论：所以怎样"]
    first = stages[0]
    assert first["goal"] and first["content_blocks"] and first["analogy"]
    assert first["source_refs"] and all(ref["quote"] and ref["locator"] for ref in first["source_refs"])
    assert first["checkpoint"]["question"]
    assert first["checkpoint"]["answered"] is False and first["checkpoint"]["answer"] is None
    assert "anchors" not in first["checkpoint"]
    # 未解锁阶段只有标题占位，不提前泄露后续内容
    for locked in stages[1:]:
        assert locked["locked"] is True
        assert locked["goal"] is None and locked["content_blocks"] is None
        assert locked["analogy"] is None and locked["checkpoint"] is None
        assert locked["source_refs"] is None
    stored = db_session.scalar(select(PaperGuide).where(PaperGuide.analysis_id == analysis["id"]))
    assert stored.llm_calls == 1 and stored.degraded is False
    again = client.get(path).json()
    assert again["id"] == guide["id"]
    assert again["stages"][0]["checkpoint"]["answer"] is None


def test_wrong_answer_explains_and_correct_answer_advances(client, analysis, db_session,
                                                           guide_enabled):
    path = f"/api/papers/{analysis['id']}/guide"
    assert client.post(path).status_code == 201
    answer = stored_answer(db_session, analysis["id"], 1)
    wrong = client.post(f"{path}/1/answer", json={"answer": "完全无关的回答"})
    assert wrong.status_code == 200, wrong.text
    data = wrong.json()
    assert data["passed"] is False and data["verdict"] == "错"
    assert data["misconception"] and data["suggestion"]
    assert data["current_stage"] == 1 and data["completed"] is False
    # N03：判分响应不含答案/解析；判分后也不自动揭示，需显式查看解析
    assert "answer" not in data and "explanation" not in data
    current = client.get(path).json()
    assert current["current_stage"] == 1
    checkpoint = current["stages"][0]["checkpoint"]
    assert checkpoint["answered"] is True and checkpoint["revealed"] is False
    assert checkpoint["answer"] is None and checkpoint["explanation"] is None
    assert checkpoint["misconception"]
    # 显式查看解析后才可见答案与解析；重复查看幂等
    reveal = client.post(f"{path}/1/reveal")
    assert reveal.status_code == 200, reveal.text
    assert reveal.json()["answer"] == answer and reveal.json()["explanation"]
    assert client.post(f"{path}/1/reveal").status_code == 200
    current = client.get(path).json()
    checkpoint = current["stages"][0]["checkpoint"]
    assert checkpoint["revealed"] is True and checkpoint["answer"] == answer
    # 答对进下一阶段，并解锁阶段 2；答对响应同样不带答案
    ok = client.post(f"{path}/1/answer", json={"answer": answer})
    assert ok.status_code == 200, ok.text
    ok_data = ok.json()
    assert ok_data["passed"] is True and ok_data["current_stage"] == 2
    assert "answer" not in ok_data and "explanation" not in ok_data
    current = client.get(path).json()
    assert current["current_stage"] == 2
    assert current["stages"][1]["locked"] is False
    assert current["stages"][1]["checkpoint"]["answered"] is False
    assert current["stages"][1]["checkpoint"]["answer"] is None
    assert current["stages"][2]["locked"] is True


def test_full_walkthrough_completes_guide(client, analysis, db_session, guide_enabled):
    path = f"/api/papers/{analysis['id']}/guide"
    client.post(path)
    for stage in range(1, 5):
        answer = stored_answer(db_session, analysis["id"], stage)
        result = client.post(f"{path}/{stage}/answer", json={"answer": answer})
        assert result.status_code == 200, result.text
        data = result.json()
        assert data["passed"] is True
        assert data["current_stage"] == min(stage + 1, 4)
        assert data["completed"] is (stage == 4)
        assert "answer" not in data and "explanation" not in data  # N03
    guide = client.get(path).json()
    assert guide["completed"] is True
    assert all(item["locked"] is False and item["passed"] for item in guide["stages"])
    assert all(item["checkpoint"]["answered"] and item["checkpoint"]["answer"] is None
               for item in guide["stages"])  # 未显式查看解析前不揭示
    for stage in range(1, 5):
        reveal = client.post(f"{path}/{stage}/reveal")
        assert reveal.status_code == 200, reveal.text
        assert reveal.json()["answer"]
    guide = client.get(path).json()
    assert all(item["checkpoint"]["revealed"] and item["checkpoint"]["answer"]
               for item in guide["stages"])


def test_answer_bounds_422(client, analysis, db_session, guide_enabled):
    path = f"/api/papers/{analysis['id']}/guide"
    client.post(path)
    for bad in (0, 5):
        assert client.post(f"{path}/{bad}/answer", json={"answer": "任意"}).status_code == 422
    assert client.post(f"{path}/1/answer", json={"answer": ""}).status_code == 422
    # 跳答未解锁阶段
    assert client.post(f"{path}/3/answer", json={"answer": "任意"}).status_code == 422
    # 重复作答已通过阶段
    answer = stored_answer(db_session, analysis["id"], 1)
    assert client.post(f"{path}/1/answer", json={"answer": answer}).status_code == 200
    assert client.post(f"{path}/1/answer", json={"answer": answer}).status_code == 422


def test_guide_idempotent_no_extra_billing(client, analysis, db_session, guide_enabled,
                                           monkeypatch):
    original = FakeLLM.chat
    calls = []

    def counting(self, messages, **kwargs):
        calls.append(messages)
        return original(self, messages, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat", counting)
    path = f"/api/papers/{analysis['id']}/guide"
    first = client.post(path)
    assert first.status_code == 201, first.text
    billed = len(calls)
    second = client.post(path)
    assert second.status_code == 201
    assert second.json()["id"] == first.json()["id"]
    assert len(calls) == billed  # 第二次未再调用模型
    assert db_session.scalar(select(func.count()).select_from(PaperGuide)) == 1
    assert db_session.scalar(select(PaperGuide)).llm_calls == 1


def test_guide_user_isolation(client, analysis, db_session, guide_enabled):
    path = f"/api/papers/{analysis['id']}/guide"
    assert client.post(path).status_code == 201
    db_session.get(PaperAnalysis, analysis["id"]).user_id = "other"
    db_session.commit()
    assert client.get(path).status_code == 404
    assert client.post(path).status_code == 404
    assert client.post(f"{path}/1/answer", json={"answer": "任意"}).status_code == 404
    # 导读行本身转归属后同样不可见
    db_session.get(PaperAnalysis, analysis["id"]).user_id = "local"
    guide_row = db_session.scalar(select(PaperGuide).where(
        PaperGuide.analysis_id == analysis["id"]))
    guide_row.user_id = "other"
    db_session.commit()
    assert client.get(path).status_code == 404


def test_guide_404_for_missing_analysis_or_ungenerated(client, analysis, guide_enabled):
    missing = "00000000-0000-0000-0000-000000000000"
    assert client.post(f"/api/papers/{missing}/guide").status_code == 404
    assert client.get(f"/api/papers/{missing}/guide").status_code == 404
    assert client.post(f"/api/papers/{missing}/guide/1/answer",
                       json={"answer": "任意"}).status_code == 404
    assert client.get(f"/api/papers/{analysis['id']}/guide").status_code == 404
    assert client.post(f"/api/papers/{analysis['id']}/guide/1/answer",
                       json={"answer": "任意"}).status_code == 404


def test_guide_disabled_keeps_old_behavior(client, analysis, db_session):
    # 默认开关关闭（不请求 guide_enabled fixture）
    assert get_settings().paper_guide_enabled is False
    path = f"/api/papers/{analysis['id']}/guide"
    assert client.post(path).status_code == 404
    assert client.get(path).status_code == 404
    assert client.post(f"{path}/1/answer", json={"answer": "任意"}).status_code == 404
    assert db_session.scalar(select(func.count()).select_from(PaperGuide)) == 0
    # 旧接口行为不变
    assert client.get(f"/api/papers/{analysis['id']}").status_code == 200
    assert client.post(f"/api/papers/{analysis['id']}/questions", json={}).status_code == 200


def test_guide_degrades_to_plain_text_on_llm_error(client, analysis, db_session, guide_enabled,
                                                   monkeypatch):
    def broken(*args, **kwargs):
        raise LLMError("service down")

    monkeypatch.setattr(FakeLLM, "chat", broken)
    path = f"/api/papers/{analysis['id']}/guide"
    result = client.post(path)
    assert result.status_code == 201, result.text
    guide = result.json()
    assert guide["degraded"] is True
    assert len(guide["stages"]) == 4
    first = guide["stages"][0]
    assert first["locked"] is False
    assert all(block["kind"] == "text" and block["text"] for block in first["content_blocks"])
    assert first["source_refs"] and first["source_refs"][0]["quote"]
    assert first["checkpoint"]["question"] and first["checkpoint"]["answer"] is None
    stored = db_session.scalar(select(PaperGuide))
    assert stored.llm_calls == 1 and stored.degraded is True
    # 降级导读同样幂等：复用且不再调用模型
    monkeypatch.setattr(FakeLLM, "chat", lambda *args, **kwargs: pytest.fail("unexpected call"))
    again = client.post(path)
    assert again.json()["id"] == guide["id"] and again.json()["degraded"] is True
    # 判分仍依赖模型：模型不可用时返回 502，不静默放行
    def down(*args, **kwargs):
        raise LLMError("down")

    monkeypatch.setattr(FakeLLM, "chat", down)
    assert client.post(f"{path}/1/answer", json={"answer": "任意"}).status_code == 502


def test_guide_retries_once_then_degrades(client, analysis, db_session, guide_enabled,
                                          monkeypatch):
    original = FakeLLM.chat
    calls = []

    def broken_once(self, messages, **kwargs):
        calls.append(messages)
        if len(calls) == 1:
            return "{}"
        return original(self, messages, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat", broken_once)
    path = f"/api/papers/{analysis['id']}/guide"
    result = client.post(path)
    assert result.status_code == 201, result.text
    assert result.json()["degraded"] is False
    assert len(calls) == 2  # 修复重试一次，总计不超过 2 次调用
    stored = db_session.scalar(select(PaperGuide))
    assert stored.llm_calls == 2


def test_guide_format_broken_twice_degrades(client, analysis, db_session, guide_enabled,
                                            monkeypatch):
    calls = []

    def broken(self, messages, **kwargs):
        calls.append(messages)
        return "{}"

    monkeypatch.setattr(FakeLLM, "chat", broken)
    result = client.post(f"/api/papers/{analysis['id']}/guide")
    assert result.status_code == 201, result.text
    guide = result.json()
    assert guide["degraded"] is True and len(calls) == 2
    assert db_session.scalar(select(PaperGuide)).llm_calls == 2
    assert guide["stages"][0]["source_refs"][0]["locator"] == "research_question"
