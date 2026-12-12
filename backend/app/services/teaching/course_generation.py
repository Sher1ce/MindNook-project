"""Admission, deadlines and bounded model recovery for course generation."""

import json
import re
from contextlib import contextmanager
from time import monotonic

from fastapi import HTTPException
from httpx import TimeoutException
from openai import APITimeoutError

from ...llm import LLMError, LLMNotConfigured
from ..platform.heavy_work import COURSE_TIMEOUT_SECONDS, COURSE_WORK, heavy_work_slot


class CourseGenerationTimeout(TimeoutError):
    pass


def validate_tutorial_lesson(content: str) -> None:
    sections = re.split(r"(?m)^##[ \t]+([^\n]+)\n", content)
    required = {"核心概念": 28, "完整示例": 48, "易错点": 18, "独立练习": 20}
    found = {name.strip(): body for name, body in zip(sections[1::2], sections[2::2])}
    for name, minimum in required.items():
        body = re.sub(r"\[L\d+\]", "", found.get(name, ""))
        if sum(character.isalnum() for character in body) < minimum:
            raise ValueError(f"讲义小节内容不足：{name}")


def time_left(deadline: float) -> float:
    remaining = deadline - monotonic() - 0.25
    if remaining <= 0:
        raise CourseGenerationTimeout("课程生成超时，请重试")
    return remaining


def course_json_object(raw: str, *, allow_wrapped: bool = False) -> dict:
    """Validate the top-level shape, optionally accepting a model's surrounding prose."""
    try:
        result = json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find("{"), raw.rfind("}")
        if not allow_wrapped or not 0 <= start < end:
            raise
        result = json.loads(raw[start:end + 1])
    if not isinstance(result, dict):
        raise ValueError("生成内容不是 JSON 对象")
    return result


def request_course_json(messages, parse, *, primary, recovery, deadline, failure,
                        max_tokens: int, primary_timeout: float = 55.0, recovery_timeout: float = 25.0):
    """Reserve time for one recovery and validate each response within the deadline."""
    attempts = [(primary, True, primary_timeout)]
    if recovery is not None:
        attempts.append((recovery, False, recovery_timeout))
    error = None
    for model_factory, json_mode, cap in attempts:
        try:
            remaining = time_left(deadline) if deadline is not None else 90.0
            attempt_messages = messages
            if json_mode and recovery is not None and deadline is not None:
                remaining -= min(recovery_timeout, remaining / 3)
            if not json_mode:
                attempt_messages = [*messages, {"role": "user", "content":
                    "请用简洁的正文完成请求，保留要求的全部课时、字段及可核对的证据。只返回 JSON 对象。"}]
            raw = model_factory().chat_once(attempt_messages, json_mode=json_mode,
                                            max_tokens=max_tokens, timeout=min(remaining, cap))
            result = parse(raw)
            if deadline is not None:
                time_left(deadline)
            return result
        except CourseGenerationTimeout:
            raise
        except LLMNotConfigured as exc:
            raise HTTPException(503, failure) from exc
        except (LLMError, TimeoutError, TimeoutException, APITimeoutError, ValueError, TypeError) as exc:
            error = exc
    if deadline is not None:
        time_left(deadline)
    cause = error
    while cause is not None:
        if isinstance(cause, (TimeoutError, TimeoutException, APITimeoutError)):
            raise CourseGenerationTimeout("课程生成超时，请重试") from error
        cause = cause.__cause__
    raise HTTPException(502, failure) from error


@contextmanager
def course_generation(db, caller_deadline: float | None = None):
    with heavy_work_slot(COURSE_WORK):
        deadline = monotonic() + COURSE_TIMEOUT_SECONDS
        if caller_deadline is not None:
            deadline = min(deadline, caller_deadline)
        try:
            time_left(deadline)
            yield deadline
        except Exception:
            db.rollback()
            raise
