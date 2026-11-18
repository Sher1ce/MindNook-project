# AI-learner 架构总览（project-brain）

> 本文是**迁移/交接用**的架构说明，读者是"第一次进这个仓库、要在半天内改得动代码"的人。
> 与 `docs/ARCHITECTURE.md`（机器可读清点表 + 逐模块归属，由 `scripts/check_architecture.py` 校验）分工不同：
> **那份是"归属台账"，这份是"为什么这样长"。** 两者冲突时以那份的台账 + 脚本输出为准，并请在本文件"漂移记录"里补一条。
>
> 事实基线：`docs/project-brain/_FACTS.md`（HEAD `472208d`，2026-11-15）。计数类结论都标了取证方式。
> 文中 **【待确认】** 表示静态源码无法自证、需跑起来或问作者。

---

## 1. 一句话概括

本地单用户的 AI 学习工作台：**把资料吃进来（入库）→ 切成可检索的片段（RAG）→ 用 DeepSeek 生成讲解/题目/笔记（教学）→ 记录作答证据推出六档掌握度（知识）→ 按证据与到期情况排今天做什么（复习/计划）**，全部跑在一个进程 + 一个 SQLite 文件上。

规模（2026-11-15 快照）：

| 维度 | 数量 | 取证 |
|---|---|---|
| HTTP 路由 | **257 条** | `_FACTS.md` API 表；含 `/docs`、`/openapi.json`、`/redoc` 3 条框架路由 |
| Router 文件 / APIRouter 对象 | **38 / 39**（`router_quizzes` 额外定义 `variants_router`） | `python scripts/check_architecture.py` → `Router files: 38; APIRouter objects: 39` |
| Service 文件 | **99**（97 常规 + 1 离线迁移 + 1 包标记） | 同上 → `Service Python files: 99` |
| 数据表 | **64**（`_FACTS` 口径）/ **65**（含 `knowledge_drafts`，见 §7 漂移 D1） | `sqlite_master` 只读对账 |
| 测试 | 118 个 pytest 文件 + 37 个 Node 脚本 | `_FACTS.md` |
| 前端页面 | 27 个 `pages/*.tsx`（另有 `pages/learning/`、`pages/subject/` 子目录） | `ls frontend/src/pages` |
| 前端组件 | 81 个顶层 `.tsx` + 15 个子目录，共 **133** 个组件文件（`library` 11、`learning` 9 最大） | `find frontend/src/components -name '*.tsx' \| wc -l` |

---

## 2. 技术栈全清单

"为什么用它"只写在**代码/注释/日志里能找到依据**的地方；没有依据的写 **【待确认】**，不编理由。

### 2.1 后端运行时

| 选型 | 版本 | 用途 | 为什么用它（依据） |
|---|---|---|---|
| Python | 3.12.10（`docs/audit/health-backend.md` §7.1） | 运行时 | venv 在 `.venv/`，`start.bat` 用 `python -m venv` + `-m uvicorn` 启动 |
| FastAPI | 0.115.6 | HTTP 框架 | 自带 OpenAPI（`/docs`、`/openapi.json`、`/redoc` 出现在 `_FACTS` 路由表中）；请求体由 pydantic 校验，`main.py` 统一把 `RequestValidationError` 翻成中文 422 |
| uvicorn[standard] | 0.34.0 | ASGI 服务器 | `start.bat:86` → `uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000` |
| pydantic / pydantic-settings | 2.10.4 / 2.7.0 | 契约 + 配置 | `config.py` 用 `BaseSettings` 读根目录 `.env`（`extra="ignore"`），`Field(ge/le)` 给阈值定界 |
| SQLAlchemy | 2.0.36 | ORM + 建表 | `models/` 声明式模型 + `Base.metadata.create_all` 幂等建表；`db.py` 里 `version_id_col`/`CheckConstraint` 提供乐观锁与约束 |
| SQLite | 内置 | 主库 | `config.database_url = sqlite:///./data/study.db`；`db.make_engine` 每个连接执行 `PRAGMA journal_mode=WAL`、`foreign_keys=ON` |
| SQLite FTS5 | 内置扩展 | 全文检索 | `db.py` 建 `chunk_fts(text, heading, locator, chunk_id UNINDEXED, document_id UNINDEXED, tokenize='trigram')`；trigram 分词是为中文子串命中（分词器按 3 字符滑窗，不依赖中文分词词典） |
| httpx | 0.28.1 | 出站 HTTP | 29 个文件 import；联网搜索/下载/arXiv 都走它 |
| openai | 1.59.3 | LLM SDK | `llm.py` 用 `OpenAI(base_url=settings.deepseek_base_url, api_key=...)` 调 DeepSeek 的 OpenAI 兼容端点；`json_mode` 映射 `response_format={"type":"json_object"}` |
| numpy | 2.2.1 | 向量运算 | `services/embeddings.py`、`services/retrieval.py` 的余弦/候选排序 |
| fastembed（可选） | `requirements-embeddings.txt` | 语义检索 | `start.bat` 第 2.5 步注释："安装语义检索依赖 fastembed（约 50MB，**失败不影响关键词检索**）"；`EMBEDDINGS=auto/off`（`.env.example`） |
| rapidocr_onnxruntime | 1.4.4 | 本地 OCR | `services/ocr.py` 懒加载 + `Lock`；选 onnxruntime 版是因为**离线、无云依赖**（`docs/audit/health-backend.md` §7.2 指出仓库同时装了 v3 的 `rapidocr`，属重复安装） |
| pdfplumber / python-docx / trafilatura / beautifulsoup4 | 0.11.10 / 1.1.2 / 2.0.0 / 4.12.3 | 解析 | `services/parsing.py` 按扩展名分发：PDF / DOCX / HTML（trafilatura 抽正文）/ BS4 兜底 |
| python-multipart | 0.0.20 | 上传 | `/api/documents/upload`、`/api/ocr/preview` 的 multipart 表单 |
| pytest | 8.3.4 | 测试 | 118 个测试文件；`scripts/quality_gate.py` 调它 |

