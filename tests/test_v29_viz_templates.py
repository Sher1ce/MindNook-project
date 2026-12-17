import re
from contextlib import closing

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app import db
from app.main import app
from app.services.agent import ai_tools
from app.services.platform import prompts
from app.services.agent.viz_templates import VizTemplateArgs, get_viz_template

LEGACY_CATEGORIES = {"memory_stack", "data_structure", "math_plot", "step_flow", "physics_vector", "wave_motion"}
CATEGORIES = LEGACY_CATEGORIES | {"prob_dist_lab", "physics_vector_circuit", "gradient_descent", "sorting_compare", "calculus_tangent_riemann"}
SKIN_CLASSES = {
    ".card", ".controls", ".param-group", ".slider", ".btn", ".btn-primary", ".badge", ".stage",
    ".num-input", ".seg", ".legend", ".step-note", ".code-pane",
}


@pytest.mark.parametrize("category", sorted(LEGACY_CATEGORIES))
def test_template_is_an_offline_interactive_reference(category):
    output = get_viz_template(None, "local", VizTemplateArgs(category=category))
    data = output.data
    assert not output.empty and not output.truncated
    assert data["category"] == category
    assert set(data["available_categories"]) == CATEGORIES
    assert "自由画板" in data["guidance"]
    assert set(data["skin_classes"]) == SKIN_CLASSES
    assert all(data["skin_classes"].values())

    html = data["reference_html"]
    assert re.match(r"<!-- title: [^\n]+ -->", html)
    assert "<script>" in html and "</script>" in html
    if category == "math_plot":
        assert "<canvas" in html
    elif category == "memory_stack":
        assert 'class="code-pane"' in html and 'class="step-note"' in html
    else:
        assert "<svg" in html
    classes = {f".{name}" for value in re.findall(r'class="([^"]+)"', html) for name in value.split()}
    assert {".card", ".controls", ".badge", ".stage"} <= classes
    if "<button" in html:
        assert {".btn", ".btn-primary"} <= classes
    assert not re.search(r"https?://|\b(?:src|href)\s*=|@import|\burl\((?!\s*#)", html, re.I)
    assert not re.search(r"\b(?:fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon)\s*\(", html)


def test_unknown_category_returns_guidance_and_catalog():
    output = get_viz_template(None, "local", VizTemplateArgs(category="chemistry"))
    assert not output.empty
    assert output.data["category"] is None
    assert output.data["reference_html"] == ""
    assert set(output.data["available_categories"]) == CATEGORIES
    assert set(output.data["skin_classes"]) == SKIN_CLASSES
    assert "暂无示例" in output.data["guidance"]
    assert "自由创作" in output.data["guidance"]


def test_tool_registry_uses_default_category():
    tool = ai_tools.TOOLS["get_viz_template"]
    assert tool.handler is get_viz_template
    assert tool.args_model is VizTemplateArgs
    spec = next(item for item in ai_tools.specs() if item["name"] == tool.name)
    assert spec["arguments"]["properties"]["category"]["default"] == "memory_stack"


def test_tutor_prompt_allows_custom_offline_visualizations():
    prompt = prompts.VISUAL_GUIDANCE
    assert "```interactive-html" in prompt
    assert "`get_viz_template`" in prompt
    assert "禁止黑底或深色背景" in prompt
    assert "外链 CDN" in prompt
    assert "网络请求" in prompt


def test_tool_endpoint_returns_untruncated_reference_or_guidance(monkeypatch):
    engine = db.make_engine("sqlite:///:memory:")
    try:
        db.Base.metadata.create_all(engine)
        monkeypatch.setattr(db, "SessionLocal", sessionmaker(bind=engine))
        with closing(TestClient(app)) as client:
            for arguments, category in (({}, "memory_stack"), ({"category": "other"}, None)):
                response = client.post("/api/ai/tools/get_viz_template", json={"arguments": arguments})
                assert response.status_code == 200, response.text
                result = response.json()
                assert result["status"] == "ok"
                assert not result["truncated"]
                assert result["data"]["category"] == category
                assert bool(result["data"]["reference_html"]) == (category is not None)
    finally:
        engine.dispose()
