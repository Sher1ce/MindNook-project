# T17 —— 前端学科归档（Beta 1.5，Codex 执行）

前置：读 `docs/API.md` 第 13 节。**只改 `frontend/src/`**，不改后端，**禁止 git commit**。

## 1. API 层

`api/types.ts`：`ArchiveJob`（字段见契约）。
`api/client.ts`：
- `startSubjectArchive(subjectId, maxBatches?)` → ArchiveJob
- `getArchiveJob(jobId)`、`listSubjectArchives(subjectId)`、`deleteArchiveJob(jobId)`
- `archiveMarkdownUrl(jobId)` → `/api/archive/jobs/{id}/markdown`

## 2. 学科页（`SubjectsPage.tsx`）

- 每张学科卡片右上「…」菜单增加：**「生成学科归档」**（资料数 0 时置灰并提示"先上传资料"）
- 卡片底部信息行增加 `N 份归档`（>0 时可点击，打开历史列表）
- 点击「生成学科归档」→ 弹出确认（说明耗时 1–3 分钟、可离开页面）→ 调接口 → 打开进度弹窗

## 3. 归档进度弹窗 / 页面组件 `components/ArchiveDialog.tsx`

- 打开后每 1.5 秒轮询 `getArchiveJob`，显示：
  - 进度条（`progress`）+ 当前阶段文案（`stage`）+ 已用时
  - `doc_count` / `chunk_count` 统计
- `ready`：进度条变绿，显示「归档完成」+ 按钮「查看归档」「下载 .md」「关闭」
  - 「查看归档」→ 在弹窗内用 `MarkdownAnswer` 渲染（接口返回 Markdown 通过 `fetch(archiveMarkdownUrl)` 取文本）或跳转资料库
  - 「下载 .md」→ `<a href={archiveMarkdownUrl} download>` 直接下载
- `failed`：红色错误提示 + 「重试」按钮（重新提交）与「关闭」
- 轮询要处理组件卸载（清理 interval）；`409` 时提示"该学科已有任务在进行中"并改为轮询已有任务（可通过 `listSubjectArchives` 找最新 running 的）

## 4. 资料库兼容

- 文档类型徽章：`source_type === "archive"` 显示「归档」（靛蓝底）
- 归档文档详情正常展示 Markdown 内容（现有预览逻辑可用）

## 5. 归档历史

- 学科卡片菜单「归档历史」→ Modal 列表：时间、状态、文档数、耗时、操作（查看 / 下载 / 删除）
- 空态："还没有归档，生成一份把整门课总结起来"

## 6. 验收

```bat
cd D:\Projects\study-agent\frontend
npx tsc --noEmit
npm run build
```
全绿、`dist/index.html` 更新。追记 `docs/DEVNOTES_FRONTEND.md`。汇报：新增组件、接入点、构建结果、遗留问题。