**没有的东西（同样是架构事实）**：无 Alembic（迁移手写在 `db.py`）、无 Redis/Celery（后台任务用 `ThreadPoolExecutor` + 租约表）、无 Docker/K8s、无 ESLint 配置（`quality_gate.py` 明确 SKIP，见 §7）。

### 2.2 前端

| 选型 | 版本 | 用途 | 为什么用它（依据） |
|---|---|---|---|
| React | 18.3.1 | UI | `App.tsx` 用 `lazy` + `<Suspense>`；首屏 3 页 eager，其余按路由拆包（`App.tsx:11-35` 注释） |
| TypeScript | 5.7.2 | 类型 | `npm run build` = `tsc --noEmit && vite build`（无 ESLint，tsc 是唯一静态门） |
| Vite | 6.0.5 | 构建/开发 | `vite.config.ts` 代理 `/api` → `VITE_API_PROXY_TARGET`（默认 8000），生产 `outDir: dist` |
| react-router-dom | 6.28.0 | 路由 | 全部路由集中在 `App.tsx`（27 条 `<Route>`），`Layout` 做嵌套外壳 |
| Tailwind CSS | 3.4.17 | 样式 | `index.css` 定义设计 token（`health-frontend.md` §5.4 记录 14 个 token 已失效） |
| react-markdown + remark-gfm/math + rehype-katex + katex | 9.0.1 / 4.0.0 / 6.0.0 / 7.0.1 / 0.16.47 | 讲义与公式渲染 | `components/MarkdownAnswer.tsx`、`MathText.tsx` |
| mermaid | 13.0.0-alpha.2 | 图表 | `components/visualization/`（2 个组件）与 `@mermaid-js/*` 配套包 |
| lucide-react / clsx | 0.468.0 / 2.1.1 | 图标 / 类名 | 96 个组件复用 |

### 2.3 通信与部署

| 项 | 实现 | 依据 |
|---|---|---|
| 同步 API | REST JSON，统一前缀 `/api`（`main.py` 一次 `include_router` 循环加 prefix） | `main.py:112-117` |
| 流式 | **SSE**：`POST /api/chat/sessions/{id}/messages/stream`；前端 `StreamUnsupportedError` 做非流式回退 | `_FACTS` 路由表；`health-frontend.md` §2.2 |
| 错误体 | **两种并存**：旧接口 `{"detail": "字符串"}`；T41 起新接口 `{"detail": {code,message}}`，`main.py:119-129` 分别透传 | `main.py` 注释原文 |
| 静态托管 | 进程内 `SPAFiles(StaticFiles)` 挂 `/`，未命中 404 时回落 `index.html`；`/api*` 一律 404 不回落 | `main.py:87-101,162-164` |
| 上传限制 | `UploadBudgetMiddleware` 只拦 `POST /api/documents/upload`、`/api/ocr/preview`，预算 `MAX_DOCUMENT_BYTES + 64KiB`，超限 413；落盘用 `SpooledTemporaryFile` | `request_limits.py` |
| 离线壳 | 构建期插件 `offlineShell()` 由产物哈希生成 `sw.js`，**永不缓存 `/api`** | `vite.config.ts:9-84` |
| 一键启动 | `start.bat`：venv → 依赖 → 可选 fastembed → 前端 build（仅当无 dist）→ 生成 .env → uvicorn | `start.bat` |
| 文件存储 | `data/uploads`（原件）、`data/models`（fastembed 缓存）、`data/backups`、`data/材料库`、`data/study.db(+wal/shm)` | `ls data/`；`embeddings.cache_dir()` 注释"模型缓存放项目 data/ 下，避免落到临时目录被清理" |

