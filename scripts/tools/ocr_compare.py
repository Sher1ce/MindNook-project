"""OCR 修复前后对照：同一图片、同一人工基准、同一 OCR 引擎，仅比较「naive 行排序」与「版面重建」两种输出。

用法：
    python scripts/tools/ocr_compare.py --image D:/tmp/exam_shot.png --truth D:/tmp/exam_shot_gt.txt
输出：
    D:/tmp/ocr_compare_report.md / .json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from app.services.materials import ocr, ocr_layout  # noqa: E402


def edit_distance(a: str, b: str) -> int:
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def normalize(text: str) -> str:
    return "".join(char for char in text if not char.isspace())


def naive_text(items: list[dict]) -> str:
    """修复前行为：按 y 排序后逐行输出，不做行合并/侧栏/缩进处理。"""
    ordered = sorted(items, key=lambda item: min(point[1] for point in item["box"]))
    return "\n".join(item["text"] for item in ordered)


def layout_text(layout: dict) -> str:
    return "\n".join(block["text"] for block in layout["blocks"])


def line_metrics(expected: list[str], actual: list[str]) -> dict:
    used: set[int] = set()
    matched = 0
    errors = 0
    matched_chars = 0
    missing = []
    for exp in expected:
        best, best_index, best_distance = None, -1, None
        for index, line in enumerate(actual):
            if index in used:
                continue
            distance = edit_distance(exp, line)
            if best_distance is None or distance < best_distance:
                best, best_index, best_distance = line, index, distance
        if best is not None and best_distance <= max(2, int(0.25 * len(exp))):
            used.add(best_index)
            matched += 1
            errors += best_distance
            matched_chars += len(exp)
        else:
            missing.append(exp)
    extra = [line for index, line in enumerate(actual) if index not in used and line.strip()]
    return {
        "line_recall": round(matched / len(expected), 4) if expected else 1.0,
        "matched_line_char_accuracy": round(1 - errors / matched_chars, 4) if matched_chars else 0.0,
        "missing": missing[:10],
        "extra": extra[:10],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", required=True)
    parser.add_argument("--truth", required=True)
    parser.add_argument("--output", default=r"D:\tmp\ocr_compare_report")
    args = parser.parse_args()

    truth_lines = [line.strip() for line in Path(args.truth).read_text(encoding="utf-8-sig").splitlines()
                   if line.strip()]
    items = ocr.extract_items(Path(args.image))
    from PIL import Image
    with Image.open(args.image) as image:
        page_width, page_height = image.size
    layout = ocr_layout.build_layout(items, page_width, page_height)

    old_text = naive_text(items)
    new_text = layout_text(layout)
    gt_text = "\n".join(truth_lines)

    old_norm, new_norm, gt_norm = normalize(old_text), normalize(new_text), normalize(gt_text)
    old_distance = edit_distance(gt_norm, old_norm)
    new_distance = edit_distance(gt_norm, new_norm)

    old_lines = old_text.splitlines()
    new_lines = [line for block in layout["blocks"] for line in block["text"].splitlines()]
    side_lines = layout.get("side_lines", [])
    sidebar_start_new = next((index for index, line in enumerate(new_lines) if line in side_lines), None)

    def indentation_count(lines: list[str]) -> int:
        return sum(1 for line in lines if line.startswith(" "))

    report = {
        "image": str(Path(args.image)),
        "engine": "rapidocr_onnxruntime 1.4.4 (same for both)",
        "baseline_naive": {
            "chars": len(old_norm),
            "char_errors_vs_truth": old_distance,
            "char_accuracy_vs_truth": round(1 - old_distance / len(gt_norm), 4) if gt_norm else 0.0,
            "line_count": len(old_lines),
            "indented_lines": indentation_count(old_lines),
            "sidebar_position": next((i for i, line in enumerate(old_lines) if line in side_lines), None),
            **line_metrics(truth_lines, old_lines),
        },
        "layout_new": {
            "chars": len(new_norm),
            "char_errors_vs_truth": new_distance,
            "char_accuracy_vs_truth": round(1 - new_distance / len(gt_norm), 4) if gt_norm else 0.0,
            "line_count": len(new_lines),
            "blocks": [(block["type"], len(block["text"].splitlines())) for block in layout["blocks"]],
            "indented_lines": indentation_count(new_lines),
            "sidebar_start_line": sidebar_start_new,
            **line_metrics(truth_lines, new_lines),
        },
    }
    # 正文区指标：排除侧栏行，避免“侧栏后置”这个有意设计被误读为内容损失
    side_set = {line.strip() for line in side_lines if line.strip()}
    main_new_lines = [line for line in new_lines if line.strip() not in side_set]
    main_new_text = "\n".join(main_new_lines)
    main_gt_lines = [line for line in truth_lines if line.strip() not in side_set]
    main_gt = "\n".join(main_gt_lines)
    main_distance = edit_distance(normalize(main_gt), normalize(main_new_text))
    report["main_content"] = {
        "gt_lines": len(main_gt_lines),
        "recognized_lines": len(main_new_lines),
        "char_accuracy_vs_truth": round(1 - main_distance / len(normalize(main_gt)), 4)
        if normalize(main_gt) else 0.0,
    }
    report["delta"] = {
        "char_errors_change": new_distance - old_distance,
        "char_accuracy_change": report["layout_new"]["char_accuracy_vs_truth"]
        - report["baseline_naive"]["char_accuracy_vs_truth"],
        "line_recall_change": report["layout_new"]["line_recall"] - report["baseline_naive"]["line_recall"],
        "main_content_accuracy": report["main_content"]["char_accuracy_vs_truth"],
        "sidebar_moved_to_end": sidebar_start_new is not None
        and sidebar_start_new > len(new_lines) * 0.6,
    }

    output = Path(args.output)
    output.with_suffix(".json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# OCR 修复前后对照（同一图片 / 同一人工基准 / 同一引擎）",
        "",
        "| 指标 | 修复前（naive 行排序） | 修复后（版面重建） | 变化 |",
        "| --- | ---: | ---: | ---: |",
        f"| 全文字符准确率（对比人工基准） | {report['baseline_naive']['char_accuracy_vs_truth']:.2%} "
        f"| {report['layout_new']['char_accuracy_vs_truth']:.2%} | {report['delta']['char_accuracy_change']:+.2%} |",
        f"| 全文编辑距离 | {old_distance} | {new_distance} | {report['delta']['char_errors_change']:+d} |",
        f"| 行召回率 | {report['baseline_naive']['line_recall']:.2%} | {report['layout_new']['line_recall']:.2%} "
        f"| {report['delta']['line_recall_change']:+.2%} |",
        f"| 缩进行数 | {report['baseline_naive']['indented_lines']} | {report['layout_new']['indented_lines']} | "
        f"{report['layout_new']['indented_lines'] - report['baseline_naive']['indented_lines']:+d} |",
        f"| 侧栏出现位置（行号） | {report['baseline_naive']['sidebar_position']} | "
        f"{report['layout_new']['sidebar_start_line']} | 移出正文 |",
        f"| 正文区字符准确率（排除侧栏） | - | {report['main_content']['char_accuracy_vs_truth']:.2%} | 基准 |",
        "",
        "## 修复后新增的错误（extra 行）",
        "",
    ]
    extra_new = report["layout_new"]["extra"]
    lines.extend(f"- {line}" for line in extra_new) if extra_new else lines.append("（无）")
    lines += ["", "## 修复后仍缺失的内容", ""]
    missing_new = report["layout_new"]["missing"]
    lines.extend(f"- {line}" for line in missing_new) if missing_new else lines.append("（无）")
    output.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"全文对比: 旧 {report['baseline_naive']['char_accuracy_vs_truth']:.2%} -> "
          f"新 {report['layout_new']['char_accuracy_vs_truth']:.2%} "
          f"({report['delta']['char_accuracy_change']:+.2%})")
    print(f"行召回: {report['baseline_naive']['line_recall']:.2%} -> {report['layout_new']['line_recall']:.2%}")
    print(f"报告: {output.with_suffix('.md')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
