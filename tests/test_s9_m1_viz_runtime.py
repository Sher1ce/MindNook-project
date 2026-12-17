"""S9-M1 backend protocol tests for Dual-Track Visual Runtime v2."""

from app.services.agent.chat_router_helpers import chat_rules
from app.services.agent.llm import resolve_chat_temperature
from app.services.agent.viz_template_catalog import _GUIDANCE
from app.services.teaching.teaching_visualization import (
    INTERACTIVE_ANIMATION_RULE,
    VIZ_SCENE_RULE,
)


def test_viz_scene_and_theme_harmonization_rules():
    assert "viz-scene" in VIZ_SCENE_RULE
    for kind in ("matrix-attention", "stepper-flow", "function-plot"):
        assert kind in VIZ_SCENE_RULE

    assert "viz-scene" in INTERACTIVE_ANIMATION_RULE
    assert "interactive-html" in INTERACTIVE_ANIMATION_RULE
    assert "window.MindNookViz" in INTERACTIVE_ANIMATION_RULE
    assert "var(--ground)" in INTERACTIVE_ANIMATION_RULE
    assert "黑底" in INTERACTIVE_ANIMATION_RULE
    assert "不含脚本" not in INTERACTIVE_ANIMATION_RULE
    assert "不含脚本" not in _GUIDANCE


def test_system_rules_and_temperature_include_viz_scene():
    assert "viz-scene" not in chat_rules("auto")
    rules = chat_rules("auto", "请画图演示")
    assert "viz-scene" in rules
    assert resolve_chat_temperature(question="帮我画一个 viz-scene 演示") == 0.40
    assert resolve_chat_temperature(question="讲解 self-attention", assistant_preview="```viz-scene\n{}\n```") == 0.40
