# AI-learner 当前状态看板

## 2026-11-22 S1 智慧库全量交付（S1-A + S1-B）与 Q1–Q2 收口

| 交付 / 检查 | 结果与证据 |
| --- | --- |
| 基线与提交链 | `9ad7044`（Q1–Q2 UI 优化与 S1 规格书归档）→ `82e30c8`（S1-A 全栈交付与 Codex 审查清零）→ `02d4f44`（S1-B 记忆链/5 态诊断/教法排序/可撤销聚类收口） |
| 规格与恢复入口 | `docs/design/s1-wisdom-hub-algorithm.md`、`docs/V1-FOLLOWUP-PLAN.md`、`docs/checkpoints/2026-11-22-s1-wisdom-hub-complete.md` |
| 后端数据与服务 | S1-A + S1-B 全部增量表（`document_profiles` / `wisdom_nodes` / `wisdom_subskills` / `wisdom_observations` / `wisdom_micro_checks` / `wisdom_policy_logs` / `wisdom_jobs` / `wisdom_links` / `wisdom_diagnoses` / `wisdom_subskill_merges` + `LearnerMemory` 5 列部分唯一索引）与幂等迁移；新增 `router_wisdom.py` 与 **13 个新服务模块**（`wisdom_scoring` / `wisdom_subskills_logic` / `wisdom_grader` / `wisdom_policy` / `wisdom_graph_algo` / `document_profiles` / `wisdom_spine` / `wisdom_observations` / `wisdom_micro_checks` / `wisdom_router` / `wisdom_links` / `wisdom_diagnosis` / `wisdom_clustering`）；架构映射 **164/164（0 errors）** |
| 前端一体化交付 | Antigravity 极简双栏「智慧库」（线性主干 + 1-hop 关联记忆链跳转 + 完整保留四层全部记忆）；首页 `MicroCheckCard` 与 5 步诊断轨（支持刷新断点恢复 `active_check`）；资料用途备注（首页输入弹层 `ScopeDocumentPicker` + 资料库预览抽屉 `DocumentProfileEditor` 含 `expected_revision` 409 刷新） |
| 审查与实测结果 | **前端构建**：`npm.cmd run build` exit 0（`2292 modules`）；**快速门禁**：`quality_gate.py --fast` **OVERALL PASS**（Ruff / ESLint `0 errors` / TS / `760` 文件 `0 violations` / `164/164`，`pytest` 按 `--fast` 跳过）；**专项与回归测试（11 组）**：**`244 passed`**；**对抗审查**：Codex (`gpt-6.2-sol`) 完成 S1-A 只读审查（6 P0 + 9 P1 全部清零），S1-B 中途 Codex 触达 5h 额度上限后由 Leader（Neon High）逐行审计并修复 5 项真实缺陷 |
| 桌面端双版同步 | `scripts/build_desktop.py` 重建并同步至 `dist/AI-learner-正式版`（严格纯净 3 项：`_internal` / `AI-learner.exe` / `portable.flag`）与 `dist/AI-learner-本地测试版`（完整保留 `data/` / `logs/` / `.env`，`--smoke-test` 退出码 **`0`**） |
| 待办 / 未运行项 | 本地测试版真机实测（真实资料与模型效果）、不带 `--fast` 的完整全仓门禁及阶段二历史 R7 用例清理 |

## 2026-11-15 Q1 单词目标与两阶段会话（后端已实现，待 Lead 独立审查 / PO 验收）

| 交付 / 检查 | 结果与证据 |
| --- | --- |
| 设计与模型 | `docs/design/q1-word-plan-design.md` **100 行**；复域新增 WordGoal、WordTaskCompletion、WordStageQuiz、WordPlanDay、WordLearningSession。沿用 create_all 幂等建表，旧 user_words 记录/语义不变；旧库重复建表保真测试 PASS。 |
| API | 新 router_word_plan 注册在动态 words 路由前；goals、plan、sessions 开始/恢复/self-check/answer/finish、stages/{id}/quiz。单独模型文件与模型门面接线，不改共享 db.py；其他并行任务已有 db.py 改动原样保留。 |
| 派生与自评 | 100/周→工作日20/天→10词×2组，周末不排；非整组保留尾组。CET4/CET6，本地未掌握词，到期复习优先，日分组快照稳定。认识抽最多2词，其余全测；自评及未测词零证据、零SRS变化。 |
| 证据与复习 | 只有服务端选择题作答写 KnowledgeEvidence（source=lesson、detail.kind=word、独立/未提示），同时写 WordReview SRS，错词立即到期；SQLite BEGIN IMMEDIATE + 唯一约束保证开始/作答/结算幂等。同题改选409，重复结算不累加，失败整笔回滚。 |
| 周测 | GET plan 按周一分周；工程默认阈值 min(10,周目标)，随机抽本周完成词最多10个去重词。独立单词会话、不进入通用 Quiz 作答锁；可作答/写证据/进复习，结算不增加每日进度；跨周重置。 |
| 最终测试 | **134 passed / exit 0 / 23.08s**：Q1 **44项** + 旧单词/例句、B1/知识证据、模型包 **90项**；含真实 CET4 词库离线完整会话、用户隔离、422/409、并发首次 finish、原子回滚。命令使用 `-n 2`；日志 `docs/audit/q1-backend-tests.log`、JUnit `docs/audit/q1-backend-tests.xml`。 |
| 架构 / fast | **133/133、0 errors**；最终 `quality_gate.py --fast` **OVERALL PASS / exit 0**（Ruff、tsc、行数、架构 PASS；无 ESLint 配置按既有规则 SKIP）。`word_plan.py` 159行、`word_sessions.py` 163行，均 <600；日志 `docs/audit/q1-quality-fast.log`。 |
| 失败与修正 | 首轮扩展回归128过/1失败：模型冷导入测试旧表清单未含当前 Q1/Q9/Q11 新表，已更新精确集合断言；边界回归132过/1失败：小目标测试误把复习次数当去重词数，改为核对本周实际词集合。最终134项全绿；失败日志保留 q1-backend-tests-initial.log / q1-backend-tests-threshold.log。 |

