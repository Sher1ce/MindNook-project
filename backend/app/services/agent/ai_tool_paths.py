"""shared：DAG 学习路径的只读工具投影。"""
from fastapi import HTTPException
from sqlalchemy.orm import Session

from ...models import KnowledgePoint, Subject
from ...schemas.ai_assistant import GetLearningPathArgs
from ...schemas.knowledge import KnowledgePathPoint
from ..knowledge import knowledge_path
from .ai_contract import CODE_FORBIDDEN, CODE_UNAVAILABLE, ToolError, ToolOutput
from ..knowledge.notes_context import owned

SOURCE_VERSIONS = ("knowledge_path",)


def _project_point(point: KnowledgePathPoint) -> dict:
    return {"point_id": point.id, "name": point.name[:100], "stage": point.understanding_status}


def get_learning_path(db: Session, user_id: str, args: GetLearningPathArgs) -> ToolOutput:
    try:
        if args.point_id is not None:
            owned(db, KnowledgePoint, args.point_id, user_id)
            path = knowledge_path.learning_path(
                db, user_id, args.point_id,
                include_mastered=args.include_mastered, max_depth=args.max_depth,
            )
            data = {"target": _project_point(path.target),
                    "steps": [_project_point(step) for step in path.steps],
                    "truncated": path.truncated}
            return ToolOutput(data, SOURCE_VERSIONS, truncated=path.truncated, empty=not path.steps)

        if args.subject_id is not None:
            owned(db, Subject, args.subject_id, user_id)
        recommendations = knowledge_path.recommended_learning_paths(
            db, user_id, subject_id=args.subject_id, limit=args.limit,
        )
    except HTTPException as exc:
        if exc.status_code == 404:
            raise ToolError(CODE_FORBIDDEN, "未找到指定知识点或学科") from None
        if (exc.status_code == 409 and isinstance(exc.detail, dict)
                and exc.detail.get("code") == "DAG_CYCLE_DETECTED"):
            raise ToolError(CODE_UNAVAILABLE, "知识点前置依赖存在环") from None
        raise

    items = [{**_project_point(point), "blocked_weak_count": point.blocked_weak_count}
             for point in recommendations]
    return ToolOutput({"recommendations": items}, SOURCE_VERSIONS, empty=not items)
