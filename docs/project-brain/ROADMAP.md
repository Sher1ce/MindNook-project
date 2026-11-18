# AI-learner 路线图（迁移用）

> 组织方式：已完成（按版本里程碑）→ 进行中 → 待开发 → 暂缓 → 下一阶段前五项。
> 来源：`docs/checkpoints/2026-11-15-1620-stop.md`、`docs/AI-learner-Beta1.23-开发日志.md`、`docs/AI-learner-Beta1.22-开发日志.md`、`docs/STATUS.md`、`docs/RELEASE-CRITERIA.md`、`docs/audit/health-check-summary.md`。
> 与 `docs/ROADMAP.md` 的关系：那一份停在 **Beta 1.11**（S0–S3 阶段规划，`docs/ROADMAP.md:4`），是历史路线；本文是迁移视角的当前进度，二者不合并。
> 复核日：2026-11-18；HEAD `472208d`（`_FACTS.md:3`）。

---

## 0. 时间线（截至 2026-11-18）

```mermaid
timeline
    title AI-learner Beta 里程碑（2026-11）
    11-03 ~ 11-08 : Beta 1.0–1.9 基础闭环 / 讲解与检索 / 论文分析 / 课程生成 / 归档
    11-09 ~ 11-10 : Beta 1.10–1.19 视觉五皮肤 / 教学闭环 / 归纳师 / 学情 / 全局搜索 / 讲解 v2 / 换讲法 / PWA
    11-11 ~ 11-12 : Beta 1.20 教学会话状态机 · 1.20.1 六档掌握度 + 错题三态 · 1.21 分类树 + 资料治理
    11-13         : Beta 1.22 页头收敛 / 数据导出导入 / 编排接入 / 代码体检（R0–R8 批准）
    11-14         : R7 复习/今日入口收敛（M4 兼容投影，未提交验收）
    11-15         : Beta 1.23 开发日：8 页改造 + 8 项后端能力 + 2 次数据事故 + 10 次独立验收
    11-16 ~ 11-18 : 收工留档 / 迁移文档（本文档集）· 1.23 未发版
```

## 1. 已完成（按版本里程碑）

### 1.1 版本总表

| 版本 | 主题 | 关键交付（证据） |
|---|---|---|
| 1.0–1.9 | 基础闭环成型 | 资料导入/切分/检索、学科与知识点、自测、错题、复习、论文分析、课程生成、归档；逐版见 `docs/AI-learner-Beta1.*-开发日志.md` |
| 1.10 | 视觉 + SRS v2 + tutor 结构 | 五套皮肤/插画/名言；`frontend/src/theme.ts`；SRS 阶梯 1/3/7/14/30 |
| 1.11 | 教学闭环 MVP + IA 大改 | 讲义块→讲解→题→判分→事件；6 项侧栏（`frontend/src/components/Sidebar.tsx:7-18`） |
| 1.12 | 归纳师 + 学情师 | 草稿确认（`router_learning.py` drafts）、日/周报（`router_learning.py:61`） |
| 1.13 | 全局搜索 / 对话存档 / 难度自适应 / 预览全文 | `router_search.py`、`router_chat.py`、`router_documents.py:172` |
| 1.14 | 今天先学这个 / 学习报告导出 | `router_learning.py:74-76`（report + pdf） |
| 1.15 | 聊天记录可检索 + 本周学情上首页 | `router_chat.py`、`components/InsightsCards.tsx` |
| 1.16 | 讲解 v2（分层/checkpoint/错因）+ 类比库 + 延迟复测 + 报告 PDF | `services/teaching.py`、`router_analogies.py`、`router_retention.py` |
| 1.17 | 讲解质量修正（答案隔离/防抄题） | `services/teaching.py`、模板题库清洗 |
| 1.18 | 讲解鲁棒性 + 类比命中 + 动线 + 周报 | 1.18 开发日志 |
| 1.19 | 换讲法（4 style）/错题复测闭环/存档页/PWA/性能 | `router_quizzes.py:202`（variant）、`router_mistakes.py:67-68`、`InstallPrompt.tsx` |
| **1.20** | 教学会话状态机 / 会话页 / 教学感评测 / mermaid / 热力图 / 搜索增强 | `services/session_machine.py`、`TeachingSessionPage.tsx`、`components/visualization` 前置 |
| **1.20.1** | P0 修复 + B1 六档 + B2 错题三态 + 治理基线 | `services/knowledge_evidence.py`、`services/mistake_states.py`、`scripts/quality_gate.py`；model 0/3→3/3（1.20.1 日志:30-33） |
| **1.21** | 分类树 + 导入后自动整理 | `router_categories.py`、`router_curation.py`；真实迁移 14 节点/7 学科/数据零丢失（1.21 日志:26-29） |
| **1.22** | 页头收敛 + 数据导出导入 + 治理收尾 + S3 编排 + 代码体检 + 门禁提速 | `services/data_export.py`、`router_data.py`、`services/orchestrator.py`、`health-check-summary.md`；全量 2454 passed / 门禁 139 秒（1.22 日志:71-79） |

