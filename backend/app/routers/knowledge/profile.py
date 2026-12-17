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
    db.execute(insert(LearnerProfile).values(
        user_id=current_user_id(), **values,
    ).on_conflict_do_update(index_elements=["user_id"], set_=values))
    db.commit()
    return body


@router.get("/profile/insights", response_model=ProfileInsights)
def get_insights(db: Session = Depends(get_db)):
    return insights(db)


@router.get("/onboarding/status")
def onboarding_status(db: Session = Depends(get_db)):
    profile = service.profile_view(db)
    return dict(status=profile["onboarding_status"], profile=profile,
                recommended_subjects=["高等数学", "大学英语", "计算机基础"])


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
def home(subject_id: str | None = None, alternative_index: int = 0, db: Session = Depends(get_db)):
    return service.home(db, subject_id, alternative_index)
