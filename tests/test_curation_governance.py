"""资域：资料治理残留——版本读取、退休片段清理、补扫与待核项确认。"""
import json

from sqlalchemy import select

from app import db
from app.config import get_settings
from app.models.curation_models import (
    CurationJob, CurationRetiredChunk, DocumentVersion,
)
from app.models import Chunk, Document, now
from app.services.materials import curation, documents
from app.services.materials.parsing import ParsedPage

BASE = "/api/curation"
PLAIN = "这是一份用于版本与清理校验的普通资料正文，内容不含任何特殊标记。"
OCR = "TOP/IP 协议通过三次握手建立可靠的网络连接。传输层 TCP 协议负责可靠传输。"


def drain():
    from app.services.materials.curation_queue import drain_tasks

    drain_tasks(timeout=10)


def ingest(client, title="资料", content=PLAIN):
    response = client.post("/api/documents/text", json={"title": title, "text": content})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ready"
    drain()
    return response.json()


def reindex(client, monkeypatch, document_id, text):
    monkeypatch.setattr(documents, "parse_file", lambda *args: [ParsedPage(text, "p.1")])
    response = client.post(f"/api/documents/{document_id}/reindex")
    assert response.status_code == 200, response.text
    drain()
    return response.json()


def reindex_only(client, monkeypatch, document_id, text):
    """Reindex without draining: keeps a queued job active for follow-up assertions."""
    monkeypatch.setattr(documents, "parse_file", lambda *args: [ParsedPage(text, "p.1")])
    response = client.post(f"/api/documents/{document_id}/reindex")
    assert response.status_code == 200, response.text
    return response.json()


def jobs(client, document_id):
    return client.get(f"{BASE}/jobs", params={"document_id": document_id}).json()["items"]


def items(client, document_id, status=None):
    params = {"document_id": document_id, **({"status": status} if status else {})}
    return client.get(f"{BASE}/items", params=params).json()["items"]


def retired_ids():
    with db.SessionLocal() as session:
        return set(session.scalars(select(CurationRetiredChunk.chunk_id)))


def chunk_ids():
    with db.SessionLocal() as session:
        return set(session.scalars(select(Chunk.id)))


def other_user_document(document_id="other-document"):
    """A ready-for-read document that is invisible to the default user."""
    with db.SessionLocal() as session:
        document = Document(id=document_id, user_id="another-user", title="别人的资料",
                            source_type="text", status="processing")
        session.add(document)
        session.flush()
        version = DocumentVersion(
            user_id="another-user", document_id=document.id, reason="reindex",
            content_hash="0" * 64,
            snapshot={"id": document.id, "user_id": "another-user", "title": "别人的资料",
                      "subject_id": None, "chapter_id": None, "tags": [],
                      "char_count": 6, "chunks": []})
        session.add(version)
        session.commit()
        return document.id, version.id


# ---------------------------------------------------------------- 版本读取接口

def test_version_list_and_detail_are_readable_and_idempotent(client):
    document = ingest(client, "版本资料")
    url = f"/api/documents/{document['id']}/versions"
    first = client.get(url)
    assert first.status_code == 200, first.text
    payload = first.json()
    assert payload["total"] == 2
    reasons = [version["reason"] for version in payload["items"]]
    assert set(reasons) == {"curation_input", "curation_output"}
    listed = payload["items"][0]
    assert {"id", "document_id", "job_id", "content_hash", "created_at", "title",
            "chunk_count", "char_count", "tags"} <= set(listed)
    assert "snapshot" not in listed, "列表接口不回传整份快照"
    assert client.get(url).json() == payload, "版本列表读取必须幂等"

    detail_url = f"{url}/{listed['id']}"
    detail = client.get(detail_url)
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["snapshot"]["chunks"], "单版本内容包含完整快照"
    assert PLAIN in json.dumps(body["snapshot"], ensure_ascii=False)
    assert client.get(detail_url).json() == body, "单版本读取必须幂等"

    assert client.get(f"{url}/missing-version").status_code == 404
    assert client.get(url, params={"limit": 0}).status_code == 422
    assert client.get(url, params={"offset": -1}).status_code == 422
    assert len(client.get(url, params={"limit": 1}).json()["items"]) == 1


