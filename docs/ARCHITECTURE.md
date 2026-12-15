# 后端架构盘点（S0）

### 小测验考试模式（2026-11-15，后端；未部署）

教域 `exam_mode` 复用 QuizAttempt：开考即持久草稿，SQLite 写锁后采样 UTC，草稿 revision CAS；同用户部分唯一索引保证最多一场，开考/草稿/交卷沿用幂等请求表。 `mode/time_limit_seconds/started_at/submitted_mode/timeout_unanswered/draft_json/judging_token/version` 及状态、冻结题集、判分租约、揭示时间为新增列。`exam_migration` 幂等 ALTER，必要时事务重建 score/submitted_at 可空性；旧 ID/分数/JSON/时间逐字保留，不推断旧卷活动类型。 启动迁移失败阻断启动；正式库应先一致备份并在独占窗口部署，本批不操作运行库或 8000。

`EXAM_MODE_ENABLED=false` 默认关闭新开考/估时（404），不阻止既有考试恢复/交卷。 开关开启后新 `/quizzes/generate` 为 summative，准备响应只含元数据；课程/变式入口保持原语义。 旧 standalone quiz 经显式 start 升为 summative，此后旧 submit 返回409；随堂测/变式禁止 start。 `routers/teaching/quizzes` 增加 estimate、attempts/start、attempts/current、attempts/{id} GET/PATCH、 submit、reconcile 与全局 attempts/active。start 输入 mode=normal|strict、可选 time_limit_seconds； 也支持 timing_choice 三选一。strict 必须给1–86400整数秒；normal 无秒数使用建议，无 deadline。 建议依据由 `exam_projection` 按实际题型/难度计算，含600秒缓冲及规则版本。

截止为 `started_at+time_limit_seconds`，`now>=deadline` 后任何 attempt 读写均以已确认草稿封卷，忽略迟到答案；GET 只做轻量封卷，不调用模型。提交前保存/最终答案必须带 draft_revision，冲突409。 封卷先提交，`exam_grading` 再以可接管租约和 token fencing 判分；失败返回202且保留不可变答案， 显式 reconcile 重试待判题，不重判已判题。未答/pending 不写证据或错题，正确率分母仅已答已判题。 每次最多处理5道待判题；主观题开考时仅冻结已有官方/用户参考，没有可靠参考则保持pending， 不在考试中生成新参考或用学生答案反推评分依据；模型/写入失败可恢复，缺参考须重新准备题卷。 证据沿用知域 add_evidence+重算，冻结知识点关联；未知独立性留null，辅助标志累计不能撤销。 knowledge_evidence 回放同样排除进行中、未答及待判考试，不把未答转成暴露/错误证据。

题面/结果使用 `schemas/exam.py` 与 `exam_projection` 白名单，不包含答案、解析、原文引用或内部笔记。 进行中 GET quiz 不含历史结果；提交结果仍不揭答案；显式 GET answers 或 POST reveal 设置 revealed_at， 仅该接口提供冻结参考答案/解析，kp_analysis 始终不下发。旧 contract_version=0 结果维持兼容语义。 get_db 请求守卫 `exam_guard` 从持久活动考试派生锁，阻止问答/可视化及可泄题辅助入口； 不依赖浏览器开关，软关闭开关也不移除已开考的锁。辅助入口按用户保守拦截；普通随堂作答不建锁。 问答流逐段输出前用新数据库连接复核；已开始的非流式问答返回前也复核。 无请求/停机时只逻辑过期，恢复请求时物理封卷。

受本批只改 backend/ 的边界约束，运维脚本位于 `backend/scripts/close_expired_attempts.py` 和 `backend/scripts/migrate_exam_mode.py`，默认 dry-run；前者 --apply 只封卷不判分，后者 --apply 升级、--apply --reset 在无v1事实时安全回滚；有考试事实则拒绝有损回滚，使用一致备份恢复。
前端接入：根据 server_now/deadline_at 展示计时；保存确认后更新版本；超时/网络恢复调用 reconcile， 202 表示已交卷待判；分别展示未答/待判/错误、完成度和超时未答数；显式揭示后再展示解析。

本批验证（2026-11-15）：`tests/test_exam_mode.py` **41 passed**；`quality_gate.py --fast` **OVERALL PASS**；完整门禁 `QG_PYTEST_WORKERS=4` **3004 passed** （291.23s、5条既有Starlette弃用警告），架构覆盖 **137/137、0 errors**，Ruff/tsc/行数均PASS。ESLint 因仓库无配置明确SKIP。最终日志 `backend/exam-quality-gate.log`、快速日志 `backend/exam-quality-fast.log`；首轮日志 `backend/exam-quality-gate-initial.log` 如实保留FAIL： 2998 passed、1 failed，原因是旧学科迁移测试全局禁用db.inspect误伤助手迁移；故障现限定documents表，原断言保留，另加考试必需迁移故障阻断测试。无生产库迁移、无提交、无8000重启；前端未改。 本轮写入范围仅backend/、后端测试和本文；STATUS及任务台账由Lead收口时更新，PO最终验收待前端接入。

### Q1 单词目标与两阶段会话（2026-11-15，未部署）

新增复域 `models/word_learning.py`，由 models 门面注册五张新表；沿用 create_all 幂等建表， 不改 user_words 旧语义。复域 `routers/review/word_plan` 在 main 中先于动态 words 路由注册； `word_plan` 拥有配额、日分组快照和每周抽测，`word_sessions` 拥有自评/选择题/结算， 通过知域 knowledge_evidence API 写独立作答证据，通过复域 wordbook 写 SRS。 每周随堂测使用独立 word_learning_sessions，不进入通用 Quiz 作答锁，不锁问答/可视化。 输入校验、用户范围、SQLite 写事务与唯一约束保护开始/作答/结算重试；不调用 LLM。 接口、工程默认阈值及前端接入边界见 `docs/design/q1-word-plan-design.md`。

### Q9 全局学习助手后端（2026-11-15，未部署）

既有 `routers/agent/ai` 增加 `POST /ai/assistant/ask`、`GET /ai/assistant/hints`、 `GET/PUT /ai/assistant/settings`；客户端只提交入口、实体引用与问题。 `schemas/assistant.py`（shared）定义严格输入与输出，`assistant_context`（shared） 消费知域 Q10 六档聚合、知域 Q11 公开笔记投影/片段、教域只读计划、shared 工具只读 handler。 `assistant_ask` 调用 `chat_once`（≤2次实际请求）并验证 sources/动作，重新读取版本后才发布。 工具含发布前复核共享请求级 ToolBudget（≤8次、单回合≤5），上下文含元信息≤8KiB。 `assistant_hints` 消费证据只读事实、资域清洗统计、shared 到期事实，不调用LLM或后台任务。 `models/domain_shared.py` 新增 AiHintLedger，扩展 UserSettings.ai_proactive_hints； `db.ensure_assistant_schema` 幂等建表/补列，复合主键+条件更新+CHECK 保证每日最多3次。 助手不写证据、不更改六档、不执行动作、不改变原 quickAsk；存在未结束作答时保守锁定全用户问答。 细节/前端接入/与完整提醒裁决的本批差异见 `docs/design/q9-assistant-design.md`。

> MindNook 3.0 的物理包按协作职责组织，清单保留六域与 shared 的逻辑归属。依据：`docs/PROJECT-CHARTER.md`（教学优先、证据说话、答案隔离）、`docs/STATUS.md`、`docs/audit/plugin-adoption-plan.md`。职责按实际函数、模型读写及调用核实，文件名仅用于定位。

### Wave 4 Step 2 上传归类

`POST /api/documents/upload` 的 PDF、Markdown、TXT、DOCX 和 `POST /api/documents/text` 默认用 `classify` 匹配当前用户的已有学科和章节。唯一明确匹配时自动写入学科，章节作为建议。`auto_classify=false` 跳过归类；`true` 允许本地无法确定时用模型。模型仅收到限量净化文本和该用户的候选，识别为答案的资料仅走本地；已选章节直接保留。沿用模型置信度 ≥0.75 自动填补空归属的旧规则。

同步导入和 `GET /api/documents/{id}` 通过 `classification` 返回学科与章节建议。其 `course_recommendation` 由 `document_scope` 实时匹配同用户同学科的课程与课时，包含 `course_id`、`course_title`、`lesson_id`、`lesson_title`、`confidence`、`reason` 和 `document_id`。课程同分或无命中时返回 null。课程关联只作推荐。显式修改学科或章节会撤销仍在进行的归类及旧建议。

`documents.ingest_classification_mode` 持久化待处理意图，`ingest_classification` 保存最小结果。客户端在索引或归类未完成时看到 `processing`，完成后可轮询详情取得结果。启动恢复同时处理尚未解析和已解析待归类的资料，后者复用现有索引。两列幂等新增，旧资料无归类任务；后台只在模型确有调用时恢复资料所有者的调用上下文。

## 范围与计数

路由位于 `backend/app/routers/`，由 `main.py` 直接从叶子模块导入。服务位于 `backend/app/services/`。两棵目录各含七个业务或基础设施包，分类粒度与逻辑域不同，例如 `materials` 同时承载资域与入域。

| 口径 | 数量 | 说明 |
|---|---|---|
| Router 叶子模块与注册对象 | 44 个文件，45 / 45 个对象 | `routers/teaching/quizzes.py` 同时定义测验和变式题路由对象 |
| Service 叶子模块 | 177 | 176 个业务或平台服务，1 个离线迁移 |
| 完整映射 | 237 | 两棵目录中的所有 Python 模块，含 16 个包标记 |

ORM 声明集中于 `models/`，请求与响应契约集中于 `schemas/`。机器清单覆盖路由和服务，模型归属见下表。离线入口 `services/review/mistake_migration.py` 保留显式 CLI。

### R7 M2 计划入口与验证记录（2026-11-14）

`R7_PLAN_ENABLED` 默认 false；关闭时保持旧预览合同，v1/v2 完成快照始终可读。开启后 `routers/teaching/learning_plan` 调 `daily_plan → plan_policy → due_service.scan_due`，先形成全日配额与分钟预算，再按学科/课程过滤；normal 保留课程原子组，cram 只改变排序与推荐。三类 due 的事实计数不混入生词或薄弱推荐。独立薄弱补练按设计允许 `action=null`，以签名 `question_refs` 精确定位现有 Question，不新增公开 action.kind。

`plan_execution` 在执行入口验证令牌、归属、来源、slot/cycle 和首题配额；`plan_completion` 只核验已保存的作答/阅读/复做核验回执。完成账统一存于原 `DailyTaskCompletion.task_snapshot`，含义务键及回执，不另写完成事件，不修改 retention 的作答/判定状态机。旧 SRS 快照映射 slot=1；新合并/拆分按义务去重，同题 SRS+redo 最长估时 4 分钟。完成 POST 同时支持原 `/learning/plan/tasks/{task_id}/complete` 和带 task_id 的 `/learning/plan/complete`；任务详情仅返回题面/阅读内容。关闭策略开关不清空学习事实或预算。

验收：指定五文件回归加 `test_r7_plan_execution.py`、`test_retention_loop.py`、`test_learning_mvp.py`、`test_quizzes.py`，`pytest -q -n 4 --tb=short` **137 passed**（5 条既有 Starlette 弃用警告）。覆盖真实执行→回执→完成链、并发预算冲突、多题配套回执、开关回退；`check_architecture.py` **0 errors**，`quality_gate.py --fast` **OVERALL PASS**。快速门禁的前端 ESLint 因无配置明确 SKIP、pytest 按 --fast SKIP；本批未跑全量门禁，未提交、未改前端、未重启 8000。

### R7 M4 旧入口兼容投影（2026-11-14）

新增 shared 服务 `entry_compat`，`R7_COMPAT_PROJECTION` 默认 false。关闭时四个旧 GET 保留原实现与序列化；开启时 `/today` 直接读取 R7 normal 策略的待做 review/word/独立弱点 practice，`/cram/today` 读取 cram 策略并按知识点组/词聚合，沿用旧响应形状。投影开关独立于公开 plan 的策略开关；两个投影都服从计划预算、配额与完成账，不能以兼容条目数声称完整计划或原始到期数。today 的 completed 只在计划无待做项且已有完成分钟时为真，避免隐藏任务仍待做却宣称全部完成。

`/review/items?due=true` 读取 `due_service` 的 SRS ID，再复用 `review_queue.select_due_rows` 的学科轮转、全日首题配额与重试豁免，复用原 ReviewOut 序列化；保留 item_id/subject_id/quota/ignore_quota/limit。due=false 仍走原 review_rows，最多 500 条、可定位到被 limit 截断之外的目录项；写接口不改。`/retention/due` 读取同源 retention，不受计划分钟/知识点映射门禁裁剪，批量校验旧执行器所需的块/课程归属后投影 event_id/block_id/question/due_at；坏排期、缺块及越权来源不能成为可执行条目。

四个 GET 和旧 today 回顾标记 POST 使用 OpenAPI `deprecated=True`、明确替代路径说明和 successor-version Link 头；不设置 Sunset。开启投影时响应另带 `X-R7-View: compat-projection`。日志 `r7_legacy_entry` 按路径/投影模式/due 参数支持调用统计，不存题面、答案或数据库审计行。review attempt/check/defer、retention summary/check/from-wrong/answer 继续保留原职责且不随列表废弃。投影只读，不写生产库、不补写计划完成账；关闭投影开关恢复旧行为，无数据迁移。计划层源 ID 解析保留冒号，保证旧 item 深链身份不被截断。

本批验收：指定兼容/today/review/retention_loop 回归 **39 passed**；补充 due_service/review_v2/r7_plan 回归 **61 passed**，均 `-n 4`。隔离库所有表的完整行快照及 SQL 监听断言投影零写入；架构 **0 errors**，fast 门禁 **OVERALL PASS**（现有 ESLint 无配置 SKIP、pytest 按 --fast SKIP）。未跑全量门禁，未提交、未改前端、未重启 8000；完整命令与限制见 STATUS 的 M4 记录。

### F1 论文四阶段导读（2026-11-14）

新增资域服务 `paper_guide`（`services/materials/paper_guide.py`），把 `papers` 的八字段分析映射为「问题/方法/证据/结论」四阶段教学导读；模型 `PaperGuide` 同属资域（`models/domain_assets.py`，`(user_id, analysis_id)` 唯一，`create_all` 建表）。接口挂在既有 `routers/materials/papers`：`POST /api/papers/{analysis_id}/guide`（幂等：同 analysis 复用同一行，不再计费）、`GET /api/papers/{analysis_id}/guide`、`POST /api/papers/{analysis_id}/guide/{stage}/answer`。开关 `PAPER_GUIDE_ENABLED` 默认 false，关闭时三个接口返回 404，旧论文分析/检查题行为完全不变。

