"""T41 / B2 迁移：把旧错答流水回填为 pending 错题。

只做“安全回填”：
* 只生成 pending，绝不回填 redo_passed（旧 mastered / quality=5 / 连续正确都不算复做通过）。
* 不改旧作答、ReviewItem.status/due_at、也不生成虚拟 quiz。
* 二次运行新增数为 0（按 UNIQUE(user_id,item_key) 去重）。
* 仅采已判分的错答：quiz results 里 grading_status=graded 且 correct=false；
  块题必须同时有已判错事件；ReviewItem 视为历史错题，但写 calibration_reason 说明缺证据。

命令行入口（可对数据库副本先跑 dry-run）：

    .venv/Scripts/python -m app.services.review.mistake_migration --database-url sqlite:///副本.db --dry-run
"""
from __future__ import annotations

import argparse
import json
from datetime import timezone

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from ...models import category_models  # noqa: F401 — Subject.category_id metadata for the standalone CLI
from ...models import (
    Base, Course, KnowledgePoint, KnowledgePointQuestion, LearningEvent, LectureBlock,
    LessonPoint, MistakeState, Question, Quiz, QuizAttempt, ReviewHistory, ReviewItem,
)

REVIEW_REASON = "历史错题（复习队列）：缺少错因、订正方法与独立性记录，待人工校准"
QUIZ_REASON = "历史自测错答：缺少错因与订正记录，待人工校准"
BLOCK_REASON = "历史讲义错答：缺少错因与订正记录，待人工校准"


def _utc(value):
    if value is not None and value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def _iso(value) -> str | None:
    value = _utc(value)
    return value.isoformat() if value is not None else None


def _snapshot(*, stem, answer, reference_answer, graded, correct, independent,
              source, occurred_at, key, explanation=None) -> dict:
    return {
        "stem": stem, "answer": answer, "reference_answer": reference_answer,
        "explanation": explanation, "graded": graded, "correct": correct,
        "independent": independent, "source": source,
        "occurred_at": _iso(occurred_at), "attempt_key": key,
    }


def _quiz_results(attempt: QuizAttempt):
    results = attempt.results or []
    if isinstance(results, str):
        try:
            results = json.loads(results)
        except ValueError:
            results = []
    for row in results:
        if not isinstance(row, dict):
            continue
        if row.get("grading_status", "graded") != "graded":
            continue
        if row.get("correct") is not False:
            continue
        yield row


def _points_for_question(session: Session, question: Question, user_id: str) -> list[str]:
    """只回填服务端可核实的同用户知识点关联，不按题干猜。"""
    return list(session.scalars(select(KnowledgePoint.id).join(
        KnowledgePointQuestion, KnowledgePointQuestion.knowledge_point_id == KnowledgePoint.id,
    ).where(
        KnowledgePointQuestion.question_id == question.id,
        KnowledgePoint.user_id == user_id,
    ).order_by(KnowledgePoint.id)))