def test_version_reads_are_user_scoped(client):
    document = ingest(client, "我的版本资料")
    other_document, other_version = other_user_document()
    assert client.get(f"/api/documents/{other_document}/versions").status_code == 404
    mine = client.get(f"/api/documents/{document['id']}/versions").json()
    assert all(version["document_id"] == document["id"] for version in mine["items"])
    response = client.get(f"/api/documents/{document['id']}/versions/{other_version}")
    assert response.status_code == 404, "跨用户版本号不能通过文档 ID 读取"


def test_version_detail_is_scoped_to_its_own_document(client):
    first = ingest(client, "版本归属甲")
    second = ingest(client, "版本归属乙", PLAIN + "另一份资料。")
    version = client.get(f"/api/documents/{second['id']}/versions").json()["items"][0]
    # 本人的版本号挂到另一份文档下同样 404：文档与版本必须成对匹配。
    assert client.get(f"/api/documents/{first['id']}/versions/{version['id']}").status_code == 404
    own = client.get(f"/api/documents/{second['id']}/versions/{version['id']}")
    assert own.status_code == 200 and own.json()["document_id"] == second["id"]


# ------------------------------------------------------------ 退休片段清理

def test_gc_dry_run_reports_without_deleting(client, monkeypatch):
    document = ingest(client, "清理资料")
    reindex(client, monkeypatch, document["id"], "重索引后的普通正文，用来制造退休片段。")
    retired = retired_ids()
    assert retired, "重索引应留下退休片段"
    chunks = chunk_ids()

    response = client.post(f"{BASE}/gc/retired-chunks")
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["dry_run"] is True
    assert report["reclaimable"] == len(retired)
    assert report["deleted"] == 0, "dry-run 不得删除任何片段"
    assert report["reasons"] == {} and report["protected"] == 0
    assert retired_ids() == retired and chunk_ids() == chunks, "dry-run 之后库内容必须原样"
    assert report["audit_id"]

    runs = client.get(f"{BASE}/gc/runs").json()
    assert runs["total"] == 1 and runs["items"][0]["dry_run"] is True
    assert client.get(f"{BASE}/gc/runs").json()["items"][0]["scanned"] == len(retired)


def test_gc_confirm_deletes_only_collectible_and_is_idempotent(client, monkeypatch):
    document = ingest(client, "清理资料")
    reindex(client, monkeypatch, document["id"], "重索引后的普通正文，用来制造退休片段。")
    retired = retired_ids()
    chunk_total = len(chunk_ids())

    response = client.post(f"{BASE}/gc/retired-chunks", params={"confirm": "true"})
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["dry_run"] is False and report["deleted"] == len(retired)
    assert retired_ids() == set(), "确认清理后退休标记一并移除"
    assert len(chunk_ids()) == chunk_total - len(retired)

    # 历史版本引用不悬空：快照自带全文，仍能读回原文。
    versions = client.get(f"/api/documents/{document['id']}/versions").json()["items"]
    reindexed = next(version for version in versions if version["reason"] == "reindex")
    detail = client.get(f"/api/documents/{document['id']}/versions/{reindexed['id']}").json()
    assert PLAIN in json.dumps(detail["snapshot"], ensure_ascii=False)

    again = client.post(f"{BASE}/gc/retired-chunks", params={"confirm": "true"})
    assert again.status_code == 200, again.text
    assert again.json()["deleted"] == 0 and again.json()["reclaimable"] == 0
    assert again.json()["dry_run"] is False
    assert client.get(f"{BASE}/gc/runs").json()["total"] == 2


