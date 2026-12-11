# AGENTS.md · AI-learner 项目协作规范（适用于任何 Coding Agent）

> 本文件是**项目级**规范：任何研发成员或自动化脚本在本仓库工作都必须遵守。
> 平台无关。历史上 DeepSeek Harness 专用的多智能体流程已归档到 `docs/project-brain/_ARCHIVE_dsh-workflow-agents.md`，仅作参考。
> 产品与技术细节见 `docs/project-brain/`（入口：`AGENT_HANDOFF.md`）。

---

## 0. 项目一句话

**AI-learner**：本地优先的 AI 学习助手（FastAPI + React18/TS + SQLite），把教材习题变成"讲解 → 练习 → 判分 → 证据 → 复习"的闭环；单用户、数据不出本机。

---

## 1. 九条铁律（违反即为事故）

1. **答案不剧透**：讲解/检查点/考试进行中**不得**返回答案、解析、评分锚点、内部笔记（`kp_analysis` 等）。必须显式 reveal 才给。
2. **证据说话**：六档掌握度只由证据推进（独立作答/复述/跨时复测）。自评、看答案、用提示**不算**；任何 AI 产物（笔记/建议/操作）**不得写证据**。唯一写入口：`services/knowledge_evidence.py`。
3. **不编造**：资料里没有的标 `[通用]`；引用必须可溯源（带 id/locator）；生成失败要降级（degraded），不能猜。
4. **本地优先与隐私**：数据不出本机；导出包不含密钥；**不把** `data/study.db`、`data/材料库/`、`data/backups/`、`tests/artifacts/`、`.env`、API Key 提交进 git。
5. **数据迁移硬规则**：改写既有数据的脚本必须 `默认 dry-run → 人工比对样例 → 语义守恒断言 → apply → 抽查 → 支持 --reset`。来历：清洗层曾误删 `ε/−`（见 `KNOWN_ISSUES.md`）。
6. **AI 不执行自己生成的代码**：交互可视化走"配置数据 + 前端白名单组件"；不 eval、不动态执行、不下载远端组件。
7. **一页一职责 / 渐进披露**：页面顶部一句话职责；一屏一个主按钮；细节折叠。规范：`docs/design/DESIGN-SYSTEM.md`。
8. **行数预算**：单文件 >600 需登记 `docs/QUALITY-EXEMPTIONS.md`；>900 未登记直接门禁 FAIL。
9. **门禁独占**：跑全量门禁时停止其它写文件/跑测试的任务，避免 flake 与误判。

---

## 2. 代码结构约定

```
frontend/src/{pages,components,api,utils,hooks}   ← UI 与 API 客户端
backend/app/router_*.py                            ← 只做参数校验 + 响应组装
backend/app/services/*.py                          ← 业务逻辑（核心）
backend/app/models/domain_*.py                     ← SQLAlchemy 表定义
backend/app/schemas/*.py                           ← Pydantic 契约（公开白名单）
backend/app/db.py                                  ← 幂等初始化/迁移（ALTER 加列）
scripts/{quality_gate,check_architecture}.py       ← 门禁
```

- **领域归属**（教/知/复/资/入/聊/shared）写在 `docs/ARCHITECTURE.md` 表格；**新增模块必须登记**，否则 `check_architecture.py` FAIL
- 新增接口：router → schema → service → 测试；不要绕过 service 直接在 router 写业务
- 不要新增平行体系（如再建一套"计划"或"证据"），先找既有实现
- 前端：复用 `api/client/*` 与 `api/types/*`；页面只做编排，组件放 `components/`

---

## 3. 提交前必须通过的质量门禁

```bat
.venv\Scripts\python.exe scripts\quality_gate.py          :: 全量（约 3 分钟，独占）
.venv\Scripts\python.exe scripts\quality_gate.py --fast   :: 跳过 pytest
```

包含：Ruff · TypeScript · **单文件行数预算** · **架构归属** · 全量 pytest（约 3000 项）。
- 定向测试：`pytest tests/test_xxx.py -q -n 4`（不要用 `-n auto` 打满 CPU）
- 前端验收脚本：`tests/*.cjs`（headless 浏览器/组件断言），新增时注意行数预算
- ESLint 未配置（门禁 SKIP）：**tsc 通过不等于前端无问题**，改动 UI 需自测 390px 与五皮肤

---

## 4. 数据规则

| 规则 | 做法 |
|---|---|
| 只读查库 | `sqlite3.connect('file:data/study.db?mode=ro', uri=True)` |
| 加字段 | 在 `backend/app/db.py` 的幂等初始化里 `ALTER TABLE ... ADD COLUMN`（含存在性判断） |
| 改数据 | 写脚本：默认 dry-run；`--apply` 才写；输出前后计数；支持 `--reset`；执行前备份到 `data/backups/` |
| 生产数据 | 不用测试/脚本污染真实库；验收用副本（`data/pipeline/*.db`）或临时端口 |
| 时间 | ORM 默认值必须 `lambda: now()`（惰性），不要 `default=now`（跨日 bug 已修，勿回退） |

