# AI 工作流（AI_WORKFLOWS）

> 事实基线：`docs/project-brain/_FACTS.md`（HEAD `472208d`，257 条路由 / 64 张表）。本文只描述**代码里真实存在**的实现，关键结论标注 `文件:函数名`；无法从代码确认的标 **【待确认】**。设计意图（阈值、旧裁决、缺口）见 `docs/design/ai-intelligence-ruling.md`、`docs/design/q11-notes-design.md`、`docs/design/f2-negotiation/codex-ruling.md`，本文不复述，只在冲突处指出。
> 默认运行配置（`.env` / `config.py`）：`DEEPSEEK_MODEL=deepseek-chat`、`orchestrator_enabled=False`、`r7_plan_enabled=False`、`answer_key_threshold=0.55`、单用户 `DEFAULT_USER_ID=local`。因此**编排层出题与 R7 计划是"代码已就绪、默认关闭"**的状态。

## 0. 共同底座

### 0.1 模型接入（`backend/app/llm.py`）

| 方法 | 语义 | 主要使用者 |
|---|---|---|
| `chat_with_usage()` | 恰好一次供应商请求，返回 `{content, usage}`，无隐藏重试 | `orchestrator_runtime.Runtime.invoke` |
| `chat()` | 最多 3 次尝试（退避 1s/3s）；`json_mode=True` → `response_format={"type":"json_object"}` | `teaching`、`quiz`、`summarize`、`papers` |
| `chat_once()` | 恰好一次请求，异常统一归一为 `LLMError` | `notes_agent.generate`、`assistant_ask.ask`、`paper_guide.answer_checkpoint` |
| `chat_stream()` | 逐段产出；`finish_reason != "stop"` 或断流即报错，已输出后不再重试 | `router_chat` 流式问答 |
| `FakeLLM` | `TESTING=1` 时按 system prompt 里的「任务：…」标记返回固定 JSON | 118 个 pytest |
| `get_llm()` | 未配 Key 抛 `LLMNotConfigured`（对外 503） | 全部调用方 |

认证请求通过 `user_llm_secrets.RequestLLMOverride` 延迟读取个人配置。复制到 SSE 等工作线程的请求上下文共享查询结果，也会缓存无个人配置的结果。

聊天 Agent 首轮流水线见 `agent_stream.planning_reply`。纯正文即时通过考试锁与可视化围栏守卫，工具帧收齐后再派发。供应商在开启正文后发出工具帧时，中断流并回滚消息写入。研究助理使用配置的快模型做单次查询改写，未配置快模型时沿用主模型。改写限时 2.5 秒，多次搜索共用 8 秒，改写失败沿用原问题。

### 0.2 结构化输出的四层校验（全流程通用）

1. **传输层**：`json_mode` 强制 JSON 对象；`EmptyLLM` / 空内容抛 `LLMError`。
2. **模型层**：Pydantic 严格模型 —— `NoteContent`、`ModelAnswer`、`GuideContent`、`GeneratedQuestion`、`Bank`/`Grade`/`IsolationVerdict`、`PaperContent`、`DailyPlanOut`。
3. **业务层**：引用逐字命中（`quiz.quote_matches`、`notes_context.check_citations`、`paper_compare._validate_fields`）、题干不可照抄讲解（`teaching._answer_in_lecture`）、动作白名单（`assistant_ask.validate_answer`）、答案剥离（`notes_agent.public_note`、`session_machine.public_turn`）。
4. **修复轮 / 降级**：修复失败再降级，降级结果打 `degraded` 标记，绝不返回半截 JSON。

### 0.3 预算与限额（服务端强制）

| 场景 | 限额 | 位置 |
|---|---|---|
| 讲解生成 | 格式修复 ≤2 次、服务重试 ≤2 次（1s/3s）、deep 5000 tokens / 其余 3000 | `teaching._generate`、`teaching._chat_with_retry` |
| 出题编排 | 2 轮、单步 60s、总 180s、64000 tokens、单步 ≤6000 tokens、格式重试 1 | `orchestrator.PipelineConfig` |
| 笔记生成 | 总 40s、单请求 ≤25s、≤2 次供应商请求、租约 60s | `notes_agent.GENERATION_SECONDS/LEASE_SECONDS` |
| 全局助手 | LLM ≤2 次、单次请求工具调用实际 ≤5 次（预算对象：会话 8 / 回合 5）、40s、上下文 ≤8 KiB | `assistant_ask`、`assistant_context.MAX_CONTEXT_BYTES` |
| AI 工具层 | 单次读取 2s 超时、序列化 ≤16 KiB、片段 ≤800 字 | `ai_contract`、`ai_tools.call` |
| 论文分析 | 下载 + 解析 + 两次解读共享预算，上下文 ≤40000 字 | `papers.TIMEOUT/MAX_CONTEXT_CHARS` |
| 论文导读 | 生成 ≤2 次 / 60s，判分恰 1 次 / 30s，租约 90s / 60s | `paper_guide` |
| 主动提醒 | 每学习日 3 次、同信号同对象每日 1 次 | `assistant_hints.LIMIT` + `ai_hint_ledger` |

### 0.4 降级矩阵

| 失败场景 | 降级行为 | 是否落库 |
|---|---|---|
| 讲解模型失败/输出非法 | 原文摘录 + 2 个检查点，`degraded=True`，**不写缓存** | 否 |
| 会话题库连续 2 批被拒 | `_template_bank` 模板题库（含 `bank_quality="template"`） | 是（rubric） |
| 出题编排独立审核失败 | 规则通过的候选标 `degraded=True` 释放；无合法候选则 502 | 否（未保存） |
| 笔记生成失败/引用过期 | 骨架笔记 `degraded=True`；资料撤回则删占位并 409 | 是（骨架） |
| 助手生成失败/快照变更 | 固定兜底话术 + 0 引用，`degraded=True` | 否 |
| 论文对比证据不足 | 422，不写 `paper_comparisons` | 否 |
| 导读判分失败 | 502，租约释放，进度不变 | 否 |

### 0.5 文件职责索引

| 文件 | 职责 |
|---|---|
| `services/teaching.py` | 讲解生成 / 缓存变体 / 检查点 / 自检改写 / 检查点判定 / 错因分类 |
| `services/session_machine.py` | 冻结题库、阶段推进、帮助历史、暂停与恢复 |
| `services/quiz.py` + `orchestrator*.py` | 出题、引用核验、生成-审核-修订管线 |
| `services/answer_key.py` | 用户纠正 → 官方答案 → AI 自解 的参考答案优先级 |
| `services/knowledge_evidence.py` | 六档推导、证据写入、历史回填 |
| `services/mistake_states.py` / `reviews*` | 错题三态、复做核验、SRS 队列 |
| `services/daily_plan.py` / `cram.py` | 每日计划（预算/理由链/成对任务）、救急清单 |
| `services/notes_agent.py` / `notes_context.py` | 章节笔记草稿生命周期、公开资料白名单与作答守卫 |
| `services/assistant_context.py` / `assistant_ask.py` / `assistant_hints.py` | 五入口上下文、受限生成、三类主动提醒 |
| `services/ai_tools.py` / `ai_contract.py` | 5 个只读工具、ToolResult 信封、预算与审计 |
| `services/text_clean.py` / `documents.py` | 清洗层、切片索引、导入后自动归类 |
| `services/papers.py` / `paper_compare.py` / `paper_guide.py` | 单篇分析 / 多篇对比 / 四阶段导读 |
| `services/teaching_visualization.py` + `frontend/src/components/visualization/` | F2 附件契约与纯前端交互 |

