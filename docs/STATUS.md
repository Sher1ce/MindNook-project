# AI-learner 当前状态看板

## 2026-11-13 S3 出题编排受控接入（未提交）

- 范围：仅 backend/、tests/ 和本文档；不修改 teaching/session_machine，不重启 8000，不提交，不启用开关。工作区其他前端修改属于外部并发任务。
- `ORCHESTRATOR_ENABLED` 默认 false；打开后 quiz 普通题与变式题共用有界生成/审核/修订流程。设计、回滚与隔离限制见 `docs/design/orchestrator-wiring.md`。
- 独立静态审查无阻断；新增 15 项接线测试、恢复 2 项曾跳过的集成测试。
- 定向回归：`python -m pytest tests/test_orchestrator.py tests/test_orchestrator_integration.py tests/test_orchestrator_wiring.py tests/test_quizzes.py tests/test_variants.py -q --tb=short` → **68 passed**，退出码 0。
- 全量 pytest / 完整质量门禁：尚未取得本批最终结果。OCR 后另一个窗口又启动全量 pytest（19:06，PID 23772/22052）；本批完整门禁排队会话 67529 等待外部 OCR/pytest 结束后自动执行，输出至 `docs/audit/orchestrator-quality-gate.log`。尚未宣称全量或门禁通过。恢复见 `docs/checkpoints/2026-11-13-s3-wiring-validation-pending.md`。


> 更新规则：**每批完成 / 每次暂停 / 每次发版**必须更新本文件。压缩上下文后先读 `PROJECT-CHARTER.md` 再读这里。
> 最后更新：2026-11-13 19:56（Beta 1.22 发布）

## 一、版本与提交

| 项 | 值 |
|---|---|
| 线上版本 | **Beta 1.22**（2026-11-13 发布），服务运行中 `http://127.0.0.1:8000` |
| 主题 | S4 页头收敛、用户数据导出/导入、资料治理收尾、S3 编排接入、代码大体检、门禁提速 |
| 开发日志 | `docs/AI-learner-Beta1.22-开发日志.md`（历史版本同目录） |

## 二、本批完成内容（已验证）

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
- 验收：全量 **2379 passed**；E2E（副本 + 临时端口 8011）：导入自动 job 200ms、items 2 auto + 1 pending、accept 生效、回滚 24.9ms 恢复标题/正文/学科/FTS/chunk 引用、二次回滚幂等（32/32 断言）

### 此前基线（1.20.1）
- 教学会话 P0 修复（model 0/3→3/3）、B1 六档掌握度、B2 错题三态+理由链、S0 代码治理基线

## 三、测试与门禁基线

| 项 | 结果 |
|---|---|
| 全量 pytest（并行） | **2454 passed**，0 失败 |
| quality_gate（独占，139 秒） | **PASS**（ruff/tsc/行数/架构；ESLint 未配置 → SKIP） |
| 前端 tsc/build | 通过 |
| 分类树迁移 | 14 节点、7 学科、数据零丢失 |
| 分类树前端 | 73 项联调断言 |
| 资料治理 E2E | 32/32 断言，回滚幂等 |

## 四、真实数据

| 项 | 数量 |
|---|---|
| 学科 | 7（全部已挂分类） |
| 分类节点 | 14 |
| 课程 | 8 |
| 资料 | 49 份 / 813 片段 |
| 知识点 | 294（六档已上线；历史证据 0，12 点待校准） |
| 章节 | 15 |
| 讲义块 | 29 |
| 复习错题 | 5 条（均暂无知识点映射 → 每日计划为空，待数据修复） |
| 材料库 | 126 个学习文件 / 1.03GB（gitignore） |

## 五、已知问题

1. **ESLint 未配置**：前端 lint 仅靠 tsc
2. **行长技术债**：`daily_plan` 750 / `mistake_states` 848 / `client.ts` 1299 / `types.ts` 1444 等（已登记豁免，S2 内拆分；近期需复核）
3. 5 条复习记录无知识点映射 → 每日计划为空
4. 资料治理残留：`document_versions` 已落库但无读取接口；`split/other` 类只能待核不可 accept；retired chunk 无 GC；活动任务期间 reindex 会跳过自动入队（需手动重扫）；LLM 归属建议在 E2E 中被关闭（单测 stub 覆盖）
5. 知识点粒度不齐；旧五级/百分比链路仍存在（标 deprecated）
6. 手机真机未验证
7. 服务手动启动；无开机自启/备份自动化（延后到 Exe 阶段）

## 六、下一步

| # | 任务 | 说明 |
|---|---|---|
| 1 | S3 导入管线 + orchestrator | 复用 archive 租约；先编排出题；角色白名单、限轮次/超时；打回率指标 |
| 2 | S4 IA/视觉 | PageHeader 单主操作、右侧上下文面板、Tab 收敛、章末习题、知识地图多视图、生成笔记 |
| 3 | 教学体验补充 | 独立练习协议、讲解阅读器、QuestionCard、学科自适应强度、专注模式 |
| 4 | 数据修复 | 5 条复习记录补知识点映射；12 点待校准重算 |
| 5 | 资料治理收尾 | versions 读取接口、retired chunk GC、reindex 后自动补队 |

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
