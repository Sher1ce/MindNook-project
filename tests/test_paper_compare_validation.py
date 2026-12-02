import json
from copy import deepcopy

import pytest
from sqlalchemy import func, select

from app.llm import FakeLLM, LLMError, LLMNotConfigured
from app.models import Chunk, Document, PaperAnalysis, PaperComparison
from app.services.materials import paper_compare
from app.services.platform.limits import ResourceLimitError

from paper_compare_fixtures import (
    assert_empty,
    forge_invalid_evidence,
    forge_noncontiguous_evidence,
    post_compare,
    sources as sources,
    vary_evidence,
    verified_metrics as verified_metrics,
)


@pytest.mark.parametrize("body", [
    {}, {"sources": []}, {"sources": [{"analysis_id": "a"}]},
    {"sources": [{"analysis_id": str(index)} for index in range(6)]},
    {"sources": [{}, {"analysis_id": "a"}]},
    {"sources": [{"analysis_id": "a", "document_id": "d"}, {"analysis_id": "b"}]},
    {"sources": [{"analysis_id": " "}, {"analysis_id": "b"}]},
    {"sources": [{"url": "file:///secret"}, {"analysis_id": "b"}]},
    {"sources": [{"url": "https://["}, {"analysis_id": "b"}]},
    {"sources": [{"analysis_id": "a"}, {"analysis_id": "b"}], "document_ids": ["c"]},
    {"document_ids": ["a", "b"], "title": " "},
    {"document_ids": ["a", "b"], "title": "a" * 201},
    {"paper_analysis_ids": []},
])
def test_invalid_inputs_are_chinese_and_no_writes(client, body, db_session):
    result = client.post("/api/papers/compare", json=body)
    assert result.status_code == 422 and "请求参数" in result.json()["detail"]
    assert_empty(db_session)


@pytest.mark.parametrize("failure,status,phrase", [
    (LLMError("secret upstream error"), 502, "生成失败"),
    (LLMNotConfigured("secret key"), 503, "未配置"),
    (TimeoutError("slow"), 504, "超时"),
    (ResourceLimitError("too big"), 503, "资源不足"),
    (MemoryError("no memory"), 503, "资源不足"),
    ("{}", 502, "校验失败"),
])
def test_model_failures_are_atomic(client, sources, monkeypatch, db_session, failure, status, phrase):
    def broken(*args, **kwargs):
        if isinstance(failure, Exception):
            raise failure
        return failure

    monkeypatch.setattr(FakeLLM, "chat", broken)
    response = post_compare(client, sources)
    assert response.status_code == status, response.text
    assert phrase in response.json()["detail"] and "secret" not in response.text
    assert_empty(db_session)
    assert db_session.scalar(select(func.count()).select_from(PaperAnalysis)) == 6


@pytest.mark.parametrize("fault", ["quote", "ref", "locator_and_quote", "missing_field", "duplicate_field", "field_order", "claim_ref", "claim_coverage", "claim_one_ref", "scenario_reported", "inline_ref"])
def test_invalid_evidence_and_review_never_persist(client, sources, db_session, monkeypatch, fault):
    original = FakeLLM.chat

    monkeypatch.setattr(FakeLLM, "chat", forge_invalid_evidence(original, fault))
    response = post_compare(client, sources)
    assert response.status_code == 502, response.text
    assert_empty(db_session)