### 1.2 重构批次 R0–R8 实际状态（代码实测，2026-11-18）

| 批次 | 内容 | 状态 | 证据 |
|---|---|---|---|
| R0 快赢 | 对比度/theme token、死代码、STATUS 数字 | 部分 | `docs/audit/r0-contrast-*.png`（5 皮肤对比度复核截图）；数字回填仍滞后（见 `KNOWN_ISSUES.md` KI-21） |
| R1 掌握度统一 | 六档唯一权威 + `mastery_policy` | 代码已实现 | `backend/app/services/mastery_policy.py`；`health-check-summary.md:43-47`；STATUS 记"待最终验收"（`STATUS.md:112-118`） |
| R2 schemas 拆分 | 6 域 + 门面 re-export | 已实现 | `backend/app/schemas/__init__.py:1-20`（barrel）、`schemas/{common,content,knowledge,quiz,teaching,review}.py` |
| R3 前端 barrel | `types.ts`/`client.ts` 按域拆 | 已实现 | `frontend/src/api/types.ts`（24 行 barrel）、`api/client.ts`（60 行 barrel）、`api/client/*.ts` 19 模块 |
| R4 路由懒加载 | `React.lazy` 分批 | 已实现 | `frontend/src/App.tsx:17-40`（19 个 lazy 页面） |
| R5 LearningPage 拆分 | 抽 hooks/子组件 | 已实现 | `LearningPage.tsx` 现 205 行（原 1360），`components/learning/` 9 个组件 |
| R6 models 拆域 + SubjectDetailPage | 门面兼容 | 已实现 | `backend/app/models/`（10 文件 + 门面）、`SubjectDetailPage.tsx` 现 302 行（原 930）、`pages/subject/` |
| R7 入口收敛 | due_service + 前端收敛 | 已实现、默认关 | `services/due_service.py`、`services/entry_compat.py`、`config.py:43-45`；M4 记录见 `STATUS.md:87-103` |
| R8 日志补齐 | 关键路径结构化日志 | 部分 | 99 个 service 文件约 28 个有 logger（实测）；无验收记录 【待确认】 |

> 说明：`health-check-summary.md:49-63` 的计划表与 `STATUS.md` 只登记到 R1/R7，R2–R6 的完工没有回写验收段，属**文档滞后**而非未做。正式验收仍需独占全量门禁。

### 1.3 Beta 1.23 已合入（未发版，2026-11-15）

来源：`docs/checkpoints/2026-11-15-1620-stop.md:10-15`。这些能力已在 HEAD 上，但因 §2 五项未收口而不计入"已发布"。

| 类别 | 已合入内容 | 证据 |
|---|---|---|
| 设计 | DESIGN-SYSTEM v1（三条铁律、页面模板、AI 结构化输出 8 字段、12 条反模式）；决策 §14–§27 | `docs/design/DESIGN-SYSTEM.md`；`decisions-2026-11-12.md:108-218` |
| 前端 | 首页收敛、学科档案分组列表、资料库三层分组+异常筛选、资料详情体检、学习档案=笔记库、热力图、英语两阶段、首页 AI | `docs/AI-learner-Beta1.23-开发日志.md:13-23`；`components/{library,heatmap,notes,words,assistant}/` |
| 后端 | 清洗层（含符号修复）、资料归属 scopes、正文搜索、掌握度 overview/weak、AI 笔记、AI 工具层、AI 助手、单词计划、考试模式后端 | 1.23 日志 §3；`router_notes.py`、`router_ai.py`、`router_word_plan.py`、`router_quizzes.py` |
| 数据 | 清洗回填 40 份；reindex 使净化生效；chunk 去重 1453→932；备份 `study-pre-dedupe-152441.db` | `checkpoint:14`；1.23 日志 §4 |
| 治理 | AGENTS §19/§20/§21（团队与上下文 / 后端路由 / 数据迁移硬规则） | `AGENTS.md`；`checkpoint:15` |
| 验收 | 10 次独立验收（Q3/Q5/Q6/Q8/Q9/Q10/Q11 等），4 个真实缺陷已修 | `checkpoint:17-24` |

