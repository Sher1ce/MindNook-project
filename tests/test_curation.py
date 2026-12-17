"""资域：资料整理的 HTTP 链路、风险门禁和可恢复性回归。"""
import json

import pytest
from sqlalchemy import select, text

from app import db
from app.config import get_settings
from app.models import (
    ChatMessage, ChatSession, Chunk, Document, KnowledgePoint, KnowledgePointDocument,
)
from app.services.materials import documents

BASE = "/api/curation"
NETWORK = "TOP/IP 协议通过三次握手建立可靠的网络连接。传输层 TCP 协议负责可靠传输。"


def rows(client, resource, **params):
    response = client.get(f"{BASE}/{resource}", params=params)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert "total" in payload and "items" in payload
    return payload["items"]


def completed(client, document_id, *, minimum=1):
    from app.services.materials.curation_queue import drain_tasks

    drain_tasks(timeout=10)
    jobs = rows(client, "jobs", document_id=document_id)
    assert len(jobs) >= minimum
    assert all(j["status"] == "done" for j in jobs), jobs
    return jobs


def ingest(client, title="资料", content="这是需要学习的资料正文。", **extra):
    response = client.post("/api/documents/text", json={"title": title, "text": content, **extra})
    assert response.status_code == 200, response.text
    document = response.json()
    assert document["status"] == "ready"
    completed(client, document["id"])
    return document


def content(client, document_id):
    response = client.get(f"/api/documents/{document_id}/content")
    assert response.status_code == 200, response.text
    return response.json()


def subject(client, name, description=""):
    response = client.post("/api/subjects", json={"name": name, "description": description})
    assert response.status_code == 200, response.text
    return response.json()


def snapshot(document_id, *, active=True):
    from app.models.curation_models import active_chunk

    with db.SessionLocal() as session:
        return [tuple(row) for row in session.execute(select(
            Chunk.id, Chunk.ordinal, Chunk.text, Chunk.heading, Chunk.locator,
        ).where(Chunk.document_id == document_id, *([active_chunk()] if active else []))
            .order_by(Chunk.ordinal, Chunk.id))]


def misfile(client):
    math = subject(client, "高等数学", "极限 微分 积分 函数")
    network = subject(client, "计算机网络", "TCP/IP 协议 路由 传输层 网络 三次握手")
    document = ingest(client, "TCP/IP 协议与路由", NETWORK * 5, subject_id=math["id"])
    suggestions = [i for i in rows(client, "items", document_id=document["id"]) if i["kind"] == "misfile"]
    assert suggestions, "明显跨学科误分类应进入待确认队列"
    return document, math, network, suggestions[0]


def test_ready_import_automatically_curates_title_and_summary(client):
    document = ingest(client, "  网络   基础  ")
    assert client.get(f"/api/documents/{document['id']}").json()["title"] == "网络 基础"
    jobs = rows(client, "jobs", document_id=document["id"], status="done")
    assert len(jobs) == 1
    items = rows(client, "items", document_id=document["id"], status="auto_applied")
    title = next(i for i in items if i["kind"] == "title_normalize")
    assert title["risk"] == "low"
    assert title["job_id"] == jobs[0]["id"]
    assert document["id"] in json.dumps(title["evidence"])
    summary = jobs[0].get("summary") or jobs[0]["risk_summary"]
    assert summary["automatic"] >= 1 and summary["pending"] >= 0 and summary["skipped"] >= 0


def test_contextual_ocr_correction_has_source_and_preserves_original(client):
    document = ingest(client, "网络材料", NETWORK)
    assert "TOP/IP" not in content(client, document["id"])["text"]
    assert "TCP/IP" in content(client, document["id"])["text"]
    item = next(i for i in rows(client, "items", document_id=document["id"]) if i["kind"] == "ocr_fix")
    assert (item["risk"], item["status"]) == ("low", "auto_applied")
    evidence = json.dumps(item["evidence"], ensure_ascii=False)
    chunks = snapshot(document["id"], active=False)
    assert document["id"] in evidence and any(c[0] in evidence for c in chunks)
    assert "TOP" in json.dumps(item["before"]) and "TCP" in json.dumps(item["after"])
    with db.SessionLocal() as session:
        original = documents.STORAGE_ROOT / session.get(Document, document["id"]).file_path
        assert original.read_text(encoding="utf-8") == NETWORK