- 前端接入：plan 组索引从0起；flashcard 提交完整 ratings，choice 显示 stem 与 options；作答使用服务端判分，finish 后刷新 plan。周测返回的 quiz_id 是单词会话 ID，使用单词 answer/finish，不能交给通用 `/quizzes/{id}/submit`。
- 风险 / 待验收：N 未在原规格定值，本批默认10（小目标取周目标）；已生成日快照保持词序，外部 SRS 后续变化不会重排旧分组。当前验证 SQLite，未验证 PostgreSQL；前端接线、Lead 独立审查、PO 产品验收及全量独占门禁待组织。
- 范围与资源：只改 backend/、后端测试、docs/；无 frontend 改动、无 git commit、无8000重启、无生产库写入或真实模型调用。初始已有外部4-worker测试/重索引与85%负载，本批重任务排队；执行测试前确认无其他测试进程，fast前CPU约9.6%。按本次交付要求只跑定向测试与fast，未将其表述为全量门禁或发布验收通过。

## 2026-11-15 Q11 个性化章节笔记（后端已实现，待 Lead 独立审查 / PO 验收）

| 交付 / 检查 | 结果与证据 |
| --- | --- |
| 模型与接口 | 新增知域 AiNote，保留 KnowledgeNote；generate/list/detail/PATCH/confirm/DELETE 已接入 `/api/notes`，含分层筛选、version 乐观锁、跨用户隔离。设计：`docs/design/q11-notes-design.md`（91 行）。 |
| 预算与降级 | 先持久化非空骨架抢占同范围 draft，再持久计数后调用 chat_once；最多 2 次，坏结构/坏引用重试一次，失败/超时/崩溃降级；同范围复用，不重复收费。notes_agent.py 220 行，notes_context.py 170 行，均 <600。 |
| 结构与安全 | 存储严格遵循 DESIGN-SYSTEM §5，默认响应剥离例题/自测答案；公开活跃资料精确引用，空资料 422，无全库回退。活动教学 / 未提交测验锁定范围；不读判分答案、不注入原始提问内容。 |
| 证据与复习 | 不写 KnowledgeEvidence、不改变六档或学习计分事件；ReviewItem.note_id 仅显式关联同用户、同点定稿材料。复习材料走 GET `/api/notes/review/{item_id}`，旧复习响应字段保持冻结。 |
| 定向测试 | 7 文件 **146 passed / exit 0**（36.42s，2 workers）；含 Q11 **54 项**、旧档案及 review/review_v2/r7_compat/today/due_service 回归。最终最小投影调整后 Q11 重跑 **54 passed**（15.72s）。日志 `docs/audit/q11-pytest-final.log`、`q11-pytest-latest.log`。 |
| 架构与 fast 门禁 | `check_architecture.py` **127/127、0 errors**；最终 `quality_gate.py --fast` **OVERALL PASS / exit 0**，Ruff/tsc/行数/架构 PASS，ESLint 无配置 SKIP、pytest 按 fast SKIP。日志 `docs/audit/q11-quality-fast-latest.log`。 |
| 失败修正记录 | 扩展回归初次 142 passed / 4 failed：旧复习字段冻结冲突 3 项、SQLite 测试夹具删外键列失败 1 项；已改笔记专用读取接口及旧库夹具，最终回归全绿。保留 `docs/audit/q11-pytest.log`。架构初次新增两行编码失真已修正，最终 0 errors。 |
| 范围与资源 | 本任务只改 backend/、后端测试、docs/；无 git commit、无 frontend 修改、无 8000 重启、无生产库/真实模型请求。按用户限制未跑全量门禁；所有 pytest `-n 2`，开跑前 CPU 0–20%，重任务串行。外部并行工作原样保留。 |

