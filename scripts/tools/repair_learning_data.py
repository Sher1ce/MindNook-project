"""shared domain: auditable 知/复 repair using existing B1 rules; dry-run is default.

python scripts/tools/repair_learning_data.py --db data/study.db --output audit.json
python scripts/tools/repair_learning_data.py --db data/study.db --apply --journal repair.json
    (no --backup => sqlite backup copy goes to data/backups/learning-repair-<utc>.db)
python scripts/tools/repair_learning_data.py --db data/study.db --apply --journal repair.json --backup before.db
python scripts/tools/repair_learning_data.py --db data/study.db --rollback --journal repair.json
All planning, evidence replay and plan preview run on a SQLite backup in a temporary directory.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
from difflib import SequenceMatcher
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from uuid import NAMESPACE_URL, uuid5

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.models import (Chapter, Course, Document, KnowledgePoint,  # noqa: E402
                        KnowledgePointDocument, KnowledgePointQuestion, LectureBlock,
                        LessonPoint, Question, ReviewItem, Subject)
from app.services.knowledge import knowledge_evidence as b1  # noqa: E402
from app.services.knowledge.knowledge import normalized_name, points_for_question  # noqa: E402
from learning_repair_store import (apply, backup_database, changes, connect,  # noqa: E402
                                   fingerprint, rollback, snapshot, validate_paths, write_json)

THRESHOLD = 0.72
MARGIN = 0.10
DEFAULT_BACKUP_DIR = ROOT / "data" / "backups"
FALLBACK_REASON = "低置信临时章节归属，待校准；关联不代表独立掌握证据"


def stable_id(kind, *parts):
    return str(uuid5(NAMESPACE_URL, "study-agent:learning-repair:v1:" + kind + ":" + ":".join(parts)))


def backup_path(directory):
    """Unique pre-execution sqlite backup name under data/backups by default."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    return Path(directory) / f"learning-repair-{stamp}.db"


def summarize(audit):
    order = {status: index for index, status in enumerate(b1.STATUSES)}
    rises = falls = 0
    for row in audit["recalibration"]:
        before, after = order.get(row["before"]["status"], 0), order.get(row["after"]["status"], 0)
        rises += after > before
        falls += after < before
    return {"mapped_review_items": sum(m["origin_table"] == "review_items" for m in audit["mappings"]),
            "mapped_learn_blocks": sum(m["origin_table"] == "lecture_blocks" for m in audit["mappings"]),
            "points_recomputed": len(audit["recalibration"]),
            "rises": rises, "falls": falls,
            "still_uncalibrated": sum(not row["after"]["calibrated"] for row in audit["recalibration"])}


def similarity(text, point):
    """Conservative lexical score: exact concept mention or bidirectional sequence overlap."""
    text = normalized_name(text)
    name = normalized_name(point.name)
    descriptions = [normalized_name(point.summary or ""), normalized_name(point.detail or "")]
    if not text or not name:
        return 0.0
    if len(name) >= 3 and name in text:
        return 0.95
    if len(text) >= 2 and name in {text + suffix for suffix in ("概念", "基础", "定义")}:
        return 0.92
    def ratio(left, right):
        return max(SequenceMatcher(None, left, right, autojunk=False).ratio(),
                   SequenceMatcher(None, right, left, autojunk=False).ratio())
    return round(max(ratio(text, name), *(ratio(text, value) * 0.85 for value in descriptions)), 6)


def owned(db, model, identifier, user_id):
    row = db.get(model, identifier) if identifier else None
    return row if row is not None and row.user_id == user_id else None


def context_for_question(db, question):
    document = owned(db, Document, question.source_document_id, question.user_id)
    chapter = owned(db, Chapter, question.chapter_id or (document.chapter_id if document else None), question.user_id)
    subjects = {value for value in (document.subject_id if document else None,
                                   chapter.subject_id if chapter else None) if value}
    if len(subjects) != 1:
        raise ValueError(f"Question {question.id}: missing/conflicting subject ownership")
    return subjects.pop(), document, chapter


