# API 契约（核心 40–60 条 + 全量自查）

> 事实源：`docs/project-brain/_FACTS.md`（257 条路由 / 64 张表，HEAD `472208d`）+ 本文逐条核对的路由代码。**本文只收录 AI 与学习闭环的核心 60 条**，不是全量清单；全量用 §0 的方法现查。默认运行配置见 §1.3：`/exam-mode`、`/papers/*/guide` 等接口在默认配置下**整体返回 404**。

## 0. 如何自己查全量（不要背表）

```bash
# 1) 从运行中的服务取 OpenAPI
curl -s http://127.0.0.1:8000/openapi.json | python -c "import json,sys;d=json.load(sys.stdin);print(len(d['paths']))"
# 2) 直接看交互文档（FastAPI 自动生成，永远与代码一致）
#    http://127.0.0.1:8000/docs   http://127.0.0.1:8000/redoc
```

```python
# 3) 从代码枚举全部路由（不启服务）
from app.main import app
spec = app.openapi()
for path, ops in sorted(spec["paths"].items()):
    for method, op in ops.items():
        print(method.upper(), path, "→", op.get("summary", ""), op.get("tags"))
```

- 路由总数会随分支变化：`_FACTS.md` 记录的是 257 条；以 `len(spec["paths"])` 的实际输出为准。
- 本文的"实现文件"列指 `backend/app/router_*.py` 里的处理函数及其调用的 service 函数；"前端"列指 `frontend/src/api/client/*.ts` 与调用页面。

## 1. 通用约定

### 1.1 基础
- Base URL：`http://127.0.0.1:8000/api`（`main.py` 注册前缀）；单用户本地模式，**无鉴权**，服务端固定用 `settings.default_user_id`（`local`）。
- 所有 ID 为 uuid4 字符串（`models.new_id()`）；时间 ISO8601；学习日按 `Asia/Shanghai` 计算（`services/srs.review_date`）。
- 分页：`limit/offset`（各接口上限不同，以 Query 约束为准）；列表类默认 30–100。

### 1.2 错误形态与状态码

| 形态 | 出现位置 | 示例 |
|---|---|---|
| `{"detail": "中文说明"}` | 绝大多数 `HTTPException(status, "…")` | `404 未找到指定记录` |
| `{"detail": {"code": "...", "message": "..."}}` | `daily_plan.error`、`mistake_states.error`、考试锁 | `{"code":"BUDGET_EXCEEDED","message":"…"}` |
| `{"ok": true}` | `schemas.OK` | 删除类接口 |

| 码 | 语义（AI 域最常见） |
|---|---|
| 404 | 归属校验失败 / 资源不存在 / **功能开关关闭**（`exam_mode.require_enabled`、`router_papers._require_guide_enabled`） |
| 409 | 状态冲突：生成中、版本/乐观锁、幂等冲突、作答期锁定、会话未运行、预算超限 |
| 422 | 参数/业务前置不满足：范围为空、无公开资料、未判分不能变式、任务令牌非法、题库缺少原文 |
| 502 | 模型输出不可用或格式/引用校验失败（"未保存，请重试"） |
| 503 | 模型未配置（`LLMNotConfigured`）、外部依赖繁忙（`papers.bounded_call` 槽满） |
| 504 | 外部下载/解析/论文处理超时 |

### 1.3 功能开关（默认值来自 `backend/app/config.py`，`.env` 未覆盖）

| 开关 | 默认 | 影响 |
|---|---|---|
| `exam_mode_enabled` | **False** | `/quizzes/{id}/attempts/*` 全部 404 "考试模式未启用" |
| `paper_guide_enabled` | **False** | `/papers/{id}/guide*` 全部 404（F1 开关） |
| `orchestrator_enabled` | **False** | 出题走 `quiz.generate_json`，不走生成-审核-修订管线 |
| `r7_plan_enabled` | **False** | `/learning/plan` 走 legacy 分支（`daily_plan.build_daily_plan`） |
| `r7_compat_projection` | **False** | `/review/items` 用 `review_queue.due_queue`（旧投影） |

