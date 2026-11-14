# F2 MVP 实施与验收记录

日期：2026-11-15（实施始于 11 月 14 日）。未提交、未发布、未重启 8000；原有 F1 改动保留。

代码与离线功能已实现；**生产准入未完成，完整门禁 FAIL**。真实库没有相关知识点或可精确绑定的已审核讲解题组，不把隔离夹具冒充生产材料。

## 交付状态复核（2026-11-15）

本轮核对全部必读材料与实际源码，已有实现无需重复编写。对 `unicode-source-freeze.json` 的 **556 个源码/配置文件**重算 SHA-256，全部一致，因此沿用下节验收结果，未重复运行 pytest/build/浏览器/完整门禁。F2 **95 项**、定向 **289 passed**、Node **4210 断言**、浏览器 **100 checks**、TypeScript/build PASS 是该冻结源码已有的实际记录；完整门禁仍是 **2692 passed / 7 failed，FAIL**，不是本轮新跑或全绿。

本轮新增只读验证证据 `tests/artifacts/f2/handoff-verification.json`：当前配置指向 `data/study.db`，以 `mode=ro` 和 `PRAGMA query_only=ON` 查询二项/杨辉/组合数/binomial/pascal，知识点及讲义块无命中，`total_changes=0`。知识字段继续省略、生产 `bindings=[]`；未创建生产材料。impeccable 对附件、讲解插槽和页面的机械检测返回 `[]`；已查看与冻结源码对应的 paper-390/night-1440 截图，真机仍未验。

十条自查逐项结果沿用下节及文末两张验收表：1 调 n、2 Pascal、3 动态展开、4 点系数、5 手动逐项播放、6 暂停/继续/重置、7 公式、8 五皮肤桌面/390 headless、9 静态 Registry/类型守卫均自动 PASS；10 指定回归 PASS、完整门禁 FAIL。裁决 §13 的真实审核组合、完整参数域/题组人工审核、真机与产品验收未完成。文件清单见下文；无新增实现偏差。未改业务源码、未 git commit、未重启 8000，也未启动后台重任务。

## Unicode 契约收口（2026-11-15，最新结果）

保留现有 F1/F2 实现，核对裁决及必读生产链路。本轮修复 `frontend/src/components/visualization/spec.ts` 的字符预算：fallback 和知识点 ID 按 Unicode 码点计数，与服务端 Python/Pydantic 一致，避免合法非 BMP 字符被误拒。共享夹具 `tests/fixtures/f2_v1_cases.json` 新增 5 项边界（合法/超限 Unicode fallback、合法/超限知识点 ID、尾随换行 ID）；Node 在修复前实际失败，修复后通过。无后端源码或 UI 布局改动。

| 本轮验证 | 实际结果 / 证据 |
| --- | --- |
| F2 测试累计 | **95 项**（后端 94 + Node 入口 1）；Node **4210 断言** |
| F2 + 指定及缓存回归 | **289 passed**，4 workers，17.77 秒；`tests/artifacts/f2/unicode-targeted.log` |
| TypeScript / build | PASS，build 内含 `tsc --noEmit`，退出 0；完整门禁另执行 TypeScript PASS；`unicode-build.log` |
| 浏览器 / 视觉 | **100 checks**，五皮肤、1440/390px、预测、降级、竞态、附件操作零写请求；本轮重拍并查看 paper-390/night-1440；`unicode-browser.log`、`result.json`。手机真机未验 |
| 完整门禁 | **FAIL / exit 1，2692 passed / 7 failed**，pytest 289.63 秒；七项名称与下文 R7 失败清单一致，无 F2 失败；Ruff、tsc、行数、架构 PASS，ESLint 缺配置 SKIP；`unicode-quality-gate.log` |
| 独占 / 冻结 | 2 workers，无并行构建/测试/改源码；CPU 采样 5%–11%；源码变化 **0**，`unicode-source-freeze.json`、`unicode-freeze-check.json` |
| 真实知识点 | 配置所指真实数据库只读重查，二项/杨辉/组合数/binomial/pascal 均无知识点或讲义块，`total_changes=0`；`unicode-knowledge-binding.json`。知识字段省略、生产 `bindings=[]` |
| 范围 | 未提交、未重启 8000、未写生产库、未提高行数豁免；新增服务归属教域，架构覆盖 118/118，0 errors |