---

## 1. 资料导入：上传 / 粘贴 / OCR / 论文 → 清洗 → 切片 → 索引 → 知识点抽取

- **输入**：文件（PDF/DOCX/MD/TXT/HTML/PNG-JPG…）、纯文本、URL、arXiv PDF；可选 `subject_id`、`chapter_id`、`tags`、`auto_classify`。
- **处理**：① 校验后缀/大小（图片 ≤10 MB）② 图片走 RapidOCR + 版面重建 ③ 原始层分页正文 ④ 清洗层（emoji/装饰符/页眉页脚/未知字形）⑤ 切片 600 字（上限 900、下限 120、重叠 80）⑥ 向量 ⑦ 写 `chunks` + `chunk_fts` ⑧ 可选自动归类（置信度 ≥0.75）⑨ 知识点抽取走显式 `summarize` 接口。
- **服务/函数**：`router_documents.upload_document` / `ingest_text` / `download_document` → `documents.save_and_index` → `documents.index_document` → `documents.prepare_index` → `parsing.parse_file`（图片分支调 `ocr_layout.build_layout(ocr.extract_items())`）→ `text_clean.clean_pages` → `chunking.chunk_pages` → `embeddings.embed` → `documents.ingestion_out` → `classify.classify`；知识点：`summarize.summarize_document` → `knowledge.upsert_points` + `chapters.ensure_chapters_from_document`。
- **输出**：`DocumentOut`（`status=ready|failed`、`chunk_count`、`warnings`、`clean_stats`、`classification`）。
- **数据表**：`documents`（含 `content_clean`、`clean_stats`、`char_count` 保持原始层口径）、`chunks`、`chunk_fts`（FTS5 内部表）、`knowledge_points`、`kp_documents`、`chapters`、`document_versions`（重索引/清洗前快照）、`archive_jobs`（学科归档）。
- **Prompt 组织**：导入本身不调模型；只有 `summary` 用 `prompts.SUMMARY`（"任务：资料摘要"），用户消息是 `{title, sources:[{index,document_id,text,locator}]}`，最多 8 个片段。
- **上下文管理**：摘要只取前 8 个活跃片段（`summarize_document` 的 `limit(8)`）；长文档不整篇入 prompt。
- **异常/降级**：解析失败 → `status=failed` + `error`（保留旧索引）；切片为空 → `ParseError("未提取到有效文字")`；摘要失败单独写 `summary_status=failed`（`summarize_document` 的独立 commit）。
- **结构化校验**：`GeneratedSummary`（摘要 ≤200 字、知识点 5–15 个、名称 ≤20 字、`importance` 1–5）；`upsert_points` 按规范化名称去重。
- **防剧透/证据隔离**：清洗层不改写原文语义（`text_clean.clean_pages` 只删装饰与重复页眉）；索引只基于清洗后正文（`documents.prepare_index`），原文永久保留在原始层供回溯。

```mermaid
flowchart LR
  U["上传/粘贴/URL/arXiv"] --> P["解析分页 parsing.parse_file"]
  P -->|图片| O["OCR + 版面重建"]
  P --> C["清洗 text_clean.clean_pages"]
  O --> C
  C --> K["切片 chunking.chunk_pages"]
  K --> E["向量 embeddings.embed"]
  E --> DB[("chunks + chunk_fts")]
  DB --> S["可选摘要 summarize_document"]
  S --> KP[("knowledge_points")]
  C -->|clean_stats| DOC[("documents")]
```

## 2. 讲解生成（三档深度 / 四种讲法 / 缓存变体 / 检查点插入）

- **输入**：`POST /api/learning/blocks/{block_id}/teach`，body `{depth: auto|concise|standard|deep, style: default|analogy_first|example_first|formal_first}`。
- **处理**：① `auto` 深度按学科六档分布推导（最薄弱档 <2 → deep，=2 → standard，其余 concise）② 难度方案由近 7 天证据与薄弱点决定（easy/medium/hard + 题量 1/2）③ 组装系统提示 → ④ 命中 `{depth}:{style}` 缓存则直接返回（并做自检/检查点修复）⑤ 未命中则调模型 + 格式修复 ⑥ 解析、自检改写、检查点规范化 ⑦ CAS 写回块 ⑧ 输出附件。
- **服务/函数**：`router_learning.teach_block` → `teaching.generate_block_teaching`（`adaptive.plan_for_block` / `depth_for_block`、`teaching_system`、`_generate`、`parse_teaching`、`self_check_questions`、`normalize_checkpoints`、`teaching_variants`、`_save_teaching_variant`、`teaching_out`）。
- **输出**：`BlockTeachOut`（`lecture_md`、`questions`（含 `difficulty`/`pitfall`/`reason`）、`checkpoints`、`used_analogies`、`visualizations`、`teaching_ref`、`degraded`、`cached`）。
- **数据表**：`lecture_blocks`（`teaching_md`、`questions`、`version`）、`subject_assistants`（人设/风格/契约）、`profiles`（学习档案）、`analogies`（类比注入）、`learning_events`（类比使用记账）。
- **Prompt 组织**（固定顺序，见 `teaching.teaching_system`）：安全规则 `TEACHING_SYSTEM` → `[助教人设]` → `[教法契约]` + `[风格参数]` → `[学习者档案（私密，不可外泄）]` → 难度方案 `plan.prompt_section()` → `[本次讲解深度]` → `[本次讲解风格]`；用户消息只放 `teaching_message(block)` 的 JSON。
- **上下文管理**：讲义块全文一次送入（不分片、不追问）；类比按"同科命中知识点优先 + 最近"取若干条注入系统提示，并明确声明只是数据。
- **异常/降级**：模型服务失败 → `_chat_with_retry`（2 次退避）→ 仍失败返回 `degraded_teaching`（原文摘录 ≤1200 字 + 2 个检查点）且**不回写缓存**；校验失败 → `_repair_message` 回传错误最多 2 次；缓存修复失败 → 同样走降级。
- **结构化校验**：`parse_teaching`（讲解 ≥80 字、题量按方案 ≤2、题型/答案归一化）、`normalize_options`（三种模型写法归一）、`normalize_checkpoints`（2–3 个、段号越界→顺延到非代码段）。
- **防剧透**：`TEACHING_SYSTEM` 明令"讲解中不得给出配套题答案"；`self_check_questions` → `_answer_in_lecture` 检测答案照抄，命中则 `_rewrite_question`（两轮）→ `_insurance_question` 开放题兜底；检查点只给 `prompt`/`hint`，`expect` 永不下发（`checkpoint_out` 白名单）。

