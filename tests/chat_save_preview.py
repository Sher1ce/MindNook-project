"""Isolated, in-memory server for the chat-save browser acceptance script."""
import os
from pathlib import Path
import sys

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["TESTING"] = "1"
os.environ["EMBEDDINGS"] = "off"
os.environ["DEEPSEEK_API_KEY"] = ""
os.environ["TAVILY_API_KEY"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app import db
from app.main import app
from app.models import ChatMessage, ChatSession, Chunk, Document, Subject


if __name__ == "__main__":
    import uvicorn

    db.init_db()
    with db.SessionLocal() as session:
        subject = Subject(id="chat-save-subject", name="材料力学", icon="📘", color="#496989")
        session.add(subject)
        session.flush()
        document = Document(id="chat-save-document", title="材料力学 · 应力集中", source_type="text",
                            subject_id=subject.id, status="ready", char_count=56)
        session.add(document)
        session.flush()
        session.add(Chunk(document_id=document.id, ordinal=0, locator="第 3 页",
                          text="应力集中是构件孔洞、缺口等几何突变处局部应力显著增大的现象。设计时可通过增大过渡圆角降低峰值应力。"))
        for theme in ("paper", "sunny", "night", "mist", "cartoon"):
            chat = ChatSession(id=f"chat-save-{theme}", title="应力集中与结构设计", document_ids=[document.id])
            session.add(chat)
            session.flush()
            session.add(ChatMessage(session_id=chat.id, role="user", content="什么是应力集中？设计中怎样减轻它？"))
            session.add(ChatMessage(
                id=f"chat-answer-{theme}", session_id=chat.id, role="assistant",
                content="应力集中是构件几何形状突然变化时，局部应力明显高于平均应力的现象。[1]\n\n"
                        "孔洞、缺口和尖锐转角附近通常更容易出现应力集中。设计时可增大过渡圆角、避免截面突变，并检查局部峰值应力。\n\n"
                        "记忆要点：形状变化越平缓，传力路径通常越顺畅。",
                citations=[{"index": 1, "document_id": document.id, "document_title": document.title,
                            "locator": "第 3 页", "quote": "设计时可通过增大过渡圆角降低峰值应力。"}],
                web_citations=[{"index": 1, "title": "应力集中参考资料", "url": "https://example.org/stress",
                                "domain": "example.org", "fetched_at": "2026-11-09T00:00:00Z"}],
            ))
        session.commit()
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]) if len(sys.argv) > 1 else 8013)
