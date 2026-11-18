# AI-learner 技术决策集（为什么这样做）

> 用途：解释"为什么选它、放弃了什么、代价是什么"。**不重复**架构清点（`docs/ARCHITECTURE.md`）、
> 数据模型（`docs/project-brain/DATABASE.md`）、上手步骤（`DEVELOPMENT_GUIDE.md`）。
> 基线 HEAD `472208d`（2026-11-15），整理于 2026-11-18。证据写仓库相对路径；
> 源码/文档/日志无法自证的标 **【待确认】**。历史原因优先引用当时裁决原文——**代价是本文件重点**。
>
> **关于 `AGENTS.md`**：该文件正在迁移为平台无关版本，旧第 1–21 节原文已归档到
> `docs/project-brain/_ARCHIVE_dsh-workflow-agents.md`。本文引用 `AGENTS.md` §N 时均为**旧编号**，
> 请按归档文件对应小节核对；新文件的分节名不同。

---

## 1. 技术栈：FastAPI + SQLite + React18/TS/Vite（本地优先）

**背景与候选**：单用户、Windows 本机、双击即用、资料不出机器。桌面壳（Electron/Tauri）、Django、
Node 全栈、公网 SaaS 都讨论过；桌面封装被明确**后置**到"基础功能完成、确定封装 Exe 阶段"
（`docs/design/decisions-2026-11-12.md` §5）。

**选择**：`backend/app/main.py` 单 FastAPI + SQLAlchemy 2.0 + SQLite(WAL)；前端独立 Vite/React SPA，
生产由 FastAPI 托管 `frontend/dist`；`start.bat` 建 venv、装依赖、构建前端、拉起 uvicorn（`start.bat:11-88`）。

**原因**：① 备份单位就是一个文件（`data/study.db` + `data/uploads/`）；② 解析/OCR 生态在 Python
（pdfplumber、python-docx、rapidocr_onnxruntime）；③ 单进程够用（`config.py:30-33` 固定
`127.0.0.1:8000`、`DEFAULT_USER_ID=local`）；④ 讲解/热力图交互多，模板渲染不如 React。

**代价**：① **没有 Alembic**——迁移是启动期幂等 `ALTER TABLE`（`db.py:189-273` 约 60 行列清单 +
三段专用迁移），`db.py` 381 行全靠人工审阅，`subjects.category_id` 是唯一"失败即阻断启动"的特例
（`db.py:264-273`）；② **依赖停在 2024-12～2025-01**，全 pin 且**无 lockfile/hash/pip-audit**
（`docs/audit/health-backend.md` §7.1 记停滞约 22 个月）；③ **前端必须 build 才生效**
（`start.bat:49` 仅在 `dist/index.html` 缺失时构建）；④ **SQLite 单写者**，靠 WAL +
`BEGIN IMMEDIATE` 串行，写竞争时 `db.py:374-378` 返回 503 + `Retry-After`。

**证据**：`backend/app/main.py`、`backend/app/config.py`、`backend/app/db.py`、`start.bat`。

---

## 2. 单用户本地数据与隐私

**背景与候选**：材料均为个人真实资料，用户要求"只在本机处理，不外传"（`decisions` §8.6）。
候选：账号体系+云端 / 本地单用户但预留 `user_id` / 纯本地无用户概念。

**选择**：预留 `user_id`、**不做鉴权**。用户取自服务端 `default_user_id`，客户端不得自报
`user_id`（`docs/design/s2-categories.md`、`docs/design/q9-assistant-design.md` §1）；
`docs/PROJECT-CHARTER.md` §八 明确"不做账号体系、公网多用户"。

**原因**：铁律"证据说话"依赖"一个学生一份档案"，多租户会把配额、证据、调度全部复杂化；
保留 `user_id` 列是为了未来迁移不重建表。

