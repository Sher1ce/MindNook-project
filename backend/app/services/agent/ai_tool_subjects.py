"""Read-only projections for wisdom, English writing, vocabulary and papers."""
import os
import re
from typing import Literal

from fastapi import HTTPException
from pydantic import Field, model_validator
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ...config import get_settings
from ..platform.user_llm_secrets import bind_worker_llm_context, resolve_effective_llm_config
from ...llm import LLMNotConfigured
from ...models.memory_models import LearnerMemory
from ...models import KnowledgePoint, PaperAnalysis, Subject, WritingTask
from ...schemas.ai_assistant import StrictArgs
from ...models.wisdom_models import (
    WisdomDiagnosis, WisdomLink, WisdomNode, WisdomNodePoint, WisdomNodeSkill, WisdomSubskill,
)
from ..review import wordbook
from ..teaching import writing
from .ai_contract import CODE_FORBIDDEN, ToolError, ToolOutput, iso_utc
from .ai_tool_docs import ChunkScope, Identifier, visible_document
from ..wisdom.wisdom_diagnosis import to_diagnosis_summary
from ..wisdom.wisdom_scoring import determine_subskill_status
from ..wisdom.wisdom_spine import collect_subskill_evidences


class GetWisdomStatusArgs(StrictArgs):
    subject_id: Identifier | None = None
    point_id: Identifier | None = None
    limit: int = Field(5, ge=1, le=8)

    @model_validator(mode="after")
    def _has_scope(self):
        if not (self.subject_id or self.point_id):
            raise ValueError("请指定学科或知识点")
        return self


class GradeEnglishEssayArgs(StrictArgs):
    content: str = Field(min_length=20, max_length=4000)
    prompt: str | None = Field(default=None, min_length=1, max_length=1200)
    task_id: Identifier | None = None
    level: Literal["cet4", "cet6"] = "cet4"


class LookupVocabArgs(StrictArgs):
    word: str = Field(min_length=1, max_length=100)


class GetPaperSummaryArgs(StrictArgs):
    analysis_id: Identifier