@pytest.mark.parametrize("body", ["TOP 10 排行榜代表前十名。", "变量 TOP = 10，公式 x = TOP + 2。", "正确的 TOP 表示本章约定的参数。"])
def test_ambiguous_top_and_numbers_are_never_automatically_rewritten(client, body):
    document = ingest(client, content=body)
    assert content(client, document["id"])["text"] == body
    assert not [i for i in rows(client, "items", document_id=document["id"])
                if i["kind"] == "ocr_fix" and i["status"] == "auto_applied"]


def test_identical_documents_are_only_linked_and_both_remain_readable(client):
    body = "重复资料中的定理、证明和练习需要保留独立引用。" * 20
    first = ingest(client, "材料甲", body)
    second = ingest(client, "材料乙", body + "\n")
    duplicates = [i for i in rows(client, "items", document_id=second["id"]) if i["kind"] == "duplicate"]
    assert duplicates and any(i["risk"] == "low" and i["status"] == "auto_applied" for i in duplicates)
    assert first["id"] in json.dumps(duplicates)
    assert first["id"] != second["id"]
    assert content(client, first["id"])["text"] == content(client, second["id"])["text"]
    assert set(c[0] for c in snapshot(first["id"])).isdisjoint(c[0] for c in snapshot(second["id"]))


def test_similar_documents_require_confirmation_and_preserve_differences(client):
    body = "相同定义与例题需要逐条核对引用，细节差异不能静默丢失。" * 20
    first = ingest(client, "相近材料甲", body + "第一版条件。")
    second = ingest(client, "相近材料乙", body + "第二版条件。")
    duplicates = [i for i in rows(client, "items", document_id=second["id"]) if i["kind"] == "duplicate"]
    assert duplicates and all(i["risk"] == "high" and i["status"] == "pending" for i in duplicates)
    response = client.post(f"{BASE}/items/{duplicates[0]['id']}/accept")
    assert response.status_code == 200, response.text
    assert content(client, first["id"])["text"].endswith("第一版条件。")
    assert content(client, second["id"])["text"].endswith("第二版条件。")


def test_misfile_is_pending_until_accept_and_moves_subject(client):
    document, math, network, item = misfile(client)
    assert (item["risk"], item["status"]) == ("high", "pending")
    assert client.get(f"/api/documents/{document['id']}").json()["subject_id"] == math["id"]
    response = client.post(f"{BASE}/items/{item['id']}/accept")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "accepted"
    assert client.get(f"/api/documents/{document['id']}").json()["subject_id"] == network["id"]
    assert not [i for i in rows(client, "items", document_id=document["id"], status="pending") if i["id"] == item["id"]]


def test_reject_keeps_original_and_cannot_later_accept(client):
    document, math, _, item = misfile(client)
    response = client.post(f"{BASE}/items/{item['id']}/reject")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "rejected"
    assert client.get(f"/api/documents/{document['id']}").json()["subject_id"] == math["id"]
    assert client.post(f"{BASE}/items/{item['id']}/accept").status_code == 409


def test_rollback_restores_text_title_fts_and_chunk_reference(client):
    document = ingest(client, "  网络   材料  ", NETWORK)
    chunks = snapshot(document["id"])
    item = next(i for i in rows(client, "items", document_id=document["id"]) if i["kind"] == "ocr_fix")
    original_chunk_id = item["before"]["chunk_id"]
    with db.SessionLocal() as session:
        chat = ChatSession(title="引用记录", document_ids=[document["id"]])
        session.add(chat)
        session.flush()
        message = ChatMessage(session_id=chat.id, role="assistant", content="引用原文", citations=[
            {"document_id": document["id"], "chunk_id": original_chunk_id, "locator": chunks[0][4]},
        ])
        session.add(message)
        session.commit()
        message_id = message.id
    job = rows(client, "jobs", document_id=document["id"])[0]
    response = client.post(f"{BASE}/jobs/{job['id']}/rollback")
    assert response.status_code == 200, response.text
    restored = snapshot(document["id"])
    assert [c[0] for c in restored] == [original_chunk_id]
    assert content(client, document["id"])["text"] == NETWORK
    assert client.get(f"/api/documents/{document['id']}").json()["title"] == "  网络   材料  "
    with db.SessionLocal() as session:
        reference = session.get(ChatMessage, message_id).citations[0]
        assert session.get(Chunk, reference["chunk_id"]).text == NETWORK
        assert session.get(Chunk, chunks[0][0]) is not None
        fts = session.execute(text("SELECT chunk_id,text FROM chunk_fts WHERE document_id=:id"), {"id": document["id"]}).all()
        assert (original_chunk_id, NETWORK) in [tuple(row) for row in fts]


