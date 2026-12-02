"""资域：仅确认后的 proposal 落库；快照反向操作遇到后续编辑时保守拒绝。"""
import hashlib
import json
from collections import defaultdict

from fastapi import HTTPException
from sqlalchemy import func, select

from ...models.category_models import Category, CategoryMigration
from ...config import get_settings
from ...models import Chapter, Course, Document, Subject, new_id
from . import categories as service


def preview(db):
    """Read-only local inference: stable suggestions, fresh in-memory revision; no writes."""
    nodes, assignments = [], []
    warnings = ["建议树仅依据现有名称及关联推断，请编辑并确认后应用；未关联学科的资料/课程不自动迁移。"]
    existing = service.rows(db)
    limit = max(0, min(1000, get_settings().category_max_total - len(existing)))
    subjects = list(db.scalars(select(Subject).where(Subject.user_id == service.user(),
        Subject.category_id.is_(None)).order_by(Subject.id).limit(limit + 1)))
    if len(subjects) > limit:
        warnings.append("建议已达剩余容量或节点上限；其余学科保留待下一批确认。")
    subjects = subjects[:limit]
    identifiers = [subject.id for subject in subjects]
    document_counts = dict(db.execute(select(Document.subject_id, func.count()).where(
        Document.user_id == service.user(), Document.subject_id.in_(identifiers)
    ).group_by(Document.subject_id)).all())
    course_counts = dict(db.execute(select(Course.subject_id, func.count()).where(
        Course.user_id == service.user(), Course.subject_id.in_(identifiers)
    ).group_by(Course.subject_id)).all())
    evidence_docs, evidence_courses = defaultdict(list), defaultdict(list)
    for model, grouped in ((Document, evidence_docs), (Course, evidence_courses)):
        ranked = select(model.id, model.subject_id, model.title,
                        func.row_number().over(partition_by=model.subject_id, order_by=model.id).label("rn")
        ).where(model.user_id == service.user(), model.subject_id.in_(identifiers)).subquery()
        for row in db.execute(select(ranked.c.id, ranked.c.subject_id, ranked.c.title).where(
                ranked.c.rn <= 10).order_by(ranked.c.subject_id, ranked.c.id).limit(10000)):
            grouped[row.subject_id].append(row)
    root_names = {row.name.casefold() for row in existing if row.parent_id is None}
    for subject in subjects:
        if subject.category_id is not None:
            continue
        if len(nodes) >= limit:
            warnings.append("建议已达节点上限，剩余学科保留待下一批确认。")
            break
        key = f"subject:{subject.id}"
        proposed_name = subject.name.strip()[:200] or "未命名学科"
        if proposed_name.casefold() in root_names:
            warnings.append(f"学科 {subject.id} 的同名根分类已存在，需手动归类。")
            continue
        root_names.add(proposed_name.casefold())
        related_docs = evidence_docs[subject.id]
        related_courses = evidence_courses[subject.id]
        evidence = [{"kind": "subject", "id": subject.id, "name": subject.name},
                    {"kind": "document_count", "count": document_counts.get(subject.id, 0)},
                    {"kind": "course_count", "count": course_counts.get(subject.id, 0)}]
        evidence += [{"kind": "document", "id": row.id, "title": row.title[:200]}
                     for row in related_docs[:10]]
        nodes.append({"key": key, "parent_key": None, "name": proposed_name, "sort": len(nodes),
                      "note": "由现有学科及其课程、资料关联推断", "confidence": 0.95,
                      "evidence": evidence})
        assignments.append({"subject_id": subject.id, "category_key": key, "expected_category_id": None})
        seen = set()
        for course in related_courses:
            title = course.title.strip()[:200]
            if not title or title.casefold() in seen or len(nodes) >= limit or get_settings().category_max_depth < 2:
                continue
            seen.add(title.casefold())
            nodes.append({"key": f"course:{course.id}", "parent_key": key, "name": title,
                          "sort": len(seen) - 1, "note": "课程标题候选分类；课程原关联保留",
                          "confidence": 0.65, "evidence": [{"kind": "course", "id": course.id}]})
    return {"proposal": {"version": 1, "revision": new_id(), "nodes": nodes,
                         "assignments": assignments}, "warnings": warnings}


def category_snapshot(row):
    values = service.output(row)
    for key in ("created_at", "updated_at"):
        values[key] = values[key].isoformat()
    return values


def result(row, idempotent):
    return {"migration_id": row.id, "status": row.status, "idempotent": idempotent,
            "category_ids": row.snapshot["category_ids"]}


