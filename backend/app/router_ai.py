"""AI 工具层内部调试入口（第一批 5 个只读工具）。

`POST /api/ai/tools/{name}` 仅供内部联调与后续 AI 运行时对齐，前端不调用。
响应统一为 ToolResult 信封（裁决 §4.2）：{status, data, as_of_utc,
source_versions, truncated, reason_code?}，工具级失败也是 HTTP 200 + 信封，
reason_code 与运行时共用（INVALID_ARGS/FORBIDDEN/TIMEOUT/BUDGET_EXCEEDED/...）。
请求体可带 `budget_session_id` 复用进程内预算会话（调试用）：每请求视为一个
回合，预算会话累计 ≤8 次；正式运行时由 ai_assistant_policy 持久化预算。
写操作不在本层（裁决 §4.8）。
"""
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import UserSettings
from .schemas.assistant import AskIn, AskOut, AssistantSettings
from .services import ai_tools
from .services import assistant_ask, assistant_hints
from .services.ai_contract import ToolBudget

router = APIRouter(prefix="/ai", tags=["AI 工具层"])


class ToolCallIn(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)
    budget_session_id: str | None = Field(default=None, min_length=1, max_length=64)


@router.post("/tools/{name}")
def call_tool(name: str, body: ToolCallIn, db: Session = Depends(get_db)) -> dict:
    budget = (ai_tools.budget_for(body.budget_session_id)
              if body.budget_session_id else ToolBudget())
    budget.new_turn()  # 调试端点的一次请求按一个回合计
    return ai_tools.call(name, body.arguments,
                         user_id=get_settings().default_user_id, budget=budget)


@router.post("/assistant/ask", response_model=AskOut)
def assistant_ask_route(body: AskIn, db: Session = Depends(get_db)):
    result = assistant_ask.ask(db, get_settings().default_user_id, body)
    from .services.exam_guard import guard_output
    guard_output(db)
    return result


@router.get("/assistant/hints")
def assistant_hints_route(db: Session = Depends(get_db)):
    return assistant_hints.hints(db, get_settings().default_user_id)


@router.get("/assistant/settings", response_model=AssistantSettings)
def assistant_settings(db: Session = Depends(get_db)):
    return AssistantSettings(ai_proactive_hints=assistant_hints.enabled(db, get_settings().default_user_id))


@router.put("/assistant/settings", response_model=AssistantSettings)
def save_assistant_settings(body: AssistantSettings, db: Session = Depends(get_db)):
    values = body.model_dump()
    db.execute(insert(UserSettings).values(user_id=get_settings().default_user_id, **values)
               .on_conflict_do_update(index_elements=["user_id"], set_=values))
    db.commit()
    return body
