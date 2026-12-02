"""入域：入库清洗层规则（决策 §19）——只删装饰，不改事实、不删句子。"""

import re

from app.services.materials import text_clean
from app.services.materials.parsing import ParsedPage

SENTENCE_RE = re.compile(r"[^。！？!?]+[。！？!?]")


def sentences(text: str) -> list[str]:
    return [item.strip() for item in SENTENCE_RE.findall(text)]


def test_emoji_and_kaomoji_removed_sentences_kept():
    raw = "🐍 第一句是正文。😀第二句也保留！(╯°□°）╯︵ ┻━┻ 第三句？"
    cleaned, stats = text_clean.clean_text(raw)
    assert not any(ord(char) >= 0x1F000 for char in cleaned)
    assert "╯" not in cleaned and "┻" not in cleaned
    assert sentences(cleaned) == ["第一句是正文。", "第二句也保留！", "第三句？"]
    assert stats["removed_emoji"] >= 4
    assert stats["chars_after"] < stats["chars_before"]


def test_decoration_zero_width_and_arrows_removed():
    # 数学箭头 → 已被 P0 白名单保护，装饰性箭头改用 ➤ 验证删除。
    raw = ("★☆ 第一章 ◆ 绪论 ■\n● 知识点一\n➤ 下一节\n"
           "→ 保留数学箭头\n零\u200b宽\u200d字符")
    cleaned, stats = text_clean.clean_text(raw)
    for char in "★☆◆■●➤":
        assert char not in cleaned
    assert "→ 保留数学箭头" in cleaned
    assert "\u200b" not in cleaned and "\u200d" not in cleaned
    assert "第一章 绪论" in cleaned
    assert "知识点一" in cleaned and "下一节" in cleaned
    assert "零宽字符" in cleaned
    assert stats["removed_decor"] >= 8


def test_facts_and_geometry_are_not_rewritten():
    raw = "△ABC 是三角形，◇ABCD 是菱形，x → 0 表示趋近，2 ≤ 3。"
    cleaned, stats = text_clean.clean_text(raw)
    assert cleaned == raw
    assert stats["removed_decor"] == 0 and stats["removed_emoji"] == 0


def test_header_footer_and_page_numbers_removed_across_pages():
    pages = [ParsedPage(f"XX大学课程讲义\n第{index}页\n正文第{index}段，讲述弹性力学的基本概念。",
                        f"p.{index}") for index in range(1, 5)]
    cleaned, stats = text_clean.clean_pages(pages)
    text = "\n".join(page.text for page in cleaned)
    assert "XX大学课程讲义" not in text
    assert all(f"第{index}页" not in text for index in range(1, 5))
    assert [page.locator for page in cleaned] == ["p.1", "p.2", "p.3", "p.4"]
    assert all(f"正文第{index}段，讲述弹性力学的基本概念。" in text for index in range(1, 5))
    assert stats["removed_headers"] == 8


def test_blank_lines_compressed_and_trailing_whitespace_trimmed():
    raw = "第一段。   \n\n\n\n第二段。\t\n\n"
    cleaned, _ = text_clean.clean_text(raw)
    assert cleaned == "第一段。\n\n第二段。"


def test_formula_code_and_table_whitelist_preserved():
    integral = "$$" + "\\int_0^1 x^2 dx" + "$$"
    code = "```python\nprint('😀')  # ★ decor kept in code\n```"
    raw = (f"公式 $E = mc^2$ 与 {integral} 保留。\n"
           f"{code}\n| 列1 | 列2 |\n|---|---|\n| 1 | 2 |\n1. 编号保留\n2) 第二项")
    cleaned, stats = text_clean.clean_text(raw)
    assert "$E = mc^2$" in cleaned
    assert integral in cleaned
    assert code in cleaned
    assert "| 列1 | 列2 |" in cleaned and "|---|---|" in cleaned
    assert "1. 编号保留" in cleaned and "2) 第二项" in cleaned
    assert stats["removed_emoji"] == 0
    assert stats["removed_decor"] == 0


def test_unknown_glyphs_marked_counted_and_positioned():
    raw = "第一行□未知\n第二行有\ufffd替换"
    cleaned, stats = text_clean.clean_text(raw)
    assert cleaned == "第一行⟦?⟧未知\n第二行有⟦?⟧替换"
    assert stats["unknown_glyphs"] == 2
    positions = stats["unknown_positions"]
    assert [(item["line"], item["column"]) for item in positions] == [(1, 4), (2, 5)]
    assert [item["glyph"] for item in positions] == ["□", "\ufffd"]


def test_stats_contract_and_idempotency():
    raw = "★ 标题\n\n\n正文😀保留。"
    cleaned, stats = text_clean.clean_text(raw)
    required = {"removed_emoji", "removed_decor", "removed_headers",
                "unknown_glyphs", "chars_before", "chars_after"}
    assert required <= set(stats)
    again, second = text_clean.clean_text(cleaned)
    assert again == cleaned
    assert second["removed_emoji"] == 0 and second["removed_decor"] == 0
    assert second["unknown_glyphs"] == 0
