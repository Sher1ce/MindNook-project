# 目录导览与入口文件（project-brain）

> 用途：拿到仓库后**先看哪、东西该放哪、谁调用谁**。
> 与 `docs/project-brain/ARCHITECTURE.md`（技术栈/领域/分层约定）互补：那份讲"为什么这么分层"，这份讲"每个目录装什么"。
> 所有目录/文件均为 2026-11-15 快照实测；行数为 `wc -l` 实测值。

---

## 1. 怎么用这份指南

- **要改后端行为**：先看 §4 的四类文件角色 → §6 对应入口文件 → 再动手。
- **要加页面/组件**：看 §7 前端结构 + §8 页面与后端对应表，避免把新文件放进已经退役的目录。
- **要判断"这个文件该放哪"**：直接跳 §10 决策树。
- **要排查"为什么改这里不动那里"**：看 §9 依赖关系与 §11 常踩的坑。

---

## 2. 仓库顶层

```text
D:\Projects\study-agent\
├─ backend/                 FastAPI 应用（唯一后端进程）
│  ├─ app/                  应用代码（见 §3）
│  ├─ scripts/              两个考试模式运维脚本（dry-run 默认）
│  ├─ data/                 包内数据（quotes_seed 语料）
│  ├─ requirements.txt     13 个运行时依赖
│  ├─ requirements-embeddings.txt   fastembed（可选）
│  ├─ pytest.ini
│  └─ exam-quality-*.log    历史门禁日志（不应再新增）
├─ frontend/                React SPA（构建产物 dist/ 由后端托管）
│  ├─ src/                  见 §7
│  ├─ dist/                 gitignored；有 dist 后端才挂 SPA
│  ├─ vite.config.ts        代理 /api + 构建期生成 sw.js
│  └─ package.json          1.22.0-beta
├─ data/                    运行期数据（不是代码！）
│  ├─ study.db (+ -wal/-shm)  SQLite 主库
│  ├─ uploads/              资料原件
│  ├─ models/               fastembed 模型缓存
│  ├─ backups/              导出/恢复与手工备份
│  ├─ cache/ · pipeline/    解析中间产物
│  └─ 材料库/                用户自己的资料目录
├─ scripts/                 50+ 运维/审计/回填/门禁脚本（见 §5.3）
├─ tests/                   177 个条目（118 个 pytest 文件 + Node 脚本 + 产物）
├─ docs/                    文档（project-brain/ 是本次新增的交接层）
├─ start.bat                一键安装+构建+启动
└─ .env / .env.example      DeepSeek/Tavily/EMBEDDINGS/端口
```

**顶层目录的第一条纪律**：`data/` 是**用户数据**，任何"清理/迁移/去重"脚本默认必须 `--dry-run`，`--apply` 才写（`dedupe_chunks.py`、`backfill_clean_text.py`、`reindex_clean_chunks.py` 都是这个模式）。

---

## 3. `backend/app/` 结构（3 层）

```text
backend/app/
├─ main.py               168  应用装配（唯一 FastAPI 实例工厂）
├─ db.py                 381  引擎/会话/启动期幂等迁移（全项目的 schema 真相）
├─ config.py              64  pydantic-settings，.env → Settings
├─ llm.py                422  LLM 客户端（chat / chat_once / chat_stream / 工具调用）
├─ request_limits.py      52  上传体积中间件（只拦 upload / ocr preview）
├─ exam_migration.py      89  考试 schema 幂等升级/回滚（必要时事务重建表）
├─ category_models.py     30  ┐
├─ category_schemas.py    73  │ 资域分类树，独立于 models/ 包外注册
├─ curation_models.py     81  │ 资料治理（审计/不可变版本/退休片段）
├─ curation_schemas.py    29  ┘
├─ paper_schemas.py      166  ┐
├─ paper_compare_schemas.py 167 │ 论文域契约与边界常量
├─ paper_guide_bounds.py 356  ┘ （导读阶段/字段白名单）
├─ router_*.py  ×38       │  HTTP 入口，一文件一域（见 §4.1）
├─ services/    ×99       业务实现（见 §4.2 / §5）
├─ models/       ×10      七域 + 基座 + word_learning（见 §4.3）
├─ schemas/      ×12      请求/响应契约（见 §4.4）
├─ data/                  quotes_seed.py 种子语料
└─ assets/teaching/       讲法插图 JSON（binomial_v1.json）
```

