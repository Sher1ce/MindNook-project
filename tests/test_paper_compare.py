import csv
import io
import json
import shutil
import subprocess
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from threading import Barrier, BoundedSemaphore, Event

import httpx
import pytest
from bs4 import BeautifulSoup
from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.orm import sessionmaker

from app import db
from app.config import get_settings
from app.llm import FakeLLM, LLMError, LLMNotConfigured
from app.models import Chunk, Document, PaperAnalysis, PaperComparison, Subject
from app.paper_compare_schemas import ComparisonNoteIn, PaperCompareIn
from app.services import documents, paper_compare, papers
from app.services.limits import ResourceLimitError
from app.services.retrieval import retrieve


@pytest.fixture
def sources(client, db_session):
    result = []
    for index in range(6):
        document = Document(title=f"论文 {index}", source_type="pdf", status="ready",
                            source_url=f"https://papers.example/paper{index}.pdf")
        db_session.add(document)
        db_session.flush()
        db_session.add(Chunk(document_id=document.id, ordinal=0, locator="p.1",
                             text=f"论文 {index} 研究使用图神经网络预测细胞状态，样本来自不同实验。" * 8))
        record = PaperAnalysis(document_id=document.id, title=document.title, source_url=document.source_url,
                               result={"research_question": "细胞状态预测", "methods": "图神经网络",
                                       "data_and_experiments": "原文未说明", "main_findings": ["研究结论"],
                                       "limitations": ["样本有限"], "reproducibility": ["原文未说明"],
                                       "glossary": [], "key_formulas": []})
        db_session.add(record)
        db_session.flush()
        result.append({"analysis_id": record.id, "document_id": document.id})
    db_session.commit()
    return result


def post_compare(client, sources, count=2, **extra):
    return client.post("/api/papers/compare", json={
        "sources": [{"analysis_id": item["analysis_id"]} for item in sources[:count]], **extra})


def assert_empty(db_session):
    assert db_session.scalar(select(func.count()).select_from(PaperComparison)) == 0
    assert db_session.scalar(select(func.count()).select_from(Document).where(Document.source_type == "text")) == 0


@pytest.mark.parametrize("count", [2, 3, 4, 5])
def test_compare_sizes_reload_and_save_default(client, sources, count, db_session):
    subject = client.post("/api/subjects", json={"name": "论文阅读"}).json()
    response = post_compare(client, sources, count, title="细胞预测方法综述", subject_id=subject["id"])
    assert response.status_code == 201, response.text
    result = response.json()
    assert [row["key"] for row in result["rows"]] == [key for key, _ in paper_compare.FIELDS]
    assert all(len(row["cells"]) == count for row in result["rows"])
    assert [ref["analysis_id"] for ref in result["papers"]] == [item["analysis_id"] for item in sources[:count]]
    assert all([cell["ref_no"] for cell in row["cells"]] == list(range(1, count + 1)) for row in result["rows"])
    assert result["created_at"].endswith("+00:00")
    assert "[P1][P2]" in result["review_md"]
    assert all(claim["kind"] == "inferred" for claim in result["review"]["applicability"])
    assert "证据不足" in result["review_md"]
    assert client.get(f"/api/papers/comparisons/{result['id']}").json() == result
    note = client.get(f"/api/documents/{result['note_document_id']}").json()
    assert note["status"] == "ready" and note["subject_id"] == subject["id"]
    assert "论文综述" in note["tags"] and note["source_type"] == "text"
    assert note["id"] in [item["id"] for item in client.get("/api/documents", params={"subject_id": subject["id"]}).json()]
    stored = db_session.get(Document, note["id"])
    content = (documents.STORAGE_ROOT / stored.file_path).read_text(encoding="utf-8")
    assert "图神经网络" in content and "chunk:" in content
    assert all(item["analysis_id"] in content for item in sources[:count])
    assert all(heading in content for heading in ("研究问题", "方法", "数据", "指标", "结论", "局限"))
    assert retrieve(db_session, "图神经网络", [note["id"]])
    assert db_session.get(PaperComparison, result["id"]).source_analysis_ids == [item["analysis_id"] for item in sources[:count]]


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


