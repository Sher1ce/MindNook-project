"""Compatibility facade; import every domain to register complete metadata."""

from .base import *  # noqa: F403
from .base import __all__ as _all_base
from .domain_shared import *  # noqa: F403
from .domain_shared import __all__ as _all_shared
from .domain_teaching import *  # noqa: F403
from .domain_teaching import __all__ as _all_teaching
from .domain_knowledge import *  # noqa: F403
from .domain_knowledge import __all__ as _all_knowledge
from .domain_review import *  # noqa: F403
from .domain_review import __all__ as _all_review
from .word_learning import *  # noqa: F403
from .word_learning import __all__ as _all_word_learning
from .domain_assets import *  # noqa: F403
from .domain_assets import __all__ as _all_assets
from .domain_ingest import *  # noqa: F403
from .domain_ingest import __all__ as _all_ingest
from .domain_chat import *  # noqa: F403
from .domain_chat import __all__ as _all_chat

from .domain_automation import (LearningSignal, TeachingSuggestion, AutomationJob, ExamPolicyOverride, RetestTask, AutomationEvent)
from .agent_run_models import AgentRun, AgentStep, AgentConfirmation, AgentEvent

__all__ = [
    'LearningSignal', 'TeachingSuggestion', 'AutomationJob', 'ExamPolicyOverride', 'RetestTask', 'AutomationEvent',
    "AgentRun", "AgentStep", "AgentConfirmation", "AgentEvent",
    *_all_base,
    *_all_shared,
    *_all_teaching,
    *_all_knowledge,
    *_all_review,
    *_all_word_learning,
    *_all_assets,
    *_all_ingest,
    *_all_chat,
]

del _all_base, _all_shared, _all_teaching, _all_knowledge, _all_review, _all_assets, _all_ingest, _all_chat
del _all_word_learning
