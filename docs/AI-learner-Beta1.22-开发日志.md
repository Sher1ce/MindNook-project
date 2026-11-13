# AI-learner Beta 1.22 开发日志（页头收敛 + 数据可迁移 + 治理收尾 + 编排接入）

> 上一版：[AI-learner Beta 1.21 开发日志](AI-learner-Beta1.21-开发日志.md)

## 0. 版本信息

| 项 | 内容 |
|---|---|
| 版本 | **Beta 1.22** |
| 日期 | 2026-11-13 |
| 主题 | S4 页头收敛、用户数据导出/导入、资料治理收尾、S3 编排层接入、代码大体检、门禁提速 |

## 1. S4 页头收敛（IA/视觉第一批）

- 统一 `PageHeader`：三段式（面包屑/标题 + 分段控件 + 主按钮 + ⋯），**一屏一主按钮**
- 资料库页（现「首页」）右上「论文分析/对比/知识包」三胶囊移除 → 左侧「工具 → 论文研究」
- 学科页：4 个平级按钮 → 「上传资料」主按钮 + ⋯（生成知识点/生成课程/生成自测）
- Tab 6 个 → 资料/知识点/课程 + 更多（记录、归档）
- 资料行：只留「查看」+ ⋯（重新解析/重建索引/移动到分类/删除），删除二次确认
- 验收：98 项断言、五皮肤 1440/390 无溢出、tsc/build 通过

## 2. 用户数据导出 / 导入（后端）

- `GET /api/data/export/info`、`POST /api/data/export`、`POST /api/data/import`（confirm）、备份列表与恢复
- zip 结构：`manifest.json + study.db 快照 + uploads/ + config.json`（**排除密钥**）
- 安全：路径穿越、解压炸弹、大小上限、导入锁、导入前自动备份 + 失败回滚
- 17 项测试；`data_portability.py` 1250 行已拆为 common/guard/export/import + 门面（均 <600）

## 3. 资料治理收尾

- `document_versions` 读取接口（列表/详情，用户隔离）
- retired chunk GC：默认 dry-run、`confirm` 才删、引用保护、审计
- reindex 后自动补队；活动期置 `rescan_requested` 结束补扫
- `split/other` 类支持 accept（confirm + 只写标记理由）
- 治理 62 项测试；8012 副本 6/6 断言

## 4. S3 编排层接入

- `ORCHESTRATOR_ENABLED` 开关（默认关闭）；开启后出题走「生成 → 审核 → 修订（≤2 轮）→ 降级」
- 信息隔离：审核可见答案依据、生成不可见锚点、不含学生作答
- `GET /api/system/orchestrator/stats`：runs/approved/rejected/degraded/avg_rounds/reject_reasons
- 40 项测试；关闭时行为与旧路径一致

## 5. UI：资料库 → 首页

- 侧栏导航、页头标题、返回按钮、浏览器标题映射统一为「首页」
- 功能短语改为「资料」：「已导入资料」「采纳到资料」「查看资料」

## 6. 代码大体检（三份报告）

- 报告：`docs/audit/health-backend.md`、`health-frontend.md`、`health-data-docs.md`、总报告 `health-check-summary.md`
- P0×2：① 真实学习库快照被 git 跟踪（已停止跟踪 + 历史重写）；② 架构检查 FAIL 且门禁无此步（已修）
- P1×13：掌握度四套表示、复习入口重复、巨石文件、日志真空、文档漂移、门禁盲区等
- 重构计划 R0–R8 已批准

## 7. 工程改进

- **门禁提速**：pytest 加 `-n auto`（xdist），全量 13 分钟 → **139 秒**
- **门禁独占规则**：跑门禁时停其他一切工作（写进 AGENTS.md 第十二节）
- **架构检查接入门禁**：`check_architecture.py` 成为必过项（当前 0 errors）
- **git 历史重写**：移除个人数据快照 29 个对象，`.git` 67M → 41M；备份在 `D:\backups\`

## 8. 验收

| 项 | 结果 |
|---|---|
| 全量门禁（独占） | **PASS，139 秒** |
| 全量 pytest（并行） | **2454 passed** |
| 架构检查 | 0 errors |
| 前端 tsc/build | 通过 |
| 服务 | Beta 1.22 运行中 |
