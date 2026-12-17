"""Public contracts for in-chat drills, drafts, workspace links and page context."""
import re
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

from .ai_assistant import StrictArgs
from .common import Timestamp
from .content import ChatContext, ChatOut, MessageIn, MessageOut, StreamMessageIn
from .quiz import Option

Identifier = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
MAX_CHAT_IMAGES = 9
DraftText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Workspace = Literal["courses", "lesson", "practice", "memories", "heatmap", "notes", "library",
                    "english", "ocr", "papers", "paper-compare", "packs", "prompt"]
PracticeTab = Literal["today", "review", "quiz", "cram", "good-questions"]
Reason = Literal["structured_reading", "visual_overview", "dedicated_practice", "document_workbench", "follow_up_prompt"]
STATIC_ROUTES = frozenset({"/courses", "/memories", "/heatmap", "/notes", "/library", "/english",
                           "/ocr", "/papers", "/paper-compare", "/packs"})


class PullDrillArgs(StrictArgs):
    subject_id: Identifier | None = None
    knowledge_point_id: Identifier | None = None
    limit: int = Field(1, ge=1, le=3)


class InChatDrill(BaseModel):
    drill_id: Identifier
    question_id: Identifier
    stem: str
    options: list[Option]
    expires_at: Timestamp


class DrillSubmit(StrictArgs):
    answer: DraftText
    used_hint: bool = False
    used_answer: bool = False


class GradeDrillArgs(DrillSubmit):
    drill_id: Identifier


class DrillGrade(BaseModel):
    drill_id: Identifier
    question_id: Identifier
    correct: bool
    score: float
    independent: bool
    evidence_ids: list[str]
    redo_verified: bool = False


class DraftArgs(StrictArgs):
    kind: Literal["note", "card"]
    title: Annotated[DraftText, Field(max_length=200)]
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]
    back: DraftText | None = None
    lesson_id: Identifier | None = None
    point_ids: list[Identifier] | None = Field(None, min_length=1, max_length=12)

    @model_validator(mode="after")
    def validate_kind(self):
        if self.kind == "card" and self.back and not (self.lesson_id or self.point_ids):
            return self
        if self.kind == "note" and not self.back and not (self.lesson_id and self.point_ids):
            return self
        raise ValueError("卡片草稿需正反面；笔记不能带背面，也不能同时指定讲次与知识点")


class RememberMemoryArgs(StrictArgs):
    tier: Literal["core", "subject", "chapter"] = "core"
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    summary: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    subject_id: Identifier | None = None
    error_tag: str | None = None


class SaveDraft(DraftArgs):
    message_id: Identifier


class DraftOut(BaseModel):
    draft_id: Identifier
    kind: Literal["note", "card"]
    status: Literal["draft"] = "draft"


class WorkspaceArgs(StrictArgs):
    kind: Workspace
    target_id: Identifier | None = None
    tab: PracticeTab | None = None
    reason_code: Reason
    label: str | None = Field(None, max_length=80)
    prompt: str | None = Field(None, max_length=240)


class WorkspaceAction(BaseModel):
    kind: Workspace
    target_id: Identifier | None
    route: str
    label: Annotated[str, Field(min_length=1, max_length=120)]
    reason_code: Reason
    prompt: str | None = Field(None, max_length=240)

    @field_validator("route")
    @classmethod
    def validate_route(cls, route):
        if route == "#prompt" or route in STATIC_ROUTES or re.fullmatch(
            r"/courses/[A-Za-z0-9_-]{1,64}/lessons/[A-Za-z0-9_-]{1,64}"
            r"|/practice\?tab=(today|review|quiz|cram|good-questions)", route
        ):
            return route
        raise ValueError("非白名单工作台路由")


class ConfirmCourseSpecAction(BaseModel):
    kind: Literal["confirm_course_spec"] = "confirm_course_spec"
    target_id: Identifier
    label: Literal["确认建课需求"] = "确认建课需求"


class WorkspaceActions(BaseModel):
    message_id: Identifier
    items: list[WorkspaceAction | ConfirmCourseSpecAction] = Field(max_length=3)


class ChatMessageCreate(MessageIn):
    page_context: ChatContext | None = None
    images: list[str] = Field(default_factory=list, max_length=MAX_CHAT_IMAGES)


class ChatStreamCreate(StreamMessageIn):
    page_context: ChatContext | None = None
    images: list[str] = Field(default_factory=list, max_length=MAX_CHAT_IMAGES)


class ChatTurn(ChatMessageCreate):
    session_id: Identifier


class StreamTurn(ChatStreamCreate):
    session_id: Identifier


class AgentMessageOut(MessageOut):
    actions: WorkspaceActions | None = None
    drills: list[InChatDrill] = Field(default_factory=list)
    page_context: ChatContext | None = None


class AgentChatOut(ChatOut):
    user_message: AgentMessageOut
    assistant_message: AgentMessageOut