用户十条自查（完整解释见下文同名表）：**1 调 n PASS；2 Pascal PASS；3 动态展开 PASS；4 点系数联动 PASS；5 手动逐项播放 PASS；6 暂停/继续/重置 PASS；7 公式 PASS；8 桌面/390px headless PASS、真机未验；9 静态表/守卫/穷尽分派 PASS；10 指定回归 PASS、完整门禁 FAIL。**

后端/前端完整文件清单见下文“文件清单与接线”。相对裁决仅组件名采用任务要求的 `BinomialViz.tsx`；逐项播放保持裁决 §5 的手动推进，无 timer/rAF；预测为产品已批准范围。本轮无新增偏差。裁决 §13 的真实审核组合准入、完整参数域/题组人工审核、手机真机与产品验收仍未完成，不宣称可发布。R7 本轮仅确认同七项失败名称，原因沿用历史诊断作为线索，未作新的独立基线归因验证。

以下为历史结果。

## 公开选项白名单复核（2026-11-15，历史结果）

复核当前实现后，补齐公开题面投影的选项白名单：旧文本选项及 key/text/label/content/value 文本保持兼容；选项内夹带的答案、expect、anchors、评分说明及嵌套对象不再进入 HTTP 响应或公开 teaching_ref。修改限于 `backend/app/services/teaching_visualization.py` 与 `tests/test_f2_visualization.py`；新增 5 项参数化 HTTP 反例，验证正文正常、公开题面和摘要不因私有选项元数据变化。现有 F1 改动保留。

| 本轮验证 | 结果与证据 |
| --- | --- |
| F2 新增测试总数 | **90 项**（后端 89 + Node 入口 1）；新增 5 项 HTTP 私有选项隔离 |
| 指定及缓存回归 | **284 passed**，4 workers，17.63 秒；含 F2、teaching_v2、courses、teaching_style、b1_checkpoint_cache；`tests/artifacts/f2/current-targeted.log` |
| TypeScript / build | PASS，`npm.cmd run build` 内含 `tsc --noEmit`，实际构建退出码 0；门禁另跑 TypeScript PASS；`current-build.log` |
| 浏览器 / 视觉 | **100 checks**，五皮肤、1440/390px、预测、降级、竞态、局部操作零写请求；本轮重拍并查看 paper-390/night-1440；`current-browser.log`、`result.json`；手机真机未验 |
| 完整门禁 | **FAIL / exit 1：2687 passed、7 failed，pytest 288.70 秒**；与下文记录相同的七个 R7 用例，无 F2 失败；Ruff、TypeScript、行数、架构 PASS，ESLint 缺配置 SKIP；`current-quality-gate.log` |
| 源码冻结 / 资源 | 门禁独占 2 workers，期间源码变化 **0**，CPU 采样 5%–14%；`current-source-freeze.json`、`current-freeze-check.json`；未并行构建/测试/写源码 |
| 真实知识点 / 生产准入 | 配置指向的真实库只读重查二项/杨辉/组合数/binomial/pascal 均无知识点或讲义块，`total_changes=0`；`current-knowledge-binding.json`。知识字段省略、`bindings=[]`，不发布未匹配附件 |
| 范围 / 行数 | teaching.py 1035/1080；测试文件 572 行；未新增豁免、数据库变更、网络接口；未提交、未重启 8000 |

文件总清单及两套逐项验收表见下文。**用户功能十条：1–9 自动自查 PASS；10 指定回归 PASS、全仓门禁 FAIL。** 裁决 §13 的生产审核样例、完整参数域/题组人工审核、真机与产品验收仍未完成。相对裁决仅组件文件命名采用任务要求的 `BinomialViz.tsx`；逐项演示按裁决手动推进，预测为产品已批准范围。本轮只加强公开白名单，无新增范围偏差。历史独立复核不充当本轮独立评审；本轮由核心实现者完成复核及门禁。

