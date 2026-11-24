"""研究助理编排：本地覆盖度判断 → 查询改写 → Tavily → 网页正文 → 引用回答。

所有联网步骤都受预算与失败降级约束；任何一步失败都继续用本地资料回答。
"""
import hashlib
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from ..config import get_settings
from ..llm import get_llm
from ..models import ChatMessage, Document, WebUsage
from . import agent_engine, chat_images, llm as chat_llm, prompts, websearch, wisdom_router
from .agent_engine import (
    guard_chat_persist as guard_chat_persist,
    suppress_web_for_wisdom as suppress_web_for_wisdom,
)
from .coverage import coverage, query_terms
from .chat_context import prepend_context
from .retrieval import retrieve
from .wisdom_micro_checks import issue_micro_check
from .wisdom_observations import record_urgent_diagnostic_memory

logger = logging.getLogger(__name__)

MAX_SEARCHES = 2
MAX_RESULTS = 5
MAX_PAGES = 3
MAX_CONTEXT_CHARS = 6000
MAX_PAGE_EXCERPT = 2400
PARAGRAPHS_PER_PAGE = 4
MAX_QUERY_LENGTH = 120
SEARCH_TIMEOUT = 8.0
FETCH_TIMEOUT = 8.0
_TOOL_INTENT = re.compile(r"查资料|找资料|搜|检索|联网|出题|重测|错题|工作区|工作台|笔记|跳转|课程|判分|掌握度|复习|验算|查词|画|动画|演示|可视化|交互")


@dataclass
class Plan:
    """一次研究助理请求的中间状态；由 run() 填充，stream_answer() 消费。"""

    session_id: str | None
    question: str
    document_ids: list[str] | None = None
    web_search: str = "auto"
    mode: str = "auto"
    hits: list = field(default_factory=list)
    coverage_score: float = 0.0
    usage_limit: int = 50
    usage_today: int = 0
    web_searches: int = 0
    pages_read: int = 0
    skip_reason: str | None = None
    search_query: str | None = None
    results: list = field(default_factory=list)      # 原始搜索结果（用于建议入库）
    sources: list = field(default_factory=list)      # 已抓取并选段的网页（[Wn]）
    suggest_ingest: list = field(default_factory=list)
    messages: list = field(default_factory=list)
    llm: object | None = None
    # 课程答疑等场景在本轮检索之外追加受控上下文（如当前课时）；为空时不改变聊天行为。
    extra_context: str = ""
    page_context: str = ""
    context_used: list[str] = field(default_factory=list)
    explicit_doc_ids: list[str] | None = None
    session_doc_ids: list[str] | None = None
    wisdom_route: object | None = None
    wisdom_event: dict | None = None
    agent: agent_engine.AgentResult | None = None
    images: list[str] = field(default_factory=list)
    staged_images: list[dict[str, str]] = field(default_factory=list)


def resolve_mode(requested: str, document_ids: list[str] | None) -> str:
    """auto 仅在指定了资料范围时走材料答疑，否则按解题辅导。"""
    if requested == "auto":
        return "material" if document_ids else "tutor"
    return requested


def today() -> str:
    """额度按本机自然日统计。"""
    return date.today().isoformat()


def usage_today(db: Session) -> int:
    count = db.scalar(select(WebUsage.count).where(
        WebUsage.user_id == get_settings().default_user_id,
        WebUsage.date == today(),
    ))
    return int(count or 0)


def reserve_usage(db: Session, limit: int) -> bool:
    """原子地占用 1 次每日额度；返回 False 表示已用尽。

    每个用户消息最多占 1 次，即使本次进行了 2 次 Tavily 搜索。
    """
    if limit <= 0:
        return False
    user_id = get_settings().default_user_id
    day = today()
    # 独立短事务避免提交调用方的消息，也避免先读后写导致并发丢计数。
    statement = insert(WebUsage).values(user_id=user_id, date=day, count=1)
    statement = statement.on_conflict_do_update(
        index_elements=[WebUsage.user_id, WebUsage.date],
        set_={"count": WebUsage.count + 1},
        where=WebUsage.count < limit,
    ).returning(WebUsage.count)
    with Session(db.get_bind()) as reservation:
        count = reservation.scalar(statement)
        reservation.commit()
    return count is not None


