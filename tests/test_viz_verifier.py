import pytest

from app.services.agent.viz_template_extra import EXTRA_TEMPLATES
from app.services.agent.viz_verifier import verify_interactive_html


@pytest.mark.parametrize("category", EXTRA_TEMPLATES)
def test_extra_templates_pass_the_verifier_and_fit_the_tool_envelope(client, category):
    response = client.post("/api/ai/tools/get_viz_template", json={"arguments": {"category": category}})
    assert response.status_code == 200
    output = response.json()
    assert output["status"] == "ok" and not output["truncated"]
    source = output["data"]["reference_html"]
    assert source == EXTRA_TEMPLATES[category]
    assert verify_interactive_html(source) == []
    assert '<section class="card">' in source and source.count("<button") >= 3
    guidance = output["data"]["guidance"]
    for term in ("<!DOCTYPE html>", "createPlayer", "springTo", "bindDrag", "bindHover", "setupCanvas"):
        assert term in guidance


def test_allows_pointer_capture_animation_regex_and_local_svg_fragments():
    source = """<svg><defs><path id="shape"/></defs><use href="#shape"/></svg>
    <canvas></canvas><script>
    const canvas = document.querySelector('canvas');
    canvas.addEventListener('pointerdown', e => {
        if (e.isPrimary && /[)]/.test(e.pointerType)) canvas.setPointerCapture(e.pointerId);
        requestAnimationFrame(() => canvas.getContext('2d').clearRect(0, 0, 10, 10));
    });
    </script>"""
    assert verify_interactive_html(source) == []


@pytest.mark.parametrize(("source", "expected"), [
    ('<svg><image href="https://example.com/p.png"/></svg>', "external_asset"),
    ('<img srcset="https://example.com/a.png 2x"><canvas></canvas>', "external_asset"),
    ('<canvas style="background-image: url(local.png)"></canvas>', "external_asset"),
    ('<script>new WebSocket("wss://example.com/");</script>', "external_asset"),
    ('<canvas style="background-color:#101010"></canvas>', "dark_background"),
])
def test_external_resources_and_unthemed_dark_background_are_rejected(source, expected):
    assert expected in {issue.code for issue in verify_interactive_html(source)}
