# T09 —— 前端知识点 / 考试救急 / 录错题（Codex 执行）

前置：读 `docs/API.md` 第 9 节。**只改 `frontend/src/`**，不改后端，**禁止 git commit**。

## 1. API 层

- `api/types.ts`：新增 `KnowledgePoint`、`KpDetail`、`CramItem`、`CramToday`、`MistakeResult`、`DocumentSummary`；`Document` 加 `summary_status`；`Question`/`ReviewItem` 加 `kp_analysis?`、`knowledge_points?: {id,name}[]`。
- `api/client.ts`：`listKnowledgePoints(params)`、`getKnowledgePoint(id)`、`createKp`、`updateKp`、`deleteKp`、`summarizeDocument(id)`、`getDocumentSummary(id)`、`createMistake(payload)`、`getCramToday(limit?)`。

## 2. 侧边栏

- 「学科」之后插入「知识点」（`BookOpenCheck` 图标，路由 `/knowledge`）
- 「错题本」之后插入「考试救急」（`Siren` 图标，路由 `/cram`）

## 3. 知识点页 `/knowledge`

- 顶部：标题「知识点」+ 副标题「按掌握度排序，先补最薄弱的」；搜索框、学科筛选、排序切换（掌握度/重要度/最近）。
- 卡片网格（每行 2–3 个）：名称、一句话总结、重要度（★ 1–5）、掌握度进度条（<40 红、40–70 琥珀、>70 绿）、`错 N 次`、学科徽章。
- 点击卡片打开右侧抽屉（或 Modal）：
  - 完整解析（`MarkdownAnswer` 渲染 `detail`）
  - 来源资料列表（点击跳 `/library?subject=`）
  - 关联错题列表（题干 + 错次数）
  - 底部按钮「去复习」→ `/review`
- 空态：「还没有知识点，去资料详情页生成 AI 摘要吧」+ 跳资料库按钮。

## 4. 考试救急页 `/cram`

- 顶部：「考试救急」+ 说明「按 掌握度缺口 / 重要度 / 错题热度 排序」+ 右上「开启浏览器通知」按钮。
  - 点击后 `Notification.requestPermission()`；成功后 `localStorage` 记 `cram_notify=1`；每天首次进入页面时若有待复习项且 `localStorage` 今日未提醒过 → 发一条 `new Notification("AI-learner 考试救急", {body: "今天有 N 个知识点建议复习"})`。
- 列表：每条一张卡，左侧序号，中间知识点名 + 一句话总结 + 原因文案（`item.reason`），右侧优先级分数与掌握度环/条；点击跳知识点详情（可复用抽屉）。
- 顶部统计条：总知识点 / 薄弱(<60) / 危急(<40)。
- 空态：「暂时没有需要救急的知识点，很棒」。

## 5. 资料详情：AI 摘要与知识点

在资料预览 Modal（LibraryPage）里新增区块：
- `summary_status === "none"`：按钮「生成 AI 摘要与知识点」（loading 时「正在分析资料…」约 10–20 秒）。
- `ready`：显示摘要正文 + 知识点 chips（点击跳 `/knowledge`）。
- `failed`：红色提示 + 「重试」按钮。

## 6. 错题本：知识点解析 + 手动录题

- 每条错题卡：显示「答案解析」（现有 explanation）+ 新增**「知识点解析」**折叠区（`kp_analysis`）+ 知识点标签 chips。
- 页面右上「+ 录入错题」按钮 → Modal：
  - 题干（必填，textarea）
  - 我的答案 / 正确答案（选填）
  - 学科下拉（来自 `/subjects`，可空）
  - 可选「上传截图识别」：选图后调 `ocrPreview`，把识别文本填入题干（可编辑）
  - 提交 → `createMistake` → 展示 AI 返回的答案解析 + 知识点解析 + 归属知识点 → Toast「已加入错题本」
- 录完刷新列表。

## 7. 验收

```bat
cd D:\Projects\study-agent\frontend
npx tsc --noEmit
npm run build
```
全绿、`dist/index.html` 更新。追记 `docs/DEVNOTES_FRONTEND.md`。汇报：新增页面/组件、构建结果、遗留问题。