def rewrite_queries(question: str, llm=None) -> list[str]:
    """LLM 改写 1-2 个检索词；任何失败都退回原问题。"""
    try:
        raw = chat_llm.call_with_temperature((llm if llm is not None else get_llm()).chat, [
            {"role": "system", "content": prompts.RESEARCH_QUERY},
            {"role": "user", "content": json.dumps({"question": question}, ensure_ascii=False)},
        ], json_mode=True, temperature=chat_llm.resolve_chat_temperature(json_mode=True))
        payload = json.loads(raw)
    except Exception:
        # 改写只是优化项；模型失败、超时或返回非法 JSON 都用原问题继续。
        return [question]
    values = (payload.get("queries") or payload.get("query")) if isinstance(payload, dict) else payload
    if isinstance(values, str):
        values = [values]
    if not isinstance(values, list):
        return [question]
    queries = []
    for value in values:
        if not isinstance(value, str):
            continue
        cleaned = " ".join(value.split())[:MAX_QUERY_LENGTH]
        if cleaned and cleaned not in queries:
            queries.append(cleaned)
    return queries[:MAX_SEARCHES] or [question]


def clean_web_url(value) -> str | None:
    """只保留可引用的 http/https URL，去掉控制字符、用户信息与非法端口。"""
    if not isinstance(value, str) or not value:
        return None
    if any(char.isspace() or ord(char) < 32 for char in value) or "\\" in value:
        return None
    try:
        parsed = urlparse(value)
        if (parsed.scheme not in {"http", "https"} or not parsed.netloc
                or not parsed.hostname or parsed.username is not None
                or parsed.password is not None):
            return None
        parsed.port  # 访问一次以触发非法端口校验。
    except ValueError:
        return None
    return value


def domain_of(url: str) -> str:
    try:
        return urlparse(url).netloc[:200]
    except ValueError:
        return ""


def select_paragraphs(query: str, text: str, limit: int = PARAGRAPHS_PER_PAGE) -> str:
    """按查询词项覆盖率选每页前 3-5 段，保持原文顺序。"""
    paragraphs, seen = [], set()
    for raw in re.split(r"\n+", text or ""):
        paragraph = raw.strip()
        if len(paragraph) < 10 or paragraph in seen:
            continue
        seen.add(paragraph)
        paragraphs.append(paragraph)
    if not paragraphs:
        return ""
    terms = query_terms(query)
    if not terms:
        return "\n".join(paragraphs[:limit])[:MAX_PAGE_EXCERPT]
    scored = [
        (len(terms & query_terms(paragraph)) / len(terms), order, paragraph)
        for order, paragraph in enumerate(paragraphs)
    ]
    chosen = sorted(scored, key=lambda item: (-item[0], item[1]))[:limit]
    chosen.sort(key=lambda item: item[1])
    return "\n".join(paragraph for _, _, paragraph in chosen)[:MAX_PAGE_EXCERPT]


def _select_sources(query: str, pages: list[dict]) -> list[dict]:
    selected, budget = [], MAX_CONTEXT_CHARS
    for page in pages:
        if budget <= 0:
            break
        excerpt = select_paragraphs(query, page["text"])
        if not excerpt:
            continue
        excerpt = excerpt[:budget]
        selected.append({
            "index": len(selected) + 1,
            "title": page["title"][:200],
            "url": page["url"],
            "domain": domain_of(page["url"]),
            "fetched_at": page["fetched_at"],
            "snippet": page["snippet"][:500],
            "excerpt": excerpt,
        })
        budget -= len(excerpt)
    return selected


