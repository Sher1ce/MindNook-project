"""Offline interactive-html examples for optional use by the tutor."""

from sqlalchemy.orm import Session

from ...schemas.ai_assistant import StrictArgs
from .ai_contract import ToolOutput

from .viz_template_catalog import _GUIDANCE, _SKIN_CLASSES, _TEMPLATES as _BASE_TEMPLATES
from .viz_template_extra import EXTRA_TEMPLATES
from .viz_template_labs import LAB_TEMPLATES

_TEMPLATES = {**_BASE_TEMPLATES, **EXTRA_TEMPLATES, **LAB_TEMPLATES}


class VizTemplateArgs(StrictArgs):
    category: str = "memory_stack"


def get_viz_template(db: Session, user_id: str, args: VizTemplateArgs) -> ToolOutput:
    """Return a built-in reference or catalog guidance for an unknown category."""
    reference = _TEMPLATES.get(args.category, "")
    guidance = _GUIDANCE
    if not reference:
        guidance = "该类别暂无示例，可从下列类别选一个参考，或直接用画板外壳自由创作。" + guidance
    return ToolOutput({
        "category": args.category if reference else None,
        "available_categories": list(_TEMPLATES),
        "guidance": guidance,
        "skin_classes": _SKIN_CLASSES.copy(),
        "reference_html": reference,
    })


TOOL_DEFINITIONS = (
    (
        "get_viz_template",
        "按需查阅离线交互画板参考，可自由改写或自创。类别："
        + "、".join(_TEMPLATES),
        VizTemplateArgs,
        get_viz_template,
    ),
)