@pytest.mark.parametrize("form", ["paper_analysis_ids", "analysis_ids", "document_ids", "mixed", "alias"])
def test_id_input_contracts_reuse_analysis(client, sources, monkeypatch, form):
    monkeypatch.setattr(papers, "analyze", lambda *args: pytest.fail("stored analyses must be reused"))
    if form == "mixed":
        body = {"sources": [{"analysis_id": sources[0]["analysis_id"]}, {"document_id": sources[1]["document_id"]}]}
    elif form == "alias":
        body = {"sources": [{"paper_analysis_id": item["analysis_id"]} for item in sources[:2]]}
    else:
        key = "document_id" if form == "document_ids" else "analysis_id"
        body = {form: [item[key] for item in sources[:2]]}
    response = client.post("/api/papers/compare", json={**body, "save_as_note": False})
    assert response.status_code == 201, response.text
    assert response.json()["note_document_id"] is None


@pytest.mark.parametrize("duplicate", ["same_id", "same_document", "document_and_analysis", "url_and_id", "url_fragments"])
def test_duplicates_rejected(client, sources, db_session, duplicate):
    first = {"analysis_id": sources[0]["analysis_id"]}
    second = first
    if duplicate == "same_document":
        stored = db_session.get(PaperAnalysis, sources[0]["analysis_id"])
        newer = PaperAnalysis(document_id=stored.document_id, title=stored.title, source_url=stored.source_url,
                              result=stored.result)
        db_session.add(newer)
        db_session.commit()
        second = {"analysis_id": newer.id}
    elif duplicate == "document_and_analysis":
        second = {"document_id": sources[0]["document_id"]}
    elif duplicate == "url_and_id":
        second = {"url": "https://PAPERS.EXAMPLE/paper0.pdf#page=2"}
    elif duplicate == "url_fragments":
        first = {"url": "https://new.example/paper.pdf#a"}
        second = {"url": "https://NEW.example/paper.pdf#b"}
    result = client.post("/api/papers/compare", json={"sources": [first, second]})
    assert result.status_code == 422 and "重复" in result.json()["detail"]
    assert_empty(db_session)


def test_document_missing_analysis_is_generated(client, sources, db_session):
    db_session.delete(db_session.get(PaperAnalysis, sources[0]["analysis_id"]))
    db_session.commit()
    result = client.post("/api/papers/compare", json={"document_ids": [item["document_id"] for item in sources[:2]]})
    assert result.status_code == 201, result.text
    assert result.json()["papers"][0]["analysis_id"] != sources[0]["analysis_id"]
    assert db_session.scalar(select(func.count()).select_from(PaperAnalysis)) == 6


def test_missing_fields_keep_other_fields(client, sources, db_session):
    record = db_session.get(PaperAnalysis, sources[0]["analysis_id"])
    record.result = {"methods": "图神经网络"}
    db_session.commit()
    response = post_compare(client, sources)
    assert response.status_code == 201, response.text
    result = response.json()
    for cell in result["rows"][3]["cells"]:
        assert cell["status"] == "missing" and cell["text"] == "原文未说明"
        assert cell["evidence"] == [] and cell["reason"] and cell["comparability"] == "unknown"
    assert result["rows"][1]["cells"][0]["evidence"]
    assert result["papers"][0]["analysis_snapshot"] == {"methods": "图神经网络"}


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

    def forge(self, messages, **kwargs):
        result = json.loads(original(self, messages, **kwargs))
        extraction = "字段抽取" in messages[0]["content"]
        if extraction and fault in {"quote", "ref", "locator_and_quote"}:
            evidence = result["fields"][0]["evidence"][0]
            if fault == "ref":
                evidence["ref_no"] = 5
            else:
                evidence["quote"] = "伪造数据"
                if fault == "locator_and_quote":
                    evidence["locator"] = "伪造位置"
        elif extraction and fault == "missing_field":
            result["fields"].pop()
        elif extraction and fault == "duplicate_field":
            result["fields"][-1] = deepcopy(result["fields"][0])
        elif extraction and fault == "field_order":
            result["fields"].reverse()
        elif not extraction:
            claim = result["differences"][0]
            if fault == "claim_ref":
                claim["ref_nos"] = [1, 5]
            elif fault == "claim_coverage":
                claim["evidence"] = claim["evidence"][:1]
            elif fault == "claim_one_ref":
                claim["ref_nos"] = [1]
                claim["evidence"] = claim["evidence"][:1]
            elif fault == "scenario_reported":
                result["applicability"][0]["kind"] = "reported"
            elif fault == "inline_ref":
                claim["text"] += "[P99]"
        return json.dumps(result, ensure_ascii=False)

    monkeypatch.setattr(FakeLLM, "chat", forge)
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

    def vary(self, messages, **kwargs):
        result = json.loads(original(self, messages, **kwargs))
        extraction = "字段抽取" in messages[0]["content"]
        if extraction != (stage == "extract"):
            return json.dumps(result)
        claims = result["fields"] if extraction else [claim for section in result.values() for claim in section]
        for claim in claims:
            for item in claim["evidence"]:
                if variation == "locator":
                    item["locator"] = "伪造位置"
                elif variation == "other_locator":
                    # Even an existing locator must not override the quote's real source.
                    with db.SessionLocal() as session:
                        other = session.scalar(select(Chunk).where(
                            Chunk.document_id == sources[item["ref_no"] - 1]["document_id"], Chunk.ordinal == 1))
                        item["locator"] = f"p.2 [chunk:{other.id}]"
                elif variation == "whitespace":
                    item["quote"] = " \n\t".join(item["quote"])
                elif variation == "nfkc":
                    item["quote"] = unicodedata.normalize("NFKC", item["quote"])
                else:
                    item["quote"] = item["quote"].upper()
        return json.dumps(result)

    monkeypatch.setattr(FakeLLM, "chat", vary)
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

    def forge(self, messages, **kwargs):
        result = json.loads(original(self, messages, **kwargs))
        extraction = "字段抽取" in messages[0]["content"]
        if extraction != (stage == "extract"):
            return json.dumps(result)
        claim = result["fields"][0] if extraction else result["differences"][0]
        item = claim["evidence"][0]
        if fault == "whitespace_only":
            item["quote"] = " \n\t\u3000"
        elif fault == "other_paper":
            item["quote"] = texts[2 - item["ref_no"]].strip()
        elif fault == "joined_sources":
            item["quote"] = texts[item["ref_no"] - 1] + "Another separate source reports 41.8 BLEU."
        elif fault == "paraphrase":
            item["quote"] = "The paper achieves a perfect 100 percent score."
        elif fault == "punctuation":
            item["quote"] = texts[item["ref_no"] - 1].replace(".", ",")
        else:
            item["quote"] = "Additional separate evidence outside the extracted quote."
        return json.dumps(result)

    # Valid source text may be extracted, but review must reuse the exact normalized evidence it received.
    monkeypatch.setattr(FakeLLM, "chat", forge)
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


