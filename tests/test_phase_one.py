import json
import sys
from types import SimpleNamespace

import pytest

from app.models import Document
from app.services.agent import agent_stream, research
from app.services.materials import document_ingest, documents, parsing
from scripts import verify_gate
from test_pdf_ocr_workflow import make_pdf, local_ocr  # noqa: F401


@pytest.mark.parametrize("result", [(False, "1 failed"), (True, "1 skipped")])
def test_deployment_guard(monkeypatch, result):
    calls = []

    def run(cmd):
        calls.append(cmd)
        assert "scripts/deploy_cloud.py" not in cmd
        return result if "pytest" in cmd else (True, "ok")

    monkeypatch.setattr(verify_gate, "_run", run)
    monkeypatch.setattr(sys, "argv", ["gate", "--deploy"])
    assert verify_gate.main() == 1
    assert set(verify_gate.CORE_TESTS).issubset(calls[-1])


def test_restart(client, monkeypatch):
    queued = []
    monkeypatch.setattr(document_ingest, "enqueue_background_index", lambda key, **kw: queued.append(key))
    response = client.post("/api/documents/upload", files={"file": ("test.pdf", b"pdf", "application/pdf")},
                           data={"background": "true", "ai_enhance": "true", "auto_classify": "false"})
    assert response.status_code == 200, response.text
    queued.clear()
    assert document_ingest.recover_processing_documents() == 1
    seen = []

    def parse(path, source_type, ai_enhance=False):
        seen.append(ai_enhance)
        return [parsing.ParsedPage("Recovered text " * 20, "p.1")]

    monkeypatch.setattr(documents, "parse_file", parse)
    assert document_ingest._run_background_index(queued[0])
    assert seen == [True]


def test_retry(client, db_session, make_pdf, local_ocr, monkeypatch):  # noqa: F811
    from app.services.materials import ocr

    extract = ocr.extract_items
    words = iter(["Elasticity of materials", "Conservation of momentum", "Thermal conductivity"])

    def distinct_text(path):
        items = extract(path)
        items[0]["text"] = next(words)
        return items

    monkeypatch.setattr(ocr, "extract_items", distinct_text)
    path = make_pdf(("", True), ("", True), ("", True))
    monkeypatch.setattr(parsing, "MAX_PDF_OCR_PAGES", 0)
    response = client.post("/api/documents/upload", files={"file": ("scan.pdf", path.read_bytes(), "application/pdf")},
                           data={"background": "false", "auto_classify": "false"})
    assert response.status_code == 200, response.text
    doc = response.json()
    url = "/api/documents/" + doc["id"]
    retry = url + "/ocr/retry"
    assert client.get(url).json()["pending_pages"] == [1, 2, 3]
    assert client.get("/api/documents").json()[0]["total_pages"] == 3
    monkeypatch.setattr(parsing, "MAX_PDF_OCR_PAGES", 5)
    assert client.post(retry, json={"pages": [0]}).status_code == 422
    partial = client.post(retry, json={"pages": [2, 2]}).json()
    assert partial["pending_pages"] == [1, 3] and partial["indexed_pages"] == 1
    client.post(retry, json={"pages": [2]})
    assert len(local_ocr) == 1
    response = client.post(retry)
    assert response.status_code == 200, response.text
    complete = response.json()
    assert complete["ocr_status"] == "complete" and complete["pending_pages"] == []
    assert len(local_ocr) == 3
    row = db_session.get(Document, doc["id"])
    row.user_id = "another"
    db_session.commit()
    assert client.post(retry).status_code == 404


def test_citations():
    chunk = SimpleNamespace(id="c", document_id="d", locator="p.12#3", text="text")
    plan = SimpleNamespace(hits=[SimpleNamespace(chunk=chunk, document_title="title")], agent=None)
    ref = research.local_citation_map(plan)[1]
    assert (ref["chunk_id"], ref["page"]) == ("c", 12)
    item = dict(chunk_id="c", doc_id="d", title="title", locator=chunk.locator, text="text", citation_index=1)
    messages = [{"role": "assistant", "tool_calls": [{"id": "x", "function": {"name": "search_chunks"}}]},
                {"role": "tool", "tool_call_id": "x", "content": json.dumps({"data": {"items": [item]}})}]
    assert agent_stream.visible_citations(messages, 0)[1] == ref