- 前端接入：新 `/notes` 列表分层展示；按安全公开结构渲染/编辑，提交 version，409 刷新合并；degraded 显示骨架待补，确认由学生明确点击。未实现答案揭示/导出/独立笔记 SRS。
- 风险 / 待验收：资料过滤及作答守卫保守，资料不足或整科活动教学会话会拒绝；内容语义仍需学生审核。真实供应商、前端接线及生产迁移未实测；Lead 独立审查、全量独占门禁及 PO 最终验收仍待组织，不将本次 fast PASS 表述为发版验收通过。

## 2026-11-15 应用内 AI 智能化技术裁决（文档交付，未实施）

- 交付：`docs/design/ai-intelligence-ruling.md`，518 行；替换 Lead 起草稿，覆盖五入口字段契约、5 个只读工具 schema / 权限、主动规则、预算、教学 / 证据整合、五项度量、分阶段文件清单与风险。
- 核心裁决：沿用 L1 / 单一助手；服务端固定只读配方；第一批为 search_knowledge_points、search_chunks、get_mastery、get_mistakes、get_review_due。写动作只发起既有确认流程；主动提醒服务端原子计数，每日 ≤3、间隔 ≥2 小时，提醒不调用 LLM。
- P0 风险：当前 chat_context 注入正确答案、快捷会话历史混用、空资料范围可退全库；求助事实须跨入口绑定题实例，服务端考试锁与答案隔离完成前不能开放受保护问答。实际供应商请求须共享预算，不能按上层函数调用数计费。
- 本次文档检查 PASS：350–550 行约束、5 工具 schema、8 项主题覆盖、代码围栏配对、文件路径存在性 / 拟建清单、定向 `git diff --check`。这是文档自检，不替代 Lead 独立审查与 PO 验收。
- 实际执行 `.venv/Scripts/python.exe scripts/quality_gate.py --fast`：**FAIL / exit 1**。Ruff / tsc / 行数 PASS；架构 **118/119、1 error**：`Unmapped module: backend/app/services/text_clean.py`；ESLint 无配置 SKIP，pytest 按 --fast SKIP。未修该外部并行新增模块，未将失败写成通过。
- 完整门禁 / build / 真实链路未运行：本轮有活动 Codex exec 且其他执行者持续改源码，不满足独占与冻结条件；后续由 Lead 排独占窗口验收。当前工作区还有外部前后端 / 测试 / 清洗脚本改动，均保留；本任务只写裁决和本状态条目，无代码修改 / 提交 / 重启 / 生产库操作。

## 2026-11-15 F2-A V2：隔离决策已收到，运行契约仍阻断

- 用户已明确三题放独立 quiz、附件仅挂无 checkpoint 讲解块；不再把产品决定列为待答。
- 隔离库真实 teach HTTP 复现：空 checkpoint 会补成 2 个并写回，附件因审核摘要变化消失；有 checkpoint 的审核块仍可返回附件；完全无题块既无元数据载体也不命中缓存。三项是阻断诊断，不是需求验收通过。
- 按用户第 6 条停止生产写入：知识点/block/quiz/三题 ID 均未创建，正式 `bindings=[]`，未实测本轮撤销/恢复。生产只读 `mode=ro + query_only` 重查无相关点/块/quiz，`total_changes=0`；健康接口仍 `ok / Beta 1.22`。
- 本轮无业务源码/结构/审核资产变更、无 commit、无 8000 重启；未启动重任务或完整门禁，验收测试 0。无题讲解/缓存契约与附件互斥须先修复并通过测试，再由部署方提供正常重新加载服务的窗口，不能仅写空数组后声称生产上线。
- 证据与恢复入口：`docs/tasks/f2-a-content.md` 最新 V2 节、`tests/artifacts/f2-a/no_checkpoint_probe.py`、`no-checkpoint-probe.json`、`production-readonly-v2.json`。此前 F1 改动原样保留。

## 2026-11-15 F2-A 生产上线侦察（未上线，等待题组隔离决定）

- 本轮已读取裁决、已审样例及实际知识/讲解服务，生产库 `mode=ro + query_only` 确认高等数学存在课程与两个章节，无二项式相关知识点，查询 `total_changes=0`。未创建知识点、题组、课时或正式绑定；审核资产仍 `bindings=[]`。
- **准入阻断**：样例计算题 `(2x+3y)^4` 能被合法组件参数 `n=4,a=2,b=3` 直接辅助求解，与裁决 §10.1 冲突；概念题也可直接读取。已请求产品决定原三题是否改为独立测验、讲解检查点如何另审且不突破三题上限；未把样例通过解释为放宽安全规则。
- 内容审阅稿：`docs/tasks/f2-a-content.md`，已补三题答案/锚点、知识点拟建字段、既有课程/章节 ID、增量导入方案、撤销步骤与后续实验指标。答案/锚点本轮新补，尚未获得内容审核确认；生产知识点 ID、block_id、三题 ID 均未生成，页面/撤销真实链未验。
- 本轮定向测试因检测到外部全量 pytest 被主动中断，不计通过；其后两次启动前检查均发现外部 F1 测试，未启动。日志 `tests/artifacts/f2-a/targeted.log` 仅为中断片段。完整质量门禁未运行，不能宣称 PASS；继续执行需取得独占重任务窗口。
- 无业务源码/架构/数据库变更，无 commit，无 8000 重启；保留外部 F1 测试和审计改动。恢复入口：`docs/checkpoints/2026-11-15-f2-a-production-blocked.md`。本条不替代下文历史 MVP 测试记录，也不宣称已完成本次生产任务。

