from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...db import get_db
from ...config import get_settings
from ...models import PaperAnalysis, PaperComparison
from ...schemas.paper_compare_schemas import (
    CompareOut, ComparisonList, ComparisonNoteIn, ComparisonNoteOut, PaperCompareIn,
)
from ...schemas.paper_schemas import (
    GuideAnswerIn, GuideAnswerOut, GuideOut, GuideRevealOut, PaperAnalyzeIn,
    PaperAnalysisOut, PaperQuestionsIn, PaperQuestionsOut,
)
from ...services.materials import paper_compare, paper_guide, papers
from ...services.platform.auth_context import current_user_id
from ...services.materials.documents import owned

router = APIRouter(prefix="/papers", tags=["论文分析"])


def _require_guide_enabled():
    # F1 开关默认关闭：关闭时导读接口整体不存在，旧论文行为不变。
    if not get_settings().paper_guide_enabled:
        raise HTTPException(404, "未找到指定资源")


@router.post("/analyze", response_model=PaperAnalysisOut)
def analyze_paper(body: PaperAnalyzeIn, db: Session = Depends(get_db)):
    return papers.analyze(db, body)


@router.get("")
def list_analyses(document_ids: list[str] | None = Query(None),
                  limit: int = Query(100, ge=1, le=100), offset: int = Query(0, ge=0),
                  db: Session = Depends(get_db)):
    query = select(PaperAnalysis).where(PaperAnalysis.user_id == current_user_id())
    if document_ids is not None:
        query = query.where(PaperAnalysis.document_id.in_(document_ids))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    records = db.scalars(query.order_by(PaperAnalysis.created_at.desc(), PaperAnalysis.id.desc())
                         .limit(limit).offset(offset)).all()
    return {"items": [papers.analysis_out(db, record) for record in records], "total": total}


@router.post("/compare", response_model=CompareOut, status_code=201)
def compare_papers(body: PaperCompareIn, db: Session = Depends(get_db)):
    return paper_compare.compare(db, body)


@router.get("/comparisons", response_model=ComparisonList)
def list_comparisons(subject_id: str | None = None, limit: int = Query(20, ge=1, le=100),
                     offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    return paper_compare.list_comparisons(db, subject_id, limit, offset)


@router.get("/comparisons/{comparison_id}", response_model=CompareOut)
def get_comparison(comparison_id: str, db: Session = Depends(get_db)):
    return paper_compare.comparison_out(db, owned(db, PaperComparison, comparison_id))


@router.post("/comparisons/{comparison_id}/note", response_model=ComparisonNoteOut)
def save_comparison_note(comparison_id: str, body: ComparisonNoteIn, db: Session = Depends(get_db)):
    return paper_compare.save_note(db, comparison_id, body)


@router.get("/comparisons/{comparison_id}/export")
def export_comparison(comparison_id: str, format: str = Query("md", pattern="^(md|csv)$"),
                      db: Session = Depends(get_db)):
    result = paper_compare.comparison_out(db, owned(db, PaperComparison, comparison_id))
    content = paper_compare.markdown(result) if format == "md" else paper_compare.export_csv(result)
    return Response(content, media_type="text/markdown" if format == "md" else "text/csv",
                    headers={"Content-Disposition": f'attachment; filename="comparison-{comparison_id}.{format}"'})


@router.get("/{analysis_id}", response_model=PaperAnalysisOut)
def get_analysis(analysis_id: str, db: Session = Depends(get_db)):
    return papers.analysis_out(db, owned(db, PaperAnalysis, analysis_id))


@router.post("/{analysis_id}/questions", response_model=PaperQuestionsOut)
def generate_checks(analysis_id: str, body: PaperQuestionsIn, db: Session = Depends(get_db)):
    return papers.questions(db, owned(db, PaperAnalysis, analysis_id), body)


@router.post("/{analysis_id}/guide", response_model=GuideOut, status_code=201)
def create_paper_guide(analysis_id: str, db: Session = Depends(get_db)):
    _require_guide_enabled()
    return paper_guide.build_guide(db, owned(db, PaperAnalysis, analysis_id))


@router.get("/{analysis_id}/guide", response_model=GuideOut)
def get_paper_guide(analysis_id: str, db: Session = Depends(get_db)):
    _require_guide_enabled()
    return paper_guide.guide_out(db, paper_guide.owned_guide(
        db, owned(db, PaperAnalysis, analysis_id).id, wait_generation=True))


@router.post("/{analysis_id}/guide/{stage}/answer", response_model=GuideAnswerOut)
def answer_paper_guide(analysis_id: str, stage: int, body: GuideAnswerIn,
                       db: Session = Depends(get_db)):
    _require_guide_enabled()
    return paper_guide.answer_checkpoint(
        db, owned(db, PaperAnalysis, analysis_id), stage, body.answer)


@router.post("/{analysis_id}/guide/{stage}/reveal", response_model=GuideRevealOut)
def reveal_paper_guide(analysis_id: str, stage: int, db: Session = Depends(get_db)):
    # N03：查看解析必须显式请求；判分响应与 GET 投影均不携带答案。
    _require_guide_enabled()
    return paper_guide.reveal_checkpoint(
        db, owned(db, PaperAnalysis, analysis_id), stage)
