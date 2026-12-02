"""知域：知识点前置图谱。边从知识点指向它的直接前置。"""

from collections import defaultdict

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ...models import KnowledgePoint, KnowledgePrerequisite


def _begin_write(db: Session) -> None:
    connection = db.connection()
    if connection.dialect.name != "sqlite":
        return
    # 只读查询可能已开启 SQLAlchemy 事务，需检查 SQLite 自身的状态。
    if connection.connection.driver_connection.in_transaction:
        connection.exec_driver_sql("UPDATE knowledge_prerequisites SET id = id WHERE 0")
    else:
        connection.exec_driver_sql("BEGIN IMMEDIATE")


def _require_points(db: Session, user_id: str, *point_ids: str) -> None:
    ids = set(point_ids)
    owned = set(db.scalars(select(KnowledgePoint.id).where(
        KnowledgePoint.user_id == user_id, KnowledgePoint.id.in_(ids),
    )))
    if owned != ids:
        raise HTTPException(404, "未找到指定知识点")


def _point_edges(point_id: str, user_id: str):
    return select(KnowledgePrerequisite).where(
        KnowledgePrerequisite.user_id == user_id, KnowledgePrerequisite.point_id == point_id,
    )


def _graph(
    db: Session, user_id: str, excluding: str | None = None,
) -> defaultdict[str, set[str]]:
    edge = KnowledgePrerequisite
    query = select(edge.point_id, edge.prerequisite_id).where(edge.user_id == user_id)
    if excluding is not None:
        query = query.where(edge.point_id != excluding, edge.prerequisite_id != excluding)
    graph: defaultdict[str, set[str]] = defaultdict(set)
    for point_id, prerequisite_id in db.execute(query):
        graph[point_id].add(prerequisite_id)
    return graph


def _check_edge(graph: dict[str, set[str]], point_id: str, prerequisite_id: str) -> None:
    pending = [prerequisite_id]
    seen: set[str] = set()
    while pending:
        current = pending.pop()
        if current == point_id:
            raise HTTPException(409, {"code": "DAG_CYCLE_DETECTED", "message": "前置依赖会形成环"})
        if current not in seen:
            seen.add(current)
            pending.extend(graph.get(current, ()))


def add_prerequisite(
    db: Session, point_id: str, prerequisite_id: str, user_id: str,
) -> KnowledgePrerequisite:
    _begin_write(db)
    _require_points(db, user_id, point_id, prerequisite_id)
    existing = db.scalar(_point_edges(point_id, user_id).where(
        KnowledgePrerequisite.prerequisite_id == prerequisite_id,
    ))
    if existing is not None:
        return existing
    _check_edge(_graph(db, user_id), point_id, prerequisite_id)
    edge = KnowledgePrerequisite(user_id=user_id, point_id=point_id, prerequisite_id=prerequisite_id)
    db.add(edge)
    db.flush()
    return edge


def list_all_prerequisites(db: Session, user_id: str) -> list[KnowledgePrerequisite]:
    return list(db.scalars(select(KnowledgePrerequisite).where(
        KnowledgePrerequisite.user_id == user_id,
    ).order_by(KnowledgePrerequisite.created_at, KnowledgePrerequisite.id)))


def list_prerequisites(db: Session, point_id: str, user_id: str) -> list[KnowledgePrerequisite]:
    _require_points(db, user_id, point_id)
    return list(db.scalars(_point_edges(point_id, user_id).order_by(
        KnowledgePrerequisite.created_at, KnowledgePrerequisite.id,
    )))


def remove_prerequisite(db: Session, point_id: str, prerequisite_id: str, user_id: str) -> None:
    _begin_write(db)
    _require_points(db, user_id, point_id, prerequisite_id)
    edge = db.scalar(_point_edges(point_id, user_id).where(
        KnowledgePrerequisite.prerequisite_id == prerequisite_id,
    ))
    if edge is None:
        raise HTTPException(404, "未找到指定前置依赖")
    db.delete(edge)
    db.flush()


def direct_prerequisite_ids(db: Session, point_id: str, user_id: str) -> list[str]:
    edge = KnowledgePrerequisite
    return list(db.scalars(_point_edges(point_id, user_id).with_only_columns(
        edge.prerequisite_id,
    ).order_by(edge.created_at, edge.id)))


def rehang_prerequisites(db: Session, source_id: str, target_id: str, user_id: str) -> None:
    """在调用方事务内重挂双向关联。无法无环重挂时拒绝本次合并。"""
    _begin_write(db)
    edge = KnowledgePrerequisite
    affected = list(db.scalars(select(edge).where(
        edge.user_id == user_id, or_(edge.point_id == source_id, edge.prerequisite_id == source_id),
    )))
    if not affected:
        return

    graph = _graph(db, user_id, excluding=source_id)
    moved = []
    redundant = []
    for row in affected:
        point_id = target_id if row.point_id == source_id else row.point_id
        prerequisite_id = target_id if row.prerequisite_id == source_id else row.prerequisite_id
        if point_id == prerequisite_id or prerequisite_id in graph[point_id]:
            redundant.append(row)
            continue
        _check_edge(graph, point_id, prerequisite_id)
        graph[point_id].add(prerequisite_id)
        moved.append((row, point_id, prerequisite_id))

    for row in redundant:
        db.delete(row)
    for row, point_id, prerequisite_id in moved:
        row.point_id = point_id
        row.prerequisite_id = prerequisite_id
    db.flush()
