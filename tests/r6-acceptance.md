# R6 拆分验收（2026-11-14）

归属：shared 验收记录；实现为七域模型包与资域学科聚合页面的文件拆分。

结论：拆分完成，fast 门禁 PASS；没有提交，没有重启或调用 8000 服务。全量 pytest 按任务约束未运行，交由 Lead 统一验收。

## 模型包

| 文件（`backend/app/models/`） | 行数 | 归属 |
|---|---:|---|
| `__init__.py` | 31 | shared 门面 |
| `base.py` | 52 | shared |
| `domain_shared.py` | 113 | shared |
| `domain_teaching.py` | 267 | 教 |
| `domain_knowledge.py` | 164 | 知 |
| `domain_review.py` | 133 | 复 |
| `domain_assets.py` | 123 | 资 |
| `domain_ingest.py` | 15 | 入 |
| `domain_chat.py` | 40 | 聊 |

- 旧 `models.py` 删除，所有 `from app.models import X` 调用方未改；门面加载全部七域并汇总各域 `__all__`，Base 与时间戳状态只定义一份。
- 临时脚本在拆分前保存直接导入 `app.models` 的表集合，再于拆分后对比：**50/50，一致**。还逐字比较所有类/函数声明，并对比 SQLite/PostgreSQL 的建表和索引 DDL，全部一致。编译 DDL 前仅为解析原有外键加载外部 category/curation 模型，没有把外部表混进原 50 张表集合。临时脚本与快照已删除。
- `app.main` 导入成功；`db.py`、外部 category/curation 模型与注册入口未改。
- 新增 3 项回归验证：冷启动只导入模型门面即注册完整表集合；两次 `init_db()` 保留 SQLite schema 与已有数据且 legacy UDF 正常；已有表缺失的类比索引仍由 `after_create` 自动恢复。
- 两项拆分目标的旧行数豁免已删除，没有提高其他文件上限。

## 页面文件

页面保留 `export function SubjectDetailPage`，App.tsx 未改。`SubjectDetailPage.tsx` **302 行**；新文件全部少于 600 行，保留现有六个分区。

| 文件（`frontend/src/pages/subject/`） | 行数 |
|---|---:|
| `useSubjectResource.ts` | 51 |
| `useSubjectData.ts` | 34 |
| `ResourceState.tsx` | 39 |
| `SubjectHeader.tsx` | 94 |
| `SubjectTabs.tsx` | 55 |
| `SubjectDocumentsTab.tsx` | 43 |
| `SubjectKnowledgeTab.tsx` | 61 |
| `SubjectCoursesTab.tsx` | 50 |
| `SubjectLearningTab.tsx` | 87 |
| `SubjectRecordsTab.tsx` | 165 |
| `SubjectArchivesTab.tsx` | 94 |

## 验证证据

| 检查 | 结果 |
|---|---|
| 导入：在 backend 路径下 `python -c "import app.main"` | PASS；使用项目 .venv，未启动 lifespan/服务器 |
| `pytest tests/test_models_package.py tests/test_knowledge.py tests/test_courses.py tests/test_analogies.py tests/test_b2_migration.py -q -n 4` | **152 passed**，17.95 秒；5 条 anyio 弃用警告；运行前 CPU 21% |
| 原有 `tests/test_models*.py` / `tests/test_db*.py` | 原先不存在；本次新增模型包专项测试 |
| `npx.cmd tsc --noEmit` | PASS |
| `npm.cmd run build` | PASS，Vite 构建 7.10 秒；运行前 CPU 16% |
| `node tests/frontend_subject_r6_browser.cjs <playwright 模块路径>` | PASS；生产构建 + 临时随机 preview 端口 + 拦截业务 API，单浏览器串行运行；运行前 CPU 16% |
| `python scripts/check_architecture.py` | **0 errors**，110/110 模块覆盖；模型包不在检查器扫描范围，归属表写在 ARCHITECTURE 机器清单外 |
| `python scripts/quality_gate.py --fast` | **OVERALL PASS，exit=0**；Ruff、TypeScript、行数、架构均 PASS；519 文件，行数违规 0 |
| `git diff --check` | PASS |

PowerShell 执行策略禁止运行 `npx.ps1`，因此使用同一安装的 `npx.cmd` / `npm.cmd`；没有修改系统策略。

## 手工清单对应浏览器核验（已逐项执行）

- [x] 进入学科页正常：标题、资料列表与四项统计正确，移动端无横向溢出。
- [x] 三个 Tab 切换：资料/知识点/课程均正常，URL、保留查询参数与浏览器后退正常。
- [x] 上传资料按钮：真实文件选择器与 multipart 提交正常，保留 `subject_id=a` 与 `auto_classify=false`，完成后刷新。
- [x] ⋯ 菜单：页面五项操作与资料菜单可打开、Escape 可关闭；更多分区的记录/归档可达。
- [x] 知识点筛选：验证请求携带当前学科 `subject_id`；原页没有独立的知识点筛选控件，本次没有新增。
- [x] 课程卡片：标题、25% 进度及 `/courses/course-a` 链接正确；另一学科不显示此卡片。

附加验证：学习分区、记录关键词防抖与时间范围、归档下载入口、知识点接口错误重试和空态；浏览器 pageerror 为 0。

截图位于 `tests/artifacts/r6/`：`documents-desktop.png`、`knowledge-desktop.png`、`courses-desktop.png`、`documents-mobile.png`、`knowledge-mobile.png`、`courses-mobile.png`。已查看桌面资料页和移动端知识点页截图，未见裁切或布局异常。

## 残留风险与验收边界

- 全量 pytest 未跑，按任务要求由 Lead 统一门禁。
- 浏览器使用确定性 API 响应；后端真实接口由上述离线 TestClient 测试验证，没有以浏览器操作用户现有数据库。
- fast 门禁明确 SKIP Frontend ESLint（仓库未配置 ESLint）及全量 pytest；PASS 不代表覆盖这两项。
- 构建有 Mermaid 注释、client 静态/动态混合导入与大 chunk 警告，未在本次文件拆分范围内处理。
- STATUS.md 不在本次允许修改范围内，未改；Lead 可按此记录收口。
