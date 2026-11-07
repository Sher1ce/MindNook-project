# T21 —— 识图结果结构化展示（Codex 执行）

前置：只改 `frontend/src/`，不改后端逻辑，**禁止 git commit**。

## 背景
后端 `POST /api/ocr/preview` 即将扩展返回结构（本任务按新契约编码，允许后端暂未就绪，用类型兜底）：

```json
{"text": "纯文本（保留代码缩进）",
 "line_count": 53, "elapsed_ms": 3200, "width": 2254, "height": 1206,
 "calibrated": true,
 "blocks": [
   {"type": "text", "text": "程序\n题目：…"},
   {"type": "code", "text": "#include<iostream>\nint main(){\n    cout<<…;\n}"}
 ]}
```
`blocks` 可能出现但为空；`calibrated` 缺省视为 false。旧后端只返回 `text/line_count/elapsed_ms/width/height` 时页面要正常工作。

## 改造 `pages/OcrPage.tsx`

1. **类型**：`api/types.ts` 的 `OcrPreview` 增加 `calibrated?: boolean; blocks?: { type: "text" | "code"; text: string }[]`。
2. **识别结果区**（「② 识别」卡片内）改为两部分：
   - **可编辑文本框**（保留现有 textarea，用于修正后再保存）
   - **结构化预览**（新增，可折叠默认展开）：按 `blocks` 渲染——
     - `text` 块：普通段落 `whitespace-pre-wrap`
     - `code` 块：`<pre className="overflow-x-auto rounded-lg bg-slate-900 p-4 text-xs font-mono text-slate-100">`，右上角「复制」按钮（lucide `Copy`，复制该块文本，Toast 提示）
   - 顶部状态徽章：`calibrated ? 「已 AI 校准」: 「未校准」`；行数、耗时、尺寸用 `.num`。
3. **保存动作改为两个**：
   - 「保存原图并入库」（现有行为：`uploadDocument(file, {subjectId, tags})`，后端重新识别）
   - 「保存当前文本」（新）：用 textarea 里的内容调 `POST /api/documents/text`，`title` 默认文件名（去掉扩展名），带上选择的学科与标签；成功后 Toast + 「去资料库查看」。
   两个按钮都要 loading/禁用态；文本为空时禁用「保存当前文本」。
4. **提示文案**：代码截图建议用结构化结果核对缩进；手写体识别率有限。
5. 保持现有 Ctrl+V 粘贴、拖拽、10MB 限制、重新选择等行为。

## 验收
```bat
cd D:\Projects\study-agent\frontend
npx tsc --noEmit
npm run build
```
全绿、`dist/index.html` 更新。汇报：改动点、构建结果、遗留问题。