def test_gc_limit_defers_remaining_batches_and_audits(client, monkeypatch):
    long_a = "第一批原文档正文，用于验证分批清理不会误删。" * 60
    long_b = "重索引之后的新正文内容，同样不含任何特殊标记。" * 60
    document = ingest(client, "分批清理资料", long_a)
    reindex(client, monkeypatch, document["id"], long_b)
    retired = retired_ids()
    assert len(retired) >= 2, "需要有多个退休片段才能验证分批"

    first = client.post(f"{BASE}/gc/retired-chunks",
                        params={"confirm": "true", "limit": 1}).json()
    assert first["dry_run"] is False and first["deleted"] == 1
    assert first["reclaimable"] == len(retired)
    assert first["deferred"] == len(retired) - 1, "超过 limit 的部分必须留到下一批"
    assert len(first["deleted_sample"]) == 1, "审计记录保留被删片段样本"
    removed = {entry["chunk_id"] for entry in first["deleted_sample"]}
    assert removed <= retired and retired - retired_ids() == removed
    assert first["audit_id"]

    remaining = retired_ids()
    second = client.post(f"{BASE}/gc/retired-chunks",
                         params={"confirm": "true", "limit": 100}).json()
    assert second["deleted"] == len(remaining) and second["deferred"] == 0
    assert retired_ids() == set()
    assert client.get(f"{BASE}/gc/runs").json()["total"] == 2


def test_gc_keeps_item_references_and_cleans_other_documents(client, monkeypatch):
    plain = ingest(client, "普通资料")
    curated = ingest(client, "网络原件", OCR)
    reindex(client, monkeypatch, plain["id"], "普通资料的新正文，用于制造可清理片段。")
    reindex(client, monkeypatch, curated["id"], "网络资料的新正文，旧片段仍被治理证据引用。")
    collectible = retired_ids()
    assert collectible

    response = client.post(f"{BASE}/gc/retired-chunks")
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["protected"] >= 1
    assert report["reasons"].get("item", 0) >= 1, "curation item 引用的片段必须保留"
    assert report["reclaimable"] == len(collectible) - report["protected"]
    item_refs = {entry["chunk_id"] for entry in report["sample"]
                 if "item" in entry["reasons"]}
    assert item_refs and item_refs <= retired_ids()

    cleaned = client.post(f"{BASE}/gc/retired-chunks", params={"confirm": "true"}).json()
    assert cleaned["deleted"] == report["reclaimable"]
    assert retired_ids() == item_refs, "被证据引用的片段在清理后仍保留"
    assert item_refs <= chunk_ids()
    assert any(item["kind"] == "ocr_fix" for item in items(client, curated["id"]))


def test_gc_protects_incomplete_version_references(client, monkeypatch):
    document = ingest(client, "版本保护资料")
    reindex(client, monkeypatch, document["id"], "重索引后的正文，用于验证版本引用保护。")
    retired = retired_ids()
    assert retired
    chunk_id = sorted(retired)[0]
    with db.SessionLocal() as session:
        session.add(DocumentVersion(
            user_id="local", document_id=document["id"], reason="reindex",
            content_hash="1" * 64, snapshot={"chunks": [{"id": chunk_id}]}))
        session.commit()

    report = client.post(f"{BASE}/gc/retired-chunks").json()
    protected = {entry["chunk_id"]: entry["reasons"] for entry in report["sample"]}
    assert protected.get(chunk_id) == ["version"], "快照缺全文的引用必须阻止清理"
    assert report["reasons"].get("version") == 1
    assert report["reclaimable"] == len(retired) - 1
    client.post(f"{BASE}/gc/retired-chunks", params={"confirm": "true"})
    assert chunk_id in chunk_ids(), "版本快照缺全文时不得删除片段"


def test_gc_scope_and_authorization(client, monkeypatch):
    document = ingest(client, "范围资料")
    reindex(client, monkeypatch, document["id"], "范围测试用的重索引正文。")
    other_document, _ = other_user_document()

    assert client.post(f"{BASE}/gc/retired-chunks",
                       params={"document_id": "missing"}).status_code == 404
    assert client.post(f"{BASE}/gc/retired-chunks",
                       params={"document_id": other_document}).status_code == 404
    assert client.get(f"{BASE}/gc/runs",
                      params={"document_id": other_document}).status_code == 404
    assert client.post(f"{BASE}/gc/retired-chunks",
                       params={"limit": 0}).status_code == 422

    scoped = client.post(f"{BASE}/gc/retired-chunks",
                         params={"document_id": document["id"]}).json()
    assert scoped["document_id"] == document["id"]
    assert scoped["reclaimable"] == len(retired_ids())
    assert client.get(f"{BASE}/gc/runs",
                      params={"document_id": document["id"]}).json()["total"] == 1


# -------------------------------------------------------------- 重索引补扫