**代价**：① **真实事故**——真实学习库快照（33MB，含聊天/作答/档案）曾被 git 跟踪并进入 1.20.1
历史，处置为停止跟踪 + gitignore + **重写历史**（`.git` 67M→41M，`docs/audit/health-data-docs.md` §7.1）；
② **隐私口径有缝隙**——文件与索引不出机器，但讲解/判分/笔记会把片段发往 DeepSeek API
（`llm.py:18-27`），联网搜索可选 Tavily（`config.py:24-26`）；对外若仍写"只在本机处理"会被理解为
"字节不出网"，**【待确认】**是否已收窄表述；③ **密钥**：`.env` 已 gitignore，导出/导入主动排除
密钥字段（`services/data_guard.py:39-41`），但 `config.py:38-40` 的 `task_token_secret` 为空时回落
内置常量（仅多用户部署有风险）；另有"查询脚本异常打印含密钥配置……相关 API 密钥需要轮换"的记录
（`docs/STATUS.md` F2 段）——**是否已轮换【待确认】**；④ 单用户≠安全边界，
`quiz-exam-mode-ruling.md` §6.2 直言"不阻止用户打开外部资料、控制台或 SQLite"。

**证据**：`backend/app/config.py`、`services/data_guard.py`、`docs/audit/health-data-docs.md` §七。

---

## 3. 资料三层与入库清洗

**背景与候选**：真实资料混 emoji、颜文字、页眉页脚、`□` 未识别字形，直接切片污染检索与讲解。
候选：只存原文检索时临时洗 / 只存清洗稿 / 三层并存。

**选择**：三层并存。原始层永久保留，清洗层写 `documents.content_clean` + `clean_stats`，教学层由
清洗层派生；清洗**只删装饰**（emoji/颜文字/装饰符号/页眉页脚/重复行/未识别字形），**不改事实、
不删句子**，公式与代码白名单保留，详情页可切原文↔净化稿（`decisions` §19）。

**原因**：可回溯是"不编造"的物理保障；只做低风险变换，高风险改写一律"建议+确认"
（`docs/design/ia-and-automation-spec.md` §9.5）。

**代价**：① **事故**——清洗把 `ε`、`−` 当装饰删掉，dry-run 人工比对发现，随后加数学符号白名单 +
公式整段保护 + "数学 token 守恒"断言，重算 40 份（`docs/AI-learner-Beta1.23-开发日志.md` §4）；
② **由此立硬规则**（数据迁移硬规则，旧 `AGENTS.md` §21）：改写既有数据必须 dry-run → 人工比对 3 条样例 →
语义守恒断言 → `--apply` → 抽查 → 可 `--reset`，"违反本条 = 事故，不是'小疏忽'"；③ **定位退化**——正文双份，
老 chunk `locator` 变 `清洗层#N`、**不再保留原页码**（`docs/checkpoints/2026-11-15-1620-stop.md`），
"引用点回原文页"实际降级；④ 老库需离线回填（`db.py:79-90` + `scripts/backfill_clean_text.py`，须幂等）。

**证据**：`decisions` §19、`services/text_clean.py`、`db.py:79-90`、
数据迁移硬规则（旧 `AGENTS.md` §21，归档见 `_ARCHIVE_dsh-workflow-agents.md`）。

---

## 4. 分类树：邻接表 + 任意层级 + 可逆迁移

**背景与候选**：原 `subjects`/`chapters` 只有两级，用户要"像文件管理器"的任意层级。候选：物化路径 /
嵌套集 / 闭包表 / 邻接表。Codex 推荐邻接树、物化路径后置（`ia-and-automation-spec.md` §9.0）。

**选择**：邻接表 + 三道资源闸门。`categories(parent_id 外键 RESTRICT)`，写请求先 `BEGIN IMMEDIATE`；
深度/节点数/总量由 `config.py:34-36` 的 `CATEGORY_MAX_DEPTH=12 / MAX_NODES=1000 / MAX_TOTAL=10000`
限制。迁移 preview（只读）→ 用户编辑 proposal → apply（单事务）→ rollback（逐项校验，冲突 409），
同一 proposal 哈希幂等（`docs/design/s2-categories.md`）。

**原因**：移动子树只改一行 `parent_id`；"先确认再落地 + 快照可回滚"对应"不编造、可追溯"。

**代价**：① **"任意层级"实际有上限 12 层**，与产品话术有差，是否明示【待确认】；② **"旧结构永久只读"
未落全**——`s2-categories.md` 自述仅分类与迁移入口落实，业务写接口未封禁，"已向用户提出澄清，
仍待确认"；③ **回滚不是万能的**——迁移后有结构/归属编辑时回滚 409，需人工处理；④ 子孙计数是多次
查询 + Python 汇总，靠 `children_truncated` + 懒加载规避无界展开。

**证据**：`docs/design/s2-categories.md`、`config.py:34-36`、`backend/app/router_categories.py`。

---

