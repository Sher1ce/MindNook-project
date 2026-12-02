"""把一批数学题图片逐张 OCR 成结构化 JSON（本地 rapidocr，不做 AI 校准）。

用法：
    .venv/Scripts/python.exe scripts/tools/ocr_math_57.py --images "D:/下载/QQ下载/数学" --out data/cache/ocr_math_57/ocr.json
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.materials import ocr, ocr_layout  # noqa: E402

SUSPICIOUS = {"\ufffd", "\u25a1", "\u25a0", "\u25af"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--images", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    source = Path(args.images)
    files = sorted((p for p in source.iterdir() if p.is_file() and ocr.is_image(p.name)),
                   key=lambda p: p.name)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    pages = []
    started_all = time.perf_counter()
    for index, path in enumerate(files, 1):
        started = time.perf_counter()
        error = None
        try:
            items = ocr.extract_items(path)
            width, height = ocr.image_size(path)
            layout = ocr_layout.build_layout(items, width, height)
        except Exception as exc:  # noqa: BLE001 - 单图失败不能中断整批
            items, width, height, layout = [], 0, 0, {"lines": [], "blocks": []}
            error = f"{type(exc).__name__}: {exc}"

        blocks = [{"type": block["type"], "text": block["text"]}
                  for block in layout.get("blocks", [])]
        text = "\n".join(block["text"] for block in blocks)
        visible = [char for char in text if not char.isspace()]
        lines = [line for line in text.splitlines() if line.strip()]
        scores = [float(item.get("score", 0.0)) for item in items]
        suspicious = sum(1 for char in visible if char in SUSPICIOUS)
        page = {
            "index": index,
            "file": path.name,
            "bytes": path.stat().st_size,
            "width": width,
            "height": height,
            "elapsed_ms": int((time.perf_counter() - started) * 1000),
            "error": error,
            "item_count": len(items),
            "line_count": len(lines),
            "blank_lines": sum(1 for line in text.splitlines() if not line.strip()),
            "char_count": len(visible),
            "mean_score": round(sum(scores) / len(scores), 4) if scores else 0.0,
            "min_score": round(min(scores), 4) if scores else 0.0,
            "low_score_count": sum(1 for score in scores if score < 0.6),
            "suspicious_chars": suspicious,
            "code_chars": sum(1 for block in blocks if block["type"] == "code"
                              for char in block["text"] if not char.isspace()),
            "blocks": blocks,
            "text": text,
        }
        pages.append(page)
        print(f"[{index:02d}/{len(files)}] {path.name} chars={page['char_count']} "
              f"lines={page['line_count']} items={page['item_count']} "
              f"min={page['min_score']} {page['elapsed_ms']}ms"
              + (f" ERROR={error}" if error else ""), flush=True)

    document = {
        "source": str(source),
        "model": "rapidocr_onnxruntime (local, no AI calibration)",
        "calibrated": False,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "elapsed_ms": int((time.perf_counter() - started_all) * 1000),
        "pages": pages,
    }
    out_path.write_text(json.dumps(document, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"written {out_path} pages={len(pages)} total_chars={sum(p['char_count'] for p in pages)}",
          flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