def test_rollback_refuses_to_overwrite_subsequent_title_edit(client):
    document = ingest(client, "  网络   材料  ")
    job = rows(client, "jobs", document_id=document["id"])[0]
    response = client.patch(f"/api/documents/{document['id']}", json={"title": "用户新的标题"})
    assert response.status_code == 200, response.text
    response = client.post(f"{BASE}/jobs/{job['id']}/rollback")
    assert response.status_code == 409, response.text
    assert client.get(f"/api/documents/{document['id']}").json()["title"] == "用户新的标题"


def test_rollback_after_accept_unwinds_automatic_and_confirmed_changes(client):
    math = subject(client, "高等数学", "极限 微分 积分 函数")
    network = subject(client, "计算机网络", "TCP/IP 协议 路由 传输层 网络 三次握手")
    document = ingest(client, "  网络   材料  ", NETWORK, subject_id=math["id"])
    job = rows(client, "jobs", document_id=document["id"])[0]
    items = {item["kind"]: item for item in rows(client, "items", document_id=document["id"])}
    misfile_item = items["misfile"]
    assert (misfile_item["risk"], misfile_item["status"]) == ("high", "pending")
    original_chunk_id = items["ocr_fix"]["before"]["chunk_id"]
    assert client.post(f"{BASE}/items/{misfile_item['id']}/accept").status_code == 200
    assert client.get(f"/api/documents/{document['id']}").json()["subject_id"] == network["id"]

    response = client.post(f"{BASE}/jobs/{job['id']}/rollback")
    assert response.status_code == 200, response.text
    restored = client.get(f"/api/documents/{document['id']}").json()
    assert restored["subject_id"] == math["id"]
    assert restored["title"] == "  网络   材料  "
    assert content(client, document["id"])["text"] == NETWORK
    assert [c[0] for c in snapshot(document["id"])] == [original_chunk_id]
    after = {item["id"]: item for item in rows(client, "items", document_id=document["id"])}
    assert after[misfile_item["id"]]["status"] == "accepted"
    assert all(after[items[kind]["id"]]["rolled_back_at"] for kind in ("title_normalize", "ocr_fix", "misfile"))
    job_row = rows(client, "jobs", document_id=document["id"])[0]
    assert job_row["rolled_back_at"] is not None and job_row["summary"]["automatic"] == 0
    assert client.post(f"{BASE}/items/{misfile_item['id']}/accept").status_code == 409
    # A second rollback is idempotent and cannot undo the restored state again.
    assert client.post(f"{BASE}/jobs/{job['id']}/rollback").status_code == 200
    assert content(client, document["id"])["text"] == NETWORK


def test_rollback_after_accept_removes_only_the_knowledge_link(client):
    course = subject(client, "网络课程", "网络传输")
    with db.SessionLocal() as session:
        point = KnowledgePoint(user_id="local", subject_id=course["id"], name="可靠传输")
        session.add(point)
        session.commit()
        point_id = point.id
    document = ingest(client, "可靠传输笔记", "可靠传输要求发送端与接收端对消息完成确认，并根据约定重传。",
                      subject_id=course["id"])
    item = next(i for i in rows(client, "items", document_id=document["id"])
                if i["kind"] == "knowledge_map" and i["after"].get("knowledge_point_id") == point_id)
    job = rows(client, "jobs", document_id=document["id"])[0]
    assert client.post(f"{BASE}/items/{item['id']}/accept").status_code == 200

    def link_count():
        with db.SessionLocal() as session:
            return session.scalar(select(KnowledgePointDocument.id).where(
                KnowledgePointDocument.knowledge_point_id == point_id,
                KnowledgePointDocument.document_id == document["id"]))

    assert link_count() is not None
    assert client.post(f"{BASE}/jobs/{job['id']}/rollback").status_code == 200
    assert link_count() is None
    with db.SessionLocal() as session:
        assert session.get(KnowledgePoint, point_id) is not None, "回滚只撤销关联，不静默删除知识点"


