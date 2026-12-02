"""资域：分类树 CRUD 与显式确认的迁移入口。"""
from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy.orm import Session

from ...schemas.category_schemas import (
    CategoryAssign, CategoryIn, CategoryMove, CategoryPatch, MigrationApply, MigrationRollback,
)
from ...db import get_db
from ...services.materials import categories, category_migration

router = APIRouter(prefix="/categories", tags=["分类树"])


@router.get("/tree")
def tree(parent_id: str | None = None, depth: int = Query(default=2, ge=1, le=100),
         include_counts: bool = False, offset: int = Query(default=0, ge=0),
         limit: int = Query(default=100, ge=1, le=500),
         max_nodes: int = Query(default=500, ge=1, le=10000), db: Session = Depends(get_db)):
    return categories.tree(db, parent_id, depth, include_counts, offset, limit, max_nodes)


@router.post("")
def create(body: CategoryIn, db: Session = Depends(get_db)):
    return categories.create(db, body)


@router.post("/assign")
def assign(body: CategoryAssign, db: Session = Depends(get_db)):
    return categories.assign(db, body)


@router.post("/migration/preview")
def preview(db: Session = Depends(get_db)):
    return category_migration.preview(db)


@router.post("/migration/apply")
def apply(body: MigrationApply, db: Session = Depends(get_db)):
    return category_migration.apply(db, body.proposal)


@router.post("/migration/rollback")
def rollback(body: MigrationRollback = Body(default_factory=MigrationRollback), db: Session = Depends(get_db)):
    return category_migration.rollback(db, body.migration_id)


@router.patch("/{category_id}")
def patch(category_id: str, body: CategoryPatch, db: Session = Depends(get_db)):
    return categories.patch(db, category_id, body)


@router.post("/{category_id}/move")
def move(category_id: str, body: CategoryMove, db: Session = Depends(get_db)):
    return categories.move(db, category_id, body)


@router.delete("/{category_id}")
def delete(category_id: str, force: bool = False, db: Session = Depends(get_db)):
    return categories.delete(db, category_id, force)