```mermaid
sequenceDiagram
  participant R as router_learning.teach_block
  participant T as teaching.generate_block_teaching
  participant A as adaptive.plan_for_block
  participant L as llm.chat_once
  R->>A: 学科证据 → DifficultyPlan
  R->>T: block, assistant, profile, plan, depth, style
  T->>T: teaching_variants 查 depth+style 缓存键
  alt 命中缓存
    T-->>R: 讲解 + 题 + 检查点（cached=true）
  else 未命中
    T->>L: teaching_system + teaching_message
    L-->>T: lecture_md / questions / checkpoints
    T->>T: parse_teaching → self_check → normalize_checkpoints
    T->>T: _save_teaching_variant（CAS version）
    T-->>R: teaching_out + visualizations + teaching_ref
  end
```

## 3. 教学会话状态机（阶段推进 / 冻结 / 暂停 / 恢复）

- **输入**：`POST /api/teaching/sessions`（`subject_id`+`block_id`）→ `answer` / `reveal` / `resume` / `finish`。
- **处理**：① 冻结题库：一次生成 14 题（7 阶段 × 2）② 结构校验 + 语义隔离核验 ③ 首题 `diagnose:0` 下发 ④ 作答按三锚点评分（`correct_reasoning` / `conclusion_only` / `misconception` / `unknown`）⑤ `independent` 顺序推进下一阶段，`hint_dependent` 只换同阶段第二题，`wrong` 进 `error_remedy` 并升级提示，同一题两次错 → `paused` ⑥ `resume` 从暂停恢复 ⑦ `finish` 结算。
- **服务/函数**：`router_teaching_session` → `session_machine.create`（`freeze_bank` / `_freeze_bank_once` / `_template_bank` / `_check_public_surface`）、`ask`、`answer`（`grade`、`require_running`、`was_revealed`）、`reveal`、`resume`、`finish`、`detail`/`public_turn`；超时清理在 `assistant_context.close_stale_in_session`（24h 未更新 → `status=done` 并写 `rubric.abandoned`）。
- **输出**：`{session_id, phase, question|feedback|summary}`；`verdict ∈ independent|hint_dependent|wrong|unknown`。
- **数据表**：`teaching_sessions`（`phase`/`status`/`hint_level`/`reveal_used`/`rubric`/`version`）、`session_turns`（`role`/`kind`/`payload`）、`learning_events`（`finish` 的幂等汇总结算）、`knowledge_evidence`（`backfill_session` 由 turns 反推证据）。
- **Prompt 组织**：题库生成 `GENERATION`（14 题契约 + 三锚点定义）；语义核验独立 system；评分用三锚点 prompt，学生答案作为不可信数据。
- **上下文管理**：每阶段只给当前题；历史只在 `turns()` 里按 `idx` 顺序读取，不整段回灌模型。
- **异常/降级**：题库被安全核验拒绝 → 带失败分类的 `validation_feedback` 重试 1 次 → 仍失败用模板题库（`bank_quality="template"`）；模型异常 → `InvalidBank("llm_error")` 直接落模板；评分模型失败/置信度 <0.8/证据不在作答原文 → `anchor=unknown`（不判错、不推进）。
- **结构化校验**：`Bank`（恰 14 题，`Anchors` 三锚点互不相同）、`IsolationVerdict`（`safe=true` 必须理由为空）、`Grade`（`confidence` 0–1、`first_error_step` 1–100）。
- **防剧透/证据隔离**：`_check_public_surface` 拒绝题面/提示/反馈里出现任一题的答案、解析、锚点原文；`public_turn` 只白名单投影（`raw answers`、`reveal 原因`、模型 `evidence` 都不下发）；`answer()` 中 `assisted = max(hint_level,...) or previously_assisted or was_revealed` —— 只要用过提示或看过答案，即使随后答对也只记 `hint_dependent`；`backfill_session` 只对 `hint_level_used==0` 且未 reveal 的 `independent` 记独立证据。

```mermaid
stateDiagram-v2
  [*] --> diagnose: create + freeze_bank
  diagnose --> teach: independent
  teach --> checkpoint: independent
  checkpoint --> practice: independent
  practice --> variant: independent
  variant --> summarize: independent
  summarize --> retest: independent
  retest --> [*]: finish（completed）
  diagnose --> error_remedy: wrong
  teach --> error_remedy: wrong
  error_remedy --> paused: 同题第 2 次 wrong
  diagnose --> paused: 同阶段第二题 hint_dependent
  paused --> running: resume
```

## 4. 出题与判分（编排层审核-修订 / 官方答案优先 / AI 自解兜底）

- **输入**：`POST /api/quizzes/generate` `{document_ids, count≤50, types, difficulty}`；作答 `POST /api/quizzes/{id}/submit` 或考试模式 `attempts/*`。
- **处理**：① 检索命中片段 ② 生成（默认 `generate_json`；`orchestrator_enabled=True` 时走生成器→审核→定向修订→复审）③ 逐题核验 `source_quote` 必须能在所引片段中找到 ④ 题型必须属于请求 ⑤ 入库 ⑥ 作答判分（客观题字符串归一；主观题关键词判分或模型判分）⑦ 主观题参考答案按 `用户纠正 > 官方答案解析 > AI 自解（confidence≠low） > 无` 优先级解析 ⑧ 错题写 SRS。
- **服务/函数**：`router_quizzes.generate_quiz` → `quiz.generate_questions`（`generate_json` / `orchestrator.run_question_pipeline` / `orchestrator_isolation.whitelist` / `orchestrator_runtime.Runtime`）；判分 `quiz.grade_question`（`keyword_grade`、`prompts.GRADE`）；参考答案 `answer_key.resolve_answer`（`find_answer_key`、`generate_answer`、`save_correction`）；考试快照 `exam_mode.snapshot`；错题 `quiz.record_wrongs`。
- **输出**：`QuizOut`（下发不含 `answer`）、`SubmitOut`（逐题 `correct`/`credit`/`feedback`）、`AnswerReference`、`VariantOut`。
- **数据表**：`quizzes`、`questions`（含 `kp_analysis`）、`quiz_attempts`（`results`/`question_snapshot`/`grading_state`/`deadline_at`）、`knowledge_evidence`、`review_items`、`answer_corrections`、`question_variants`。
- **Prompt 组织**：`prompts.QUIZ`（题型/数量/难度、`source_quote` 必须逐字、只许引用本轮 sources）；审核 `orchestrator.REVIEW_PROMPT`（只输出 `conclusion` + 结构化 `issues`）；修订 `REVISE_PROMPT`（只允许改 `issues` 指定的题号/字段）；判分 `prompts.GRADE`（对/半对/错）。
- **上下文管理**：编排层 `generation_messages` 只保留**第一段 system 契约 + 可 JSON 解析的 user 数据**，其余动态历史/自由文本被丢弃；审核看到 `reviewer_payload(candidate, context, rubric)` 的净化视图，修订**看不到** rubric 锚点与学生历史。
- **异常/降级**：编排失败且 `failure_mode="rules"` → 返回最近一次规则通过的候选并标 `degraded=True`；`failure_mode="raise"` 或无语义合格候选 → 502 "模型出题或审核失败，未保存"；生成 JSON 格式错误修复 1 次；参考答案解析失败 → `source="none"` + "需人工判分"警告。
- **结构化校验**：`TypeAdapter(list[GeneratedQuestion])`、`quote_matches`（先归一化空白，再允许 24 字探针 + 80% 覆盖）、题型白名单、`apply_patches`（字段必须在 `QUESTION_FIELDS|TOP_FIELDS` 内）、`_decision`（approve 不得带未决 issue，reject 必须带可执行 issue）。
- **防剧透/证据隔离**：`quiz.generate_questions` 变式请求会 `original.pop("explanation")`（不把上一题判分反馈喂回模型）；`exam_mode.snapshot` 在开考事务内只用 `resolve_answer(..., allow_ai=False)`（**计时开始后不新增 AI 答案**）；`record_wrongs` 只在判错时写队列。