def collect(session: Session) -> dict[str, dict]:
    """按 item_key 归并候选；同一题来自多处时保留证据最强的一条。"""
    candidates: dict[tuple[str, str], dict] = {}

    def put(user_id: str, key: str, row: dict) -> None:
        candidates.setdefault((user_id, key), row)

    # 1) 自测错答（有具体作答与判分，证据最强）
    attempts = session.scalars(select(QuizAttempt).order_by(QuizAttempt.submitted_at, QuizAttempt.id))
    for attempt in attempts:
        quiz = session.get(Quiz, attempt.quiz_id)
        if quiz is None or quiz.user_id != attempt.user_id:
            continue
        for result in _quiz_results(attempt):
            question_id = result.get("question_id")
            question = session.get(Question, question_id) if question_id else None
            if question is None or question.user_id != attempt.user_id:
                continue
            used_hint, used_answer = result.get("used_hint"), result.get("used_answer")
            independent = None if used_hint is None and used_answer is None else (
                used_hint is not True and used_answer is not True)
            answer = result.get("my_answer") or result.get("your_answer") or result.get("answer") or ""
            answer = answer if isinstance(answer, str) else str(answer)
            key = f"question:{question.id}"
            put(attempt.user_id, key, {
                "user_id": attempt.user_id, "item_key": key,
                "question_id": question.id, "block_id": None, "question_key": None,
                "subject_id": None,
                "point_ids": _points_for_question(session, question, attempt.user_id),
                "ref": {"kind": "quiz_attempt", "id": attempt.id,
                        "question_key": question.id},
                "snapshot": _snapshot(
                    stem=question.stem, answer=answer,
                    reference_answer=question.answer, graded=True, correct=False,
                    independent=independent, source="quiz",
                    occurred_at=attempt.submitted_at,
                    key=f"quiz_attempt:{attempt.id}:{question.id}",
                    explanation=question.explanation),
                "calibration_reason": QUIZ_REASON,
                "occurred_at": attempt.submitted_at,
            })

    # 2) 复习队列（ReviewItem 存在即代表历史错题）
    items = session.scalars(select(ReviewItem).order_by(ReviewItem.created_at, ReviewItem.id))
    for item in items:
        question = session.get(Question, item.question_id)
        if question is None or question.user_id != item.user_id:
            continue
        key = f"question:{question.id}"
        history = session.scalar(select(ReviewHistory).where(
            ReviewHistory.review_item_id == item.id,
            ReviewHistory.user_id == item.user_id,
            ReviewHistory.correct.is_(False),
        ).order_by(ReviewHistory.created_at.desc(), ReviewHistory.id.desc()).limit(1))
        ref = {"kind": "review_history", "id": history.id if history is not None else None,
               "question_key": question.id}
        occurred = history.created_at if history is not None else item.created_at
        put(item.user_id, key, {
            "user_id": item.user_id, "item_key": key,
            "question_id": question.id, "block_id": None, "question_key": None,
            "subject_id": None,
            "point_ids": _points_for_question(session, question, item.user_id),
            "ref": ref,
            "snapshot": _snapshot(
                stem=question.stem, answer=(history.answer if history is not None else ""),
                reference_answer=question.answer,
                graded=history is not None, correct=False, independent=None,
                source="review", occurred_at=occurred,
                key=(f"review_history:{history.id}" if history is not None
                     else f"manual:{question.id}"),
                explanation=question.explanation),
            "calibration_reason": REVIEW_REASON,
            "occurred_at": occurred,
        })

    # 3) 讲义块错答：必须同时有已判错事件，未批改（correct=False 占位）不采
    events = session.scalars(select(LearningEvent).where(
        LearningEvent.kind == "practice",
        LearningEvent.correct.is_(False),
    ).order_by(LearningEvent.created_at, LearningEvent.id))
    for event in events:
        detail = event.detail or {}
        if detail.get("graded") is not True or not event.block_id:
            continue
        question_key = event.question_id or detail.get("question_id")
        key = f"block:{event.block_id}:{question_key or ''}"
        identifiers = [event.knowledge_point_id, detail.get("knowledge_point_id")]
        identifiers += list(detail.get("knowledge_point_ids") or [])
        block = session.get(LectureBlock, event.block_id)
        for row in (block.questions or []) if block is not None else []:
            if not isinstance(row, dict):
                continue
            if str(row.get("id") or row.get("question_id")) != str(question_key):
                continue
            identifiers.append(row.get("knowledge_point_id"))
        identifiers = list(dict.fromkeys(item for item in identifiers if item))
        point_ids = list(session.scalars(select(KnowledgePoint.id).where(
            KnowledgePoint.id.in_(identifiers), KnowledgePoint.user_id == event.user_id,
        ))) if identifiers else []
        stage = {
            "user_id": event.user_id, "item_key": key,
            "question_id": None, "block_id": event.block_id, "question_key": question_key,
            "subject_id": event.subject_id,
            "ref": {"kind": "learning_event", "id": event.id, "question_key": question_key},
            "snapshot": _snapshot(
                stem=question_key, answer=detail.get("answer") or "",
                reference_answer=None, graded=True, correct=False,
                independent=None, source="block", occurred_at=event.created_at,
                key=f"block_attempt:{detail.get('attempt_id')}"),
            "calibration_reason": BLOCK_REASON,
            "occurred_at": event.created_at,
            "point_ids": point_ids,
        }
        put(event.user_id, key, stage)
    return candidates