### 1.4 幂等与令牌
- 幂等：HTTP 头 `Idempotency-Key`，或 body 里的 `idempotency_key`；实现在 `services/idempotency.py`（`request_key`/`execute`），落 `idempotent_requests`。重复键 + 不同载荷 → 409 `IDEMPOTENCY_CONFLICT`。
- 计划任务令牌：`X-Plan-Task-Token`（或 body `task_token`），`daily_plan.sign_task` HMAC 签名，**跨日失效**，422 `INVALID_TOKEN`。

### 1.5 三个代表性往返（删减字段，仅示契约形状）

**讲解生成**（缓存命中/未命中同形，答案永不下发）
```json
POST /api/learning/blocks/{id}/teach   {"depth":"auto","style":"default"}
200 {"block_id":"…","lecture_md":"## …","cached":false,"depth":"standard","style":"default",
 "difficulty":"medium","degraded":false,
 "questions":[{"id":"…","stem":"…","type":"single_choice","difficulty":"medium",
   "options":[{"key":"A","text":"…"}],"reason":"判分依据","pitfall":"易错点"}],
 "checkpoints":[{"id":"…","after_paragraph":2,"prompt":"你先想想……","hint":"思考方向"}],
 "used_analogies":[],"visualizations":[],"visualization_notices":[],"teaching_ref":"sha256:…"}
```

**每日计划**（理由链 + 签名令牌 + 显式延期）
```json
GET /api/learning/plan?day=2026-11-18
200 {"day":"2026-11-18","timezone":"Asia/Shanghai","minutes_budget":30,"total_minutes":22,
 "completed_minutes":0,"remaining_minutes":30,
 "tasks":[{"id":"t…","kind":"watch","pair_id":"p…","reason":"新授《…》这段讲义：…当前「能跟做」",
   "source":{"doc_id":"…","chunk_id":"…","page_no":12},"target_point":"…","minutes":5,
   "level":"guided","stage":"能跟做","question_refs":[],"task_token":"…","status":"pending"}],
 "deferred":[{"candidate_id":"…","reason_code":"budget","required_minutes":9,"reason":"…"}]}
```

**助手问答**（引用与动作都是服务端白名单）
```json
POST /api/ai/assistant/ask
{"surface":"document","anchors":{"subject_id":"…","doc_id":"…"},"question":"这份资料讲了什么？"}
200 {"answer_md":"结论…\n- 要点…","used_tools":["search_chunks"],"degraded":false,
 "citations":[{"source":"chunk:…","locator":"p.3","document_id":"…"}],
 "suggested_actions":[{"kind":"practice","label":"去练 3 题","target":{"point_id":"…"}}]}
```

**工具层信封**（`POST /api/ai/tools/search_chunks`，HTTP 恒 200，失败看 `status/reason_code`）
```json
{"status":"ok","data":{"items":[{"chunk_id":"…","text":"…","locator":"p.3","doc_id":"…",
  "title":"…","version":"…","source_ref":"chunk:…"}],"total_returned":1},
 "as_of_utc":"2026-11-18T08:00:00Z","source_versions":["…"],"truncated":false}
```

## 2. 资料与索引（7）

| 方法 | 路径 | 关键参数 | 返回 | 实现 | 前端 | 常见异常 |
|---|---|---|---|---|---|---|
| GET | `/documents` | `q`、`tag`、`subject_id`（`none` 表示未归类）、`limit` | `[DocumentOut]`（含 `chunk_count`/`warnings`/`stale`） | `router_documents.list_documents` → `documents.documents_out` | `client/documents.ts` | — |
| POST | `/documents/upload` | multipart `file`、`tags`、`subject_id`、`chapter_id`、`auto_classify` | `DocumentOut` | `router_documents.upload_document` → `documents.save_and_index` | `client/documents.ts` | 422 后缀不支持、413 超 10 MB/文档上限 |
| POST | `/documents/text` | `{title, text, tags, subject_id?, chapter_id?, auto_classify}` | `DocumentOut` | `router_documents.ingest_text` → `documents.save_and_index` | `client/documents.ts` | 422 空文本/超限 |
| POST | `/documents/ingest-url` | `{url, tags, subject_id?, chapter_id?, auto_classify}` | `DocumentOut` | `router_documents.download_document` | `client/documents.ts` | 502 抓取/正文提取失败 |
| POST | `/documents/{id}/summarize` | — | `{document_id, summary, knowledge_points[], elapsed_ms}` | `router_documents.summarize` → `summarize.summarize_document` | `DocumentDetailPage` | 502 无片段/模型失败（`summary_status=failed`） |
| POST | `/documents/{id}/reindex` | — | `DocumentOut` | `documents.index_document`（`replace=False` 时旧片段退休） | `client/documents.ts` | 409 处理中、422 解析失败（旧索引保留） |
| POST | `/ocr/preview` | multipart `file`（PNG/JPG/WEBP/BMP ≤10 MB） | `{text, line_count, elapsed_ms, calibration_ms, calibration_skipped, width, height, blocks}` | `router_ocr.preview` → `ocr.extract_items` + `ocr_layout.build_layout` + `ocr_calibrate.calibrate` | `client/documents.ts` | 400 非图片、413 超限、422 图片资源限制、500 OCR 失败 |

