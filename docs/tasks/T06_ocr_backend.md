# T06 —— 后端「识图」功能（Codex 执行）

前置：读 `docs/API.md` 第 8 节。**只改 `backend/` 与 `tests/`**，不要动前端，不要改已有接口行为，不要 git commit。
依赖已安装：`rapidocr_onnxruntime==1.4.4`（本地 OCR，无需联网）。

## 1. 新增 `app/services/ocr.py`

```python
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
MAX_IMAGE_BYTES = 10 * 1024 * 1024

def is_image(filename: str) -> bool: ...
def extract_lines(path: Path) -> list[str]: ...
def ocr_available() -> bool: ...
```
- `RapidOCR()` **懒加载单例**（首次调用约 2 秒），后续复用；异常时 `ocr_available()` 返回 False 且 `extract_lines` 抛 `OcrError`。
- `extract_lines`：`RapidOCR()(str(path))` 返回 `(result, elapse)`，result 每项为 `[box, text, score]`；过滤 `score < 0.5` 与空白行；按 box 的 top 坐标排序后返回文本列表。
- 所有异常统一包成 `OcrError("图片识别失败：...")`。

## 2. `services/parsing.py` 支持图片

`parse_file` 增加分支：`source_type == "image"` →
`lines = extract_lines(path)`；每行一个 `ParsedPage(text=line, locator=f"截图L{i+1}")`；
全部为空 → `ParseError("图片中未识别到文字")`。

## 3. 路由

### 3.1 `router_documents.py`
- `POST /documents/upload`：扩展名在 `IMAGE_EXTS` 时 `source_type="image"`；图片超过 10MB 返回 **413**（`{"detail":"图片超过 10MB，请压缩后再上传"}`）；解析走已有流程（内部会调用 OCR）。
- 新增 `GET /documents/{id}/raw`：返回 `FileResponse(file_path)`，`media_type` 按扩展名推断（png/jpeg/webp/bmp）；`file_path` 为空或文件不存在 → 404。
- Document 响应增加 `raw_available: bool`（有 `file_path` 且文件存在）。

### 3.2 新增 `router_ocr.py`
`POST /api/ocr/preview`，multipart `file`：
- 校验扩展名（非图片 400）、大小（>10MB 413）；
- 保存到临时文件（`tempfile`）后 OCR，用完删除；
- 返回 `{"text": "\n".join(lines), "line_count": len(lines), "elapsed_ms": int, "width": w, "height": h}`（宽高用 PIL 或 cv2 读取，取不到给 0）；
- `main.py` 注册路由。

## 4. 依赖
`requirements.txt` 追加 `rapidocr_onnxruntime==1.4.4`（opencv 等由它自带，不要另加）。

## 5. 测试（新增 `tests/test_ocr.py`，**不能让单测真的跑 OCR**）

- 用 `monkeypatch` 替换 `app.services.ocr.extract_lines` 返回固定三行；
- 造一张 1x1 PNG（`PIL` 或直接 base64 解码常量），测试：
  1. `/api/ocr/preview` 返回 text/line_count 且 `line_count==3`
  2. 非图片（.txt）→ 400
  3. 图片上传入库 → `source_type=="image"`、`status=="ready"`、`raw_available is True`
  4. `GET /documents/{id}/raw` 返回 200 且 content-type 为 image/png
  5. 文本类文档 `/raw` → 404
  6. 识别为空时上传 → status 为 failed 且 error 提示

## 6. 验收
```bat
cd D:\Projects\study-agent\backend
..\.venv\Scripts\python -m pytest -q
```
要求原有 80 项 + 新增全绿。追加记录到 `docs/DEVNOTES.md`。汇报：接口、OCR 实现方式、测试结果。