## 2026-11-15 F2 交互式知识可视化 MVP（已实现、未提交；生产准入未开放）

**交付状态复核**：本轮读完裁决、产品确认与实际接线；核对最近 Unicode 验收冻结清单的 **556 个源码/配置文件，变化 0**。沿用该清单对应的 F2 95 项、定向 289 passed、浏览器 100 checks、tsc/build PASS 与完整门禁 **2692 passed / 7 failed（FAIL）**，没有重复测试/构建，也不将旧日志表述为本轮执行。现有桌面/390 截图已查看；impeccable 机械检测返回 `[]`。对当前配置数据库以 SQLite `mode=ro` + `query_only` 重查二项/杨辉/组合数/binomial/pascal，知识点与讲义块仍无命中，`total_changes=0`；知识字段省略、生产 `bindings=[]`。证据：`tests/artifacts/f2/handoff-verification.json`。本轮未改业务源码、未提交、未重启 8000；真实审核组合、真机及产品验收仍待补，全仓门禁失败仍阻断发布。

**最新 Unicode 契约收口**：修复前端 fallback/知识点 ID 计长与服务端不一致；共享夹具新增 5 项，F2 累计 **95 项**（后端94 + Node1），Node **4210断言**。指定及缓存回归 **289 passed**（4 workers）；本轮 tsc/build PASS、浏览器 **100 checks**（五皮肤1440/390，已查看截图）。完整门禁独占2 workers：**FAIL / exit 1，2692 passed / 7 failed，pytest289.63秒**，同七个R7失败名称，无F2失败；Ruff/tsc/行数/架构PASS，ESLint缺配置SKIP；源码变化0，CPU采样5%–11%。日志 `tests/artifacts/f2/unicode-*.log`。真实库只读重查知识点/讲义块仍无命中，total_changes=0，知识字段省略、`bindings=[]`。十条自查1–9自动PASS（逐项手动推进，390px为headless）；10完整门禁FAIL。未提交、未重启8000、未写生产库；生产审核组合/真机/产品验收仍未完成。完整文件清单、逐项表及限制见 `docs/tasks/f2-mvp-delivery.md` 最新节。以下为历史记录。

**最新交付复核**：公开题目选项改为字段白名单，剔除选项内私有判分字段与嵌套对象，保留旧文本选项及公开别名；新增 5 项 HTTP 隔离反例，F2 累计 **90 项**（后端 89 + Node 1）。指定及缓存回归 **284 passed**（4 workers，17.63 秒）；本轮 TypeScript/build PASS（实际退出码 0）、浏览器 **100 checks**（五皮肤、1440/390，已复看截图）。完整门禁独占 2 workers：**FAIL / exit 1，2687 passed / 7 failed，pytest 288.70 秒**，同组七个 R7 用例，无 F2 失败；其他静态门禁 PASS、ESLint 缺配置 SKIP。冻结检查确认门禁期间源码变化 0；日志 `tests/artifacts/f2/current-*.log`。真实库只读重查仍无二项式相关知识点/讲义块，知识字段省略、生产 `bindings=[]`；未提交、未重启8000、未写生产库。十条功能自查 1–9 自动通过、10 指定回归通过/全仓失败；真机与真实审核组合未验。完整文件清单及逐项结果见 `docs/tasks/f2-mvp-delivery.md` 最新节，以下保留历史记录。

**最终复核**：修复同讲法旧缓存并发修复时后写题组覆盖先返回题目 ID 的问题；题组/检查点/附件整体沿用先写快照，独立只读复核无新增阻断。F2 累计 **85 项**（后端 84 + Node 1）；F2 与指定/缓存回归 **279 passed**（4 workers）。本次 tsc/build PASS、浏览器 **100 checks**（五皮肤、1440/390，已复看截图）。独占完整门禁 2 workers：**FAIL / exit 1，2682 passed / 7 failed，289.35 秒**，同下述七个 R7 用例；Ruff、tsc、行数、架构 PASS，ESLint 缺配置 SKIP。日志 `tests/artifacts/f2/final-*.log`。真实库只读重查仍无相关知识点/讲义块，知识字段省略、`bindings=[]`；不开放生产附件。功能十条 1–9 自动 PASS，10 全仓 FAIL；手机真机/真实审核组合仍未验。teaching.py 1035/1080，未提高豁免、未提交/重启8000/写生产库；以下为历史记录，最新详见 `docs/tasks/f2-mvp-delivery.md`。

