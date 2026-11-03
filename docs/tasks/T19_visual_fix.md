# T19 —— 视觉精修收尾（Beta 1.6 第二轮，Codex 执行）

前置：只改 `frontend/src/`，**禁止 git commit**。设计 token 已就位，不要新增视觉体系。

## 一、设计检测器报出的 11 条问题（必须清零或说明）

1. **10 处「标题/元信息使用靛蓝色」**（`text-indigo-600` / `text-indigo-700` 出现在标题、章节名、优先级数字等非交互元素上）。
   规则：**靛蓝色只用于可交互元素**（按钮、链接、激活态、焦点环）。标题与数据强调用 `text-slate-900` + 字重/字号。
   请逐处检查这些文件里的 `text-indigo-*`：
   - `components/KnowledgeDetails.tsx:40`
   - `components/WritingTab.tsx`（提示文字）
   - `pages/CramPage.tsx`（优先级数字）
   - `pages/KnowledgePage.tsx`（章节名元信息）
   - `pages/QuizPage.tsx`、`pages/ReviewPage.tsx`（标题）
   - 其余 `grep -rn "text-indigo-6\|text-indigo-7" frontend/src --include=*.tsx` 命中的非交互元素
   具体改法：标题/元信息 → `text-slate-900` 或 `text-slate-500`；数据强调 → `text-slate-900 font-semibold`（保留 `num`）。
   链接（`<a>` / `<Link>`）与激活态保持靛蓝色不动。
2. **`index.css:126` 的 `border-l-4`**（`.markdown blockquote`）：改为 `border-l-2 border-slate-300`，保持引用语义。

## 二、学科卡片标题配色（截图发现的问题）

`SubjectsPage.tsx` 当前把学科主题色直接用作**卡片标题文字颜色**（5 张卡 5 种颜色，视觉很吵）。
改成：
- 标题一律 `text-slate-900 font-semibold`；
- 学科颜色只保留为标题左侧一个 `h-2.5 w-2.5 rounded-full` 小圆点（用 `style={{ backgroundColor: subject.color }}`）；
- 图标（emoji）与其余布局不变。

## 三、顺手一致性检查（只改视觉，不改逻辑）

- 所有卡片内的「次要信息」文字统一 `text-slate-500`，不再出现 `text-slate-400` 承载信息；
- 所有数字（分数/条数/优先级/词数/时长）必须有 `num` 类；
- 检查是否还有 `rounded-xl border ... shadow-*` 同时出现的块（有则去掉 border 或去掉 shadow）。

## 四、验收

```bat
cd D:\Projects\study-agent\frontend
npx tsc --noEmit
npm run build
```
全绿、`dist/index.html` 更新。汇报：修复的检测器条目数、剩余未处理项及原因、构建结果。
