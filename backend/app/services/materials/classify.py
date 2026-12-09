import json
import math
import re

from sqlalchemy import select

from ...llm import LLMError, get_fast_llm, get_llm
from ...models import Subject, Chapter, KnowledgePoint
from ..platform import prompts

_original_get_llm = get_llm
AUTO_THRESHOLD = 0.75


def candidate_catalog(db, user_id, subject_id=None):
    candidates = {}
    for key, model in (("subjects", Subject), ("chapters", Chapter), ("knowledge_points", KnowledgePoint)):
        rows = db.scalars(select(model).where(model.user_id == user_id).order_by(model.created_at, model.id)).all()
        candidates[key] = [{"id": row.id, "name": row.name,
                            **({"subject_id": row.subject_id} if model is not Subject else {})} for row in rows]
    subjects = {row["id"]: row for row in candidates["subjects"]}
    if subject_id is not None:
        subjects = {key: row for key, row in subjects.items() if key == subject_id}
        candidates["subjects"] = list(subjects.values())
    for key in ("chapters", "knowledge_points"):
        candidates[key] = [row for row in candidates[key] if row["subject_id"] in subjects]
    return candidates


def _match_name(name, text):
    name = name.strip().casefold()
    if len(name) < 2:
        return False
    if name.isascii():
        return bool(re.search(r"(?<![a-z0-9])" + re.escape(name) + r"(?![a-z0-9])", text))
    return name in text


def _local_match(candidates, title, text, subject_id):
    text = f"{title}\n{text}".casefold()
    subject_matches = {row["id"] for row in candidates["subjects"] if _match_name(row["name"], text)}
    chapters = [row for row in candidates["chapters"] if _match_name(row["name"], text)]
    if subject_id is None:
        specific = {row["subject_id"] for row in chapters if len(row["name"].strip()) >= 4
                    and not re.fullmatch(r"第\s*[\d零〇一二三四五六七八九十百两]+\s*[章节讲]", row["name"].strip())}
        matches = subject_matches | specific
        if len(matches) != 1:
            return {"reason": "学科线索有冲突" if matches else "暂无明确学科线索"}
        subject_id = next(iter(matches))
    chapters = [row for row in chapters if row["subject_id"] == subject_id]
    return {"subject_id": subject_id, "chapter_id": chapters[0]["id"] if len(chapters) == 1 else None,
            "confidence": 0.85, "reason": "匹配已有学科或章节名称"}


def _bounded_payload(text, hint, candidates):
    payload = {"text": text[:1400], "hint": hint, **{key: [] for key in candidates}}

    def size():
        return len((prompts.CLASSIFY + json.dumps(payload, ensure_ascii=False)).encode("utf-8"))

    while size() > 8192:
        payload["text"] = payload["text"][:len(payload["text"]) // 2]
    sent_subject_ids = set()
    for key, rows in candidates.items():
        for row in rows:
            if key != "subjects" and row["subject_id"] not in sent_subject_ids:
                continue
            payload[key].append(row)
            if size() > 8192:
                payload[key].pop()
                break
            if key == "subjects":
                sent_subject_ids.add(row["id"])
    return payload


def classify(db, user_id, text, hint, *, subject_id=None, local_title=None, bounded=False):
    candidates = candidate_catalog(db, user_id, subject_id)
    subjects = {row["id"]: row for row in candidates["subjects"]}
    result = dict(subject_id=None, subject_name=None, chapter_id=None, chapter_name=None,
                  knowledge_point_ids=[], confidence=0.0, reason="没有可用学科", needs_confirmation=True,
                  candidates=candidates)
    if not subjects:
        return result
    try:
        if local_title is not None:
            raw = _local_match(candidates, local_title, text, subject_id)
        else:
            payload = _bounded_payload(text, hint, candidates) if bounded else {"text": text, "hint": hint, **candidates}
            if not payload["subjects"]:
                raise ValueError("分类候选超出上下文预算")
            factory = get_fast_llm if get_llm is _original_get_llm else get_llm
            llm = factory()
            chat_once = getattr(llm, "chat_once", None) if bounded else None
            messages = [{"role": "system", "content": prompts.CLASSIFY},
                        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
            raw = json.loads(chat_once(messages, json_mode=True, timeout=15) if chat_once
                             else llm.chat(messages, json_mode=True))
            candidates = payload
            subjects = {row["id"]: row for row in candidates["subjects"]}
        if not isinstance(raw, dict):
            raise ValueError("分类结果不是对象")
    except (LLMError, ValueError, TypeError):
        result["reason"] = "分类暂不可用，请手动确认"
        if bounded:
            result["degraded"] = True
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
    reason = raw.get("reason") if isinstance(raw.get("reason"), str) else ""
    if bounded and local_title is None:
        reason = "模型匹配已有学科" if subject else "模型未匹配到可用学科"
    result.update(subject_id=subject["id"] if subject else None,
                  subject_name=subject["name"] if subject else None,
                  chapter_id=chapter["id"] if chapter else None,
                  chapter_name=chapter["name"] if chapter else None,
                  knowledge_point_ids=ids, confidence=confidence,
                  needs_confirmation=confidence < AUTO_THRESHOLD, reason=reason)
    return result


def classification_out(result, auto):
    points = {p["id"]: p for p in result.get("candidates", {}).get("knowledge_points", [])}
    return {**result, "auto": auto,
            "knowledge_points": [points[key] for key in result.get("knowledge_point_ids", []) if key in points]}