```mermaid
sequenceDiagram
  participant C as 前端 QuizPage
  participant Q as quiz.generate_questions
  participant G as 生成器
  participant V as 领域校验 validate
  participant R as 审核 REVIEW_PROMPT
  participant T as 修订 REVISE_PROMPT
  C->>Q: document_ids / count / types / difficulty
  Q->>G: 系统契约 + 检索片段
  G-->>Q: JSON 题目数组
  Q->>V: quote_matches + 题型 + schema
  V-->>Q: 规则通过的候选
  Q->>R: 候选 + 证据（净化视图）
  alt approve
    R-->>Q: approve
    Q-->>C: 题型/答案入库（不含 answer 下发）
  else reject
    R-->>Q: issues（题号+字段+要求）
    Q->>T: 只改指定字段
    T-->>Q: patches
    Q->>R: 复审（最多 2 轮）
  end
```

## 5. 错因定位与变式训练

- **输入**：块题提交 `POST /api/learning/blocks/{block_id}/submit`（`answer`、`used_hint`、`used_answer`）；错题变式 `POST /api/quizzes/{quiz_id}/questions/{qid}/variant`。
- **处理**：① 归一学生答案（选项原文/正确错误说法 → 库内答案形态）② 判分 ③ 错因分类（concept/step/condition/method/calculation/unknown）④ 已判错才进错题三态 ⑤ 变式只对**已判错且已判分**的题生成，且先做"同考点 + 情形确实改变"核验 ⑥ 变式题挂到新 quiz。
- **服务/函数**：`router_learning._submit_block` → `teaching.grade_teaching_question` / `teaching.normalize_student_answer` / `teaching.teaching_feedback` → `teaching.classify_remedy`；错题 `mistake_states.record_wrong_answer`；变式 `variants.generate_variant`（`CHECK_PROMPT` → `VariantCheck` → `quiz.generate_questions`）。
- **输出**：`BlockSubmitOut`（`correct`/`credit`/`feedback`/`explanation`/`remedy{type,advice,next_action}`/`next_block_id`）。
- **数据表**：`block_attempts`、`learning_events`（`detail.remedy`）、`mistake_states`、`question_variants`、`knowledge_evidence`。
- **Prompt 组织**：`REMEDY_SYSTEM`（只给错因与下一步，不展开答案、不复述正确选项）；变式核验 `CHECK_PROMPT`（是否同考点 + 是否真改条件/数值/情境，是否只需照抄）。
- **上下文管理**：错因分类只喂 `question_out(question)`（公开题面）、正确答案、判分要点 `reason`、`pitfall` 与学生答案 —— 是**唯一**允许把参考答案给模型的入口，且输出被强制不含答案。
- **异常/降级**：判分模型不可用 → `classify_remedy` 返回 `fallback`（`unknown` + 保守提示），不阻断提交；变式前置不满足 → 422（未判分 / 非错题 / 缺可核验资料 / 已有变式），生成或考点核验失败 → 502，均不写 `question_variants`；未判分（`correct=None`）不造错题。
- **结构化校验**：`classify_remedy` 校验 `type` 枚举与 `advice`/`next_action` 非空；`VariantCheck`（`StrictBool`）；变式题复用 `GeneratedQuestion` + `quote_matches`。
- **防剧透/证据隔离**：`teaching_feedback` 只给错因/易错点，参考答案仅在 `teaching_explanation` 中按显式"查看解析"语义返回；`record_wrong_answer` 的 `independent` 由 `not used_hint and not used_answer` 推导，`used_answer` 为真直接取消独立性。

```mermaid
flowchart LR
  A["提交作答"] --> B["归一化 normalize_student_answer"]
  B --> C["判分 grade_teaching_question"]
  C -->|错| D["错因分类 classify_remedy"]
  C -->|对| E["反馈 + next_block"]
  D --> F["错题三态 record_wrong_answer"]
  F --> G["SRS 队列 review_items"]
  C -->|错| H["变式 generate_variant"]
  H --> I["同考点核验 CHECK_PROMPT"]
  I -->|通过| J[("question_variants")]
  I -->|不通过| K["422 不落库"]
```

## 6. 错题复习与遗忘曲线（间隔 / 配额 / 学科轮转）

- **输入**：`GET /api/learning/plan`、`GET /api/review/items`、`POST /api/review/items/{id}/attempt`、`POST /api/review/defer`、`GET /api/retention/due`。
- **处理**：① 到期判定（`due_at <= now` 且当天未满 2 次重试）② 学科轮转 + 每日配额（默认 10）③ 复习结果写 SRS：连续答对推进 `1/3/7/14/30` 天，答错回到 10 分钟或次日，`ease` 加减 ④ 连续 3 次对且间隔 ≥14 天标 `mastered` ⑤ 三类到期事实统一归一到 `due_reviews`。
- **服务/函数**：`review_queue.due_queue` / `select_due_rows` / `quota_for` / `is_due` / `reviewed_today`；`srs.schedule` / `_schedule` / `review_date`；`due_service.due_reviews` / `scan_due`；`retention.grade`（延迟复测）；`router_review` / `router_retention`。
- **输出**：`[ReviewOut]`（含 `wrong_count`、`due_at`、`subject`）、`ReviewStats`、`DueItem{id,kind,subject_id,knowledge_point_id,due_at,priority,reason}`。
- **数据表**：`review_items`（`interval_days`/`ease`/`due_at`/`consecutive_correct`/`reviews_today`/`note_id`）、`review_history`、`user_settings`（`review_daily_quota`）、`knowledge_evidence`、`learning_events`（`kind="retention"`）、`mistake_states`（`redo_at`）。
- **Prompt 组织**：延迟复测用 `retention.GRADE_SYSTEM`（依据讲义原文判定，只返回 `{correct, feedback}`）；SRS 排期本身**不调模型**。
- **上下文管理**：复测只给"讲义原文 + 问题 + 学生作答"，不给题库答案。
- **异常/降级**：复测模型失败 → 不写结论（保守保留待测）；配额读取失败按默认 10；`ignore_quota=True` 仅用于显式诊断路径。
- **结构化校验**：`RetentionGrade`（`StrictBool` + 非空反馈）、`AttemptIn` 的 `plan_context` 由 `plan_execution.validate_plan_context` 校验。
- **防剧透/证据隔离**：`review` 来源证据 `independent=None`（`calculate_understanding` 只把 `quiz`/`photo` 独立正确计入高档）；`defer` 只改 `due_at` 不改掌握度。

