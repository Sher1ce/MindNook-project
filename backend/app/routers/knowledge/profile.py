from fastapi import APIRouter, Depends
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from ...db import get_db
from ...models import LearnerProfile
from ...services.platform.auth_context import current_user_id
from ...services.knowledge.profile import ProfileData, ProfileInsights, insights, read_profile

router = APIRouter(prefix="/profile", tags=["学习者档案"])


@router.get("", response_model=ProfileData)
def get_profile(db: Session = Depends(get_db)):
    return read_profile(db)


@router.put("", response_model=ProfileData)
def put_profile(body: ProfileData, db: Session = Depends(get_db)):
    values = body.model_dump()
    # 主键限定当前用户；原子 upsert 允许首次保存的并发请求。
    db.execute(insert(LearnerProfile).values(
        user_id=current_user_id(), **values,
    ).on_conflict_do_update(index_elements=["user_id"], set_=values))
    db.commit()
    return body


@router.get("/insights", response_model=ProfileInsights)
def get_insights(db: Session = Depends(get_db)):
    return insights(db)
