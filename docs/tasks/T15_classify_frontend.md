# T15 —— 前端自动归类交互（Beta 1.4，Codex 执行）

前置：读 `docs/API.md` 第 12 节。**只改 `frontend/src/`**，不改后端，**禁止 git commit**。
在 T14（英语学习）之后执行；注意 `App.tsx`/`Sidebar.tsx`/`api/client.ts` 可能已被 T14 修改，基于最新代码增量修改。

## 1. API 层

`api/types.ts`：`Chapter`、`Classification`、`ClassificationCandidates`；`Document` 加 `chapter_id?`/`chapter_name?`；`Question` 加 `chapter_id?`/`chapter_name?`。
`api/client.ts`：`listChapters(subjectId?)`、`createChapter(payload)`、`updateChapter(id,payload)`、`deleteChapter(id)`、`classifyText(payload)`、`updateQuestion(id,payload)`。

## 2. 通用组件

`components/ClassifyConfirm.tsx`：
- 输入：`candidates`、`initial`（可选建议）、`onConfirm({subject_id, chapter_id, knowledge_point_ids})`、`onCancel`
- UI：弹窗「你想分类到哪？」
  - 第一行：学科下拉（含「新建学科」→ 内联输入名称后创建）
  - 第二行：章节下拉（随学科联动，含「新建章节」）
  - 第三行：知识点多选（标签形式，可搜索；空则提示"暂无可选知识点"）
  - 底部：显示 AI 建议（如"AI 猜测：高等数学 · 第一章"）与「采用建议」按钮
  - 确认/取消

`components/ClassifyResult.tsx`（轻量提示条）：
- 高置信自动归类后显示：`已归到 高等数学 · 第一章 函数与极限` + 「修改」按钮（打开 ClassifyConfirm）。

## 3. 接入点

### 3.1 识图页（`/english` 之外的 `/ocr`）
- 保存到资料库后，如果响应带 `classification`：
  - `auto && !needs_confirmation` → 显示 ClassifyResult（含修改）
  - `needs_confirmation` → 打开 ClassifyConfirm，确认后 `PATCH /documents/{id}` 更新学科/章节

### 3.2 录错题弹窗
- 提交后若 `needs_confirmation` → 打开 ClassifyConfirm，确认后 `PATCH /questions/{id}` 写入章节，并 Toast「已归类到 …」
- 若自动归类 → ClassifyResult 提示 + 修改入口

### 3.3 资料库
- 上传/粘贴/网页入库后，若 `auto_classify` 有结果 → 顶部提示条「已自动归到 …」+ 修改
- 学科横幅下增加**章节筛选 chips**（`全部章节` + 该学科章节），点击过滤文档列表；末尾「＋新建章节」
- 文档卡片显示章节徽章（有值时）
- 资料详情 Modal 显示章节，可「修改章节」下拉

### 3.4 知识点页
- 卡片显示所属章节（有值时）；筛选器增加「章节」下拉（按当前学科联动）

## 4. 验收

```bat
cd D:\Projects\study-agent\frontend
npx tsc --noEmit
npm run build
```
全绿、`dist/index.html` 更新。追记 `docs/DEVNOTES_FRONTEND.md`。汇报：新增组件、接入点、构建结果、遗留问题。