> 为什么 `category_*`、`curation_models.py`、`paper_*.py` 散在 `app/` 根而不进 `models/`／`schemas/`？
> 因为它们**先于 R6 拆包存在**，由 `db.py` 显式 import 以完成 metadata 注册（`db.py:14-15`）。新代码不要再往根目录加 `*_models.py`，一律进 `models/domain_*.py`。

---

## 4. `backend/app` 的四类文件角色

### 4.1 `router_*.py`（38 个，39 个 APIRouter）

**放什么**：路径与 HTTP 形状、依赖注入（`db: Session = Depends(get_db)`）、`owned()` 越权检查、组织 service 调用顺序、把领域异常翻成 `HTTPException`。

**为什么不叫 `routers/`**：`check_architecture.py:25-27` 同时扫 `router_*.py` 与未来的 `routers/**`，所以两种命名都能过检查；**现状是扁平命名，别混用**。

端点最密的几个（`docs/audit/health-backend.md` §2.1）：`router_learning` 23、`router_documents` 16、`router_courses` 14、`router_review` 10、`router_words` 10。

### 4.2 `services/*.py`（99 个）

扁平单文件，无子包（只有 `__pycache__` 和 `__init__.py`）。分四族：

| 族 | 代表 | 说明 |
|---|---|---|
| **领域服务** | `teaching` / `courses` / `quiz` / `knowledge_evidence` / `srs` / `documents` / `retrieval` | 有业务规则与状态推进 |
| **编排服务** | `daily_plan` / `plan_policy` / `plan_execution` / `plan_completion` / `orchestrator*` / `exam_*` | 组合多个领域服务，管预算/租约/顺序 |
| **能力服务** | `parsing` / `ocr*` / `chunking` / `text_clean` / `embeddings` / `downloads` / `websearch` | 纯技术能力，尽量无业务状态 |
| **基础设施（shared）** | `idempotency` / `concurrency` / `limits` / `prompts` / `due_service` / `ai_contract` / `coverage` / `sections` / `entry_compat` | 任何域可用；不 import 业务域（`ai_tools` 例外） |

### 4.3 `models/`（10 个文件）

`base.py`（唯一 `Base` + `Identity/Owned/Created` 混入 + `now()`/`new_id()`）+ 七域 + `word_learning.py`（Q1 单词，复域的第二个文件）。

**纪律**：所有模型必须用同一个 `Base`。字符串外键（`ForeignKey("subjects.id")`）依赖**同一张注册表**；`models/__init__.py` 是门面，import 顺序错了不会在导入期报错，而在 mapper 配置期才炸（`health-backend.md` §3.2 原话）。新增域文件后必须在门面里 re-export。

### 4.4 `schemas/`（12 个文件）

`__init__.py` 门面 + `common / content / knowledge / quiz / teaching / review / exam / notes / assistant / ai_assistant / visualization`。
旧的单文件 `schemas.py`（1460 行）**已拆掉**，41 个导入方零改动——这是"门面 re-export"模式的样板，拆其他巨石时照抄。

---

## 5. `services/` 阅读索引（97 个怎么找）

### 5.1 按任务查表

