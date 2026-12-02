"""Measure real OCR + calibration stages on clean and suspicious images.

The clean control is a generated, plain English text image. The suspicious
group uses --image without altering its OCR output. Both use real configured
calibration, no mocks; stage timings avoid unrelated OCR run-to-run variance.
"""

import argparse
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from PIL import Image, ImageDraw, ImageFont

from app.config import get_settings
from app.services.materials import ocr, ocr_calibrate, ocr_layout


def measure(image, settings):
    started = perf_counter()
    layout = ocr_layout.build_layout(ocr.extract_items(image), *ocr.image_size(image))
    recognized = perf_counter()
    result = ocr_calibrate.calibrate(layout["blocks"], settings)
    finished = perf_counter()
    return {
        "ocr_ms": round((recognized - started) * 1000, 3),
        "calibration_wall_ms": round((finished - recognized) * 1000, 3),
        "total_ms": round((finished - started) * 1000, 3),
        "line_count": len(layout["lines"]),
        "suspicious": any(ocr_calibrate.needs_calibration(b["text"])
                          for b in layout["blocks"] if b["type"] == "text"),
        "calibrated": result["calibrated"], "skip_reason": result["skip_reason"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path, default=Path("D:/tmp/ocr_perf_result.json"))
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    clean = args.output.parent / "ocr_clean_perf.png"
    font_path = Path("C:/Windows/Fonts/arial.ttf")
    font = ImageFont.truetype(str(font_path), 36) if font_path.exists() else ImageFont.load_default(size=36)
    image = Image.new("RGB", (1100, 320), "white")
    draw = ImageDraw.Draw(image)
    for index, text in enumerate(("A clean OCR sample.", "Software engineering overview.",
                                  "No suspicious spacing.", "doubled=12.3")):
        draw.text((40, 30 + index * 65), text, fill="black", font=font)
    image.save(clean)
    settings = get_settings()
    groups = {}
    for name, path in (("clean", clean), ("suspicious", args.image)):
        # Warm the engine and recognition kernels, without an LLM request.
        ocr.extract_items(path)
        samples = [measure(path, settings) for _ in range(args.repeats)]
        groups[name] = {
            "image": str(path.resolve()), "samples": samples,
            **{f"median_{key}": median(s[key] for s in samples)
               for key in ("ocr_ms", "calibration_wall_ms", "total_ms")},
        }
        print(f"{name}: " + json.dumps(groups[name], ensure_ascii=False), flush=True)
    args.output.write_text(json.dumps(groups, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"JSON: {args.output}")


if __name__ == "__main__":
    main()