## 3. 出题 / 测验 / 变式（7）

| 方法 | 路径 | 关键参数 | 返回 | 实现 | 前端 | 常见异常 |
|---|---|---|---|---|---|---|
| POST | `/quizzes/generate` | `QuizIn{document_ids, count 1–50, types[], difficulty}` | `QuizOut`（下发**不含 answer**） | `router_quizzes.generate_quiz` → `quiz.generate_questions`（`orchestrator.run_question_pipeline` 或 `generate_json`） | `client/quiz.ts` · `QuizPage` | 502 格式/引用校验失败 |
| GET | `/quizzes/{quiz_id}` | — | `QuizOut` | `router_quizzes.get_quiz` → `quiz_out` | `client/quiz.ts` | 404 |
| POST | `/quizzes/{quiz_id}/submit` | `{answers:[{question_id, answer, used_hint?, used_answer?}], source}` | `SubmitOut`（逐题 `correct/credit/feedback`） | `router_quizzes._submit_quiz` → `quiz.grade_question` + `record_wrongs` | `client/quiz.ts` | 404、409、502 判分格式 |
| POST | `/quizzes/{quiz_id}/questions/{qid}/variant` | 空 body | `VariantOut`（新 quiz + 变式题） | `variants.generate_variant` → `CHECK_PROMPT` 核验 | `client/quiz.ts` | 422 未判分/非错题/缺资料/已有变式、502 校验失败 |
| POST | `/quizzes/{quiz_id}/questions/{qid}/answer-correction` | `{answer, reason?}` | `AnswerReference` | `router_quizzes.correct_answer` → `answer_key.save_correction` | `client/quiz.ts` | 404 |
| POST | `/quizzes/{quiz_id}/attempts/start` | `{mode, timing_choice?, time_limit_seconds?}` + `Idempotency-Key` | `{attempt_id}` | `exam_mode.start`（`snapshot` 内 `resolve_answer(allow_ai=False)`） | 无（考试模式前端未完成） | **404 开关关闭**、409 `EXAM_ALREADY_ACTIVE`、422 随堂测/变式不进入考试 |
| POST | `/quizzes/{quiz_id}/attempts/{attempt_id}/submit` | `ExamSubmit` + `Idempotency-Key` | 200 完成 / **202 判分中** | `exam_mode.submit` → `exam_grading` | 无 | 404、409、422 |

## 4. 学习 / 讲解 / 计划（7）

