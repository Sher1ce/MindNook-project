# AGENT_HANDOFF · 给接手 AI-learner 的下一位 Coding Agent

> 目标读者：**没有参与过本项目的 Agent**（例如 Antigravity / Gemini / Claude）。
> 读完本文你应该能：跑起来、看懂关键代码、知道哪些不能碰、知道接下来做什么。
> 事实基准：仓库 HEAD 与 `docs/project-brain/_FACTS.md`（自动生成）；两者冲突时以代码为准。

---

## 1. 一页速览

| 项 | 内容 |
|---|---|
| 产品 | **AI-learner**：本地优先的 AI 学习助手（不是聊天壳） |
| 用户 | 大学生（期末复习 / 四六级 / 保研），**单用户、本地运行** |
| 形态 | FastAPI 后端 + React18/TS 前端 + SQLite（WAL、FTS5）打包成一个本地 Web 应用 |
| AI | DeepSeek API（OpenAI 兼容）+ 本地 RapidOCR；无云端向量库 |
| 数据 | 全在 `data/study.db` 与 `data/材料库/`，**不上传**；导出/导入功能自带 |
| 版本 | 见 `backend/app/main.py` 与 `backend/app/config.py`（Beta 1.2x），发版记录在 `docs/AI-learner-Beta1.*-开发日志.md` |
| 质量 | `python scripts/quality_gate.py`（ruff + tsc + 行数预算 + 架构检查 + 全量 pytest）；当前约 3000 测试 |
| 领域 | 教（讲解/出题/会话）/ 知（知识点与证据）/ 复（复习/错题）/ 资（资料与治理）/ 入（入库）/ 聊（对话）/ shared |

**一句话**：把教材习题喂进来 → AI 拆成知识点 → 讲解/出题/判分 → 用**证据**推进六档掌握度 → 安排复习 → 生成个人笔记。

---

## 2. 五分钟跑起来

```bat
cd /d D:\Projects\study-agent
.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
:: 前端（开发时）
cd frontend && npm run dev
:: 或直接用构建产物（后端静态托管）
```
- 首次使用需在设置页填 **DeepSeek API Key**（存在本机 `user_settings`，不写日志）
- 健康检查：`GET /api/health`
- 全量测试：`.venv\Scripts\python.exe scripts\quality_gate.py`（约 3 分钟，独占运行）
- 快速检查：加 `--fast`（跳过 pytest）

---

## 3. 架构地图（先记这三层）

```
React (pages/components/api)  ──HTTP──▶  FastAPI routers (router_*.py)
                                              │
                                              ▼
                                     services/*.py（业务核心，全部逻辑在这）
                                              │
                                    ┌─────────┴─────────┐
                                    ▼                   ▼
                            models/（SQLAlchemy）   llm.py / OCR / 检索
                                    │
                                    ▼
                              SQLite (data/study.db)
```

- **router 只做参数校验与响应组装**；业务逻辑在 `services/`；表定义在 `models/domain_*.py`
- 领域归属由 `scripts/check_architecture.py` 强制（模块→域 的映射写死在 `docs/ARCHITECTURE.md` 表格里，新增模块必须登记，否则门禁失败）

---

## 4. 核心代码在哪（按"要改什么"查）

