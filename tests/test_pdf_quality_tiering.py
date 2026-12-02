import pytest

from app.models import Document
from app.services.materials.parsing import ParsedPage
from app.services.materials.pdf_quality import filter_actionable_warnings, inspect_page, summarize_document_warnings


def _page(index, *lines):
    quality = inspect_page([], [{"text": line} for line in lines])
    return ParsedPage("\n".join(lines), f"p.{index}", quality["warnings"], "pdf_layout")


@pytest.mark.parametrize("lines", [
    ["周", "学时", "课程教学大纲"],
    ["1"] * 5 + ["章节内容"] * 7,
    ["1"] * 8 + ["教学内容与要求包括理论讲授、课堂讨论和课后练习"] * 4,
])
def test_outline_short_lines_are_not_fragmentation(lines):
    assert _page(1, *lines).warnings == []


def test_formula_density_is_only_an_internal_diagnostic():
    quality = inspect_page([], [{"text": "lim x=0; " * 8}])
    assert quality["speculative_radical_only"] is True
    assert quality["missing_symbols"] == ["√"]
    assert quality["warnings"] == []


def test_one_anomalous_page_does_not_flag_otherwise_healthy_textbook():
    pages = [_page(i, "教材正文和练习内容") for i in range(1, 10)]
    pages.append(_page(10, "符号占位 ⟦PUA:E001⟧"))
    assert pages[-1].warnings
    assert summarize_document_warnings(pages) == []


def test_document_summary_counts_affected_pages_once():
    pages = [_page(i, "扫描件可读正文") for i in range(1, 7)]
    pages += [_page(i, "符号占位 ⟦PUA:E001⟧", *(["字"] * 12)) for i in range(7, 11)]
    assert all(len(page.warnings) == 2 for page in pages[-4:])
    warnings = summarize_document_warnings(pages)
    assert len(warnings) == 1
    assert "4/10 页" in warnings[0]
    assert "符号缺失或异常" in warnings[0] and "版面破碎" in warnings[0]
    assert filter_actionable_warnings(warnings) == warnings


def test_short_document_keeps_confirmable_symbol_anomaly():
    page = _page(1, "此处的平方根写成另一种形式。")
    assert filter_actionable_warnings(page.warnings) == page.warnings
    assert "1/1 页" in summarize_document_warnings([page])[0]


def test_filter_preserves_actionable_and_stale_warnings():
    pua = "p.3：解析质量警告：1 个未知 PUA 符号已保留可见占位"
    stale = "stale：来源已变更，请重新归档"
    budget = "p.4：PDF 页数较多，本地 OCR 兜底已达单次预算上限，其余页面已采用快速文字提取"
    failed = "p.5：解析质量警告：OCR 兜底失败，已保留版面文本与符号占位，请核对原 PDF"
    assert filter_actionable_warnings([
        "p.1：解析质量警告：可能缺失数学符号 √，需图像核对",
        "p.2：解析质量警告：单/双字行占比 66.7%，版面可能破碎",
        "p.2：OCR 兜底：补齐 1 个区域；数学公式仍需核对原 PDF",
        pua, stale, budget, failed, pua,
    ]) == [pua, stale, budget, failed]


def test_document_api_filters_stored_warnings_on_list_and_detail(client, document, db_session):
    stored = db_session.get(Document, document["id"])
    guess = "p.1：解析质量警告：可能缺失数学符号 √，需图像核对"
    pua = "p.2：解析质量警告：1 个未知 PUA 符号已保留可见占位"
    stored.warnings = [guess, pua]
    db_session.commit()

    detail = client.get(f"/api/documents/{stored.id}")
    assert detail.status_code == 200
    assert detail.json()["warnings"] == [pua]
    listing = client.get("/api/documents")
    assert listing.status_code == 200
    assert next(item["warnings"] for item in listing.json() if item["id"] == stored.id) == [pua]
    db_session.refresh(stored)
    assert stored.warnings == [guess, pua]


def test_blank_pages_and_budget_are_visible_in_the_summary():
    pages = [_page(i, "扫描件可读正文") for i in range(1, 7)]
    pages += [
        ParsedPage("", f"p.{i}", ["解析质量警告：该页未提取到文字", "本地 OCR 兜底已达单次预算上限"])
        for i in range(7, 11)
    ]
    warnings = summarize_document_warnings(pages)
    assert len(warnings) == 2
    assert "4/10 页" in warnings[0]
    assert "预算上限" in warnings[1]
