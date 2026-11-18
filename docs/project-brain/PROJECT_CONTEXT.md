# AI-learner 项目上下文（迁移用）

> 面向：接手本项目的开发者、迁移文档读者。
> 事实快照：HEAD `472208d`（2026-11-15，见 `_FACTS.md:3`）；本文代码复核日 **2026-11-18**。
> 事实优先级：`_FACTS.md`（自动生成）＞ 代码实测 ＞ `docs/STATUS.md` ＞ 开发日志。
> 分工声明：架构读 `ARCHITECTURE.md`、目录读 `DIRECTORY_GUIDE.md`、库表读 `DATABASE.md`、AI 流程读 `AI_WORKFLOWS.md`、技术裁决读 `TECH_DECISIONS.md`、API 全集读 `_FACTS.md` 或 `docs/API.md`。本文只回答三件事：**这是什么产品、做到哪一步、有哪些功能**。

---

## 1. 一句话定位

**AI-learner 不是聊天壳，而是"一份不会忘的学习档案 + 一位记得住你的老师"。**

- 产品自述：「一个不会忘的学习档案 + 一个记得住你的教师团队」（`docs/PROJECT-CHARTER.md:14`）
- 三句定位：不是通用知识库而是会教/会练/会记的学科助手；每个学科≈一位老师，共享学习者档案；知识库只是后台燃料（`PROJECT-CHARTER.md:19-23`）
- 运行形态：本机单用户 Web 应用，资料与学习记录留在 `data/`，只在调用模型时发送所需文本（`README.md:7`）

## 2. 为什么不是"聊天壳"

| 维度 | 通用聊天工具 | AI-learner | 证据 |
|---|---|---|---|
| 记忆 | 换会话即从零开始 | 学习档案跨会话：六档掌握度 + 错题三态 + 到期复习 | `PROJECT-CHARTER.md:8-17`；`docs/audit/health-check-summary.md:45` |
| 资料 | 每次重传，散落在对话里 | 本地资料库 + 任意层级分类树 + FTS5/混合检索 | `README.md:11-12`；`backend/app/router_categories.py`；`backend/app/router_search.py` |
| 会不会 | 只讲解，练不练看用户 | 讲解 → 出题 → 判分 → 错题 → 复习 → 学情闭环 | `README.md:7`、`README.md:14-17` |
| 掌握判断 | 无证据，靠感觉 | 证据门禁：做题/独立性/未用提示才推进档位，"查看解析"后不算独立掌握 | `PROJECT-CHARTER.md:41-42`；`backend/app/services/knowledge_evidence.py` |
| 教学纪律 | 一次性给答案 | 答案不剧透、关键推导标依据、一次一个知识点 | `PROJECT-CHARTER.md:31`、`PROJECT-CHARTER.md:40` |

**铁律摘要**（违反即回退，`PROJECT-CHARTER.md:38-45`）：教学优先于管理；功能内嵌优先、侧栏 ≤6 项；答案不剧透；证据说话；不编造；先讨论后动手；每批必验；留档。

## 3. 目标用户与典型场景

**目标用户：大学生**（期末复习 / 四六级 / 保研准备等日常自学场景）。

- 对外口径：`docs/product/product-brief.md:8`、`docs/product/AI-learner-产品介绍.md:5`
- 应试导向：期末/保研导向，要总结口诀、抓易错点（`PROJECT-CHARTER.md:34`）
- 真实使用痕迹：生产库 7 个学科 = 高等数学、蓝山 Python、红岩 Go、结构化程序设计、计算机网络、软件工程导论、英语四级；分类树 3 个一级节点（数学/计算机/英语）（2026-11-18 只读查询；`docs/AI-learner-Beta1.21-开发日志.md:27`、`STATUS.md:166`）；考试场景示例为「重邮历年高数半期题」（`docs/design/decisions-2026-11-12.md:132`）

| 场景 | 用户要什么 | 产品落点（证据） |
|---|---|---|
| 期末突击 | 一学期资料 → 重点 → 刷题 → 错题复盘 | 课程/章节课时（`router_courses.py`）、冲刺模式（`/api/cram/today`）、今日计划（`router_learning_plan.py:21`） |
| 四六级 | 单词按周目标推进、写作批改 | 单词目标计划（`router_word_plan.py:24` 的 CET4/CET6）、写作（`router_writing.py`）、英语页（`frontend/src/pages/EnglishPage.tsx`） |
| 保研/科研 | 论文快速读懂、多篇对比 | 论文分析/对比（`router_papers.py:28-67`）、四阶段导读（默认关闭，见 §7.2） |
| 日常自学 | 拍题/讲义进库、随时问、按遗忘曲线复习 | OCR（`router_ocr.py`）、对话（`router_chat.py`）、SRS（`router_review.py`） |