def test_list_pagination_subject_filter_and_candidates(client, sources):
    subject = client.post("/api/subjects", json={"name": "对比"}).json()["id"]
    first = post_compare(client, sources, subject_id=subject, save_as_note=False).json()
    second = post_compare(client, sources, count=3, save_as_note=False).json()
    listing = client.get("/api/papers/comparisons", params={"limit": 1}).json()
    assert listing["total"] == 2 and listing["items"][0]["id"] == second["id"]
    assert client.get("/api/papers/comparisons", params={"limit": 1, "offset": 1}).json()["items"][0]["id"] == first["id"]
    assert client.get("/api/papers/comparisons", params={"subject_id": subject}).json()["total"] == 1
    assert client.get("/api/papers/comparisons", params={"offset": 5}).json() == {"items": [], "total": 2}
    candidates = client.get("/api/papers", params=[("document_ids", item["document_id"]) for item in sources[:2]]).json()
    assert candidates["total"] == 2 and len(candidates["items"]) == 2
    assert client.get("/api/papers", params={"limit": 1, "offset": 1}).json()["total"] == 6


@pytest.mark.parametrize("path", ["/api/papers", "/api/papers/comparisons"])
@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}])
def test_pagination_validation(client, path, params):
    assert client.get(path, params=params).status_code == 422


def test_note_save_replay_conflict_delete_and_resave(client, sources, db_session, monkeypatch):
    result = post_compare(client, sources, save_as_note=False).json()
    subject = client.post("/api/subjects", json={"name": "目标学科"}).json()["id"]
    path = f"/api/papers/comparisons/{result['id']}/note"
    monkeypatch.setattr(FakeLLM, "chat", lambda *args, **kwargs: pytest.fail("note must reuse snapshot"))
    first = client.post(path, json={"subject_id": subject, "title": "我的综述"})
    assert first.status_code == 200, first.text
    note = first.json()["note_document_id"]
    assert client.post(path, json={"subject_id": subject, "title": "我的综述"}).json() == first.json()
    assert client.post(path, json={"subject_id": subject}).status_code == 409
    other = client.post("/api/subjects", json={"name": "其他学科"}).json()["id"]
    assert client.post(path, json={"subject_id": other, "title": "我的综述"}).status_code == 409
    assert db_session.scalar(select(func.count()).select_from(Document).where(Document.source_type == "text")) == 1
    assert client.delete(f"/api/documents/{note}").status_code == 200
    assert client.get(f"/api/papers/comparisons/{result['id']}").json()["note_document_id"] is None
    resaved = client.post(path, json={"subject_id": subject})
    assert resaved.status_code == 200 and resaved.json()["note_document_id"] != note