## 2. 进行中：Beta 1.23（未发版）

来源：`docs/AI-learner-Beta1.23-开发日志.md:1-56`、`docs/checkpoints/2026-11-15-1620-stop.md:1-31`。
十次独立验收已过 9 次；4 个真实缺陷已修（`checkpoint:20-24`）。剩余工作：

| # | 工作项 | 依赖条件 | 验收标准 | 证据 |
|---|---|---|---|---|
| 1 | 考试模式前端接入 | 后端已合入（`router_quizzes.py:142-179`）；`EXAM_MODE_ENABLED` 打开；服务端时钟可用 | 开始考试走 `POST /attempts/start` 取 deadline；202 待判可续答；到点自动交卷；提交后走 reveal 白名单；草稿 CAS 冲突有中文提示 | `checkpoint:28`；规则 `docs/design/quiz-exam-mode-ruling.md` |
| 2 | Q1 单词前端独立验收 | 8000 已重启、最新接口 200（`/api/words/plan`、`/sessions`） | 真实链路：设目标→今日 20 词→闪卡→选择题→组结算→周测；18 项前端断言重跑通过 | `checkpoint:27`；`components/words/WordPlanPanel.tsx` |
| 3 | Q9 前端真实链路复验 | ask 已 200；守卫已按入口+时效收敛 | 首页问答返回答案+引用+建议卡；无 409 死锁；关闭开关后不请求 hints | `checkpoint:29`；`STATUS.md:220-231` |
| 4 | citations `document_id` 前端跳转 | 后端已补（`schemas/assistant.py:36-40`） | 助手/笔记引用点击直达 `/library/document/:id`，不再落到资料库根 | `checkpoint:30`；现状 `frontend/src/utils/assistantView.ts` 的 `citationLink()` 只按 `source` 前缀跳转 |
| 5 | 发版 Beta 1.23 | 前 4 项 + 全量门禁独占窗口 | STATUS/README 更新、版本串统一为 1.23、全量 `quality_gate.py` PASS、打 tag | `checkpoint:31` |

## 3. 待开发

### 3.1 核心闭环缺口（对照 `RELEASE-CRITERIA.md` A1）

| # | 任务 | 依赖 | 验收标准 |
|---|---|---|---|
| 1 | 知识地图多视图（点掌握度→补习/训练，数据实时更新） | 六档 + 热力图已有；`router_mastery.py:12-23` 可复用 | 至少 2 种视图；点击后进入对应练习/讲解；返回后档位变化可见（`RELEASE-CRITERIA.md:14`） |
| 2 | 章节笔记合并为学科大笔记（保留 front matter） | Q11 笔记已定稿流程（`router_notes.py:119-176`） | 合并产物保留每章来源与版本；可导出；不重复计证据（`decisions-2026-11-12.md:65`） |
| 3 | 教学体验四件套：独立练习协议、讲解阅读器、QuestionCard、学科自适应强度、专注模式 | 现有 `LearningQuestionCard.tsx` / `LearningLecture.tsx` 为基础 | 逐项有独立验收清单；不新增侧栏入口（`RELEASE-CRITERIA.md:15`） |
| 4 | 无资料课程 A+C（课纲先行 + AI 草稿审校） | 需产品确认排期；OCR→章节树可复用 | 草稿可看可练但不计正式掌握度，证据标"草稿来源"（`decisions-2026-11-12.md:145-151`） |
| 5 | S3 导入管线收尾（复用 archive 租约、按版本幂等续跑） | 编排层已接（`services/orchestrator.py`） | 断点续跑幂等；打回率/降级率有指标（`STATUS.md:201`） |

