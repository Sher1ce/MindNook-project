from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from ...db import get_db
from ...models import ChatMessage, ChatSession, Course, Document, KnowledgePoint, LearningEvent, Question, Quiz, Subject
from ...schemas import ArxivOut, SearchIn, WebOut
from ...schemas import Timestamp
from ...services.agent import research
from ...services.materials.arxiv import search_arxiv
from ...services.platform.auth_context import current_user_id
from ...services.materials.search import contains_text, detail_text, event_detail_match, snippet
from ...services.agent.websearch import search_web

router = APIRouter(prefix="/search", tags=["搜索"])

SEARCH_TYPES = ("documents", "knowledge", "quiz", "courses", "events", "chat")
EVENT_LABELS = {"note": "笔记", "summary": "学习小结", "practice": "练习记录"}


class SearchResult(BaseModel):
    type: str
    id: str
    title: str
    snippet: str
    subject_id: str | None = None
    subject_name: str | None = None
    understanding_status: str | None = None
    quiz_id: str | None = None
    kind: str | None = None
    session_id: str | None = None
    created_at: Timestamp | None = None


class SearchResults(BaseModel):
    results: list[SearchResult]


def title_rank(column, query: str):
    folded = func.casefold(column)
    return case((folded == query.casefold(), 0),
                (folded.startswith(query.casefold(), autoescape=True), 1), else_=2)


@router.get("", response_model=SearchResults)
def global_search(q: str = "", types: str = "documents,knowledge,quiz,courses,events,chat,notes",
                  limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    query = q.strip()
    if not query:
        raise HTTPException(400, "搜索关键词不能为空")
    requested = {item.strip() for item in types.split(",") if item.strip()}
    if not requested or requested - {*SEARCH_TYPES, "notes", "questions"}:
        raise HTTPException(400, "搜索类型无效")
    if "questions" in requested:
        requested.add("quiz")
    notes_only = "notes" in requested and "events" not in requested
    if "notes" in requested:
        requested.add("events")
    user = current_user_id()
    results: list[SearchResult] = []
    # Only owned subjects may contribute metadata, even for legacy foreign links.
    specifications = [
        ("documents", Document, Document.title, [Document.title, Document.summary]),
        ("knowledge", KnowledgePoint, KnowledgePoint.name,
         [KnowledgePoint.name, KnowledgePoint.summary, KnowledgePoint.detail]),
        ("quiz", Question, Question.stem, [Question.stem]),
        ("courses", Course, Course.title, [Course.title]),
        ("events", LearningEvent, None, []),
    ]
    for kind, model, title, fields in specifications:
        if kind not in requested:
            continue
        statement = select(model, Subject)
        if kind == "quiz":
            source_ids = func.json_each(Quiz.document_ids).table_valued("key", "value")
            fallback_subject = select(Document.subject_id).join(
                source_ids, Document.id == source_ids.c.value,
            ).where(Document.user_id == user).order_by(source_ids.c.key).limit(1).correlate(Quiz).scalar_subquery()
            source_subject = select(Document.subject_id).where(
                Document.id == Question.source_document_id, Document.user_id == user,
            ).correlate(Question).scalar_subquery()
            statement = statement.join(Quiz, and_(
                Quiz.id == Question.quiz_id, Quiz.user_id == user,
            )).outerjoin(Subject, and_(
                Subject.id == func.coalesce(source_subject, fallback_subject), Subject.user_id == user,
            ))
        else:
            statement = statement.outerjoin(Subject, and_(
                Subject.id == model.subject_id, Subject.user_id == user,
            ))
        statement = statement.where(model.user_id == user)
        if kind == "events":
            allowed_kinds = ["note"] if notes_only else list(EVENT_LABELS)
            statement = statement.where(LearningEvent.kind.in_(allowed_kinds), event_detail_match(query))
            # A title stored in detail has the same relevance rules as other titles.
            title = func.coalesce(LearningEvent.detail["title"].as_string(), "")
        else:
            statement = statement.where(or_(*(contains_text(field, query) for field in fields)))
        statement = statement.order_by(title_rank(title, query), func.casefold(title), model.id).limit(limit)
        for row, subject in db.execute(statement):
            result_title = getattr(row, "title", None) or getattr(row, "name", None) or getattr(row, "stem", "")
            text = getattr(row, "summary", "") or getattr(row, "detail", "") or result_title
            if kind == "knowledge" and query.casefold() in (row.detail or "").casefold():
                text = row.detail
            if kind == "events":
                text = detail_text(row.detail)
                result_title = str((row.detail or {}).get("title") or EVENT_LABELS.get(row.kind, row.kind))
            results.append(SearchResult(
                type=kind, id=row.id, title=result_title, snippet=snippet(text, query),
                subject_id=subject.id if subject else None,
                subject_name=subject.name if subject else None,
                understanding_status=getattr(row, "understanding_status", None),
                quiz_id=getattr(row, "quiz_id", None), kind=getattr(row, "kind", None),
                created_at=getattr(row, "created_at", None),
            ))
    if "chat" in requested:
        statement = select(ChatMessage, ChatSession).join(
            ChatSession, ChatSession.id == ChatMessage.session_id,
        ).where(ChatMessage.user_id == user, ChatSession.user_id == user,
                contains_text(ChatMessage.content, query)
                ).order_by(ChatMessage.created_at.desc()).limit(limit)
        for message, session in db.execute(statement):
            results.append(SearchResult(
                type="chat", id=message.id, title=session.title or "对话",
                snippet=snippet(message.content, query), session_id=session.id,
                created_at=message.created_at,
            ))

    def result_rank(item: SearchResult):
        folded = item.title.casefold()
        relevance = 0 if folded == query.casefold() else 1 if folded.startswith(query.casefold()) else 2
        return relevance, SEARCH_TYPES.index(item.type), folded, item.id
    return SearchResults(results=sorted(results, key=result_rank))


@router.post("/web", response_model=WebOut)
def web_search(body: SearchIn, db: Session = Depends(get_db)):
    if not research.reserve_cloud_web_usage(db):
        raise HTTPException(429, "今日联网搜索次数已达上限")
    return WebOut(results=search_web(body.query, body.max_results))


@router.post("/arxiv", response_model=ArxivOut)
def arxiv_search(body: SearchIn):
    return ArxivOut(results=search_arxiv(body.query, body.max_results))
