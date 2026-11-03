# T03 —— 前端一致性修复（Codex 执行）

只改 `frontend/src/`（可追加 `docs/DEVNOTES_FRONTEND.md`）。不要动后端、不要改 API 契约、不要 git commit。

## 问题

`components/DocumentSelect.tsx` 目前用原生 `<select multiple>`，必须按 Ctrl 多选，交互差、观感差（自测页和对话页都在用它）。另外有几处视觉细节不统一。

## 要做的 4 件事

### 1. 重写 DocumentSelect（最重要）
保持 props 不变：`{ documents, value, onChange, disabled? }`，让现有调用方零改动。
新交互：
- 一个触发器按钮：显示 `全部资料（N 份）` 或 `已选 K 份`，右侧 chevron；点击展开下拉面板（绝对定位、白底、圆角、阴影、最大高 320px 可滚动、点击外部关闭、Esc 关闭）。
- 面板顶部一个搜索框（按标题过滤）+ `全选 / 清空` 两个文字按钮。
- 列表项：复选框 + 标题 + 来源类型小徽章；选中项整行浅靛蓝背景。
- 底部提示："不选 = 全库检索"。
- 无障碍：`role="combobox"`、`aria-expanded`、键盘 Tab 可聚焦、Enter 切换选中。

### 2. 自测页 QuizPage
- 确认"资料范围"使用的是 DocumentSelect（不是原生 select）。
- 题量/难度两个原生 select 保留，但统一高度（`h-9`）、圆角（`rounded-lg`）、边框色，和按钮对齐。
- 答题区的选项按钮：选中态用 `indigo-600` 边框 + `indigo-50` 背景 + 左侧实心圆点；hover 有过渡。

### 3. 资料库 LibraryPage
- 卡片网格按 `created_at` 倒序（新的在前）。
- 卡片底部按钮改为紧凑图标+文字，删除按钮 hover 才变红，避免整排红色图标。
- 上传区拖拽经过时边框变 `indigo-400`、背景 `indigo-50`。
- 标题过长单行省略（`truncate` + `title` 属性）。

### 4. 全局细节
- `index.css` 里给 `body` 加 `antialiased`；滚动条细样式（webkit 6px，`slate-300`）。
- 侧边栏当前项：左侧 2px 靛蓝竖条 + 背景 `indigo-50` + 文字 `indigo-700`。
- 所有页面标题统一 `<h1 class="text-2xl font-semibold tracking-tight">` + 副标题 `text-sm text-slate-500`。
- 按钮统一 `focus-visible:ring-2 ring-indigo-500 ring-offset-2`。

## 验收（必须自己跑）

```bat
cd D:\Projects\study-agent\frontend
npx tsc --noEmit
npm run build
```
两者通过、`dist/index.html` 更新即可。把改动点写进 `docs/DEVNOTES_FRONTEND.md`（追加）。