### 3.2 数据与治理

| # | 任务 | 依赖 | 验收标准 |
|---|---|---|---|
| 6 | 13 个待校准知识点重算 + 证据覆盖补足 | 只读快照 + 人工核对 | 校准后档位可解释；证据条数从 12 条（1 个知识点）扩到多知识点（`STATUS.md:191`、`:204`） |
| 7 | 资料治理 LLM 归属建议在真实链路启用 | 真实资料 + 预算上限 | 归属建议命中/误报可统计；高风险仍进待确认（`STATUS.md:205`） |
| 8 | 门禁补齐 5 项（隐私、文档漂移、覆盖率、skip 预算、包体积） | 现有 `scripts/quality_gate.py` 框架 | 任一项不达标即 FAIL；文档漂移用 DB 查询比对（`health-check-summary.md:67-74`） |
| 9 | 前端 ESLint 配置 | 选型 + 依赖安装 | `npx eslint src` 进入门禁，不再 SKIP（`QUALITY-EXEMPTIONS.md:7`） |
| 10 | 行数豁免清零（18 条登记，最早 2026-11-26 到期） | 逐文件拆分计划 | 到期前拆到 ≤600 或带证据续期（`QUALITY-EXEMPTIONS.md:26-45`） |

### 3.3 F 系列（已实现部分能力、未开放生产）

| # | 任务 | 依赖 | 验收标准 |
|---|---|---|---|
| 11 | F1 论文四阶段导读转正 | `PAPER_GUIDE_ENABLED` 打开；四阶段内容审核 | 真实论文走完 问题→方法→证据→结论 + 检查点；揭示不算独立掌握（`config.py:48`、`router_papers.py:24`） |
| 12 | F2 可视化生产准入收口 | 真实知识点/讲解块/审核摘要绑定；`teaching_ref` 漂移撤下 | 隔离副本 HTTP + 页面准入通过；无题块/附件互斥问题解决（`docs/checkpoints/2026-11-15-f2-mvp.md`） |
| 13 | F3 探索模式（操作事件） | F2 验证结论 | 事件只作过程证据，不进掌握度；跨时复测仍走独立作答（`decisions-2026-11-12.md:91`） |

### 3.4 工程与交付

| # | 任务 | 依赖 | 验收标准 |
|---|---|---|---|
| 14 | 版本串统一 + 文档回填（README/STATUS/ROADMAP/体检报告） | 1.23 发版 | 版本串、测试基线、真实数据三处一致；`docs/ROADMAP.md` 标注历史 |
| 15 | 桌面应用 P1 可行性（PyInstaller + pywebview） | 重构批次完成 | 无 Python 环境机器可"启动→导入→讲解→退出"（`RELEASE-CRITERIA.md:84`） |

## 4. 暂缓 / 明确不做

| 项 | 原因 | 重启条件 |
|---|---|---|
| 桌面安装包 P2–P4（Inno Setup、首启向导、自动更新） | 排在功能批次之后 | P1 通过 + 功能批次收口（`RELEASE-CRITERIA.md:85-87`） |
| 多用户、登录、公网、云端 | S3 之前不做 | 用户明确要对外开放（`PROJECT-CHARTER.md:88`） |
| 手机真机验证 | 等用户设备就绪 | 设备可用后按 390px 清单复验（`decisions-2026-11-12.md:45`） |
| 复习调度四套算法合并 | 服务四种不同事实，合并风险高于收益 | 不合并，只共用到期计算（`health-check-summary.md:78`） |
| `router_learning` 730 行巨石拆分 | 23 端点改动风险高 | 登记现状，随功能自然拆分（`health-check-summary.md:77`） |
| 全量日志补齐 | 只补关键路径 | 出故障复盘后再扩（`health-check-summary.md:80`） |
| 开机自启、自动备份 | 延后到 EXE 阶段 | 打包 P2 时一并做（`README.md:112`） |
| 自动更新 | 首版手动下载安装包 | 发版稳定后再议（`RELEASE-CRITERIA.md:78`） |
| git 历史是否再清理 | 1.22 已重写一次（29 对象，`.git` 67M→41M） | 无新增大文件即不再动（1.22 日志:69） |

## 5. 下一阶段前五项（来自 2026-11-15 16:20 检查点）