def choose_point(db, *, user_id, subject_id, text, document=None, chapter=None):
    candidates = list(db.scalars(select(KnowledgePoint).where(
        KnowledgePoint.user_id == user_id, KnowledgePoint.subject_id == subject_id)))
    # Never treat a temporary chapter bucket as a confidently matched concept.
    ranked = sorted(((similarity(text, point), point) for point in candidates
                     if point.status_reason != FALLBACK_REASON), key=lambda row: (-row[0], row[1].id))
    scores = [{"id": point.id, "name": point.name, "score": score} for score, point in ranked]
    confident = ranked and ranked[0][0] >= THRESHOLD and (len(ranked) == 1 or ranked[0][0] - ranked[1][0] >= MARGIN)
    if confident:
        return ranked[0][1], False, {"method": "lexical", "candidates": scores}
    chapters = list(db.scalars(select(Chapter).where(Chapter.user_id == user_id, Chapter.subject_id == subject_id)))
    if chapter is None and chapters:
        ranked_chapters = sorted(chapters, key=lambda c: (-SequenceMatcher(
            None, normalized_name(text), normalized_name(c.name), autojunk=False).ratio(), c.id))
        chapter = ranked_chapters[0]
    if chapter is None:
        raise ValueError(f"Subject {subject_id}: no real chapter exists for a low-confidence fallback")
    point = next((p for p in candidates if normalized_name(p.name) == normalized_name(chapter.name)), None)
    if point is None:
        identifier = stable_id("chapter", user_id, chapter.id)
        point = db.get(KnowledgePoint, identifier)
        if point is None:
            point = KnowledgePoint(id=identifier, user_id=user_id, subject_id=subject_id, name=chapter.name,
                summary=FALLBACK_REASON, detail=json.dumps({"origin_table": "chapters", "origin_id": chapter.id,
                "reason": FALLBACK_REASON}, ensure_ascii=False), calibrated=False, status_reason=FALLBACK_REASON)
            db.add(point)
            db.flush()
    if document and not db.scalar(select(KnowledgePointDocument.id).where(
            KnowledgePointDocument.knowledge_point_id == point.id, KnowledgePointDocument.document_id == document.id)):
        db.add(KnowledgePointDocument(id=stable_id("document", point.id, document.id),
                                     knowledge_point_id=point.id, document_id=document.id))
    return point, True, {"method": "chapter_fallback", "chapter_id": chapter.id,
                         "chapter_selection": "source_document" if document and document.chapter_id == chapter.id else "same_subject_closest",
                         "candidates": scores}


def link_question(db, question, point):
    db.add(KnowledgePointQuestion(id=stable_id("question", point.id, question.id),
                                 knowledge_point_id=point.id, question_id=question.id))
    db.flush()