| 你要改的东西 | 去哪 |
|---|---|
| 讲解生成（三档深度/多风格/检查点/缓存） | `backend/app/services/teaching.py` + `schemas/teaching.py` |
| 教学会话状态机（阶段推进/冻结/超时） | `services/session_machine.py`、`router_teaching_session.py` |
| 出题与判分 | `services/quiz.py`、`services/orchestrator*.py`（审核-修订）、`router_quizzes.py` |
| 掌握度与证据（六档唯一入口） | `services/knowledge_evidence.py`、`router_knowledge.py` |
| 复习调度/错题三态 | `services/review_queue.py`、`services/mistake_states.py` |
| 今日任务与预算 | `services/daily_plan.py`、`services/plan_policy.py`、`services/plan_completion.py` |
| 资料导入/清洗/切片/索引 | `services/documents.py`、`services/text_clean.py`、`services/parsing.py`、`services/ocr*` |
| 资料治理（低风险自动/高风险待确认） | `services/curation*.py`、`router_curation.py` |
| 检索（FTS5，无向量库） | `services/retrieval.py`、`services/content_search.py` |
| AI 笔记 | `services/notes_agent.py`、`notes_context.py`、`router_notes.py` |
| 全局助手（上下文契约+工具+提醒） | `services/assistant_context.py`、`assistant_ask.py`、`assistant_hints.py` |
| AI 工具层（5 个只读工具+信封+预算） | `services/ai_tools.py`、`ai_contract.py`、`router_ai.py` |
| 论文分析/对比/四阶段导读 | `services/papers.py`、`paper_compare.py`、`paper_guide.py` |
| 单词目标计划（目标/周测/两阶段） | `services/word_plan.py`、`word_sessions.py`、`router_word_plan.py` |
| 前端路由与页面 | `frontend/src/App.tsx` → `pages/*` |
| 前端 API 层 | `frontend/src/api/client/*`（按域拆） + `api/types/*` |
| 设计规范（必读） | `docs/design/DESIGN-SYSTEM.md` |

---

## 5. 不可破坏的铁律（改代码前先读）

1. **答案不剧透**：讲解/检查点默认不返回答案与评分锚点；必须显式 reveal 才给。相关：`services/paper_guide.py`、`schemas/quiz.py` 的白名单投影、`assistant_context` 的剥离逻辑
2. **证据说话**：掌握度只由证据（独立作答/复述/跨时复测）推进；**自评、看答案、用提示不算**。唯一写入口 `services/knowledge_evidence.py`；**任何 AI 生成物（笔记/建议/操作）都不能写证据**
3. **不编造**：资料里没有的内容标 `[通用]`；引用必须可溯源（citations 带 id）；生成失败要降级，不能猜
4. **本地优先与隐私**：数据不出本机；导出包**不含 API Key**；不把真实库/上传文件提交进 git；`tests/artifacts/` 已整体 gitignore
5. **迁移硬规则**：任何改写既有数据的脚本必须 **默认 dry-run → 人工比对样例 → 语义守恒断言 → apply → 抽查 → 支持 `--reset`**（来历：清洗层曾误删 `ε/−`，见 §7）
6. **AI 不执行自己写的代码**：可视化走"配置数据驱动 + 前端白名单组件"，不 eval、不动态执行
7. **一页一职责 / 渐进披露**：页面顶部一句话职责；一屏一个主按钮；细节折叠（`DESIGN-SYSTEM.md` §1–§2）
8. **行数预算**：单文件 >600 需登记豁免（`docs/QUALITY-EXEMPTIONS.md`），>900 未登记直接 FAIL
9. **门禁独占**：跑 `quality_gate.py` 时停掉其他写文件/跑测试的任务，否则 flake 与误判

---

## 6. 当前状态（截至最后一次提交）

| 项 | 状态 |
|---|---|
| 全量门禁 | PASS（约 3000 passed，188s） |
| 已完成并验收 | 首页/学科档案/资料库/资料详情/学习档案(笔记)/热力图/英语(单词) 七页改造；清洗层、资料归属、正文搜索、掌握度接口、AI 笔记、AI 工具层、AI 助手、单词计划、考试模式**后端** |
| 独立验收 | 10 次（含 1 次抓缺陷后复验） |
| **未完成** | ① 考试模式**前端**接入（后端已有，开关 `EXAM_MODE_ENABLED` 默认关）② Q1 单词前端真实链路验收 ③ Q9 助手真实链路复验 ④ citations `document_id` 前端跳转 ⑤ **Beta 1.23 发版**（STATUS/README/打标） |

> 详细清单：`docs/checkpoints/2026-11-15-1620-stop.md`；发版条件：`docs/RELEASE-CRITERIA.md`。

---

## 7. 容易踩的坑（血泪清单）