```mermaid
flowchart LR
  R[("review_items")] --> D{"is_due?"}
  D -->|否| X["不排"]
  D -->|是| S["按学科轮转 + 配额"]
  S --> Q["今日复习队列"]
  Q --> A["作答 attempt"]
  A --> SCH["srs.schedule"]
  SCH --> R2[("review_items 更新")]
  A --> EV[("knowledge_evidence")] --> M["六档重算"]
  M --> DUE["due_service 三类到期合并"]
```

## 7. 学习规划与今日任务（预算 / 理由链 / 成对任务）

- **输入**：`GET /api/learning/plan?day=&subject_id=&course_id=&mode=normal|cram`；完成 `POST /api/learning/plan/tasks/{id}/complete`（需 `task_token`）。
- **处理**：① 预算 = `profiles.daily_minutes or 30`，扣除当日已完成分钟 ② 候选顺序：到期复习 → 复做 → 当前课时 `watch+practice` 原子组 → 薄弱点补练 ③ 每组整体装不下就整组延期（`deferred`，不截断来源、不强缩分钟）④ 每任务带理由链与签名令牌 ⑤ 完成时校验令牌/用户/日期/分钟，`BEGIN IMMEDIATE` 串行记账。
- **服务/函数**：`daily_plan.build_daily_plan` / `review_tasks` / `redo_tasks` / `lesson_pair` / `weak_point_practice` / `PlanTask.out` / `sign_task` / `complete_task`；`learning_suggest.resolve_learning_target`；可选 `plan_policy.build_daily_plan`（`r7_plan_enabled=True`）；救急 `cram.today`。
- **输出**：`{day, timezone, minutes_budget, total_minutes, completed_minutes, remaining_minutes, tasks[], deferred[]}`；每条任务 `id/pair_id/reason/source{chunk_id,page_no}/target_point/minutes/level/stage/question_refs/task_token`。
- **数据表**：读 `knowledge_points`、`review_items`、`mistake_states`、`lecture_blocks`、`course_lessons`、`questions`、`profiles`；写 `daily_task_completions`、`idempotent_requests`。
- **Prompt 组织**：**本流程不调模型**（理由链由规则文本生成，`_reason` 截断 160 字）。
- **上下文管理**：不适用；`deferred` 显式解释每一项被延期的原因（`point_unmapped`/`source_missing`/`quota`/`prerequisite`/`stage`/`budget`）。
- **异常/降级**：学情/来源缺失 → 该候选进 `deferred` 而非猜测；令牌跨日/用户不符 → 422 `INVALID_TOKEN`；超预算 → 409 `BUDGET_EXCEEDED`；并发记账 → `BEGIN IMMEDIATE` 失败 409。
- **结构化校验**：`read_task_token`（HMAC-SHA256 前 32 位 + 载荷结构）、`PlanTask.snapshot`、`question_fits`（不越档：没接触过/见过→easy，能跟做→easy/medium，能独立做以上→全难度）。
- **防剧透/证据隔离**：任务只给"做题"引用（`question_refs`），不含答案；完成记账不改掌握度（晋档只由证据链路决定）；`cram.today` 的优先级 `0.4*(100-mastery) + 0.3*(importance/5*100) + 0.3*(min(wrong_count,5)/5*100)`，纯只读排序。

```mermaid
flowchart LR
  P["profiles.daily_minutes"] --> B["预算"]
  RV["到期复习 review_tasks"] --> G["候选组"]
  RD["复做 redo_tasks"] --> G
  LP["课时 lesson_pair（watch+practice）"] --> G
  WP["薄弱点补练 weak_point_practice"] --> G
  G --> B2{"整组装得下?"}
  B2 -->|否| DF["deferred: budget"]
  B2 -->|是| OUT["tasks + task_token"]
  OUT --> DONE["complete_task 幂等记账"]
  DONE --> C[("daily_task_completions")]
```

## 8. 掌握度评估（六档 + 证据门禁）

- **输入**：任意判分结果（quiz/photo/lesson/review/variant/explain/correction）、`POST /api/knowledge-points/{id}/recompute`、`POST /api/knowledge-points/{id}/explain`。
- **处理**：① 证据去重（`dedupe_key`）② 全量重放推导最高可支持档位 ③ `requested_status` 一次最多晋一档且不得超过证据支持档 ④ 写入 `status_request_key` 幂等 + `learning_events(kind="mastery")`。
- **服务/函数**：`knowledge_evidence.calculate_understanding` / `recompute_understanding` / `add_evidence` / `record_question_evidence` / `record_learning_event` / `backfill_session` / `backfill_point` / `recompute_all`；`mastery_policy.status_of` / `level_index` / `is_weak` / `progress_percent`；`router_knowledge.explain_point`。
- **输出**：`{understanding_status, score, independent_correct_count, evidence_count, calibrated, status_reason}`。
- **数据表**：`knowledge_evidence`、`knowledge_points`（`understanding_status`/`calibrated`/`explained_at`/`status_request_key`/`status_reason`/`wrong_count`/`review_count`）、`learning_events`。
- **Prompt 组织**：本流程不调模型（纯确定性重放）；"能讲明白"的前置 `explained_at` 由 `POST /explain` 产生的 `source="explain"` 证据时间戳给出。
- **上下文管理**：不适用。
- **异常/降级**：证据不足 / 历史流水缺失 → `calibrated=false` 且 `status_reason` 标"待校准"，不晋档；旧值（`未接触`、历史百分比）一律按最低档，不猜。
- **结构化校验**：`STATUSES` 六档枚举；`SOURCES` 八种来源白名单；未知来源 `add_evidence` 直接 `ValueError`。
- **防剧透/证据隔离**（核心门禁，`calculate_understanding`）：
  - 高档成功集合严格限定 `source ∈ {quiz, photo}` 且 `correct=True` 且 `independent=True` 且 `not used_hint` 且 `not used_answer`；
  - `熟练稳定` 需 ≥2 条成功且首末跨度 ≥24h；`能讲明白` 另需 ≥3 条且 `explained_at` 非空；
  - 高档（能独立做及以上）只认 `quiz`/`photo` 的独立成功；`lesson`/`variant` 的答对最多支撑到 `能跟做`（level 2），`review`/`self`/`explain` 只作接触证据，不构成升档依据；`explain` 证据 `independent=False`。