## 5. 六档掌握度与证据门禁

**背景与候选**：早期并存六档字符串、五档 legacy、0–100 百分比、字面量副本四套表示，以及三套互不
等价的"薄弱"判据，同一用户会看到两份不同的薄弱点（`health-backend.md` §4.1）。候选：保留百分比 /
五级量表 / 六档+证据门禁 / IRT·BKT 概率模型。

**选择**：六档+门禁，`STATUSES` 是唯一权威（`services/knowledge_evidence.py:19`），判定为**纯函数
重放** `calculate_understanding()`（同文件 35-56 行）：

| 档位 | 进入条件 |
|---|---|
| 见过 | 有任意证据 |
| 能跟做 | 有非 self/explain/review 的正确证据 |
| 能独立做 | ≥1 条 `source∈{quiz,photo}` + `independent=True` + 未用提示 + 未看答案 |
| 熟练稳定 | 上述成功 ≥2 条且首末跨度 ≥24h |
| 能讲明白 | ≥3 条 + `explained_at` 非空 |

跳档请求压回一档，写证据有 `dedupe_key` 幂等；百分比列标 deprecated 仅供展示
（`services/mastery_policy.py` 头注："Legacy numeric mastery and five-level history never determine weakness"）。

**原因**：自评与上课不等于会做；纯函数重放意味着任何证据都能复算，历史不会漂。

**代价**：① **收口耗掉整个重构批次 R1**（新增 `mastery_policy.py`，今日任务/画像/报告/日周学情/
冲刺/计划/推荐/自适应/热力图全部改判据，`docs/AI-learner-Beta1.22-开发日志.md` R1 段）；
② **legacy 未物理消灭**——`chat_context.py:38`（注释 Legacy display only）、`knowledge.py:110/310`、
`profile.py:73` 仍读写百分比，只是不参与判据；③ **体验代价**——学完一节可能仍停在"见过/能跟做"，
易被误解为"系统没反应"，`DESIGN-SYSTEM.md` §6 反模式 10 专门提醒"把没学过当弱项"；
④ **数据太稀**——STATUS §五记"12 条证据仅覆盖 1 个知识点，13 个待校准"，门禁硬但看板很空。

**证据**：`services/knowledge_evidence.py`、`services/mastery_policy.py`、`health-backend.md` §4.1、
`health-check-summary.md` R1、`docs/STATUS.md` §五。

---

## 6. 防剧透铁律（答案隔离）

**背景**：讲解/检查点/判分若带答案，按 F12 就能抄，证据与掌握度全废。铁律原文见
`docs/PROJECT-CHARTER.md` §四.3：不得返回答案或评分锚点；"查看解析"须显式请求且揭示后不算独立掌握。

**选择**（分层落实）：① **DTO 白名单**——题目用显式字段模型，不序列化 ORM `__dict__`；考试进行中
用独立 `ExamQuestionOut/ExamProgressOut`，`kp_analysis` 任何情况都不下发（`quiz-exam-mode-ruling.md`
§6.1）；② **揭示是显式动作**——`/review/items/{id}/check` 留 `answer_revealed` 事实，揭示后不认证独立；
③ **角色隔离**——审核员可见答案依据但看不到学生作答，讲解老师看不到 rubric 锚点（`s3-orchestrator.md`）；
④ **附件按"完整参数域"审查**——整个可操作域能直接复现当前题求解的题组不准入，换初始参数不够
（`f2-negotiation/codex-ruling.md` §10.1）；第 2 题 `(2x+3y)^4` 实测可被组件直接求解，**F2-A 上线
因此被阻断**，最终改三题独立测验 + 检查点作答期间折叠附件（方案 Z）。

**原因**：答案隔离是"证据说话"的前置条件；没有它，六档与 SRS 都是假的。

**代价**：① 同一实体多套 DTO（题目/试卷/复习/考试），字段改动要同步多处；② UX 变差——必须点
"查看解析"且点了不算独立，提示要服务端登记 `used_hint/used_answer`、前端 false 无法清除
（`ai-intelligence-ruling.md` §5）；③ 内容准入变人工活——附件逐题组审核 + 私有摘要绑定，生产
`bindings` 至今为空（`docs/STATUS.md` F2 段）；④ 历史口径残留——`kp_analysis` 在旧 quiz 接口仍存在
（新响应已移除，Beta1.23 日志 §6 第 6 条）。

