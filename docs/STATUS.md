# AI-learner 当前状态看板

## 2026-11-14 R7 复习 / 今日任务入口收敛（仅设计，未实施）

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
> 最后更新：2026-11-13 20:02（Beta 1.22 发布；真实数据重生成）

## 一、版本与提交

| 项 | 值 |
|---|---|
| 线上版本 | **Beta 1.22**（2026-11-13 发布），服务运行中 `http://127.0.0.1:8000` |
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