| 方法 | 路径 | 关键参数 | 返回 | 实现 | 前端 | 常见异常 |
|---|---|---|---|---|---|---|
| POST | `/learning/blocks/{block_id}/teach` | `{depth: auto\|concise\|standard\|deep, style}` | `BlockTeachOut`（`lecture_md/questions/checkpoints/visualizations/teaching_ref/degraded`） | `teaching.generate_block_teaching` | `client/learning.ts` · `LessonPage` | 404、422 深度/风格非法或块无原文、409 缓存 CAS 冲突 |
| POST | `/learning/blocks/{block_id}/checkpoint/answer` | `{checkpoint_id, answer ≤10000}` | `CheckpointAnswerOut`（`correct/feedback/hint/next_checkpoint`） | `teaching.grade_checkpoint` | `client/learning.ts` | 404 检查点不存在、502 判定不可用 |
| POST | `/learning/blocks/{block_id}/submit` | `{answer, question_id?, used_hint, used_answer, duration_ms, plan_context?, idempotency_key?}` | `BlockSubmitOut`（`correct/credit/feedback/explanation/remedy/next_block_id`） | `router_learning._submit_block` → `teaching.classify_remedy` + `record_learning_event` | `client/learning.ts` | 404、409 提交冲突、422 |
| GET | `/learning/start` | `subject_id`（必填）、`course_id?`、`lesson_id?` | `LearningStartOut`（科目/课程/课时/块清单/难度/进度） | `router_learning.start_learning` → `adaptive.plan_for_subject` | `client/learning.ts` · `LearningPage` | 404 无课程/无课时 |
| POST | `/learning/summarize` | `{subject_id, since?, auto?}` | `AutoSummarizeOut`（草稿 3 条 + `note_md`） | `summarizer.summarize_session` | `client/learning.ts` | 404、502 |
| GET | `/learning/plan` | `day`、`subject_id`、`course_id`、`mode=normal\|cram` | `{day, timezone, minutes_budget, total_minutes, completed_minutes, remaining_minutes, tasks[], deferred[]}` | `daily_plan.build_daily_plan`（`r7_plan_enabled` 时 `plan_policy`） | `client/learning.ts` · `TodayPage` | — |
| POST | `/learning/plan/tasks/{task_id}/complete` | `{task_token, idempotency_key?, action_refs?}` | `{task_id, completed_minutes, remaining_minutes}` | `plan_completion.complete_task` → `daily_plan.complete_task` | `client/learning.ts` | 422 `INVALID_TOKEN`、409 `BUDGET_EXCEEDED`/`IDEMPOTENCY_CONFLICT` |

## 5. 教学会话状态机（6）

| 方法 | 路径 | 关键参数 | 返回 | 实现 | 前端 | 常见异常 |
|---|---|---|---|---|---|---|
| POST | `/teaching/sessions` | `{subject_id, block_id}`（`extra=forbid`） | `{session_id, phase, question, bank_quality}` | `session_machine.create` → `freeze_bank` | `components/teaching/api.ts` | 404 归属、422 块缺原文 |
| GET | `/teaching/sessions/{id}` | — | 详情（`phase/status/hint_level/reveal_used/turns[]`，turns 已白名单投影） | `session_machine.detail` / `public_turn` | `TeachingSessionPage` | 404 |
| POST | `/teaching/sessions/{id}/answer` | `{answer ≤12000, hint_level_used?, idempotency_key?}` + `Idempotency-Key` | `{verdict, feedback{first_error_step,hint_level,hint}, next_phase, next_question?}` | `session_machine.answer` → `grade` | `components/teaching/api.ts` | 404、409 会话未运行 |
| POST | `/teaching/sessions/{id}/reveal` | `{reason?}` | `{answer, explanation}`（首次才记 reveal） | `session_machine.reveal` | `components/teaching/api.ts` | 404、409 |
| POST | `/teaching/sessions/{id}/resume` | — | 当前题 + `hint_level`/`reveal_used` | `session_machine.resume` | `components/teaching/api.ts` | 404 |
| POST | `/teaching/sessions/{id}/finish` | — | `{summary{attempts, independent, hint_dependent, wrong, unknown, completed, message}}` | `session_machine.finish`（幂等键 `teaching-session:{id}:summary`） | `components/teaching/api.ts` | 404、409 |

## 6. 复习 / 错题 / 延迟复测（9）