## 4. 学习闭环（产品主线）

```
导入资料 → 清洗/分类 → 知识点抽取 → 讲解（含检查点）→ 练习/测验 → 判分
   → 证据入档（六档掌握度）→ 错题三态 → SRS 复习 → 今日计划/学情 → 下一轮
```

对应实现分散在 `backend/app/router_*.py` 与 `backend/app/services/*.py`，明细见 §7；闭环定义见 `README.md:7`、`docs/RELEASE-CRITERIA.md:9-15`。

## 5. 当前版本与开发阶段

| 口径 | 值 | 证据 |
|---|---|---|
| 服务版本串（OpenAPI / 健康接口） | **Beta 1.22** | `backend/app/main.py:105`；`backend/app/schemas/common.py:59-61`；`frontend/package.json:3`（`1.22.0-beta`） |
| README 标注 | Beta 1.22（2026-11-13） | `README.md:3` |
| 正在开发 | **Beta 1.23（未发版）** | `docs/AI-learner-Beta1.23-开发日志.md:1-4`；`docs/checkpoints/2026-11-15-1620-stop.md:6` |
| 版本打标 | **无 git tag** | `_FACTS.md:5` |
| 运行实例 | `http://127.0.0.1:8000`，开关默认关 | `docs/STATUS.md:133`；`backend/app/config.py:19-20`、`config.py:43-48` |

**开发阶段判断：Beta 收尾期，不是 v1.0。**

- v1.0 退出条件为 8 组（A1–A8）且需"真实使用 2 周"，当前多项未勾选（`docs/RELEASE-CRITERIA.md:9-51`）
- 用户 2026-11-13 明确：**不着急结束 beta**，由用户自己满意后通知（`RELEASE-CRITERIA.md:5`）
- 当前仍是"功能批次 + 重构批次交替"，下一批主题见 `ROADMAP.md`

## 6. 技术栈与规模（事实层）

| 项 | 数字 / 说明 | 证据 |
|---|---|---|
| 技术栈 | Python 3.12 · FastAPI · SQLAlchemy · SQLite(FTS5)；React 18 · TS · Vite · Tailwind；无向量库，语义检索依赖可选 `fastembed` | `README.md:104` |
| API 路由 | **257 条**（其中 `/docs`、`/docs/oauth2-redirect`、`/openapi.json`、`/redoc` 4 条为框架路由，其余挂 `/api`） | `_FACTS.md:8-268` |
| 数据表 | **64**（`_FACTS.md:270`）；`ARCHITECTURE.md` §7 D1 记录实测含 `knowledge_drafts` 为 65，差异属计数口径 | `_FACTS.md:270`；`tests/artifacts/f2-a/production-readonly-v3.json` |
| 后端服务文件 | 99 个 `services/*.py`（其中 1 个包标记、1 个离线迁移） | 实测 `ls backend/app/services/*.py`；门禁输出 `137/137 modules` |
| 路由文件 | 38 个 `router_*.py`、39 个 `APIRouter` | 门禁输出（2026-11-18）；`_FACTS.md:380-419` |
| 前端页面 | 27 个页面组件，其中 22 个独立路由 + 5 个作为 `/practice` Tab（口径见 `ARCHITECTURE.md` §7 D5） | `_FACTS.md:421-449`；`frontend/src/App.tsx:74-121` |
| 测试 | 118 个 pytest 文件 + 37 个 Node 验收脚本 | `_FACTS.md:469`；实测 `tests/test_*.py` = 118 |
| 门禁 | `scripts/quality_gate.py`：Ruff / ESLint(SKIP) / tsc / 行数 / 架构 / pytest；`--fast` 跳过 pytest | `README.md:75-81`；本次实测 `--fast` **PASS / exit 0**（2026-11-18） |
| 基线测试 | Beta 1.22 全量 **2454 passed**、门禁 139 秒 | `README.md:79`；`docs/STATUS.md:162` |

> 注：`docs/audit/health-check-summary.md` 与体检报告里的 `schemas.py 1460 行 / types.ts 1411 行 / LearningPage 1360 行` 已被后续重构推翻（现 `types.ts` 24 行 barrel、`LearningPage.tsx` 205 行），引用时请以 `ARCHITECTURE.md` §7 的漂移表为准。