---

## 3. 架构图

```mermaid
graph TD
  subgraph Browser["浏览器（单标签页）"]
    SPA["React SPA：App.tsx 路由 + Layout"]
    API["api/client/* 19 个域模块<br/>统一 request + ApiError + SSE"]
    SW["sw.js 离线壳（不缓存 /api）"]
  end

  SPA --> API
  API -->|"REST JSON / text/event-stream"| MW

  subgraph Server["FastAPI 单进程（127.0.0.1:8000）"]
    MW["UploadBudgetMiddleware + CORS"]
    R["router_*.py 38 个文件 / 39 个 APIRouter<br/>257 条路由统一挂 /api"]
    SCH["schemas/ 请求与响应契约<br/>common content knowledge quiz teaching review ..."]
    S["services/ 99 个模块<br/>教学 编排 入库 检索 复习 治理"]
    MOD["models/ 基座 + 7 域声明式模型<br/>+ category_models + curation_models"]
    INFRA["db.py（WAL/迁移/会话）<br/>llm.py config.py request_limits.py"]
  end

  MW --> R
  R --> SCH
  R --> S
  S --> MOD
  R --> INFRA
  S --> INFRA

  subgraph Storage["本地存储 data/"]
    DB[("SQLite study.db<br/>WAL 模式 + 65 张表")]
    FTS[("FTS5 chunk_fts<br/>tokenize=trigram")]
    FS["uploads 原件 / 材料库 / backups / models"]
  end

  MOD --> DB
  S -->|"检索检索：FTS5 优先"| FTS
  S --> FS

  subgraph External["外部与本地模型能力"]
    LLM["llm.LLMClient<br/>OpenAI 兼容 → DeepSeek"]
    OCR["rapidocr_onnxruntime<br/>本地懒加载 OCR"]
    EMB["fastembed bge-small-zh<br/>可选，缺失则退化为纯 FTS"]
    WEB["Tavily 联网搜索 + trafilatura 正文抓取"]
  end

  S --> LLM
  S --> OCR
  S --> EMB
  S --> WEB
  LLM -->|"HTTPS"| DS["api.deepseek.com"]
  WEB -->|"HTTPS"| NET["公网"]
```

### 模块关系怎么读

1. **一条竖线到底**：`router → service → model → SQLite`，没有跨层直连。router 允许直接拿 `models` 做轻量读取（如 `router_system` 的计数），但不允许自己拼 SQL 改业务状态。
2. **横切只走 `shared`**：幂等、并发、资源预算、模板、到期事实归一化都在 `backend/app/services/{idempotency,concurrency,limits,prompts,due_service,ai_contract}.py`，任何域都可以 import 它们；反过来 shared 不 import 业务域（`ai_tools.py` 例外：它是 shared 域里唯一"读业务域只读 API"的模块，见 §5）。
3. **入口编排在 router**：入库（下载→解析→OCR→切片→入库）写在 `router_documents.py`，教域的大编排写在 `router_learning.py`。这是"笨但可控"的选择——**副作用顺序看得见**；代价是 router 膨胀（`router_learning.py` 730 行 / 23 端点）。
4. **状态机在 service**：`session_machine.py`（诊断→讲解→检查点→练习→变式→小结→复测）、`curation_queue.py`（治理作业租约）、`exam_mode.py`（开考草稿 CAS）都不在 router 里，因为要能被后台线程/CLI 复用。
5. **数据只有一份真相**：掌握度真相在 `knowledge_evidence`（六档），SRS 真相在 `review_items`，错题真相在 `mistake_states`，**三者互不代替**（`docs/ARCHITECTURE.md`「重叠状态拥有者」表）。

---

## 4. 领域划分（教/知/复/资/入/聊/shared）

归属是**主责**，一个模块只归一域；当前域计数取自 `check_architecture.py` 的实际输出：