| 我想… | 去这几个文件 |
|---|---|
| 理解教学怎么生成、怎么降级 | `teaching.py`（1035）→ `orchestrator*.py` → `adaptive.py` |
| 看一节课状态怎么推进 | `session_machine.py`（600）+ `teaching.py` 的 `grade_*` |
| 看今天做什么怎么排 | `daily_plan.py`（726）→ `plan_policy.py` → `due_service.py` → `plan_execution.py` / `plan_completion.py` |
| 看资料怎么入库 | `parsing.py` → `pdf_layout.py`/`pdf_quality.py` → `ocr*.py` → `text_clean.py`（547）→ `chunking.py` → `documents.py`（`prepare_index`/`index_document`） |
| 看检索怎么命中 | `retrieval.py`（FTS5 + 可选向量）→ `content_search.py`（正文级搜索）→ `sections.py`（章节归一化） |
| 看掌握度怎么算 | `knowledge_evidence.py`（396，唯一写口）→ `mastery_policy.py`（唯一判据）→ `mastery_map.py` / `mastery_overview.py`（只读展示） |
| 看错题三态怎么转 | `mistake_states.py`（848）→ `mistakes.py` → `mistake_migration.py`（离线 CLI） |
| 看资料治理 | `curation.py`（392）→ `curation_queue.py` → `curation_changes.py` → `curation_rules.py` → `curation_gc.py` |
| 看导出/导入/备份 | `data_common.py` → `data_export.py` / `data_import.py` → `data_guard.py`（安全校验） |
| 看 AI 只读工具与助手 | `ai_contract.py` → `ai_tools.py`（592）→ `assistant_context.py`（357）→ `assistant_ask.py` → `assistant_hints.py` |

### 5.2 文件命名约定（读名字就能猜职责）

`*_policy`（判据）、`*_projection`（出参投影/防泄题）、`*_guard`（守卫）、`*_queue`（排队/租约）、`*_changes`（原子应用与撤销）、`*_context`（上下文装配）、`*_ask`/`*_hints`（问答/提示）、`*_common`（共享基座）、`*_portability`（稳定门面）。

### 5.3 `scripts/` 的两类脚本

- **门禁/架构**：`check_architecture.py`（213，已被 `quality_gate.py:227` 调用）、`quality_gate.py`、`acceptance_e2e.py`。
- **数据运维（默认 dry-run）**：`backfill_clean_text.py`、`reindex_clean_chunks.py`、`dedupe_chunks.py`、`backup_restore.py`、`repair_learning_data.py`。

---

## 6. 核心入口文件逐个说明