@pytest.mark.parametrize("stage", ["extract", "review"])
@pytest.mark.parametrize("variation", ["locator", "other_locator", "whitespace", "nfkc", "case"])
def test_evidence_normalization_and_locator_recovery(client, sources, db_session, monkeypatch, stage, variation):
    original = FakeLLM.chat
    for source in sources[:2]:
        chunk = db_session.scalar(select(Chunk).where(Chunk.document_id == source["document_id"]))
        chunk.text = "Attention MODEL uses Ｆｕｌｌｗｉｄｔｈ tokens and original evidence.\n" * 5
        db_session.add(Chunk(document_id=source["document_id"], ordinal=1, locator="p.2",
                             text="A different source with unrelated content." * 3))
    db_session.commit()

    monkeypatch.setattr(FakeLLM, "chat", vary_evidence(original, sources, stage, variation))
    response = post_compare(client, sources)
    assert response.status_code == 201, response.text
    result = response.json()
    expected = {}
    for number, source in enumerate(sources[:2], 1):
        chunk = db_session.scalar(select(Chunk).where(
            Chunk.document_id == source["document_id"], Chunk.ordinal == 0))
        expected[number] = (f"p.1 [chunk:{chunk.id}]", paper_compare._norm_quote(chunk.text))
    cells = [cell for row in result["rows"] for cell in row["cells"]]
    claims = [claim for section in result["review"].values() for claim in section]
    for item in [item for cell in cells + claims for item in cell["evidence"]]:
        locator, source_text = expected[item["ref_no"]]
        assert item["locator"] == locator
        assert paper_compare._norm_quote(item["quote"]) in source_text
    stored = db_session.get(PaperComparison, result["id"])
    assert stored.result["rows"] == result["rows"]
    assert stored.result["review"] == result["review"]
    export = client.get(f"/api/papers/comparisons/{result['id']}/export")
    assert export.status_code == 200
    assert "伪造位置" not in export.text


@pytest.mark.parametrize("stage", ["extract", "review"])
@pytest.mark.parametrize("fault", ["whitespace_only", "other_paper", "joined_sources", "paraphrase", "punctuation", "unextracted"])
def test_evidence_requires_contiguous_text_of_the_cited_paper(client, sources, db_session, monkeypatch, stage, fault):
    original = FakeLLM.chat
    texts = ["Alpha paper reports exactly 28.4 BLEU. ", "Beta paper reports exactly 93.2 F1. "]
    for source, text_value in zip(sources[:2], texts):
        chunk = db_session.scalar(select(Chunk).where(Chunk.document_id == source["document_id"]))
        chunk.text = text_value + "Additional separate evidence outside the extracted quote. " * 4
        db_session.add(Chunk(document_id=source["document_id"], ordinal=1, locator="p.2",
                             text="Another separate source reports 41.8 BLEU. " * 3))
    db_session.commit()

    # Valid source text may be extracted, but review must reuse the exact normalized evidence it received.
    monkeypatch.setattr(FakeLLM, "chat", forge_noncontiguous_evidence(original, stage, fault, texts))
    response = post_compare(client, sources)
    if stage == "extract" and fault == "unextracted":
        assert response.status_code == 201, response.text
    else:
        assert response.status_code == 502, response.text
        assert_empty(db_session)


