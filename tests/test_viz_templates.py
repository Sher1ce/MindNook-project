import re

from app.services.prompts import WISDOM_TUTOR_SYSTEM
from app.services.viz_templates import VizTemplateArgs, get_viz_template


def test_math_plot_has_two_paired_parameters_and_clipped_animation():
    result = get_viz_template(None, "local", VizTemplateArgs(category="math_plot"))
    html = result.data["reference_html"]
    groups = re.findall(r'<div class="param-group">(.*?)</div>', html, flags=re.S)
    assert len(groups) == 2
    for group, limits in zip(groups, ['min="0" max="10" step="1"', 'min="-1.5" max="1.5" step="0.05"'], strict=True):
        assert f'class="slider" type="range" {limits}' in group
        assert f'class="num-input" type="number" {limits}' in group
    assert "requestAnimationFrame(tick)" in html
    assert "cancelAnimationFrame(frame)" in html
    assert re.search(r"ctx\.save\(\);.*ctx\.clip\(\);.*plot\(.*ctx\.restore\(\);", html, flags=re.S)
    assert "绝对误差" in html


def test_visualization_guidance_describes_pairing_animation_and_clipping():
    result = get_viz_template(None, "local", VizTemplateArgs(category="math_plot"))
    assert {".param-group", ".slider", ".num-input"} <= result.data["skin_classes"].keys()
    rule = WISDOM_TUTOR_SYSTEM.split("\n7. ", 1)[1]
    guidance = result.data["guidance"]
    assert '<input type="range" class="slider">' in guidance
    assert ".slider" in rule
    for text in (guidance, rule):
        for term in (".param-group", ".num-input", "requestAnimationFrame", "ctx.clip()", "<clipPath>"):
            assert term in text