**本次复核更新**：审核资产损坏/非法 bindings、摘要异常与附件位置越界隔离已补强，F2 累计 **83 项**；F2 + 指定回归 **214 passed**（4 workers），本轮 build/TypeScript PASS、浏览器 100 checks。完整门禁独占 2 workers：**FAIL，2680 passed / 7 failed，290.19 秒**，仍为下述七个 R7 项；其余门禁 PASS（ESLint 未配置 SKIP）。日志 `tests/artifacts/f2/recheck-*.log`。真实库只读重查无二项式相关知识点/讲义块，知识字段省略、生产审核 bindings 保持空。未提交或重启 8000；详见 `docs/tasks/f2-mvp-delivery.md` 的本次复核节。查询脚本首轮异常意外打印含密钥配置，已改正调用；相关 API 密钥需要轮换。下表为首轮实施记录。

| 任务 | 状态 | 证据 |
| --- | --- | --- |
| 后端 | 严格 v1 Schema、逐项审核过滤、公开 teaching_ref、完整缓存快照接线完成 | `schemas/visualization.py`、`services/teaching_visualization.py`、`services/teaching.py`、私有审核资产 `assets/teaching/binomial_v1.json` |
| 前端 | binomial 静态 Registry/守卫/Host、Pascal 纯模型、逐项手动播放、预测下一项、讲解附件插槽完成 | `components/visualization/`；原讲解与检查点后、阅读标记后折叠；局部操作零写请求 |
| F2 与指定回归 | 新增 70 项；定向 349 passed | `tests/artifacts/f2/targeted-pytest.log`；包括 teaching_v2/courses/style/checkpoint_cache/knowledge_evidence/session_machine |
| 前端与浏览器 | Node 4190 断言；浏览器 100 checks；tsc/build 子进程 exit 0 | 五皮肤实际主题，1440/390 无页面/Host 横向溢出；`tests/artifacts/f2/result.json`、截图与 build.log；手机真机未验 |
| 架构与行数 | PASS，118/118 模块，0 errors；无提高豁免 | teaching.py 1030/1080；schema 588；新服务归教域 |
| 完整门禁 | **FAIL / exit 1：2667 passed、7 failed** | `QG_PYTEST_WORKERS=2`；Ruff/tsc/行数/架构 PASS，ESLint 未配置 SKIP；`tests/artifacts/f2/quality-gate.log` |
| 失败归因核对 | 同 7 项 R7 ACTION_MISMATCH 在撤回 F2 后端接线的隔离副本仍重现 | `tests/artifacts/f2/r7-baseline.log`：7 failed/3 passed；提示回执不属于当前学习日。固定 11/14 时钟与 ORM 默认日期未统一为疑似原因，未改 R7 |

- **发布阻断/待补**：真实库 name/summary/detail 未查到“二项/杨辉/组合数/binomial/Pascal”相关知识点，也无对应审核讲义题组快照；样例知识字段留空、私有 `bindings=[]`，生产不发布关联或附件。遇未匹配缓存附件返回固定 notice。不得把离线夹具当作生产验收。
- **十条自查**：用户功能 1–9 的自动验证 PASS（逐项采用裁决要求的手动推进，无 timer/rAF）；第 10 条全仓回归未通过。裁决 §13 的真实样例链路、人工参数域/题组审核、真机和产品验收仍未完成。
- **边界**：未提交/未重启 8000/未写生产库；保留既有 F1 工作区改动。门禁源码冻结，重任务串行、2 worker；CPU 观测约 7%–20%。具体文件清单、失败项、偏差和恢复步骤见 `docs/tasks/f2-mvp-delivery.md` 与 `docs/checkpoints/2026-11-15-f2-mvp.md`。

## 2026-11-14 R7 M4 兼容投影（已实现，未提交，待 Lead 全量门禁）

