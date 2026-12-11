"""Process-wide admission for the single-worker, 2-core server."""

from contextlib import contextmanager
from functools import wraps
from threading import BoundedSemaphore, local

from fastapi import HTTPException

PDF_WORK = "PDF 处理"
COURSE_WORK = "课程生成"
MATH_WORK = "数学验算"
COURSE_TIMEOUT_SECONDS = 120.0
RETRY_AFTER_SECONDS = 2

_slots = BoundedSemaphore(1)
_owner = local()


class HeavyWorkBusy(HTTPException):
    def __init__(self, operation: str):
        super().__init__(503, f"{operation}繁忙，请稍后重试",
                         headers={"Retry-After": str(RETRY_AFTER_SECONDS)})


@contextmanager
def heavy_work_slot(operation: str, *, reentrant: bool = True):
    # Synchronous helpers called by the admitted job share its slot. A different
    # worker thread always needs its own admission, even with copied ContextVars.
    if getattr(_owner, "active", False):
        if not reentrant:
            raise HeavyWorkBusy(operation)
        yield
        return
    if not _slots.acquire(blocking=False):
        raise HeavyWorkBusy(operation)
    _owner.active = True
    try:
        yield
    finally:
        del _owner.active
        _slots.release()


def guard_heavy_work(operation: str):
    def decorate(function):
        @wraps(function)
        def guarded(*args, **kwargs):
            with heavy_work_slot(operation):
                return function(*args, **kwargs)
        return guarded
    return decorate