def plan_lesson_points(session: Session, user_id: str | None = None,
                       ) -> tuple[list[tuple[str, str, int]], int]:
    """从块题已核实的 knowledge_point_id 推导 lesson_points；返回待建与已存在数。"""
    pending: dict[tuple[str, str], int] = {}
    existing = 0
    for block in session.scalars(select(LectureBlock).order_by(LectureBlock.id)):
        course = session.get(Course, block.course_id)
        if course is None or (user_id is not None and course.user_id != user_id):
            continue
        for index, row in enumerate(block.questions or []):
            if not isinstance(row, dict):
                continue
            point = session.get(KnowledgePoint, row.get("knowledge_point_id")) \
                if row.get("knowledge_point_id") else None
            if point is None or point.user_id != course.user_id:
                continue
            order = int(block.order_index or 0) * 1000 + index
            key = (block.lesson_id, point.id)
            found = session.scalar(select(LessonPoint.id).where(
                LessonPoint.lesson_id == block.lesson_id,
                LessonPoint.point_id == point.id,
            ))
            if found is not None:
                existing += 1
                continue
            pending.setdefault(key, order)
    return [(lesson_id, point_id, order)
            for (lesson_id, point_id), order in pending.items()], existing


def migrate(engine, *, dry_run: bool = False, user_id: str | None = None) -> dict:
    """幂等回填；返回计数报告，可直接作为 dry-run 对照。"""
    Base.metadata.create_all(engine)
    report = {"dry_run": dry_run, "scanned": 0, "created": 0, "existing": 0,
              "skipped_other_user": 0, "by_source": {}, "user_id": user_id,
              "lesson_points_created": 0, "lesson_points_existing": 0}
    with Session(engine) as session:
        candidates = collect(session)
        lesson_points, lesson_points_existing = plan_lesson_points(session, user_id)
        report["lesson_points_created"] = len(lesson_points)
        report["lesson_points_existing"] = lesson_points_existing
        for (owner, key), row in candidates.items():
            report["scanned"] += 1
            if user_id is not None and owner != user_id:
                report["skipped_other_user"] += 1
                continue
            exists = session.scalar(select(MistakeState.id).where(
                MistakeState.user_id == owner, MistakeState.item_key == key))
            if exists is not None:
                report["existing"] += 1
                continue
            kind = (row["ref"] or {}).get("kind") or "manual"
            report["by_source"][kind] = report["by_source"].get(kind, 0) + 1
            report["created"] += 1
            if dry_run:
                continue
            session.add(MistakeState(
                user_id=owner, item_key=key, question_id=row["question_id"],
                block_id=row["block_id"], question_key=row["question_key"],
                subject_id=row.get("subject_id"), point_ids=row.get("point_ids") or [],
                status="pending", cycle=1, version=1, origin_ref=row["ref"],
                last_wrong_ref=row["ref"], origin_snapshot=row["snapshot"],
                calibration_reason=row["calibration_reason"],
            ))
        if dry_run:
            session.rollback()
        else:
            for lesson_id, point_id, order in lesson_points:
                session.add(LessonPoint(lesson_id=lesson_id, point_id=point_id,
                                        order_index=order))
            session.commit()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="B2 错题三态回填（幂等）")
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--user-id", default=None)
    args = parser.parse_args(argv)
    engine = create_engine(args.database_url)
    try:
        report = migrate(engine, dry_run=args.dry_run, user_id=args.user_id)
    finally:
        engine.dispose()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover - 运维入口
    raise SystemExit(main())