以下各节保留历史验证记录；本节为最新结果。

## 最终复核与缓存并发补强（2026-11-15，历史结果）

接续已有 F2 实现，保留原有 F1 工作区改动。独立只读复核发现同讲法并发修复旧缓存时，后写请求会撤销先返回的题目 ID；已修复 `teaching.py::_save_teaching_variant`：比较请求读取的原 variant 与最新 variant，若另一请求已保存有效修复，则整体沿用先写题组、检查点和附件，避免只拼接检查点 ID。新增两项双会话测试，分别覆盖原检查点有效/需修复；先失败复现覆盖问题，修复后通过。独立复核确认未发现新增阻断。

| 最终验证 | 结果与证据 |
| --- | --- |
| 新增 F2 测试 | 累计 **85 项**（后端 84 + Node 入口 1）；本次新增缓存并发反例 2 项 |
| F2 与指定/缓存回归 | **279 passed**，4 workers；包含 teaching_v2、courses、teaching_style、b1_checkpoint_cache；`tests/artifacts/f2/final-targeted.log` |
| 前端构建 / TypeScript | `npm run build` PASS（脚本含 `tsc --noEmit`）；门禁另跑 `npx tsc --noEmit` PASS；`final-build.log`、`final-quality-gate.log` |
| 浏览器 / 视觉 | **100 checks**，五皮肤、1440/390、离线 API 学习路由、预测、降级、竞态、局部操作零写请求；本次产物重拍并查看 paper-390/night-1440；`final-browser.log`、`result.json`；手机真机未验 |
| 完整门禁 | **FAIL / exit 1：2682 passed、7 failed，pytest 289.35 秒**；同下文七个 R7 用例，无 F2 失败；Ruff、tsc、行数、架构 PASS，ESLint 缺配置 SKIP；`final-quality-gate.log` |
| 行数 / 架构 | teaching.py **1035/1080**；新增测试 545 行；118/118 模块、0 errors；未修改豁免上限 |
| 真实知识点 / 审核 | 配置指向的真实库只读查询中文及英文相关词仍无知识点/讲义块，`total_changes=0`；`final-knowledge-binding.json`；知识字段省略、生产 `bindings=[]` |
| 资源 / 边界 | 重任务串行，完整门禁源码冻结、2 workers，CPU 采样 6%–10%；独立复核在门禁前完成；未提交、未写生产库、未重启 8000 |

用户功能十条：**1–9 自动自查 PASS；10 指定回归 PASS、全仓门禁 FAIL**。裁决 §13 逐项判定和文件清单见下文，生产样例、真实参数域/题组人工审核及手机真机仍未验；不宣称可发布。相对裁决仅组件文件名按当前任务使用 BinomialViz.tsx，预测为产品已批准范围；本次并发修复在缓存快照窗口内，无新增范围偏差。

以下段落保留上一轮与首轮证据；本节为最新结果。

## 上一轮复核与补强（2026-11-15，历史结果）

本轮接续已有实现，保留 F1 工作区。补强 `teaching_visualization.py`：损坏 UTF-8、过深/损坏 JSON、非数组审核 bindings 和不可摘要的审核快照只隔离附件；文末附件的越界 `after_paragraph` 删除并记录诊断。新增 13 项参数化反例，覆盖旧缓存候选安装及真实 HTTP 讲解不受损。未修改前端源码、R7、数据库结构或生产数据，未提交、未重启 8000。