def test_concurrent_note_saves_create_one_indexed_document(client, sources, db_session, monkeypatch):
    result = post_compare(client, sources, save_as_note=False).json()
    subject = client.post("/api/subjects", json={"name": "并发"}).json()["id"]
    barrier = Barrier(2)
    original = paper_compare._prepare_note

    def prepare(*args):
        prepared = original(*args)
        barrier.wait(timeout=10)
        return prepared

    monkeypatch.setattr(paper_compare, "_prepare_note", prepare)

    def save(_):
        with db.SessionLocal() as session:
            return paper_compare.save_note(session, result["id"], ComparisonNoteIn(subject_id=subject))

    with ThreadPoolExecutor(max_workers=2) as workers:
        first, second = list(workers.map(save, range(2)))
    assert first == second
    assert db_session.scalar(select(func.count()).select_from(Document).where(Document.source_type == "text")) == 1
    assert db_session.scalar(select(func.count()).select_from(Chunk).where(Chunk.document_id == first["note_document_id"])) > 0


@pytest.mark.parametrize("stage", ["prepare", "index", "file"])
@pytest.mark.parametrize("auto_save", [False, True])
def test_note_failures_clean_files_database_and_fts(client, sources, db_session, monkeypatch, stage, auto_save):
    result = None if auto_save else post_compare(client, sources, save_as_note=False).json()
    subject = client.post("/api/subjects", json={"name": "回滚"}).json()["id"]
    original_index = documents.index_document

    def broken(*args, **kwargs):
        raise OSError("private disk failure")

    def partial_index(*args, **kwargs):
        original_index(*args, **kwargs)
        raise RuntimeError("failed after FTS insertion")

    monkeypatch.setattr(documents, {"prepare": "prepare_index", "index": "index_document", "file": "save_and_index"}[stage],
                        partial_index if stage == "index" else broken)
    if auto_save:
        response = post_compare(client, sources, subject_id=subject)
    else:
        response = client.post(f"/api/papers/comparisons/{result['id']}/note", json={"subject_id": subject})
    assert response.status_code == 502 and "private" not in response.text
    db_session.expire_all()
    assert db_session.scalar(select(func.count()).select_from(Document).where(Document.source_type == "text")) == 0
    assert db_session.scalar(select(func.count()).select_from(PaperComparison)) == (0 if auto_save else 1)
    assert db_session.scalar(text("SELECT COUNT(*) FROM chunk_fts")) == 0
    if result:
        assert db_session.get(PaperComparison, result["id"]).note_document_id is None
    assert list((documents.STORAGE_ROOT / "data" / "uploads").glob("*.txt")) == []


@pytest.mark.parametrize("resource", ["analysis", "document", "subject", "comparison", "note", "linked_document"])
def test_ownership_isolation(client, sources, db_session, resource):
    result = post_compare(client, sources).json()
    foreign_subject = Subject(name="私有", user_id="other")
    db_session.add(foreign_subject)
    db_session.flush()
    path = f"/api/papers/comparisons/{result['id']}"
    if resource == "subject":
        response = post_compare(client, sources, subject_id=foreign_subject.id)
        assert response.status_code == 404
        assert client.get("/api/papers/comparisons", params={"subject_id": foreign_subject.id}).status_code == 404
        assert client.post(path + "/note", json={"subject_id": foreign_subject.id}).status_code == 404
    elif resource == "comparison":
        db_session.get(PaperComparison, result["id"]).user_id = "other"
        db_session.commit()
        assert client.get("/api/papers/comparisons").json() == {"items": [], "total": 0}
        assert client.get(path).status_code == 404
        assert client.get(path + "/export").status_code == 404
        assert client.post(path + "/note", json={"subject_id": foreign_subject.id}).status_code == 404
    elif resource == "note":
        db_session.get(Document, result["note_document_id"]).user_id = "other"
        db_session.commit()
        assert client.get(path).status_code == 404
    else:
        model = PaperAnalysis if resource == "analysis" else Document
        key = "analysis_id" if model is PaperAnalysis else "document_id"
        db_session.get(model, sources[0][key]).user_id = "other"
        db_session.commit()
        body = {"sources": [{key: sources[0][key]}, {"analysis_id": sources[1]["analysis_id"]}]}
        assert client.post("/api/papers/compare", json=body).status_code == 404
        if resource == "linked_document":
            assert post_compare(client, sources).status_code == 404
        assert client.get(path).json()["papers"][0]["source_available"] is False