def test_reindex_without_active_job_enqueues_curation_automatically(client, monkeypatch):
    document = ingest(client, "补扫资料")
    before = jobs(client, document["id"])
    assert [job["status"] for job in before] == ["done"]

    reindex(client, monkeypatch, document["id"], "补扫资料的新正文，重索引后应自动再治理一次。")
    after = jobs(client, document["id"])
    assert len(after) == 2 and sorted(job["status"] for job in after) == ["done", "done"]
    rescanned = next(job for job in after if job["id"] != before[0]["id"])
    assert not rescanned["rescan_requested"]
    with db.SessionLocal() as session:
        snapshot = session.scalar(select(DocumentVersion.snapshot).where(
            DocumentVersion.job_id == rescanned["id"]))
    assert "补扫资料的新正文" in json.dumps(snapshot, ensure_ascii=False)


def test_reindex_identical_content_reuses_previous_job(client):
    document = ingest(client, "幂等重索引资料", PLAIN)
    before = jobs(client, document["id"])
    assert [job["status"] for job in before] == ["done"]

    # 同一份原文件重新解析：内容与片段定位都不变，必须命中自动任务幂等键。
    response = client.post(f"/api/documents/{document['id']}/reindex")
    assert response.status_code == 200, response.text
    drain()
    after = jobs(client, document["id"])
    assert len(after) == 1 and after[0]["id"] == before[0]["id"], (
        "内容未变的重索引必须复用原自动任务，不得重复建 job")


def test_reindex_during_active_job_follows_up_after_it_settles(client, monkeypatch):
    document = ingest(client, "补扫资料", PLAIN)
    initial = jobs(client, document["id"])[0]
    with db.SessionLocal() as session:
        active_id = curation.create_job(session, "local", document["id"], manual=True).id

    reindex_only(client, monkeypatch, document["id"],
                 "活动任务期间写入的新正文，旧任务结束后必须自动补扫。")
    assert len(jobs(client, document["id"])) == 2, "活动任务期间不重复入队"
    with db.SessionLocal() as session:
        assert session.get(CurationJob, active_id).rescan_requested is True

    # 旧任务带着过期输入开始，必然以失败收场，并在收尾时自行补扫新输入。
    curation.run_job(active_id)
    drain()

    final = jobs(client, document["id"])
    assert len(final) == 3, "旧任务 + 自动补扫各产生一个任务"
    assert sorted(job["status"] for job in final) == ["done", "done", "failed"]
    assert all(not job["rescan_requested"] for job in final), "补扫标记必须清掉"
    follow_up = next(job for job in final
                     if job["id"] not in {initial["id"], active_id})
    with db.SessionLocal() as session:
        snapshot = session.scalar(select(DocumentVersion.snapshot).where(
            DocumentVersion.job_id == follow_up["id"]))
    assert "活动任务期间写入的新正文" in json.dumps(snapshot, ensure_ascii=False)


def test_rescan_flag_survives_active_job_and_recovery_scans_once(client, monkeypatch):
    document = ingest(client, "补扫资料")
    with db.SessionLocal() as session:
        active = curation.create_job(session, "local", document["id"], manual=True)
        active_id = active.id
    reindex(client, monkeypatch, document["id"],
            "活动任务期间写入的新正文，任务结束后必须自动补扫。")
    with db.SessionLocal() as session:
        assert session.get(CurationJob, active_id).rescan_requested is True
    assert len(jobs(client, document["id"])) == 2, "活动任务期间不重复入队"

    # 任务结束（无论是正常完成、失败还是租约被接管）后由巡查补扫。
    with db.SessionLocal() as session:
        job = session.get(CurationJob, active_id)
        job.status, job.finished_at = "done", now()
        session.commit()
    created = curation.follow_up_rescans()
    assert len(created) == 1, "同一文档的补扫标记只产生一个任务"
    drain()
    assert curation.follow_up_rescans() == [], "补扫必须幂等"
    final = jobs(client, document["id"])
    assert len(final) == 3 and set(job["status"] for job in final) == {"done"}
    with db.SessionLocal() as session:
        snapshot = session.scalar(select(DocumentVersion.snapshot).where(
            DocumentVersion.job_id == created[0]))
    assert "活动任务期间写入的新正文" in json.dumps(snapshot, ensure_ascii=False)