## 7. 功能清单（三栏）

### 7.1 已实现（Beta 1.22 已发布 / 已在运行实例生效）

| # | 能力 | 证据（路由或文件） | 备注 |
|---|---|---|---|
| 1 | 资料导入：PDF/DOCX/MD/TXT、粘贴文本、网页、arXiv | `router_documents.py:51`（upload）、`:81`（text）、`:149`（ingest-url）、`:155`（ingest-arxiv） | 解析/分块/FTS5 见 `services/documents.py` |
| 2 | 图片 OCR 与版面 | `router_ocr.py`；`services/ocr_layout.py`；`frontend/src/pages/OcrPage.tsx` | 未识别字形标 `⟦?⟧`，不猜 |
| 3 | 任意层级分类树（深度 12、防环、迁移/回滚） | `router_categories.py`；`services/categories.py`；`frontend/src/components/category/` | 真实迁移 14 节点（后调为 12，见 `STATUS.md:166`） |
| 4 | 课程生成与课时 | `router_courses.py`；`services/courses.py`；`CourseDetailPage.tsx` | 4–8 课时，见 `README.md:13` |
| 5 | 教学会话状态机（教法契约/阶段推进） | `router_teaching_session.py`；`services/session_machine.py`、`services/teaching.py`；`TeachingSessionPage.tsx` | 1.20.1 修过 P0，`services/teaching.py` 1035 行（豁免登记 1080） |
| 6 | 讲义块 / 随堂检查点 / 判分 | `router_learning.py:293`（teach）、`:308`（checkpoint）、`:496`（submit）；`LessonPage.tsx` | 答案隔离见 `PROJECT-CHARTER.md:40` |
| 7 | 证据与六档掌握度 | `router_knowledge.py`；`services/knowledge_evidence.py`；`services/mastery_policy.py` | 六档为唯一权威（`health-check-summary.md:43-45`） |
| 8 | 错题三态（待验证/已订正/已复做对） | `router_mistakes.py:27-68`；`services/mistake_states.py` | 订正≠复做对 |
| 9 | SRS 复习（1/3/7/14/30 天、配额、按学科分组） | `router_review.py:28-203`；`services/review_queue.py`、`due_service.py` | 四套调度不合并（`health-check-summary.md:78`） |
| 10 | 每日计划 `/learning/plan`（reason/source/minutes/预算） | `router_learning_plan.py:21-68`；`services/daily_plan.py`、`plan_policy.py` | 与旧 today/cram/review 兼容并存 |
| 11 | 资料治理（导入后自动整理、风险分级、版本快照、回滚、退役 chunk GC） | `router_curation.py:15-64`；`services/curation.py` | 62 项测试，见 1.22 日志 §3 |
| 12 | 全局检索（FTS5 / 混合） | `router_search.py`；`router_documents.py:102`（正文级） | — |
| 13 | 论文分析 / 多篇对比 / 对比导出 | `router_papers.py:28-67`；`PaperAnalysisPage.tsx`、`PaperComparePage.tsx` | 四阶段导读另计（§7.2） |
| 14 | 数据导出 / 导入 / 备份恢复 | `router_data.py:15-62`；`services/data_export.py`、`data_import.py`、`data_guard.py` | zip = manifest + DB 快照 + uploads + 非敏感配置，排除 Key |
| 15 | 学情：日/周报、学习报告 + PDF | `router_learning.py:61-76`；`services/insights.py`、`learning_report.py` | `GET /learning/report.pdf` |
| 16 | 编排层（生成→审核→修订≤2→降级，默认关） | `config.py:19`；`services/orchestrator.py`；`router_system.py:29` | `ORCHESTRATOR_ENABLED=false` |
| 17 | R7 旧入口兼容投影（默认关） | `config.py:43-45`；`services/entry_compat.py` | `R7_COMPAT_PROJECTION=false` |
| 18 | 对话（含联网搜索、引用、存档） | `router_chat.py`；`services/websearch.py`；`ChatPage.tsx` | 无 `TAVILY_API_KEY` 时联网降级提示 |
| 19 | 名言 / 学习卡片 / 写作 / 知识包 / PWA / 五皮肤 | `router_quotes.py`、`router_cards.py`、`router_writing.py`、`router_packs.py`；`InstallPrompt.tsx`（注册 `/sw.js`）；`frontend/src/theme.ts` | PWA 仅 PROD 注册 |
| 20 | 质量门禁与架构校验 | `scripts/quality_gate.py`；`scripts/check_architecture.py` | 2026-11-18 `--fast` PASS，架构 137/137、0 errors |