def test_lists_isolated_between_users(client, sources, db_session, monkeypatch):
    result = post_compare(client, sources).json()
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert client.get("/api/papers").json() == {"items": [], "total": 0}
    assert client.get("/api/papers/comparisons").json() == {"items": [], "total": 0}
    assert client.get(f"/api/papers/comparisons/{result['id']}").status_code == 404
    assert post_compare(client, sources).status_code == 404


@pytest.mark.parametrize("mutation", ["delete", "reindex", "analysis"])
def test_source_changes_during_generation_roll_back(client, sources, db_session, monkeypatch, mutation):
    original = FakeLLM.chat
    changed = False

    def mutate(self, messages, **kwargs):
        nonlocal changed
        result = original(self, messages, **kwargs)
        if not changed:
            changed = True
            with db.SessionLocal() as session:
                if mutation == "delete":
                    session.delete(session.get(Document, sources[0]["document_id"]))
                elif mutation == "reindex":
                    session.scalar(select(Chunk).where(Chunk.document_id == sources[0]["document_id"])).text = "新正文"
                else:
                    session.get(PaperAnalysis, sources[0]["analysis_id"]).result = {"methods": "新方法"}
                session.commit()
        return result

    monkeypatch.setattr(FakeLLM, "chat", mutate)
    response = post_compare(client, sources)
    assert response.status_code in {404, 409, 422}, response.text
    assert_empty(db_session)


def test_history_survives_original_and_analysis_deletion(client, sources, db_session):
    result = post_compare(client, sources).json()
    assert client.delete(f"/api/documents/{sources[0]['document_id']}").status_code == 200
    db_session.delete(db_session.get(PaperAnalysis, sources[1]["analysis_id"]))
    db_session.commit()
    path = f"/api/papers/comparisons/{result['id']}"
    history = client.get(path)
    assert history.status_code == 200, history.text
    assert all(not ref["source_available"] for ref in history.json()["papers"])
    assert history.json()["rows"] == result["rows"]
    assert history.json()["papers"][0]["analysis_snapshot"] == result["papers"][0]["analysis_snapshot"]
    assert client.get(path + "/export").status_code == 200


def test_markdown_csv_export_escape_and_reuse(client, sources, db_session, monkeypatch):
    result = post_compare(client, sources, title="../bad/\"\nname").json()
    record = db_session.get(PaperComparison, result["id"])
    snapshot = deepcopy(record.result)
    snapshot["rows"][0]["cells"][0]["text"] = '=HYPERLINK("x")|引号,"\n下一行'
    record.result = snapshot
    db_session.commit()
    monkeypatch.setattr(FakeLLM, "chat", lambda *args, **kwargs: pytest.fail("export must reuse snapshot"))
    path = f"/api/papers/comparisons/{result['id']}/export"
    md = client.get(path)
    assert md.status_code == 200 and "text/markdown" in md.headers["content-type"]
    assert '\\|引号,"<br>下一行' in md.text and "[P1]" in md.text and "chunk:" in md.text
    assert "../" not in md.headers["content-disposition"] and "attachment" in md.headers["content-disposition"]
    csv_result = client.get(path, params={"format": "csv"})
    rows = list(csv.reader(io.StringIO(csv_result.text)))
    assert rows[1][1] == "'" + snapshot["rows"][0]["cells"][0]["text"]
    assert "text/csv" in csv_result.headers["content-type"]
    assert "## 差异" not in csv_result.text
    assert client.get(path, params={"format": "html"}).status_code == 422


def test_url_reuses_normalized_stored_analysis(client, sources, monkeypatch):
    monkeypatch.setattr(papers, "analyze", lambda *args: pytest.fail("existing URL must be reused"))
    response = client.post("/api/papers/compare", json={"sources": [
        {"url": "https://PAPERS.example/paper0.pdf#page=2"}, {"analysis_id": sources[1]["analysis_id"]}]})
    assert response.status_code == 201, response.text
    assert response.json()["papers"][0]["analysis_id"] == sources[0]["analysis_id"]