| 文件 | 职责 | 什么时候必须看它 |
|---|---|---|
| `backend/app/main.py`（168） | `create_app()`：挂中间件 → 循环 `include_router(prefix="/api")` → 8 个异常处理器 → 有 `dist` 就 `mount("/", SPAFiles)`；`lifespan` 里 `db.init_db()` + 恢复 archive/curation 作业 + `curation_queue.recovery_loop()` | 加/删路由、改异常映射、改 CORS、改 SPA 回落 |
| `backend/app/db.py`（381） | `make_engine`（WAL、`foreign_keys=ON`、两个 SQLite UDF）、`SessionLocal`、`init_db()`（`create_all` → exam 迁移 → 助手表 → 一串幂等 ALTER → 性能索引 → `chunk_fts` → 种子）、`get_db()`（含 `exam_guard` 与 503 忙重试） | **任何加表/加列**；排查 "locked" 503；FTS 表定义 |
| `backend/app/config.py`（64） | `Settings`：LLM、OCR、Tavily、embeddings、host/port、`database_url`、阈值、6 个功能开关（`orchestrator_enabled`、`exam_mode_enabled`、`r7_plan_enabled`、`r7_compat_projection`、`paper_guide_enabled`…） | 加开关/阈值；确认默认关闭的灰度项 |
| `backend/app/services/teaching.py`（1035） | 讲解生成主流程：深度/风格规则、prompt 装配、归一化出参、变式、判分、降级 | 改讲解质量/出参结构；**它是全仓最大服务，改动前先跑 `pytest tests -k teaching`** |
| `backend/app/services/session_machine.py`（600） | 教学会话状态机（`diagnose→teach→checkpoint→practice→variant→summarize→retest`）、冻结题/锚点、提示与揭示隔离、证据回填 | 改"下一步该干什么"；任何会改变会话阶段转移的改动 |
| `services/curation.py` + `_queue/_changes/_rules/_gc`（392+123+223+188+157） | 资料治理：任务租约/恢复、规则与模型建议落库、用户接受/拒绝、不可变版本、退休片段清理 | 改资料清洗之外的"内容纠错"链路；注意三套 status 命名不统一 |
| `services/ai_tools.py`（592） | 5 个只读工具（`search_knowledge_points` / `search_chunks` / `get_mistakes` / `get_mastery` / `get_review_due`），独立线程 + 独立会话 + 2s 超时 + ≤8 次/回合预算 + 16KiB 截断 + 结构化审计 | 给 AI 加"能读什么"；改工具参数白名单 |
| `services/assistant_context.py`（357） | Q9 五入口白名单、归属/作答隔离、8KiB 优先级截断、来源原子保留 | 助手"能看见什么"；防剧透在 `notes_context.py` 也有同类逻辑 |
| `services/assistant_ask.py`（125） / `assistant_hints.py`（104） | 受限生成（≤2 次请求、动作白名单 + 发布前重读版本）/ 首页三信号 + `ai_hint_ledger` 每日 ≤3 次 | 改助手行为；开关在 `Settings.ai_proactive_hints` |
| `frontend/src/App.tsx`（135） | 22 条路由 + 5 条重定向 + Ctrl+K/Ctrl+J 全局快捷键 + `<OnboardingProvider>`；首屏 3 页 eager，其余 `lazy` | 加页面、改路径、改首屏体积 |
| `frontend/src/api/client/*`（19 模块 1535 行） | HTTP 域方法：`core.ts`（`request`/`ApiError`/SSE 内核 393）、`courses`、`learning`、`documents`、`mistakes`、`dataPortability`…；`client.ts`（60）只是 barrel | 加前后端接口；**`ApiError` 只能在 `core.ts` 定义一次**，否则 `instanceof` 跨模块失效 |
| `frontend/src/components/learning/*`（9） | `LearningLecture`（讲义卡）、`LearningQuestionCard`、`LearningCheckpointCard`、`LearningRemedyPanel`（补救）、`LearningDepthControl`、`LearningReportPanel`、`InsightsCards`、`SummarizerPanel`、`AssistantCard` | 改学习页的展示块；页面级编排在 `pages/learning/` |
| `frontend/src/pages/*`（27 文件 + 2 子目录） | 路由页 + 被 `/practice` 复用的 Tab 页；`pages/learning/`（8 文件，含两个 hook）与 `pages/subject/`（11 文件，六个 Tab + 资源 hook）是已拆出来的子结构 | 改某一个 Tab 时优先改子目录文件，别回到 755 行的大页 |

---

## 7. 前端 `src/` 结构

```text
frontend/src/
├─ main.tsx            入口（挂 App + QuickAskProvider）
├─ App.tsx             路由表（135 行，唯一路由真相）
├─ index.css           Tailwind 入口 + 设计 token
├─ theme.ts            主题（cartoon/paper 双皮）
├─ api/
│  ├─ client.ts        barrel（60）
│  ├─ client/          19 个域模块（core 393 最大）
│  ├─ types.ts         barrel（24）
│  ├─ types/           20 个域类型文件（~1949 行）
│  └─ categories.ts    分类树独立模块（不在 api 对象里）
├─ components/         81 个顶层 .tsx + 15 个子目录（共 133 个组件）
│  ├─ learning/ 9 · library/ 11 · teaching/ 5 · illustrations/ 6
│  ├─ assistant/ 2 · category/ 3 · heatmap/ 3 · home/ 2 · quickAsk/ 3
│  └─ exam/ 1 · notes/ 1 · paper/ 1 · subject/ 2 · visualization/ 2 · words/ 1
├─ pages/              27 个路由/Tab 页 + learning/ + subject/
├─ hooks/              7 个（useDailyPlan / useCategoryTree / useTheme / useSpeechSynthesis…）
├─ utils/              21 个纯函数（课程生成、错题状态、掌握度视图、R7 开关…）
└─ styles/             s4 等补充样式
```