| 方法 | 路径 | 关键参数 | 返回 | 实现 | 前端 | 常见异常 |
|---|---|---|---|---|---|---|
| GET | `/review/items` | `due=true`、`limit`、`subject_id`、`quota`、`ignore_quota`、`item_id` | `[ReviewOut]`（标记 deprecated，但前端仍在用） | `review_queue.due_queue` / `review_rows` | `client/review.ts` · `ReviewPage` | — |
| POST | `/review/items/{id}/attempt` | `{answer, quality?:5\|3\|1\|0, used_hint?, used_answer?}` | `AttemptOut`（新 `due_at`/`interval_days`/判分） | `router_review.attempt` → `srs.schedule` + `record_question_evidence` | `client/review.ts` | 404、409 |
| POST | `/review/items/{id}/check` | `{answer}` | `{correct}`（并落"已揭示"标记） | `router_review.check_review` → `quiz.grade_question` | `client/review.ts` | 404 |
| GET | `/review/stats` | — | `ReviewStats`（到期/今日/连续天数） | `router_review`（`review_queue.quota_for`/`reviewed_today`） | `client/review.ts` | — |
| PUT | `/review/settings` | `{review_daily_quota}` | `{review_daily_quota}` | `router_review` → `user_settings` | `client/review.ts` | 422 |
| POST | `/mistakes` | `MistakeIn{question_text, my_answer, correct_answer, subject_id?, document_id?, chapter_id?, image_document_id?}` | `MistakeOut` | `mistakes.create_mistake` | `client/mistakes.ts` · `PracticePage` | 404 学科/资料、422 |
| POST | `/mistakes/{id}/correction` | `{cause, fix, version, idempotency_key?}` | `{mistake, transition_id}` | `mistake_states.apply_correction`（乐观锁 `version`） | `client/mistakes.ts` | 409 版本冲突、422 缺 cause/fix |
| POST | `/mistakes/{id}/redo-verification` | `{attempt_ref{kind, id?}, version, plan_context?, idempotency_key?}` | `{mistake, verified, rejection_reason, evidence_ids[], attempt_ref}` | `mistake_states.verify_redo`（满 24h 且跨学习日才可复做） | `client/mistakes.ts` | 409、422 引用无效/未到复做时间 |
| POST | `/retention/{event_id}/answer` | `{answer}` | `{correct, feedback, next_due_at?}` | `retention.submit_retention` → `GRADE_SYSTEM` | `client/review.ts` | 404、502 判分失败 |

## 7. 知识点与掌握度（5）

| 方法 | 路径 | 关键参数 | 返回 | 实现 | 前端 | 常见异常 |
|---|---|---|---|---|---|---|
| GET | `/knowledge-points` | `subject_id`、`q`、`chapter_id`、`sort=mastery\|importance\|recent`、`understanding_status`、`limit` | `[KnowledgePointOut]` | `router_knowledge.list_points` | `client/knowledge.ts` · `KnowledgePage` | — |
| GET | `/knowledge-points/{id}` | — | `KnowledgePointDetail`（六档 + 证据数 + 来源资料） | `router_knowledge` → `knowledge.point_detail` | `client/knowledge.ts` | 404 |
| POST | `/knowledge-points/{id}/recompute` | `{requested_status?}`（六档枚举） | `{understanding_status, calibrated, status_reason, display}` | `knowledge_evidence.recompute_understanding`（一次最多晋一档） | 【待确认】前端调用点 | 422 未知档位 |
| POST | `/knowledge-points/{id}/explain` | `{method ≥8, reason ≥8, boundary ≥8, example ≥8}` | `{explained_at, understanding_status, display}` | `knowledge_evidence.add_evidence(source="explain", independent=False)` | 【待确认】 | 404、422 字段过短 |
| GET | `/mastery/overview` | — | 按学科六档计数/比例 + 已掌握数 + 近 14 天有证据点数 | `mastery_overview.mastery_overview` | `client/knowledge.ts` · `KnowledgeHeatmapPage` | — |

## 8. 章节笔记（5）

| 方法 | 路径 | 关键参数 | 返回 | 实现 | 前端 | 常见异常 |
|---|---|---|---|---|---|---|
| POST | `/notes/generate` | `{lesson_id}` 或 `{point_ids ≤50}`（二选一，`extra=forbid`） | `NoteOut`（无 `example.answer`/`self_check[].a`） | `notes_agent.generate` | `client/notes.ts` · `NotesArchivePage` | 409 生成中/作答锁定、422 无公开资料/未知字段 |
| PATCH | `/notes/{note_id}` | `{version, title?, content_json}` | `NoteOut` | `notes_agent.edit`（乐观锁 `version` + `generation_token is null`） | `client/notes.ts` · `NoteDetailPage` | 409 已更新/已定稿、422 引用无效 |
| POST | `/notes/{note_id}/confirm` | — | `NoteOut`（`status=confirmed`） | `notes_agent.confirm`（先校验引用仍有效） | `client/notes.ts` | 409 引用失效 |
| POST | `/notes/{note_id}/review/{item_id}` | — | `{note_id, review_item_id}` | `notes_agent.link_review`（仅定稿 + 知识点相交） | 【待确认】 | 409 非定稿、422 不在范围、404 |
| GET | `/notes/review/{item_id}` | — | `NoteOut`（安全正文） | `notes_agent.get_note` + `public_note` | 【待确认】 | 409 作答锁定、404 |