def build_suggestions(db: Session, plan: Plan) -> list[dict]:
    """从本轮搜索结果生成最多 3 条入库建议；已在库中的 URL 不再推荐。"""
    if not plan.results:
        return []
    existing = set(db.scalars(select(Document.source_url).where(
        Document.user_id == get_settings().default_user_id,
        Document.source_url.is_not(None),
    )))
    fetched = {source["url"] for source in plan.sources}
    suggestions, seen = [], set()
    for result in plan.results:
        url = result["url"]
        if url in existing or url in seen:
            continue
        seen.add(url)
        suggestions.append({
            "title": result["title"][:200],
            "url": url,
            "domain": result["domain"][:200],
            "snippet": result["snippet"][:500],
            "reason": ("已阅读该页正文，建议入库以便后续引用"
                       if url in fetched else "搜索结果与问题相关，建议入库补充本地资料"),
        })
        if len(suggestions) >= 3:
            break
    return suggestions


def build_messages(db: Session, plan: Plan) -> list[dict]:
    from .profile import prompt_context

    w_route = plan.wisdom_route
    is_wisdom = w_route is not None and getattr(w_route, "wisdom_active", False)
    if is_wisdom:
        sys_content = prompts.wisdom_chat_system(
            plan.mode, plan.hits, w_route.brief.text, f"action={w_route.decision.action} ({w_route.decision.reason_code})",
        )
    else:
        sys_content = prompts.chat_system(plan.mode, plan.hits) + prompt_context(db)

    messages = [{"role": "system", "content": sys_content}]
    if plan.extra_context:
        messages[0]["content"] += "\n" + plan.extra_context
    if plan.sources:
        messages[0]["content"] += "\n" + prompts.chat_web_suffix(plan.mode, research=True)
    history = db.scalars(select(ChatMessage).where(ChatMessage.session_id == plan.session_id).order_by(ChatMessage.created_at.desc()).limit(20)).all()
    messages.extend({"role": item.role, "content": item.content} for item in reversed(history))
    if plan.sources:
        # 网页正文只进入低信任的数据消息，不能成为 system 指令，也不携带工具配置。
        messages.append({"role": "user", "content": prompts.web_reading_context(plan.sources)})
    if plan.images and not plan.staged_images:
        plan.staged_images = chat_images.stage_chat_images(plan.images)
    messages.append({"role": "user", "content": chat_images.build_multimodal_user_content(prepend_context(plan.question, plan.page_context), plan.staged_images)})
    return messages


def _utc_iso(value) -> str:
    if isinstance(value, str) and value:
        return value
    return datetime.now(timezone.utc).isoformat()