**放文件的规则**：跨页复用 → `components/<域>/`；只有一个页面用且需要状态 → `pages/<页>/` 子目录 + hook；纯函数无 React → `utils/`；请求 → 只进 `api/client/<域>.ts`，不要在页面里 `fetch`（历史例外：`ArchiveDialog.tsx`、`PaperComparePage.tsx` 各有一处 blob 下载）。

---

## 8. 前端页面 ↔ 后端模块对应表

| 页面（`pages/`） | 路由 | 主要后端模块（router） | 直接依赖的 service 族 |
|---|---|---|---|
| `LibraryPage`（590） | `/`、`/library` | `router_documents`、`router_subjects`、`router_categories`、`router_chapters`、`router_search`、`router_archive`、`router_packs`、`router_curation`、`router_quotes` | documents / retrieval / content_search / categories / archive / packs / curation* |
| `DocumentDetailPage` | `/library/document/:id` | `router_documents`、`router_knowledge`、`router_classify`、`router_search` | documents / summarize / parsing / retrieval |
| `SubjectsPage` | `/subjects` | `router_subjects`、`router_categories` | subjects 在 router 内；categories / category_migration |
| `SubjectDetailPage`（302 + `pages/subject/` 11 文件） | `/subjects/:id` | `router_subjects`、`router_documents`、`router_knowledge`、`router_courses`、`router_learning`、`router_archive` | documents / document_scope / knowledge / courses / learning_report |
| `LearningPage`（205 + `pages/learning/` 8 文件） | `/learning/:subjectId` | `router_learning`、`router_learning_plan`、`router_courses`、`router_teaching_session` | teaching / session_machine / adaptive / daily_plan |
| `TeachingSessionPage`（64） | `/teaching/:sessionId` | `router_teaching_session` | session_machine / teaching_visualization |
| `CoursesPage` / `CourseDetailPage` / `LessonPage` | `/courses`、`/courses/:id`、`/courses/:id/lessons/:lid` | `router_courses`、`router_learning`、`router_quizzes` | courses / quiz / teaching |
| `PracticePage`（289） | `/practice?tab=today\|quiz\|review\|good-questions\|cram` | `router_learning_plan`、`router_quizzes`、`router_review`、`router_retention`、`router_today`、`router_cram`、`router_mistakes`、`router_good_questions` | daily_plan / plan_* / srs / review_queue / retention / entry_compat |
| ├ `TodayPage`（90，Tab 内容） | — | `router_learning_plan`、`router_today` | daily_plan / entry_compat |
| ├ `QuizPage`（330，Tab 内容） | — | `router_quizzes` | quiz / exam_mode / answer_key / variants |
| ├ `ReviewPage`（273，Tab 内容） | — | `router_review`、`router_retention` | srs / review_queue / retention |
| ├ `CramPage`（88，Tab 内容） | — | `router_cram` | cram |
| └ `GoodQuestionsPage`（128，Tab 内容） | — | `router_good_questions` | good_questions |
| `KnowledgePage`（71）/ `KnowledgeHeatmapPage`（142） | `/knowledge`、`/knowledge/heatmap` | `router_knowledge`、`router_mastery`、`router_analogies` | knowledge / knowledge_evidence / mastery_* |
| `NotesArchivePage`（241）/ `NoteDetailPage`（202） | `/notes/archive`、`/notes/:id` | `router_notes` | notes_agent / notes_context / summarizer |
| `ChatPage`（755） | `/chat` | `router_chat`、`router_research`、`router_ai` | research / websearch / chat_context / chat_save |
| `OcrPage`（282） | `/ocr` | `router_ocr`、`router_documents`、`router_classify` | ocr / ocr_layout / ocr_calibrate / parsing |
| `PaperAnalysisPage`（188）/ `PaperComparePage`（224） | `/papers`、`/papers/compare` | `router_papers`、`router_search` | papers / paper_guide / paper_compare / arxiv |
| `CardsPage`（202） | `/cards` | `router_cards` | quiz（卡生成）/ retrieval |
| `EnglishPage`（29） | `/english?tab=words\|writing` | `router_words`、`router_word_plan`、`router_writing` | wordbook / word_plan / word_sessions / writing |
| `SettingsPage`（328） | `/settings` | `router_profile`、`router_review`、`router_quotes`、`router_data`、`router_system`、`router_ai` | profile / data_* / quotes / ai（hints/settings） |
| `ToolsPage`（14） | `/tools` | 无（纯跳 `/ocr` 的入口页） | — |

