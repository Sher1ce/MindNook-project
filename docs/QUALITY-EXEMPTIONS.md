# S0 质量门禁与存量豁免

执行 `python scripts/quality_gate.py`：依次收集后端 Ruff、前端 ESLint、TypeScript、代码行数与后端 pytest 的结果。单步失败继续运行其他检查；最终任一步 FAIL 返回 1，全部通过返回 0，参数错误返回 2。汇总保留 SKIP 和详细失败信息，不能把降级当作相应检查已通过。

`--fast` 与 `--no-tests` 均显式跳过 pytest，但始终执行 lint、tsc 和行数治理。默认 pytest 使用项目 `.venv` 的 Python，在 `backend/` 执行 `python -m pytest -q --tb=no`，使用现有 pytest.ini 收集 `../tests`。门禁不重启服务、不提交代码、不自动修复。

Ruff 使用项目 `.venv` Python 执行 `-m ruff check backend`，仅选择 E4/E7/E9/F；缺少 Ruff 时用同一 Python 执行 `-m pip install ruff`，安装失败计 FAIL。**不豁免 Ruff 存量问题**。前端在 `frontend/` 执行 `npx eslint src`，当前没有 ESLint 配置，因此明确 SKIP，并提示前端 lint 未验证；配置存在后执行失败必须 FAIL。TypeScript 始终执行 `npx tsc --noEmit`，与现有 build 的类型检查一致，缺少依赖计 FAIL。npm 禁止隐式下载缺失工具。

## 行数范围与阈值

- 从项目根递归扫描自有代码和脚本/配置，包含 `backend/`、`frontend/`、`scripts/`、`tests/`、根配置及未来新增自有代码目录；同时覆盖 Git 已跟踪与未跟踪文件。所有测试代码参与同样的行数治理。
- 扫描后缀：`.py .pyi .js .jsx .mjs .cjs .ts .tsx .css .scss .sass .less .html .json .toml .ini .cfg .yaml .yml .ps1 .bat .cmd .sh .sql`。统计物理行，包含空行、注释及无末尾换行的最后一行。
- 不扫描根 `docs/`（文字、审校报告 JSON、设计演示与第三方参考源码均为文档资产）、`samples/`（教学样本）、`logs/`。文档内脚本如提升为正式工具，必须移至 `scripts/` 后接受门禁。
- 排除任意层级的 Git/Hg/SVN 元数据、虚拟环境、`node_modules`、`dist`、`build`、`data`、Python/测试/Ruff/mypy/通用缓存、Next/Vite/tox/nox 缓存、coverage/htmlcov、IDE 与协商临时目录、`vendor/vendored/third_party/third-party`、`*.egg-info`、`tests/artifacts/`、符号链接、锁文件、压缩 `.min.js/.min.css` 与 source maps。完整目录名单以脚本 `SKIP_DIRS` 为准；不得把自有生产代码放入这些目录规避治理。
- **≤600 行通过；601–900 行告警；>900 行阻断。** 为避免新债只告警不处理，任何新增 >600 行文件均须登记责任人、期限、上限和拆分计划；未登记即治理 FAIL。
- 下表仅容纳当前存量；有效登记使历史超限暂时放行，但每次仍输出 WARN、当前行数、上限、责任人与复核日。**任何增长、到期、表格无效、重复路径、失效路径或范围外路径都 FAIL**，不得吞掉其他质量检查失败。
- 上限不得高于登记基线；本批基线与上限完全相同，零增长。缩短后应同步下调上限；已降至 ≤600 行必须移除登记，否则视为过期治理记录 FAIL。
- 复核日采用执行机器本地日期，**当天起失效**。截至 2026-11-12 的登记统一于 2026-12-12 到期（30 天）；到期前由表中责任角色复核并安排拆分，Lead 对续期/变更负责。不可仅延日期或抬高基线掩盖增长；变更必须带理由和验收证据，经 Lead 审查。
- 以下责任人采用项目已建立的角色分工（Codex 执行、Lead 验收），并非虚构个人签字。

## 当前完整超限清单 / 机器读取表

