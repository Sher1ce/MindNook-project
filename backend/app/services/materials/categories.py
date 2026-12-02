"""资域：用户隔离的邻接分类树、受限查询与串行写事务。"""
from collections import defaultdict

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from ...models.category_models import Category
from ...config import get_settings
from ..platform.auth_context import current_user_id
from ...models import Course, Document, Subject


def user():
    return current_user_id()


def write_lock(db):
    # All category writers lock before reading; SQLite prevents concurrent cycle/name checks.
    if db.bind.dialect.name == "sqlite":
        db.execute(text("BEGIN IMMEDIATE"))
    else:
        raise HTTPException(503, "分类写入目前仅支持 SQLite")


def commit(db):
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "分类名称或关联已变化，请刷新重试") from exc


def owned(db, model, identifier):
    row = db.scalar(select(model).where(model.id == identifier, model.user_id == user()))
    if row is None:
        raise HTTPException(404, "未找到指定资源")
    return row


def rows(db):
    maximum = get_settings().category_max_total
    result = list(db.scalars(select(Category).where(Category.user_id == user()).order_by(
        Category.sort, Category.created_at, Category.id).limit(maximum + 1)))
    if len(result) > maximum:
        raise HTTPException(413, "分类总量超出安全限制，请调整配置后重试")
    return result


def children_of(categories):
    children = defaultdict(list)
    for row in categories:
        children[row.parent_id].append(row)
    return children


def name(value):
    value = value.strip()
    if not value:
        raise HTTPException(422, "分类名不能为空")
    return value


def unique_name(categories, parent_id, value, exclude=None):
    if any(row.parent_id == parent_id and row.id != exclude and
           row.name.casefold() == value.casefold() for row in categories):
        raise HTTPException(409, "同级分类名已存在")


def depth_of(identifier, by_id):
    seen = set()
    while identifier is not None:
        if identifier in seen or identifier not in by_id:
            raise HTTPException(409, "分类树结构异常")
        seen.add(identifier)
        identifier = by_id[identifier].parent_id
    return len(seen)


def descendants(identifier, children):
    result, pending = set(), [identifier]
    while pending:
        current = pending.pop()
        if current in result:
            raise HTTPException(409, "分类树结构异常")
        result.add(current)
        pending.extend(row.id for row in children[current])
    return result


def output(row):
    return {key: getattr(row, key) for key in (
        "id", "parent_id", "name", "sort", "note", "created_at", "updated_at")}


def create(db, body):
    write_lock(db)
    categories = rows(db)
    if len(categories) >= get_settings().category_max_total:
        raise HTTPException(413, "分类总量超出安全限制")
    if body.parent_id is not None:
        owned(db, Category, body.parent_id)
    if depth_of(body.parent_id, {row.id: row for row in categories}) + 1 > get_settings().category_max_depth:
        raise HTTPException(409, "超过分类最大深度")
    values = body.model_dump()
    values["name"] = name(body.name)
    unique_name(categories, body.parent_id, values["name"])
    row = Category(user_id=user(), **values)
    db.add(row)
    commit(db)
    return output(row)


def patch(db, identifier, body):
    write_lock(db)
    row = owned(db, Category, identifier)
    values = body.model_dump(exclude_unset=True)
    if any(value is None for key, value in values.items() if key != "note"):
        raise HTTPException(422, "分类字段不能为 null")
    if "name" in values:
        values["name"] = name(values["name"])
        unique_name(rows(db), row.parent_id, values["name"], row.id)
    for key, value in values.items():
        setattr(row, key, value)
    commit(db)
    return output(row)


def move(db, identifier, body):
    write_lock(db)
    row = owned(db, Category, identifier)
    if body.parent_id is not None:
        owned(db, Category, body.parent_id)
    categories = rows(db)
    by_id = {item.id: item for item in categories}
    subtree = descendants(identifier, children_of(categories))
    if body.parent_id in subtree:
        raise HTTPException(409, "不能移动到自己或子孙分类")
    height = max(depth_of(item, by_id) - depth_of(identifier, by_id) + 1 for item in subtree)
    if depth_of(body.parent_id, by_id) + height > get_settings().category_max_depth:
        raise HTTPException(409, "移动后子树超过分类最大深度")
    unique_name(categories, body.parent_id, row.name, row.id)
    row.parent_id = body.parent_id
    if body.sort is not None:
        row.sort = body.sort
    commit(db)
    return output(row)