def test_new_url_and_partial_failure_keep_completed_single_analysis(client, sources, db_session, monkeypatch):
    calls = []

    def download(url):
        calls.append(url)
        if "broken" in url:
            raise httpx.ConnectError("secret network")
        return httpx.Response(200, text="<title>新论文</title><article>" + "仅摘要研究方法与实验设置。" * 30 + "</article>",
                              request=httpx.Request("GET", url))

    monkeypatch.setattr(papers, "download", download)
    response = client.post("/api/papers/compare", json={"sources": [
        {"url": "https://new.example/good"}, {"url": "https://new.example/broken"}]})
    assert response.status_code == 502 and "下载失败" in response.json()["detail"]
    assert_empty(db_session)
    assert db_session.scalar(select(func.count()).select_from(PaperAnalysis)) == 7
    response = client.post("/api/papers/compare", json={"sources": [
        {"url": "https://new.example/good"}, {"analysis_id": sources[1]["analysis_id"]}]})
    assert response.status_code == 201, response.text
    assert calls == ["https://new.example/good", "https://new.example/broken"]
    assert any("摘要" in warning for warning in response.json()["warnings"])


def test_missing_analysis_model_failure_gives_supplement_message(client, sources, db_session, monkeypatch):
    db_session.delete(db_session.get(PaperAnalysis, sources[0]["analysis_id"]))
    db_session.commit()
    monkeypatch.setattr(FakeLLM, "chat", lambda *args, **kwargs: (_ for _ in ()).throw(LLMError("unavailable")))
    response = client.post("/api/papers/compare", json={"document_ids": [item["document_id"] for item in sources[:2]]})
    assert response.status_code == 502 and "补充" in response.json()["detail"]
    assert_empty(db_session)


def test_default_expiring_session_is_released_during_models(client, sources, monkeypatch):
    factory = sessionmaker(bind=db.engine)
    original = FakeLLM.chat
    with factory() as session:
        def verify(self, messages, **kwargs):
            assert not session.in_transaction()
            payload = json.loads(messages[1]["content"])
            assert len(json.dumps(payload, ensure_ascii=False)) <= (12000 if "sources" in payload else 24000)
            assert kwargs["max_tokens"] == 6000
            return original(self, messages, **kwargs)

        monkeypatch.setattr(FakeLLM, "chat", verify)
        result = paper_compare.compare(session, PaperCompareIn(paper_analysis_ids=[item["analysis_id"] for item in sources[:2]]))
        assert result["note_document_id"]