def test_single_format_repair_shared_across_stages(client, sources, monkeypatch):
    original = FakeLLM.chat
    calls = []

    def repairable(self, messages, **kwargs):
        calls.append(messages)
        return "{}" if len(calls) == 1 else original(self, messages, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat", repairable)
    response = post_compare(client, sources)
    assert response.status_code == 201, response.text
    assert len(calls) == 4 and len(calls[1]) == 4
    assert "fields" in calls[1][-1]["content"]


def test_repair_receives_specific_metric_context_error(client, sources, monkeypatch):
    original = FakeLLM.chat
    calls = []

    def repairable(self, messages, **kwargs):
        calls.append(deepcopy(messages))
        result = json.loads(original(self, messages, **kwargs))
        if len(calls) == 1:
            result["fields"][3]["metric_context"] = {
                "metric": "accuracy", "dataset": "test", "split": None, "task": "classification",
                "unit": "%", "direction": "higher", "setting": "test"}
        return json.dumps(result)

    monkeypatch.setattr(FakeLLM, "chat", repairable)
    response = post_compare(client, sources)
    assert response.status_code == 201, response.text
    assert len(calls) == 4
    repair_message = calls[1][-1]["content"]
    assert "fields.3.metric_context.split" in repair_message
    assert "metric_context 不完整时整个对象设为 null" in repair_message
    assert all(cell["metric_context"] is None for cell in response.json()["rows"][3]["cells"])


def test_all_fields_missing_requests_supplement(client, sources, monkeypatch, db_session):
    def empty(self, messages, **kwargs):
        payload = json.loads(messages[1]["content"])
        return json.dumps({"fields": [{"key": key, "ref_no": payload["ref_no"], "text": "原文未说明",
                                        "status": "missing", "evidence": []} for key, _ in paper_compare.FIELDS]})

    monkeypatch.setattr(FakeLLM, "chat", empty)
    response = post_compare(client, sources)
    assert response.status_code == 422 and "补充" in response.json()["detail"]
    assert_empty(db_session)


@pytest.mark.parametrize("state", ["deleted", "not_ready", "no_chunks", "short"])
def test_unusable_original_requests_supplement(client, sources, db_session, state):
    document = db_session.get(Document, sources[0]["document_id"])
    if state == "deleted":
        db_session.delete(document)
    elif state == "not_ready":
        document.status = "failed"
    else:
        chunks = db_session.scalars(select(Chunk).where(Chunk.document_id == document.id)).all()
        for chunk in chunks:
            if state == "short":
                chunk.text = "摘要"
            else:
                db_session.delete(chunk)
    db_session.commit()
    response = post_compare(client, sources)
    assert response.status_code == 422 and any(word in response.json()["detail"] for word in ("补充", "重新导入"))
    assert_empty(db_session)


@pytest.mark.parametrize("different", [False, True])
def test_metric_context_controls_comparability(client, sources, db_session, monkeypatch, different):
    original = FakeLLM.chat
    contexts = []
    for index in range(2):
        context = {"metric": "accuracy", "dataset": f"dataset{index if different else 0}", "split": "test", "task": "classification",
                   "unit": "%", "direction": "higher", "setting": "seed42", "value": str(90 + index)}
        contexts.append(context)
        chunk = db_session.scalar(select(Chunk).where(Chunk.document_id == sources[index]["document_id"]))
        chunk.text += " " + "; ".join(f"{key}: {value}" for key, value in context.items()) + f"; accuracy {context['value']}%"
    db_session.commit()

    def with_metrics(self, messages, **kwargs):
        result = json.loads(original(self, messages, **kwargs))
        if "字段抽取" in messages[0]["content"]:
            payload = json.loads(messages[1]["content"])
            context = contexts[payload["ref_no"] - 1]
            result["fields"][3].update(text=f"accuracy {context['value']}% " + " ".join(context.values()), status="reported",
                metric_context=context, evidence=[{"ref_no": payload["ref_no"], "locator": payload["sources"][0]["locator"],
                    "quote": "; ".join(f"{key}: {value}" for key, value in context.items()) + f"; accuracy {context['value']}%"}])
        return json.dumps(result)

    monkeypatch.setattr(FakeLLM, "chat", with_metrics)
    response = post_compare(client, sources)
    assert response.status_code == 201, response.text
    cells = response.json()["rows"][3]["cells"]
    assert all(cell["comparability"] == ("not_comparable" if different else "comparable") for cell in cells)
    if different:
        assert all("不可直接比较" in cell["reason"] for cell in cells)


@pytest.mark.parametrize("path", ["/api/papers", "/api/papers/comparisons"])
@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}])
def test_pagination_validation(client, path, params):
    assert client.get(path, params=params).status_code == 422


def test_review_cannot_rank_incomplete_metrics(client, sources, db_session, monkeypatch):
    original = FakeLLM.chat

    def ranking(self, messages, **kwargs):
        result = json.loads(original(self, messages, **kwargs))
        if "多篇论文综述" in messages[0]["content"]:
            result["differences"][0]["text"] = "论文一的准确率高于论文二，因此论文一的方法更好。"
        return json.dumps(result)

    monkeypatch.setattr(FakeLLM, "chat", ranking)
    response = post_compare(client, sources)
    assert response.status_code == 201, response.text
    claim = response.json()["review"]["differences"][0]
    assert claim["verification"] == "pending" and claim["kind"] == "inferred"
    assert "高于" not in claim["text"] and "更好" not in response.json()["review_md"]