def repair_copy(path, user_id):
    engine = create_engine("sqlite:///" + Path(path).as_posix())
    audit = {"threshold": THRESHOLD, "minimum_margin": MARGIN, "mappings": [], "recalibration": [], "unresolved": []}
    try:
        with Session(engine, expire_on_commit=False) as db:
            original = list(db.scalars(select(KnowledgePoint).where(KnowledgePoint.user_id == user_id,
                                                                    KnowledgePoint.calibrated.is_(False))))
            affected = {p.id for p in original}
            uncertain = set()
            # Keep uncertain attribution conservative on later runs too, including
            # when a fallback had no replayable answers during its first repair.
            uncertain_questions = set(db.scalars(select(KnowledgePointQuestion.question_id).join(
                KnowledgePoint, KnowledgePoint.id == KnowledgePointQuestion.knowledge_point_id).where(
                KnowledgePoint.user_id == user_id, KnowledgePoint.status_reason == FALLBACK_REASON)))
            newly_uncertain_questions = set()
            for item in db.scalars(select(ReviewItem).where(ReviewItem.user_id == user_id).order_by(ReviewItem.id)):
                question = owned(db, Question, item.question_id, user_id)
                if question is None:
                    raise ValueError(f"Review {item.id} has no owned question")
                if points_for_question(db, question):
                    continue
                subject, document, chapter = context_for_question(db, question)
                point, low, detail = choose_point(db, user_id=user_id, subject_id=subject,
                    text=question.stem + " " + (question.kp_analysis or ""), document=document, chapter=chapter)
                link_question(db, question, point)
                affected.add(point.id)
                if low:
                    uncertain.add(point.id)
                    uncertain_questions.add(question.id)
                    newly_uncertain_questions.add(question.id)
                audit["mappings"].append({"origin_table": "review_items", "origin_id": item.id,
                    "question_id": question.id, "point_id": point.id, "subject_id": subject,
                    "question_stem": question.stem, "point_name": point.name,
                    "subject_name": db.get(Subject, subject).name, "source_document_id": document.id if document else None,
                    "uncertain": low, **detail})
            # Repair only the currently deferred teaching block; avoid speculative history mappings.
            from app.services.teaching.daily_plan import build_daily_plan, block_point
            for pending in build_daily_plan(db, user_id=user_id)["deferred"]:
                if pending.get("reason_code") != "point_unmapped":
                    continue
                block = db.get(LectureBlock, pending["candidate_id"])
                course = owned(db, Course, block.course_id, user_id) if block else None
                if not course or block_point(db, block, user_id):
                    continue
                document = next((d for did in block.source_doc_ids or []
                                 if (d := owned(db, Document, did, user_id)) and d.subject_id == course.subject_id), None)
                chapter = owned(db, Chapter, document.chapter_id, user_id) if document else None
                try:
                    point, low, detail = choose_point(db, user_id=user_id, subject_id=course.subject_id,
                        text=block.title, document=document, chapter=chapter)
                except ValueError as error:
                    audit["unresolved"].append({"origin_table": "lecture_blocks", "origin_id": block.id,
                                                 "reason": str(error)})
                    continue
                db.add(LessonPoint(id=stable_id("lesson", block.lesson_id, point.id),
                                   lesson_id=block.lesson_id, point_id=point.id))
                db.flush()
                # A lesson mapping supports planning only; it does not retroactively attribute old answers.
                audit["mappings"].append({"origin_table": "lecture_blocks", "origin_id": block.id,
                    "lesson_id": block.lesson_id, "point_id": point.id, "point_name": point.name,
                    "block_title": block.title, "subject_id": course.subject_id,
                    "source_document_id": document.id if document else None, "uncertain": low, **detail})
                if low:
                    uncertain.add(point.id)
                    affected.add(point.id)
            for identifier in sorted(affected):
                point = db.get(KnowledgePoint, identifier)
                previous = {column.key: getattr(point, column.key) for column in KnowledgePoint.__table__.columns}
                is_fallback = identifier in uncertain or point.status_reason == FALLBACK_REASON
                before = {"status": point.understanding_status, "calibrated": point.calibrated}
                existing_evidence_ids = {row.id for row in b1.evidence_for_points(db, [point])}
                b1.backfill_point(db, point)
                if is_fallback:
                    for evidence in b1.evidence_for_points(db, [point]):
                        # Preserve pre-existing certified chapter answers. Only
                        # newly replayed or already uncertain rows lose certification.
                        if evidence.question_id in uncertain_questions and (
                                evidence.id not in existing_evidence_ids
                                or (evidence.detail or {}).get("mapping_uncertain")
                                or evidence.question_id in newly_uncertain_questions):
                            evidence.independent = None
                            evidence.detail = {**evidence.detail, "mapping_uncertain": True}
                    db.flush()
                result = b1.recompute_understanding(db, point, backfill=False)
                rows = b1.evidence_for_points(db, [point])
                reason = (FALLBACK_REASON if is_fallback else
                          "已检查 quiz_attempts/review_history/learning_events/block_attempts/teaching_sessions；无可归属原始证据，待校准" if not rows else result.get("status_reason"))
                if not rows or is_fallback:
                    point.calibrated = False
                point.status_reason = reason
                db.flush()
                if all(getattr(point, key) == value for key, value in previous.items() if key not in {"version", "updated_at"}):
                    # B1 temporarily writes its generic reason; a no-op repair must preserve version/time.
                    from sqlalchemy import update
                    db.execute(update(KnowledgePoint).where(KnowledgePoint.id == identifier).values(
                        version=previous["version"], updated_at=previous["updated_at"]))
                    db.refresh(point)
                audit["recalibration"].append({"point_id": identifier, "name": point.name, "before": before,
                    "after": {"status": point.understanding_status, "calibrated": point.calibrated}, "reason": reason,
                    "checked_tables": ["quiz_attempts", "review_history", "learning_events", "block_attempts", "teaching_sessions"],
                    "source_counts": {table: sum((e.detail or {}).get("origin_table") == table for e in rows)
                                      for table in ["quiz_attempts", "review_history", "learning_events", "block_attempts", "session_turns", "teaching_sessions", "review_items"]},
                    "evidence": [{"id": e.id, "source": e.source, "origin_table": e.detail.get("origin_table"),
                        "origin_id": e.detail.get("origin_id"), "dedupe_key": e.dedupe_key,
                        "correct": e.correct, "independent": e.independent,
                        "used_hint": e.used_hint, "used_answer": e.used_answer} for e in rows]})
            db.commit()
            audit["plan"] = build_daily_plan(db, user_id=user_id)
            if any(not task.get("reason") or not task.get("source") or not task.get("minutes") for task in audit["plan"]["tasks"]):
                raise ValueError("Plan task missing reason/source/minutes")
    finally:
        engine.dispose()
    return audit


