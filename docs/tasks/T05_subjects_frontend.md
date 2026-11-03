# T05 —— 前端新增「学科档案」（Codex 执行）

前置：读 `docs/API.md` 第 7 节，复用现有组件风格（Tailwind + lucide-react）。**只改 `frontend/src/`**，不要动后端、不要改已有路由行为、不要 git commit。

## 1. API 层

`api/types.ts` 增加 `Subject` 类型（字段见 API.md 第 7 节），`Document` 增加 `subject_id?: string | null` 与 `subject_name?: string | null`。
`api/client.ts` 增加：`listSubjects`、`createSubject`、`updateSubject`、`deleteSubject`、`listDocuments(params?: {q?, tag?, subjectId?})`、`updateDocument(id, {title?, tags?, subjectId?})`。

## 2. 新页面 `/subjects` —— 学科档案

- 头部：标题「学科档案」+ 副标题「把资料按课程归类，各类各练各的」+ 右侧「+ 新建学科」按钮。
- 网格卡片（每行 3 个，响应式 2/1）：左上 emoji 图标（大号）、学科名（粗体）、描述（灰色两行截断）、底部 `N 份资料 · M 个片段`、右下「进入 →」。
- 悬停卡片上浮 + 边框变靛蓝；点击卡片进入 `/library?subject={id}`。
- 卡片右上角「…」菜单：重命名 / 编辑（名称、描述、颜色、图标）/ 删除（二次确认，提示"资料不会被删除"）。
- 新建/编辑弹窗：名称（必填）、描述、颜色（6 个预设色块可选）、图标（12 个 emoji 可选）。
- 空态：大图标 + 「创建你的第一门学科」+ 引导按钮。
- 顶部可加一个「未分类资料」小卡，点击进入 `/library?subject=none`。

## 3. 侧边栏

在「资料库」与「对话」之间插入「学科」导航项（`Library` 图标旁边可用 `FolderKanban` 或 `GraduationCap`）。

## 4. 资料库页 `/library`

- 支持 `?subject=<id|none>`：有值时顶部显示学科横幅（图标 + 名称 + 描述 + 返回全部），列表只请求该学科；上传时自动带上 `subject_id`。
- 无值时顶部显示横向「学科胶囊条」：`全部资料` + 各学科（含资料数）+ `新建`，点击切换。
- 文档卡片：在来源类型徽章旁显示学科徽章（`d.subject_name`，有值时用学科颜色 10% 底 + 学科色文字）。
- 卡片「…」菜单新增「移动到学科」→ 下拉选择（含「未分类」）→ 调 `updateDocument`。
- 上传完成后若当前在某个学科下，资料自动归属该学科（后端已支持，前端只传参）。

## 5. 其他页面

- `DocumentSelect` 的选项文本改为「标题」，若 `subject_name` 存在则显示为 `学科名 · 标题`（灰色小字在前）。
- 对话页 / 自测页不需要新增学科筛选，保持现状。

## 6. 验收

```bat
cd D:\Projects\study-agent\frontend
npx tsc --noEmit
npm run build
```
全绿且 `dist/index.html` 更新。追加记录到 `docs/DEVNOTES_FRONTEND.md`。汇报：新增页面/组件、构建结果、遗留问题。
