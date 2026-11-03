# T07 —— 前端「识图」页面（Codex 执行）

前置：读 `docs/API.md` 第 8 节。**只改 `frontend/src/`**，不要动后端，不要 git commit。

## 1. API 层
- `api/types.ts`：`Document` 增加 `raw_available?: boolean`；新增 `OcrPreview { text, line_count, elapsed_ms, width, height }`。
- `api/client.ts`：
  - `ocrPreview(file: File): Promise<OcrPreview>` → `POST /api/ocr/preview`（FormData）
  - `uploadDocument` 已存在则复用（图片走同一个接口）
  - `documentRawUrl(id: string)` → `/api/documents/${id}/raw`

## 2. 侧边栏
在「自测」与「错题本」之间加入「识图」入口（`ScanText` 或 `ImageUp` 图标，路由 `/ocr`）。

## 3. 新页面 `pages/OcrPage.tsx`

三段式布局（卡片）：

**① 选图**
- 大上传区：点击选择文件、拖拽图片、并支持**全局 Ctrl+V 粘贴剪贴板截图**（`window.addEventListener("paste")` 读 `clipboardData.files`）；
- 接受 `image/png,image/jpeg,image/webp,image/bmp`；选中后显示缩略图（`URL.createObjectURL`）、文件名、大小；可「重新选择」。

**② 识别**
- 选图后自动调用 `ocrPreview`，显示加载态（「本地识别中…」）；
- 完成后展示：耗时、行数、像素尺寸；一个**可编辑的 textarea**（识别文本，支持手动修正错字）；
- 识别为空时提示「没有识别到文字，试试更清晰的截图或手动输入」。

**③ 使用**
- 「保存到资料库」：学科下拉（来自 `/subjects`，含「未分类」）+ 可选标签 → 调 `uploadDocument(file, {subjectId})` → 成功后 Toast「已保存到资料库」并提供「去资料库查看」链接；
- 「直接用这张图提问」：输入问题 + 学科（可选）→ 先 `uploadDocument` 保存图片，再 `createChatSession({title: 文件名, document_ids:[新id]})` + `sendMessage`，在页面下方展示回答（复用 `MarkdownAnswer` 与 `CitationList`）；
- 两个操作都要 loading 与禁用态，失败给 Toast（展示后端 detail）。

## 4. 资料库页
- 上传区接受图片格式（提示文案更新为「PDF / Word / Markdown / 图片 等」）；
- 文档卡片类型徽章：`source_type === "image"` 显示「图片」；
- 查看详情时，若 `raw_available` 为真且是图片，在预览上方展示原图（`<img src={documentRawUrl(id)}>`，`max-h-96 rounded`）。

## 5. 验收
```bat
cd D:\Projects\study-agent\frontend
npx tsc --noEmit
npm run build
```
全绿且 `dist/index.html` 更新。追加记录到 `docs/DEVNOTES_FRONTEND.md`。汇报：新增页面/组件、构建结果、遗留问题。