每阶段含固定标题（结构词防剧透）、goal、content_blocks（text/math 段落，公式取自 key_formulas）、analogy、checkpoint（题目+参考答案+判分锚点）与 source_refs（至少 1 条逐字来自 analysis 字段的原文引用，校验不过则整份重试）。防剧透：未解锁阶段只返回标题占位，未作答检查点不返回答案/锚点；答对进下一阶段，答错返回误解解释并建议重讲本阶段，作答历史存于导读行。成本：生成最多 2 次 LLM 调用，模型不可用/超时/格式不完整时降级为纯文本导读（degraded=True，直接复用分析字段）；每次判分独立 1 次模型调用，复用 `papers.bounded_call` 线程池，不新建引擎。分析不存在/非本人返回 404，阶段越界/跳答/重复作答已通过阶段返回 422。

### 资料清洗层（决策 §19，2026-11-15）

新增入域服务 `services/materials/text_clean.py`：三层中的清洗层，只删装饰（emoji、颜文字、装饰符号、零宽、跨页重复页眉页脚、连续空行），保留公式/代码/表格/编号，未识别字形 `□`/`�` 标记为 `⟦?⟧` 并计数定位。`clean_text` 返回 `(text, stats)`；`clean_pages` 保留分页 locator。`documents.content_clean`（TEXT）与 `documents.clean_stats`（JSON）由 `init_db` 幂等补列（沿用现有 ALTER 风格，不引入 Alembic），老数据为空。

入库接线：`documents.prepare_index` 在切片/向量化前调用清洗层，上传、粘贴、OCR、URL/arXiv、论文分析与资料包安装同一条链路；`index_document` 把清洗正文与片段同事务落库，`raw_pages` 在清洗层缺失时回退原始层重新解析（老数据重索引即可补齐）。`document.char_count` 保持原始层口径，清洗前后对比见 `clean_stats`。资料详情 `GET /api/documents/{id}` 新增 `has_clean` 与 `clean_stats`，其余字段语义不变。离线回填 `scripts/tools/backfill_clean_text.py` 默认 dry-run，`--apply` 才写库，统计 processed/updated/skipped/failed。归档文档 `archive._write_document` 已改为同一 `prepare_index → index_document` 链路（commit=False 保持在任务事务内）：归档正文先净化再切片，`content_clean`/`clean_stats` 与片段同事务落库，Q4 归档绕过清洗层的遗留已关闭。

**P0 数学符号误删修复（2026-11-15）**：旧规则把 `(ε)`/`(ω)`/`(Ω)`/`(°)`/`(∀)` 当颜文字删除，行首/行尾数学箭头 `→←↑↓↔↕⇒⇔` 被装饰规则吃掉。现已加数学白名单（希腊字母 α–ω/Α–Ω、×÷±∓≤≥≠≈∞∑∏∫√∂∇∈∉⊂⊃∪∩°′″−⋅…、数学箭头、上下标），并让 `$...$`、`$$...$$`、`\(...\)`、`\[...\]` 定界内容（含跨行 `$$` 与反斜杠方括号块）整段原样保留；空心形状 △▽○◎◊◇⊙ 保留，只删实心 ★☆◆■●▲ 与装饰箭头。`scripts/tools/backfill_clean_text.py` 新增 `--reset`：忽略已有清洗层按原始层重算覆盖，dry-run 逐份输出 chars_before/after 与 emoji/decor/header/unknown 计数——已回填的 40 份需在低峰 `--reset --apply` 重算后，再执行 Q11 reindex。回归 `tests/test_text_clean_math.py`（符号不变 / 公式段逐字不变 / 真装饰仍删 / 数学 token 计数不变 / backfill reset 覆盖）。

Q11 老 chunk 重索引（须在 P0 `--reset` 重算清洗层之后执行）：新增离线脚本 `scripts/tools/reindex_clean_chunks.py`（默认 dry-run，`--apply` 才写；按 `content_clean` 重新切块并复用 `documents.index_document` 替换旧 chunk/FTS，不二次清洗、`content_clean`/`clean_stats` 原样保留；先比较 (text, heading) 序列实现幂等，逐文档独立事务隔离失败，存在未回滚 `ocr_fix` 订正的资料跳过并在报告标注；重索引后 locator 为「清洗层#N」，不再保留原页码）。脚本不自动执行，未对生产库运行 `--apply`。

**P1 重复 chunk 修复（2026-11-15）**：`index_document` 默认的 retire 语义保留旧片段行（同 `(document_id, ordinal)` 与新的活动片段并存，供旧引用回溯），导致重索引后全表出现重复（生产 1453 行 / distinct 932）。现 `index_document` 新增 `replace=True`：先删该文档全部旧片段（含历史退休行）与 FTS、留存 `DocumentVersion` 快照，再写新片段，保证 `(document_id, ordinal)` 唯一；`reindex_clean_chunks.py` 的 apply 已改走该模式，重复执行 `unchanged` 且总数不变。新增 `scripts/tools/dedupe_chunks.py` 清理历史遗留（默认 dry-run；按 `(document_id, ordinal)` 保留 `created_at` 最新、同时间 id 较大者，分批事务删除并同步 FTS/退休行，报告前后总数与 distinct 校验，幂等）。生产清理待 Lead 复核 dry-run 后手动 `--apply`。

### AI 只读工具层第一批（架构裁决 §4，2026-11-15）

新增 shared 域 `services/agent/ai_contract.py`、`services/agent/ai_tools.py`、`schemas/ai_assistant.py` 与内部调试路由 `routers/agent/ai.py`（`POST /api/ai/tools/{name}`，前端不调用；响应已改为 ToolResult 信封）。第一批固定 5 个 R 工具：`search_knowledge_points`、`search_chunks`、`get_mistakes`、`get_mastery`、`get_review_due`；写操作与生成草稿不进入本层（§4.8）。

契约：`ToolResult = {status, data, as_of_utc, source_versions, truncated, reason_code?}`，status ∈ ok|empty|unavailable|forbidden|budget_exceeded；失败 reason_code 固定为 `INVALID_ARGS`/`TOOL_NOT_FOUND`/`FORBIDDEN`/`TIMEOUT`/`INTERNAL`/`BUDGET_EXCEEDED`/`OUTPUT_TOO_LARGE`/`UNAVAILABLE`，越权与不存在同为 `FORBIDDEN`（防 ID 探测）。参数按 §4.3–4.7：ID 1–64、Query 1–200、limit 上限 5/8/10/10（默认 5/4/3/5）、未知字段拒绝、`get_mistakes` 的 point/subject 严格 oneOf；`SafeErrorEnum`（concept/step/condition/method/calculation/unknown）只从已记录错因做确定性归类，不做语义猜测。

P0 安全与预算：工具在独立线程 + 独立会话（`SessionLocal`，不 commit）执行，只读、不写业务表；`search_chunks` 对学科/知识点/资料范围取交集，交集为空直接 empty（绝不退到全库），答案/解答类资料不进入引用；`get_mistakes` 只返回题干或主题 + SafeErrorEnum，不返回答案、原始作答、订正建议；`get_mastery` 的 weak_reasons 只来自已记录错因且 ≤3。单次读取默认 2s 超时，预算会话 ≤8 次/回合 ≤5 次（调试端点可带 `budget_session_id` 观察），序列化 ≤16KiB、片段 ≤800 字符，超长截断并置 `truncated=true` 而不是静默放大。审计只写结构化日志 `ai_tool_call`（tool/user_id/args_hash/duration_ms/result_size/status/reason_code/truncated/budget 用量），不新增表、不写库，本批无数据迁移。

验收：`pytest tests/test_ai_tools.py -q` **36 passed**（信封/错误码/limit 边界/oneOf/越权/泄漏/空范围/超时/预算/截断/只读快照/审计）；旧结构测试已同步改写。`check_architecture.py` **0 errors**（ai_contract、content_search 已登记）。

`quality_gate.py --fast`：Backend Ruff / Frontend TypeScript / Architecture map PASS；Line limits 因并行任务新增的未登记 `tests/frontend_home_verify.cjs`（705 行）FAIL，与本批文件无关（本批新增文件均 ≤600 行），待该文件登记或拆分后复跑。本批未提交、未改前端、未重启 8000，未跑全量门禁。

### 资料正文级搜索（2026-11-15）

新增资域服务 `services/materials/content_search.py` 与 `GET /api/documents/search?q=&subject_id=&limit=`：按正文片段命中聚合资料，返回 `[{document_id, title, subject, snippets[{text, locator}], score, engine}]`。FTS5（chunks 索引）优先，`engine="fts"`；FTS 表缺失、查询 <3 字或 FTS 无命中时 LIKE 降级并标 `engine="like"`（分数为命中片段数）。limit 1–20（默认 10），空查询 422，越权 subject_id 走 owned 校验 404；用户隔离由 Chunk/Document 双 user_id 与活跃片段过滤保证，退休片段与未就绪资料不进入结果。本接口只读，不写 FTS 索引或业务表。

验收：`pytest tests/test_content_search.py -q` **7 passed**（中英文/公式片段/无结果/降级标注/limit/学科过滤/越权）。

### 资料归属解析（决策 §20，2026-11-15）

新增资域只读服务 `services/materials/document_scope.py` 与 `GET /api/documents/scopes?subject_id=&limit=`：批量返回 `[{document_id, course_id, lesson_id, confidence, reason}]`，供资料库按「学科 → 课程 → 讲次」分组。**不改 `Document` 表、不新增字段/迁移**：每次按现有事实反推归属，判定不了就返回空归属并给 reason，避免把不确定归属硬写进资料表。

证据优先级：`Course.source_document_ids` 直接列明资料（课程来源，置信 0.95）；标题/文件名 `lesson-NN` 或「第N讲」命中课时 `order_index`（0.7）；标题包含课时标题（0.6）；章节名「第N讲」/课时标题命中（0.6）；同分多课程取创建更早者并标 `ambiguous` 降置信。跨学科不归属：课程与资料 subject 必须一致，资料无学科返回 `no_subject`，仅他科课程声明来源返回 `subject_mismatch`。批量固定 4 条查询（资料/课程/课时/章节），与文档数无关，单次上限 50 条；`subject_id` 越权走 owned 校验 404。

验收：`pytest tests/test_document_scope.py -q` **7 passed**（课程来源/课时标记/标题/章节/无法判定/跨学科/批量 50 条与查询预算 ≤6）；`pytest tests/test_archive_clean.py -q` **1 passed**（归档写入后 `content_clean` 非空、`clean_stats` 存在且装饰被删、FTS 片段可检索），归档回归 `tests/test_archive.py` **51 passed**。

### 热力图/弱项数据统一口径（Q10，决策 §24，2026-11-15）

新增知域只读服务 `services/knowledge/mastery_overview.py`，挂既有 `routers/knowledge/mastery`：

* `GET /api/mastery/overview`：按学科返回六档 `counts` 与 `ratios`（0–1，分母为 0 时固定 0.0，不产生 NaN）、`mastered`（后三档：能独立做/熟练稳定/能讲明白，整数 0 起）、`total`、`changed_recently`（近 14 天有证据的知识点数）；`summary` 给全站合计与 `pending_learn`（没接触过）。无学科知识点的历史数据归入「未归属学科」组。旧 `/mastery/map` 保留为兼容视图，新页面以 overview 为准。
* `GET /api/mastery/weak?per_subject=3`：按学科分组、每科最多 3 条（1–10 可调）真薄弱：**有证据**、非"没接触过"，且错题数≥1 或档位≤能跟做；按"错题数 × 近期性（≤7d 1.0 / ≤14d 0.75 / ≤30d 0.5 / 更早 0.25）"降序、同分按最近证据时间。条目字段 point_id/name/subject/course/stage/wrong_count/error_cause_summary/last_at；错因经 shared `ai_contract.SafeErrorEnum` 确定性投影（如「计算 2 次、条件 1 次」）。另给全局 `pending_learn_count` 供"待学"入口；无证据点即使旧 wrong_count>0 也不入弱项。

批量查询固定：学科 1 + 知识点 1 + 证据聚合 1 + 错因映射 1 + 课程映射 0/1；两个接口均为只读，无字段/迁移变更。验收：`pytest tests/test_mastery_overview.py -q` **8 passed**（空数据/全未接触/混合档位与 NaN 防护/无证据排除/错题优先/每科截断/跨学科与用户隔离/课程与错因），旧 `tests/test_mastery_map.py` 回归 **14 passed**。

### R6 模型包与学科页面归属

`backend/app/models.py` 拆为下列包；`from app.models import X` 调用方不变。门面在导入时加载全部七域，统一使用 `base.Base`，不改变 `db.py` 的 `create_all`、幂等迁移及 SQLite UDF 注册。知识域保留 Analogy 的 `after_create` 索引修复监听；原有列、外键、约束和索引声明原样搬移。分类、治理、认证、记忆与智慧库模型归入 `models/`，仍由 `db.py` 导入以注册元数据。

| 模块全路径 | 归属 | 职责 |
|---|---|---|
| `backend/app/models/__init__.py` | shared | 七域门面 re-export 与显式 `__all__`，导入时完整注册原 50 张表 |
| `backend/app/models/base.py` | shared | 唯一 Base、Identity/Owned/Created、统一时钟及 ID 工具 |
| `backend/app/models/domain_shared.py` | shared | 用户、档案、学科、设置、幂等、名言及跨域学习事件 |
| `backend/app/models/auth_models.py` | shared | 云端账号、邀请码、每日额度和用户反馈，由数据库初始化注册 |
| `backend/app/models/category_models.py` | 资 | 分类树与迁移快照 |
| `backend/app/models/curation_models.py` | 资 | 治理审计、不可变版本与历史片段 |
| `backend/app/models/memory_models.py` | 知 | 学习记忆与证据关联 |
| `backend/app/models/wisdom_models.py` | 知 | 智慧库节点、子技能、诊断与观测 |
| `backend/app/models/domain_teaching.py` | 教 | 测验/题目/作答、写作、课程/课时/建课草稿、助教、讲义块、课时知识点映射、教学会话 |
| `backend/app/models/domain_knowledge.py` | 知 | 知识点、类比、证据、知识点关联、笔记与草稿 |
| `backend/app/models/domain_review.py` | 复 | 复习条目/历史、卡片、生词/例句缓存及错题三态 |
| `backend/app/models/domain_assets.py` | 资 | 文档/片段、论文分析/比较、归档与好题 |
| `backend/app/models/domain_ingest.py` | 入 | 导入章节结构 Chapter；按本次拆分边界单独归入入域 |
| `backend/app/models/domain_chat.py` | 聊 | 聊天会话、消息及联网额度 |

