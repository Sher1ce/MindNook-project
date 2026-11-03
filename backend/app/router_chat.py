import re

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .llm import get_llm
from .models import ChatMessage, ChatSession, now
from .schemas import ChatOut, MessageIn, MessageOut, OK, SessionIn, SessionOut, TitleIn
from .services import prompts
from .services.documents import owned, validate_documents
from .services.retrieval import retrieve

router = APIRouter(prefix="/chat/sessions", tags=["对话"])


def session_out(db: Session, session: ChatSession):
    count = db.scalar(select(func.count()).select_from(ChatMessage).where(
        ChatMessage.session_id == session.id
    ))
    return SessionOut(
        **{key: getattr(session, key) for key in SessionOut.model_fields if key != "message_count"},
        message_count=count,
    )


@router.post("", response_model=SessionOut)
def create_session(body: SessionIn, db: Session = Depends(get_db)):
    validate_documents(db, body.document_ids)
    session = ChatSession(title=body.title or "新对话", document_ids=body.document_ids)
    db.add(session)
    db.commit()
    return session_out(db, session)


@router.get("", response_model=list[SessionOut])
def list_sessions(db: Session = Depends(get_db)):
    sessions = db.scalars(select(ChatSession).where(
        ChatSession.user_id == get_settings().default_user_id
    ).order_by(ChatSession.updated_at.desc()))
    return [session_out(db, session) for session in sessions]


@router.get("/{session_id}", response_model=SessionOut)
def get_session(session_id: str, db: Session = Depends(get_db)):
    return session_out(db, owned(db, ChatSession, session_id))


@router.get("/{session_id}/messages", response_model=list[MessageOut])
def list_messages(session_id: str, db: Session = Depends(get_db)):
    owned(db, ChatSession, session_id)
    return db.scalars(select(ChatMessage).where(
        ChatMessage.session_id == session_id
    ).order_by(ChatMessage.created_at)).all()


@router.post("/{session_id}/messages", response_model=ChatOut)
def send_message(session_id: str, body: MessageIn, db: Session = Depends(get_db)):
    session = owned(db, ChatSession, session_id)
    llm = get_llm()
    # 显式传入空数组表示全库；省略该字段时继承会话范围。
    identifiers = body.document_ids if "document_ids" in body.model_fields_set else session.document_ids
    validate_documents(db, identifiers)
    hits = retrieve(db, body.content, identifiers)
    history = db.scalars(select(ChatMessage).where(
        ChatMessage.session_id == session_id
    ).order_by(ChatMessage.created_at.desc()).limit(20)).all()
    messages = [{"role": "system", "content": prompts.CHAT + "\n资料上下文：\n" + prompts.context(hits)}]
    messages.extend({"role": item.role, "content": item.content} for item in reversed(history))
    messages.append({"role": "user", "content": body.content})
    content = llm.chat(messages)
    available = {index: hit for index, hit in enumerate(hits, 1)}
    # 同时移除无效正文编号，使正文引用与返回的引用列表一致。
    content = re.sub(r"\[(\d+)\]", lambda match: match.group() if int(match[1]) in available else "", content)
    indices = list(dict.fromkeys(int(value) for value in re.findall(r"\[(\d+)\]", content)))
    citations = [
        {"index": index, "document_id": available[index].chunk.document_id,
         "document_title": available[index].document_title,
         "locator": available[index].chunk.locator, "quote": available[index].chunk.text[:200]}
        for index in indices
    ]
    user = ChatMessage(session_id=session_id, role="user", content=body.content)
    assistant = ChatMessage(session_id=session_id, role="assistant", content=content, citations=citations)
    db.add_all([user, assistant])
    session.updated_at = now()
    db.commit()
    return ChatOut(
        user_message=MessageOut.model_validate(user),
        assistant_message=MessageOut.model_validate(assistant),
    )


@router.patch("/{session_id}", response_model=SessionOut)
def patch_session(session_id: str, body: TitleIn, db: Session = Depends(get_db)):
    session = owned(db, ChatSession, session_id)
    session.title = body.title
    session.updated_at = now()
    db.commit()
    return session_out(db, session)


@router.delete("/{session_id}", response_model=OK)
def delete_session(session_id: str, db: Session = Depends(get_db)):
    db.delete(owned(db, ChatSession, session_id))
    db.commit()
    return OK()
