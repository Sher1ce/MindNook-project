"""从 ECDICT（MIT）构建 CET-4 / CET-6 离线词库。

用法：
    python scripts/tools/build_wordlist.py
产物：
    backend/data/cet_words.json      (~6000 词，含音标/词性/中英释义/词表标签)
    backend/data/WORDLIST_LICENSE.txt
下载源优先 raw.githubusercontent，失败自动切 jsdelivr 镜像。
"""
from __future__ import annotations

import csv
import io
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_JSON = ROOT / "backend" / "data" / "cet_words.json"
OUT_LICENSE = ROOT / "backend" / "data" / "WORDLIST_LICENSE.txt"
CACHE_CSV = ROOT / "data" / "cache" / "ecdict.csv"

SOURCES = [
    "https://raw.githubusercontent.com/skywind3000/ECDICT/master/ecdict.csv",
    "https://cdn.jsdelivr.net/gh/skywind3000/ECDICT@master/ecdict.csv",
]
WANTED_TAGS = {"cet4", "cet6"}


def fetch_csv() -> bytes:
    if CACHE_CSV.exists() and CACHE_CSV.stat().st_size > 50 * 1048576:
        print(f"使用本地缓存: {CACHE_CSV} ({CACHE_CSV.stat().st_size / 1048576:.1f} MB)", flush=True)
        return CACHE_CSV.read_bytes()
    last = None
    for url in SOURCES:
        try:
            print(f"下载词库: {url}", flush=True)
            with urllib.request.urlopen(url, timeout=600) as resp:
                data = resp.read()
            print(f"下载完成: {len(data) / 1048576:.1f} MB", flush=True)
            CACHE_CSV.parent.mkdir(parents=True, exist_ok=True)
            CACHE_CSV.write_bytes(data)
            return data
        except Exception as exc:  # noqa: BLE001
            last = exc
            print(f"  失败: {exc}", flush=True)
    raise SystemExit(f"词库下载失败: {last}")


def split_lines(text: str) -> list[str]:
    return [line.strip() for line in (text or "").replace("\\n", "\n").split("\n") if line.strip()]


def main() -> None:
    raw = fetch_csv()
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8", errors="replace")))
    items: dict[str, dict] = {}
    total = 0
    for row in reader:
        total += 1
        tags = (row.get("tag") or "").lower().split()
        levels = [tag for tag in ("cet4", "cet6") if tag in tags]
        if not levels:
            continue
        word = (row.get("word") or "").strip()
        if not word or not word.isascii():
            continue
        translation = split_lines(row.get("translation", ""))
        if not translation:
            continue
        try:
            frq = int((row.get("frq") or "0").strip() or 0)
        except ValueError:
            frq = 0
        entry = {
            "word": word,
            "frq": frq,
            "phonetic": (row.get("phonetic") or "").strip(),
            "pos": (row.get("pos") or "").strip(),
            "translation": translation[:6],
            "definition": split_lines(row.get("definition", ""))[:3],
            "levels": levels,
        }
        if word in items:
            items[word]["levels"] = sorted(set(items[word]["levels"]) | set(levels))
            if len(translation) > len(items[word]["translation"]):
                items[word]["translation"] = entry["translation"]
        else:
            items[word] = entry
    words = sorted(items.values(), key=lambda x: x["word"].lower())
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(words, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    OUT_LICENSE.write_text(
        "本目录 cet_words.json 由 ECDICT (https://github.com/skywind3000/ECDICT) 生成。\n"
        "ECDICT 以 MIT License 发布，Copyright (c) 2025 Linwei。\n"
        "仅打包 tag 含 cet4 / cet6 的词条子集。\n",
        encoding="utf-8",
    )
    size_mb = OUT_JSON.stat().st_size / 1048576
    cet4 = sum(1 for w in words if "cet4" in w["levels"])
    cet6 = sum(1 for w in words if "cet6" in w["levels"])
    print(f"扫描词条 {total}，导出 {len(words)} 词（cet4={cet4} / cet6={cet6}），文件 {size_mb:.2f} MB", flush=True)


if __name__ == "__main__":
    main()