def plan(database, user_id="local"):
    with TemporaryDirectory(prefix="learning-repair-") as directory:
        copy = Path(directory) / "snapshot.db"
        with connect(database, readonly=True) as source, closing(sqlite3.connect(copy)) as destination:
            source.backup(destination)
        with connect(copy, readonly=True) as source:
            before_hash, before = fingerprint(source), snapshot(source)
        audit = repair_copy(copy, user_id)
        with connect(copy, readonly=True) as source:
            audit.update(before_fingerprint=before_hash, after_fingerprint=fingerprint(source),
                         changes=changes(before, snapshot(source)), status="dry_run", user_id=user_id)
        audit["summary"] = summarize(audit)
        return audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--user-id", default="local")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--rollback", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--journal", type=Path)
    parser.add_argument("--backup", type=Path)
    parser.add_argument("--backup-dir", type=Path, default=DEFAULT_BACKUP_DIR,
                        help="directory for the automatic pre-execution sqlite backup")
    args = parser.parse_args()
    if (args.apply and not args.journal) or (args.rollback and not args.journal):
        parser.error("--apply requires --journal; --rollback requires --journal")
    try:
        validate_paths(args.db, journal=args.journal, backup=args.backup, output=args.output)
    except ValueError as error:
        parser.error(str(error))
    if args.rollback:
        result = rollback(args.db, args.journal)
    else:
        result = plan(args.db, args.user_id)
        if args.apply:
            backup = args.backup or backup_path(args.backup_dir)
            try:
                validate_paths(args.db, journal=args.journal, backup=backup, output=args.output)
            except ValueError as error:
                parser.error(str(error))
            result = apply(args.db, result, args.journal, backup)
            if result["status"] == "noop":
                # Already repaired: still keep the mandated pre-execution sqlite copy.
                backup_database(args.db, backup)
                result = {**result, "backup": str(Path(backup).resolve())}
    if args.output:
        write_json(args.output, result)
    print(json.dumps({"status": result["status"], "changes": len(result.get("changes", [])),
                      "mapped": len(result.get("mappings", [])), "recomputed": len(result.get("recalibration", [])),
                      "rises": result.get("summary", {}).get("rises"),
                      "still_uncalibrated": result.get("summary", {}).get("still_uncalibrated"),
                      "tasks": len(result.get("plan", {}).get("tasks", [])),
                      "backup": result.get("backup")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