| 本轮验证 | 结果 |
| --- | --- |
| F2 测试 | 累计 **83 项**（后端 82 + Node 入口 1），完整门禁全部通过 |
| F2 + 用户指定 teaching_v2/courses 回归 | **214 passed**，`tests/artifacts/f2/recheck-targeted.log`，4 workers |
| 浏览器 | **100 checks**，本轮 build 产物、五皮肤、1440/390、隔离 API，`recheck-browser.log`；查看本轮 paper-390/night-1440 截图；真机未验 |
| 前端 | build exit 0（`recheck-build.log`）；TypeScript 在完整门禁 PASS；impeccable 机械检测返回空发现数组 |
| 完整门禁 | **FAIL / exit 1：2680 passed、7 failed，290.19 秒**，`recheck-quality-gate.log`；Ruff、tsc、行数、架构 PASS，ESLint 未配置 SKIP；同下文七个 R7 失败项，未扩大范围修复 |
| 实际知识点绑定 | 对配置所指 `data/study.db` 只读重查“二项/杨辉/组合数/binomial/pascal”，知识点及讲义块均无命中，`total_changes=0`；`knowledge-binding-recheck.json`。知识字段省略、`bindings=[]` 不变 |
| 资源与范围 | 源码冻结后门禁独占，2 workers、CPU 采样约 12%–13%；服务 PID 29328/27860 保留，无提交 |

十条功能自查仍为 **1–9 自动验证通过、10 全仓门禁失败**；裁决 §13 的真实审核样例准入、人工学科审核、真机和产品验收仍未完成。文件清单见下表。逐项采用手动推进，预测为已批准扩项；相对草案仅组件文件命名不同，无新增功能偏差。

实际操作风险：只读查询脚本首次误将配置方法传入 URL 解析器，异常打印了含 API 密钥的配置；已改正调用，后续只输出数据库路径及查询结果。相关密钥应轮换；本文及查询结果文件不复制密钥。该问题不影响查询只读性或测试结果。

以下验证表保留首轮实施证据；本节数字为本次复核的最新结果。

## 文件清单与接线

| 窗口 | 实现文件 | 结果 |
| --- | --- | --- |
| 后端契约 | `backend/app/schemas/visualization.py`、`backend/app/schemas/teaching.py` | 五个 v1 模型、严格参数、双数组默认值、总数预算 |
| 后端审核/身份 | `backend/app/services/teaching_visualization.py` | 已授权块上下文 → 源预算 → 封闭 Schema → 知识关联 → 审核快照 → 重复 id → 公开投影；坏项固定 notice |
| 后端缓存 | `backend/app/services/teaching.py` | 精确审核候选随首题 `_teaching.visualizations` 保存；CAS 返回自己的完整快照，输出重新审核；降级不回用附件 |
| 服务端材料 | `backend/app/assets/teaching/binomial_v1.json` | GPT 已通过的公开 JSON 与原 fallback；私有匹配清单 `bindings=[]`，没有伪造题组/知识点 |
| 前端类型/守卫 | `frontend/src/api/types/learning.ts`、`frontend/src/components/visualization/spec.ts` | unknown 守卫、严格联合、旧响应双空数组、不可信 fallback 不透传 |
| Host | `frontend/src/components/visualization/VisualizationHost.tsx` | 静态映射、穷尽分派、单附件 ErrorBoundary、默认折叠、局部事件信封 |
| 二项式 | `frontend/src/components/visualization/binomial/model.ts`、`frontend/src/components/visualization/binomial/BinomialViz.tsx` | Pascal 纯计算、符号/空乘积、32 样本、参数与选择、逐项推进、预测核对 |
| 页面 | `frontend/src/components/learning/LearningLecture.tsx`、`frontend/src/pages/learning/LearningContent.tsx`、`frontend/src/pages/learning/useLearningTeach.ts` | 正文与原检查点 → 原阅读标记 → 折叠附件 → 原练习；保持 generation/live 竞态隔离 |
| 测试 | `tests/test_f2_visualization.py`、`tests/test_f2_frontend.py`、`tests/frontend_f2_visualization.cjs`、`tests/frontend_f2_visualization_browser.cjs`、`tests/fixtures/f2_v1_cases.json` | 后端/Node 共用契约反例；数值性质、HTTP、并发 CAS、缓存修复、浏览器与故障注入 |
| 留档 | `docs/ARCHITECTURE.md`、`docs/STATUS.md`、本文件、恢复检查点 | 新服务归教域；未扩大文件豁免 |

