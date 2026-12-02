"""把扫描版 PDF 逐页 OCR 成 Markdown（本地 rapidocr，不调用 LLM）。

用法：
    .venv/Scripts/python.exe scripts/tools/ocr_pdf_to_md.py "D:/x/第一章.pdf" "D:/tmp/第一章.md" [--max-pages N]
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("out")
    ap.add_argument("--max-pages", type=int, default=0)
    ap.add_argument("--resolution", type=int, default=200)
    args = ap.parse_args()

    import pdfplumber
    from app.services.materials import ocr

    lines: list[str] = []
    with pdfplumber.open(args.pdf) as pdf:
        pages = pdf.pages[: args.max_pages or len(pdf.pages)]
        for index, page in enumerate(pages, 1):
            image = page.to_image(resolution=args.resolution).original
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                temp_path = tmp.name
            image.save(temp_path, format="PNG")
            try:
                items = ocr.extract_items(temp_path)
            finally:
                Path(temp_path).unlink(missing_ok=True)
            items.sort(key=lambda item: (min(point[1] for point in item["box"]), min(point[0] for point in item["box"])))
            text = "\n".join(item["text"] for item in items if item.get("text"))
            lines.append(f"\n## 第 {index} 页\n\n{text}\n")
            print(f"page {index}/{len(pages)}: {len(text)} chars", flush=True)

    Path(args.out).write_text("".join(lines), encoding="utf-8")
    print("written:", args.out, "chars:", sum(len(line) for line in lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