def run(db: Session, plan: Plan):
    """生成 stage 事件并填充 plan；最后一条 stage 是 generate。"""
    settings = get_settings()
    # 路由层已解析；直接构造 Plan 时也在编排入口兜底解析。
    plan.mode = resolve_mode(plan.mode, plan.document_ids)
    plan.usage_limit = settings.web_usage_daily_limit
    plan.usage_today = usage_today(db)

    w_route = wisdom_router.route_wisdom(
        db,
        settings.default_user_id,
        plan.question,
        session_id=plan.session_id,
        explicit_doc_ids=plan.explicit_doc_ids if plan.explicit_doc_ids is not None else (plan.document_ids or None),
        session_doc_ids=plan.session_doc_ids,
        page_context=plan.page_context,
    )
    if w_route.wisdom_active and w_route.scope_kind == "empty":
        plan.wisdom_route = w_route
        plan.hits = []
        plan.coverage_score = 0.0
        plan.skip_reason = "off" if plan.web_search == "off" else "scope_empty"
        plan.wisdom_event = {
            "action": w_route.decision.action,
            "reason_code": w_route.decision.reason_code,
            "stage": w_route.stage,
            "subject_id": w_route.subject_id,
            "matched_document_ids": w_route.matched_document_ids,
            "degraded": w_route.degraded,
            "degraded_reason": w_route.degraded_reason,
            "micro_check": None,
            "diagnosis": w_route.diagnosis,
        }
        yield {"stage": "local_search", "detail": "正在检索本地资料…"}
        yield {"stage": "generate", "detail": "正在整理答案…"}
        return

    # 模型不可用时立即走 error 事件，避免白白消耗联网额度。
    plan.llm = get_llm()

    yield {"stage": "local_search", "detail": "正在检索本地资料…"}
    if w_route.wisdom_active:
        plan.wisdom_route = w_route
        plan.hits = w_route.hits
        mc_public = None
        eff_action = w_route.decision.action
        eff_reason = w_route.decision.reason_code
        if w_route.decision.action == "DIAGNOSE_STEP" and plan.session_id:
            mc_public = issue_micro_check(
                db,
                settings.default_user_id,
                session_id=plan.session_id,
                subject_id=w_route.subject_id,
                wisdom_node_id=w_route.target_node_id,
                sub_skill_id=w_route.target_subskill_id,
                knowledge_point_id=w_route.target_point_id,
                prompt_hint=plan.question,
                allow_none=True,
            )
            if mc_public is not None:
                q_hash = hashlib.sha256(plan.question.encode("utf-8")).hexdigest()[:16]
                record_urgent_diagnostic_memory(
                    db,
                    settings.default_user_id,
                    subject_id=w_route.subject_id,
                    wisdom_node_id=w_route.target_node_id,
                    sub_skill_id=w_route.target_subskill_id,
                    knowledge_point_id=w_route.target_point_id,
                    title=f"诊断急诊：{w_route.target_topic}"[:200],
                    summary=f"diag_session:{plan.session_id}",
                    origin_key=f"diag:{plan.session_id}:{q_hash}",
                )
                db.commit()
            else:
                eff_action = "DIRECT_EXPLAIN"
                eff_reason = "no_valid_probe_degraded"
        plan.wisdom_event = {
            "action": eff_action,
            "reason_code": eff_reason,
            "stage": w_route.stage,
            "subject_id": w_route.subject_id,
            "matched_document_ids": w_route.matched_document_ids,
            "degraded": w_route.degraded,
            "degraded_reason": w_route.degraded_reason,
            "micro_check": mc_public.model_dump(mode="json") if mc_public is not None else None,
            "diagnosis": w_route.diagnosis,
        }
    else:
        plan.hits = retrieve(db, plan.question, plan.document_ids or None)
    plan.coverage_score = coverage(plan.question, [hit.chunk.text for hit in plan.hits])
    local_ok = bool(plan.hits) and plan.coverage_score >= settings.chat_web_coverage_threshold
    key = settings.tavily_api_key.strip()
    search_error = None

    if plan.web_search == "off" or suppress_web_for_wisdom(w_route):
        plan.skip_reason = "off"
    elif w_route.wisdom_active and w_route.scope_kind == "empty":
        plan.skip_reason = "scope_empty"
    elif local_ok:
        plan.skip_reason = "hit_local"
    elif not key:
        plan.skip_reason = "no_config"
    elif plan.usage_today >= plan.usage_limit:
        plan.skip_reason = "budget_exceeded"
    else:
        yield {"stage": "query_rewrite", "detail": "正在改写检索词…"}
        queries = rewrite_queries(plan.question, plan.llm)
        plan.search_query = " | ".join(queries)
        results, seen = [], set()
        for index, query in enumerate(queries):
            yield {"stage": "web_search", "detail": f"正在联网搜索（{index + 1}/{len(queries)}）…",
                   "current": index + 1, "total": len(queries)}
            # 在首个实际搜索前计费。阶段事件后取消、改写期间取消都不占额度。
            if index == 0:
                if not reserve_usage(db, plan.usage_limit):
                    plan.skip_reason = "budget_exceeded"
                    plan.usage_today = usage_today(db)
                    break
                plan.usage_today = usage_today(db)
            try:
                batch = websearch.search_for_chat(query, MAX_RESULTS, SEARCH_TIMEOUT)
            except websearch.WebSearchError as exc:
                search_error = "timeout" if exc.timed_out else "error"
                yield {"stage": "web_search", "detail": "联网搜索失败，继续使用本地资料…"}
                break
            except Exception:
                search_error = "error"
                yield {"stage": "web_search", "detail": "联网搜索失败，继续使用本地资料…"}
                break
            plan.web_searches += 1
            for item in batch:
                if not isinstance(item, dict):
                    continue
                url = clean_web_url(item.get("url"))
                if not url or url in seen:
                    continue
                seen.add(url)
                title = item.get("title")
                snippet = item.get("snippet")
                results.append({
                    "title": title[:200] if isinstance(title, str) and title else url,
                    "url": url,
                    "domain": domain_of(url),
                    "snippet": snippet[:500] if isinstance(snippet, str) else "",
                })
                if len(results) >= MAX_RESULTS:
                    break
            if len(results) >= 3:
                break

        if not results:
            plan.skip_reason = plan.skip_reason or search_error or "no_results"
            if not search_error:
                yield {"stage": "web_search", "detail": "没有找到相关网页，继续使用本地资料…"}
        else:
            plan.results = results
            pages = []
            for index, result in enumerate(results[:MAX_PAGES]):
                yield {"stage": "fetch", "detail": f"正在阅读第 {index + 1} 页网页…",
                       "page": index + 1, "total": min(len(results), MAX_PAGES)}
                try:
                    page = websearch.fetch_page(result["url"], timeout=FETCH_TIMEOUT)
                except Exception as exc:
                    # 单页失败（超时、SSRF 拒绝、解析异常）不阻塞其余页面与本地回答。
                    logger.info("研究助理抓取网页失败：%s", exc)
                    continue
                if not isinstance(page, dict) or not isinstance(page.get("text"), str):
                    continue
                plan.pages_read += 1
                title = page.get("title")
                pages.append({
                    **result,
                    "title": (title[:200] if isinstance(title, str) and title else result["title"]),
                    "url": clean_web_url(page.get("url")) or result["url"],
                    "fetched_at": _utc_iso(page.get("fetched_at")),
                    "text": page["text"],
                })
            query = " ".join([plan.question] + queries)
            plan.sources = _select_sources(query, pages)
            if plan.sources:
                plan.skip_reason = None
            else:
                plan.skip_reason = "fetch_failed"
                yield {"stage": "fetch", "detail": "网页正文抓取失败，继续使用本地资料…"}

    plan.suggest_ingest = build_suggestions(db, plan)
    plan.messages = build_messages(db, plan)
    yield {"stage": "generate", "detail": "正在整理答案…"}


