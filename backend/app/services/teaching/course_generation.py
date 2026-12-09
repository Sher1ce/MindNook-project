"""Admission and a deadline for course generation."""

from contextlib import contextmanager
from time import monotonic

from ..platform.heavy_work import COURSE_TIMEOUT_SECONDS, COURSE_WORK, heavy_work_slot


class CourseGenerationTimeout(TimeoutError):
    pass


def time_left(deadline: float) -> float:
    remaining = deadline - monotonic() - 0.25
    if remaining <= 0:
        raise CourseGenerationTimeout("课程生成超时，请重试")
    return remaining


@contextmanager
def course_generation(db, caller_deadline: float | None = None):
    with heavy_work_slot(COURSE_WORK):
        deadline = monotonic() + COURSE_TIMEOUT_SECONDS
        if caller_deadline is not None:
            deadline = min(deadline, caller_deadline)
        try:
            time_left(deadline)
            yield deadline
        except CourseGenerationTimeout:
            db.rollback()
            raise