> 这是"下次开工即做"的清单，顺序按检查点原文（`docs/checkpoints/2026-11-15-1620-stop.md:26-31`），依赖与验收为本文件补充。

| 顺序 | 任务 | 为什么先做 | 依赖条件 | 验收标准 | 证据路径 |
|---|---|---|---|---|---|
| 1 | **Q1 单词前端独立验收** | Q1 44 项（回归合计 134 passed）已绿、接口 200，只差真实链路 | 8000 用最新代码启动；CET4 词库在位 | `/api/words/plan` 与 `/sessions` 真实往返：目标→分组→闪卡→选择题→结算→周测全通；18 项前端断言复跑 | `docs/audit/q1-backend-tests.log`、`components/words/WordPlanPanel.tsx` |
| 2 | **考试模式前端接入** | 后端 8 字段迁移/惰性封卷/答案白名单已合入，前端只做了本地计时+锁 | 打开 `EXAM_MODE_ENABLED`；服务端时钟与 deadline 返回；202 待判语义确定 | 开始→倒计时（服务端 deadline）→草稿 CAS 冲突提示→到点自动交卷→提交后揭示；规则符合 `quiz-exam-mode-ruling.md` | `config.py:20`、`components/exam/ExamMode.tsx`、`QuizPage.tsx:52-65` |
| 3 | **Q9 前端真实链路复验** | ask 已 200，守卫已放宽，需确认真实页面不再 409 | 首页 `surface=home` 上下文；提醒开关默认 true | 首页提问得到答案+引用+建议卡；无 409；关闭开关后不发 hints | `router_ai.py:43-61`、`components/assistant/`、`STATUS.md:230` |
| 4 | **citations `document_id` 前端跳转** | 后端已下发权威 `document_id`，前端仍按 `source` 前缀跳 | 助手/笔记引用响应含 `document_id` | 点引用直达 `/library/document/:id`（或笔记详情），落到资料库根即 FAIL | `schemas/assistant.py:36-40`、`utils/assistantView.ts` |
| 5 | **发版 Beta 1.23** | 前四项收口后的唯一出口 | 独占门禁窗口；无并行任务改源码；STATUS/README 先更新 | 全量 `quality_gate.py` PASS（含 pytest 全绿）；版本串统一 1.23；打 tag；发版日志归档 | `checkpoint:31`、`README.md:3`、`main.py:105` |

## 6. 顺序约束与发版门槛

1. **门禁独占**：跑全量门禁时停其他工作，避免"边改边测"（1.22 日志:67；`AGENTS.md` 第十二节）。
2. **数据迁移硬规则**：dry-run → 人工比对 → 语义守恒断言 → apply → 抽查 → 可 reset（1.23 日志:40 的 AGENTS §21）。
3. **每批必验**：全量 pytest + 前端 build + 真实链路，绿了才提交（`PROJECT-CHARTER.md:44`）。
4. **发版条件**：8 组核心条件（A1–A8）+ 真实使用 2 周；用户不催发正式版（`RELEASE-CRITERIA.md:4-5`）。
5. **不把局部 PASS 当发版验收**：`--fast` 跳过 pytest，只能证明静态项；当前 STATUS 多条记录都强调这一点（如 `STATUS.md:18`、`:34`）。
6. **风险顺序**：数据可靠性 > 安全（答案隔离/越权）> 功能；F2 因"组件可直接算出答案"被主动阻断是正确先例（`decisions-2026-11-12.md:99`）。

## 7. 状态口径提醒

- `docs/ROADMAP.md` 停在 Beta 1.11，仅作历史；引用"当前版本"请看本文 §1 与 `PROJECT_CONTEXT.md` §5。
- `health-check-summary.md` 的 R2–R6 条目已过时（代码已拆），但**验收记录缺失**，不能直接标"验收通过"。
- F2 的"7 个 R7 失败"来自 2026-11-15 的完整门禁记录；2026-11-18 定向复跑 `test_r7_plan.py` + `test_r7_plan_execution.py` 为 **36 passed**，该失败记录已过期，但全量门禁尚未重跑（见 `KNOWN_ISSUES.md` KI-19）。
- 下一阶段开工前，先按 `docs/checkpoints/pre-work-checklist.md` 核对环境与并行任务。