| 坑 | 表现 | 正确做法 |
|---|---|---|
| **编码** | Windows GBK 控制台读中文报 `UnicodeDecodeError` / 输出乱码 | Python 里用 `read_text(encoding='utf-8')`；subprocess 用 `decode('utf-8','ignore')` |
| **pytest 并发** | `-n auto` 把 CPU 打满、与门禁互相干扰 | 定向测试用 `-n 4`；全量只由门禁跑 |
| **SQLite 只读** | 直接连库会锁/污染 | `sqlite3.connect('file:data/study.db?mode=ro', uri=True)` |
| **时间/跨日** | 曾出现"北京跨日后测试全红" | ORM 默认值用 `lambda: now()`（惰性），别用 `default=now`（已在 `models/` 修正，勿回退） |
| **chunk 重复** | reindex 曾追加而非替换（1453 vs 932） | `index_document(..., replace=True)`；去重脚本 `scripts/dedupe_chunks.py`（dry-run） |
| **清洗误删** | emoji 规则吃掉 `ε − →` | `services/text_clean.py` 有数学白名单与公式定界保护；改规则必须跑"数学 token 守恒"断言 |
| **守卫过严** | 有历史 running 会话时助手永久 409 | `assistant_context.guard_assessment` 按入口+时效（仅 course/review 近 2h）；陈旧会话 24h 自动 abandoned |
| **口径不一** | 六档 vs 旧五级导致百分比不一致 | 统一走 `/api/mastery/overview`（六档）；旧 `/mastery/map` 仅兼容 |
| **前端门禁** | 前端测试一次性文件 >600 行 | 已在 `QUALITY-EXEMPTIONS.md` 登记 3 个验收脚本；新增脚本请拆分或登记 |
| **ESLint** | 未配置，前端只有 tsc | 门禁里是 SKIP，不等于前端无问题 |

---

## 8. 接手第一天建议（按顺序）

1. 跑一次门禁，确认基线 PASS；读 `docs/checkpoints/2026-11-15-1620-stop.md`
2. 读 `docs/design/DESIGN-SYSTEM.md` 与 `docs/project-brain/PROJECT_CONTEXT.md`，建立产品观
3. 做**考试模式前端接入**（后端接口已就绪，契约见 `docs/design/quiz-exam-mode-ruling.md`）：服务端时钟/倒计时/草稿 CAS/超时自动交卷/未答统计/答案白名单
4. 跑 Q1 单词与 Q9 助手的**真实链路**验收（接口均为 200），补齐 citations 跳转
5. 发 **Beta 1.23**：更新 STATUS/README → 全量门禁 → 打 tag → 写发版日志

---

## 9. 文档索引（按需查）

| 文档 | 用途 |
|---|---|
| `docs/project-brain/PROJECT_CONTEXT.md` | 定位/用户/功能与阶段 |
| `docs/project-brain/ARCHITECTURE.md` | 技术栈与模块关系（Mermaid） |
| `docs/project-brain/DIRECTORY_GUIDE.md` | 目录与核心代码职责 |
| `docs/project-brain/DATABASE.md` | 64 张表分组 + ER 图 + 迁移机制 |
| `docs/project-brain/AI_WORKFLOWS.md` | 11 条 AI 流程的输入/服务/输出/表/降级 |
| `docs/project-brain/API_CONTRACTS.md` | 核心 40–60 接口 |
| `docs/project-brain/TECH_DECISIONS.md` | 决策的背景/取舍/被放弃方案 |
| `docs/project-brain/ENGINEERING_QUALITY.md` | 测试/门禁/技术债/风险 |
| `docs/project-brain/ROADMAP.md` | 进度与下一步 |
| `docs/project-brain/KNOWN_ISSUES.md` | 已知问题与排查 |
| `docs/project-brain/DEVELOPMENT_GUIDE.md` | 环境/运行/调试/故障 |
| `docs/PROJECT-CHARTER.md` | 产品初衷与铁律（最有价值的"为什么"） |
| `docs/RELEASE-CRITERIA.md` | Beta 退出条件与交付要求 |
| `docs/ARCHITECTURE.md` | 领域地图（门禁读它） |
| `docs/QUALITY-EXEMPTIONS.md` | 行数豁免与复查期限 |
