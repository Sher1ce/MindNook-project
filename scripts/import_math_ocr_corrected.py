"""把纠错版合并稿导入 AI-learner，轮询到 ready，并记录 chunk 数。"""
from __future__ import annotations

import json
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8000"
MERGED = ROOT / "data" / "材料库" / "高等数学" / "习题图片_纠错版_合并.md"
RESULT = ROOT / "data" / "cache" / "ocr_math_57_v2" / "import_corrected.json"
TITLE = "高等数学 一单元习题（图片转写·纠错版）"
TAGS = ["习题", "图片转写", "一单元", "纠错版"]


def main() -> int:
    client = httpx.Client(timeout=180.0)
    subjects = client.get(f"{BASE}/api/subjects").raise_for_status().json()
    subject = next((item for item in subjects if item.get("name") == "高等数学"), None)
    if subject is None:
        raise SystemExit("未找到「高等数学」学科")
    subject_id = subject["id"]
    print("subject_id:", subject_id)

    existing = client.get(f"{BASE}/api/documents",
                          params={"q": TITLE, "limit": 100}).raise_for_status().json()
    duplicate = [item for item in existing if item.get("title") == TITLE]
    if duplicate:
        print("同名文档已存在，未重复创建：", duplicate[0]["id"], duplicate[0]["status"])
        RESULT.write_text(json.dumps({"duplicate": duplicate[0]}, ensure_ascii=False, indent=2),
                          encoding="utf-8")
        return 0

    text = MERGED.read_text(encoding="utf-8")
    payload = {"title": TITLE, "text": text, "subject_id": subject_id, "tags": TAGS}
    created = client.post(f"{BASE}/api/documents/text", json=payload).raise_for_status().json()
    document_id = created["id"]
    print("created:", document_id, "status:", created.get("status"),
          "chunks:", created.get("chunk_count"), "chars:", created.get("char_count"))

    deadline = time.time() + 180
    detail = created
    while time.time() < deadline:
        detail = client.get(f"{BASE}/api/documents/{document_id}").raise_for_status().json()
        print("poll:", detail.get("status"), "chunks:", detail.get("chunk_count"),
              "chars:", detail.get("char_count"))
        if detail.get("status") in {"ready", "failed"}:
            break
        time.sleep(2.0)

    result = {
        "document_id": detail["id"],
        "title": detail["title"],
        "subject_id": detail.get("subject_id"),
        "tags": detail.get("tags"),
        "status": detail.get("status"),
        "chunk_count": detail.get("chunk_count"),
        "char_count": detail.get("char_count"),
        "error": detail.get("error"),
        "source_file": str(MERGED),
        "markdown_chars": len(text),
    }
    RESULT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "ready" else 1


if __name__ == "__main__":
    raise SystemExit(main())
