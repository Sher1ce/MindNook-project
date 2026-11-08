# T32 —— S2 课程生成 MVP（文档 → 课程 → 逐课教学 → 练习批改 → 进度）

前置：S1 能力已就绪（tutor 解题、quiz 出题判分、知识点、今日任务）。只改 backend/、frontend/src/、tests/。禁止 git commit。

## 一、数据模型（backend/app/models.py，启动迁移）

```
courses: id, user_id, title, description, subject_id(可空), source_document_ids(JSON),
         goal(可空), total_lessons, status(draft|active|completed), created_at, updated_at
course_lessons: id, course_id, order_index, title, objectives(JSON 字符串数组),
                content_md, status(not_started|in_progress|completed|needs_review),
                quiz_id(可空), estimated_minutes, created_at
```
- 删除课程级联删除课时（不删 quiz/知识点）
- 每用户数据隔离

## 二、接口

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/courses/generate` | body `{document_ids:[], subject_id?, goal?, duration_hours?}` → 创建课程+课时大纲（LLM 1-2 次：先大纲，再为每课生成 objectives/content_md；课时 4-8 个） |
| GET | `/api/courses` | 列表（标题/学科/进度/lesson 数） |
| GET | `/api/courses/{id}` | 详情（含 lessons 全量） |
| PATCH | `/api/courses/{id}` | 改标题/描述/目标 |
| PATCH | `/api/courses/{id}/lessons/{lesson_id}` | 编辑课时标题/目标/正文 |
| POST | `/api/courses/{id}/lessons/{lesson_id}/exercise` | 生成 3-5 道题（复用 quiz 服务，存 quiz_id） |
| POST | `/api/courses/{id}/lessons/{lesson_id}/start` | 状态 → in_progress |
| POST | `/api/courses/{id}/lessons/{lesson_id}/complete` | body `{score?}` → completed，计算课程进度 |
| GET | `/api/courses/{id}/progress` | 完成数/总数/百分比/下一课建议 |
| POST | `/api/courses/{id}/tutor` | body `{lesson_id, question}` → 以本节课为范围调用 tutor 流式回答（复用 chat 的 SSE，`mode=tutor`，注入课程+课时上下文） |

- 生成失败/内容不足：中文提示 + 课程不落库（事务）
- 课时 content_md 支持 markdown 与 `$...$` 公式（前端已接 KaTeX）

## 三、测试（tests/test_courses.py）

生成（FakeLLM 返回大纲）、列表/详情、课时编辑、生成练习并判分、start/complete 与进度计算、删除级联、用户隔离、生成失败不落库、tutor 注入课程上下文。现有 958 项全绿。

## 四、前端

- 侧栏「学习」组新增 **课程**（`/courses`）。
- 课程列表页：卡片（标题/学科/进度条/课时数/状态），右上「生成课程」按钮。
- 生成向导：选资料（可多选）→ 填目标（可空）→ 学时（4/8/12 小时）→ 生成中进度提示 → 跳到课程详情。
- 课程详情：顶部进度；课时列表（序号/标题/状态：未开始/进行中/已完成/需复习）；点击进入上课页。
- 上课页：左侧课时内容 markdown（KaTeX）；「开始本节课」→「生成练习」→ 内嵌答题（复用现有 quiz 组件）→ 提交判分 → 「标记完成」；右侧可向 AI 提问（本研究课 SSE tutor）。
- 状态样式使用现有 token 与状态色；空态/加载/失败态齐全；移动端单列可用。
