from typing import Literal
from pydantic import AliasChoices, BaseModel, Field
from ...services.knowledge.mastery_map import LearningDecisionService, workspace
from fastapi import APIRouter, Depends
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from ...db import get_db
from ...models import LearnerProfile
from ...services.platform.auth_context import current_user_id
from ...services.knowledge import profile as service
from ...services.knowledge.profile import ProfileData, ProfileInsights, insights

router = APIRouter(tags=["学习者档案"])


@router.get("/profile")
def get_profile(db: Session = Depends(get_db)):
    return service.profile_view(db)


@router.put("/profile", response_model=ProfileData)
def put_profile(body: ProfileData, db: Session = Depends(get_db)):
    values = body.model_dump()
    values["daily_budget_minutes"] = body.daily_minutes
    # 主键限定当前用户；原子 upsert 允许首次保存的并发请求。
    db.execute(
        insert(LearnerProfile)
        .values(
            user_id=current_user_id(),
            **values,
        )
        .on_conflict_do_update(index_elements=["user_id"], set_=values)
    )
    db.commit()
    return body


@router.get("/profile/insights", response_model=ProfileInsights)
def get_insights(db: Session = Depends(get_db)):
    return insights(db)


@router.get("/onboarding/status")
def onboarding_status(db: Session = Depends(get_db)):
    profile = service.profile_view(db)
    return dict(
        status=profile["onboarding_status"],
        profile=profile,
        recommended_subjects=["高等数学", "大学英语", "计算机基础"],
    )


@router.post("/onboarding")
def onboarding(body: service.Onboarding, db: Session = Depends(get_db)):
    return service.onboard(db, body)


@router.get("/today-intent")
def get_intent(db: Session = Depends(get_db)):
    return service.today_intent(db)


@router.put("/today-intent")
def put_intent(body: service.IntentInput, db: Session = Depends(get_db)):
    return service.today_intent(db, body)


@router.get("/home")
def home(
    subject_id: str | None = None,
    alternative_index: int = 0,
    db: Session = Depends(get_db),
):
    result = service.home(db, subject_id, alternative_index)
    result["active_weaknesses"] = LearningDecisionService(
        db, subject_id or result["today_intent"]["subject_id"]
    ).active_weaknesses
    from ...services.automation import dashboard
    result["automation"] = dashboard(db, subject_id or result["today_intent"]["subject_id"], len(result["active_weaknesses"]))
    return result


class Adjustment(BaseModel):
    action: Literal["lock", "prefer", "suppress"]
    scope: Literal["global", "subject", "course", "knowledge_point"] = "global"
    scope_id: str | int | None = None
    field: Literal[
        "difficulty_level", "primary_goal", "teaching_preference", "weakness_tag"
    ]
    value: object
    reason: str | None = Field(None, max_length=500)


class Stage(BaseModel):
    stage: str = Field(min_length=1, max_length=80)


class Block(BaseModel):
    key: str = Field(min_length=1, max_length=80)
    label: str | None = Field(
        None, max_length=100, validation_alias=AliasChoices("label", "title")
    )
    enabled: bool
    order: int


class Layout(BaseModel):
    blocks: list[Block] = Field(
        max_length=60, validation_alias=AliasChoices("blocks", "layout")
    )


@router.get("/profile/adjustments")
def adjustments(
    scope: str = "global", scope_id: str | None = None, db: Session = Depends(get_db)
):
    ctx = service.context_for(db, scope, scope_id)
    rows = service.history(db)
    undone = {a.undo_id for a in rows}
    items = [
        dict(
            service.serialize(a),
            actor=a.origin,
            new_value=a.value,
            undone=a.id in undone,
            can_undo=a.id not in undone,
        )
        for a in rows
        if not a.undo_id
    ]
    state = service.effective_profile(db, ctx, rows=rows)
    return dict(
        effective_profile=state,
        state=state,
        adjustments=items,
        history=[service.serialize(a) for a in rows],
    )


@router.post("/profile/adjustments")
def adjust(body: Adjustment, db: Session = Depends(get_db)):
    return service.append(db, body)


@router.post("/profile/adjustments/{adjustment_id}/undo")
def undo(adjustment_id: str, db: Session = Depends(get_db)):
    return service.append(db, undo=adjustment_id)


@router.get("/wisdom/report")
def report(subject_id: str | None = None, db: Session = Depends(get_db)):
    return LearningDecisionService(db, subject_id).report()


@router.get("/subjects/{subject_id}/workspace")
def get_workspace(subject_id: str, db: Session = Depends(get_db)):
    return workspace(db, subject_id)


@router.put("/subjects/{subject_id}/stage")
def set_stage(subject_id: str, body: Stage, db: Session = Depends(get_db)):
    return workspace(db, subject_id, stage=body.stage)


@router.put("/subjects/{subject_id}/layout")
def set_layout(subject_id: str, body: Layout, db: Session = Depends(get_db)):
    return workspace(db, subject_id, blocks=body.blocks)


class NotebookMode(BaseModel):
    notebook_mode: Literal["study", "project"]


@router.put("/subjects/{subject_id}/mode")
def set_mode(subject_id: str, body: NotebookMode, db: Session = Depends(get_db)):
    result = workspace(db, subject_id, notebook_mode=body.notebook_mode)
    return dict(ok=True, notebook_mode=result["notebook_mode"], workspace=result)
