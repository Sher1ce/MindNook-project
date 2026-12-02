"""Shared domain: bounded execution, token admission, process-local telemetry.

The four workers and 128 recent summaries live until process exit. Hung synchronous
adapters cannot be killed by Python; their slots remain occupied until they finish.
No replacement workers or unbounded submission queue are created on timeout.
"""
import inspect
import threading
import time
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from copy import deepcopy

from .orchestrator_isolation import dumps

_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="question-pipeline")
_SLOTS = threading.BoundedSemaphore(4)
_LOCK = threading.Lock()
_STARTED = time.time()
_COUNTS = Counter()
_BY_PIPELINE = {}
_REASONS = Counter()
_REJECTIONS = Counter()
_RECENT = deque(maxlen=128)


class BudgetExceeded(ValueError):
    pass


def bounded_call(function, timeout):
    submitted = time.monotonic()
    if timeout <= 0 or not _SLOTS.acquire(timeout=max(0, timeout)):
        raise TimeoutError("pipeline worker capacity or deadline exceeded")
    try:
        future = _POOL.submit(function)
    except BaseException:
        _SLOTS.release()
        raise
    future.add_done_callback(lambda _: _SLOTS.release())
    try:
        return future.result(timeout=max(0, timeout - (time.monotonic() - submitted)))
    except FutureTimeout as exc:
        future.cancel()
        raise TimeoutError("pipeline step deadline exceeded") from exc


class Runtime:
    def __init__(self, llm, config):
        self.llm, self.config = llm, config
        self.deadline = time.monotonic() + config.total_timeout_seconds
        self.remaining_tokens = config.token_budget
        self.reserved_tokens = 0

    def timeout(self):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("pipeline total deadline exceeded")
        return min(remaining, self.config.step_timeout_seconds)

    def invoke(self, messages, step):
        # UTF-8 bytes + framing deliberately overestimate visible input tokens.
        # This is admission accounting, not provider-measured token usage. Hidden
        # provider framing is outside our control, so this is not a billing cap.
        prompt_reserve = len(dumps(messages).encode("utf-8")) + 32 * len(messages)
        output_limit = min(self.config.max_tokens_per_step,
                           self.remaining_tokens - prompt_reserve)
        if output_limit <= 0:
            raise BudgetExceeded("insufficient input and output token allowance")
        reservation = prompt_reserve + output_limit
        self.remaining_tokens -= reservation
        self.reserved_tokens += reservation
        timeout = self.timeout()
        method = getattr(self.llm, "chat_with_usage", None)
        with_usage = callable(method)
        if not with_usage:
            method = getattr(self.llm, "chat", None) or self.llm
        kwargs = {"json_mode": True, "max_tokens": output_limit, "temperature": 0.3}
        if with_usage:
            kwargs["timeout"] = timeout
        # Do not retry TypeError: a second attempt could incur a second LLM charge.
        signature = inspect.signature(method)
        accepts_kwargs = any(p.kind == p.VAR_KEYWORD for p in signature.parameters.values())
        kwargs = {key: value for key, value in kwargs.items()
                  if accepts_kwargs or key in signature.parameters}
        if "max_tokens" not in kwargs:
            raise TypeError("LLM adapter must accept max_tokens for token admission")
        step.llm_called = True
        result = bounded_call(lambda: method(messages, **kwargs), timeout)
        usage = None
        if isinstance(result, tuple) and len(result) == 2:
            result, usage = result
        elif isinstance(result, dict) and "content" in result and "usage" in result:
            usage, result = result["usage"], result["content"]
        if usage:
            getter = usage.get if isinstance(usage, dict) else lambda key: getattr(usage, key, None)
            prompt, completion = getter("prompt_tokens"), getter("completion_tokens")
            if type(prompt) is int and type(completion) is int and prompt >= 0 and completion >= 0:
                step.prompt_tokens, step.completion_tokens = prompt, completion
                step.tokens, step.token_source = prompt + completion, "provider"
                self.remaining_tokens += reservation - step.tokens
                if self.remaining_tokens < 0:
                    raise BudgetExceeded("provider usage exceeded admitted allowance")
        return result


def record(name, steps, degraded, failed, reason):
    reviews = [step for step in steps if step.role.value == "reviewer"]
    calls = [step for step in steps if step.llm_called]
    rejected = any(step.conclusion == "reject" for step in reviews)
    increment = Counter({
        "pipelines": 1, "completed": int(not failed), "failed": int(failed),
        "approved": int(not failed and not degraded), "rejected": int(rejected),
        "degraded": int(degraded), "review_steps": len(reviews),
        "rejected_reviews": sum(step.conclusion == "reject" for step in reviews),
        "llm_calls": len(calls), "tokens": sum(step.tokens or 0 for step in calls),
        "unknown_usage_calls": sum(step.tokens is None for step in calls),
    })
    # Fixed name vocabulary prevents adversarial request names growing counters.
    name = name if name in {"quiz", "variants", "teaching", "session_bank",
                            "question_bank", "rewrite", "cards", "block_teaching",
                            "teaching_session_bank", "teaching_rewrite"} else "other"
    with _LOCK:
        _COUNTS.update(increment)
        _BY_PIPELINE.setdefault(name, Counter()).update(increment)
        if reason:
            _REASONS[reason] += 1
        _REJECTIONS.update(issue.category for step in reviews
                           if step.conclusion == "reject" for issue in step.issues)
        _RECENT.append({"name": name, "degraded": degraded, "failed": failed,
                        "reason": reason, "roles": [{
                            "role": step.role.value, "elapsed_ms": step.elapsed_ms,
                            "tokens": step.tokens, "token_source": step.token_source,
                            "conclusion": step.conclusion, "reject_category": step.reject_category,
                        } for step in steps]})


def get_stats():
    keys = ("pipelines", "completed", "failed", "approved", "rejected", "degraded", "review_steps",
            "rejected_reviews", "llm_calls", "tokens", "unknown_usage_calls")
    with _LOCK:
        counts = {key: _COUNTS[key] for key in keys}
        return {"runs": counts["pipelines"], "approved": counts["approved"],
                "rejected": counts["rejected"], "degraded": counts["degraded"],
                "avg_rounds": counts["review_steps"] / counts["pipelines"]
                if counts["pipelines"] else 0.0,
                "reject_reasons": dict(_REJECTIONS), "counts": counts,
                "reject_rate": counts["rejected_reviews"] / counts["review_steps"]
                if counts["review_steps"] else 0.0,
                "degraded_rate": counts["degraded"] / counts["pipelines"]
                if counts["pipelines"] else 0.0,
                "by_pipeline": {name: dict(value) for name, value in _BY_PIPELINE.items()},
                "reasons": dict(_REASONS), "rejection_categories": dict(_REJECTIONS),
                "recent": deepcopy(list(_RECENT)),
                "lifecycle": {"scope": "process", "started_at": _STARTED,
                              "recent_capacity": 128, "worker_capacity": 4,
                              "reset_on_restart": True},
                "token_accounting": "provider usage only; unavailable usage is null per step; "
                                    "admission reserves UTF-8 input upper bound plus max output"}


def reset_stats():
    """Explicitly reset process-local telemetry; does not cancel active work."""
    with _LOCK:
        _COUNTS.clear()
        _BY_PIPELINE.clear()
        _REASONS.clear()
        _REJECTIONS.clear()
        _RECENT.clear()