def test_rollback_after_accept_conflicts_when_subject_changed_again(client):
    document, math, network, item = misfile(client)
    job = rows(client, "jobs", document_id=document["id"])[0]
    assert client.post(f"{BASE}/items/{item['id']}/accept").status_code == 200
    third = subject(client, "物理学", "力学 光学 电磁")
    response = client.patch(f"/api/documents/{document['id']}", json={"subject_id": third["id"]})
    assert response.status_code == 200, response.text
    response = client.post(f"{BASE}/jobs/{job['id']}/rollback")
    assert response.status_code == 409, response.text
    assert client.get(f"/api/documents/{document['id']}").json()["subject_id"] == third["id"]
    assert rows(client, "jobs", document_id=document["id"])[0]["rolled_back_at"] is None
    assert next(i for i in rows(client, "items", document_id=document["id"])
                if i["id"] == item["id"])["rolled_back_at"] is None


def test_reindex_keeps_old_references_but_content_and_retrieval_only_use_current_chunks(client, monkeypatch):
    from app.services.materials.parsing import ParsedPage
    from app.services.materials.retrieval import retrieve

    document = ingest(client, "网络", NETWORK)
    prior = snapshot(document["id"])
    with db.SessionLocal() as session:
        original = documents.STORAGE_ROOT / session.get(Document, document["id"]).file_path
        original_bytes = original.read_bytes()
    replacement = "更新版本专用的全新材料，已替换过时的网络内容。"
    monkeypatch.setattr(documents, "parse_file", lambda *args: [ParsedPage(replacement, "p.2")])
    response = client.post(f"/api/documents/{document['id']}/reindex")
    assert response.status_code == 200, response.text
    completed(client, document["id"])
    assert content(client, document["id"])["text"] == replacement
    assert content(client, document["id"])["chunk_count"] == 1
    with db.SessionLocal() as session:
        for chunk in prior:
            assert session.get(Chunk, chunk[0]) is not None, "重索引不能使旧 chunk 引用悬空"
        assert all(hit.chunk.text == replacement for hit in retrieve(session, "", [document["id"]]))
        assert all(hit.chunk.text == replacement for hit in retrieve(session, "网络", [document["id"]]))
        assert original.read_bytes() == original_bytes


def test_repeated_ready_notification_is_idempotent_but_manual_rescan_is_allowed(client):
    from app.services.materials import curation

    document = ingest(client)
    original = rows(client, "jobs", document_id=document["id"])
    with db.SessionLocal() as session:
        for _ in range(3):
            job = curation.create_job(session, "local", document["id"])
            assert job.id == original[0]["id"]
    assert len(rows(client, "jobs", document_id=document["id"])) == 1
    response = client.post(f"{BASE}/scan/{document['id']}")
    assert response.status_code == 202, response.text
    assert len(completed(client, document["id"], minimum=2)) == 2


def test_reindexing_the_same_document_without_content_changes_does_not_duplicate_auto_job(client):
    document = ingest(client, "稳定标题", "同一资料重复解析，正文完全相同，应保持自动任务幂等。")
    initial = rows(client, "jobs", document_id=document["id"])
    for _ in range(2):
        response = client.post(f"/api/documents/{document['id']}/reindex")
        assert response.status_code == 200, response.text
        completed(client, document["id"])
    assert [j["id"] for j in rows(client, "jobs", document_id=document["id"])] == [initial[0]["id"]]


def test_manual_scan_after_ocr_does_not_make_reindex_restore_the_uncorrected_original(client):
    document = ingest(client, "网络原件", NETWORK)
    current_ids = [c[0] for c in snapshot(document["id"])]
    response = client.post(f"{BASE}/scan/{document['id']}")
    assert response.status_code == 202, response.text
    before = completed(client, document["id"], minimum=2)
    assert len(before) == 2
    response = client.post(f"/api/documents/{document['id']}/reindex")
    assert response.status_code == 200, response.text
    completed(client, document["id"])
    assert "TOP/IP" not in content(client, document["id"])["text"]
    assert "TCP/IP" in content(client, document["id"])["text"]
    assert [c[0] for c in snapshot(document["id"])] == current_ids
    assert len(rows(client, "jobs", document_id=document["id"])) == len(before)