前端 `frontend/src/pages/SubjectDetailPage.tsx` 及新增 `frontend/src/pages/subject/` 归资域（学科聚合视图）。页面保留同名 export 与操作/弹窗编排；`useSubjectResource.ts`、`useSubjectData.ts` 承载资源加载和记录筛选状态，`ResourceState.tsx` 承载加载/错误状态；`SubjectHeader.tsx`、`SubjectTabs.tsx` 承载统计/操作及 URL 分区。六个 `Subject*Tab.tsx` 分别承载资料、知识点、课程、学习、记录、归档，保留原有跨域组件与 API 调用。知识点继续按 `subject_id` 筛选，原页没有独立筛选控件，本次不新增。

## 域边界

| 域 | 拥有的事实/策略 | 对外接口边界 |
|---|---|---|
| 教 | 课程/课时、会话、讲解、题目/判分、每日计划 | 受答案隔离约束的教学响应、已判分作答事实；请求知/复域记账 |
| 知 | 知识点关系、六档与统一证据、档案/归纳/学情 | 证据写入/回溯/重算和只读学情；不让调用方任意认证掌握 |
| 复 | 复习队列/SRS、错题三态/轮次、延迟复测、生词 | 到期任务、复习/复做事实；SRS mastered 不代替独立掌握 |
| 资 | 文档/章节/学科、索引检索、论文/归档、全局搜索 | 可追溯来源与受用户范围约束的资料读写 |
| 入 | 下载、解析/OCR/分块、分类建议、资料包安装 | 校验后的文字/页定位/建议，通过资域持久化 |
| 聊 | 会话/消息、页面上下文、研究助理/联网预算 | 答疑/来源与消息保存请求；聊天存在不是掌握证据 |
| shared | 并发/幂等/资源限制、词项/章节规范化、集中模板、跨域到期事实归一化 | 复用机制；跨域复用不自动等于 shared |

`documents.owned` 是混放在资域的通用所有权校验，不能因此把整个 documents 归 shared；后续可独立抽出所有权机制。`prompts` 仍含多域策略，列 shared 是对集中模板文件的现状描述，未来应按拥有者拆回各域。`coverage` 是词面匹配，不证明引文语义。`search` 被教学事件复用，仍归资域搜索能力。`daily_plan`、`research`、`archive` 等业务编排必须有明确主责，不能为规避依赖规则塞入 shared。

## Wave4 单 worker 重任务护栏

2C2G 容器内，PDF/ArXiv 解析（同步上传、后台入库、重建索引、论文下载解析）、PDF 弱页检测、页图渲染、补识、图片 OCR 预览与课程生成共享一个进程内名额。同步请求满载返回 503 并带 `Retry-After: 2`。同一工作线程内的嵌套 PDF 处理复用名额，OCR 能力查询可在满载时读取。
后台文档已提交为 `processing`，满载时保留文件及状态，由应用的单线程入库执行器定期重试，进程重启时沿用待处理文档恢复流程。

课程生成覆盖整课生成、冷启动、整课及单节讲义重生成和智能体建课工具，截止时间最多 120 秒。智能体工具沿用更早的调用截止时间。普通建课先规划目标与大纲，再分批生成讲义。有资料路径按证据覆盖限制课时，按目标从已选资料补取同节上下文。通用路径使用学时和学习基础规划。两条路径执行同一教学质量校验，各模型请求可补试一次。专用目录与真题冷启动仍保留考纲及考频契约。同步超时返回 504，智能体工具沿用可重试信封，执行中的工作在真正结束时释放名额。已持久化的同请求 ID 可直接回放。冷启动和资料挂载的请求、响应模型位于 `backend/app/schemas/course_bootstrap.py`，归教域。

## 完整模块归属

`backend/app/schemas/course_planning.py` 定义教域共用的模型大纲契约，依赖共享基础类型 `backend/app/schemas/common.py`。`schemas/teaching.py` 保留既有导入路径。

### v4.1 分层课程、随堂讨论与反馈

沿用 engine_version=4。两个入口共享 CourseSpec。custom 支持 3–24 课，adaptive 在服务端根据候选主题、学习目标和资料范围重算，无材料默认 6 课。超过 8 课使用单元大纲，一次规划、至多一次纠错，共用 25 秒截止。单元和课时分别检查依赖并拓扑排序，只向客户端投影 chapter。实际课数以 total_lessons 为准，缩减或取舍见 coverage_gaps。

后台队列与讲义块修改调用现有 Agent Harness 的 run_course_flow。主图 prepare_context → course_prepare → course_write → course_publish → finalize，运行时回调不写入图状态。任一阶段失去执行权即结束。保留无 LangGraph 安装时的同序兼容路径。后台写作在课程所有者上下文内临时读取已核验弱项，独立课时检查点保持原样。

- POST `/api/courses/{course_id}/lessons/{lesson_id}/blocks/{block_id}/regenerate` 接受 mode（rewrite 或 expand）和 expected_version，返回最新单课。模型调用在事务外，保留原有材料标记并重验整课。提交前复核资料、考试、版本与归属，冲突返回 409，失败保留原文。旧卷保留并标识为 formative。
- POST `/api/courses/{course_id}/tutor` 支持 block_id。当前课时同一块最近三轮进入主图的历史压缩。仅检索课程资料，空范围不检索。流式与普通回答完成后才写入 course_discussions。启动 create_all 幂等建表，课程或课时删除级联，块删除置空。GET `/api/courses/{course_id}/discussions` 可按 lesson_id 过滤，返回最近 100 条。全局聊天记录与掌握证据独立。
- v4 随堂练习首次独立客观答题经账号、学科、知识点核对后写 KnowledgeEvidence 与智慧库观察。错答形成 Memory Bank 错因。服务端冻结可入账点，复做与历史回放复用。教学只读 active 错因、verified 观察与独立错答证据交集，最多 3 个相关主题、1000 UTF-8 字节。考试中不读取。未关联学科或无明确知识点的记录不用于正式反馈。

### v4.0 M1 课程生成与 M2 接入契约

v4 大纲由 course_selection 按文档轮选主题。模型只选 topic_id，服务端忽略旧模型回传的来源编号，按该主题的授权候选定位原文。coverage_gaps 说明直接纳入大纲的资料数量。正文可另行检索选定范围，按课生成原句键；仅在核心概念区展开为可核验原文。课时写作与校验共用节长度和练习动作要求，练习失败时可使用第二次调用仅修题干，拼接后重新校验全文。

课程和课时同事务写入。旧库由 `db.migrate_course_generation` 幂等补列及索引，旧课读作 `engine_version=3`、`generation_version=0`、课时 `ready` 且尝试号为 0。v4 的创建快照从生成修订号 1 开始，生成状态变化独立维护此修订号。学习进度及人工编辑仍使用 `stable_version`。私有计划、备课点、租约和摘录只在服务端使用。

`schemas/course_spec.py`、`schemas/course_generation.py` 和 v4 大纲 Schema 归教域。建课用共享模型适配器发起小 JSON 请求，课时写作复用共享模型适配器和提示词，每次请求同时读取正文与 `finish_reason`。SQLite 寻址和租约由 `course_lesson_jobs` 管理，`main.lifespan` 启动单一队列工作者。课内按顺序认领，跨课优先还没有可读讲义的课程，其次按课序和建课时间排队。槽满时维持待生成状态。租约 120 秒，过期自动回队一次，第二次过期转为可手动重试的失败。释放租约时校验课程和课时归属、租约令牌及尝试号。写讲义前读取所有者当前角色与模型配置。备课恢复点按课程输入、资料状态及内容版本复核。

| 请求 | 响应与约定 |
|---|---|
| `POST /api/courses/generate` | 显式传 `engine_version: 4` 后，HTTP 200 响应为 `CourseDetail` 加 `engine_version`、`course_spec`、`generation_version`，每课增加 `generation`。新建响应的课时均为 `pending`。常规大纲目标为 10 秒，硬上限 25 秒（会话工具受更早截止时间约束），包含队列准入、资料校验、大纲调用和提交，超时 HTTP 504。重任务满载 HTTP 503，使用原请求键重试。无效的模型大纲 HTTP 502，输入及资料校验 HTTP 422，越权资料或章节 HTTP 404。省略 `engine_version` 默认使用 v3。 |
| `GET /api/courses/generation/{request_id}` | 按用户和 `request_id` 回放已提交课程的当前快照。未找到 HTTP 404。重复 POST 同样回放，恢复时继续用原请求键。 |
| `GET /api/courses/{id}/generation` | HTTP 200 返回 `course_id`、`engine_version`、`generation_version`、`counts`、`has_active` 和按课序排列的 `lessons`。计数始终包含 `pending/researching/generating/ready/failed`。前三种状态计入 `has_active`。每课仅含 `lesson_id/order_index/status/attempt/error/notice/retryable`。其中 `error` 为 `null` 或 `{code,message,retryable}`，`notice` 为字符串或 `null`。 |
| `GET /api/courses/{id}/lessons/{lesson_id}` | HTTP 200 返回旧 `CourseLessonOut` 字段和 `generation`。用 `generation.status` 判断能否阅读正文，`status` 继续表示学习进度。未就绪时 `content_md` 为空。 |
| `POST /api/courses/{id}/lessons/{lesson_id}/generation/retry` | 传轮询得到的整数 `expected_attempt`，从 0 开始。可重试的失败原子变成 `pending`，尝试号加 1，HTTP 202 返回 `{generation_version,lesson}`。同一次重试在待生成、备课或写作期间回放 HTTP 202。落后、已发布或不可重试时 HTTP 409，`detail` 含 `code: GENERATION_CONFLICT` 与当前 `lesson`。越权及父子不匹配返回 HTTP 404。 |
| `GET /api/courses/spec-drafts/{draft_id}` | 返回 `{id,version,status,title,goal,subject_id,document_ids,course_spec,course_id}`。`status` 为 `pending`、`creating`、`created` 或 `expired`。`course_spec` 使用 M1 的公开偏好格式。其他用户的草稿返回 HTTP 404。 |
| `POST /api/courses/spec-drafts/{draft_id}/confirm` | 请求 `{expected_version,mode,course_spec?}`。`custom` 接受提交的偏好，`defaults` 保留当前用户已明确的偏好，由服务端填缺项。成功返回 M1 v4 `CourseDetail`。HTTP 409 的 `detail.code` 可为 `COURSE_SPEC_VERSION_CONFLICT`、`COURSE_SPEC_CREATING`、`COURSE_SPEC_EXPIRED` 或 `EXAM_ACTIVE`。 |

Agent `create_study_course` 用当前真实用户消息判断是否可以直接建课。已有完整偏好或明确要求采用默认设置时，服务端可直接提交。需要确认时，聊天消息通过 `agent_actions_json` 持久化 `{kind: "confirm_course_spec", target_id: draft_id, label: "确认建课需求"}`，SSE 在消息提交后发送同一动作。调试工具调用只准备草稿。相同会话、原始用户消息和资料范围会在草稿有效期内复用草稿。

草稿有效期 24 小时。确认用短事务串行认领并校验所有者、会话、资料、章节和考试锁，再释放写事务调用 M1。生成租约为 30 秒，超时请求结束后由生成线程释放认领，进程中断后允许重新认领。最终写事务核对认领并原子提交课程、课时及草稿版本。HTTP 504 后可以重读草稿并重试同一版本，已经提交的相同确认用草稿专属的 M1 `request_id` 回放。

建课仍接受 `title`、`goal`、`subject_id`、`document_ids`、顶层 `learner_level`、`duration_hours` 及 `request_id`。可选 `course_spec` 中的值优先，未填写的维度使用下面的默认值。标题、目标或可用资料至少提供一项。

| 维度 | 输入与缺省 |
|---|---|
| `learner_level` | 字符串。预设可传「零基础」「了解基本概念」「有相关基础拔高」，也可直接输入已掌握的内容。先回退到顶层 `learner_level`，再默认「零基础」。 |
| `goal_type` | 字符串。预设可传「快速上手实操」「系统吃透原理」「应试面试突击」「解决具体项目问题」，也可输入自定义成果。默认「快速上手实操」。 |
| `teaching_style` | 字符串。预设可传「实战带练」「直观图解＋类比」「苏格拉底启发式」「严谨推导」，也可输入自定义讲法。默认「实战带练」。 |
| `pace`、`target_lessons`、`duration_hours` | `quick/standard/deep` 分别对应 4/6/8 课，缺省为 `standard`。选 `custom` 时提交 4–8 的整数目标，学时范围 1–40，回退到顶层学时，未指定则为 8。资料支持的课数可低于目标，差额说明在 `bootstrap_meta.coverage_gaps`。 |
| `focus_constraints` | 对象，含 `tags` 字符串数组、`notes` 文本和 `chapter_ids` 数组，默认空数组、空字符串、空数组。只填章节时从所选章节展开已入库资料。若同时选资料，每份资料须属于所选章节。最多 24 份资料。 |

列表、详情和创建回放可用 `engine_version: 4` 识别 v4。用较新的生成修订更新目录，`has_active=false` 时停止轮询。显示 `ready` 的课时即可按需读正文。未就绪的学习操作返回 409，`detail.code` 为 `LESSON_NOT_READY`。旧版重建大纲、整课重写及旧式资料挂载只适用于 v3。v4 使用经过校验的纯 Markdown，引用由服务端核验，移除引用时在 `notice` 说明。未绑定到服务端题目的课时微检查可以给反馈，证据条数固定为 0。

以下是 `test_real_http_wall_timeout_first_lesson_and_independent_failure` 在独立临时 SQLite、回环 TCP HTTP 和合成模型响应上取得的响应摘录。ID 替换为占位符，课时正文仅摘录首行。样例请求是 `{"engine_version":4,"title":"合成样例","request_id":"m1-http","course_spec":{"pace":"quick"}}`。

```json
{
  "created_200": {
    "engine_version": 4, "generation_version": 1,
    "course_spec": {"learner_level":"零基础","goal_type":"快速上手实操","teaching_style":"实战带练","pace":"quick","target_lessons":4,"duration_hours":8,"focus_constraints":{"tags":[],"notes":"","chapter_ids":[]}}
  },
  "poll_200": {
    "course_id": "course-id", "engine_version": 4, "generation_version": 6,
    "counts": {"pending":2,"researching":0,"generating":1,"ready":1,"failed":0},
    "has_active": true,
    "lessons": [
      {"lesson_id":"lesson-1","order_index":1,"status":"ready","attempt":0,"error":null,"notice":"本节使用通用知识，未核对教材原文。","retryable":false},
      {"lesson_id":"lesson-2","order_index":2,"status":"generating","attempt":0,"error":null,"notice":null,"retryable":false},
      {"lesson_id":"lesson-3","order_index":3,"status":"pending","attempt":0,"error":null,"notice":null,"retryable":false},
      {"lesson_id":"lesson-4","order_index":4,"status":"pending","attempt":0,"error":null,"notice":null,"retryable":false}
    ]
  },
  "first_lesson_200": {"id":"lesson-1","content_md":"## 核心概念","generation":{"lesson_id":"lesson-1","order_index":1,"status":"ready","attempt":0,"error":null,"notice":"本节使用通用知识，未核对教材原文。","retryable":false}},
  "failed_lesson": {"lesson_id":"lesson-2","order_index":2,"status":"failed","attempt":0,"error":{"code":"incomplete","message":"模型未完整生成讲义，请重试","retryable":true},"notice":null,"retryable":true},
  "retry_202": {"generation_version":14,"lesson":{"lesson_id":"lesson-2","order_index":2,"status":"pending","attempt":1,"error":null,"notice":null,"retryable":false}}
}
```