| 交付 / 验收 | 结果 / 证据 |
| --- | --- |
| 四旧 GET 投影 | 新增 shared `backend/app/services/entry_compat.py`；today → normal 待做 review/word/独立弱点 practice；cram/today → cram 按知识点组/词聚合；review/items 的 due=true → due_service SRS + 原配额选择器 + 原 ReviewOut；retention/due → 同源事实 + 旧四字段 |
| 旧合同与写入边界 | due=false 目录、limit ≤500、quota/ignore_quota、item_id/subject_id 与深链保留；review attempt/check/defer 和 retention summary/check/from-wrong/answer 保留。旧 today 回顾标记 POST 保留原写法，不双写计划完成账；计划源 ID 解析修复含冒号 ID 被截断的问题 |
| 弃用与调用统计 | 四 GET 及旧 today 回顾 POST 的 OpenAPI deprecated=True +「已弃用，推荐 /api/learning/plan」说明 + successor-version Link；无 Sunset。投影响应 X-R7-View=compat-projection；r7_legacy_entry 日志按路径/投影模式/due 统计，不写审计表 |
| 指定回归 | `.venv/Scripts/python.exe -m pytest tests/test_r7_compat.py tests/test_today.py tests/test_review.py tests/test_retention_loop.py -q -n 4 --tb=short` → **39 passed**，9.18 秒，exit 0；含新兼容测试 23 项 |
| 补充回归 | `.venv/Scripts/python.exe -m pytest tests/test_due_service.py tests/test_review_v2.py tests/test_r7_plan.py -q -n 4 --tb=short` → **61 passed**，11.78 秒，exit 0；验证共用配额选择器与源 ID 修复 |
| 只读 | tmp DB 全部元数据表前后完整行快照一致（覆盖行数与字段值）；重复四入口及 due=false 无 INSERT/UPDATE/DELETE/REPLACE/DDL。测试隔离库写夹具/执行事实；本批不连接或写生产库 |
| 架构 | `.venv/Scripts/python.exe scripts/check_architecture.py` → **0 errors**；116/116 模块，80 service 文件，entry_compat 已登记 shared |
| fast 门禁 | `.venv/Scripts/python.exe scripts/quality_gate.py --fast` → **OVERALL PASS / exit 0**；Ruff、tsc、行数（533 文件、0 violations）、架构 PASS；ESLint 因现有无配置 SKIP，pytest 按 --fast SKIP；未跑全量门禁 |
| 范围 / 资源 | 仅 backend/、tests/、ARCHITECTURE.md、STATUS.md；未提交，未改 frontend，未重启 8000。测试最多 4 workers，重任务串行；开测及门禁前 CPU 采样均低于 85%（fast 前 20%） |

- 开关与回滚：`R7_COMPAT_PROJECTION=false` 默认关闭，关闭即回到原列表实现；它与 `R7_PLAN_ENABLED` 独立，开启投影直接读取 R7 策略。无迁移、不删学习事实或完成账。
- 风险 / 待验收：today/cram 为预算内兼容子集，不能据其条目数表示完整计划/原始到期数；新版前端迁移与生产切流由 Lead 协调，本批不修改运行环境开关。全量门禁留给 Lead 独占验收；两组回归各有 5 条现有 Starlette 弃用警告。
- 修复记录：首轮新增测试有 5 个失败项；4 个为新夹具缺 user_settings.user_id / documents.source_type 或违反缺块外键，1 个发现计划层冒号 ID 截断；已修复，失败项单跑 **5 passed**，随后指定回归与补充回归全部通过。未以首轮失败或旧基线冒称本批 PASS。

## 2026-11-14 R7 复习 / 今日任务入口收敛（设计阶段记录）

- 设计交付：`docs/design/r7-entry-convergence.md`；统一到期事实由 due_service 提供，learning/plan 作为唯一今日编排入口，含冲刺模式；前端先收敛，旧端点兼容保留并分阶段 deprecated。
- 已只读核对源码及 `file:data/study.db?mode=ro`：4 条 SRS 现均映射知识点；45 条 check 中 43 条是课堂检查、2 条是延迟复测排期，不能混算；`/today` 实际沿用 SRS 默认配额。
- 本批仅写设计文档和本条状态，无业务代码 / 数据写入、无提交、无服务重启；四步迁移、接口契约、验收矩阵、回滚和 9–12.5 人日估算见设计。
- 文档验收：408 行，字段 / 页面 / 四步迁移 / 风险覆盖检查通过，代码围栏及空白检查通过，`git diff --check` 通过；只读连接 `total_changes=0`。本轮有活动 `codex exec`，不满足全量门禁独占前置条件，未运行全量门禁、构建或截图，不沿用此前 PASS 冒充本批结果。后续由 Lead 在独占窗口验收。

## 2026-11-13 R1 掌握度统一（未提交，待最终验收）

- 六档 `understanding_status` 是知识点掌握度的唯一权威；前三档（没接触过／见过／能跟做）统一视为薄弱。新入口为知域 `services/mastery_policy.py`，统一用户隔离、学科过滤、数量截断与排序。
- 今日任务、学习报告、画像、日／周学情、每日计划、学习推荐、自适应、冲刺与热力图统一使用六档策略；旧百分比／五档列保留并标 deprecated，仅兼容展示或缓存，不能参与判断。百分比由六档派生，证据数不自行晋档。
- R1 仅修改 backend/、tests/、docs/；不提交、不改前端、不重启 8000。外部并行任务的前端与产品截图改动不属于 R1，保留原样。
- 验收：待实现交付后独占运行全量 `python scripts/quality_gate.py`；下方 2454 passed / PASS 139 秒仍是此前 Beta 1.22 基线，不是本批结果。
- 判据及展示边界见 `docs/audit/health-check-summary.md` 的 R1 说明。

## 2026-11-13 S3 出题编排受控接入（已随 Beta 1.22 发布）

- `ORCHESTRATOR_ENABLED` 默认 false；开启后 quiz 普通题与变式题共用有界生成/审核/修订流程（生成 → 审核 ≤2 轮 → 降级）。设计与回滚见 `docs/design/orchestrator-wiring.md`。
- 新增 15 项接线测试、恢复 2 项曾跳过的集成测试；定向回归 **68 passed**，退出码 0。
- 本批最终结果已并入「三、测试与门禁基线」：全量 **2454 passed**，门禁 **PASS 139 秒**。