**证据**：`PROJECT-CHARTER.md` §四.3、`s3-orchestrator.md`、`quiz-exam-mode-ruling.md` §6、
`docs/checkpoints/2026-11-15-f2-a-production-blocked.md`。

---

## 7. RAG：chunk + FTS5（可选本地向量），未上向量库

**背景与候选**：要在几十份资料、上千片段里检索原文支撑讲解与引用，且不能加运维负担。候选：外挂
向量库（Chroma/Milvus/pgvector）/ 云 embedding API + 向量库 / 纯 FTS5 / FTS5 + 本地小模型混合。

**选择**：FTS5 + 可选本地向量。切片固定 80 字重叠（`services/chunking.py:65` 注明这是与 `chunk_fts`、
答案键定位的既有契约）；`chunk_fts` 用 **FTS5 + tokenize='trigram'**（`db.py:280-285`），先
`MATCH ... ORDER BY bm25()`，若 `embeddings.is_available()` 再对 `Chunk.embedding` 打分融合
（`services/retrieval.py:95-120`）；向量为本地 fastembed（bge-small-zh-v1.5），存 BLOB，**无 ANN 索引**。

**原因**：trigram 免分词、索引与正文同库（备份/导出天然一致）、`EMBEDDINGS=auto` 时"装了 fastembed
走混合，否则自动退化为 FTS5"（`.env.example`），零依赖也能跑——直接支撑 `start.bat` 的可选安装（2.5 步）。

**代价**：① **语义召回弱**——纯 FTS5 检索不到同义改写，混合检索在 Python 里逐行读 `embedding` 算
相似度，规模一大即退化为全表扫描（`retrieval.py:119-120` 无索引可走），**【待确认】**是否有阈值/降级；
② **索引一致性脆弱**——FTS 是影子表，删除/重索引须手写同步（`documents.py:121`、
`curation_changes.py:52/80/108/191`），实测出现 **936 vs 907 的 29 行孤儿**（`health-data-docs.md` D1），
靠 `JOIN chunks` 兜住但污染 BM25 统计；③ 首次用 fastembed 要下约 100MB 模型
（`requirements-embeddings.txt`）到 `data/models/`；④ 混合检索让"为什么被召回"更难解释，与"引用可追溯"有张力。

**证据**：`db.py:280-285`、`services/retrieval.py`、`services/chunking.py`、`config.py:27-29`、
`docs/audit/health-data-docs.md` §2.4。

---

## 8. 编排层：生成 → 审核 → 修订（单模型多角色）

**背景与候选**：出题/讲解质量不稳，各功能自写"生成+自检+重试"，重复且不可观测。候选：单一大提示 /
每功能自写多轮 / 统一编排层 / 多 Agent 自由对话。

**选择**：统一编排的**受控协商**——generator → 规则验证 → reviewer（通过，或打回+问题分类+严重度+
定位+修改要求）→ reviser **只能改审核点名的字段**（代码检查越权）；默认最多两次审核；达轮次/时限/
预算/协议失败时用业务规则重校验并标 `degraded`；**规则失败必须失败或退回安全模板，不能把"模型未通过"
伪装成"审核通过"**（`docs/design/s3-orchestrator.md`）。信息隔离：generator 不收 rubric 锚点，reviewer
不收学生作答。统计走 `GET /api/system/orchestrator/stats`（打回率与 degraded 比例分母不同，"不应混用"）。

**原因**：单模型多次调用比多模型便宜可控；统一协议才能统计打回率；"审核只看题目与依据"既查质量又不泄答案。

**代价**：① **成本与延迟翻倍**（一次出题可能 2 次审核 + 1 次修订）；② **默认关闭**——
`config.py:19 orchestrator_enabled=False`，关闭时与旧路径一致（Beta1.22 日志 §4），即"统一编排"是
**可用能力而非既成事实**，生产是否开启【待确认】；③ **统计不持久**（单进程累计、重启清零、多 worker
各自计数，不能当审计日志）；④ 规则校验只证明结构/来源，不代替语义正确——"审核通过"仍不等于内容正确。

**证据**：`docs/design/s3-orchestrator.md`、`decisions` §4、`services/orchestrator.py`、`config.py:19`。

---

## 9. 应用内 AI 工具层：只做 L1（建议卡），不做 L2/L3

