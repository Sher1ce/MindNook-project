"""P0 回归：清洗层不得误删数学符号（Q4 事故修复）。

真实事故：`N=[(1)/(ε)]+1` 被颜文字规则洗成 `N=[(1)/]+1`（ε 丢失）；
行首/行尾数学箭头 `→/⇒` 被装饰规则删除。修复方式：希腊字母/数学运算符/
数学箭头/上下标白名单 + 数学定界符与跨行块整段保护。
"""

import importlib.util
import re
import sys

from sqlalchemy import text

from app import db
from app.config import ROOT_DIR
from app.models import Document
from app.services.materials import text_clean

SCRIPT = ROOT_DIR / "scripts" / "tools" / "backfill_clean_text.py"
MATH_TOKEN_RE = re.compile(r"[α-ωΑ-Ω≤≥≠∞∑∫→−×÷±√∂∇∈]")
MATH_SYMBOLS = ("αβγδεζηθικλμνξοπρστυφχψωΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩ"
                "×÷±∓≤≥≠≈∞∑∏∫√∂∇∈∉⊂⊃∪∩°′″−⋅…→←↔⇒⇔↑↓"
                "⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉ᵃᵇ")


def load_backfill():
    spec = importlib.util.spec_from_file_location("backfill_clean_text", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_math_symbols_unchanged_in_contexts():
    contexts = [
        "ε δ θ λ μ σ φ π ω Ω 与 αβγδεζηθικλμνξοπρστυφχψω",
        "× ÷ ± ∓ ≤ ≥ ≠ ≈ ∞ ∑ ∏ ∫ √ ∂ ∇ ∈ ∉ ⊂ ⊃ ∪ ∩ ° ′ ″ − ⋅ …",
        "f(ε)+f(ω)+f(Ω)+f(°)+f(∀)+f(△)+f(◇)",
        "→ 0 与 A ⇒ B；x ↔ y；↑ 下降 ↓",
        "上下标：x⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉ᵃᵇ",
        "设 ε>0，取 δ=ε/2，则 |x−a|<δ ⇒ |f(x)−L|<ε。",
    ]
    for text in contexts:
        cleaned, stats = text_clean.clean_text(text)
        assert cleaned == text, (text, cleaned)
        assert stats["removed_emoji"] == 0 and stats["removed_decor"] == 0


def test_formula_paragraph_is_byte_identical():
    paragraph = "\n".join([
        "设 ε>0，取 δ=ε/2。",
        "",
        "$$",
        r"N=[(1)/(ε)]+1, \quad a_n=(1)/(2)<\infty",
        "$$",
        "",
        r"行内 $N=[(1)/(ε)]+1$ 与 \(\omega=\delta/2\) 保留。",
        "",
        r"\[",
        r"\int_0^1 x^2 dx \le \infty",
        r"\]",
        "",
        "(B)ab=−(1)/(2)",
    ])
    cleaned, stats = text_clean.clean_text(paragraph)
    assert cleaned == paragraph
    assert stats["removed_emoji"] == 0 and stats["removed_decor"] == 0


def test_real_decorations_still_removed():
    dirty = ("🐍 正文第一句。😀 第二句。(╯°□°）╯︵ ┻━┻ ★☆◆■●▲➤\n"
             "★ 纯装饰行 ★\n");
    cleaned, stats = text_clean.clean_text(dirty)
    assert "正文第一句" in cleaned and "第二句" in cleaned
    for char in "🐍😀★☆◆■●▲➤":
        assert char not in cleaned
    assert "╯" not in cleaned and "┻" not in cleaned
    assert stats["removed_emoji"] >= 3 and stats["removed_decor"] >= 8


def test_parenthesized_math_is_not_kaomoji():
    for span in ("(ε)", "(ω)", "(Ω)", "(°)", "(∀)", "(△)", "(◇)", "(↔)", "(∞)"):
        assert text_clean.clean_text(span)[0] == span
    cleaned, _ = text_clean.clean_text("(╯°□°）╯︵ ┻━┻")
    assert "╯" not in cleaned and "┻" not in cleaned


def test_math_token_count_invariant():
    raw = ("🐍★ 设 ε>0, δ=ε/2, 则 |x−a|<δ ⇒ |f(x)−L|<ε；∑∫≤∞。"
           "(╯°□°）╯︵ (B)ab=−(1)/(2) 公式 $N=[(1)/(ε)]+1$ ★")
    cleaned, _ = text_clean.clean_text(raw)
    assert len(MATH_TOKEN_RE.findall(cleaned)) == len(MATH_TOKEN_RE.findall(raw))
    assert "N=[(1)/(ε)]+1" in cleaned and "(B)ab=−(1)/(2)" in cleaned


def test_equations_keep_symbols_after_emoji_removal():
    raw = "🐍 N=[(1)/(ε)]+1 ★ (B)ab=−(1)/(2)"
    cleaned, _ = text_clean.clean_text(raw)
    assert "N=[(1)/(ε)]+1" in cleaned
    assert "(B)ab=−(1)/(2)" in cleaned
    assert "🐍" not in cleaned and "★" not in cleaned
    assert len(MATH_TOKEN_RE.findall(cleaned)) == len(MATH_TOKEN_RE.findall(raw))


def test_backfill_reset_recomputes_corrupted_clean(client, db_session):
    module = load_backfill()
    body = "设 ε>0，取 δ=ε/2，则 |x−a|<δ ⇒ |f(x)−L|<ε。"
    response = client.post("/api/documents/text", json={
        "title": "公式密集资料", "text": (body + "😀") * 20})
    assert response.status_code == 200, response.text
    identifier = response.json()["id"]
    corrupted = "设 >0，取 =/2，则 |x−a|<，⇒。"
    db_session.execute(text(
        "UPDATE documents SET content_clean=:clean WHERE id=:id"),
        {"clean": corrupted, "id": identifier})
    db_session.commit()

    dry = module.backfill(db.engine, dry_run=True, reset=True)
    assert dry["reset"] is True and dry["updated"] == 0 and dry["processed"] >= 1
    entry = next(item for item in dry["documents"] if item["id"] == identifier)
    assert entry["chars_before"] > entry["chars_after"]
    assert entry["removed_emoji"] >= 1
    db_session.expire_all()
    assert db_session.get(Document, identifier).content_clean == corrupted

    applied = module.backfill(db.engine, dry_run=False, reset=True)
    assert applied["updated"] >= 1 and applied["failed"] == 0
    db_session.expire_all()
    stored = db_session.get(Document, identifier)
    assert "ε" in stored.content_clean and "δ" in stored.content_clean
    assert "😀" not in stored.content_clean
    assert stored.clean_stats["removed_emoji"] >= 1

    skipped = module.backfill(db.engine, dry_run=True)
    assert skipped["processed"] == 0 and skipped["skipped"] >= 1