> 更新规则：**每批完成 / 每次暂停 / 每次发版**必须更新本文件。压缩上下文后先读 `PROJECT-CHARTER.md` 再读这里。
> 最后更新：2026-11-19（Beta 1.23 发版收口完成；全量门禁 3004 passed）

## 一、版本与提交

| 项 | 值 |
|---|---|
| 线上版本 | **Beta 1.23**（2026-11-19） |
| 主题 | AI 消化、8 页界面收敛、资料治理、AI 笔记/工具/助手、单词两阶段计划、考试模式前端接入、引用直达 |
| 开发日志 | `docs/AI-learner-Beta1.23-开发日志.md`（历史版本同目录） |

## 二、近期完成内容（已验证）

### S2 分类树（后端 + 迁移 + 前端）
- 邻接表 `categories`（任意层级）+ `subjects.category_id`；课程挂学科、资料/知识点/章节随学科继承
- 后端：CRUD、移动（防环/深度 12 上限）、同级重名、删除保护、跨用户隔离；`preview/apply/rollback` 迁移
- **真实迁移已应用**：14 节点（数学/计算机/英语/软件工程 + 10 学科节点）、7 学科全挂载；数据零丢失（49 资料 / 813 片段 / **294 知识点** / 15 章节 / 8 课程）
- 前端：资料库左侧分类树（240px 可折叠/<1280 抽屉/移动端底部抽屉）、点击筛选、节点「⋯」新建/重命名/移动/删除、未分类学科归类
- 验收：**73 项真实联调断言**通过；五皮肤 1440/390 无溢出；console 0 错误
- 迁移快照：`data/backups/backup-20261112-201429.zip`；migration_id `e5216ee3`

### 资料治理（导入后自动整理）
- 自动触发：文档 ready → curation job（后台队列 + 启动恢复 + 租约）
- 规则识别：标题规范化、OCR 明确错字（TOP→TCP 类）、重复检测、放错分类
- 风险分级：低风险自动应用；高风险进待确认（跨单元合并/公式数字结论改动/删除/拆分）
- 安全：原文与来源保留、软删除 + `document_versions` 快照、可回滚、重复仅关联不合并
- 接口：jobs/items 查询、accept/reject、scan、rollback
- 验收：该批全量 **2379 passed**；E2E（副本 + 临时端口 8011）：导入自动 job 200ms、items 2 auto + 1 pending、accept 生效、回滚 24.9ms 恢复标题/正文/学科/FTS/chunk 引用、二次回滚幂等（32/32 断言）

### 此前基线（1.20.1）
- 教学会话 P0 修复（model 0/3→3/3）、B1 六档掌握度、B2 错题三态+理由链、S0 代码治理基线

## 三、测试与门禁基线

| 项 | 结果 |
|---|---|
| 全量 pytest（并行） | **3004 passed**，0 失败（Beta 1.23 门禁记录） |
| quality_gate（独占，4 workers） | **PASS**（ruff / tsc / 行数 / 架构；ESLint 未配置 → SKIP） |
| 架构检查 | **0 errors**（`scripts/check_architecture.py`，137/137 模块） |
| 前端 tsc/build | 通过 |
| 分类树迁移 | 迁移时 14 节点、7 学科、数据零丢失；当前 12 节点（取消「软件工程」中间层） |
| 分类树前端 | 73 项联调断言 |
| 资料治理 E2E | 32/32 断言，回滚幂等 |

## 四、真实数据

| 项 | 数量 |
|---|---|
| 学科 | 7（均有分类归属，0 悬空） |
| 分类节点 | 12（3 个一级 + 9 个子节点） |
| 课程 | 8 |
| 资料 | 39 份 / 907 片段 |
| 知识点 | 295（六档；12 条证据集中于 1 个知识点；13 点待校准） |
| 章节 | 15 |
| 讲义块 | 29 |
| 复习错题 | 4 条，均已到期（4/4 已映射知识点） |
| 材料库 | 141 个学习文件 / 约 1.2GB（排除 .zip；gitignore） |

> 查询时间：2026-11-13 20:02（只读 `file:data/study.db?mode=ro`；材料库为 `data/材料库` 下文件计数，排除 `.zip`）。
> 本次校正：分类节点 14→12、资料 49/813→39/907、知识点 294→295、复习错题 5→4、材料库 126→141。

## 五、已知问题

1. **ESLint 未配置**：前端 lint 仅靠 tsc
2. **行长技术债**：`daily_plan` 750 / `mistake_states` 848 等超 600 行文件（完整清单与复核期限见 `docs/QUALITY-EXEMPTIONS.md`）
3. 掌握度证据仍少：12 条证据仅覆盖 1 个知识点，13 个知识点待校准
4. 资料治理：LLM 归属建议在 E2E 中被关闭（单测 stub 覆盖）
5. 知识点粒度不齐；旧五级/百分比链路仍存在（标 deprecated）
6. 手机真机未验证
7. 服务手动启动；无开机自启/备份自动化（延后到 Exe 阶段）