def apply(db, proposal):
    service.write_lock(db)
    serialized = json.dumps(proposal.model_dump(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(serialized.encode()).hexdigest()
    previous = db.scalar(select(CategoryMigration).where(
        CategoryMigration.user_id == service.user(), CategoryMigration.proposal_hash == digest))
    if previous is not None:
        if previous.status != "applied":
            raise HTTPException(409, "此方案已回滚，请重新预览和确认方案")
        return result(previous, True)
    categories = service.rows(db)
    settings = get_settings()
    if len(categories) + len(proposal.nodes) > settings.category_max_total:
        raise HTTPException(413, "分类总量超出安全限制")
    nodes = {node.key: node for node in proposal.nodes}
    if not nodes or len(nodes) != len(proposal.nodes):
        raise HTTPException(422, "建议树节点为空或 key 重复")
    # Validate all subject ownership and optimistic expectations before any inserts.
    subjects = {}
    for assignment in proposal.assignments:
        if assignment.subject_id in subjects:
            raise HTTPException(422, "学科映射重复")
        subject = service.owned(db, Subject, assignment.subject_id)
        if assignment.expected_category_id is not None:
            service.owned(db, Category, assignment.expected_category_id)
        if subject.category_id != assignment.expected_category_id:
            raise HTTPException(409, "学科分类已变化，请重新预览确认")
        if assignment.category_key not in nodes:
            raise HTTPException(422, "学科映射引用不存在的分类 key")
        subjects[subject.id] = subject
    ordered, visiting, complete = [], set(), set()

    def visit(key):
        # Iterative traversal bounds adversarial chains before Python recursion limits.
        path, current = [], key
        while current not in complete and current is not None:
            if current not in nodes:
                raise HTTPException(422, "建议树父 key 不存在")
            if current in visiting:
                raise HTTPException(409, "建议树存在循环")
            visiting.add(current)
            path.append(current)
            if len(path) > settings.category_max_depth:
                raise HTTPException(409, "建议树超过分类最大深度")
            current = nodes[current].parent_key
        for item in reversed(path):
            visiting.remove(item)
            complete.add(item)
            ordered.append(item)

    for key in nodes:
        visit(key)
    depths, sibling_names = {}, set()
    for key in ordered:
        node = nodes[key]
        depths[key] = depths.get(node.parent_key, 0) + 1
        if depths[key] > settings.category_max_depth:
            raise HTTPException(409, "建议树超过分类最大深度")
        node_name = service.name(node.name)
        sibling_key = (node.parent_key, node_name.casefold())
        if sibling_key in sibling_names:
            raise HTTPException(409, "建议树存在同级重名")
        sibling_names.add(sibling_key)
        if node.parent_key is None:
            service.unique_name(categories, None, node_name)
    identifiers = {key: new_id() for key in nodes}
    created = []
    for key in ordered:
        node = nodes[key]
        row = Category(id=identifiers[key], user_id=service.user(),
                       parent_id=identifiers.get(node.parent_key), name=service.name(node.name),
                       sort=node.sort, note=node.note)
        db.add(row)
        # Explicit topological insertion avoids SQLAlchemy's absent ORM relationships.
        db.flush()
        created.append(row)
    mappings = []
    for assignment in proposal.assignments:
        subject = subjects[assignment.subject_id]
        mappings.append({"subject_id": subject.id, "before": subject.category_id,
                         "after": identifiers[assignment.category_key]})
        subject.category_id = identifiers[assignment.category_key]
    db.flush()
    snapshot = {"version": 1, "proposal": proposal.model_dump(), "category_ids": identifiers,
                "categories": [category_snapshot(row) for row in created], "assignments": mappings,
                "legacy_subject_ids": list(subjects),
                "legacy_chapter_ids": list(db.scalars(select(Chapter.id).where(
                    Chapter.user_id == service.user(), Chapter.subject_id.in_(subjects))))}
    migration = CategoryMigration(user_id=service.user(), proposal_hash=digest, snapshot=snapshot)
    db.add(migration)
    service.commit(db)
    return result(migration, False)


def rollback(db, migration_id=None):
    service.write_lock(db)
    if migration_id:
        migration = service.owned(db, CategoryMigration, migration_id)
    else:
        migration = db.scalar(select(CategoryMigration).where(
            CategoryMigration.user_id == service.user(), CategoryMigration.status == "applied"
        ).order_by(CategoryMigration.created_at.desc(), CategoryMigration.id.desc()).limit(1))
        if migration is None:
            raise HTTPException(404, "没有可回滚的分类迁移")
    if migration.status == "rolled_back":
        return result(migration, True)
    snapshot = migration.snapshot
    created_ids = set(snapshot["category_ids"].values())
    categories = []
    conflict = "迁移后分类或学科关联已变化；为保留后续编辑，回滚已拒绝"
    for saved in snapshot["categories"]:
        row = db.scalar(select(Category).where(Category.id == saved["id"], Category.user_id == service.user()))
        if row is None or category_snapshot(row) != saved:
            raise HTTPException(409, conflict)
        categories.append(row)
    # Incoming edges/assignments added after apply, including malformed foreign-owner edges,
    # must never be silently detached by FK ON DELETE SET NULL.
    incoming = list(db.scalars(select(Category).where(Category.parent_id.in_(created_ids))))
    if any(row.id not in created_ids for row in incoming):
        raise HTTPException(409, conflict)
    expected = {item["subject_id"]: item for item in snapshot["assignments"]}
    attached = list(db.scalars(select(Subject).where(Subject.category_id.in_(created_ids))))
    if any(row.id not in expected or row.user_id != service.user() for row in attached):
        raise HTTPException(409, conflict)
    subjects = []
    for item in snapshot["assignments"]:
        row = db.scalar(select(Subject).where(Subject.id == item["subject_id"], Subject.user_id == service.user()))
        if row is None or row.category_id != item["after"]:
            raise HTTPException(409, conflict)
        if item["before"] is not None:
            prior = db.scalar(select(Category).where(Category.id == item["before"], Category.user_id == service.user()))
            if prior is None:
                raise HTTPException(409, conflict)
        subjects.append((row, item["before"]))
    for subject, original in subjects:
        subject.category_id = original
    db.flush()
    # Snapshot was written in parent-before-child order. Delete leaves first.
    for row in reversed(categories):
        db.delete(row)
        db.flush()
    migration.status = "rolled_back"
    service.commit(db)
    return result(migration, False)