### 7.2 开发中（Beta 1.23 已合入但未发版 / 待验收）

| # | 能力 | 证据（路由或文件） | 当前卡点 |
|---|---|---|---|
| 1 | 入库清洗层（只删装饰、公式白名单、`⟦?⟧` 计数、幂等回填） | `services/text_clean.py:1-20`；`documents.content_clean`/`clean_stats` | 已回填 40 份；误删 ε/− 事故已修（1.23 日志 §4） |
| 2 | 资料归属推断 `/documents/scopes` | `router_documents.py:88`；`services/`（scopes 实现） | 低置信不猜，待真实链路抽检 |
| 3 | 正文级搜索 `/documents/search` | `router_documents.py:102` | FTS5 优先 → LIKE 降级并标 engine |
| 4 | 掌握度总览 / 弱项 / 热力图 | `router_mastery.py:12-23`；`frontend/src/components/heatmap/`、`KnowledgeHeatmapPage.tsx` | 10 次独立验收中 Q10 曾抓出混入非近期点，已修 |
| 5 | AI 笔记（章节笔记：生成/确认/409 乐观锁/降级） | `router_notes.py:119-176`；`NotesArchivePage.tsx`、`NoteDetailPage.tsx` | 后端 54 项测试；待 Lead 独立审查 / PO 验收（`STATUS.md:20-34`） |
| 6 | AI 只读工具层（5 工具 + ToolResult + 8 错误码） | `router_ai.py:34`；`services/ai_tools.py` | 与助手共享预算 |
| 7 | 全局学习助手（ask / hints / settings，五入口上下文白名单） | `router_ai.py:43-61`；`components/assistant/AssistantAskPanel.tsx`、`AssistantHints.tsx` | 守卫 409 风险与 citations 跳转未收尾（见 `KNOWN_ISSUES.md`） |
| 8 | 单词目标计划（100/周→20/天→10 词/组、两阶段、周测） | `router_word_plan.py:60-97`；`components/words/WordPlanPanel.tsx`、`WordsTab` | Q1 44 项、回归合计 134 passed（`STATUS.md:12`）；**前端独立验收未做**（checkpoint 未完成 1） |
| 9 | 考试模式后端（服务端时钟、草稿 CAS、惰性封卷、答案白名单、未答不计分母） | `router_quizzes.py:142-179`、`:391`；`services/exam_mode.py`、`exam_projection.py`；迁移 `exam_migration.py` | `EXAM_MODE_ENABLED=false`（`config.py:20`），生产库未跑通完整链路 |
| 10 | 考试模式前端（本地计时 + 锁问答/锁可视化） | `frontend/src/components/exam/ExamMode.tsx:18,45,54`；`QuizPage.tsx:52-65` | **缺**服务端 deadline、自动交卷、草稿 CAS(202)、答案揭示；checkpoint 未完成 2 |
| 11 | F1 论文四阶段导读 | `config.py:48`；`router_papers.py:24,86-107`；`components/paper/PaperGuide.tsx` | `PAPER_GUIDE_ENABLED=false`，未被 1.23 发版清单收录，需产品验收 |
| 12 | F2 交互式知识可视化 MVP（binomial） | `services/teaching_visualization.py`；`assets/teaching/binomial_v1.json`；`components/visualization/` | 生产准入口径冲突（资产已含 1 条 binding，文档称空），见 `KNOWN_ISSUES.md` KI-20 |
| 13 | 八页视觉/信息架构改造 | 首页、学科档案、资料库三/四层分组、资料详情体检、笔记库、热力图、英语页、首页 AI | 证据：`docs/AI-learner-Beta1.23-开发日志.md:13-23`；组件目录 `frontend/src/components/{library,heatmap,learning,notes,words}/` |

### 7.3 规划中（仅有设计稿/规格/退出条件，未实现或未排期）

