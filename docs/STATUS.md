# AI-learner 当前状态看板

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
> 最后更新：2026-11-14（R7 M4 已实现、未提交；全量门禁待 Lead，线上版本未变）

## 一、版本与提交

| 项 | 值 |
|---|---|
| 线上版本 | **Beta 1.22 + R7 后端/前端已合入**（2026-11-14），服务运行中 `http://127.0.0.1:8000`（开关默认关） |
| 主题 | S4 页头收敛、用户数据导出/导入、资料治理收尾、S3 编排接入、代码大体检、门禁提速 |
| 开发日志 | `docs/AI-learner-Beta1.22-开发日志.md`（历史版本同目录） |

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
| 全量 pytest（并行） | **2454 passed**，0 失败（Beta 1.22 门禁记录） |
| quality_gate（独占，139 秒，约 140 秒） | **PASS**（ruff / tsc / 行数 / 架构；ESLint 未配置 → SKIP） |
| 架构检查 | **0 errors**（`scripts/check_architecture.py`，2026-11-13 复跑） |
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
