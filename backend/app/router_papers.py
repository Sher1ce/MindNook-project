from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .db import get_db
from .models import PaperAnalysis
from .paper_schemas import PaperAnalyzeIn, PaperAnalysisOut, PaperQuestionsIn, PaperQuestionsOut
from .services import papers
from .services.documents import owned

router = APIRouter(prefix="/papers", tags=["论文分析"])


@router.post("/analyze", response_model=PaperAnalysisOut)
def analyze_paper(body: PaperAnalyzeIn, db: Session = Depends(get_db)):
    return papers.analyze(db, body)


@router.get("/{analysis_id}", response_model=PaperAnalysisOut)
def get_analysis(analysis_id: str, db: Session = Depends(get_db)):
    return papers.analysis_out(db, owned(db, PaperAnalysis, analysis_id))


@router.post("/{analysis_id}/questions", response_model=PaperQuestionsOut)
def generate_checks(analysis_id: str, body: PaperQuestionsIn, db: Session = Depends(get_db)):
    return papers.questions(db, owned(db, PaperAnalysis, analysis_id), body)