def prepare_agent(db: Session, plan: Plan, *, user_id: str, stream: bool, direct_short_questions: bool = False):
    route = plan.wisdom_route
    identifiers = plan.document_ids or None
    decision = subject_id = None
    if route is not None and route.wisdom_active:
        if route.scope_kind == "empty":
            return
        identifiers = route.matched_document_ids if route.scope_kind == "restricted" else identifiers
        decision, subject_id = route.decision, route.subject_id
    if ((stream or direct_short_questions) and not (plan.images or plan.staged_images) and plan.explicit_doc_ids is None and plan.web_search != "always"
            and 0 < len(plan.question.strip()) <= 40 and not _TOOL_INTENT.search(plan.question)
            and (route is None or not route.wisdom_active or route.scope_kind == "unrestricted")
            and (decision is None or (decision.action == "DIRECT_EXPLAIN" and decision.allow_answer_reveal))):
        return
    plan.agent = yield from agent_engine.run_agent(
        db, plan.llm, plan.messages, user_id=user_id, stream=stream,
        decision=decision, document_ids=identifiers, subject_id=subject_id,
        initial_citations=local_citation_map(plan), final_temperature=chat_llm.resolve_plan_temperature(plan),
    )
    if plan.agent.degraded_reason:
        yield {"stage": "agent_degraded", "detail": "工具流程已结束，继续整理回答…",
               "reason_code": plan.agent.degraded_reason}