**背景与候选**：首页 AI 曾是无语境聊天、答得空泛（`DESIGN-SYSTEM.md` §6 反模式 8）；根因不是模型弱
而是**读不到学习状态**。分级：L0 只读问答（已有）／L1 建议卡（本批）／L2 连续只读自主规划（草案写
"本批做"，被 §27 推翻）／L3 后台自主。`decisions` §27 用户定：**L1**。

**选择**：第一批只开 **5 个只读工具**，服务端按**固定配方**调用，不开放"模型读完结果自行挑下一个工具"；
共享 `ToolBudget`（单请求 ≤8、单回合 ≤5），`chat_once` 最多 2 次真实请求、40 秒总期限，超限/格式/引用
失败一律安全降级（`ai-intelligence-ruling.md` §4/§7；`q9-assistant-design.md` §1-§3）。动作卡只能来自
服务器白名单，目标只能由本轮合法引用生成，**不信任模型生成的 href**；写操作一律"预览→用户确认→
幂等→审计→可回滚"。

**原因**：L1 的下限可保证；L2/L3 需要"每次写都有回滚与审计"的设施，当时没有。

**代价**：① **能力受限**——不能自动整理、不能自主补课，只能建议；② **保守锁定**——存在未结束作答时
**所有入口（含 home）返回 409**，文档自承"会阻止与活动题不相关的问答，是明确的接入限制"
（`q9-assistant-design.md` §3）；③ **真实缺陷**——该守卫曾"过严导致首页助手永久 409"，是 2026-11-15
抓到的 4 个真缺陷之一（`docs/checkpoints/2026-11-15-1620-stop.md`），后放宽为仅 course/review + 近 2 小时；
④ **提醒是模板不是模型**——三类确定性信号 + 每天 ≤3 次 + `ai_hint_ledger` 原子领取，零 LLM 成本但文案
僵硬，"签发即消耗、不因网络丢包退还"。

**证据**：`agent-tool-layer-spec.md`、`ai-intelligence-ruling.md` §4/§6/§7、`q9-assistant-design.md`、`decisions` §27。

---

## 10. 笔记生成：AI 草稿 → 学生确认 → 定稿

**背景与候选**：学生要"考前能看的一章东西"而非知识点列表。候选：知识点页堆摘要 / 独立"考试救急"
功能 / 章级 AI 笔记库。`decisions` §25 **明确否定**独立考试救急功能（"那只是类比/动机"）。

**选择**：章级笔记库。内容 = 资料提炼的重难点 + 学生真实疑难（错题/薄弱/提问）；固定 8 段结构
（`summary/points/why_it_matters/how_to_use/pitfalls/example/citations/self_check`，`DESIGN-SYSTEM.md` §5）；
状态机 `草稿→学生确认→定稿`，定稿才可进复习/导出；`ai_notes` 带 `status/degraded/version/llm_calls`，
并发编辑 409，生成失败**降级为骨架**而非空白。

**原因**："合并成学科大笔记"要求可合并、可追溯（CHARTER §六.3），故必须结构化 + 引用 + 章节 front matter。

**代价**：不能自动发布（学生必须确认）；"知识点不在笔记页重复出现"只靠设计约束、代码不强制；
`example.answer`/`self_check.a` 是内容结构**不能当学生响应结构**下发（`ai-intelligence-ruling.md` §1）；
生成预算 ≤2 次 LLM，长章节可能骨架降级。

**证据**：`decisions` §25、`DESIGN-SYSTEM.md` §5、`backend/app/router_notes.py`、Beta1.23 日志 §3。

---

## 11. 单词学习：目标驱动的周计划 + 两阶段会话

**背景与候选**：旧英语页是孤立"闪卡/选择题"两 tab，无目标、无进度、证据不分层。候选：SM-2 生词本
自驱 / 固定每日 20 词 / 目标驱动 + 两阶段。

**选择**：目标驱动。`word_goals`（每周 1–5000 词，CET4/CET6）→ **只排工作日**
（`ceil(target_per_week/5)`，100/周→20/天→10 词×2 组，余数成尾组）；两阶段**闪卡自检（认识/模糊/
不认识）→ 选择题**（认识的随机抽最多 2 词验证，其余全测）；**闪卡自评不计掌握度，只有服务端选择题
判分写证据**（`source=lesson`、`detail.kind=word`、`independent=true`、`hint/answer=false`、
`dedupe_key=word-session:{sid}:{word_id}`）；每周自动阶段小测（性质同随堂测，不锁问答）
（`q1-word-plan-design.md`、`decisions` §17）。

