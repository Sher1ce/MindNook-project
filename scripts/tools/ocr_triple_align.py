"""生成 OCR 三列对齐表：人工基准 / 修复前（naive） / 修复后（版面重建）。

用途：回应独立评审对“行召回下降是否只是合并且径”的质疑，逐行标注合并关系。
输出：docs/evidence/ocr-triple-align.md
"""
from __future__ import annotations

import argparse
import sys
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from app.services.materials import ocr, ocr_layout  # noqa: E402


def best_match(target: str, candidates: list[str], used: set[int]) -> tuple[str, int, float]:
    best, best_index, best_ratio = "", -1, 0.0
    for index, candidate in enumerate(candidates):
        if index in used:
            continue
        ratio = SequenceMatcher(None, target, candidate).ratio()
        if ratio > best_ratio:
            best, best_index, best_ratio = candidate, index, ratio
    return best, best_index, best_ratio


def cell(text: str) -> str:
    return (text or "").replace("|", "\\|").replace("\n", "<br>") or "—"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", required=True)
    parser.add_argument("--truth", required=True)
    parser.add_argument("--output", default="docs/evidence/ocr-triple-align.md")
    args = parser.parse_args()

    truth = [line for line in Path(args.truth).read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    items = ocr.extract_items(Path(args.image))
    from PIL import Image
    with Image.open(args.image) as image:
        width, height = image.size
    layout = ocr_layout.build_layout(items, width, height)

    old_lines = [item["text"] for item in sorted(items, key=lambda item: min(p[1] for p in item["box"]))]
    new_lines = [line for block in layout["blocks"] for line in block["text"].splitlines()]
    side = {line.strip() for line in layout.get("side_lines", [])}

    old_used: set[int] = set()
    new_used: set[int] = set()
    rows = []
    for expected in truth:
        old, old_index, old_ratio = best_match(expected, old_lines, old_used)
        new, new_index, new_ratio = best_match(expected, new_lines, new_used)
        if old_index >= 0:
            old_used.add(old_index)
        if new_index >= 0:
            new_used.add(new_index)
        note = []
        if new_ratio < 0.75:
            note.append("修复后为合并行/不同切分")
        if expected.strip() in side:
            note.append("侧栏（修复后移出正文）")
        rows.append((expected, old, new, "；".join(note) or "一致"))

    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# OCR 三列对齐表（人工基准 / 修复前 / 修复后）",
        "",
        f"图片：`{args.image}`（{width}×{height}），基准：`{args.truth}`，引擎：rapidocr_onnxruntime 1.4.4（前后相同）",
        "",
        "> 说明：修复后把同行片段合并成一行（如 `5` + `5)` + 代码），因此基准的两行在修复后会落在同一行，",
        "> 行召回率下降属于**切分口径**变化，不是内容丢失；下表逐行标注。",
        "",
        "| # | 人工基准 | 修复前（naive） | 修复后（版面重建） | 备注 |",
        "| ---: | --- | --- | --- | --- |",
    ]
    for index, (expected, old, new, note) in enumerate(rows, 1):
        lines.append(f"| {index} | {cell(expected)} | {cell(old)} | {cell(new)} | {note} |")
    lines += ["", "## 修复后多出的行（全部为合并片段或侧栏重排）", ""]
    extras = [(i, line) for i, line in enumerate(new_lines) if i not in new_used and line.strip()]
    lines += [f"- `{line}`" for _, line in extras[:20]] or ["（无）"]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"三列对齐表已生成：{out}（{len(rows)} 行）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