def delete(db, identifier, force):
    write_lock(db)
    row = owned(db, Category, identifier)
    categories = rows(db)
    children = children_of(categories)[identifier]
    # Any malformed cross-owner incoming edge blocks deletion without revealing its owner.
    foreign_edges = db.scalar(select(func.count()).select_from(Category).where(
        Category.parent_id == identifier, Category.user_id != user()))
    foreign_subjects = db.scalar(select(func.count()).select_from(Subject).where(
        Subject.category_id == identifier, Subject.user_id != user()))
    if foreign_edges or foreign_subjects:
        raise HTTPException(409, "分类存在不可变更关联")
    subjects = list(db.scalars(select(Subject).where(
        Subject.user_id == user(), Subject.category_id == identifier)))
    if (children or subjects) and not force:
        raise HTTPException(409, "分类非空，请使用 force 上移子分类及学科")
    for child in children:
        unique_name(categories, row.parent_id, child.name, row.id)
    for child in children:
        child.parent_id = row.parent_id
    for subject in subjects:
        subject.category_id = row.parent_id
    db.flush()
    db.delete(row)
    commit(db)
    return {"ok": True, "promoted_categories": len(children), "promoted_subjects": len(subjects)}


def assign(db, body):
    write_lock(db)
    if body.category_id is not None:
        owned(db, Category, body.category_id)
    identifiers = list(dict.fromkeys(([body.subject_id] if body.subject_id else []) + body.subject_ids))
    subjects = [owned(db, Subject, identifier) for identifier in identifiers]
    for subject in subjects:
        subject.category_id = body.category_id
    commit(db)
    return {"ok": True, "subject_ids": identifiers, "category_id": body.category_id}


def tree(db, parent_id, depth, include_counts, offset, limit, max_nodes):
    settings = get_settings()
    if depth > settings.category_max_depth or max_nodes > settings.category_max_nodes:
        raise HTTPException(422, "查询深度或节点预算超过配置限制")
    if parent_id is not None:
        owned(db, Category, parent_id)
    categories = rows(db)
    children = children_of(categories)
    # Validate the complete bounded forest before counting or rendering.
    by_id = {row.id: row for row in categories}
    for row in categories:
        depth_of(row.id, by_id)
    direct_counts = dict(db.execute(select(Subject.category_id, func.count()).where(
        Subject.user_id == user()).group_by(Subject.category_id)).all()) if include_counts else {}
    totals = {}
    if include_counts:
        document_counts = dict(db.execute(select(Subject.category_id, func.count()).join(
            Document, Document.subject_id == Subject.id).where(
                Subject.user_id == user(), Document.user_id == user()).group_by(Subject.category_id)).all())
        course_counts = dict(db.execute(select(Subject.category_id, func.count()).join(
            Course, Course.subject_id == Subject.id).where(
                Subject.user_id == user(), Course.user_id == user()).group_by(Subject.category_id)).all())
        for row in sorted(categories, key=lambda item: depth_of(item.id, by_id), reverse=True):
            own = [direct_counts.get(row.id, 0), document_counts.get(row.id, 0), course_counts.get(row.id, 0)]
            for child in children[row.id]:
                own = [left + right for left, right in zip(own, totals[child.id])]
            totals[row.id] = own
    count = 0
    truncated = False

    def render(row, remaining):
        nonlocal count, truncated
        count += 1
        result = output(row)
        result.update(children=[], has_children=bool(children[row.id]), children_truncated=False)
        if include_counts:
            subjects, documents, courses = totals[row.id]
            result.update(direct_subject_count=direct_counts.get(row.id, 0), subject_count=subjects,
                          doc_count=documents, document_count=documents, course_count=courses)
        for child in children[row.id]:
            if remaining <= 1 or count >= max_nodes:
                result["children_truncated"] = truncated = True
                break
            result["children"].append(render(child, remaining - 1))
        return result

    roots = children[parent_id]
    items = []
    for row in roots[offset:offset + limit]:
        if count >= max_nodes:
            truncated = True
            break
        items.append(render(row, depth))
    next_offset = offset + len(items)
    return {"items": items, "total": len(roots), "offset": offset, "limit": limit,
            "has_more": next_offset < len(roots), "next_offset": next_offset,
            "node_count": count, "truncated": truncated,
            "unassigned_subject_count": direct_counts.get(None, 0) if include_counts else None}
