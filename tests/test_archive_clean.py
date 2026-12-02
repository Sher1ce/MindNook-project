"""归档正文走清洗+索引链路的回归测试（Q4 遗留：归档写入曾绕过 content_clean）。"""
from types import SimpleNamespace

from sqlalchemy import func, select, text

from app.models import Chunk, Document, Subject
from app.services.materials import archive

MARKDOWN = ("✅ 第一章 极限\n━━━━━━━━\n"
            "极限定义：当 x→a 时，f(x) 趋近于 L。\n🎯 重点：定义域\n") * 5


def test_archive_write_uses_clean_layer(client, db_session):
    subject = Subject(user_id="local", name="高等数学")
    db_session.add(subject)
    db_session.commit()
    job = SimpleNamespace(user_id="local", subject_id=subject.id)
    document = archive._write_document(
        db_session, job, "高等数学", {"overview": "归档概览"}, MARKDOWN)
    db_session.commit()

    saved = db_session.get(Document, document.id)
    assert saved.status == "ready" and saved.source_type == "archive"
    assert saved.content_clean and "极限定义" in saved.content_clean
    assert "✅" not in saved.content_clean and "━━━━" not in saved.content_clean

    stats = saved.clean_stats
    assert isinstance(stats, dict)
    assert stats["chars_before"] == len(MARKDOWN)
    assert stats["chars_after"] < stats["chars_before"]
    assert stats["removed_emoji"] + stats["removed_decor"] > 0
    assert saved.char_count == len(MARKDOWN)

    chunks = db_session.scalar(select(func.count()).select_from(Chunk).where(
        Chunk.document_id == saved.id))
    assert chunks > 0
    fts = db_session.scalar(text("SELECT COUNT(*) FROM chunk_fts WHERE document_id=:id"),
                            {"id": saved.id})
    assert fts > 0

    detail = client.get(f"/api/documents/{saved.id}").json()
    assert detail["has_clean"] is True
    assert detail["clean_stats"] and detail["clean_stats"]["chars_before"] == len(MARKDOWN)