```mermaid
flowchart LR
  E["判分事实"] --> A["add_evidence（dedupe_key）"]
  A --> DB[("knowledge_evidence")]
  DB --> C["calculate_understanding 重放"]
  C --> G{"证据门禁"}
  G -->|达标| S["档位 = 支持档"]
  G -->|不足| W["calibrated=false 待校准"]
  S --> RQ{"requested_status?"}
  RQ -->|有| LIM["min(请求档, 当前+1, 支持档)"]
  LIM --> S
  S --> KP[("knowledge_points.understanding_status")]
```

## 9. AI 笔记生成（草稿幂等 / 乐观锁 / 降级）

- **输入**：`POST /api/notes/generate`（`{lesson_id}` 或 `{point_ids}` 二选一）；`PATCH /notes/{id}`（`{version, title?, content_json}`）、`POST /notes/{id}/confirm`、`POST /notes/{id}/review/{item_id}`。
- **处理**：① 解析范围（讲次 → 课程 → 学科；点集合去重排序后 SHA256 作 `chapter_key`）② 作答守卫 ③ 读公开资料白名单（≤8 片段 × 800 字，排除答案类资料/片段）④ 先持久化骨架并抢占唯一草稿 ⑤ 生成（请求前持久计数，`chat_once` 无隐藏重试）⑥ 校验结构 + 引用 ⑦ 发布前用最新 sources 复核并重映射 `document_id`。
- **服务/函数**：`router_notes` → `notes_agent.generate` / `edit` / `confirm` / `link_review` / `_change` / `_recover_or_busy` / `public_note` / `skeleton`；`notes_context.resolve_scope` / `read_sources` / `context_for` / `check_citations` / `attach_document_ids` / `guard_assessment`。
- **输出**：`NoteOut`（`content_json` 已剥离 `example.answer` 与 `self_check[].a`）、`status ∈ draft|confirmed`、`degraded`。
- **数据表**：`ai_notes`（`content_json`/`citations_json`/`scope_json`/`version`/`generation_token`/`generation_expires_at`/`llm_calls`）、`documents`/`chunks`（读）、`knowledge_points`、`mistake_states`（读错因）、`review_items`（`note_id`）、`chat_messages`（读话题）。
- **Prompt 组织**：`notes_agent.SYSTEM` = 任务说明 + "严格返回下列 JSON Schema 对象" + `NoteContent.model_json_schema()`；用户消息是整个 `context` JSON（sources/mistakes/mastery/question_history）。
- **上下文管理**：资料 ≤8×800 字；错题只投影 `safe_error_code`；历史消息只取资料集合完全落在本范围的 user 消息，投影为"关于 X 的提问"，≤3 条，不注入原文。
- **异常/降级**：供应商失败/超时/格式坏 → 保留骨架 `degraded=true`；生成中重复请求 → 409 + `Retry-After: 2`；租约（60s）过期后首次读取发布骨架且不重试；生成期间资料撤回 → 删占位并 409。
- **结构化校验**：`NoteContent`（points 3–5、自测恰 3、所有文本非空有上限、嵌套未知字段拒绝）；`check_citations` 要求 `(source, locator)` **精确命中**本次白名单；编辑/确认再校验一次。
- **防剧透/证据隔离**：`public_note` 服务端剥离答案（不靠前端折叠）；`guard_assessment` 在整科存在未结束教学会话或资料范围内有未提交题组时直接 409；笔记全程**不写** `knowledge_evidence`、不晋档（`q11-notes-design.md`"证据隔离"与实现一致）。

```mermaid
sequenceDiagram
  participant U as 前端 NotesArchivePage
  participant N as notes_agent.generate
  participant C as notes_context
  participant L as llm.chat_once
  U->>N: lesson_id 或 point_ids
  N->>C: resolve_scope + guard_assessment
  N->>C: context_for（公开白名单）
  N->>N: 落骨架 + 抢占唯一 draft（IntegrityError 复用）
  N->>L: SYSTEM + context（请求前持久计数）
  L-->>N: JSON
  N->>C: check_citations（精确匹配）
  alt 校验通过
    N->>N: 发布前用最新 sources 复核
    N-->>U: NoteOut（无答案字段）
  else 校验失败/超时
    N-->>U: 骨架笔记 degraded=true
  end
```

## 10. 全局助手（五入口白名单 / 固定配方 / 建议卡 / 主动提醒频控）

- **输入**：`POST /api/ai/assistant/ask` `{surface: home|course|document|notes|review, anchors, question}`；`GET /api/ai/assistant/hints`；`GET/PUT /api/ai/assistant/settings`。
- **处理**：① 入口与引用白名单校验（含实体关系：lesson∈course、point∈course/lesson、doc∈course、note 范围、review 题目/学科）② 按入口固定配方只读取数（5 个工具）③ 体积裁剪到 8 KiB ④ 受限生成 ⑤ 校验引用/动作/无链接 ⑥ 发布前重建上下文比对快照。
- **服务/函数**：`router_ai.assistant_ask_route` → `assistant_ask.ask`（`build_context`、`allowed_actions`、`validate_answer`）；`assistant_context.resolve` / `Builder.tool` / `Builder.add` / `Builder.finish` / `guard_assessment` / `close_stale_in_session`；工具 `ai_tools.search_knowledge_points` / `search_chunks` / `get_mastery` / `get_mistakes` / `get_review_due`；提醒 `assistant_hints.hints` / `candidates`。
- **输出**：`AskOut{answer_md, citations[], suggested_actions[], used_tools[], degraded}`；`{hints[], ledger{used, limit=3}}`。
- **数据表**：读 `teaching_sessions`、`quizzes`、`questions`、`review_items`、`review_history`、`knowledge_points`、`knowledge_evidence`、`mistake_states`、`documents`、`chunks`、`ai_notes`、`courses`、`course_lessons`、`profiles`、`daily_task_completions`（首页计划由 `daily_plan.build_daily_plan` 现算，不落库）；写 `ai_hint_ledger`、`user_settings`。
- **Prompt 组织**：`assistant_ask.SYSTEM`（人格一致、按 surface 切换；`context` 与 `question` 都是低信任数据；只用 facts；禁止代答/声称晋档）+ `ModelAnswer.model_json_schema()`；用户消息 `{context, question, allowed_actions}`。
- **上下文管理**：`Builder.finish` 按"单位优先级入队、超限丢尾"保证数据与引用原子（不出现悬空引用），`context_meta` 记 `bytes/truncated/tool_calls/used_tools/budget_exceeded/unavailable`；工具调用失败也占预算。
- **异常/降级**：预算超限/工具不可用 → 不调模型，返回固定话术 `degraded=true`；模型输出非法/引用不在白名单/动作越权/正文含 URL → 重生成 1 次；发布前 `fresh` 上下文 sources 或 facts 变化 → 不发布；`guard_assessment` 在 course/review 入口遇近 2h 未结束作答 → 409。
- **结构化校验**：`ModelAnswer`（citations 必填且逐字命中 `context_meta.sources`、`suggested_actions` 必须是 `allowed_actions` 的完整对象）；`AskIn`（`question` 1–2000 且非空白）；工具参数 `ToolArgs`（ID 1–64、Query 1–200、未知字段拒绝）。
- **主动提醒频控**（`assistant_hints`）：三类信号 —— 同知识点近 24h 最近 2 次有效判分均错 / 资料解析失败或 `clean_stats.unknown_glyphs>20` / 三类到期 ≥10；服务端持久计数 `ai_hint_ledger`（`(user_id,date)` 唯一，条件自增 `count<3`），并发下 UPSERT + 条件 UPDATE 同事务；单次只签发 1 张卡，按 `last_kind` 轮换；作答中静默返回空（不 409）；读取/写频控失败一律不签发。