| # | 能力 | 依据（文档） | 说明 |
|---|---|---|---|
| 1 | 无资料课程（课纲先行 + AI 草稿审校，A+C 路线） | `docs/design/no-material-course-spec.md`；`decisions-2026-11-12.md:145-151` | 代码无对应实现，【待确认】排期 |
| 2 | 知识地图多视图（点掌握度直接补习） | `RELEASE-CRITERIA.md:14`；`decisions-2026-11-12.md:66` | 当前只有热力图，非地图 |
| 3 | 独立练习协议 / 讲解阅读器 / QuestionCard / 学科自适应 / 专注模式 | `RELEASE-CRITERIA.md:15` | `LearningQuestionCard.tsx` 是既有组件，未达"独立协议"；专注模式前端未搜到实现 |
| 4 | 生成学科大笔记（章节笔记可合并、保留 front matter） | `decisions-2026-11-12.md:65`、`:197-205` | 笔记已有，合并/导出未做 |
| 5 | S3 导入管线剩余（复用 archive 租约、按版本幂等续跑、打回率指标） | `STATUS.md:201` | 编排层已接、管线未收尾 |
| 6 | 资料治理 LLM 归属建议在真实链路启用并验收 | `STATUS.md:205`；`STATUS.md:192` | E2E 中关闭，仅单测 stub |
| 7 | 门禁补齐：隐私泄漏、文档漂移、覆盖率、skip 预算、包体积 | `health-check-summary.md:67-74` | 仅架构检查已接入 |
| 8 | 桌面应用打包（PyInstaller + pywebview + Inno Setup，P1–P4） | `RELEASE-CRITERIA.md:53-87` | 正式版形态；排在功能批次后 |
| 9 | 多用户/登录/公网 | `README.md:108`；`PROJECT-CHARTER.md:88` | 明确 S3 前不做 |
| 10 | 手机真机验证 | `STATUS.md:194`；`decisions-2026-11-12.md:45` | 仅 headless 390px 验证 |
| 11 | F3 操作事件探索（事件只作过程证据） | `decisions-2026-11-12.md:86-93` | 待 F2 验证后再定 |
| 12 | 数据修复：13 个知识点待校准重算、补足证据覆盖 | `STATUS.md:204`；`STATUS.md:191` | 12 条证据仅覆盖 1 个知识点 |
| 13 | 发版 Beta 1.23（STATUS/README 更新、全量门禁、打标） | `docs/checkpoints/2026-11-15-1620-stop.md:31` | 未完成 5 |

## 8. 明确不做 / 产品边界

- 不做通用知识库、笔记软件（`PROJECT-CHARTER.md:87`）
- 不做账号体系、公网多用户（S3 之前）（`PROJECT-CHARTER.md:88`）
- 不为"看起来多"加页面；功能内嵌优先，侧栏不超过 6 项（`PROJECT-CHARTER.md:39`）
- 不编造学习数据：自评不写成做题证据，演示不写成学生表现（`PROJECT-CHARTER.md:90`）
- 不做未经测试的提交、不跳过验收发版（`PROJECT-CHARTER.md:91`）
- 明确不合并：复习调度四套算法、`router_learning` 巨石、`mistakes` 兼容别名（`health-check-summary.md:77-81`）

## 9. 代号表（读文档必备）

| 代号 | 含义 | 出处 |
|---|---|---|
| S2 / S3 / S4 | 分类树 / 编排接入 / 页头与 IA 收敛 | `docs/STATUS.md:120-154`；S4 见 `docs/AI-learner-Beta1.22-开发日志.md:21-28` |
| R0–R8 | 体检后的重构批次（R1 掌握度、R2 schemas、R3 前端 barrel、R4 懒加载、R5 LearningPage、R6 models、R7 入口收敛、R8 日志） | `health-check-summary.md:49-63` |
| F1 / F2 / F3 | 论文四阶段导读 / 交互式可视化 / 操作事件探索 | `decisions-2026-11-12.md:84-93` |
| Q1 / Q9 / Q10 / Q11 | 单词目标计划 / 首页全局助手 / 热力图 / 个性化笔记 | `STATUS.md:3-34`、`:220-231` |
| B1 / B2 | 六档掌握度 / 错题三态 | 1.20.1 日志 §2–§3 |
| T01–T42 | 早期任务单编号，`docs/tasks/T*.md` | `docs/ROADMAP.md:174`；实测最大 `T42_b3_page_index.md` |

## 10. 下一步该读什么

1. 想动手改代码 → `AGENT_HANDOFF.md`（跑起来、铁律、坑）、`ARCHITECTURE.md`（改动落点）
2. 想知道"现在到哪一步" → `ROADMAP.md`、`KNOWN_ISSUES.md`
3. 想核对原始记录 → `_FACTS.md` → `docs/STATUS.md` → 最新 checkpoint → 最新开发日志（`PROJECT-CHARTER.md:83`）