---

## 9. 关键依赖关系

```mermaid
graph LR
  subgraph Routers["router 层 38 文件"]
    RD["router_documents"]
    RL["router_learning"]
    RQ["router_quizzes"]
    RR["router_review"]
  end

  subgraph Ingest["入域"]
    PA["parsing"]
    OC["ocr · ocr_layout · pdf_quality"]
    TC["text_clean"]
    CK["chunking"]
  end

  subgraph Assets["资域"]
    DO["documents"]
    RE["retrieval"]
    AR["archive"]
    CU["curation 5 文件"]
  end

  subgraph Teaching["教域"]
    TE["teaching"]
    SM["session_machine"]
    QZ["quiz"]
    DP["daily_plan · plan_*"]
  end

  subgraph KnowReview["知域 / 复域"]
    KE["knowledge_evidence"]
    KN["knowledge"]
    SR["srs · review_queue"]
    MS["mistake_states"]
  end

  SH["shared：idempotency / concurrency / limits / prompts / due_service / ai_contract"]

  RD --> Ingest
  RD --> DO
  RD --> AR
  DO --> Ingest
  DO --> RE
  AR --> Ingest
  RE --> Emb["embeddings（可选）"]
  RL --> TE
  RL --> SM
  RL --> DP
  RL --> KE
  RL --> KN
  RQ --> QZ
  RQ --> KE
  RQ --> MS
  RR --> SR
  RR --> KE
  RR --> KN
  DP --> SR
  DP --> MS
  SM --> KE
  MS --> KE
  Ingest --> SH
  Assets --> SH
  Teaching --> SH
  KnowReview --> SH
```

对应的文字版"谁调用谁"（只列最容易踩的 8 条，全量 142 条见 `docs/ARCHITECTURE.md` 依赖表）：

1. `router_documents` → `downloads`/`parsing`/`ocr`/`chunking`/`text_clean`（入域）→ `documents`（资域落库）→ `classify`（入域建议）→ `knowledge`（知域关联）。**入与资双向依赖，尚未单向化。**
2. `documents.prepare_index` → `text_clean.clean_text` → `chunking` → `index_document`（同事务写 chunks + FTS）。归档（`archive`）走同一条链，`commit=False` 保持在任务事务内。
3. `router_learning` → `teaching`（生成/判分）→ `knowledge_evidence.add_evidence`（知域唯一写口）→ `mistake_states.record_wrong_answer`（复域三态）。
4. 一次错答**写 4 张表 / 走 3 个服务**（`router_quizzes.py:212-250`）：`review_items`（SRS）→ 题目错误统计 → `knowledge_evidence` → `mistake_states`。这是有意双写，**新入口必须四路都打**。
5. `daily_plan` → `learning_suggest.resolve_learning_target`（唯一共享顺序解析器）+ `due_service`（三类到期归一化）+ `review_queue`/`srs`/`mistake_states`。
6. `router_today` / `router_cram` / `router_review` 在 R7 开关下改走 `entry_compat.py` 只读投影（`r7_compat_projection=false` 时保留旧实现）。
7. `router_ai`（聊）→ `ai_tools`（shared）→ `knowledge`/`mastery_policy`/`retrieval`/`search`/`due_service`，全部只读、独立会话、不 commit。
8. 反向依赖（已知）：`services/papers.py` 函数内 import `router_quizzes.quiz_out`；`router_learning` 复用 `router_subjects.subject_out`。