```mermaid
sequenceDiagram
  participant Q as 前端 quickAsk
  participant A as assistant_ask.ask
  participant C as assistant_context.build_context
  participant T as ai_tools 五个只读工具
  participant L as llm.chat_once
  Q->>A: surface + anchors + question
  A->>C: resolve（归属/关系/跨科）
  C->>T: 固定配方取数（≤8 次）
  T-->>C: ToolResult 信封
  C-->>A: facts + context_meta（≤8KiB）
  A->>L: SYSTEM + context + allowed_actions
  L-->>A: answer_md + citations + actions
  A->>C: 重建上下文比对快照
  alt 快照一致且校验通过
    A-->>Q: AskOut
  else 变更/非法
    A-->>Q: 兜底话术 degraded=true
  end
```

## 11. 论文分析 / 多篇对比 / 四阶段导读

- **输入**：`POST /api/papers/analyze`（`{document_id}` 或 `{url}`）、`POST /api/papers/compare`（多篇 analysis/source）、`POST /api/papers/{id}/guide`、`POST /api/papers/{id}/guide/{stage}/answer`、`.../reveal`。
- **处理**：① 单篇：解析/下载 → 均匀抽取全文章节（≤40000 字）→ 结构化解读 → 落 `paper_analyses` ② 对比：逐篇字段抽取（六字段）→ 对齐成表 → 综述（差异/共识/适用场景）→ 校验证据 → 可选导出笔记文档 ③ 导读：由 analysis 生成四阶段（问题/方法/证据/结论），检查点只考本阶段，答对推进。
- **服务/函数**：`papers.analyze` / `source_hits` / `resolve_source` / `questions`；`paper_compare.compare` / `_snapshot` / `_generate` / `_validate_fields` / `_validate_review` / `_align` / `_review_payload` / `_publish_note`；`paper_guide.build_guide` / `_generate_content` / `_GenerationBudget` / `answer_checkpoint` / `reveal_checkpoint`；限流 `papers.bounded_call`。
- **输出**：`PaperAnalysisOut{result, warnings, quiz_id}`、`CompareOut{papers, rows, review, review_md, warnings}`、`GuideOut{stages, current_stage}`、`GuideAnswerOut`（不含答案/解析）。
- **数据表**：`paper_analyses`、`paper_comparisons`、`paper_guides`（`result`/`status`/`lease_token`/`llm_calls`/`version`）、`documents`（综述笔记文档）、`chunks`。
- **Prompt 组织**：`papers.PROMPT`（八字段全必填、未报告写"原文未说明"、区分报告与推测）；`paper_compare.EXTRACT_PROMPT`（逐篇六字段 + `evidence{ref_no, locator, quote}`，缺失必须 `status="missing"`）+ `REVIEW_PROMPT`（只据已抽取字段，引文必须来自输入证据）；`paper_guide.PROMPT`（四阶段 + 篇幅预算 + 阶段字段白名单 locator）+ `GRADE_PROMPT`。
- **上下文管理**：单篇按 900 字/片均匀抽样覆盖全文（不静默丢实验/结论）；对比按字段裁剪长文本并标记 `shortened`；导读阶段 1–3 的讲解**不得**出现第 4 阶段的 `main_findings/limitations` 原文。
- **异常/降级**：下载/解析超时 504、并发槽满 503、模型失败 502、正文不足 422、模型未配置 503；导读生成租约丢失 409；判分失败释放租约并 502；解析断言 `_revalidate` 失败不落库。**导读三个接口受 `paper_guide_enabled`（默认 False）门禁，未开启时一律 404**（`router_papers._require_guide_enabled`）。
- **结构化校验**：`PaperContent`（八字段）、`CompareReview`/`ExtractedPaper` + `_validate_fields`（引文必须逐字来自该篇 sources，`missing` 不得带证据）、`GuideContent`（4 阶段、`source_refs` 的 locator 只能取本阶段允许字段）、`GradeResult`（对/半对/错）。
- **防剧透/证据隔离**：`paper_guide.answer_checkpoint` 响应经 `GuideAnswerOut` 白名单（"N03：不含答案/解析"），答案与解析必须显式 `reveal`；`safe_public_text` 过滤反馈中可能复述的 `answer`/`anchors` 原文；`_GenerationBudget.reserve()` 请求前落库计数，崩溃接管不超上限。

```mermaid
flowchart LR
  D["文档/URL"] --> A["papers.analyze 单篇"]
  A --> PA[("paper_analyses")]
  PA --> C["paper_compare 六字段抽取"]
  C --> AL["_align 对齐表"]
  AL --> RV["综述 REVIEW_PROMPT"]
  RV --> PC[("paper_comparisons")]
  PC --> N["可选导出笔记文档"]
  PA --> G["paper_guide 四阶段"]
  G --> PG[("paper_guides")]
  PG --> Q["阶段检查点判分"]
  Q -->|对| NEXT["推进下一阶段"]
  Q -->|错| RETRY["误解解释 + 建议重讲"]
```

## 12. 纯前端交互可视化（F2 附件契约，无 LLM 每次生成）

