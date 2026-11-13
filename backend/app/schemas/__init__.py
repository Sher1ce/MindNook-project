"""schema 公开契约门面。

原 `backend/app/schemas.py` 按域拆分到本包（common / content / knowledge / quiz /
teaching / review），本模块只做 re-export，41 个导入方 `from app.schemas import X`
无需改动。新增模型请放进对应域模块，并在该模块的 `__all__` 登记。
"""

# 保留拆分前旧模块的模块级导入名，保证 `dir(app.schemas)` 的公开契约不变。
from datetime import datetime, timezone  # noqa: F401
from typing import Annotated, Literal  # noqa: F401
from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, field_validator, model_validator  # noqa: F401

from .common import *  # noqa: F403
from .common import __all__ as _all_common
from .content import *  # noqa: F403
from .content import __all__ as _all_content
from .knowledge import *  # noqa: F403
from .knowledge import __all__ as _all_knowledge
from .quiz import *  # noqa: F403
from .quiz import __all__ as _all_quiz
from .teaching import *  # noqa: F403
from .teaching import __all__ as _all_teaching
from .review import *  # noqa: F403
from .review import __all__ as _all_review

__all__ = sorted([
    *_all_common,
    *_all_content,
    *_all_knowledge,
    *_all_quiz,
    *_all_teaching,
    *_all_review,
])

del _all_common, _all_content, _all_knowledge, _all_quiz, _all_teaching, _all_review