def test_user_isolation_for_jobs_items_and_all_mutations(client, monkeypatch):
    document, _, _, item = misfile(client)
    job = rows(client, "jobs", document_id=document["id"])[0]
    monkeypatch.setattr(get_settings(), "default_user_id", "another-user")
    assert rows(client, "jobs") == []
    assert rows(client, "items") == []
    for suffix in (f"scan/{document['id']}", f"items/{item['id']}/accept", f"items/{item['id']}/reject", f"jobs/{job['id']}/rollback"):
        assert client.post(f"{BASE}/{suffix}").status_code == 404
    for resource in ("jobs", "items"):
        response = client.get(f"{BASE}/{resource}", params={"document_id": document["id"]})
        assert response.status_code == 404 or response.json()["items"] == []


def test_duplicate_detection_never_exposes_other_users_document(client, monkeypatch):
    first = ingest(client, "私密资料", "同一正文不能泄露其他用户资料存在。" * 10)
    monkeypatch.setattr(get_settings(), "default_user_id", "another-user")
    second = ingest(client, "我的资料", "同一正文不能泄露其他用户资料存在。" * 10)
    items = rows(client, "items", document_id=second["id"])
    assert first["id"] not in json.dumps(items)
    assert not [item for item in items if item["kind"] == "duplicate"]


@pytest.mark.parametrize("resource,status", [("jobs", "invalid"), ("items", "invalid")])
def test_invalid_status_filters_are_rejected(client, resource, status):
    assert client.get(f"{BASE}/{resource}", params={"status": status}).status_code == 422


def test_failed_import_never_creates_curation_job(client):
    response = client.post("/api/documents/upload", files={"file": ("empty.txt", b"")})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "failed"
    assert rows(client, "jobs", document_id=response.json()["id"]) == []


def test_text_file_upload_also_triggers_and_applies_curation(client):
    response = client.post("/api/documents/upload", files={
        "file": ("  OCR 网络   笔记 .txt", NETWORK.encode("utf-8"), "text/plain"),
    })
    assert response.status_code == 200, response.text
    document = response.json()
    assert document["status"] == "ready"
    completed(client, document["id"])
    item = next(i for i in rows(client, "items", document_id=document["id"])
                if i["kind"] == "title_normalize")
    assert item["status"] == "auto_applied"
    assert client.get(f"/api/documents/{document['id']}").json()["title"] == "OCR 网络 笔记"
    assert "TCP/IP" in content(client, document["id"])["text"]


def test_reindex_during_queued_job_succeeds_and_old_job_fails_revalidation(client, monkeypatch):
    from app.models.curation_models import DocumentVersion
    from app.services.materials.curation_queue import drain_tasks
    from app.services.materials.parsing import ParsedPage

    document = client.post("/api/documents/text", json={"title": "网络材料", "text": NETWORK}).json()
    assert document["status"] == "ready"
    assert rows(client, "jobs", document_id=document["id"], status="queued")
    replacement = "替换后的正文，不再包含网络协议内容。"
    monkeypatch.setattr(documents, "parse_file", lambda *args: [ParsedPage(replacement, "p.1")])
    response = client.post(f"/api/documents/{document['id']}/reindex")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ready", "活动治理任务不能把用户的重索引变成导入失败"
    drain_tasks()
    jobs = rows(client, "jobs", document_id=document["id"])
    assert sorted(j["status"] for j in jobs) == ["done", "failed"], (
        "旧任务应因输入变化失败；跳过的自动入队由任务结束后补扫，不再需要手动重扫")
    assert "变化" in next(j["error"] for j in jobs if j["status"] == "failed")
    assert content(client, document["id"])["text"] == replacement
    rescanned = next(j for j in jobs if j["status"] == "done")
    with db.SessionLocal() as session:
        snapshot = session.scalar(select(DocumentVersion.snapshot).where(
            DocumentVersion.job_id == rescanned["id"]))
    assert replacement in json.dumps(snapshot, ensure_ascii=False), "补扫任务必须分析重索引后的新内容"
