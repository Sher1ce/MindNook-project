import json
import math

from sqlalchemy import select

from ...llm import LLMError, get_fast_llm, get_llm
from ...models import Subject, Chapter, KnowledgePoint
from ..platform import prompts

_original_get_llm = get_llm


def classify(db, user_id, text, hint):
    candidates = {}
    for key, model in (("subjects", Subject), ("chapters", Chapter), ("knowledge_points", KnowledgePoint)):
        rows = db.scalars(select(model).where(model.user_id == user_id).order_by(model.created_at, model.id)).all()
        candidates[key] = [{"id": row.id, "name": row.name,
                            **({"subject_id": row.subject_id} if model is not Subject else {})} for row in rows]
    subjects = {row["id"]: row for row in candidates["subjects"]}
    for key in ("chapters", "knowledge_points"):
        candidates[key] = [row for row in candidates[key] if row["subject_id"] in subjects]
    result = dict(subject_id=None, subject_name=None, chapter_id=None, chapter_name=None,
                  knowledge_point_ids=[], confidence=0.0, reason="没有可用学科", needs_confirmation=True,
                  candidates=candidates)
    if not subjects:
        return result
    try:
        factory = get_fast_llm if get_llm is _original_get_llm else get_llm
        raw = json.loads(factory().chat([
            {"role": "system", "content": prompts.CLASSIFY},
            {"role": "user", "content": json.dumps({"text": text, "hint": hint, **candidates}, ensure_ascii=False)},
        ], json_mode=True))
        if not isinstance(raw, dict):
            raise ValueError("分类结果不是对象")
    except (LLMError, ValueError, TypeError):
        result["reason"] = "分类暂不可用，请手动确认"
        return result
    subject_id = raw.get("subject_id")
    subject = subjects.get(subject_id) if isinstance(subject_id, str) else None
    chapters = {row["id"]: row for row in candidates["chapters"]}
    chapter_id = raw.get("chapter_id")
    chapter = chapters.get(chapter_id) if isinstance(chapter_id, str) else None
    if chapter and (not subject or chapter["subject_id"] != subject["id"]):
        chapter = None
    points = {row["id"]: row for row in candidates["knowledge_points"]}
    ids = raw.get("knowledge_point_ids", [])
    ids = ids if isinstance(ids, list) else []
    ids = list(dict.fromkeys(key for key in ids if isinstance(key, str) and key in points
                             and subject and points[key]["subject_id"] == subject["id"]))
    try:
        confidence = float(raw.get("confidence", 0))
        confidence = max(0.0, min(1.0, confidence)) if math.isfinite(confidence) else 0.0
    except (TypeError, ValueError, OverflowError):
        confidence = 0.0
    if subject is None:
        confidence = 0.0
    result.update(subject_id=subject["id"] if subject else None,
                  subject_name=subject["name"] if subject else None,
                  chapter_id=chapter["id"] if chapter else None,
                  chapter_name=chapter["name"] if chapter else None,
                  knowledge_point_ids=ids, confidence=confidence,
                  needs_confirmation=confidence < 0.75,
                  reason=raw.get("reason") if isinstance(raw.get("reason"), str) else "")
    return result


def classification_out(result, auto):
    points = {p["id"]: p for p in result.get("candidates", {}).get("knowledge_points", [])}
    return {**result, "auto": auto,
            "knowledge_points": [points[key] for key in result.get("knowledge_point_ids", []) if key in points]}
