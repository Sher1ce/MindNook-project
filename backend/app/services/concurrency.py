"""Version-checked state transitions with SQL counter increments."""
from fastapi import HTTPException
from sqlalchemy import update


def atomic_update(db, item, values, increments=None):
    model = type(item)
    changes = {**values, "version": model.version + 1}
    for field, amount in (increments or {}).items():
        changes[field] = getattr(model, field) + amount
    with db.no_autoflush:
        changed = db.execute(update(model).where(
            model.id == item.id, model.user_id == item.user_id, model.version == item.version,
        ).values(**changes).execution_options(synchronize_session=False))
    if changed.rowcount != 1:
        raise HTTPException(409, "记录已被另一请求更新，请刷新后重试")
    db.refresh(item)
    return item
