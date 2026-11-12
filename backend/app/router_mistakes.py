"""T41 / B2 错题三态接口：列表、详情、订正、复做核验。

错误体统一 `{detail:{code,message}}`（越权与不存在同样是 404）。
「已复做对」只能由 redo-verification 依据服务端已判作答写入，客户端没有
直接改状态的入口。
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .schemas import (
    MistakeCorrectionIn, MistakeCorrectionResult, MistakeIn, MistakeListOut,
    MistakeOut, MistakeRedoVerificationIn, MistakeRedoVerificationResult,
    MistakeStateOut,
)
from .services import mistake_states
from .services.mistakes import create_mistake

router = APIRouter(prefix="/mistakes", tags=["错题"])


@router.post("", response_model=MistakeOut)
def add_mistake(body: MistakeIn, db: Session = Depends(get_db)):
    return create_mistake(db, body.model_dump())


@router.get("", response_model=MistakeListOut)
def list_mistakes(status: str | None = None, subject_id: str | None = None,
                  offset: int = Query(0, ge=0),
                  limit: int = Query(50, ge=1, le=200),
                  db: Session = Depends(get_db)):
    return mistake_states.list_states(
        db, get_settings().default_user_id, status=status, subject_id=subject_id,
        offset=offset, limit=limit,
    )


@router.get("/{mistake_id}", response_model=MistakeStateOut)
def get_mistake(mistake_id: str, db: Session = Depends(get_db)):
    state = mistake_states.owned_state(db, get_settings().default_user_id, mistake_id)
    return mistake_states.mistake_out(db, state)


@router.post("/{mistake_id}/correction", response_model=MistakeCorrectionResult)
@router.post("/{mistake_id}/correct", response_model=MistakeCorrectionResult,
             include_in_schema=False)  # 旧施工摘要里的简写别名，字段契约同 T41
def correct_mistake(mistake_id: str, body: MistakeCorrectionIn,
                    db: Session = Depends(get_db)):
    user_id = get_settings().default_user_id
    mistake_states.begin_write(db)
    state = mistake_states.owned_state(db, user_id, mistake_id)
    state, transition_id = mistake_states.apply_correction(
        db, user_id, state, cause=body.cause, fix=body.fix, version=body.version,
        idempotency_key=body.idempotency_key,
    )
    db.commit()
    return MistakeCorrectionResult(
        mistake=mistake_states.mistake_out(db, state), transition_id=transition_id,
    )


@router.post("/{mistake_id}/redo-verification", response_model=MistakeRedoVerificationResult)
@router.post("/{mistake_id}/redo", response_model=MistakeRedoVerificationResult,
             include_in_schema=False)  # 旧施工摘要里的简写别名，字段契约同 T41
def verify_mistake_redo(mistake_id: str, body: MistakeRedoVerificationIn,
                        db: Session = Depends(get_db)):
    user_id = get_settings().default_user_id
    mistake_states.begin_write(db)
    state = mistake_states.owned_state(db, user_id, mistake_id)
    state, verified, reason, evidence_ids = mistake_states.verify_redo(
        db, user_id, state, attempt_ref=body.attempt_ref.model_dump(),
        version=body.version, idempotency_key=body.idempotency_key,
    )
    db.commit()
    return MistakeRedoVerificationResult(
        mistake=mistake_states.mistake_out(db, state), verified=verified,
        rejection_reason=reason, evidence_ids=evidence_ids,
    )
