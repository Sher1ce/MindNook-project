"""批量导入资料到 AI-learner（幂等、支持扫描 PDF 自动 OCR）。

用法：
    # 预演（只报告，不写库）
    .venv/Scripts/python.exe scripts/tools/bulk_import.py "D:/资料/蓝山" --subject "蓝山 · Python 后端与 Agent" --dry-run

    # 正式导入
    .venv/Scripts/python.exe scripts/tools/bulk_import.py "D:/资料/蓝山" --subject "蓝山 · Python 后端与 Agent" --tags 蓝山,课程

支持格式：md/txt/docx/pdf/常见代码文件（py go cpp h java sql sh js ts）
- md/txt/代码：读文本入库
- docx/pdf：先试文本层；PDF 文本层为空（扫描件）自动逐页 OCR 后以「（OCR）」文本入库
- 幂等：data/import_manifest.json 记录 sha256，重复文件跳过；同名文档跳过
"""
from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import sys
import tempfile
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
BASE = "http://127.0.0.1:8000/api"
MANIFEST = ROOT / "data" / "import_manifest.json"
TEXT_EXT = {".md", ".txt", ".markdown"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
CODE_EXT = {".py", ".go", ".cpp", ".cc", ".h", ".hpp", ".java", ".sql", ".sh", ".js", ".ts", ".tsx", ".jsx", ".rs"}
LANG = {".py": "python", ".go": "go", ".cpp": "cpp", ".cc": "cpp", ".h": "cpp", ".hpp": "cpp",
        ".java": "java", ".sql": "sql", ".sh": "bash", ".js": "javascript", ".ts": "typescript",
        ".tsx": "tsx", ".jsx": "jsx", ".rs": "rust"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}


def save_manifest(data: dict) -> None:
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def pdf_text(path: Path) -> str:
    import pdfplumber
    with pdfplumber.open(path) as pdf:
        return "\n".join((page.extract_text() or "") for page in pdf.pages[:5])


def ocr_pdf(path: Path, resolution: int = 180) -> str:
    import pdfplumber
    sys.path.insert(0, str(ROOT / "backend"))
    from app.services.materials import ocr
    parts: list[str] = []
    with pdfplumber.open(path) as pdf:
        for index, page in enumerate(pdf.pages, 1):
            image = page.to_image(resolution=resolution).original
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                tmp_path = tmp.name
            image.save(tmp_path, format="PNG")
            try:
                items = ocr.extract_items(tmp_path)
            finally:
                Path(tmp_path).unlink(missing_ok=True)
            items.sort(key=lambda it: (min(p[1] for p in it["box"]), min(p[0] for p in it["box"])))
            text = "\n".join(it["text"] for it in items if it.get("text"))
            parts.append(f"\n## 第 {index} 页\n\n{text}\n")
            print(f"    OCR {index}/{len(pdf.pages)} {len(text)} 字", flush=True)
    return "".join(parts)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--subject", required=True)
    ap.add_argument("--tags", default="")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--max-mb", type=int, default=60, help="超过该大小的 PDF 跳过（默认 60MB）")
    ap.add_argument("--no-ocr", action="store_true")
    ap.add_argument("--force-large", action="store_true", help="超过 max-mb 也强制 OCR")
    args = ap.parse_args()

    root = Path(args.path)
    files = [root] if root.is_file() else sorted(
        p for p in root.rglob("*") if p.is_file() and not any(part.startswith(".") for part in p.parts))
    tags = [t for t in args.tags.split(",") if t]

    c = httpx.Client(timeout=1800)
    subjects = c.get(f"{BASE}/subjects").json()
    subject = next((s for s in subjects if s["name"] == args.subject), None)
    if subject is None:
        if args.dry_run:
            print(f"[dry] 将创建学科: {args.subject}")
            subject = {"id": "dry", "name": args.subject}
        else:
            subject = c.post(f"{BASE}/subjects", json={"name": args.subject}).json()
            print("创建学科:", args.subject)
    sid = subject["id"]

    existing_titles = {d["title"] for d in c.get(f"{BASE}/documents").json()}
    manifest = load_manifest()
    report = {"imported": [], "skipped": [], "failed": []}

    for path in files:
        suffix = path.suffix.lower()
        if suffix not in TEXT_EXT | CODE_EXT | IMAGE_EXT | {".pdf", ".docx"}:
            report["skipped"].append((path.name, "不支持的类型"))
            continue
        digest = sha256(path)
        if digest in manifest:
            report["skipped"].append((path.name, "已导入（sha256）"))
            continue
        title = path.stem
        if suffix == ".pdf" and path.stat().st_size > args.max_mb * 1024 * 1024 and not args.force_large:
            report["skipped"].append((path.name, f"超过 {args.max_mb}MB，建议拆分或转文本"))
            continue
        if title in existing_titles:
            report["skipped"].append((path.name, "同名文档已存在"))
            continue

        try:
            if suffix in TEXT_EXT:
                text = path.read_text(encoding="utf-8", errors="ignore")
                payload = {"title": title, "text": text, "subject_id": sid, "tags": tags}
            elif suffix in CODE_EXT:
                code = path.read_text(encoding="utf-8", errors="ignore")
                text = f"# {path.name}\n\n```{LANG.get(suffix, 'text')}\n{code}\n```\n"
                payload = {"title": title, "text": text, "subject_id": sid, "tags": tags + [suffix.lstrip(".")]}
            elif suffix in IMAGE_EXT:
                if args.dry_run:
                    report["imported"].append((path.name, "dry-image")); continue
                r = c.post(f"{BASE}/documents/upload",
                           files={"file": (path.name, path.read_bytes(),
                                           mimetypes.guess_type(path.name)[0] or "image/png")},
                           data={"subject_id": sid, "tags": ",".join(tags)})
                if r.status_code != 200:
                    raise RuntimeError(r.text[:200])
                report["imported"].append((path.name, f"image/{r.json().get('status')}"))
                manifest[digest] = {"title": title, "doc_id": r.json().get("id")}
                continue
            elif suffix == ".docx":
                content = path.read_bytes()
                if args.dry_run:
                    report["imported"].append((path.name, "dry-docx")); continue
                r = c.post(f"{BASE}/documents/upload",
                           files={"file": (path.name, content, mimetypes.guess_type(path.name)[0] or "application/octet-stream")},
                           data={"subject_id": sid, "tags": ",".join(tags)})
                if r.status_code != 200:
                    raise RuntimeError(r.text[:200])
                report["imported"].append((path.name, f"docx/{r.json().get('status')}"))
                manifest[digest] = {"title": title, "doc_id": r.json().get("id")}
                continue
            else:  # pdf
                probe = pdf_text(path)
                if len(probe.strip()) > 200:
                    content = path.read_bytes()
                    if args.dry_run:
                        report["imported"].append((path.name, "dry-pdf-text")); continue
                    r = c.post(f"{BASE}/documents/upload",
                               files={"file": (path.name, content, "application/pdf")},
                               data={"subject_id": sid, "tags": ",".join(tags)})
                    if r.status_code != 200:
                        raise RuntimeError(r.text[:200])
                    report["imported"].append((path.name, f"pdf/{r.json().get('status')}"))
                    manifest[digest] = {"title": title, "doc_id": r.json().get("id")}
                    continue
                if args.no_ocr:
                    report["skipped"].append((path.name, "扫描件且禁用 OCR")); continue
                print(f"  扫描件 OCR: {path.name}", flush=True)
                text = ocr_pdf(path)
                payload = {"title": f"{title}（OCR）", "text": text, "subject_id": sid, "tags": tags + ["OCR"]}

            if args.dry_run:
                report["imported"].append((path.name, "dry-text"))
                continue
            r = c.post(f"{BASE}/documents/text", json=payload)
            if r.status_code != 200:
                raise RuntimeError(r.text[:200])
            report["imported"].append((path.name, f"text/{r.json().get('status')} chunks={r.json().get('chunk_count')}"))
            manifest[digest] = {"title": payload["title"], "doc_id": r.json().get("id")}
        except Exception as exc:  # noqa: BLE001
            report["failed"].append((path.name, str(exc)[:160]))

    save_manifest(manifest)
    print("\n== 导入报告 ==")
    for key, items in report.items():
        print(f"{key}: {len(items)}")
        for name, note in items[:20]:
            print(f"  - {name}: {note}")
    return 0 if not report["failed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