@pytest.mark.parametrize("bad_context", ["invented", "metric_name"])
def test_metric_context_must_be_in_evidence(client, sources, db_session, monkeypatch, bad_context):
    original = FakeLLM.chat

    def forge(self, messages, **kwargs):
        result = json.loads(original(self, messages, **kwargs))
        if "字段抽取" in messages[0]["content"]:
            field = result["fields"][3]
            field.update(text="accuracy 90%", status="reported", evidence=result["fields"][0]["evidence"],
                         metric_context={key: "forged" for key in ("metric", "dataset", "split", "task", "unit", "direction", "setting")})
            if bad_context == "metric_name":
                field["metric_context"].pop("metric")
        return json.dumps(result)

    monkeypatch.setattr(FakeLLM, "chat", forge)
    response = post_compare(client, sources)
    assert response.status_code == 502
    assert_empty(db_session)


def test_one_shared_repair_is_not_restarted_for_next_paper(client, sources, db_session, monkeypatch):
    original = FakeLLM.chat
    calls = []

    def faulty(self, messages, **kwargs):
        calls.append(messages)
        if len(messages) == 2:
            return "{}"
        return original(self, messages, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat", faulty)
    response = post_compare(client, sources)
    assert response.status_code == 502 and len(calls) == 3
    assert_empty(db_session)


@pytest.mark.parametrize("fault", ["shell", "absent_value", "no_context"])
def test_metric_shell_and_unreported_values_cannot_publish(client, sources, db_session, monkeypatch, fault):
    original = FakeLLM.chat

    def forge(self, messages, **kwargs):
        result = json.loads(original(self, messages, **kwargs))
        if "字段抽取" in messages[0]["content"]:
            field = result["fields"][3]
            field.update(text="accuracy 100%", status="reported", evidence=result["fields"][0]["evidence"])
            if fault != "no_context":
                field["metric_context"] = {key: "研究" for key in
                    ("metric", "dataset", "split", "task", "unit", "direction", "setting")}
                if fault == "absent_value":
                    field["metric_context"].update(unit="%", direction="higher", value="100")
        return json.dumps(result)

    monkeypatch.setattr(FakeLLM, "chat", forge)
    response = post_compare(client, sources)
    assert response.status_code == 502, response.text
    assert_empty(db_session)


@pytest.mark.parametrize("fault", ["value", "unit", "direction", "dataset", "split", "task", "setting", "other_metric"])
def test_metric_roles_and_measurement_must_match_evidence(client, sources, verified_metrics, db_session, monkeypatch, fault):
    _, _, grounded = verified_metrics

    def forge(self, messages, **kwargs):
        result = json.loads(grounded(self, messages, **kwargs))
        if "字段抽取" in messages[0]["content"]:
            field = result["fields"][3]
            if fault == "other_metric":
                field["metric_context"]["metric"] = "classification"
                field["text"] = field["text"].replace("accuracy", "classification")
            else:
                field["metric_context"][fault] = {"value": "100", "unit": "研究", "direction": "研究"}.get(fault, "accuracy")
        return json.dumps(result)

    monkeypatch.setattr(FakeLLM, "chat", forge)
    response = post_compare(client, sources)
    assert response.status_code == 502, response.text
    assert_empty(db_session)


def test_legacy_metric_context_without_measurement_remains_unknown(client, sources, verified_metrics, monkeypatch):
    _, _, grounded = verified_metrics

    def legacy(self, messages, **kwargs):
        result = json.loads(grounded(self, messages, **kwargs))
        if "字段抽取" in messages[0]["content"]:
            result["fields"][3]["metric_context"].pop("value")
        return json.dumps(result)

    monkeypatch.setattr(FakeLLM, "chat", legacy)
    response = post_compare(client, sources)
    assert response.status_code == 201, response.text
    assert all(cell["comparability"] == "unknown" for cell in response.json()["rows"][3]["cells"])


@pytest.mark.parametrize("text_value", ["论文一准确率是论文二的两倍。", "P1 accuracy > P2 accuracy", "甲的效果遥遥领先乙", "A / B = 2"])
@pytest.mark.parametrize("complete", [False, True])
def test_free_comparisons_become_pending_evidence_without_publishing_claim(client, sources, verified_metrics,
                                                                        db_session, monkeypatch, text_value, complete):
    _, _, grounded = verified_metrics

    def compare_claim(self, messages, **kwargs):
        result = json.loads(grounded(self, messages, **kwargs))
        if "字段抽取" in messages[0]["content"] and not complete:
            result["fields"][3]["metric_context"] = None
        elif "多篇论文综述" in messages[0]["content"]:
            result["differences"][0].update(text=text_value, kind="reported", verification="verified")
        return json.dumps(result)

    monkeypatch.setattr(FakeLLM, "chat", compare_claim)
    response = post_compare(client, sources)
    assert response.status_code == 201, response.text
    result = response.json()
    claim = result["review"]["differences"][0]
    assert claim["verification"] == "pending" and claim["kind"] == "inferred" and claim["evidence"]
    assert text_value not in result["review_md"] and "待人工核实" in claim["text"]
    assert text_value not in json.dumps(db_session.get(PaperComparison, result["id"]).result, ensure_ascii=False)


def test_single_ref_cannot_hide_cross_paper_claim_in_applicability(client, sources, monkeypatch):
    original = FakeLLM.chat

    def incomplete_refs(self, messages, **kwargs):
        result = json.loads(original(self, messages, **kwargs))
        if "多篇论文综述" in messages[0]["content"]:
            claim = result["applicability"][0]
            claim.update(text="论文一的准确率是论文二的两倍。", ref_nos=[1], evidence=claim["evidence"][:1])
        return json.dumps(result)

    monkeypatch.setattr(FakeLLM, "chat", incomplete_refs)
    response = post_compare(client, sources)
    assert response.status_code == 201, response.text
    claim = response.json()["review"]["applicability"][0]
    assert claim["verification"] == "pending" and "两倍" not in claim["text"]


@pytest.mark.parametrize("quote", ["甲" * 179 + "e\u0301" + "乙" * 80, "甲" * 179 + "👩‍🔬" + "乙" * 80, "证据" * 300])
def test_synthesis_receives_complete_valid_long_evidence(client, sources, db_session, monkeypatch, quote):
    for source in sources[:2]:
        db_session.scalar(select(Chunk).where(Chunk.document_id == source["document_id"])).text = quote
    db_session.commit()
    original = FakeLLM.chat
    seen = []

    def copy_complete(self, messages, **kwargs):
        result = json.loads(original(self, messages, **kwargs))
        if "字段抽取" in messages[0]["content"]:
            for field in result["fields"]:
                for item in field["evidence"]:
                    item["quote"] = quote
        else:
            payload = json.loads(messages[1]["content"])
            for field in payload["fields"]:
                for item in field["evidence"]:
                    assert item["quote"] == quote
                    assert paper_compare._norm_quote(item["quote"]) in paper_compare._norm_quote(quote)
                    seen.append(item)
        return json.dumps(result)

    monkeypatch.setattr(FakeLLM, "chat", copy_complete)
    response = post_compare(client, sources)
    assert response.status_code == 201, response.text
    assert seen and all(item["quote"] == quote for item in response.json()["review"]["differences"][0]["evidence"])


@pytest.mark.parametrize("encoded", ["&#91;P99&#93;", "&#x5b;p99&#x5d;", "＆＃９１；Ｐ９９＆＃９３；", "［ｐ９９］", "[p99]", "&#91;99&#93;", "&amp;#91;P99&amp;#93;"])
@pytest.mark.parametrize("stage", ["extract", "review"])
def test_encoded_inline_reference_is_rejected(client, sources, db_session, monkeypatch, encoded, stage):
    original = FakeLLM.chat

    def inject(self, messages, **kwargs):
        result = json.loads(original(self, messages, **kwargs))
        extraction = "字段抽取" in messages[0]["content"]
        if extraction == (stage == "extract"):
            target = result["fields"][0] if extraction else result["differences"][0]
            target["text"] += encoded
        return json.dumps(result)

    monkeypatch.setattr(FakeLLM, "chat", inject)
    response = post_compare(client, sources)
    assert response.status_code == 502, response.text
    assert_empty(db_session)