2026-11-12 首次扫描：自有代码共 21 个文件 >600 行，其中 9 个 >900 行；包含全部 5 个超限测试文件。上限即本次实际行数。代码变动后运行门禁获取实时清单。

<!-- quality-exemptions:start -->
| Path | Baseline | Maximum | Owner | Review | Reason | Plan |
| --- | ---: | ---: | --- | --- | --- | --- |
| backend/app/models.py | 834 | 834 | Codex / Lead | 2026-12-12 | 存量模型集中 | 按领域拆分模型并验证迁移兼容 |
| backend/app/router_learning.py | 730 | 730 | Codex / Lead | 2026-12-12 | 存量学习接口 | 按学习用例拆分路由 |
| backend/app/schemas.py | 1460 | 1460 | Codex / Lead | 2026-12-12 | 存量共享 schema | 按领域拆分并保留导出兼容 |
| backend/app/services/archive.py | 691 | 691 | Codex / Lead | 2026-12-12 | 存量归档服务 | 分离导入与归档编排 |
| backend/app/services/daily_plan.py | 750 | 750 | Codex / Lead | 2026-11-26 | B2 新增理由链与预算逻辑 | 分离路由预算与任务选择（S2 内完成） |
| backend/app/services/mistake_states.py | 848 | 848 | Codex / Lead | 2026-11-26 | B2 新增三态与迁移逻辑 | 分离迁移与状态判定（S2 内完成） |
| backend/app/services/paper_compare.py | 673 | 673 | Codex / Lead | 2026-12-12 | 存量论文对比 | 分离解析与对比编排 |
| backend/app/services/teaching.py | 1080 | 1080 | Codex / Lead | 2026-12-12 | 存量教学服务 | 分离缓存校验与教学编排 |
| frontend/src/api/client.ts | 1275 | 1275 | Codex / Lead | 2026-12-12 | 存量 API 客户端 | 按领域拆分请求模块 |
| frontend/src/api/types.ts | 1411 | 1411 | Codex / Lead | 2026-12-12 | 存量共享类型 | 按领域拆分类型并保持导入兼容 |
| frontend/src/pages/ChatPage.tsx | 755 | 755 | Codex / Lead | 2026-12-12 | S4 页头迁移新增 3 行（对话导出/删除进 PageHeader） | 抽取会话状态与消息组件（S4 内完成） |
| frontend/src/pages/LearningPage.tsx | 1382 | 1382 | Codex / Lead | 2026-12-12 | 存量学习页面 | 按教学阶段抽取组件与 hooks |
| frontend/src/pages/SubjectDetailPage.tsx | 1024 | 1024 | Codex / Lead | 2026-12-12 | 存量学科详情页 | 按领域面板抽取组件 |
| scripts/acceptance_e2e.py | 1049 | 1049 | Codex / Lead | 2026-12-12 | 存量验收脚本 | 拆分验收场景与公共辅助 |
| scripts/backup_restore.py | 614 | 614 | Codex / Lead | 2026-12-12 | 存量备份工具 | 分离校验与恢复操作 |
| scripts/teaching_eval.py | 681 | 681 | Codex / Lead | 2026-12-12 | 存量教学评测 | 按评测指标拆分 |
| tests/test_archive.py | 628 | 628 | Codex / Lead | 2026-12-12 | 存量归档回归 | 按归档用例拆分测试模块 |
| tests/test_backend_p1.py | 757 | 757 | Codex / Lead | 2026-12-12 | 存量综合回归 | 按后端领域拆分测试模块 |
| tests/test_courses.py | 949 | 949 | Codex / Lead | 2026-12-12 | 存量课程回归 | 按课程生成与练习拆分 |
| tests/test_paper_compare.py | 1115 | 1115 | Codex / Lead | 2026-12-12 | 存量论文对比回归 | 按对比场景拆分测试模块 |
| tests/test_research_stream.py | 716 | 716 | Codex / Lead | 2026-12-12 | 存量流式调研回归 | 分离流事件与边界测试 |
| tests/test_b2_mistake_states.py | 621 | 621 | Codex / Lead | 2026-11-26 | B2 错题三态新增回归 | 按状态流转/校验/接口拆分测试模块 |
<!-- quality-exemptions:end -->
