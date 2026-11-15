"""AI 工具层内部调试入口（第一批 5 个只读工具）。

`POST /api/ai/tools/{name}` 仅供内部联调与后续 AI 运行时对齐，前端不调用。
工具级失败统一返回 HTTP 200 + `{ok:false,error:{code,message}}`：与运行时
共用同一套 schema/隔离/超时/8KB 语义，便于复现；只有请求体本身不是
`{"arguments": {...}}` 时才由框架返回 422。写操作不在本层（裁决 §2）。
"""
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from .config import get_settings
from .services import ai_tools

router = APIRouter(prefix="/ai", tags=["AI 工具层"])


class ToolCallIn(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)


@router.post("/tools/{name}")
def call_tool(name: str, body: ToolCallIn) -> dict:
    return ai_tools.call(name, body.arguments,
                         user_id=get_settings().default_user_id)