**原因**：目标给出"今天做完没有"的确定性；闪卡轻、选择题硬，两段把"自评"与"证据"分开；不改
`user_words` 的 SRS 语义——单词 SRS 与知识点六档是两套账。

**代价**：**5 张新表**（goals/completions/stage_quizzes/plan_days/learning_sessions，`create_all` 幂等建表）；
周测阈值 `STAGE_THRESHOLD=10` 是**工程默认**、产品是否确认【待确认】；**不调 LLM**（题目来自本地词条，
题型单一）；**前端未验收**（`docs/checkpoints/2026-11-15-1620-stop.md` 未完成清单第 1 条）；
SQLite 下靠 `BEGIN IMMEDIATE` + 唯一约束，**PostgreSQL 未验证**。

**证据**：`decisions` §17、`q1-word-plan-design.md`、`backend/app/router_word_plan.py`。

---

## 12. 考试模式：随堂测 vs 小测验，服务端时钟权威

**背景与候选**：用户要"模拟半期卷按考试时间交卷"，与"随堂检查要能随时提问"直接冲突。候选：全都锁 /
都不锁 / 分两类活动。

**选择**：分两类（`decisions` §14–§16、`quiz-exam-mode-ruling.md` §1-§2）。随堂测（formative）允许
问答与可视化、不计时；小测验（summative）锁问答、禁可视化，三选一时长（建议/自定义/严格），仅严格
模式倒计时并到点封卷。技术要点：① **服务端时间是唯一权威**——截止 `started_at+time_limit_seconds`，
`now>=deadline` 后任何读写以已确认草稿**惰性封卷**、忽略迟到答案，**无定时任务/消息队列**；② **开考即
落库**——复用 `QuizAttempt` + 新增 mode/时间/草稿/判分租约列，草稿 `revision` CAS，同一用户最多一场
进行中（部分唯一索引）；③ **答案隔离**——进行中走白名单，提交不自动揭答案，显式 GET answers/reveal 才给；
④ **未答不计入正确率分母**、不写证据、不进错题，判分用租约 + token fencing，失败 202 保留答案、显式
reconcile 重试；⑤ **全局守卫**——`db.get_db` 里 `guard_request` 从**持久活动考试**派生锁，问答/可视化 409。

**原因**：客户端时间不可信、刷新即失忆；但项目不许常驻后台任务，于是选"请求触发封卷"。

**代价**：**没有请求就没有封卷**（"后端停机时不能按秒完成封卷"，同文件 §4/§11）；**默认关**
（`config.py:20 exam_mode_enabled=False`）；**前端未接**（自动交卷/服务端时钟/草稿 CAS 展示），生产库
也未做 exam 迁移（`docs/checkpoints/2026-11-15-1620-stop.md`）；**不能宣称防作弊**（"不阻止用户打开
外部资料、控制台或 SQLite"）；守卫边界很细（另一标签有 summative 时，随堂测也须先结束考试才能求助）。

**证据**：`decisions` §14–§16、`quiz-exam-mode-ruling.md`、`services/exam_mode.py`、`services/exam_guard.py`、`config.py:20`。

---

## 13. 交互可视化（F2）：数据驱动 + 静态注册表，拒绝 AI 生成代码

**背景与候选**：想在讲解里放可调参数的示意图（如二项式展开），但要绝对防"用组件直接算出答案"。
三方案加权分（`f2-negotiation/codex-ruling.md` §3；权重 成本25/维护25/扩展15/复杂度20/收益15）：
A 直接嵌组件 **3.90** / B 统一执行平台先行 **2.00** / **C 小附件契约 + 学科局部计算 + 探索延后 4.15**。

**选择**：C，D1–D8 裁决：① **只允许数据驱动**（`{id, schema_version, kind, params, fallback_md}` +
`binomial` 一个正式 kind），**禁止 URL、远端组件、HTML、JS、函数体、动态 import、任意公式求值**；
② **静态映射表 + 类型守卫 + 穷尽分派**，不做运行时 `register`/插件发现（D5）；③ **服务端审核并筛选
附件**，坏附件显式降级为受信固定说明，不"尽力显示原文"（D7）；④ **顺序固定**——讲解正文及原检查点 →
阅读标记 → 折叠附件 → 配套练习，默认折叠，**不设"我看明白了"按钮**（D3/D4）；⑤ **本地操作不持久化、
不自动送 AI**，F2 不建探索 HTTP 入口（D6）；⑥ **C++ 本轮零资产**（D8）。"不在前端执行任意 AI 生成
代码"另写进工具层规格 §七。