v3.8 首页快测与 R7 使用北京时间学习日内的 SRS 轮次共享回执。复习历史、排期、既有证据入口与轮次回执同事务提交，R7 完成账继续校验原作答引用。微积分迁移使用教域白名单契约 `backend/app/schemas/slope_transfer.py`，复用课程题库、判分、考试锁及 `IdempotentRequest` 存服务端题面绑定与回执。公开字段见 [v3.8 Phase 2/3 API 契约](checkpoints/v3.8-phase23-api.md)。

机器读取区每行严格一个项目相对完整路径。类型限 router/service/migration/package，域限教/知/复/资/入/聊/shared。

<!-- architecture-inventory:start -->
| `backend/app/services/review/quick_review.py` | 复 | service | 首页优先取三项到期复习，未满时才查询记忆弱点；开测复用 SRS |
| `backend/app/services/review/review_obligation.py` | 复 | service | 复习轮次令牌、到期校验与 R7 同一 SRS 义务标识 |
| `backend/app/services/review/review_attempt.py` | 复 | service | 复习判分、SRS 排期、证据与跨入口回执的原子提交 |
| `backend/app/services/review/review_metadata.py` | 复 | service | 快测与复习共用知识点、同用户教材片段定位和独立正确复习计数，按原始作答去重 |
| `backend/app/services/teaching/slope_transfer.py` | 教 | service | 微积分斜率画板的可信配置、迁移题绑定、判分与证据资格校验 |
| `backend/app/routers/review/word_plan.py` | 复 | router | Q1 目标、稳定日计划、两阶段会话及独立每周随堂测 |
| `backend/app/services/review/word_plan.py` | 复 | service | 配额派生、稳定分组、按周抽测与数据库事务串行化 |
| `backend/app/services/review/word_sessions.py` | 复 | service | 两阶段状态机、服务端判分、知域证据/SRS 编排及幂等结算 |
| 模块全路径 | 归属 | 类型 | 实际职责 |
|---|---|---|---|
| `backend/app/routers/agent/ai.py` | 聊 | router | AI 工具调试与Q9单一助手：ask/hints/settings，统一只读问答与L1建议 |
| `backend/app/routers/teaching/analogies.py` | 教 | router | 类比 CRUD、材料抽取及关联检索 |
| `backend/app/routers/materials/archive.py` | 资 | router | 归档任务创建、状态、下载与删除 |
| `backend/app/routers/knowledge/cards.py` | 教 | router | 按检索片段生成/列出/删除记忆卡，不负责 SRS |
| `backend/app/routers/materials/categories.py` | 资 | router | 分类树 CRUD、学科归类与显式确认的迁移/回滚 |
| `backend/app/routers/materials/chapters.py` | 资 | router | 章节 CRUD 与材料、题目关联 |
| `backend/app/routers/agent/chat.py` | 聊 | router | 会话/消息、同步与 SSE 答疑、上下文及保存 |
| `backend/app/routers/review/checkin.py` | 复 | router | S4 多用户每日打卡日历、连续天数与学情复盘海报只读接口 |
| `backend/app/routers/materials/classify.py` | 入 | router | 学科/章节/知识点分类建议 |
| `backend/app/routers/teaching/courses.py` | 教 | router | 课程/课时生成、练习、状态推进和范围答疑 |
| `backend/app/routers/review/cram.py` | 复 | router | 知识点与生词的冲刺优先队列 |
| `backend/app/routers/materials/curation.py` | 资 | router | 资料治理任务/建议查询、手动扫描、接受/拒绝与自动修改回滚 |
| `backend/app/routers/system/data.py` | 资 | router | 用户数据导出/导入/备份列表与恢复（zip 校验、自动备份、回滚） |
| `backend/app/routers/system/auth.py` | shared | router | 云端登录、邀请注册、会话和管理接口 |
| `backend/app/routers/system/feedback.py` | shared | router | 反馈提交、私有图片读取和管理员处理 |
| `backend/app/services/platform/auth_context.py` | shared | service | 请求与后台任务的用户身份、权限和存储路径标识 |
| `backend/app/services/platform/auth_service.py` | shared | service | 密码、会话签名、来源校验、认证限流与每日额度 |
| `backend/app/services/platform/auth_admin.py` | shared | service | 账号和邀请管理、数据库和上传概况 |
| `backend/app/services/platform/user_llm_secrets.py` | shared | service | 用户模型与搜索密钥的加密存储，按需读取并在认证请求与复制的上下文中复用解析结果 |
| `backend/app/routers/materials/documents.py` | 资 | router | 文档 CRUD、上传/URL/arXiv 入库、原件/重解析/摘要；`POST /api/documents/inspect-upload` 预检，`POST /api/documents/upload-split` 拆卷后返回 `parts`、`total_pages`、`split_count` 并入队；两入口原件上限 50 MiB |
| `backend/app/routers/teaching/good_questions.py` | 教 | router | 好题扫描、接受/拒绝和版本化筛选 |
| `backend/app/routers/knowledge/knowledge.py` | 知 | router | 知识点 CRUD/合并、证据查询/重算、解释能力判定、先修路径与推荐 |
| `backend/app/routers/teaching/learning.py` | 教 | router | 讲义/检查点/判分/事件、草稿、人设、学情报告；块题/阅读执行支持计划上下文和动作回执 |
| `backend/app/routers/teaching/learning_plan.py` | 教 | router | R7 唯一计划预览、签名任务详情和 v1/v2 完成记账入口，由 main 独立注册 |
| `backend/app/routers/knowledge/mastery.py` | 知 | router | 按用户/学科读取六档热力图 |
| `backend/app/routers/knowledge/memory.py` | 知 | router | 四层分层会话记忆库 CRUD、初学宽容基线与趋势巩固、会话提问归档及防蒙对自我评述诊断 |
| `backend/app/routers/review/mistakes.py` | 复 | router | 手录、三态列表/详情、订正和复做验证 |
| `backend/app/routers/knowledge/notes.py` | 知 | router | Q11 章节笔记生成/编辑/确认/复习关联，兼容历史档案 |
| `backend/app/routers/materials/ocr.py` | 入 | router | 有资源预算的 OCR 能力查询与预览；默认 fast 保留版面重建和可选校准，vision 需显式选择 |
| `backend/app/routers/materials/packs.py` | 入 | router | 内置资料包目录/预览与安装 |
| `backend/app/routers/materials/papers.py` | 资 | router | 论文分析/比较/理解题、笔记保存与导出 |
| `backend/app/routers/knowledge/profile.py` | 知 | router | 学习者档案读写和学情画像 |
| `backend/app/routers/teaching/questions.py` | 教 | router | 题库更新及章节/知识点引用校验 |
| `backend/app/routers/teaching/quizzes.py` | 教 | router | 测验生成/提交/判分、答案订正、变式；两个 router 对象 |
| `backend/app/routers/system/quotes.py` | 资 | router | 每日名言、偏好与收藏 |
| `backend/app/routers/agent/research.py` | 聊 | router | 研究助理预算、网页读取与入库建议采纳 |
| `backend/app/routers/review/retention.py` | 复 | router | 理解检查排期、到期/错答复测和判定 |
| `backend/app/routers/review/review.py` | 复 | router | 队列/配额/延期、作答/SRS 历史；同时写知识证据和错题状态 |
| `backend/app/routers/materials/search.py` | 资 | router | 跨资料/知识/题/课程/事件/聊天检索及网页/arXiv 搜索 |
| `backend/app/routers/materials/subjects.py` | 资 | router | 学科 CRUD 与资料/片段/归档统计 |
| `backend/app/routers/system/system.py` | shared | router | 健康、统计、模型配置与桌面试用状态 |
| `backend/app/routers/teaching/teaching_session.py` | 教 | router | 会话创建/作答/揭示/恢复/结束与受控响应 |
| `backend/app/routers/review/today.py` | 复 | router | 旧今日队列/normal 计划兼容投影；旧回顾标记不双写计划完成账 |
| `backend/app/routers/review/words.py` | 复 | router | 离线词典、生词/例句、复习与统计 |
| `backend/app/routers/teaching/writing.py` | 教 | router | 四六级写作任务/批改与统计 |
| `backend/app/services/__init__.py` | shared | package | 服务包标记，只有说明，无运行逻辑 |
| `backend/app/services/teaching/plan_policy.py` | 教 | service | R7 三类到期事实接入、全日分钟/SRS 配额、slot/cycle 合并、生词与模式策略；关闭开关保留旧合并 |
| `backend/app/services/teaching/plan_completion.py` | 教 | service | R7 已提交动作回执核验、canonical 义务防重、完成账与 v1/v2 兼容读取；只写 DailyTaskCompletion，不写完成事件 |
| `backend/app/services/teaching/plan_execution.py` | 教 | service | R7 签名令牌、执行来源/slot/cycle 验证、事务配额与写锁；不取代复域状态机 |
| `backend/app/services/teaching/adaptive.py` | 教 | service | 六档/七天证据决定难度、题量和提示；按已判分的课时练习推导下一步 |
| `backend/app/services/agent/ai_contract.py` | shared | service | ToolResult 信封/失败 reason_code/SafeErrorEnum/预算与体积契约，不读写业务表 |
| `backend/app/services/agent/ai_tools.py` | shared | service | AI 工具注册与执行入口，统一参数校验、权限投影、超时、预算、16KiB 截断与审计 |
| `backend/app/services/agent/ai_tools_helpers.py` | shared | service | AI 只读工具格式化、预算截断与参数解析辅助函数（从 ai_tools.py 拆分） |
| `backend/app/services/agent/ai_tool_docs.py` | shared | service | 按用户和服务端范围读资料与课程目录、活跃分段、引用版本；排除答案和受保护试卷 |
| `backend/app/services/agent/ai_tool_course.py` | 聊 | service | 建课工具的真实用户意图、草稿与成功结果投影 |
| `backend/app/services/agent/ai_tool_math.py` | shared | service | 白名单 AST 构造 SymPy 表达式；限时子进程执行，隔离不可用时返回 unknown |
| `backend/app/services/agent/ai_tool_paths.py` | shared | service | 校验学科与知识点归属，投影知域 DAG 先修路径和学习推荐，依赖有环时返回工具级不可用 |
| `backend/app/services/agent/ai_tool_subjects.py` | shared | service | 智慧库进度与关联记忆、作文评阅、离线词库及论文拆解的只读投影 |
| `backend/app/services/agent/ai_tool_code.py` | shared | service | 复合学情快照 get_topic_snapshot 与受控 AST Python 教学代码沙盒 run_code_sandbox |
| `backend/app/services/agent/ai_tool_router.py` | 聊 | service | 按提问意图、附件与学科动态裁剪聊天工具子集与 labels 白名单 |
| `backend/app/services/teaching/analogies.py` | 教 | service | 类比抽取、范围校验、召回与使用计数 |
| `backend/app/services/teaching/answer_key.py` | 教 | service | 先定位独立参考答案再判分，保存人工订正和来源 |
| `backend/app/services/materials/archive.py` | 资 | service | 租约/心跳保护的归档任务、批摘要与版本失效检查，生成物重新入库 |
| `backend/app/services/materials/archive_helpers.py` | 资 | service | 归档快照、缓存校验与范围辅助函数（从 archive.py 拆分） |
| `backend/app/services/materials/arxiv.py` | 资 | service | arXiv Atom 检索与论文元数据，不直接落库 |
| `backend/app/services/materials/categories.py` | 资 | service | 用户隔离的邻接树、防环与深度校验、有界树查询及串行写事务 |
| `backend/app/services/materials/category_migration.py` | 资 | service | 只读分类建议、幂等应用与持久快照的保守反向回滚 |
| `backend/app/services/materials/chapters.py` | 资 | service | 章节规范化/验证/移除及从文档知识点推断章节 |
| `backend/app/services/agent/chat_context.py` | 聊 | service | 所有权校验后的页面上下文，仅进入 user 消息 |
| `backend/app/services/agent/chat_router_helpers.py` | 聊 | service | 对话请求校验、上下文装配与 SSE 序列化辅助函数（从 routers/agent/chat.py 拆分） |
| `backend/app/services/agent/chat_save.py` | 聊 | service | 幂等保存消息为笔记/材料/知识点并保留来源 |
| `backend/app/services/materials/chunking.py` | 入 | service | 按页/章节分块，保留定位、顺序与重叠 |
| `backend/app/services/materials/classify.py` | 入 | service | 以现有候选校验 LLM 分类建议/置信度 |
| `backend/app/services/platform/concurrency.py` | shared | service | 版本检查、SQL 原子计数与并发更新，不定义学习状态 |
| `backend/app/services/platform/heavy_work.py` | shared | service | 单 worker 重任务准入、满载重试契约与课程超时上限 |
| `backend/app/services/materials/content_search.py` | 资 | service | 资料正文级搜索：FTS5 优先、无索引/无命中 LIKE 降级并标注 engine |
| `backend/app/services/teaching/course_bootstrap.py` | 教 | service | 极简冷启动建课（outline_only/exam_reverse/hybrid）、先修知识点拓扑与盲区提示、随学随拍（Just-in-Time Grounding）挂载材料升级为 grounded |
| `backend/app/services/teaching/course_creation.py` | 教 | service | v4 五维偏好归一、轻量大纲及待生成课时原子创建 |
| `backend/app/services/teaching/course_spec_drafts.py` | 教 | service | 用户建课草稿、确认认领及 v4 创建幂等回放 |
| `backend/app/services/teaching/course_selection.py` | 教 | service | v4 按文档轮选主题，压缩模型可见的资料字段 |
| `backend/app/services/teaching/course_evidence.py` | 教 | service | 区分资料用途、合并教学主题、按课检索与补取同节片段，保存前复核原文 |
| `backend/app/services/teaching/course_generation.py` | 教 | service | 课程生成的名额、截止时间、限时恢复与失败回滚 |
| `backend/app/services/teaching/course_block_edit.py` | 教 | service | 单块扩写与改写、整课校验及版本保护 |
| `backend/app/services/teaching/course_workspace.py` | 教 | service | 课程讨论与单块追问上下文 |
| `backend/app/services/teaching/course_unit_planning.py` | 教 | service | 长课单元依赖与课时规划 |
| `backend/app/services/teaching/course_feedback.py` | 教 | service | 独立学习证据及已核验错因教学投影 |
| `backend/app/services/teaching/course_lesson_jobs.py` | 教 | service | v4 队列准入、租约恢复、备课点复验、轮询和手动重试 |
| `backend/app/services/teaching/course_lesson_writer.py` | 教 | service | v4 单课 Markdown、一次模型补试及引用与题面校验 |
| `backend/app/services/teaching/lecture_blocks.py` | 教 | service | v4 讲义按已校验章节切块、同事务发布及单课读取 |
| `backend/app/services/teaching/course_planning.py` | 教 | service | 资料建课与通用建课的大纲契约、分批生成和草稿回退 |
| `backend/app/services/teaching/course_quality.py` | 教 | service | 校验可观察目标、出处与论断对应、可复核示例和未揭示答案的独立练习 |
| `backend/app/services/materials/document_scope.py` | 资 | service | 只读反推资料课程/讲次归属（课程来源/课时标记/标题/章节），无法判定返回空与 reason |
| `backend/app/services/teaching/courses.py` | 教 | service | 大纲/讲义生成、课时状态/进度/练习，生成成功后统一写事务 |
| `backend/app/services/teaching/lesson_refiner.py` | 教 | service | 单节讲义重写与例题扩写，修复旧课程及知识点的学科归属 |
| `backend/app/services/platform/coverage.py` | shared | service | 中文双字/英文词项和词面覆盖率，不证明语义支持 |
| `backend/app/services/review/cram.py` | 复 | service | 知识点按六档派生进度、错误与重要度排序；生词保留独立策略 |
| `backend/app/services/materials/curation.py` | 资 | service | 治理任务租约/恢复、规则与模型建议落库、用户决定及整任务回滚 |
| `backend/app/services/materials/curation_changes.py` | 资 | service | 治理快照/版本、历史 chunk 退休、按字段校验的原子应用与撤销 |
| `backend/app/services/materials/curation_queue.py` | 资 | service | ready 事务内入队、提交后调度与租约恢复循环 |
| `backend/app/services/materials/curation_gc.py` | 资 | service | 退休 chunk 的安全清理（dry-run 默认、显式确认、审计） |
| `backend/app/services/materials/data_common.py` | 资 | service | 导出/导入共享基座：版本常量、数据目录与操作锁、SQLite 快照与 uploads 底层操作 |
| `backend/app/services/materials/data_export.py` | 资 | service | 导出：manifest 构建、SQLite 快照、uploads 收集与 ZIP 写入 |
| `backend/app/services/materials/data_guard.py` | 资 | service | 导出/导入安全校验：路径穿越、解压炸弹与大小上限、manifest/密钥字段检查 |
| `backend/app/services/materials/data_import.py` | 资 | service | 导入/恢复：版本兼容、导入前备份、DB/uploads 恢复、迁移、失败回滚与备份列表 |
| `backend/app/services/materials/data_portability.py` | 资 | service | 用户数据导出/导入稳定门面，转导出拆分后的实现并保持原导入路径 |
| `backend/app/services/materials/curation_rules.py` | 资 | service | 有界规则（标题/OCR/重复/误分类/知识点/公式线索）与只读模型辅助 |
| `backend/app/services/teaching/daily_plan.py` | 教 | service | 复习/复做/新授/补练排队，来源/前置/六档/预算门禁及签名完成记账 |
| `backend/app/services/teaching/daily_plan_tasks.py` | 教 | service | 每日任务候选解析、签名令牌与复习/复做/新授/补练任务构造 |
| `backend/app/services/materials/document_assistant.py` | 资 | service | 资料校订建议、基线校验和带快照的本地应用 |
| `backend/app/services/materials/document_deletion.py` | 资 | service | 学科与资料联合删除、原件隔离与事务回滚 |
| `backend/app/services/materials/document_ingest.py` | 资 | service | 上传归类意图、后台恢复、受所有者限制的归类与课程建议投影 |
| `backend/app/services/materials/document_organizer.py` | 资 | service | 跨格式相似资料发现与可逆折叠 |
| `backend/app/services/materials/document_repair.py` | 资 | service | PDF 弱页检测、单页 PNG 渲染与局部 OCR/视觉自愈更新 |
| `backend/app/services/materials/documents.py` | 资 | service | 原件保存与同账号上传去重，清洗结果、活动片段与全文索引同事务更新，通用所有权校验 |
| `backend/app/services/materials/downloads.py` | 入 | service | 逐跳校验并固定公开网络地址的有界下载 |
| `backend/app/services/review/due_service.py` | shared | service | SRS/延迟复测/错题复做三类到期事实归一化为统一 DueItem 与只读诊断，不接配额/计划 |
| `backend/app/services/platform/entry_compat.py` | shared | service | R7 四旧入口只读兼容投影、旧 ReviewOut 序列化与弃用响应头/调用日志，不写事实或完成账 |
| `backend/app/services/materials/embeddings.py` | 资 | service | 向量模型惰性加载、缓存及降级，健康检查不触发加载 |
| `backend/app/services/teaching/good_questions.py` | 教 | service | 来源/答案/质量门禁、好题建议指纹版本与去重 |
| `backend/app/services/platform/idempotency.py` | shared | service | 数据库请求认领及同业务事务结果缓存 |
| `backend/app/services/knowledge/insights.py` | 知 | service | 只读事件/证据的日周学情、薄弱点及规则小结，不调用模型 |
| `backend/app/services/knowledge/knowledge.py` | 知 | service | 知识点关系/聚合/合并、旧数值 mastery 与作答计数 |
| `backend/app/services/knowledge/knowledge_evidence.py` | 知 | service | 六档证据计算/写入/重算，历史跨表回填去重、独立性/跨时门禁 |
| `backend/app/services/knowledge/knowledge_path.py` | 知 | service | 跨学科先修拓扑路径与按下游薄弱目标排序的瓶颈推荐，只读 |
| `backend/app/services/knowledge/knowledge_prerequisites.py` | 知 | service | 知识点前置依赖图谱（DAG）：增删查、写锁防成环与合并重挂 |
| `backend/app/services/knowledge/learning_report.py` | 知 | service | 只读学习报告组装，HTML/PDF 导出 |
| `backend/app/services/teaching/learning_suggest.py` | 教 | service | 当前学科/课程/课时唯一共享顺序解析器与学习建议 |
| `backend/app/services/platform/license_guard.py` | shared | service | 依次读取可执行文件目录、运行目录、内置资源目录的本地授权，应用启动时加载，按 UTC 时钟判断试用状态 |
| `backend/app/services/platform/limits.py` | shared | service | 下载/文档/图片/DOCX 资源预算，不管理每日学习预算 |
| `backend/app/services/knowledge/mastery_policy.py` | 知 | service | 六档唯一薄弱判据、统一查询排序与只读进度映射 |
| `backend/app/services/knowledge/mastery_map.py` | 知 | service | 六档热力概览、证据数量和七天正确率，只读 |
| `backend/app/services/knowledge/mastery_overview.py` | 知 | service | Q10 热力图六档计数/比例（无 NaN）、近 14 天变化与按学科分组的真薄弱/待学数，只读 |
| `backend/app/services/knowledge/memory_bank.py` | 知 | service | 四层分层记忆库（core/subject/chapter/event）、初学宽容探索基线与复练水位覆盖、跨章错因上浮沉淀、会话归档、query_learner_memory 工具及防蒙对自我评述诊断 |
| `backend/app/services/knowledge/memory_bank_ops.py` | 知 | service | 记忆库查询分页、复练水位更新及错因归纳辅助函数（从 memory_bank.py 拆分） |
| `backend/app/services/knowledge/memory_lifecycle.py` | 知 | service | 核心偏好冲突覆盖（superseded）、急诊 TTL 统一到期降级与正式掌握后错因自动解消 |
| `backend/app/services/knowledge/memory_self_manage.py` | 知 | service | 记忆候选合并决策、矛盾识别与遗忘曲线唤醒 |
| `backend/app/services/review/mistake_migration.py` | 复 | migration | 显式 CLI 幂等回填历史 pending，不回填复做通过、不改 SRS |
| `backend/app/services/review/mistake_redo.py` | 复 | service | 错题复做核验：多来源作答解析、独立性判定与门禁转态 |
| `backend/app/services/review/mistake_states.py` | 复 | service | 独立三态表/轮次；订正须 cause/fix，复做须新独立正确作答 |
| `backend/app/services/review/mistakes.py` | 复 | service | 手录/照片错题生成题目、参考/知识点/复习项，接入三态 |
| `backend/app/services/materials/ocr.py` | 入 | service | 本地 OCR 惰性加载、图像预处理、置信度、文字行提取 |
| `backend/app/services/materials/ocr_calibrate.py` | 入 | service | 可选标点/空格校准，等价性失败整体保留原文 |
| `backend/app/services/materials/ocr_layout.py` | 入 | service | 仅用框几何重建阅读顺序，不补造文字 |
| `backend/app/services/materials/ocr_transcription.py` | 入 | service | 图像与 PDF 页面转写入口。AI 加强默认使用 `ocr_vision`。配置 `OCR_TRANSCRIBE_URL` 后改向公网 HTTPS 服务 POST multipart `file`（PNG），可用 `OCR_TRANSCRIBE_KEY` 发 Bearer 认证，读取 JSON `markdown`。固定已校验的公网 IP、禁用重定向，失败降级 RapidOCR |
| `backend/app/services/materials/ocr_vision.py` | 入 | service | 视觉转录。优先使用 `VISION_MODEL` 及已有独立连接配置。无显式视觉模型时，按模型名识别多模态主模型并复用其密钥和地址。`VISION_TIMEOUT` 约束单次请求，默认 `deepseek-chat` 保持视觉关闭 |
| `backend/app/services/teaching/orchestrator.py` | 教 | service | 生成-审核-修订受控管线（轮次/超时/token 预算、降级与打回原因） |
| `backend/app/services/teaching/orchestrator_isolation.py` | 教 | service | 角色信息隔离（审核见答案依据、生成不见锚点、不含学生作答） |
| `backend/app/services/teaching/orchestrator_runtime.py` | 教 | service | 编排层运行时装配与统计（runs/approved/rejected/degraded） |
| `backend/app/services/materials/packs.py` | 入 | service | 惰性资料目录，通过现有文本入库管线安装 |
| `backend/app/services/materials/paper_compare.py` | 资 | service | 引用/指标校验、论文比较快照及原子保存索引笔记 |
| `backend/app/services/materials/paper_compare_helpers.py` | 资 | service | 论文对比解析、校验与快照辅助函数（从 paper_compare.py 拆分） |
| `backend/app/services/materials/papers.py` | 资 | service | 有时限的论文来源解析/分析与理解题，复用出题来源验证 |
| `backend/app/services/materials/paper_guide.py` | 资 | service | 八字段分析→四阶段导读生成、幂等复用、真实判分推进、防剧透投影与超时降级 |
| `backend/app/services/materials/parsing.py` | 入 | service | 文本/HTML/PDF/DOCX/图像解析、符号清理和弱页 OCR |
| `backend/app/services/materials/pdf_layout.py` | 入 | service | PDF 字符几何重建行顺序，保留不确定符号 |
| `backend/app/services/materials/pdf_quality.py` | 入 | service | PDF 页质量观测、合并 OCR 与局部弱页恢复 |
| `backend/app/services/materials/pdf_split.py` | 入 | service | 在 PDF 渲染锁内读取页数和拆卷。默认每卷 50 页，按序列化后的大小继续细分，单卷上限 200 页与 25 MiB，原件上限 600 页 |
| `backend/app/services/knowledge/profile.py` | 知 | service | 档案/薄弱点/近期错题及教学上下文，旧 mastery 仍参与画像 |
| `backend/app/services/platform/prompts.py` | shared | service | 多域集中提示模板/上下文，后续按策略拥有者拆分 |
| `backend/app/services/teaching/quiz.py` | 教 | service | 资料支撑题/卡生成、引文验证、判分和错题入复习队列 |
| `backend/app/services/teaching/quiz_export.py` | 教 | service | 试卷 Word (.docx)、A4 可打印 HTML/PDF 与 Markdown 导出排版 |
| `backend/app/services/teaching/exam_mode.py` | 教 | service | 开考幂等、草稿CAS、服务端截止与不可变惰性封卷 |
| `backend/app/services/teaching/exam_projection.py` | 教 | service | 建议时长依据、考试题面与结果白名单投影 |
| `backend/app/services/teaching/exam_grading.py` | 教 | service | 封卷后可恢复判分、租约fencing和证据副作用 |
| `backend/app/services/teaching/exam_guard.py` | 教 | service | 持久考试问答/可视化锁及辅助答案入口守卫 |
| `backend/app/services/materials/quotes.py` | 资 | service | 北京时间日确定性名言、偏好/收藏和种子导入 |
| `backend/app/services/agent/research.py` | 聊 | service | 本地覆盖→改写→联网预算→网页→引用过滤/流式回答，记录检索候选与耗时 |
| `backend/app/services/agent/research_web.py` | 聊 | service | 研究联网额度、公开域优先抓取、限额降级与引用选段 |
| `backend/app/services/agent/agent_engine.py` | 聊 | service | S2-A 有界 ReAct 多步工具调用编排、防死循环早停、考试锁三重复核与防泄题过滤 |
| `backend/app/services/agent/course_intent.py` | 聊 | service | 从实际用户正文提取明确的建课授权和偏好 |
| `backend/app/services/agent/agent_stream.py` | 聊 | service | 限时模型调用，区分首轮正文与工具批次，流式复核考试锁并缓冲可视化围栏 |
| `backend/app/services/agent/math_problem.py` | shared | service | 从原始题面绑定单题运算、变量和适用范围，供聊天及讲义共享 |
| `backend/app/services/agent/verify_first.py` | 聊 | service | 私有验算计划、两秒增量预算、服务端精确结论及结构化收据 |
| `backend/app/services/agent/harness_graph.py` | 聊 | service | LangGraph 上下文压缩、有来源的偏好注入、工具生命周期事件、数学验算与画板修复 |
| `backend/app/services/agent/harness_subagents.py` | 聊 | service | 通过 LangGraph Send 并行运行已授权的专项任务，按调度顺序合并结果和事件 |
| `backend/app/services/agent/viz_verifier.py` | 聊 | service | 静态校验可视化围栏、场景结构、数学表达式和自包含画板 |
| `backend/app/services/agent/agent_actions.py` | 聊 | service | S2-C 对话内错题重测拉题/判分/证据写入、草稿沉淀与白名单工作台建议 |
| `backend/app/services/agent/chat_images.py` | 聊 | service | 对话图片附件暂存、原图多模态支持与本地OCR工具化 |
| `backend/app/services/agent/viz_templates.py` | 聊 | service | 按需提供原生离线交互画板示例及外壳类说明，供自由改写或自创 |
| `backend/app/services/agent/viz_template_catalog.py` | 聊 | service | 交互画板静态示例模板目录（从 viz_templates.py 拆分） |
| `backend/app/services/agent/viz_template_extra.py` | 聊 | service | 梯度下降、排序对比、切线与黎曼和的离线互动示例 |
| `backend/app/services/agent/viz_template_labs.py` | 聊 | service | 概率分布与力学电路矢量跨学科交互实验台模板 |
| `backend/app/services/agent/workspace.py` | 聊 | service | 单根目录沙箱学习工作区文件读写与回收站 |
| `backend/app/services/agent/llm.py` | 聊 | service | OpenAI 兼容 `tools` / `tool_calls` 请求与流式/非流式解析（按 `tool_call_id` 回填） |
| `backend/app/services/review/retention.py` | 复 | service | learning_events 排期/延迟判定，未直接写统一证据 |
| `backend/app/services/materials/retrieval.py` | 资 | service | 用户、资料和章节范围内的 FTS5 与可选向量召回，记录候选数、返回数和耗时 |
| `backend/app/services/materials/cloud_rerank.py` | 资 | service | 数学术语扩展、排名融合和可选云端嵌入/重排 |
| `backend/app/services/review/review_queue.py` | 复 | service | 北京时间配额、学科均衡及到期队列，复用 SRS 日期 |
| `backend/app/services/materials/search.py` | 资 | service | Unicode 字面匹配、事件 JSON 叶值检索和摘要，被教学查询复用 |
| `backend/app/services/platform/sections.py` | shared | service | 章节标识规范化，区分章节元数据与数值检索词 |
| `backend/app/services/teaching/session_machine.py` | 教 | service | 会话状态机、冻结题/锚点、提示揭示隔离、响应与证据回填 |
| `backend/app/services/review/srs.py` | 复 | service | ReviewItem 调度：1/3/7/14/30 天、日内重试、learning/mastered |
| `backend/app/services/materials/summarize.py` | 资 | service | 文档摘要/知识点提取、JSON 校验和章节生成 |
| `backend/app/services/knowledge/summarizer.py` | 知 | service | 学习归纳待确认草稿，确认才创建知识点，批次幂等 |
| `backend/app/services/teaching/teaching.py` | 教 | service | 讲解/题/checkpoint、难度/类比/教法、换讲法缓存与隔离降级 |
| `backend/app/services/teaching/teaching_prompts.py` | 教 | service | 拆分自 teaching 的主讲人设、风格策略、讲义与测验系统提示词模板 |
| `backend/app/services/teaching/teaching_parsing.py` | 教 | service | 拆分自 teaching 的结构化 JSON/Markdown 解析、清洗与校验归一化逻辑 |
| `backend/app/services/teaching/teaching_math_check.py` | 教 | service | 按题目内容指纹复用固定数学题钥的符号校验结果 |
| `backend/app/services/teaching/learning_helpers.py` | 教 | service | 拆分自 routers/teaching/learning 的学情记录、教学事件响应组装与权限辅助函数 |
| `backend/app/services/review/study_checkin.py` | 复 | service | S4 按账号隔离聚合学习事件、对话与测验作答的打卡连续性及海报统计 |
| `backend/app/services/teaching/teaching_visualization.py` | 教 | service | F2 审核绑定、附件过滤、公开讲解快照投影与摘要 |
| `backend/app/services/materials/text_clean.py` | 入 | service | 入库净化：emoji/颜文字/装饰/零宽/页眉页脚删除，公式代码表格保留，未识别字形标记计数 |
| `backend/app/services/teaching/variants.py` | 教 | service | 同知识点单题变式校验，成功后写入并关联父题/材料 |
| `backend/app/services/agent/web_search_sources.py` | 聊 | service | Tavily 与 Wikipedia、arXiv、Crossref 的检索、限时融合和故障降级 |
| `backend/app/services/agent/websearch.py` | 聊 | service | 搜索入口与用户密钥解析，网页直连校验、正文提取及 Tavily Extract 兜底 |
| `backend/app/services/review/wordbook.py` | 复 | service | ECDICT、生词快照/例句和独立单词调度，不借用知识点六档 |
| `backend/app/services/teaching/writing.py` | 教 | service | 四六级写作出题、固定配分校正批改及个人统计 |
| `backend/app/services/knowledge/notes_agent.py` | 知 | service | Q11 章节笔记生成、两次供应商预算、草稿确认与复习关联 |
| `backend/app/services/knowledge/notes_merge.py` | 知 | service | 章节 AI 笔记合并为学科大笔记（YAML Front Matter + 导出，不写证据） |
| `backend/app/services/knowledge/notes_context.py` | 知 | service | Q11 范围解析、公开引用白名单、作答隔离与安全学情投影 |
| `backend/app/services/agent/assistant_context.py` | shared | service | Q9 五入口白名单，首页学习推荐、课程和复习先修步骤，归属/作答隔离、8KiB 优先级截断与来源原子保留 |
| `backend/app/services/agent/assistant_ask.py` | shared | service | Q9 固定只读配方后的受限生成、2次请求/8次工具预算、引用与L1动作校验、日志 |
| `backend/app/services/agent/assistant_hints.py` | shared | service | Q9 首页三信号按需评估、ai_hint_ledger 条件更新每日最多3次、设置开关 |
| `backend/app/routers/wisdom/wisdom.py` | 知 | router | S1 智慧库统一入口：学科线性脉络全景、主干拓扑重建、资料用途/阶段画像、单步微检验签发/提交/提示/跳过及路由预览 |
| `backend/app/routers/agent/workspace.py` | 聊 | router | 严格单根目录沙箱学习工作区读写删路由 |
| `backend/app/services/materials/document_profiles.py` | 资 | service | S1 资料教学画像：角色与考试阶段 0-LLM 推断、用户备注绑定及 wisdom_source_revision 版本失效 |
| `backend/app/services/wisdom/wisdom_spine.py` | 知 | service | S1 学科一级线性主干：反向先修拓扑排序、成环告警回退、冷启动种子子技能与全景组装 |
| `backend/app/services/wisdom/wisdom_observations.py` | 知 | service | S1 主观学情观察去重流水、诊断急诊记忆直写（跳过 3 次固化阈值）与会话后台任务入队 |
| `backend/app/services/wisdom/wisdom_memory_md.py` | 知 | service | 长期学习记忆的本地工作区 Markdown 镜像 |
| `backend/app/services/wisdom/wisdom_scoring.py` | 知 | service | S1 核心数学引擎：衰减加权 Beta 后验、三队列评分、子技能五态判定、4:1 双队列调度与诊断触发评分 |
| `backend/app/services/wisdom/wisdom_subskills_logic.py` | 知 | service | S1 自进化子技能纯逻辑：数学语义保留规范化、char-bigram Top-5 召回、加权 Jaccard、严格非传递合并与晋升校验 |
| `backend/app/services/wisdom/wisdom_grader.py` | shared | service | S1 零 LLM 确定性本地微检验裁判：白名单 AST 数学表达式数值等价、数值单位、冻结选择题与材料精确匹配 |
| `backend/app/services/wisdom/wisdom_policy.py` | shared | service | S1 确定性教学主动作策略签发、降级教学模板渲染与 8 KiB / 1800 tokens 受控教学简报序列化 |
| `backend/app/services/wisdom/wisdom_micro_checks.py` | shared | service | S1 对话内嵌单步微检验生命周期：离线出题冻结、幂等本地判分、chat_micro 证据桥接与防泄题提示/跳过 |
| `backend/app/services/wisdom/wisdom_router.py` | shared | service | S1 WisdomRouter 四步确定性路由：三态范围交集、1-hop 图传播、节点/资料联合打分、多查询 RRF 融合与简报装配 |
| `backend/app/services/wisdom/wisdom_router_helpers.py` | shared | service | WisdomRouter 范围交集、图传播加权与简报装配辅助函数（从 wisdom_router.py 拆分） |
| `backend/app/services/wisdom/wisdom_graph_algo.py` | 知 | service | S1-B 纯算法引擎：shared_weakness 方向性对照估计、1-hop 有界图传播、5 态诊断转移、教法后测排序与非传递完全连接聚类 |
| `backend/app/services/wisdom/wisdom_links.py` | 知 | service | S1-B 跨专题有向关联边（prerequisite/exam_combo/shared_weakness）重算、90 天样本统计与图边查询 |
| `backend/app/services/wisdom/wisdom_diagnosis.py` | 知 | service | 5 态诊断机，按题卡、版本、题族及有效期绑定推进和续题，支持已绑定反证重开 |
| `backend/app/services/wisdom/wisdom_clustering.py` | 知 | service | S1-B 近似子技能完全连接聚类批处理与基于 snapshot_json 的完整可逆撤销回放 |
| backend/app/routers/__init__.py | shared | package | HTTP API 路由包，按业务分组 |
| backend/app/routers/agent/__init__.py | 聊 | package | 对话、工具调用与助手上下文 |
| backend/app/routers/knowledge/__init__.py | 知 | package | 知识结构、掌握度、证据与学习记忆 |
| backend/app/routers/materials/__init__.py | 资 | package | 资料、导入、检索、OCR 与治理 |
| backend/app/routers/review/__init__.py | 复 | package | 复习、错题、留存与词汇 |
| backend/app/routers/system/__init__.py | shared | package | 系统状态、认证及运行配置 |
| backend/app/routers/teaching/__init__.py | 教 | package | 课程、讲解、练习与考试 |
| backend/app/routers/wisdom/__init__.py | 知 | package | 智慧库诊断、教学策略与观测 |
| backend/app/services/agent/__init__.py | 聊 | package | 对话、工具调用与助手上下文 |
| backend/app/services/knowledge/__init__.py | 知 | package | 知识结构、掌握度、证据与学习记忆 |
| backend/app/services/materials/__init__.py | 资 | package | 资料、导入、检索、OCR 与治理 |
| backend/app/services/platform/__init__.py | shared | package | 认证、并发、资源限制与共享兼容层 |
| backend/app/services/review/__init__.py | 复 | package | 复习、错题、留存与词汇 |
| backend/app/services/teaching/__init__.py | 教 | package | 课程、讲解、练习与考试 |
| backend/app/services/wisdom/__init__.py | 知 | package | 智慧库诊断、教学策略与观测 |
<!-- architecture-inventory:end -->