def test_long_paper_samples_conclusions_and_warns(client, sources, db_session, monkeypatch):
    for index in range(40):
        db_session.add(Chunk(document_id=sources[0]["document_id"], ordinal=index + 1,
                             text=f"原文片段{index}" + "论" * 1800, locator=f"p.{index + 2}"))
    db_session.commit()
    original = FakeLLM.chat
    seen = []

    def inspect(self, messages, **kwargs):
        if "字段抽取" in messages[0]["content"]:
            payload = json.loads(messages[1]["content"])
            if payload["ref_no"] == 1:
                seen.append(payload)
        return original(self, messages, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat", inspect)
    response = post_compare(client, sources)
    assert response.status_code == 201, response.text
    assert "原文片段39" in seen[0]["sources"][-1]["text"]
    assert any("抽样" in warning for warning in response.json()["warnings"])


def test_startup_creates_comparison_table_idempotently(client):
    db.init_db()
    db.init_db()
    with db.engine.connect() as connection:
        columns = {row[1] for row in connection.execute(text("PRAGMA table_info(paper_comparisons)"))}
    assert {"id", "user_id", "title", "subject_id", "source_analysis_ids", "result", "note_document_id", "created_at"} == columns


def test_replayed_note_skips_index_preparation(client, sources, monkeypatch):
    subject = client.post("/api/subjects", json={"name": "复用"}).json()["id"]
    result = post_compare(client, sources, subject_id=subject).json()
    monkeypatch.setattr(paper_compare, "_prepare_note", lambda *args: pytest.fail("replay must skip preparation"))
    response = client.post(f"/api/papers/comparisons/{result['id']}/note", json={"subject_id": subject})
    assert response.status_code == 200 and response.json()["note_document_id"] == result["note_document_id"]


def test_timeout_worker_cannot_publish_late_results(client, sources, db_session, monkeypatch):
    started, release, finished = Event(), Event(), Event()
    original = FakeLLM.chat

    def slow(self, messages, **kwargs):
        started.set()
        release.wait(timeout=5)
        try:
            return original(self, messages, **kwargs)
        finally:
            finished.set()

    monkeypatch.setattr(FakeLLM, "chat", slow)
    monkeypatch.setattr(paper_compare, "TIMEOUT", 0.03)
    try:
        response = post_compare(client, sources)
        assert response.status_code == 504 and started.is_set()
        assert_empty(db_session)
    finally:
        release.set()
        assert finished.wait(timeout=5)
    assert_empty(db_session)


def test_busy_and_overall_deadline_are_chinese(client, sources, db_session, monkeypatch):
    monkeypatch.setattr(papers, "_SLOTS", BoundedSemaphore(0))
    response = post_compare(client, sources)
    assert response.status_code == 503 and "繁忙" in response.json()["detail"]
    assert_empty(db_session)
    monkeypatch.setattr(paper_compare, "REQUEST_TIMEOUT", 0)
    response = post_compare(client, sources)
    assert response.status_code == 504 and "超时" in response.json()["detail"]
    assert_empty(db_session)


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


def test_control_characters_in_legacy_chunks_fit_budget(client, sources, db_session):
    chunk = db_session.scalar(select(Chunk).where(Chunk.document_id == sources[0]["document_id"]))
    chunk.text = "\\\u0000\u0001" * 4000
    db_session.commit()
    response = post_compare(client, sources)
    assert response.status_code == 201, response.text
    assert any("转义" in warning for warning in response.json()["warnings"])


def test_missing_single_analysis_receives_overall_deadline(client, sources, db_session, monkeypatch):
    db_session.delete(db_session.get(PaperAnalysis, sources[0]["analysis_id"]))
    db_session.commit()
    original = papers.analyze
    deadlines = []

    def observe(session, body, *, deadline=None):
        deadlines.append(deadline)
        return original(session, body, deadline=deadline)

    monkeypatch.setattr(papers, "analyze", observe)
    response = client.post("/api/papers/compare", json={"document_ids": [item["document_id"] for item in sources[:2]]})
    assert response.status_code == 201, response.text
    assert len(deadlines) == 1 and deadlines[0] is not None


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


@pytest.fixture
def verified_metrics(sources, db_session, monkeypatch):
    contexts = [{"metric": "accuracy", "dataset": "cells", "split": "test", "task": "classification",
                 "unit": "%", "direction": "higher", "setting": "seed42", "value": str(90 + index)}
                for index in range(2)]
    quotes = []
    for source, context in zip(sources, contexts):
        quote = "; ".join(f"{key}: {value}" for key, value in context.items()) + f"; accuracy {context['value']}%"
        quotes.append(quote)
        db_session.scalar(select(Chunk).where(Chunk.document_id == source["document_id"])).text = quote
    db_session.commit()
    original = FakeLLM.chat

    def grounded(self, messages, **kwargs):
        result = json.loads(original(self, messages, **kwargs))
        if "字段抽取" in messages[0]["content"]:
            payload = json.loads(messages[1]["content"])
            index = payload["ref_no"] - 1
            result["fields"][3].update(text=f"accuracy {contexts[index]['value']}%", status="reported",
                metric_context=contexts[index], evidence=[{"ref_no": index + 1,
                    "locator": payload["sources"][0]["locator"], "quote": quotes[index]}])
        return json.dumps(result)

    monkeypatch.setattr(FakeLLM, "chat", grounded)
    return contexts, quotes, grounded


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


@pytest.mark.parametrize("mutation", ["rebuild", "text", "locator", "analysis", "legacy"])
def test_history_marks_changed_evidence_stale_on_detail_export_and_note(client, sources, db_session, mutation):
    result = post_compare(client, sources, save_as_note=False).json()
    record = db_session.get(PaperComparison, result["id"])
    chunk = db_session.scalar(select(Chunk).where(Chunk.document_id == sources[0]["document_id"]))
    if mutation == "rebuild":
        db_session.delete(chunk)
        db_session.add(Chunk(document_id=sources[0]["document_id"], ordinal=0, locator="p.9", text="新的正文" * 40))
    elif mutation == "text":
        chunk.text += "后续修订"
    elif mutation == "locator":
        chunk.locator = "p.9"
    elif mutation == "analysis":
        db_session.get(PaperAnalysis, sources[0]["analysis_id"]).result = {"methods": "更新分析"}
    else:
        snapshot = deepcopy(record.result)
        snapshot["papers"][0].pop("source_fingerprint")
        record.result = snapshot
    db_session.commit()
    original = deepcopy(record.result)
    path = f"/api/papers/comparisons/{result['id']}"
    current = client.get(path).json()
    ref = current["papers"][0]
    assert ref["source_available"] and ref["stale"]
    assert ref["evidence_status"] == ("unverified" if mutation == "legacy" else "stale")
    assert current["papers"][1]["evidence_status"] == "valid"
    assert current["rows"] == result["rows"]
    assert "重新归档" in " ".join(current["warnings"])
    assert client.get("/api/papers/comparisons").json()["items"][0]["papers"][0]["stale"]
    md = client.get(path + "/export").text
    assert "stale" in md and "重新归档" in md
    assert "证据状态" in client.get(path + "/export", params={"format": "csv"}).text
    subject_id = client.post("/api/subjects", json={"name": "历史笔记"}).json()["id"]
    saved = client.post(path + "/note", json={"subject_id": subject_id})
    assert saved.status_code == 200, saved.text
    assert saved.json()["stale"] and "重新归档" in " ".join(saved.json()["warnings"])
    note = db_session.get(Document, saved.json()["note_document_id"])
    content = (documents.STORAGE_ROOT / note.file_path).read_text(encoding="utf-8")
    assert "stale" in content and "重新归档" in content
    for suffix in ("", "/summary"):
        state = client.get(f"/api/documents/{note.id}{suffix}").json()
        assert state["stale"] and state["warnings"]
    replay = client.post(path + "/note", json={"subject_id": subject_id})
    assert replay.status_code == 200 and replay.json()["stale"]
    db_session.refresh(record)
    assert record.result == original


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


def test_csv_preserves_inference_comparability_reason_and_evidence(client, sources, db_session):
    result = post_compare(client, sources).json()
    record = db_session.get(PaperComparison, result["id"])
    value = deepcopy(record.result)
    value["rows"][1]["cells"][0].update(text="推断可用于其他细胞任务", status="inferred", comparability="not_comparable",
                                       reason='=风险原因,"换行\n后续')
    record.result = value
    db_session.commit()
    response = client.get(f"/api/papers/comparisons/{result['id']}/export", params={"format": "csv"})
    rows = {row[0]: row[1:] for row in csv.reader(io.StringIO(response.text))}
    assert rows["方法"][0] == "推断可用于其他细胞任务"
    assert rows["方法·状态"][0] == "inferred"
    assert rows["方法·可比性"][0] == "not_comparable"
    assert rows["方法·原因"][0] == "'" + value["rows"][1]["cells"][0]["reason"]
    assert json.loads(rows["方法·证据"][0]) == value["rows"][1]["cells"][0]["evidence"]
    assert rows["指标·状态"] == ["missing", "missing"]
    assert rows["指标·可比性"] == ["unknown", "unknown"]
    assert rows["指标·原因"] == [cell["reason"] for cell in value["rows"][3]["cells"]]


def test_export_renders_free_text_as_text_in_target_markdown_parser(client, sources, monkeypatch):
    original = FakeLLM.chat

    def markup(self, messages, **kwargs):
        result = json.loads(original(self, messages, **kwargs))
        if "字段抽取" in messages[0]["content"]:
            result["fields"][0]["text"] = '<img src=x onerror="alert(1)">\n# injected\n[fake](https://bad.example/)\n```html'
        return json.dumps(result)

    monkeypatch.setattr(FakeLLM, "chat", markup)
    result = post_compare(client, sources).json()
    markdown = client.get(f"/api/papers/comparisons/{result['id']}/export").text
    script = r'''
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
const req = createRequire(process.cwd() + '/frontend/package.json');
const React = req('react');
const {renderToStaticMarkup} = req('react-dom/server');
const {default: Markdown} = await import(pathToFileURL(req.resolve('react-markdown')));
const {default: gfm} = await import(pathToFileURL(req.resolve('remark-gfm')));
let input = '';
process.stdin.setEncoding('utf8');
for await (const part of process.stdin) input += part;
process.stdout.write(renderToStaticMarkup(React.createElement(Markdown, {children: input, remarkPlugins: [gfm]})));
'''
    rendered = subprocess.run([shutil.which("node"), "--input-type=module", "-e", script], input=markdown,
                              cwd=Path(__file__).resolve().parents[1], capture_output=True,
                              text=True, encoding="utf-8", timeout=30)
    assert rendered.returncode == 0, rendered.stderr
    soup = BeautifulSoup(rendered.stdout, "html.parser")
    assert soup.find("img") is None
    assert not soup.find("a", href="https://bad.example/")
    assert len(soup.find_all("h1")) == 1 and "injected" not in soup.h1.get_text()
    assert "[P1][P2]" in soup.get_text() and "[P99]" not in soup.get_text()
