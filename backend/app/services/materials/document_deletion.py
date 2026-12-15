import logging
from contextlib import ExitStack

from fastapi import HTTPException
from sqlalchemy import select

from ...models import Document, Subject
from ...models.wisdom_models import DocumentProfile
from . import documents as service
from .document_profiles import bump_wisdom_revision


def delete_subjects_with_documents(db, ids, expected_count, user_id):
    connection = db.connection()
    if connection.dialect.name == "sqlite" and not connection.connection.driver_connection.in_transaction:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
    subjects = db.scalars(select(Subject).where(
        Subject.user_id == user_id, Subject.id.in_(ids),
    ).with_for_update()).all()
    if len(subjects) != len(set(ids)):
        raise HTTPException(404, "学科不存在，请刷新后重试")
    records = db.scalars(select(Document).where(
        Document.user_id == user_id, Document.subject_id.in_(ids),
    ).with_for_update()).all()
    if len(records) != expected_count:
        raise HTTPException(409, "学科下的资料数量已变化，请刷新后重新确认删除")
    delete_records(db, records, subjects)


def _quarantine(document):
    quarantined = None
    if document.file_path:
        try:
            original = (service.STORAGE_ROOT / document.file_path).resolve()
            if not original.is_relative_to(service.STORAGE_ROOT.resolve()):
                raise OSError("原始文件路径超出存储目录")
            if original.is_file():
                quarantine_dir = (original.parent / ".quarantine").resolve()
                if not quarantine_dir.is_relative_to(original.parent):
                    raise OSError("隔离目录超出原始文件目录")
                quarantine_dir.mkdir(exist_ok=True)
                quarantined = quarantine_dir / f"{service.new_id()}-{original.name}"
                original.replace(quarantined)
        except OSError as exc:
            raise HTTPException(500, "隔离原始文件失败，请检查目录权限") from exc
    return (quarantined, original) if quarantined else None


def delete_records(db, records, subjects=()):
    staged = []
    with ExitStack() as restore:
        try:
            for document in records:
                pair = _quarantine(document)
                if pair:
                    temporary, original = pair
                    restore.callback(temporary.replace, original)
                    staged.append(temporary)
                bump_wisdom_revision(db, document.id, user_id=document.user_id)
                db.query(DocumentProfile).filter_by(document_id=document.id).delete(synchronize_session=False)
                service.clear_chunks(db, document.id)
                db.delete(document)
            db.flush()
            for subject in subjects:
                db.delete(subject)
            db.commit()
        except Exception:
            db.rollback()
            raise
        restore.pop_all()
    for quarantined in staged:
        try:
            quarantined.unlink()
        except OSError:
            logging.getLogger(__name__).warning("文档已删除，隔离文件清理失败：%s", quarantined, exc_info=True)