**原因**：只有"数据 + 受信组件"才能把"能不能算出答案"变成可审查的有限问题；B 会在只有一个消费者时
就锁定未经验证的模型（"公共计算、撤销、播放、轨迹与状态机必须等真实复用"）。

**代价**：**生产至今未开放附件**（真实审核组合未完成、`bindings=[]`，`docs/STATUS.md` F2 段）；
**接入被行数卡住**（`services/teaching.py` 当时 1078/1080，"不得靠抬高上限容纳接线"，只能最小抽取）；
**内容审查不可自动化**（"语义是否教学适宜由 Lead 组织人工验收，不能靠 hash 证明"）；**能力很窄**
（一个 kind、最多 2 个附件、每项 8KiB）。

**证据**：`codex-ruling.md`（D1–D8、§10、§12）、`lead-round2.md`、`decisions` §12–§13、
`docs/checkpoints/2026-11-15-f2-a-production-blocked.md`。

---

## 14. 工作流与验证：门禁 + 独立验收 + dry-run 迁移

**背景与候选**：多执行者（Codex/子代理/Lead）并行，最常见的失败不是写错而是"自己说通过"。候选：
相信执行者自测 / CI 全自动 / 人工门禁 + 独立审查 + 验收分离（本机无 CI）。

**选择**：③ 并写成硬规则——**门禁** `scripts/quality_gate.py`（Ruff、ESLint 恒 SKIP、tsc、行数、架构、
pytest；单步失败继续跑其余，任一 FAIL 退 1；`--fast`/`--no-tests` 跳过 pytest 但保留其余）；**独立审查**
（实现者不自签，Lead 五项清单，最终验收归 PO，旧 `AGENTS.md` §17-§18）；**独占窗口**（全量门禁时停
子代理/Codex/构建，旧 §12）；**dry-run 迁移**（旧 §21）；**留档**（STATUS / 检查点 / 开发日志 / `docs/ops/task-ledger.jsonl`）。

**原因**：真实故障多数不是代码错，而是"没验证就宣称通过"——如 WIP 混合提交 `e52ebe4` 含四路半成品
且未过门禁，恢复时必须"先跑全量再决定"（`docs/checkpoints/2026-11-12-2350-pause.md`）。

**代价**：**慢**（全量门禁 139s → 291s（3004 用例）→ 曾 577s，期间不能并行）；**降级即绿灯**
（`--fast`/`--no-tests` 仍退 0，STATUS 里"gate PASS"可能来自 no-tests，`health-data-docs.md` §5.4 G5）；
**ESLint 永远 SKIP**；**豁免表会到期**（三条复核日 2026-11-26，到期门禁转红，详见
`ENGINEERING_QUALITY.md`）。

**证据**：`scripts/quality_gate.py`、`docs/ops/task-ledger.jsonl`、
旧 `AGENTS.md` §9/§11/§12/§17/§18/§21（原文见 `docs/project-brain/_ARCHIVE_dsh-workflow-agents.md`）。

---

## 15. 被放弃的方案（含拒绝理由）

