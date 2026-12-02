"""知域：只读追溯先修路径与推荐可先攻克的薄弱点。"""

from collections import Counter, defaultdict, deque
from collections.abc import Iterable
from heapq import heapify, heappop, heappush

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, load_only

from ...models import KnowledgePoint, KnowledgePrerequisite
from ...schemas import KnowledgeLearningPathOut, KnowledgePathPoint, KnowledgePathRecommendation
from . import mastery_policy

_BLOCKED_TARGET_SAMPLE_SIZE = 3


def _load_graph(db: Session, user_id: str) -> tuple[dict[str, KnowledgePoint], dict[str, set[str]]]:
    point = KnowledgePoint
    edge = KnowledgePrerequisite
    query = (
        select(point, edge.prerequisite_id)
        .options(load_only(point.id, point.name, point.subject_id, point.importance,
                           point.understanding_status, point.wrong_count))
        .outerjoin(edge, (edge.point_id == point.id) & (edge.user_id == user_id))
        .where(point.user_id == user_id)
    )
    points: dict[str, KnowledgePoint] = {}
    prerequisites: dict[str, set[str]] = defaultdict(set)
    for row, prerequisite_id in db.execute(query):
        points[row.id] = row
        if prerequisite_id is not None:
            prerequisites[row.id].add(prerequisite_id)
    return points, {point_id: prerequisites[point_id] & points.keys() for point_id in points}


def _ancestor_distances(prerequisites: dict[str, set[str]], targets: Iterable[str]) -> dict[str, int]:
    distances = dict.fromkeys(targets, 0)
    pending = deque(distances)
    while pending:
        point_id = pending.popleft()
        for required_id in prerequisites[point_id]:
            if required_id not in distances:
                distances[required_id] = distances[point_id] + 1
                pending.append(required_id)
    return distances


def _topological_order(
    points: dict[str, KnowledgePoint], prerequisites: dict[str, set[str]], selected: set[str],
) -> list[str]:
    def priority(point_id: str) -> tuple[int, int, int, str]:
        point = points[point_id]
        return -point.importance, mastery_policy.level_index(point), -point.wrong_count, point_id

    dependents: dict[str, list[str]] = defaultdict(list)
    remaining = {}
    for point_id in selected:
        required = prerequisites[point_id] & selected
        remaining[point_id] = len(required)
        for required_id in required:
            dependents[required_id].append(point_id)

    ready = [priority(point_id) for point_id in selected if remaining[point_id] == 0]
    heapify(ready)
    ordered = []
    while ready:
        *_, point_id = heappop(ready)
        ordered.append(point_id)
        for dependent in dependents[point_id]:
            remaining[dependent] -= 1
            if remaining[dependent] == 0:
                heappush(ready, priority(dependent))

    if len(ordered) != len(selected):
        raise HTTPException(409, {"code": "DAG_CYCLE_DETECTED", "message": "知识点前置依赖存在环"})
    return ordered


def _point_out(point: KnowledgePoint) -> KnowledgePathPoint:
    return KnowledgePathPoint(
        id=point.id,
        name=point.name,
        subject_id=point.subject_id,
        importance=point.importance,
        wrong_count=point.wrong_count,
        understanding_status=mastery_policy.status_of(point),
        is_weak=mastery_policy.is_weak(point),
        progress_percent=mastery_policy.progress_percent(point),
    )


def learning_path(
    db: Session, user_id: str, point_id: str, *, include_mastered: bool = False, max_depth: int = 10,
) -> KnowledgeLearningPathOut:
    points, prerequisites = _load_graph(db, user_id)
    if point_id not in points:
        raise HTTPException(404, "未找到指定知识点")

    distances = _ancestor_distances(prerequisites, (point_id,))
    ordered = _topological_order(points, prerequisites, set(distances))
    within_depth = {item for item, distance in distances.items() if distance <= max_depth}
    truncated = len(within_depth) < len(distances)
    if truncated:
        ordered = _topological_order(points, prerequisites, within_depth)

    return KnowledgeLearningPathOut(
        target=_point_out(points[point_id]),
        steps=[
            _point_out(points[item]) for item in ordered
            if item != point_id and (include_mastered or mastery_policy.is_weak(points[item]))
        ],
        truncated=truncated,
    )


def recommended_learning_paths(
    db: Session, user_id: str, *, subject_id: str | None = None, limit: int = 5,
) -> list[KnowledgePathRecommendation]:
    points, prerequisites = _load_graph(db, user_id)
    weak = {point_id for point_id, point in points.items() if mastery_policy.is_weak(point)}
    subject = None if subject_id == "none" else subject_id
    targets = {point_id for point_id in weak if subject_id is None or points[point_id].subject_id == subject}
    if not targets:
        return []

    selected = set(_ancestor_distances(prerequisites, targets))
    frontiers: dict[str, set[str]] = {}
    blocked_counts: Counter[str] = Counter()
    samples: dict[str, list[str]] = {}
    for point_id in _topological_order(points, prerequisites, selected):
        upstream = set().union(*(frontiers[required] for required in prerequisites[point_id]))
        if point_id in weak and not upstream:
            upstream.add(point_id)
            samples[point_id] = []
        elif point_id in targets:
            blocked_counts.update(upstream)
            for frontier in upstream:
                if len(samples[frontier]) < _BLOCKED_TARGET_SAMPLE_SIZE:
                    samples[frontier].append(point_id)
        frontiers[point_id] = upstream

    ranked = sorted(samples, key=lambda item: (-blocked_counts[item], -points[item].importance, item))
    return [
        KnowledgePathRecommendation(
            **_point_out(points[item]).model_dump(),
            blocked_weak_count=blocked_counts[item],
            blocked_targets=[_point_out(points[target]) for target in samples[item]],
        )
        for item in ranked[:limit]
    ]