def get_wisdom_status(db: Session, user_id: str, args: GetWisdomStatusArgs,
                      *, scope: ChunkScope | None = None) -> ToolOutput:
    subject_id = args.subject_id
    if args.point_id:
        point = db.scalar(select(KnowledgePoint).where(
            KnowledgePoint.id == args.point_id, KnowledgePoint.user_id == user_id,
        ))
        if point is None or (subject_id is not None and point.subject_id != subject_id):
            raise ToolError(CODE_FORBIDDEN, "未找到指定知识点")
        subject_id = point.subject_id
    if subject_id and db.scalar(select(Subject.id).where(
        Subject.id == subject_id, Subject.user_id == user_id,
    )) is None:
        raise ToolError(CODE_FORBIDDEN, "未找到指定学科")
    if scope and (scope.document_ids is not None
                  or scope.subject_id not in (None, subject_id)):
        raise ToolError(CODE_FORBIDDEN, "超出当前智慧库读取范围")

    nodes = select(WisdomNode.id).where(
        WisdomNode.user_id == user_id, WisdomNode.subject_id == subject_id,
    )
    skills = select(WisdomSubskill).where(
        WisdomSubskill.user_id == user_id, WisdomSubskill.subject_id == subject_id,
    )
    diagnoses = select(WisdomDiagnosis).where(
        WisdomDiagnosis.user_id == user_id, WisdomDiagnosis.subject_id == subject_id,
    )
    memories = select(LearnerMemory).where(
        LearnerMemory.user_id == user_id, LearnerMemory.status == "active",
        LearnerMemory.subject_id == subject_id,
    )
    links = select(WisdomLink).where(
        WisdomLink.user_id == user_id, WisdomLink.subject_id == subject_id,
        WisdomLink.kind == "shared_weakness", WisdomLink.status == "active",
    )
    if args.point_id:
        nodes = nodes.where(WisdomNode.id.in_(
            select(WisdomNodePoint.node_id).where(WisdomNodePoint.point_id == args.point_id),
        ))
        skill_ids = skills.with_only_columns(WisdomSubskill.id).where(WisdomSubskill.id.in_(
            select(WisdomNodeSkill.sub_skill_id).where(WisdomNodeSkill.node_id.in_(nodes)),
        ))
        skills = skills.where(WisdomSubskill.id.in_(skill_ids))
        diagnoses = diagnoses.where(or_(WisdomDiagnosis.node_id.in_(nodes),
                                        WisdomDiagnosis.sub_skill_id.in_(skill_ids)))
        memories = memories.where(or_(
            LearnerMemory.knowledge_point_id == args.point_id, LearnerMemory.wisdom_node_id.in_(nodes),
            LearnerMemory.sub_skill_id.in_(skill_ids),
        ))
        links = links.where(or_(WisdomLink.from_node_id.in_(nodes), WisdomLink.to_node_id.in_(nodes)))

    skill_rows = list(db.scalars(skills.order_by(
        WisdomSubskill.updated_at.desc(), WisdomSubskill.id,
    ).limit(args.limit + 1)))
    diagnosis_rows = list(db.scalars(diagnoses.order_by(
        (WisdomDiagnosis.phase == "closure"), WisdomDiagnosis.updated_at.desc(), WisdomDiagnosis.id,
    ).limit(args.limit + 1)))
    memory_rows = list(db.scalars(memories.order_by(
        LearnerMemory.updated_at.desc(), LearnerMemory.id,
    ).limit(args.limit + 1)))
    link_rows = list(db.scalars(links.order_by(
        WisdomLink.confidence.desc(), WisdomLink.id,
    ).limit(args.limit + 1)))
    data = {
        "subject_id": subject_id, "point_id": args.point_id,
        "subskills": [{
            "id": row.id, "title": row.title, "operation": row.operation,
            "lifecycle_status": row.status,
            "status": determine_subskill_status(collect_subskill_evidences(db, user_id, row.id)),
        } for row in skill_rows[:args.limit]],
        "diagnoses": [to_diagnosis_summary(row) for row in diagnosis_rows[:args.limit]],
        "memories": [{
            "id": row.id, "title": row.title, "summary": row.summary[:260],
            "memory_kind": row.memory_kind, "urgency": row.urgency,
            "node_id": row.wisdom_node_id, "subskill_id": row.sub_skill_id,
        } for row in memory_rows[:args.limit]],
        "links": [{
            "id": row.id, "from_node_id": row.from_node_id, "to_node_id": row.to_node_id,
            "kind": row.kind, "subskill_id": row.sub_skill_id, "confidence": row.confidence,
        } for row in link_rows[:args.limit]],
    }
    groups = (skill_rows, diagnosis_rows, memory_rows, link_rows)
    return ToolOutput(data, empty=not any(groups), truncated=any(len(rows) > args.limit for rows in groups))


def grade_english_essay(db: Session, user_id: str, args: GradeEnglishEssayArgs) -> ToolOutput:
    level, prompt = args.level, args.prompt
    if args.task_id:
        task = writing.owned(db, WritingTask, args.task_id, user_id)
        if task.type != "essay":
            raise ToolError(CODE_FORBIDDEN, "未找到指定英语作文题目")
        level, prompt = task.level, task.prompt
    words = len(re.findall(r"[A-Za-z]+(?:['’-][A-Za-z]+)*|\d+(?:\.\d+)?", args.content))
    paragraphs = len(re.split(r"\n\s*\n", args.content))
    minimum = 150 if level == "cet6" else 120
    fallback = {
        "degraded": True, "level": level, "word_count": words, "paragraph_count": paragraphs,
        "score": None, "dimensions": [
            {"name": name, "max": maximum, "score": None}
            for name, maximum in writing.DIMENSIONS["essay"]
        ],
        "sentence_fixes": [], "upgrades": [],
        "overall": "当前仅检查字数与分段。"
        + (f"字数低于 {minimum} 词的常见练习目标。" if words < minimum else ""),
    }
    if os.environ.get("TESTING") == "1":
        return ToolOutput(fallback)

    payload = {"type": "essay", "direction": "zh2en", "level": level,
               "prompt": (prompt or "自由写作")[:1200], "content": args.content}
    try:
        # Reuse the grader below the persistence boundary of grade_submission.
        with bind_worker_llm_context(db, user_id):
            if not resolve_effective_llm_config(get_settings()).api_key:
                return ToolOutput(fallback)
            report = writing._request(writing.prompts.WRITING_GRADE, payload,
                                      lambda raw: writing.normalize_report(raw, "essay"))
    except (HTTPException, LLMNotConfigured):
        return ToolOutput(fallback)
    report.pop("reference", None)
    return ToolOutput({**report, "degraded": False, "level": level,
                       "word_count": words, "paragraph_count": paragraphs})