## 调用链与跨域依赖

1. 入库：`routers/materials/documents`（资）编排下载/解析/OCR/分块（入），`documents`（资）保存原件/索引，调用分类（入）并关联知识点（知）。入与资当前存在双向依赖，尚未落实单向分层。
2. 教学：`routers/teaching/learning` 协调课程/讲解/难度，调用 `quiz` 判分、`knowledge_evidence`（知）和 `mistake_states`（复）记账；`session_machine` 维护冻结会话并调用知域回填。模型自由文本与前端不拥有状态判定权。
3. 练习/复习：测验入口写判分/证据并送错答进复域；复习入口同时推进 SRS、旧 mastery 计数、统一证据及三态。它们是不同事实，不能合并成一个状态字段。
4. 计划：`daily_plan` 共用 `learning_suggest.resolve_learning_target` 顺序，组合六档与复域到期/复做，校验来源/预算。`routers/review/today` 旧队列仍存在，其完成标记与新计划签名预算记账尚未合并。
5. 答疑：聊天→研究助理→本地检索（资）/联网搜索（聊）→引用过滤→SSE。`websearch` 把检索交给 `web_search_sources`，学术和权威来源查询并行补充公开源，Tavily 失败时转公开源。`research_web` 优先直连公开学术/政府域，WAF 触发后在共享时限内最多把两个已验证的公开地址交给 Tavily Extract，缺正文时使用搜索摘要。直连逐跳复用入域下载校验。消息保存可跨资/知域写入，不据聊天存在认证掌握。
6. 归档/报告：`archive` 读取知识/复习并回写材料索引；`summarize` 是文档摘要，`summarizer` 是学习归纳草稿，不能仅按名称合并。`learning_report`↔`insights` 有包含函数内导入的双向依赖。
7. 到期事实：`due_service`（shared，R7 M1）只读归一化复域 review_items / learning_events 排期 / mistake_states 复做候选为统一 DueItem 与诊断，不写库、不扣配额；`R7_PLAN_ENABLED` 默认关闭，旧入口仍走原实现。
8. AI 工具层：`routers/agent/ai`（聊）→ `ai_tools`（shared）在独立线程/独立会话中只读调用知域六档与证据计数、复域错题与统一到期事实、资域检索（`retrieval` 显式 user_id）；写操作仍走原有确认流程，不进入工具层。