原 `teaching.py` 的公开投影函数最小抽取到新服务，并保留原导入名兼容；首轮降至 1030 行，最终缓存修复后为 1035 行，未提高 1080 上限。`schemas/teaching.py` 为 588 行；所有新增源码文件均小于 600 行。

## 验证结果

| 验证 | 结果与证据 |
| --- | --- |
| F2 新增 pytest | 70 项（后端 69 + Node 入口 1）；完整门禁中无 F2 失败 |
| 定向回归 | 349 passed，最终日志 `tests/artifacts/f2/targeted-pytest.log`；含用户指定 teaching_v2/courses 及 teaching_style、checkpoint_cache、knowledge_evidence、session_machine |
| Node | 4190 条断言通过；所有 n 的 Pascal 对称/行和、零负小数/随机参数展开恒等、严格守卫、旧响应、两讲解分支 |
| 浏览器 | 100 checks；生产构建的真实学习路由，离线拦截 API；五皮肤实际 `data-theme`、1440/390 无页面/Host 横向溢出、键盘、预测错/对、重置/卸载、最后请求优先、未知配置、模拟渲染故障、事件信封 |
| 视觉 | `tests/artifacts/f2/{paper,sunny,night,mist,cartoon}-{1440,390}.png`，已查看桌面与窄屏截图；**不是手机真机** |
| 副作用 | 浏览器仅附件操作零写请求；隔离库附件投影前后所有元数据表完整行快照不变。未对生产库做写入测试 |
| TypeScript/build | `npx.cmd tsc --noEmit` 与 npm build 的实际子进程退出码 0；构建日志 `tests/artifacts/f2/build.log`。一次捕获脚本在打印 Unicode 勾号时 GBK 编码报错，npm 自身成功；不把该包装错误算源码错误 |
| 架构 | 118/118 模块覆盖，0 errors |
| 完整门禁 | `QG_PYTEST_WORKERS=2 python scripts/quality_gate.py`：**FAIL / exit 1**；Ruff、tsc、行数、架构 PASS；ESLint 未配置 SKIP；**2667 passed / 7 failed**，pytest 288.94 秒。日志 `tests/artifacts/f2/quality-gate.log` |
| 失败核对 | 单独复跑同 7 项失败；隔离副本把 F2 两处后端接线恢复为 HEAD 后，仍为 **7 failed / 3 passed**。保留本来已有的 F1 工作区改动；不改当前工作区。证据 `tests/artifacts/f2/r7-baseline.log` |

门禁七个失败项：

- `test_r7_plan.py::test_redo_failure_returns_needs_work_without_advancing_mistake`
- `test_r7_plan.py::test_cram_future_wrong_word_can_read_execute_and_complete`
- `test_r7_plan_execution.py::test_block_redo_correct_answer_verification_and_accounting_share_identity[bare/composite]`（2 项）
- `test_r7_plan_execution.py::test_policy_rollback_reads_word_and_retention_completions_with_same_budget[word-1/retention-4]`（2 项）
- `test_r7_plan_execution.py::test_unpaired_practice_uses_nullable_action_and_signed_question_reference`

失败响应为 422 `ACTION_MISMATCH`，“动作回执不属于当前学习日”。R7 夹具固定时钟在 2026-11-14；当前已跨日。固定时钟与 ORM 默认创建时间未统一是疑似原因，**这是诊断推断**；隔离副本已证明这组失败在撤回 F2 接线后仍存在。未修改 R7/计划完成服务，也未降低断言或绕过门禁。

## 用户十条功能自查

