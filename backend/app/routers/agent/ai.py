"""AI 工具层内部调试入口（第一批 5 个只读工具）。

`POST /api/ai/tools/{name}` 仅供内部联调与后续 AI 运行时对齐，前端不调用。
响应统一为 ToolResult 信封（裁决 §4.2）：{status, data, as_of_utc,
source_versions, truncated, reason_code?}，工具级失败也是 HTTP 200 + 信封，
reason_code 与运行时共用（INVALID_ARGS/FORBIDDEN/TIMEOUT/BUDGET_EXCEEDED/...）。
请求体可带 `budget_session_id` 复用进程内预算会话（调试用）：每请求视为一个
回合，预算会话累计 ≤8 次；正式运行时由 ai_assistant_policy 持久化预算。
写操作不在本层（裁决 §4.8）。
"""
from collections import OrderedDict, deque
from contextlib import asynccontextmanager
from math import ceil
from threading import Lock
from time import monotonic
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from ...db import get_db
from ...models import UserSettings
from ...schemas.assistant import AskIn, AskOut, AssistantSettings
from ...services.agent import ai_tools
from ...services.agent import assistant_ask, assistant_hints
from ...services.platform.auth_context import current_user_id
from ...services.agent.ai_contract import ToolBudget

_TOOL_RATE_LIMIT = 10
_TOOL_RATE_WINDOW = 30.0


class _ToolRateLimiter:
    def __init__(self):
        self._requests: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = Lock()

    def admit(self, user_id: str) -> None:
        with self._lock:
            now = monotonic()
            cutoff = now - _TOOL_RATE_WINDOW
            # 按最后一次放行时间排序，及时清理不活跃用户。
            while self._requests:
                oldest = next(iter(self._requests))
                if self._requests[oldest][-1] > cutoff:
                    break
                self._requests.popitem(last=False)

            timestamps = self._requests.setdefault(user_id, deque())
            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()
            if len(timestamps) >= _TOOL_RATE_LIMIT:
                retry_after = ceil(timestamps[0] - cutoff)
                raise HTTPException(429, "工具调用过于频繁，请稍后重试。",
                                    headers={"Retry-After": str(retry_after)})
            timestamps.append(now)
            self._requests.move_to_end(user_id)


_LIMITER_LOCK = Lock()


def _rate_limiter(request: Request) -> _ToolRateLimiter:
    limiter = getattr(request.state, "direct_tool_rate_limiter", None)
    if limiter is not None:
        return limiter
    limiter = getattr(request.app.state, "direct_tool_rate_limiter", None)
    if limiter is None:
        with _LIMITER_LOCK:
            limiter = getattr(request.app.state, "direct_tool_rate_limiter", None)
            if limiter is None:
                limiter = _ToolRateLimiter()
                request.app.state.direct_tool_rate_limiter = limiter
    return limiter


@asynccontextmanager
async def _lifespan(_app):
    yield {"direct_tool_rate_limiter": _ToolRateLimiter()}


router = APIRouter(prefix="/ai", tags=["AI 工具层"], lifespan=_lifespan)


class ToolCallIn(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)
    budget_session_id: str | None = Field(default=None, min_length=1, max_length=64)


@router.get("/tools")
def list_tools() -> dict:
    return {"tools": ai_tools.specs()}


@router.post("/tools/{name}")
def call_tool(name: str, body: ToolCallIn, request: Request, db: Session = Depends(get_db)) -> dict:
    user_id = current_user_id()
    _rate_limiter(request).admit(user_id)
    budget = (ai_tools.budget_for(body.budget_session_id)
              if body.budget_session_id else ToolBudget())
    budget.new_turn()  # 调试端点的一次请求按一个回合计
    return ai_tools.call(name, body.arguments,
                         user_id=user_id, budget=budget)


@router.post("/assistant/ask", response_model=AskOut)
def assistant_ask_route(body: AskIn, db: Session = Depends(get_db)):
    result = assistant_ask.ask(db, current_user_id(), body)
    from ...services.teaching.exam_guard import guard_output
    guard_output(db)
    return result


@router.get("/assistant/hints")
def assistant_hints_route(db: Session = Depends(get_db)):
    return assistant_hints.hints(db, current_user_id())


@router.get("/assistant/settings", response_model=AssistantSettings)
def assistant_settings(db: Session = Depends(get_db)):
    return AssistantSettings(ai_proactive_hints=assistant_hints.enabled(db, current_user_id()))


@router.put("/assistant/settings", response_model=AssistantSettings)
def save_assistant_settings(body: AssistantSettings, db: Session = Depends(get_db)):
    values = body.model_dump()
    db.execute(insert(UserSettings).values(user_id=current_user_id(), **values)
               .on_conflict_do_update(index_elements=["user_id"], set_=values))
    db.commit()
    return body