## 六、下一步

| # | 任务 | 说明 |
|---|---|---|
| 1 | S3 导入管线 + 编排 | 编排层已接入（默认关闭）；导入管线复用 archive 租约、按文档版本幂等续跑；补齐打回率指标 |
| 2 | S4 剩余 IA/视觉 | 右侧上下文面板、章末习题、知识地图多视图、生成笔记（页头与 Tab 已收敛） |
| 3 | 教学体验补充 | 独立练习协议、讲解阅读器、QuestionCard、学科自适应强度、专注模式 |
| 4 | 数据修复 | 13 点待校准重算；补足知识点证据覆盖 |
| 5 | 资料治理 | LLM 归属建议在真实链路启用并验收 |

## 七、环境事实（恢复时用）

- 项目：`D:\Projects\study-agent`（Python 3.12 `.venv`，前端 Vite+React）
- 启动：`.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000`
- DB：`data/study.db`；备份：`scripts/backup_restore.py backup`
- 门禁：`.venv\Scripts\python.exe scripts/quality_gate.py [--fast]`
- 开工检查：`docs/checkpoints/pre-work-checklist.md`
- 规格：`docs/design/ia-and-automation-spec.md`；决策：`docs/design/decisions-2026-11-12.md`；治理管线：`docs/design/curation-pipeline.md`
- 插件协商结论：`docs/audit/plugin-adoption-plan.md`
- Codex：`C:\Users\aa159\AppData\Local\OpenAI\Codex\bin\<hash>\codex.exe`；额度恢复时间见日志；协商桥接超时 600s
- Shell 需 `C:\Program Files\Git\bin` 在用户 PATH（已配置）


## 2026-11-15 Q9 全局学习助手：后端交付，待 Lead 独立审查 / PO 验收

- 接口：POST /api/ai/assistant/ask、GET /api/ai/assistant/hints、GET/PUT /api/ai/assistant/settings；未接前端、未部署。设计：docs/design/q9-assistant-design.md（113行）。
- shared 新增 assistant_context（302行）/ assistant_ask / assistant_hints、schemas/assistant；既有 router_ai 接线；domain_shared 新增 AiHintLedger 与 UserSettings.ai_proactive_hints 默认 true，db.init_db 幂等升级旧库。设置升级向后兼容原复习配额。
- 五入口白名单剥离答案/kp_analysis/expect/rubric/内部笔记；公开笔记剥离例题/自测答案；资料只取显式范围。上下文含元信息≤8192 UTF-8字节，按优先级原子保留事实与去重来源。
- 固定只读配方；ToolBudget 跨生成及发布复核共享（≤8次、单回合≤5）；chat_once 无隐藏重试，实际LLM请求≤2。引用与动作目标白名单校验，发布前复核事实与版本。不写 KnowledgeEvidence、不改变六档、旧 quickAsk 不改。
- hints：近24h同点最近两条有效去重证据均错、全量到期≥10、解析失败或 unknown_glyphs整数>20。北京时间日账，复合主键+条件UPDATE+CHECK保证并发≤3次/日；开关关闭不签发。只在首页GET评估，无后台LLM/推送。
- 验证：扩展关联回归254 passed（含Q9专项46）；引用/统计类型等收紧后专项46 passed；最后发布事实一致性收紧后ask 16 passed。XML：q9-assistant-tests.xml、q9-assistant-final-tests.xml、q9-assistant-ask-final-tests.xml（均在本目录）。首次41项有1个测试长度常量错误，已改为按实际字符串长度断言，后续全绿。
- check_architecture.py：130/130、0 errors。quality_gate.py --fast：OVERALL PASS / exit0；Ruff/tsc/行数/架构PASS；ESLint未配置SKIP，pytest按fast SKIP。日志：q9-assistant-fast-gate.log。未运行完整门禁，外部任务持续改动/回填，不满足独占冻结条件；不声称全量或产品验收。
- CPU：扩展回归-n2期间观测到一次总CPU89%，发现外部回填；该轮随后完成，后续改用-n1；fast前采样25%。未终止外部任务或服务，未重启8000，未git commit，未修改前端。外部清洗/脚本/前端/测试改动均保留。
- 风险：无attempt级assistance绑定时，新ask在任意未结束TeachingSession/未交Quiz存在时全用户409（含home），hints抑制，可能阻止无关问答。提醒按本任务简化ledger合同，不含完整delivery去重/2h冷却/分类静音；持续信号重复GET可再领取，前端不得轮询。真实供应商和生产链路未验收。
- 前端：随页面传surface+anchors；引用展示出处；动作只导航/预览，练习/重讲/生成笔记等确认后走原接口；总开关走assistant/settings。action_clicked日志当前null，未伪报采纳。完整门禁与独立审查由Lead组织，最终产品验收归PO。