| # | 项目 | 自查 |
| --- | --- | --- |
| 1 | 可调 n | PASS，0–12 原生 range，键盘 Home/End 验证 |
| 2 | Pascal 正确 | PASS，递推生成全部行；所有 n 行和/对称/整数断言 |
| 3 | 动态展开计算 | PASS，输入变更同步重算，与直接幂值按误差容限比较 |
| 4 | 点系数联动 | PASS，当前 Pascal 行的原生系数按钮联动公式/幂次/文字；选中有虚线、下划线和 aria-pressed |
| 5 | 逐项播放 | PASS，按“下一项”手动推进，遵守裁决 §5 无 timer/rAF，不实现自动定时播放 |
| 6 | 暂停/继续/重置 | PASS，暂停禁用推进；重置恢复审核 spec 与 k=0；收起重开创建新 run |
| 7 | 公式正确 | PASS，现有 MathText/KaTeX；n=0 空乘积、负数项值与组合数计数分开 |
| 8 | 桌面/390px | PASS（headless），五皮肤；手机真机触控未验 |
| 9 | 可复用组件 | PASS（v1 外壳），完整 guard + 静态表 + 穷尽分派；导数只作为拒绝的设计夹具，跨学科真实复用尚未证明 |
| 10 | 不破坏现有功能 | 指定及扩展定向回归 PASS；**全仓回归 FAIL，不能标全绿**（同组 R7 基线失败见上） |

“预测下一项”已纳入：暂停后先输入组合数/a 幂/b 幂，本地判断后揭晓；不接 AI、证据、持久化或阶段状态。

## 对照裁决 §13

| # | 裁决验收项 | 结果 |
| --- | --- | --- |
| 1 | 有界 Schema / 单项隔离 | PASS |
| 2 | 可信二项式结果 | 自动验证 PASS；学科人工验收待产品负责人 |
| 3 | HTTP → hook → 页面 | 隔离 HTTP 与真实页面离线 API 链路 PASS；**生产审核样例加载未验/未开放** |
| 4 | 顺序与无假门槛 | PASS，两 checkpoint 分支、折叠、阅读标记位置 |
| 5 | 缓存/竞态 | PASS，A→B→A、不同讲法并发、同讲法首次生成/旧缓存并发修复均整体保留先写快照、缓存修复撤下、页面深度/讲法最后请求优先 |
| 6 | 防剧透准入 | 反例/白名单/私有摘要隔离 PASS；**真实完整参数域与题组人工审核待补** |
| 7 | 操作零认证副作用 | 离线浏览器零写请求、隔离库投影全表不变 PASS；无生产写入验证 |
| 8 | AI 不假装观察 | 操作不发聊天/事件；参数文字可复制。现有普通提问未改；真人手写提问联调未验 |
| 9 | 键盘/窄屏/故障 | 自动/截图 PASS；**真机未验** |
| 10 | 治理/可撤下 | 关闭私有匹配即不发布；范围/行数/架构 PASS；**完整门禁 FAIL** |

## 真实知识点、审核绑定与剩余风险

只读 `file:data/study.db?mode=ro` 查询知识点 name/summary/detail 的“二项”“杨辉”“组合数”“binomial”“Pascal”均为空；讲义块标题或原文中的二项式匹配也为空；连接 `total_changes=0`。因此移除审核样例里的虚构 `math-binomial-theorem`，未新建生产知识点/讲义/题目。

公开配置保留产品认可的 GPT fallback。服务端私有 `bindings` 为空，不靠关键词自动挂载。**当前已有讲解输出双空数组；若缓存已有未匹配源附件，返回空 visualizations 与固定 notice。**

补齐真实审核组合后，每条私有绑定须含数据库提取的 `block_id/user_id/subject_id`、`snapshot_sha256`（通过 `review_digest` 对完整讲解、depth/style、含私有判分内容的题组/checkpoints 计算）、`knowledge_point_ids`。知识点还须匹配当前用户与学科；关联失效则删除公开关联，审核内容不匹配则整附件撤下。私有摘要不进入公开 teaching_ref，也不进入前端包。

与裁决的差异：仅按当前任务使用 `BinomialViz.tsx` 文件名（裁决草案写作 `BinomialVisualization.tsx`），保持同一教域目录和边界。逐项演示保持裁决无定时器；预测是产品已批准扩项。没有新增数据库列/运行时 Registry/C++/事件路由/AI 自动观察。

交付限制：R7 跨日失败、真实审核材料/知识点缺失、手机真机和产品人工验收未完成，故不宣称可发布。撤下审核绑定即可回退到正文与安全 notice，保留所有旧接口与学习事实。门禁期间无源码改写/构建/其他测试，2 worker；采样 CPU 约 7%–20%。