## 9. 论文（7）

| 方法 | 路径 | 关键参数 | 返回 | 实现 | 前端 | 常见异常 |
|---|---|---|---|---|---|---|
| POST | `/papers/analyze` | `PaperAnalyzeIn{document_id}` 或 `{url}` | `PaperAnalysisOut{result(八字段), warnings, quiz_id}` | `papers.analyze` → `source_hits` | `client/papers.ts` · `PaperAnalysisPage` | 422 正文不足、502 模型失败、503 槽满/未配置、504 超时 |
| POST | `/papers/compare` | `PaperCompareIn{subject_id, sources[], title?, save_as_note?}` | 201 `CompareOut{papers, rows, review, review_md, warnings}` | `paper_compare.compare`（逐篇抽取 → 对齐 → 综述） | `client/papers.ts` · `PaperComparePage` | 422 证据不足、502、504 |
| GET | `/papers/comparisons/{comparison_id}` | — | `CompareOut` | `paper_compare.comparison_out` | `client/papers.ts` | 404 |
| POST | `/papers/{analysis_id}/questions` | `{count 3–5, save_as_quiz}` | `PaperQuestionsOut{questions, quiz?}` | `papers.questions` → `quiz.generate_questions` | `client/papers.ts` | 422 原资料已删、502 |
| POST | `/papers/{analysis_id}/guide` | — | 201 `GuideOut{stages[4], current_stage}` | `paper_guide.build_guide`（`_GenerationBudget` ≤2 次） | `client/paperGuide.ts` · `PaperGuide` | **404 开关关闭**、502、409 租约 |
| POST | `/papers/{analysis_id}/guide/{stage}/answer` | `{answer}`（stage 1–4） | `GuideAnswerOut`（**不含答案/解析**，N03） | `paper_guide.answer_checkpoint` | `client/paperGuide.ts` | 422 阶段越界/已通过、409 状态更新、502 判分失败 |
| POST | `/papers/{analysis_id}/guide/{stage}/reveal` | — | `GuideRevealOut{answer, explanation}` | `paper_guide.reveal_checkpoint` | `client/paperGuide.ts` | 422 未解锁 |

## 10. 全局助手与工具层（5）

| 方法 | 路径 | 关键参数 | 返回 | 实现 | 前端 | 常见异常 |
|---|---|---|---|---|---|---|
| POST | `/ai/assistant/ask` | `AskIn{surface: home\|course\|document\|notes\|review, anchors, question 1–2000}` | `AskOut{answer_md, citations[], suggested_actions[], used_tools[], degraded}` | `assistant_ask.ask` → `build_context`/`validate_answer` | `client/assistant.ts` · `components/quickAsk` | 422 入口/引用不匹配、409 近期作答、503 未配置 |
| GET | `/ai/assistant/hints` | — | `{hints[], ledger{used, limit=3}}` | `assistant_hints.hints`（`ai_hint_ledger` 条件自增） | `client/assistant.ts` | —（失败返回空，不报错） |
| GET | `/ai/assistant/settings` | — | `{ai_proactive_hints}` | `assistant_hints.enabled` | `client/assistant.ts` | — |
| PUT | `/ai/assistant/settings` | `{ai_proactive_hints}` | 同上 | `router_ai.save_assistant_settings` → `user_settings` UPSERT | `client/assistant.ts` | 422 |
| POST | `/ai/tools/{name}` | `{arguments{}, budget_session_id?}` | **HTTP 200 + ToolResult 信封** `{status, data, as_of_utc, source_versions, truncated, reason_code?}` | `router_ai.call_tool` → `ai_tools.call` | **无（内部联调，前端不调用）** | 工具失败不抛 HTTP 错，看 `status/reason_code` |

## 11. 系统（2）

| 方法 | 路径 | 关键参数 | 返回 | 实现 | 前端 | 常见异常 |
|---|---|---|---|---|---|---|
| GET | `/health` | — | `{status, version, llm{configured, model}, search, embeddings}` | `router_system` | `client/misc.ts` | 503 未配 Key（`LLMNotConfigured`） |
| GET | `/stats` | — | `{documents, chunks, quizzes, review_due, cards}` | `router_system` | `client/misc.ts` | — |