| 域 | 模块数 | 拥有的事实/策略 | 对外边界 | 代表模块 |
|---|---|---:|---|---|
| **教** | 33 | 课程/课时、讲义块、教学会话与状态机、出题/判分、写作、每日计划 | 受答案隔离约束的教学响应、已判分作答事实；证据记账委托知域 | `teaching.py`、`session_machine.py`、`courses.py`、`quiz.py`、`daily_plan.py`、`exam_mode.py` |
| **知** | 15 | 知识点关系、六档掌握度、统一证据、笔记/归纳、学情与报告 | 证据写入/回溯/重算 + 只读学情 | `knowledge_evidence.py`、`knowledge.py`、`mastery_overview.py`、`notes_agent.py` |
| **复** | 17 | 复习队列/SRS、错题三态与轮次、延迟复测、生词、冲刺 | 到期任务与复习/复做事实 | `srs.py`、`review_queue.py`、`mistake_states.py`、`wordbook.py`、`word_sessions.py` |
| **资** | 36 | 文档/章节/学科/分类、索引检索、论文分析与导读、归档、治理、导入导出 | 可追溯来源 + 受用户范围约束的资料读写 | `documents.py`、`retrieval.py`、`archive.py`、`curation*.py`、`papers.py`、`data_export.py` |
| **入** | 14 | 下载、解析/OCR/版面重构、清洗、分块、分类建议、资料包 | 校验后的文字/页定位/建议，**持久化交给资域** | `parsing.py`、`ocr.py`、`chunking.py`、`text_clean.py`、`downloads.py` |
| **聊** | 7 | 会话/消息、页面上下文、研究助理、联网预算 | 答疑与来源；聊天存在**不等于**掌握证据 | `chat_context.py`、`research.py`、`websearch.py`、`router_ai.py` |
| **shared** | 15 | 并发/幂等/资源限制、章节规范化、集中模板、到期事实归一化、AI 契约与只读工具 | 复用机制；跨域复用不自动等于 shared | `concurrency.py`、`idempotency.py`、`limits.py`、`due_service.py`、`ai_contract.py`、`ai_tools.py` |

**域归属的两个常见误判**（`docs/ARCHITECTURE.md` 原文已明确）：

- `documents.owned` 是混在资域的**通用所有权校验**，不因此把整个 `documents` 归 shared；
- `prompts.py` 含多域策略，归 shared 只是对"集中模板文件"现状的描述，是**已知的待拆分项**。

---

## 5. 架构检查脚本如何强制归属

`scripts/check_architecture.py`（213 行，仅标准库 + AST，不 import 应用、不连库、不联网）。它把 `docs/ARCHITECTURE.md` 里 `<!-- architecture-inventory:start -->…<!-- architecture-inventory:end -->` 之间的表当**唯一台账**，逐条对账。

### 5.1 规则（8 条，全部是硬失败）