def lookup_vocab(db: Session, user_id: str, args: LookupVocabArgs) -> ToolOutput:
    word = wordbook.normalize_word(args.word)
    entry = wordbook.lookup(word)
    saved = wordbook.get(db, user_id, word)
    if entry is None and saved is None:
        return ToolOutput({"word": word, "found": False, "in_wordbook": False,
                           "degraded": not wordbook.wordlist_available()}, empty=True)
    data = wordbook.entry_out(word, saved is not None, wordbook.resolve_examples(db, user_id, word))
    fields = ("word", "phonetic", "phonetic_uk", "phonetic_us", "pos",
              "translation", "definition", "levels", "examples", "in_wordbook")
    result = {key: data[key] for key in fields}
    result.update(found=True, in_dictionary=entry is not None, wordbook=None)
    if saved is not None:
        result["wordbook"] = {"status": saved.status, "mastery": saved.mastery,
                              "review_count": saved.review_count, "due_at": iso_utc(saved.due_at)}
        for key in ("phonetic_uk", "phonetic_us"):
            result[key] = getattr(saved, key) or result[key]
    return ToolOutput(result)


_PAPER_TEXT_FIELDS = ("research_question", "methods", "data_and_experiments")
_PAPER_LIST_FIELDS = ("main_findings", "limitations", "reproducibility")


def get_paper_summary(db: Session, user_id: str, args: GetPaperSummaryArgs,
                      *, scope: ChunkScope | None = None) -> ToolOutput:
    paper = db.scalar(select(PaperAnalysis).where(
        PaperAnalysis.id == args.analysis_id, PaperAnalysis.user_id == user_id,
    ))
    if paper is None:
        raise ToolError(CODE_FORBIDDEN, "未找到指定论文")
    if paper.document_id:
        visible_document(db, user_id, paper.document_id, scope)
    elif scope and (scope.document_ids is not None or scope.subject_id is not None):
        raise ToolError(CODE_FORBIDDEN, "未找到当前范围内的论文")
    stored = paper.result if isinstance(paper.result, dict) else {}
    analysis = {key: stored[key] for key in _PAPER_TEXT_FIELDS if isinstance(stored.get(key), str)}
    for key in _PAPER_LIST_FIELDS:
        if isinstance(stored.get(key), list):
            analysis[key] = [item for item in stored[key] if isinstance(item, str)]
    return ToolOutput({
        "analysis_id": paper.id, "document_id": paper.document_id, "title": paper.title,
        "source_ref": f"paper:{paper.id}", "analysis": analysis,
    }, empty=not analysis)


TOOL_DEFINITIONS = (
    ("get_wisdom_status", "读取学科或知识点的子技能、诊断进度与关联记忆链",
     GetWisdomStatusArgs, get_wisdom_status),
    ("grade_english_essay", "诊断英语作文的内容、组织和语言并给出改写建议",
     GradeEnglishEssayArgs, grade_english_essay),
    ("lookup_vocab", "查本地四六级词条与个人生词本复习状态", LookupVocabArgs, lookup_vocab),
    ("get_paper_summary", "按已保存分析 ID 读取论文问题、方法、发现与局限",
     GetPaperSummaryArgs, get_paper_summary),
)
