"""Explicit review responses for domain fakes used by teaching/quiz tests."""

from copy import deepcopy
from functools import wraps
import json


def approve_review(chat):
    """Keep review calls out of domain response queues and domain call counts."""
    @wraps(chat)
    def wrapped(self, messages, *args, **kwargs):
        if "ORCHESTRATOR_REVIEW" in messages[0]["content"]:
            if not hasattr(self, "review_calls"):
                self.review_calls = []
            self.review_calls.append(deepcopy(messages))
            return json.dumps({
                "conclusion": "approve", "basis": "Offline domain-test review approved.",
                "issues": [],
            })
        return chat(self, messages, *args, **kwargs)

    return wrapped
