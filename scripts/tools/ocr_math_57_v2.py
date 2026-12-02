"""对 57 张数学题图片做多预处理变体 OCR，选“字符数最多且异常最少”的结果。

变体：原图、1.5x、2x、灰度 2x、Otsu 二值化 2x。
逐张串行处理，单张处理完即删除临时图；不修改源图片。
输出：data/cache/ocr_math_57_v2/ocr_variants.json
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.materials import ocr, ocr_layout  # noqa: E402

SUSPICIOUS = {"\ufffd", "\u25a1", "\u25a0", "\u25af"}


def otsu_threshold(gray: Image.Image) -> int:
    arr = np.array(gray)
    hist = np.bincount(arr.ravel(), minlength=256)
    total = arr.size
    sum_all = float(np.dot(np.arange(256), hist))
    sum_b = 0.0
    weight_b = 0
    best = 0.0
    threshold = 127
    for value in range(256):
        weight_b += int(hist[value])
        if weight_b == 0:
            continue
        weight_f = total - weight_b
        if weight_f == 0:
            break
        sum_b += value * hist[value]
        mean_b = sum_b / weight_b
        mean_f = (sum_all - sum_b) / weight_f
        between = weight_b * weight_f * (mean_b - mean_f) ** 2
        if between > best:
            best = between
            threshold = value
    return threshold


def build_variants(image: Image.Image) -> list[tuple[str, Image.Image]]:
    gray = ImageOps.grayscale(image)
    arr = np.array(gray)
    threshold = otsu_threshold(gray)
    binary = Image.fromarray(((arr > threshold) * 255).astype(np.uint8))
    return [
        ("orig", image),
        ("x15", image.resize((int(image.width * 1.5), int(image.height * 1.5)),
                             Image.LANCZOS)),
        ("x20", image.resize((image.width * 2, image.height * 2), Image.LANCZOS)),
        ("gray20", gray.resize((gray.width * 2, gray.height * 2),
                               Image.LANCZOS).convert("RGB")),
        ("otsu20", binary.resize((binary.width * 2, binary.height * 2),
                                 Image.LANCZOS).convert("RGB")),
    ]


def run_variant(image: Image.Image, name: str, temp_path: Path) -> dict:
    image.save(temp_path)
    started = time.perf_counter()
    items = ocr.extract_items(temp_path)
    width, height = ocr.image_size(temp_path)
    layout = ocr_layout.build_layout(items, width, height)
    elapsed_ms = int((time.perf_counter() - started) * 1000)

    blocks = [{"type": block["type"], "text": block["text"]}
              for block in layout.get("blocks", [])]
    text = "\n".join(block["text"] for block in blocks)
    visible = [char for char in text if not char.isspace()]
    lines = [line for line in text.splitlines() if line.strip()]
    scores = [float(item.get("score", 0.0)) for item in items]
    suspicious = sum(1 for char in visible if char in SUSPICIOUS)
    low_score = sum(1 for score in scores if score < 0.6)
    # “异常”定义：低置信条目、乱码替换符/方框，以及完全空结果；只用于变体择优。
    anomalies = low_score + 2 * suspicious + (5 if not items else 0)
    return {
        "name": name,
        "width": width,
        "height": height,
        "items": len(items),
        "char_count": len(visible),
        "line_count": len(lines),
        "mean_score": round(sum(scores) / len(scores), 4) if scores else 0.0,
        "min_score": round(min(scores), 4) if scores else 0.0,
        "low_score": low_score,
        "suspicious": suspicious,
        "anomalies": anomalies,
        "elapsed_ms": elapsed_ms,
        "text": text,
        "blocks": blocks,
    }


def choose(variants: list[dict]) -> int:
    max_chars = max(v["char_count"] for v in variants)
    floor = max_chars * 0.95
    pool = [v for v in variants if v["char_count"] >= floor]
    # 先看异常多少，再看字符数，最后看平均置信度。
    pool.sort(key=lambda v: (v["anomalies"], -v["char_count"], -v["mean_score"]))
    best = pool[0]
    return variants.index(best)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--images", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    source = Path(args.images)
    files = sorted((p for p in source.iterdir()
                    if p.is_file() and ocr.is_image(p.name)), key=lambda p: p.name)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    temp_dir = out_path.parent / "tmp"
    temp_dir.mkdir(parents=True, exist_ok=True)

    pages: list[dict] = []
    batch_started = time.perf_counter()
    for index, path in enumerate(files, 1):
        page_started = time.perf_counter()
        error = None
        variants: list[dict] = []
        try:
            with Image.open(path) as opened:
                image = opened.convert("RGB")
            for name, variant_image in build_variants(image):
                variants.append(run_variant(variant_image, name,
                                            temp_dir / f"variant_{index}.png"))
            best_index = choose(variants)
            best = variants[best_index]
            (temp_dir / f"variant_{index}.png").unlink(missing_ok=True)
        except Exception as exc:  # noqa: BLE001 - 单图失败不能中断整批
            error = f"{type(exc).__name__}: {exc}"
            best_index = -1
            best = {"name": "", "text": "", "char_count": 0, "blocks": []}

        page = {
            "index": index,
            "file": path.name,
            "bytes": path.stat().st_size,
            "error": error,
            "total_ms": int((time.perf_counter() - page_started) * 1000),
            "best": best["name"],
            "best_chars": best["char_count"],
            "best_text": best["text"],
            "best_blocks": best["blocks"],
            "variants": [{key: value for key, value in variant.items()
                          if key not in {"text", "blocks"}}
                         for variant in variants],
            "variant_texts": {variant["name"]: variant["text"] for variant in variants},
        }
        pages.append(page)
        summary = " ".join(f"{v['name']}:{v['char_count']}" for v in variants)
        stats = " ".join(f"{v['name']}:{v['elapsed_ms']}ms" for v in variants)
        print(f"[{index:02d}/{len(files)}] {path.name[:24]} best={page['best']} "
              f"chars={page['best_chars']} total={page['total_ms']}ms | {summary} | {stats}"
              + (f" ERROR={error}" if error else ""), flush=True)

    document = {
        "source": str(source),
        "model": "rapidocr_onnxruntime (local, no AI calibration)",
        "variants": ["orig", "x15", "x20", "gray20", "otsu20"],
        "selection": "字符数 >= 最大值95% 的变体中，取异常最少；再按字符数、平均置信度排序",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "elapsed_ms": int((time.perf_counter() - batch_started) * 1000),
        "pages": pages,
    }
    out_path.write_text(json.dumps(document, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"written {out_path} pages={len(pages)} "
          f"chars={sum(page['best_chars'] for page in pages)} "
          f"elapsed={(time.perf_counter() - batch_started):.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