突出反向依赖：`services/materials/papers.py` 延迟调用 `routers.teaching.quizzes.quiz_out`，`routers/teaching/courses.py` 也复用该 router 序列化函数；后续应将序列化下沉到契约/服务层。`routers/teaching/learning.py` 复用 `routers.materials.subjects.subject_out` 也是跨入口耦合。`documents`↔`archive/chapters`、`knowledge`↔`knowledge_evidence`、`parsing`↔`pdf_layout/pdf_quality` 等循环常借局部导入避免启动冲突，仍未解耦。

<!-- architecture-dependencies:start -->
| `backend/app/services/review/quick_review.py` | 知 `backend/app/services/knowledge/memory_self_manage.py`<br>shared `backend/app/services/platform/auth_context.py`<br>教 `backend/app/services/teaching/exam_guard.py` |
| `backend/app/services/review/review_metadata.py` | 知 `backend/app/services/knowledge/knowledge.py` |
下表登记跨域直接导入，含函数内导入。域以模块清单为准。

| 调用方完整路径 | 跨域直接导入（目标域与完整路径） |
|---|---|
| `backend/app/routers/agent/ai.py` | shared `backend/app/services/agent/ai_contract.py`<br>shared `backend/app/services/agent/ai_tools.py`<br>shared `backend/app/services/agent/assistant_ask.py`<br>shared `backend/app/services/agent/assistant_hints.py`<br>shared `backend/app/services/platform/auth_context.py`<br>教 `backend/app/services/teaching/exam_guard.py` |
| `backend/app/routers/agent/chat.py` | 知 `backend/app/services/knowledge/profile.py`<br>资 `backend/app/services/materials/documents.py`<br>资 `backend/app/services/materials/retrieval.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/auth_service.py`<br>shared `backend/app/services/platform/coverage.py`<br>shared `backend/app/services/platform/prompts.py`<br>教 `backend/app/services/teaching/exam_guard.py`<br>shared `backend/app/services/wisdom/wisdom_micro_checks.py`<br>知 `backend/app/services/wisdom/wisdom_observations.py`<br>shared `backend/app/services/wisdom/wisdom_router.py` |
| `backend/app/routers/agent/research.py` | 资 `backend/app/routers/materials/documents.py`<br>资 `backend/app/services/materials/document_ingest.py`<br>资 `backend/app/services/materials/documents.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/limits.py` |
| `backend/app/routers/agent/workspace.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/knowledge/cards.py` | 资 `backend/app/services/materials/documents.py`<br>资 `backend/app/services/materials/retrieval.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/knowledge/knowledge.py` | 资 `backend/app/services/materials/documents.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/knowledge/mastery.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/knowledge/memory.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/knowledge/notes.py` | 聊 `backend/app/services/agent/chat_save.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/knowledge/profile.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/materials/archive.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/materials/chapters.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/materials/classify.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/materials/curation.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/materials/documents.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>入 `backend/app/services/materials/downloads.py`<br>入 `backend/app/services/materials/ocr.py`<br>入 `backend/app/services/materials/parsing.py`<br>入 `backend/app/services/materials/pdf_split.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/limits.py`<br>shared `backend/app/services/platform/heavy_work.py` |
| `backend/app/routers/materials/ocr.py` | shared `backend/app/services/platform/limits.py`<br>shared `backend/app/services/platform/heavy_work.py` |
| `backend/app/routers/materials/packs.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/materials/papers.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/materials/search.py` | 聊 `backend/app/services/agent/research.py`<br>聊 `backend/app/services/agent/websearch.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/materials/subjects.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/review/cram.py` | shared `backend/app/services/platform/entry_compat.py` |
| `backend/app/routers/review/mistakes.py` | shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/idempotency.py`<br>教 `backend/app/services/teaching/plan_execution.py` |
| `backend/app/routers/review/retention.py` | shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/entry_compat.py`<br>shared `backend/app/services/platform/idempotency.py`<br>教 `backend/app/services/teaching/plan_execution.py` |
| `backend/app/routers/review/review.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>知 `backend/app/services/knowledge/knowledge_evidence.py`<br>知 `backend/app/services/knowledge/memory_bank.py`<br>资 `backend/app/services/materials/documents.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/concurrency.py`<br>shared `backend/app/services/platform/entry_compat.py`<br>shared `backend/app/services/platform/idempotency.py`<br>教 `backend/app/services/teaching/plan_execution.py`<br>教 `backend/app/services/teaching/quiz.py`<br>知 `backend/app/services/wisdom/wisdom_observations.py` |
| `backend/app/routers/review/today.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>知 `backend/app/services/knowledge/mastery_policy.py`<br>资 `backend/app/services/materials/documents.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/entry_compat.py` |
| `backend/app/routers/review/word_plan.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/review/words.py` | 聊 `backend/app/services/agent/websearch.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/idempotency.py`<br>教 `backend/app/services/teaching/plan_execution.py` |
| `backend/app/routers/system/data.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/system/quotes.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/system/system.py` | 资 `backend/app/services/materials/embeddings.py`<br>复 `backend/app/services/review/review_queue.py`<br>教 `backend/app/services/teaching/orchestrator.py` |
| `backend/app/routers/teaching/analogies.py` | 资 `backend/app/services/materials/documents.py` |
| `backend/app/routers/teaching/courses.py` | 聊 `backend/app/services/agent/research.py`<br>资 `backend/app/services/materials/documents.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/prompts.py` |
| `backend/app/routers/teaching/good_questions.py` | 资 `backend/app/services/materials/documents.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/teaching/learning.py` | 资 `backend/app/routers/materials/subjects.py`<br>知 `backend/app/services/knowledge/insights.py`<br>知 `backend/app/services/knowledge/knowledge_evidence.py`<br>知 `backend/app/services/knowledge/learning_report.py`<br>知 `backend/app/services/knowledge/profile.py`<br>知 `backend/app/services/knowledge/summarizer.py`<br>资 `backend/app/services/materials/documents.py`<br>资 `backend/app/services/materials/search.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/idempotency.py`<br>复 `backend/app/services/review/mistake_states.py` |
| `backend/app/routers/teaching/learning_plan.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/routers/teaching/questions.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>资 `backend/app/services/materials/chapters.py`<br>资 `backend/app/services/materials/documents.py` |
| `backend/app/routers/teaching/quizzes.py` | 聊 `backend/app/services/agent/workspace.py`<br>知 `backend/app/services/knowledge/knowledge.py`<br>知 `backend/app/services/knowledge/knowledge_evidence.py`<br>知 `backend/app/services/knowledge/memory_bank.py`<br>资 `backend/app/services/materials/chapters.py`<br>资 `backend/app/services/materials/documents.py`<br>资 `backend/app/services/materials/retrieval.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/idempotency.py`<br>复 `backend/app/services/review/mistake_states.py`<br>知 `backend/app/services/wisdom/wisdom_observations.py` |
| `backend/app/routers/teaching/teaching_session.py` | shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/idempotency.py` |
| `backend/app/routers/teaching/writing.py` | shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/idempotency.py` |
| `backend/app/routers/wisdom/wisdom.py` | 资 `backend/app/services/materials/document_profiles.py`<br>shared `backend/app/services/platform/auth_context.py`<br>教 `backend/app/services/teaching/exam_guard.py`<br>shared `backend/app/services/wisdom/wisdom_micro_checks.py`<br>shared `backend/app/services/wisdom/wisdom_router.py` |
| `backend/app/services/agent/agent_actions.py` | shared `backend/app/services/agent/ai_contract.py`<br>知 `backend/app/services/knowledge/memory_lifecycle.py`<br>教 `backend/app/services/teaching/exam_guard.py`<br>教 `backend/app/services/teaching/exam_mode.py`<br>知 `backend/app/services/wisdom/wisdom_memory_md.py`<br>知 `backend/app/services/wisdom/wisdom_observations.py` |
| `backend/app/services/agent/agent_engine.py` | shared `backend/app/services/agent/ai_contract.py`<br>shared `backend/app/services/agent/ai_tools.py`<br>教 `backend/app/services/teaching/exam_guard.py`<br>教 `backend/app/services/teaching/exam_mode.py`<br>shared `backend/app/services/wisdom/wisdom_policy.py` |
| `backend/app/services/agent/agent_stream.py` | 无跨域直接导入 |
| `backend/app/services/agent/ai_tool_code.py` | 资 `backend/app/services/materials/search.py` |
| `backend/app/services/agent/ai_tool_docs.py` | 资 `backend/app/services/materials/documents.py`<br>资 `backend/app/services/materials/retrieval.py`<br>资 `backend/app/services/materials/search.py`<br>聊 `backend/app/services/agent/ai_tool_course.py`<br>教 `backend/app/services/teaching/lesson_refiner.py` |
| `backend/app/services/agent/ai_tool_course.py` | shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/heavy_work.py`<br>教 `backend/app/services/teaching/course_creation.py`<br>教 `backend/app/services/teaching/course_evidence.py`<br>教 `backend/app/services/teaching/course_generation.py`<br>教 `backend/app/services/teaching/course_spec_drafts.py` |
| `backend/app/services/agent/ai_tool_paths.py` | 知 `backend/app/services/knowledge/knowledge_path.py`<br>知 `backend/app/services/knowledge/notes_context.py` |
| `backend/app/services/agent/ai_tool_subjects.py` | 复 `backend/app/services/review/wordbook.py`<br>教 `backend/app/services/teaching/writing.py`<br>知 `backend/app/services/wisdom/wisdom_diagnosis.py`<br>知 `backend/app/services/wisdom/wisdom_scoring.py`<br>知 `backend/app/services/wisdom/wisdom_spine.py` |
| `backend/app/services/agent/ai_tools.py` | 聊 `backend/app/services/agent/agent_actions.py`<br>聊 `backend/app/services/agent/chat_images.py`<br>聊 `backend/app/services/agent/viz_templates.py`<br>聊 `backend/app/services/agent/workspace.py`<br>知 `backend/app/services/knowledge/knowledge.py`<br>知 `backend/app/services/knowledge/mastery_policy.py`<br>知 `backend/app/services/knowledge/memory_bank.py`<br>资 `backend/app/services/materials/retrieval.py`<br>资 `backend/app/services/materials/search.py` |
| `backend/app/services/agent/assistant_ask.py` | 知 `backend/app/services/wisdom/wisdom_observations.py` |
| `backend/app/services/agent/assistant_context.py` | 知 `backend/app/services/knowledge/mastery_overview.py`<br>知 `backend/app/services/knowledge/notes_context.py`<br>教 `backend/app/services/teaching/daily_plan.py` |
| `backend/app/services/agent/assistant_hints.py` | 复 `backend/app/services/review/srs.py` |
| `backend/app/services/agent/chat_context.py` | 资 `backend/app/services/materials/documents.py` |
| `backend/app/services/agent/chat_images.py` | shared `backend/app/services/agent/ai_contract.py`<br>入 `backend/app/services/materials/ocr.py`<br>入 `backend/app/services/materials/ocr_layout.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/agent/chat_router_helpers.py` | shared `backend/app/services/wisdom/wisdom_router.py`<br>教 `backend/app/services/teaching/teaching_visualization.py` |
| `backend/app/services/agent/chat_save.py` | 资 `backend/app/services/materials/documents.py`<br>知 `backend/app/services/wisdom/wisdom_observations.py` |
| `backend/app/services/agent/research.py` | 知 `backend/app/services/knowledge/profile.py`<br>资 `backend/app/services/materials/retrieval.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/auth_service.py`<br>shared `backend/app/services/platform/coverage.py`<br>shared `backend/app/services/platform/prompts.py`<br>shared `backend/app/services/wisdom/wisdom_micro_checks.py`<br>知 `backend/app/services/wisdom/wisdom_observations.py`<br>shared `backend/app/services/wisdom/wisdom_router.py` |
| `backend/app/services/agent/research_web.py` | shared `backend/app/services/platform/coverage.py` |
| `backend/app/services/agent/viz_template_extra.py` | 无跨域直接导入 |
| `backend/app/services/agent/viz_templates.py` | shared `backend/app/services/agent/ai_contract.py` |
| `backend/app/services/agent/web_search_sources.py` | 无跨域直接导入 |
| `backend/app/services/agent/websearch.py` | 入 `backend/app/services/materials/downloads.py`<br>入 `backend/app/services/materials/parsing.py`<br>shared `backend/app/services/platform/user_llm_secrets.py` |
| `backend/app/services/agent/workspace.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/knowledge/insights.py` | shared `backend/app/services/platform/auth_context.py`<br>复 `backend/app/services/review/mistake_states.py` |
| `backend/app/services/knowledge/knowledge.py` | shared `backend/app/services/platform/concurrency.py` |
| `backend/app/services/knowledge/knowledge_evidence.py` | shared `backend/app/services/platform/concurrency.py` |
| `backend/app/services/knowledge/mastery_map.py` | 资 `backend/app/services/materials/documents.py` |
| `backend/app/services/knowledge/mastery_overview.py` | shared `backend/app/services/agent/ai_contract.py`<br>复 `backend/app/services/review/mistake_states.py` |
| `backend/app/services/knowledge/mastery_policy.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/knowledge/memory_bank.py` | shared `backend/app/services/agent/ai_contract.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/knowledge/memory_bank_ops.py` | shared `backend/app/services/agent/ai_contract.py` |
| `backend/app/services/knowledge/notes_context.py` | shared `backend/app/services/agent/ai_contract.py` |
| `backend/app/services/knowledge/profile.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/knowledge/summarizer.py` | shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/prompts.py` |
| `backend/app/services/materials/archive.py` | shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/prompts.py` |
| `backend/app/services/materials/archive_helpers.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>入 `backend/app/services/materials/parsing.py`<br>shared `backend/app/services/platform/prompts.py` |
| `backend/app/services/materials/arxiv.py` | 聊 `backend/app/services/agent/websearch.py` |
| `backend/app/services/materials/categories.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/materials/chapters.py` | 知 `backend/app/services/knowledge/knowledge.py` |
| `backend/app/services/materials/chunking.py` | shared `backend/app/services/platform/sections.py` |
| `backend/app/services/materials/classify.py` | shared `backend/app/services/platform/prompts.py` |
| `backend/app/services/materials/curation_queue.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/materials/document_assistant.py` | 入 `backend/app/services/materials/chunking.py`<br>入 `backend/app/services/materials/parsing.py` |
| `backend/app/services/materials/document_ingest.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>入 `backend/app/services/materials/classify.py`<br>入 `backend/app/services/materials/pdf_split.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/user_llm_secrets.py`<br>shared `backend/app/services/platform/heavy_work.py` |
| `backend/app/services/materials/document_profiles.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/materials/document_repair.py` | 入 `backend/app/services/materials/chunking.py`<br>入 `backend/app/services/materials/ocr.py`<br>入 `backend/app/services/materials/ocr_transcription.py`<br>入 `backend/app/services/materials/ocr_vision.py`<br>入 `backend/app/services/materials/parsing.py`<br>入 `backend/app/services/materials/pdf_layout.py`<br>入 `backend/app/services/materials/pdf_quality.py`<br>入 `backend/app/services/materials/text_clean.py`<br>shared `backend/app/services/platform/limits.py`<br>shared `backend/app/services/platform/heavy_work.py` |
| `backend/app/services/materials/documents.py` | 入 `backend/app/services/materials/chunking.py`<br>入 `backend/app/services/materials/parsing.py`<br>入 `backend/app/services/materials/pdf_quality.py`<br>入 `backend/app/services/materials/text_clean.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/limits.py`<br>shared `backend/app/services/platform/heavy_work.py` |
| `backend/app/services/materials/downloads.py` | shared `backend/app/services/platform/limits.py` |
| `backend/app/services/materials/ocr_transcription.py` | shared `backend/app/config.py`<br>shared `backend/app/llm.py` |
| `backend/app/services/materials/packs.py` | 资 `backend/app/services/materials/documents.py` |
| `backend/app/services/materials/paper_compare.py` | 入 `backend/app/services/materials/parsing.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/limits.py` |
| `backend/app/services/materials/paper_guide.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/materials/papers.py` | 教 `backend/app/routers/teaching/quizzes.py`<br>入 `backend/app/services/materials/downloads.py`<br>入 `backend/app/services/materials/parsing.py`<br>shared `backend/app/services/platform/auth_context.py`<br>教 `backend/app/services/teaching/quiz.py` |
| `backend/app/services/materials/parsing.py` | shared `backend/app/services/platform/limits.py`<br>shared `backend/app/services/platform/heavy_work.py` |
| `backend/app/services/materials/pdf_split.py` | shared `backend/app/services/platform/limits.py` |
| `backend/app/services/materials/retrieval.py` | shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/sections.py` |
| `backend/app/services/materials/summarize.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>shared `backend/app/services/platform/prompts.py` |
| `backend/app/services/platform/entry_compat.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>知 `backend/app/services/knowledge/mastery_policy.py`<br>资 `backend/app/services/materials/chapters.py`<br>复 `backend/app/services/review/review_queue.py`<br>复 `backend/app/services/review/srs.py`<br>复 `backend/app/services/review/wordbook.py`<br>教 `backend/app/services/teaching/plan_policy.py` |
| `backend/app/services/review/cram.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>知 `backend/app/services/knowledge/mastery_policy.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/review/due_service.py` | 复 `backend/app/services/review/review_queue.py` |
| `backend/app/services/review/mistake_redo.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>知 `backend/app/services/knowledge/knowledge_evidence.py` |
| `backend/app/services/review/mistake_states.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/review/mistakes.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>知 `backend/app/services/knowledge/knowledge_evidence.py`<br>资 `backend/app/services/materials/chapters.py`<br>入 `backend/app/services/materials/classify.py`<br>资 `backend/app/services/materials/documents.py`<br>资 `backend/app/services/materials/summarize.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/prompts.py`<br>教 `backend/app/services/teaching/answer_key.py`<br>教 `backend/app/services/teaching/good_questions.py` |
| `backend/app/services/review/retention.py` | 资 `backend/app/services/materials/documents.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/review/review_queue.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/review/srs.py` | shared `backend/app/services/platform/concurrency.py` |
| `backend/app/services/review/study_checkin.py` | 知 `backend/app/services/knowledge/insights.py`<br>知 `backend/app/services/knowledge/knowledge_evidence.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/review/word_sessions.py` | 知 `backend/app/services/knowledge/knowledge_evidence.py` |
| `backend/app/services/review/wordbook.py` | shared `backend/app/services/platform/concurrency.py`<br>shared `backend/app/services/platform/prompts.py` |
| `backend/app/services/teaching/adaptive.py` | 知 `backend/app/services/knowledge/mastery_policy.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/teaching/analogies.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>资 `backend/app/services/materials/documents.py`<br>资 `backend/app/services/materials/summarize.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/teaching/answer_key.py` | 资 `backend/app/services/materials/retrieval.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/sections.py` |
| `backend/app/services/teaching/course_bootstrap.py` | 资 `backend/app/services/materials/documents.py`<br>资 `backend/app/services/materials/retrieval.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/teaching/course_creation.py` | 资 `backend/app/services/materials/documents.py`<br>shared `backend/app/llm.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/heavy_work.py` |
| `backend/app/services/teaching/course_spec_drafts.py` | 资 `backend/app/services/materials/documents.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/teaching/course_selection.py` | 无跨域直接导入 |
| `backend/app/services/teaching/course_evidence.py` | 资 `backend/app/services/materials/documents.py`<br>资 `backend/app/services/materials/retrieval.py` |
| `backend/app/services/teaching/course_block_edit.py` | 聊 `backend/app/services/agent/harness_graph.py`<br>资 `backend/app/services/materials/documents.py`<br>shared `backend/app/llm.py` |
| `backend/app/services/teaching/course_workspace.py` | 资 `backend/app/services/materials/documents.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/prompts.py` |
| `backend/app/services/teaching/course_feedback.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>知 `backend/app/services/knowledge/knowledge_evidence.py`<br>知 `backend/app/services/knowledge/mastery_policy.py`<br>知 `backend/app/services/knowledge/memory_lifecycle.py`<br>知 `backend/app/services/wisdom/wisdom_observations.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/teaching/course_lesson_jobs.py` | 聊 `backend/app/services/agent/harness_graph.py`<br>shared `backend/app/config.py`<br>shared `backend/app/db.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/heavy_work.py`<br>shared `backend/app/services/platform/user_llm_secrets.py` |
| `backend/app/services/teaching/course_lesson_writer.py` | shared `backend/app/llm.py`<br>shared `backend/app/services/platform/prompts.py` |
| `backend/app/services/teaching/lecture_blocks.py` | 无跨域直接导入 |
| `backend/app/services/teaching/course_planning.py` | shared `backend/app/services/platform/prompts.py`<br>教 `backend/app/services/teaching/course_evidence.py`<br>教 `backend/app/services/teaching/course_generation.py`<br>教 `backend/app/services/teaching/course_quality.py` |
| `backend/app/services/teaching/course_quality.py` | 教 `backend/app/services/teaching/course_evidence.py` |
| `backend/app/services/teaching/courses.py` | 资 `backend/app/services/materials/documents.py`<br>资 `backend/app/services/materials/retrieval.py`<br>shared `backend/app/services/platform/auth_context.py`<br>教 `backend/app/services/teaching/course_planning.py` |
| `backend/app/services/teaching/lesson_refiner.py` | 教：复用教域建课、课程进度和考试保护服务<br>教 `backend/app/services/teaching/course_generation.py` |
| `backend/app/services/teaching/daily_plan.py` | 知 `backend/app/services/knowledge/profile.py`<br>复 `backend/app/services/review/srs.py` |
| `backend/app/services/teaching/daily_plan_tasks.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>知 `backend/app/services/knowledge/knowledge_prerequisites.py`<br>知 `backend/app/services/knowledge/mastery_policy.py`<br>复 `backend/app/services/review/mistake_states.py`<br>复 `backend/app/services/review/review_queue.py` |
| `backend/app/services/teaching/exam_grading.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>知 `backend/app/services/knowledge/knowledge_evidence.py`<br>复 `backend/app/services/review/mistake_states.py` |
| `backend/app/services/teaching/exam_mode.py` | 资 `backend/app/services/materials/documents.py`<br>shared `backend/app/services/platform/auth_context.py`<br>shared `backend/app/services/platform/idempotency.py` |
| `backend/app/services/teaching/good_questions.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>资 `backend/app/services/materials/summarize.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/teaching/learning_helpers.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/teaching/learning_suggest.py` | 知 `backend/app/services/knowledge/mastery_policy.py` |
| `backend/app/services/teaching/plan_completion.py` | 复 `backend/app/services/review/mistake_states.py`<br>复 `backend/app/services/review/srs.py` |
| `backend/app/services/teaching/plan_execution.py` | 复 `backend/app/services/review/mistake_states.py`<br>复 `backend/app/services/review/retention.py`<br>复 `backend/app/services/review/srs.py` |
| `backend/app/services/teaching/plan_policy.py` | 知 `backend/app/services/knowledge/mastery_policy.py`<br>知 `backend/app/services/knowledge/profile.py`<br>shared `backend/app/services/review/due_service.py`<br>复 `backend/app/services/review/srs.py` |
| `backend/app/services/teaching/quiz.py` | shared `backend/app/services/platform/prompts.py`<br>复 `backend/app/services/review/srs.py` |
| `backend/app/services/teaching/quiz_export.py` | 聊 `backend/app/services/agent/workspace.py`<br>资 `backend/app/services/materials/documents.py` |
| `backend/app/services/teaching/session_machine.py` | 知 `backend/app/services/knowledge/knowledge_evidence.py` |
| `backend/app/services/teaching/teaching.py` | shared `backend/app/services/platform/coverage.py` |
| `backend/app/services/teaching/teaching_parsing.py` | shared `backend/app/services/platform/coverage.py` |
| `backend/app/services/teaching/variants.py` | 知 `backend/app/services/knowledge/knowledge.py`<br>资 `backend/app/services/materials/documents.py`<br>资 `backend/app/services/materials/retrieval.py`<br>资 `backend/app/services/materials/summarize.py`<br>复 `backend/app/services/review/mistake_states.py` |
| `backend/app/services/teaching/writing.py` | 资 `backend/app/services/materials/summarize.py`<br>shared `backend/app/services/platform/prompts.py`<br>知 `backend/app/services/wisdom/wisdom_observations.py` |
| `backend/app/services/wisdom/wisdom_clustering.py` | shared `backend/app/services/platform/auth_context.py`<br>教 `backend/app/services/teaching/exam_guard.py` |
| `backend/app/services/wisdom/wisdom_diagnosis.py` | shared `backend/app/services/platform/auth_context.py`<br>教 `backend/app/services/teaching/exam_guard.py`<br>shared `backend/app/services/wisdom/wisdom_micro_checks.py` |
| `backend/app/services/wisdom/wisdom_links.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/wisdom/wisdom_memory_md.py` | 聊 `backend/app/services/agent/workspace.py` |
| `backend/app/services/wisdom/wisdom_micro_checks.py` | 知 `backend/app/services/knowledge/knowledge_evidence.py`<br>教 `backend/app/services/teaching/exam_guard.py`<br>知 `backend/app/services/wisdom/wisdom_diagnosis.py`<br>知 `backend/app/services/wisdom/wisdom_observations.py`<br>知 `backend/app/services/wisdom/wisdom_scoring.py`<br>知 `backend/app/services/wisdom/wisdom_spine.py` |
| `backend/app/services/wisdom/wisdom_observations.py` | shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/wisdom/wisdom_router.py` | 知 `backend/app/services/knowledge/memory_lifecycle.py`<br>资 `backend/app/services/materials/retrieval.py`<br>教 `backend/app/services/teaching/exam_mode.py`<br>知 `backend/app/services/wisdom/wisdom_diagnosis.py`<br>知 `backend/app/services/wisdom/wisdom_graph_algo.py`<br>知 `backend/app/services/wisdom/wisdom_links.py`<br>知 `backend/app/services/wisdom/wisdom_scoring.py`<br>知 `backend/app/services/wisdom/wisdom_spine.py` |
| `backend/app/services/wisdom/wisdom_router_helpers.py` | 资 `backend/app/services/materials/retrieval.py` |
| `backend/app/services/wisdom/wisdom_spine.py` | 资 `backend/app/services/materials/document_profiles.py`<br>shared `backend/app/services/platform/auth_context.py` |
| `backend/app/services/agent/ai_contract.py` | shared `backend/app/services/platform/heavy_work.py` |
| `backend/app/services/teaching/course_generation.py` | shared `backend/app/llm.py`<br>shared `backend/app/services/platform/heavy_work.py` |
| `backend/app/llm.py` | 资 `backend/app/services/materials/downloads.py`<br>shared `backend/app/services/platform/user_llm_secrets.py`<br>教 `backend/app/services/teaching/course_planning.py`、`backend/app/services/teaching/course_lesson_writer.py`（FakeLLM 测试分支） |
<!-- architecture-dependencies:end -->

Q11：知域 `AiNote` 独立于 `KnowledgeNote`、`KnowledgeEvidence`；`ReviewItem.note_id` 只关联已定稿学习材料，不改变 SRS 或六档。生成、编辑、确认沿 `routers/knowledge/notes`，默认响应剥离答案；复习材料读取走 `/notes/review/{item_id}`，旧复习响应字段保持冻结。完整契约见 `docs/design/q11-notes-design.md`。

## 重叠状态拥有者与收敛方向

| 状态/指标 | 当前拥有者与实际源码 | 后续 deprecated/保留方向（本次未执行） |
|---|---|---|
| 旧五级理解状态 | 当前有效 understanding_status 已换六档；db.migrate_b1_schema 保留 legacy_understanding_status，并对未知旧值重置/标记校准。R1 中 mastery_policy 与 adaptive 对旧词/未知状态统一保守回退最低档，不将其作为权威。 | 旧五级为 legacy/deprecated 只读迁移来源，不再作为新认证口径；旧词仅保留迁移/审计来源。本次不删字段。 |
| 六档理解状态 | 知域 knowledge_evidence 的 STATUSES、计算/写入/重算；KnowledgePoint 的 understanding_status/calibrated/explained_at 等持久化，知识接口提供重算/讲解判定，mastery_map 展示。 | 保留为知识点能力认证唯一口径；调用方交原始证据。实现存在不代表运行库回填/发布验收已完成。 |
| 数值 mastery 0–100 | R1：KnowledgePoint.mastery 列与 knowledge.mastery_of/touch、SQLite UDF 保留为 deprecated 兼容缓存/展示；业务判断统一走 mastery_policy，不读数值缓存。 | R1 已迁移薄弱筛选、推荐和业务排序；归档/知识点响应的旧数值展示标明 legacy，不参与认证。 |
| SRS learning/mastered | 复域 srs.schedule/_schedule 拥有 ReviewItem 的状态、间隔、连续正确；review_queue 管配额/到期。quality 可覆盖调度是否通过。 | 保留调度含义，不作为六档/复做通过依据；不因六档改算法。质量自评不能推出独立正确。 |
| pending/corrected/redo_passed | 复域 mistake_states 拥有独立 MistakeState 表、轮次和转态审计；测验/块题/复习错答已有接入，订正与新独立复做门禁已见源码。迁移脚本只回填 pending。 | 保留，独立于 SRS/六档；旧“mastered=错题已解决”解释 deprecated。迁移是否运行须另验，本次未执行。 |
| check/retention 延迟复测 | 复域 retention 以 learning_events 保存排期/答案/判定；submit_retention 未直接写 knowledge_evidence。“已巩固”文案不自动升六档。 | 保留排期；后续统一证据时核验题目/独立性/时间/去重，不按事件数直接升级。 |
| 生词 mastery/SRS | 复域 wordbook 的 UserWord/WordReview、独立数值指标和调度，不是 KnowledgePoint 六档。 | 保留对象差异；统一需另立方案，本次不强行替换。 |

当前六档代码门槛：任意可用证据至少“见过”；非 self/explain/review 来源的正确证据可到“能跟做”；source 为 quiz/photo，且明确 independent、正确、无提示/无答案的证据，1 条到“能独立做”，2 条且跨度至少 24 小时到“熟练稳定”，3 条且有 explained_at 到“能讲明白”。review/variant/correction 等在写入/回溯时的规范化需核实，不能仅由来源名称推定一定计入高档。显式升档请求最多一步；完整历史重算按可支持最高档计算。

## 文档漂移与未完成边界

- 旧 STATUS/宪章及移植方案有“六档/三态待实施”“无独立 mistakes 表”等历史口径；当前工作区已出现 B1 证据/迁移与 B2 mistake_states/每日任务实现。结论仅为“源码已有实现，部署、真实回填及整批验收须另确认”，既不能重复列成没有代码，也不能宣告上线。本次不读写运行数据库或改宪章。
- 移植方案中的引文语义支持、B3 页级索引/五步骨架、B4 报告增强仍需按验收逐项确认。现有页定位、词面覆盖/引文匹配和报告不足以证明目标全部完成；本次不实施它们。
- 归属是主责，一个模块只归一域；混合职责/跨域调用保留记录，拆分须独立验收。ORM/Schema 仍集中，尚未实行物理模块隔离或依赖禁止规则。

## 可重复核验

运行 `.venv\Scripts\python.exe scripts/check_architecture.py`。仅标准库、文件系统和 AST，不导入应用、不启动服务、不联网、不写业务数据；可从任意目录运行。检查全部文件映射、重复/不存在/越界路径、非法域/类型、包标记类型、迁移 CLI 和 main 静态注册与 APIRouter 定义。动态注册表达式不能解析时明确失败，不猜数量。退出 0 表示清单/注册通过，1 表示漂移或读取/语法失败；输出文件覆盖、router 对象/文件数、服务分类数和域数量。依赖表是盘点快照，脚本不验证依赖允许性或业务正确性，增删模块须同步本表。