| 被放弃 | 理由（要点） | 证据 |
|---|---|---|
| **Paper2Galgame 的 galgame 外壳**（立绘/恋爱/口癖/BGM） | 违反"教学优先"；娱乐框架分散注意；角色素材来自商业作品，**IP 风险明确**；WebGAL 约 300MB，存档是游戏语义（槽位/backlog/CG），与学习状态不是一回事 | `docs/reference/benchmark-paper2galgame.md` §四 |
| **"质量分"式评估 + 纯线性播放**（关键词密度当教育性、`contentAccuracy` 恒 0.85、无检查点） | 伪评估：测"像不像教学"不测"会不会"；我们已有 checkpoint + 六档证据，不为叙事化让步 | 同上 §2.6/§四 |
| **照抄其未接线能力**（增量 50%、多存档、引用卡、MinerU） | 有类型/类/README 但主链路不用；"必须自己实现，不能按'它已经有'估算成本" | 同上 §2.1 |
| **纯向量库 / 云 embedding API** | 备份与迁移要第二套设施；本地 fastembed + FTS5 够用且零依赖可退化 | `retrieval.py`、`health-backend.md` §7 |
| **L2/L3 自主**（模型连续调工具、后台自动整理） | §27 定 L1；写操作缺回滚与审计设施；越权与成本不可控 | `decisions` §27、`agent-tool-layer-spec.md` §七 |
| **F2 方案 A / B** | A 让附件约定散落正文/缓存/hook 三处；B 在单消费者时锁死未验证的通用引擎 | `codex-ruling.md` §3 |
| **前端执行 AI 生成代码 / 任意公式求值** | 不可审查、不可防剧透；只允许受信组件 + 数据参数 | `codex-ruling.md` §4.2、`agent-tool-layer-spec.md` §七 |
| **"无检查点讲解块"挂附件** | 教学管线自动补 2 个检查点，附件随摘要漂移消失；改为方案 Z（作答时折叠） | `docs/checkpoints/2026-11-15-f2-a-production-blocked.md`、`decisions` §13 |
| **考试用客户端计时 / 定时任务封卷 / 监考** | 客户端时间不可信；不引定时任务/消息队列；明确不做摄像头、切屏统计 | `quiz-exam-mode-ruling.md` §4/§11 |
| **独立"考试救急"功能** | 只是类比/动机，不是需求；改为章级 AI 笔记 | `decisions` §25 |
| **通用知识库/笔记软件、账号体系、公网多用户** | 明确列入"不做"；侧栏 ≤6 项、不堆功能 | `PROJECT-CHARTER.md` §八 |
| **一次统一四套复习算法** | 四套服务四种事实（SRS/生词/复测/复做），合并破坏 T41 前提；只抽公共 due 计算 | `health-backend.md` §4.2/§9.6 |
| **为过门禁抬高行数上限 / 全库格式化** | "禁止为通过门禁自动抬高上限"；S0 不授权批量格式化 | 旧 `AGENTS.md` §9、`QUALITY-EXEMPTIONS.md` |

---

## 16. 决策与实现/文档不一致清单（供交叉核对）

| # | 文档与决策口径 | 代码/实测 | 性质 |
|---|---|---|---|
| 1 | `QUALITY-EXEMPTIONS.md:3` 列门禁为 Ruff/ESLint/tsc/行数/pytest | 实际还有 **Architecture map**；ESLint 恒 SKIP | 文档滞后于脚本 |
| 2 | §8.6"只在本机处理，不外传" | 讲解/判分/笔记发往 DeepSeek API（`llm.py:18-27`） | 口径需收窄 |
| 3 | "分类任意层级" | `CATEGORY_MAX_DEPTH=12`（`config.py:34`） | 话术 vs 工程上限 |
| 4 | "旧结构永久只读" | `s2-categories.md` 自述仅分类/迁移入口落实 | 承诺未落全 |
| 5 | R7/F1/F2/考试/编排均已成文 | 五个开关（含 `paper_guide_enabled`）**默认全 false** | 能力已建、默认未启用 |
| 6 | README"全量 2454 passed" | 实测 `--collect-only` **3004 collected**；2026-11-15 门禁 3004 passed | 数字漂移 |
| 7 | `main.py:105` 版本 `Beta 1.22` | Beta1.23 日志标"进行中，未发版" | 一致但易误读 |
| 8 | `RELEASE-CRITERIA` A1"旧百分比链路已删除" | `chat_context.py:38`、`knowledge.py:110/310`、`profile.py:73` 仍在 | 降级而非删除 |
| 9 | 考试后端有专章 | 前端未接、生产库未迁移 | 交付边界需写清 |
| 10 | F2"已上线" | 仅一次试点，后按方案 Z 重审；生产 `bindings=[]` | 以 `docs/tasks/f2-a-content.md` 为准 |

---

## 附：本文不覆盖

域划分/模块清点 → `docs/ARCHITECTURE.md`；数据模型与迁移机制 → `docs/project-brain/DATABASE.md`；
测试基线/门禁实测/超限清单/风险 → `docs/project-brain/ENGINEERING_QUALITY.md`；
环境、命令、排障、提交规范 → `docs/project-brain/DEVELOPMENT_GUIDE.md`；当前状态与未完成清单 → `docs/STATUS.md`、`docs/checkpoints/2026-11-15-1620-stop.md`。