## 12. 与 `docs/API.md` 的差异（重要）

- `docs/API.md` 仍是 **Beta1.5 时代的 v1 契约**（14 节、约 490 行），自称"前后端唯一事实来源"，但**未收录**：`teaching/sessions/*`、`learning/plan*`、`learning/blocks/*/teach|checkpoint`、`notes/*`、`papers/*`、`ai/assistant|tools`、`mastery/*`、`retention/*`、`review/items/{id}/check|attempt`、`mistakes/{id}/correction|redo-verification`、`words/*`（Q1 两阶段）等。
- `docs/API.md` 的出题章节写"`/quizzes/generate` 同步返回"，未提 `activity_kind`、考试模式 202 判分中、`question_snapshot`、`grading_state` 等现役字段。
- 结论：**全量以 `/openapi.json` 为准**；本文覆盖 AI 与学习闭环核心 60 条，作为迁移与联调的对照表。差异清单与待确认项同时记在 `AI_WORKFLOWS.md` §13。

## 13. 维护约定

1. 新增/改路由必须保持 `response_model` 或明确的 `JSONResponse`，否则 OpenAPI 与前端类型会失配（既有例：`/teaching/sessions/*` 用 `dict` 返回，类型靠前端 `components/teaching/api.ts` 的 `record()` 守卫）。
2. 破坏性变更优先加新字段（`response_model_exclude_unset=True` 已有先例：`/learning/plan`、`/documents/{id}/summary`），不要复用同名不同义字段。
3. 功能开关默认关闭的路由必须保留 404 语义（`exam_mode.require_enabled`、`router_papers._require_guide_enabled`），前端据此隐藏入口。
4. 判分/生成类接口一律"先校验后写库"：失败返回 502 且**不落库**是这些接口的共同契约（`quiz.generate_questions`、`notes_agent.generate`、`paper_compare.compare`、`variants.generate_variant`）。

## 14. 附录：路由文件 ↔ 前缀 ↔ 前端模块

| 路由文件（`backend/app/`） | 前缀 | 前端入口 |
|---|---|---|
| `router_documents.py` | `/documents` | `client/documents.ts` · `LibraryPage` / `DocumentDetailPage` |
| `router_ocr.py` | `/ocr` | `client/documents.ts` · `OcrPage` |
| `router_quizzes.py` | `/quizzes` | `client/quiz.ts` · `QuizPage` / `SubjectDetailPage` |
| `router_learning.py` | `/learning`、`/courses/{id}/lessons`、`/subjects/{id}/assistant` | `client/learning.ts` · `LessonPage` / `LearningPage` |
| `router_learning_plan.py` | `/learning/plan` | `client/learning.ts` · `TodayPage` / `TodayTasksCard` |
| `router_teaching_session.py` | `/teaching/sessions` | `components/teaching/api.ts` · `TeachingSessionPage` |
| `router_review.py` | `/review` | `client/review.ts` · `ReviewPage` |
| `router_mistakes.py` | `/mistakes` | `client/mistakes.ts` · `PracticePage` |
| `router_retention.py` | `/retention` | `client/review.ts` |
| `router_knowledge.py` | `/knowledge-points` | `client/knowledge.ts` · `KnowledgePage` |
| `router_mastery.py` | `/mastery` | `client/knowledge.ts` · `KnowledgeHeatmapPage` |
| `router_notes.py` | `/notes` | `client/notes.ts` · `NotesArchivePage` / `NoteDetailPage` |
| `router_papers.py` | `/papers` | `client/papers.ts` · `PaperAnalysisPage` / `PaperComparePage`；导读 `client/paperGuide.ts` · `components/paper/PaperGuide` |
| `router_ai.py` | `/ai` | `client/assistant.ts` · `components/quickAsk`；`/ai/tools` 无前端 |
| `router_today.py` / `router_cram.py` | `/today`、`/cram` | `client/knowledge.ts` · `TodayPage` / `CramPage` |
| `router_chat.py` | `/chat` | `client/chat.ts` · `ChatPage` |
| `router_data.py` / `router_system.py` | `/data`、`/health`、`/stats` | `client/dataPortability.ts` / `client/misc.ts` |
