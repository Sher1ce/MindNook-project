"""Process-wide admission for the single-worker, 2-core server."""

from contextlib import contextmanager
from functools import wraps
from os import getenv
from threading import Lock, local

from fastapi import HTTPException

PDF_WORK = "PDF 处理"
COURSE_WORK = "课程生成"
MATH_WORK = "数学验算"
COURSE_TIMEOUT_SECONDS = 120.0
RETRY_AFTER_SECONDS = 2

OCR_CONCURRENCY = max(1, min(4, int(getenv("OCR_CONCURRENCY", "1"))))
_lock = Lock()
_active: list[str] = []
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
    with _lock:
        if _active and (operation != PDF_WORK or _active[0] != PDF_WORK or len(_active) >= OCR_CONCURRENCY):
            raise HeavyWorkBusy(operation)
        _active.append(operation)
    _owner.active = True
    try:
        yield
    finally:
        del _owner.active
        with _lock:
            _active.remove(operation)


def guard_heavy_work(operation: str):
    def decorate(function):
        @wraps(function)
        def guarded(*args, **kwargs):
            with heavy_work_slot(operation):
                return function(*args, **kwargs)
        return guarded
    return decorate