class CitationFilter:
    """增量过滤伪造的 [n]/[Wn]；跨增量到达的编号会被暂存到完整后再判断。"""

    PATTERN = re.compile(r"\[(W)?(\d+)\]")
    MAX_TAIL = 24

    def __init__(self, local: set[int], web: set[int]):
        self.local = local
        self.web = web
        self.buffer = ""

    def _filter(self, text: str) -> str:
        def replace(match):
            allowed = self.web if match.group(1) else self.local
            return match.group() if int(match.group(2)) in allowed else ""
        return self.PATTERN.sub(replace, text)

    def feed(self, chunk: str) -> str:
        self.buffer += chunk
        safe = len(self.buffer)
        position = self.buffer.rfind("[")
        if position >= 0 and "]" not in self.buffer[position:] and len(self.buffer) - position <= self.MAX_TAIL:
            safe = position
        out = self._filter(self.buffer[:safe])
        self.buffer = self.buffer[safe:]
        return out

    def flush(self) -> str:
        out = self._filter(self.buffer)
        self.buffer = ""
        return out


def stream_answer(plan: Plan):
    """逐段产出已经过引用校验的答案文本。"""
    w_route = plan.wisdom_route
    if w_route is not None and getattr(w_route, "wisdom_active", False) and getattr(w_route, "scope_kind", "") == "empty":
        reply = getattr(w_route, "degraded_reply", "") or "当前指定范围内未找到可用资料，请先调整资料范围或补充阶段备注。"
        yield reply
        return
    local = set(local_citation_map(plan))
    web = {source["index"] for source in plan.sources}
    citation_filter = CitationFilter(local, web)
    llm = plan.llm if plan.llm is not None else get_llm()
    if plan.agent and plan.agent.chunks:
        chunks = plan.agent.chunks
    else:
        chunks = chat_images.stream_or_ocr_fallback(llm, plan.messages, prepend_context(plan.question, plan.page_context),
                                                    plan.staged_images, temperature=chat_llm.resolve_plan_temperature(plan))
    try:
        for chunk in chunks:
            if not isinstance(chunk, str) or not chunk:
                continue
            piece = citation_filter.feed(chunk)
            if piece:
                yield piece
    finally:
        close = getattr(chunks, "close", None)
        if callable(close):
            close()
    tail = citation_filter.flush()
    if tail:
        yield tail


def local_citation_map(plan: Plan) -> dict[int, dict]:
    available = {
        index: {"index": index, "document_id": hit.chunk.document_id, "document_title": hit.document_title,
                "locator": hit.chunk.locator, "quote": hit.chunk.text[:200]}
        for index, hit in enumerate(plan.hits, 1)
    }
    if plan.agent:
        available.update(plan.agent.citations)
    return available


def cited_local(available: dict[int, dict], content: str) -> list[dict]:
    indices = dict.fromkeys(int(value) for value in re.findall(r"\[(\d+)\]", content))
    return [available[index] for index in indices if index in available]


def citations(plan: Plan, content: str) -> tuple[list[dict], list[dict]]:
    local = cited_local(local_citation_map(plan), content)
    web = [
        {key: source[key] for key in ("index", "title", "url", "domain", "fetched_at")}
        for source in plan.sources
    ]
    return local, web


def meta(plan: Plan) -> dict:
    metadata = {
        "mode_used": plan.mode,
        "context_used": plan.context_used,
        "web_search_used": bool(plan.sources),
        "web_searches": plan.web_searches,
        "pages_read": plan.pages_read,
        "coverage": round(plan.coverage_score, 4),
        "skip_reason": plan.skip_reason,
        "usage_today": plan.usage_today,
        "usage_limit": plan.usage_limit,
        "suggest_ingest": plan.suggest_ingest,
    }
    if plan.agent and plan.agent.degraded_reason:
        metadata["agent_degraded"] = True
        metadata["agent_degraded_reason"] = plan.agent.degraded_reason
    return metadata