def test_rollback_drops_pending_rescan(client):
    document = ingest(client, "网络原件", OCR)
    job = jobs(client, document["id"])[0]
    with db.SessionLocal() as session:
        record = session.get(CurationJob, job["id"])
        record.rescan_requested = True
        session.commit()

    response = client.post(f"{BASE}/jobs/{job['id']}/rollback")
    assert response.status_code == 200, response.text
    assert jobs(client, document["id"])[0]["rescan_requested"] is False, (
        "回滚恢复的是治理前原文，补扫会再次自动应用低风险改动，必须撤销标记")
    assert curation.follow_up_rescans() == []


# ------------------------------------------------------- split/other 显式确认

def test_split_accept_requires_confirm_and_only_marks(client):
    body = "A. 选项一\nB. 选项二"
    document = ingest(client, "题型资料", body)
    split = next(item for item in items(client, document["id"]) if item["kind"] == "split")
    assert split["status"] == "pending"

    refused = client.post(f"{BASE}/items/{split['id']}/accept")
    assert refused.status_code == 409, refused.text
    assert next(item for item in items(client, document["id"])
                if item["id"] == split["id"])["status"] == "pending"

    accepted = client.post(f"{BASE}/items/{split['id']}/accept", params={"confirm": "true"})
    assert accepted.status_code == 200, accepted.text
    marked = accepted.json()
    assert marked["status"] == "accepted"
    assert marked["after"]["acknowledged"] is True and marked["after"]["acknowledged_at"]
    assert "未生成子文档" in marked["after"]["note"], "标记必须写明不生成子文档的理由"
    assert client.get(f"/api/documents/{document['id']}/content").json()["text"] == body, (
        "确认待核项只做标记，不生成子文档、不改原文")
    summary = jobs(client, document["id"])[0]["summary"]
    assert summary["reviewed"] == 1 and summary["reviewed_kinds"] == {"split": 1}
    assert "已核对1项" in summary["text"]

    repeat = client.post(f"{BASE}/items/{split['id']}/accept")
    assert repeat.status_code == 200, "重复确认同一项保持幂等"
    assert repeat.json()["status"] == "accepted"


def test_other_accept_requires_confirm_and_marks_only(client):
    body = "公式 $x + y = 1 需要人工核对。"
    document = ingest(client, "公式资料", body)
    other = next(item for item in items(client, document["id"]) if item["kind"] == "other")
    assert other["risk"] == "high" and other["status"] == "pending"
    assert client.post(f"{BASE}/items/{other['id']}/accept").status_code == 409
    assert next(item for item in items(client, document["id"])
                if item["id"] == other["id"])["status"] == "pending"
    accepted = client.post(f"{BASE}/items/{other['id']}/accept", params={"confirm": "true"})
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "accepted"
    assert accepted.json()["after"]["acknowledged"] is True
    assert "未改写原文" in accepted.json()["after"]["note"]
    assert client.get(f"/api/documents/{document['id']}/content").json()["text"] == body


def test_acknowledged_review_item_rolls_back_without_touching_text(client):
    body = "A. 选项一\nB. 选项二"
    document = ingest(client, "题型资料", body)
    split = next(item for item in items(client, document["id"]) if item["kind"] == "split")
    client.post(f"{BASE}/items/{split['id']}/accept", params={"confirm": "true"})
    job = jobs(client, document["id"])[0]
    response = client.post(f"{BASE}/jobs/{job['id']}/rollback")
    assert response.status_code == 200, response.text
    rolled = next(item for item in items(client, document["id"]) if item["id"] == split["id"])
    assert rolled["rolled_back_at"] is not None
    assert client.get(f"/api/documents/{document['id']}/content").json()["text"] == body
    assert jobs(client, document["id"])[0]["summary"]["reviewed"] == 0


def test_review_accept_is_user_scoped(client, monkeypatch):
    document = ingest(client, "题型资料", "A. 选项一\nB. 选项二")
    split = next(item for item in items(client, document["id"]) if item["kind"] == "split")
    monkeypatch.setattr(get_settings(), "default_user_id", "another-user")
    response = client.post(f"{BASE}/items/{split['id']}/accept", params={"confirm": "true"})
    assert response.status_code == 404, "跨用户不能确认别人的待核建议"