---

## 10. "这个文件该放哪"决策树

```mermaid
graph TD
  A["新代码"] --> B{"是 HTTP 形状/参数校验？"}
  B -->|"是"| R["router_*.py<br/>一文件一域 + main.py 注册"]
  B -->|"否"| C{"是请求/响应结构？"}
  C -->|"是"| S["schemas/<域>.py<br/>出参要防泄题就写投影"]
  C -->|"否"| D{"是新表/新列？"}
  D -->|"新表"| M["models/domain_<域>.py<br/>+ models/__init__ re-export<br/>+ db.py 幂等迁移"]
  D -->|"新列"| M2["db.py 的 ALTER 元组加一行<br/>（每列独立 try，顺序无关）"]
  D -->|"都不是"| E{"有外部副作用？"}
  E -->|"调 LLM/网络/OCR/文件"| SV["services/<能力>.py<br/>带超时/预算/降级"]
  E -->|"纯计算/纯读写"| F{"跨域复用？"}
  F -->|"是"| SH["services/<机制>.py 归 shared<br/>且不 import 业务域"]
  F -->|"否"| G["services/<域>_<动作>.py<br/>补 docs/ARCHITECTURE.md 台账"]
```

前端同理：请求 → `api/client/<域>.ts`；跨页展示 → `components/<域>/`；单页状态 → `pages/<页>/` + hook；纯函数 → `utils/`。

---

## 11. 常踩的 6 个坑

1. **`data/study.db` 是真数据**。跑脚本前先看有没有 `--dry-run` 默认；`db.py` 的 ALTER 会在**每次启动**执行，写错定义会在下次启动才炸。
2. **新表不会自动进 FTS**。全文检索只覆盖 `chunk_fts`（原文片段）；想让新东西可搜，得自己写索引（参考 `documents/index_document` 与 `content_search` 的 LIKE 降级）。
3. **`ApiError` 只能有一个定义**（`api/client/core.ts`），否则 17 处 `instanceof` 失效。
4. **首屏别加 eager import**。`App.tsx` 只让 3 个页面 eager，其余 `lazy`；加一个 eager 页面就等于给首屏加一个 chunk。
5. **会话/考试锁是"服务端事实"**。`get_db` 里 `exam_guard.guard_request` 会让问答/可视化在开考期间被拒；不要在前端开关上做判断。
6. **不要相信文件名等于职责**：`summarize.py` 是文档摘要，`summarizer.py` 是学习归纳草稿（`docs/ARCHITECTURE.md` 明确"不能仅按名称合并"）。

---

## 12. 本文发现的目录层面漂移

| # | 现象 | 建议 |
|---|---|---|
| G1 | `backend/app/` 根目录仍有 7 个非 `main/db/config/llm` 的基础设施文件（`category_models`、`category_schemas`、`curation_models`、`curation_schemas`、`paper_schemas`、`paper_compare_schemas`、`paper_guide_bounds`） | 属历史注册顺序依赖；新增一律进 `models/`、`schemas/` |
| G2 | `backend/data/`（包内）与 `data/`（运行期）同名不同物 | 包内只有 `quotes_seed.py`；别把运行数据写进 `backend/data` |
| G3 | `backend/` 根有 3 个 `exam-quality-*.log` 历史门禁日志 | 日志应落 `logs/`；`ARCHITECTURE.md` 已把它们写进验收记录，属留档，勿新增 |
| G4 | `tests/` 177 个条目混了 pytest、Node 脚本、`.log`、`.py` 预览脚本 | 【待确认】是否有清理计划；新增测试请放 `tests/test_*.py` |
| G5 | `frontend/src/api/client.ts` 与 `types.ts` 已退化为 barrel（60/24 行），但 `docs/audit/health-frontend.md` 仍按 1275/1411 行描述 | 以现状为准；拆分剩余收益在 `pages/LearningPage`、`SubjectDetailPage`（后者已拆到 `pages/subject/`） |