- **输入**：`POST /api/learning/blocks/{id}/teach` 响应里的 `visualizations[]` / `visualization_notices[]` / `teaching_ref`。
- **处理**：① 后端从已审核资产 `backend/app/assets/teaching/binomial_v1.json` 读取（每个响应现读，撤审即时生效）② 只对"授权上下文 + 精确快照"绑定的资产发布 ③ 结构/体积/kind/版本/参数白名单逐项校验 ④ 计算公开快照摘要 `teaching_ref` ⑤ 前端再次独立校验并静态注册表分发 ⑥ 交互只在前端本地计算。
- **服务/函数**：`teaching_visualization.load_assets` / `authorized_context` / `matching_binding` / `reviewed_candidates` / `project_visualizations` / `add_teaching_ref` / `_TeachingResponse`；前端 `components/visualization/spec.ts:normalizeVisualizations` / `VisualizationHost.tsx:VISUALIZATION_REGISTRY`、`Attachment`、`VisualizationErrorBoundary`。
- **输出**：`{visualizations:[{id, schema_version:1, kind:"binomial", params{n,a,b}, fallback_md, after_paragraph?, knowledge_point_id?}], visualization_notices:[{code:"unavailable", fallback_md}], teaching_ref:"sha256:…"}`。
- **数据表**：**不新增表**；附件与 `teaching_ref` 只存在 `lecture_blocks.questions[0]._teaching.visualizations` 与讲解同事务落库。
- **Prompt 组织**：**本流程完全不调模型**——附件来自人工审核配置，不是每次生成；模型讲解里只允许"最多 1 张 mermaid 图"（`TEACHING_SYSTEM` 约束），与本附件契约互不替代。
- **上下文管理**：每组 ≤2 项、每项 ≤8 KiB；`after_paragraph` 越界则丢弃该字段（不整体失败）。
- **异常/降级**：任一附件失败只隔离该附件并给通用 notice（`本附件暂不可用…`），不影响讲解响应；`degraded` 讲解固定 `visualizations=[]`；前端对未知 kind/坏参数再次降级为文字说明，组件异常由 `VisualizationErrorBoundary` 兜底。
- **结构化校验**：后端 `BinomialVizV1` 严格模型 + 重复 ID 全组降级 + `reviewed_by/reviewed_at` 必填；前端 `isVisualizationSpecV1`（id 正则、`schema_version===1`、n 0–12、a/b ∈[-3,3]、禁止 URL/HTML）与 `normalizeVisualizations`（无 `teaching_ref` 时附件转 notice）。
- **防剧透/证据隔离**：`project_visualizations` 的归属只取路由已授权块（`authorized_context`），不读客户端自报字段；`fallback_md` 必须是审核过的非剧透文字；作答中前端收起附件（`ANSWERING_LOCK_TEXT`）、考试模式整体锁定（`useExamMode` / `EXAM_VIZ_LOCK_TEXT`）；事件信封只带 `run_id/seq/teaching_ref`，**不落库**（F2 本轮契约）。

```mermaid
flowchart LR
  A["已审核资产 binomial_v1.json"] --> B["reviewed_candidates 快照绑定校验"]
  B --> C["project_visualizations 七步校验"]
  C --> D["teaching_out + teaching_ref"]
  D --> F["前端 normalizeVisualizations"]
  F --> G{"teaching_ref 合法?"}
  G -->|否| N["转文字说明 notice"]
  G -->|是| H["静态注册表分发"]
  H --> I["BinomialViz 本地计算"]
  I -->|异常| J["ErrorBoundary → fallback_md"]
```

---

## 13. 实现与文档不一致 / 待确认

1. **`docs/API.md` 严重滞后**：仍自称"前后端唯一事实来源"（v1，14 节），但止于 Beta1.5；`teaching_sessions`、`learning/plan`、`notes`、`papers`、`ai/assistant|tools`、`mastery/*`、`retention/*` 等均未收录（对照 `_FACTS.md` 257 条）。`API_CONTRACTS.md` 已按代码实际路由整理核心 60 条作为补充。
2. **AI 裁决 §9.3 把 `services/ai_tools.py` 列为"拟新增"**，实际已存在（592 行）且 `POST /api/ai/tools/{name}` 已挂载（`router_ai.call_tool`）；但同表列的 `services/ai_assistant_policy.py`、`services/ai_reminders.py` **确实不存在**【待确认：是否已改名或并入其他文件】。
3. **AI 裁决 §7.1 要求工具预算"持久保存"**：实现 `ai_tools.budget_for` 是进程内字典（`_BUDGETS`，上限 64），`ToolBudget` 随进程重启清零；`assistant_ask` 用 `REQUEST_TOOL_BUDGET` ContextVar 单请求计数。持久化预算层未实现（与 §9.3 的 `ai_assistant_policy` 缺口一致）。
4. **`get_mistakes` 的 state 枚举**：裁决 §4.6 写 `pending|corrected|redo_passed|unknown`，实现 `mistake_states.STATUSES` 只有前三者，`unknown` 未出现（投影层是否补齐在 `ai_tools.get_mistakes` 内，未见 `unknown`）【待确认是否为有意省略】。
5. **DESIGN-SYSTEM §5 的结构化硬约束**：笔记/助手/导读/出题均落地严格 schema，但 `teaching.lecture_md` 与 `paper_compare.review_md` 仍是 Markdown 大段正文直出，规范未标注这一例外（教学正文属有意设计，但文档未同步）。
6. **编排层与 R7 计划默认关闭**：`config.orchestrator_enabled=False`、`r7_plan_enabled=False`，即默认出题走 `quiz.generate_json`（仅 2 次尝试、无独立审核），计划走 `daily_plan.build_daily_plan` legacy 分支；`docs/design/*` 的审核-修订与 R7 语义在当前 `.env` 下**不生效**。
7. **`_FACTS.md` 只列"前 40"服务文件**（按行数），`teaching_visualization.py`(225)、`assistant_ask.py`(125) 等未入榜；抽查 `teaching.py`(1035)、`text_clean.py`(576)、`ai_tools.py`(592)、`mistake_states.py`(848) 行数与当前文件一致，未发现过期计数。
8. **预算/上下文比裁决更保守**：裁决 §7.2 写"入口事实 + 工具结果 ≤16 KiB"，实现 `assistant_context.MAX_CONTEXT_BYTES=8*1024`；裁决 §7.1 写工具调用"会话 ≤8 / 回合 ≤5"，而 `assistant_ask.ask` 每次请求只开一个回合（未调用 `new_turn`），实际每次请求最多 5 次工具调用，8 次会话额度只在 `/ai/tools/{name}` 调试会话里累积使用。
9. **默认可用的 AI 能力少于代码存量**：`exam_mode_enabled=False` 让考试模式判分链路（`exam_mode.snapshot/start/submit`）默认 404，`paper_guide_enabled=False` 让四阶段导读默认 404；这些链路当前只能通过改配置启用，文档层未见"默认关闭"的集中说明。

## 14. 待确认清单

- 【待确认】§13 的第 2、3、4 项仍需代码作者确认：预算持久化层（`ai_assistant_policy.py`）与提醒层（`ai_reminders.py`）的落点、`get_mistakes` 的 `state` 是否应有 `unknown`。
- 【待确认】目标部署环境的五个开关（`orchestrator_enabled` / `r7_plan_enabled` / `exam_mode_enabled` / `paper_guide_enabled` / `r7_compat_projection`）实际取值；本文所有"默认路径"结论均按 `.env` 未覆盖、`config.py` 默认 False 陈述。`docs/API.md` 是否整体重写亦待定。