---

## 5. AI 相关约定

- **结构化输出强制**：`summary/points/why_it_matters/how_to_use/pitfalls/example/citations/self_check`（`DESIGN-SYSTEM.md` §5）
- **上下文白名单**：每个入口只能注入允许字段（见 `docs/project-brain/AI_WORKFLOWS.md`）；总预算 ≤8KB；禁止注入答案/内部笔记
- **预算**：单次会话工具 ≤8、LLM 请求 ≤2、生成类 ≤2 次请求；超限降级
- **降级**：LLM 失败/超时/格式错 → `degraded=True` + 可用纯文本；**不要 500**
- **笔记/建议**：AI 生成物是草稿，需用户确认；确认后才可用于复习

---

## 6. 前端约定

- 只改 `frontend/src/**`（必要时 `index.html`）
- 五套皮肤（CSS 变量）：**禁止硬编码颜色/圆角**；正文 ≥13px；390px 无横向溢出
- 图表/交互用 React 管理 SVG；公式走 KaTeX 现有管线（不要操作 KaTeX DOM）
- 页面结构遵循 `DESIGN-SYSTEM.md`：职责句 + 唯一主行动 + 首屏 ≤3 块 + 折叠详情
- 状态语言统一：加载=骨架屏、空态=说明+主行动、错误=红字+重试、锁定=灰化+说明、AI 草稿=虚线+徽章

---

## 7. 文档与留档

| 场景 | 写到哪 |
|---|---|
| 产品定位/架构/数据/AI 流程 | `docs/project-brain/`（新增认知先更新它） |
| 设计规范与决策 | `docs/design/`（决策要写"背景/候选/取舍"） |
| 每批开发 | `docs/AI-learner-Beta1.x-开发日志.md` |
| 开发、测试或演示中发现缺陷 | `docs/project-brain/KNOWN_ISSUES.md` 的近期缺陷流水，按日期追加并回填验收状态 |
| 会话中断/收工 | `docs/checkpoints/YYYY-MM-DD-HHMM-*.md`（含恢复步骤） |
| 验收证据 | `docs/audit/*.json` + 截图 |
| 行数豁免 | `docs/QUALITY-EXEMPTIONS.md`（必须写复查期限与拆分计划） |

---

## 8. 禁止事项（硬清单）

1. 不提交数据库、备份、上传原文、密钥、`.env`、`tests/artifacts/`
2. 不改 git 历史、不 force push、不删除他人未提交改动
3. 不在 router 里堆业务逻辑、不绕过 service 直连库
4. 不给公开响应加答案/解析/内部笔记字段
5. 不用 `-n auto` 跑测试、不在门禁运行时并行改代码
6. 不为通过门禁而放宽豁免上限（拆分或登记，二者择一）
7. 不大段复制源码进文档；文档要写"为什么/在哪/怎么改"
8. 未验证不宣称完成：**无证据 = 未完成**

---

## 9. 协作与验收

- **实现与验收分离**：实现者自测 ≠ 交付；需独立验收（另一 Agent 或另一套脚本），验收要有可复现证据（断言明细/截图/日志）
- **遇到契约不清**：停下来在项目文档里写清问题与选项，不要自行扩张范围
- **真实链路优先**：mock 通过后，至少跑一次真实接口/真实数据的冒烟
- **汇报格式**：改了哪些文件 / 结构与行为变化 / 测试与门禁结果 / 风险与待办（≤150 字，表格优先）

---

## 10. 快速索引

| 想了解 | 打开 |
|---|---|
| 交接全貌 | `docs/project-brain/AGENT_HANDOFF.md` |
| 产品与阶段 | `docs/project-brain/PROJECT_CONTEXT.md` |
| 架构与模块 | `docs/project-brain/ARCHITECTURE.md` |
| 目录与核心代码 | `docs/project-brain/DIRECTORY_GUIDE.md` |
| 表与 ER | `docs/project-brain/DATABASE.md` |
| AI 流程 | `docs/project-brain/AI_WORKFLOWS.md` |
| 接口 | `docs/project-brain/API_CONTRACTS.md` |
| 决策背景 | `docs/project-brain/TECH_DECISIONS.md` |
| 质量与技术债 | `docs/project-brain/ENGINEERING_QUALITY.md` |
| 进度与计划 | `docs/project-brain/ROADMAP.md` |
| 已知问题 | `docs/project-brain/KNOWN_ISSUES.md` |
| 开发调试 | `docs/project-brain/DEVELOPMENT_GUIDE.md` |