| # | 规则 | 违规信息形态 |
|---|---|---|
| R1 | 标记区必须**恰好一对** start/end，且顺序正确 | `Inventory must have exactly one start/end marker pair` |
| R2 | 每个真实模块（`router_*.py` ∪ `routers/**` ∪ `services/**/*.py`）必须有一行台账 | `Unmapped module: backend/app/services/xxx.py` |
| R3 | 台账里每个路径必须真实存在且在扫描范围内 | `Nonexistent module:` / `Outside inventory scope:` |
| R4 | 路径必须规范：`backend/app/` 开头、无 `\`、无 `..` | `Non-canonical module path:` |
| R5 | 路径不得重复登记（一个模块只能一个主责） | `Duplicate mapping:` |
| R6 | 域必须 ∈ {教,知,复,资,入,聊,shared}；类型必须 ∈ {router,service,migration,package} | `Invalid domain 'x':` / `Invalid kind 'x':` |
| R7 | 职责列不得为空、不得是 `TODO`/`待定`；包标记必须 `kind=package`；router 必须 `kind=router`；service 只能是 `service`/`migration`；`migration` 必须带 `if __name__ == "__main__"` CLI | `Package marker must use kind=package` / `Migration module has no explicit CLI entry` |
| R8 | `main.py` 里**每个** APIRouter 对象都必须被 `include_router` 注册，且不得重复注册；动态表达式解析不了就报错不猜 | `Unregistered APIRouter:` / `Duplicate router registration (2)` / `Unresolved router expression: ...` |

R8 的实现值得一提：它 AST 遍历 `main.py`，先按 `from .router_x import router` 建立别名绑定，再把 `for router in (a, b, c)` 这种 tuple/list 循环展开（`registrations()` 里对 `ast.For` 的回溯），所以"少注册一个"和"注册两次"都能抓。

### 5.2 它不检查什么（边界，别指望）

- **不校验依赖方向**：`services/` 之间的跨域 import（142 条直引，见 `docs/ARCHITECTURE.md` 的 `architecture-dependencies` 表）是**盘点快照**，脚本不判合法。
- **不查业务正确性**、不查行数、不查测试覆盖 → 所以 `docs/audit/health-backend.md` §1.2 说"门禁管得住文件多大，管不住东西归谁"：`check_architecture.py` **当时并不在 `quality_gate.py` 里**。
- 不扫 `models/`、`schemas/`、`db.py`、`llm.py`、`config.py`、`main.py`、`data/`（明确排除，见 `docs/ARCHITECTURE.md`「范围与计数」）。

### 5.3 现状

```text
Inventory coverage: 137/137 Python modules
Router files: 38; APIRouter objects: 39; registered objects: 39 from 38 files
Service Python files: 99; non-package modules: 98; regular services: 97; offline migrations: 1; package markers: 1
Domains: 教=33, 知=15, 复=17, 资=36, 入=14, 聊=7, shared=15
Architecture check PASSED (0 errors)
```

**加模块的规矩**：新增 `router_*.py`/`services/*.py` 的同一次提交里必须补台账行 + 在 `main.py` 注册，否则脚本退 1。历史教训见 `health-backend.md` §1.1（4 个模块漏登记导致发布硬门红）。

---

## 6. 分层约定：router / service / model / schema

| 层 | 该放什么 | 不该放什么 | 硬约束 |
|---|---|---|---|
| **router**（`backend/app/router_*.py`） | HTTP 形状：路径、查询参数、依赖注入 `db`、`owned()` 权限检查、组织 service 调用顺序、把异常翻成 `HTTPException` | 业务算法、LLM prompt、多步事务的核心逻辑 | 一个文件只归一域；APIRouter 必须被 `main.py` 注册（R8）；响应模型优先用 `schemas/` |
| **service**（`backend/app/services/*.py`） | 业务规则、状态机、外部 I/O（LLM/OCR/网络）、事务边界、幂等与租约 | 直接读 `request`、拼 HTTP 状态码 | 通过显式 `session` 参数工作；跨域调用保留记录；`shared` 不 import 业务域（`ai_tools` 是唯一例外） |
| **model**（`backend/app/models/`） | 表结构、列约束、索引、`version_id_col`、`after_create` 监听 | 业务判断、查询逻辑 | 必须共享 `models/base.Base`（字符串外键依赖同一注册表）；新增表要保证 `__init__` 门面能加载到，否则 mapper 配置期才炸 |
| **schema**（`backend/app/schemas/`） | 入参/出参契约、字段白名单、防泄题投影（如 `schemas/exam.py`） | 数据库字段推导以外的逻辑 | `__init__.py` 是门面，旧导入零改动（`schemas.py` 已删除） |

**三条经验规则**（从现有代码反推，不是规范文件）：

1. **答案隔离发生在 schema 层**：考试/测验的"不泄题"靠 `schemas/exam.py` + `exam_projection` 的白名单投影，而不是靠 router 里 `if` 判断不漏字段。新增出参先看有没有现成投影可复用。
2. **写事实必须走唯一入口**：`KnowledgeEvidence` 的唯一构造点是 `knowledge_evidence.add_evidence`；`recompute_understanding` 是唯一状态推进点。绕过它写库 = 造出第二套掌握度。
3. **幂等/并发不写在 router**：需要在 SQLite 写锁后采样时间、需要 CAS 的（考试草稿、计划完成、治理租约）一律下沉 service，用 `version_id_col` + `idempotent_requests`。

### 已知的架构伤（照单全收，别当新发现）

| 伤 | 证据 | 影响 |
|---|---|---|
| router 反向依赖 | `services/papers.py` 延迟 import `router_quizzes.quiz_out`；`router_courses.py` 复用同一序列化函数；`router_learning.py` 复用 `router_subjects.subject_out` | 序列化应下沉到契约层；目前靠函数内 import 规避启动循环 |
| 63 处函数内懒导入 | `health-backend.md` §5.4 | 是"循环依赖已存在"的信号，不是风格选择 |
| 命名空间多主 | `/subjects` 由 3 个 router 发、`/courses` 由 2 个发（`health-backend.md` §2.2） | 改契约时容易漏改一处 |
| 4 套"到期/今日"入口 | `/review`、`/retention`、`/today`、`/cram/today`、`/learning/plan` | 同一屏两个"今天"口径不一致；R7 用 `entry_compat.py` 做只读投影过渡 |
| 日志近乎真空 | 11 条 `logger.*` / 116 模块（`health-backend.md` §6.2） | 索引/归档/降级失败在日志里不可见 |

---

## 7. 文档与代码的漂移记录（本文件发现的）

这些是**写本文时实测**与既有文档不一致的点，按"谁更可信"给出处置建议。

| # | 漂移 | 文档怎么说 | 实测 | 建议 |
|---|---|---|---|---|
| D1 | 表数量 | `_FACTS.md` 写 **64 张** | 现库 `sqlite_master` = **65**，多出 `knowledge_drafts`（`models/domain_knowledge.py:139`，被 `router_learning.py:702`、`router_notes.py:78`、`learning_report.py:169` 使用） | 以 65 为准；`_FACTS` 生成脚本的过滤条件需修 |
| D2 | 服务/路由规模 | `docs/ARCHITECTURE.md` 开头「范围与计数」写 **37 router / 88 service / 86 常规** | 脚本实测 **38 / 99 / 97**（274 行的台账已更新，正文段落未跟上） | 改正文三处数字；不影响脚本 PASS |
| D3 | 前端巨石文件 | `health-frontend.md`（11-13）写 `client.ts` 1275 行、`types.ts` 1411 行 | 现为 **60 / 24 行**：已拆成 `api/client/*.ts`（19 模块，1535 行）与 `api/types/*.ts`（~1949 行），两者退化为 barrel | 审计文档应标注"已完成"；`QUALITY-EXEMPTIONS.md` 的登记需同步移除 |
| D4 | 版本号字符串 | `package.json` = `1.22.0-beta`，`main.py:105` `version="Beta 1.22"` | `docs/` 下已有 **Beta1.23 开发日志** | 【待确认】1.23 是否只改了文档；发版前统一版本串 |
| D5 | 页面清单口径 | `_FACTS.md` 平铺列 27 个 `pages/*.tsx` | `App.tsx` 只注册 **22 个页面组件** + 5 条旧路径重定向；`CramPage / GoodQuestionsPage / QuizPage / ReviewPage / TodayPage` **不单独成路由**，而是被 `PracticePage.tsx:5-9` import 成 Tab 内容（所以仍在用，不是死文件） | 统计"页面数"时要区分**路由页 22** 与**页面组件 27**；改这 5 个文件等于改 `/practice` 的某个 Tab |
| D6 | 架构检查是否进门禁 | `health-backend.md` §1.2 断言"架构清点只能靠人手动跑"（当时 grep 无结果） | **已收口**：`scripts/quality_gate.py:227` 定义 `check_architecture()`，`:252` 把它列入门禁项 | 审计文档该条应标"已修"；后续别再把"检查脚本没进门禁"当现状引用 |

---

## 8. 一张图看懂"改动该落在哪"

```mermaid
graph LR
  A["要加一个新能力"] --> B{"有没有外部副作用？"}
  B -->|"调 LLM / 网络 / OCR"| C["service 里落实现 + 预算与降级<br/>router 只做编排"]
  B -->|"纯读写数据库"| D{"是不是新事实？"}
  D -->|"是新事实"| E["models/ 加表 + db.py 加幂等迁移<br/>+ 补 docs/ARCHITECTURE.md 台账"]
  D -->|"是已有事实的新视图"| F["service 只读聚合<br/>禁止再加第二套判据"]
  C --> G{"要不要给前端暴露？"}
  E --> G
  F --> G
  G -->|"要"| H["router_*.py 加端点 + schemas 出入参<br/>+ frontend/src/api/client/ 加域方法"]
  G -->|"只是内部/调试"| I["router_ai.py 或脚本，默认 include_in_schema=False"]
```

**自检清单**（提交前）：

1. `python scripts/check_architecture.py` → `PASSED (0 errors)`
2. 新表/新列 → 在 `db.py` 的幂等 ALTER 元组里加一行（顺序无关，每列独立 try）
3. 新路由 → `main.py` 注册 + `docs/ARCHITECTURE.md` 台账
4. 新前端页面 → `App.tsx` 加 lazy 路由，别再写 eager import
5. 任何"掌握/薄弱/到期"的新判据 → 先找 `mastery_policy.py` / `due_service.py`，能复用就别新建
