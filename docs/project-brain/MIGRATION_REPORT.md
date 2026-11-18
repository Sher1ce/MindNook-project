# 迁移审计报告（2026-11-18）

> 任务：把 AI-learner 的项目知识从 DeepSeek Harness 环境独立出来，形成不依赖模型供应商的知识库，交由 Google Antigravity 接手。
> 约束遵守：**只新增 `docs/project-brain/**` 与根 `AGENTS.md`**；未改业务代码、配置、依赖、数据库与 git 历史；未输出任何密钥。
> 事实基准：`docs/project-brain/_FACTS.md`（自动生成）+ 代码只读核对 + 历史文档。

---

## 1. 实际检查了哪些模块

| 类别 | 检查内容 |
|---|---|
| 运行与配置 | `backend/app/main.py`、`config.py`、`db.py`、`start.bat`、`frontend/vite.config.ts`、`package.json` |
| 领域服务（逐文件读） | teaching / session_machine / quiz+orchestrator / knowledge_evidence / review_queue / mistake_states / daily_plan+plan_* / documents+text_clean+parsing / curation* / retrieval+content_search / notes_agent+notes_context / assistant_context+ask+hints / ai_tools+ai_contract / papers+paper_compare+paper_guide* / word_plan+word_sessions |
| 数据层 | 64 张实表 + 65 张模型定义（`Base.metadata`）、迁移写法（`db.py` 幂等 ALTER）、FTS5 结构 |
| 接口 | `app.openapi()` 全量 **257** 条路由；挑了 60 条核心写进契约文档 |
| 前端 | `App.tsx` 路由、`pages/*`（22 个页面）、`components/*`（子目录盘点）、`api/client|types` 分层、五皮肤 CSS 变量 |
| 质量体系 | `scripts/quality_gate.py`（6 步）、`check_architecture.py`（137/137 映射 0 errors）、`docs/QUALITY-EXEMPTIONS.md`、测试清单（pytest + Node） |
| 历史与决策 | `PROJECT-CHARTER`、`docs/design/**`（含 F2 三轮协商、R7 设计、DESIGN-SYSTEM）、`docs/audit/**`、3 份检查点、Beta 1.2x 开发日志 |
| 数据状态 | 只读核对生产库：文档 40 份、chunks 932（去重后唯一）、知识点 306、F2-A 知识点/绑定存在、word_* 表已建 |

---

## 2. 生成了哪些文档（均位于 `docs/project-brain/`）

| 文件 | 行数 | 要点 |
|---|---|---|
| `PROJECT_CONTEXT.md` | 173 | 定位/用户/场景/版本、功能三栏（已实现/开发中/规划），每项带路由或文件证据 |
| `ARCHITECTURE.md` | 272 | 技术栈与理由、Mermaid 架构图、领域划分与检查规则、分层约定 |
| `DIRECTORY_GUIDE.md` | 345 | 目录职责、核心入口文件、调用关系、页面↔后端映射 |
| `DATABASE.md` | 396 | 64 表按域分组 + ER 图（20 表关系）+ 迁移机制 + 漂移与一致性风险 |
| `AI_WORKFLOWS.md` | 450 | **12 条 AI 流程**，每条：输入/步骤/服务函数/输出/表/Prompt/上下文/降级/防剧透落点 + 12 张 Mermaid |
| `API_CONTRACTS.md` | 247 | 60 条核心接口（方法/路径/参数/返回/实现/前端调用/异常）+ 全量自查方式 |
| `TECH_DECISIONS.md` | 400 | 决策的背景/候选/取舍/代价，含被放弃方案（galgame 外壳、纯向量库、L2/L3 自主等） |
| `ENGINEERING_QUALITY.md` | 273 | 测试体系、门禁 6 步、技术债与安全/性能风险，区分"已确认"与"待关注" |
| `ROADMAP.md` | 165 | 版本里程碑、R0–R7 真实状态、下一阶段前五项（含依赖与验收） |
| `KNOWN_ISSUES.md` | 216 | P0/P1、两次数据事故、密钥待轮换、技术债与排查手册 |
| `DEVELOPMENT_GUIDE.md` | 400 | 环境/启动/测试/门禁/DB 操作/调试/故障排查/提交规范 |
| `AGENT_HANDOFF.md` | 159 | **面向 Antigravity**：一页速览、核心代码索引、九条铁律、10 个坑、第一天五步 |
| 根 `AGENTS.md`（重写） | 165 | 平台无关的项目协作规范（铁律/分层/门禁/数据/AI/前端/文档/禁止清单/验收） |
| 辅助 | `_FACTS.md`（525）`_ARCHIVE_dsh-workflow-agents.md`（244） | 事实包；旧 DSH 专用规范归档 |

合计约 **4300 行**新知识资产。

---

## 3. 从历史中成功恢复的知识

1. **产品初衷与铁律**：为什么不做"一个聊天壳"、为什么坚持证据/防剧透/不编造（来自 PROJECT-CHARTER + 决策稿）
2. **被放弃方案的完整理由**：Paper2Galgame 的 galgame 外壳（娱乐化违背教学优先）、纯向量库（本地数据量不足、FTS5 足够）、L2/L3 自主性（风险/成本）
3. **两次数据事故的根因链**：清洗误删 `ε/−`（颜文字正则误伤数学符号 → 白名单+公式保护+token 守恒断言）；reindex 重复 chunk（追加而非替换 → `replace=True` + dedupe）
4. **跨日 bug**：ORM `default=now` 捕获真实时间导致北京时间跨日后测试全红（改 `lambda: now()`）
5. **F2 架构协商全过程**：方案 A/B/C 评分、6 条反对与修正、D1–D8 裁决
6. **R7 入口收敛设计**：4 套到期入口归一化为 `due_service` + 唯一编排器
7. **门禁演进**：从 5 步到 6 步（架构检查入闸）、行数预算的"增量拦新债"策略、pytest 半核限流

---

## 4. 无法从代码/记录中确认的内容（已标【待确认】）

| 项 | 现状 |
|---|---|
| `knowledge_drafts` 表的真实用途与废弃时间 | 代码中无写入路径，仅模型定义残留（建议下次清理前先 grep） |
| `q7`/部分早期 Beta 版本的细节变更 | 仅有开发日志摘要，无逐条提交对应（git 历史完整但提交信息较粗） |
| 生产库密钥是否需要轮换 | 历史检查点提过"密钥待轮换"，未在代码中确认当前状态 |
| 前端真机（iOS/Android）表现 | 只有 headless 390px 验收，无真机记录 |
| 部分课程资料的人工审校状态 | 材料库 40 份资料，GPT 整理版已入库，其余审校路径未逐一记录 |

---

## 5. 此前未注意到的架构问题（本次审计新发现）

1. **模型定义与实表漂移**：`Base.metadata` 65 张 vs 库内 64 张，`knowledge_drafts` 缺失 → 依赖该表的代码会在旧库直接报错
2. **大量功能"已实现但开关默认关"**：考试模式、论文四阶段导读、编排层、R7 计划均为 `False`——**文档若只说"已实现"会误导接手者**
3. **助手预算口径与裁决不一致**：裁决 16 KiB/工具 ≤8，实现 8 KiB/≤5（保守，但需文档化）
4. **STATUS/README 数据陈旧**：测试数 2454 vs 实际 ~3004；R7 "7 failed" 已过期
5. **隐私表述不严谨**："数据只在本机"需限定为"存储/检索在本机，生成任务会把必要片段发给 DeepSeek"
6. **豁免临期风险**：3 条行数豁免 2026-11-26 到期，届时门禁转红
7. **前端无 ESLint**：tsc 通过不代表无问题；门禁里是 SKIP 而非 PASS

---

## 6. 当前重要技术债

| 优先级 | 技术债 | 影响 |
|---|---|---|
| P0 | 3 条行数豁免 11-26 到期 | 门禁将在 8 天内转红，阻塞提交 |
| P0 | 密钥轮换状态未确认 | 安全事故面 |
| P1 | 大文件：`teaching.py` 1080、`test_paper_compare.py` 1115、`acceptance_e2e.py` 1049 | 可维护性 |
| P1 | ESLint 缺失、无覆盖率统计 | 前端质量盲区 |
| P1 | AI 助手预算为进程内对象（未持久化） | 重启后预算清零，理论上可绕过 |
| P2 | `static` 文档陈旧（`docs/API.md` 止于 Beta1.5） | 误导新 Agent（已在本报告与 API_CONTRACTS 中指明以 `openapi.json` 为准） |
| P2 | locator 语义变化（清洗层#N，不保留原页码） | 引用可读性下降 |
| P2 | 无真机移动端测试 | 上线风险 |

---

## 7. 新 Agent 接手时必须特别注意（前 6 条）

1. **别关掉安全闸**：防剧透白名单、证据唯一写入口、答案隔离（考试进行中/未 reveal）——这三处改动前先读 `AGENT_HANDOFF.md` §5
2. **迁移必须先 dry-run**：历史上已发生两次数据事故；脚本必须 `dry-run → 比对 → 语义守恒 → apply → 抽查`
3. **口头"已实现"不算数**：多个能力默认开关为关，验证时先看 `config.py` 与开关状态
4. **文档数字以门禁为准**：不要引用 README/STATUS 的旧数字
5. **改前端必看 DESIGN-SYSTEM**：五皮肤/390px/无硬编码色/一页一职责，否则返工
6. **门禁独占**：跑全量时停掉其它写文件任务，否则误判

---

## 8. 迁移后最值得优先做的五件事

| # | 任务 | 为什么先做 |
|---|---|---|
| 1 | **考试模式前端接入**（后端已就绪，开关默认关） | 唯一"半成品"的大功能，接完即闭环 |
| 2 | **发 Beta 1.23**（更新 STATUS/README、修陈旧数字、打标） | 知识资产要配可识别版本，接手者才有基线 |
| 3 | **清理 3 条临期豁免**（拆分 `daily_plan`/`mistake_states` 或续期） | 11-26 到期后门禁转红，属定时炸弹 |
| 4 | **前端质量补齐**（ESLint + 覆盖率 + 真机冒烟一次） | 当前前端只有 tsc，风险盲区最大 |
| 5 | **前置依赖图谱 + 结构化错因**（讨论中最有价值的算法层） | 直接提升"下一步学什么"的质量，且数据依赖低 |

---

## 9. 一致性检查（文档间交叉核对结果）

| 检查项 | 结果 |
|---|---|
| 12 份文档是否齐全、命名符合要求 | ✅ 全部存在 |
| 交叉引用是否可达（`docs/design/**`、`docs/audit/**`） | ✅ 抽检 20 处均可打开 |
| Mermaid 语法 | ✅ 5+12 张图已实测可渲染（架构组/流程组各自校验） |
| 同一事实多处表述 | ⚠️ 已统一：表数（65 定义/64 实表）、测试数（~3004）、门禁 6 步、开关默认关；差异已写入 `KNOWN_ISSUES.md` 附节 |
| 是否泄露密钥/个人数据 | ✅ 未包含任何 key/token/凭据；未复制数据库内容 |
| 是否改动业务代码 | ✅ `git status` 仅 `AGENTS.md` 与 `docs/project-brain/**` |

---

## 10. 交付清单

```
AGENTS.md                              （重写：平台无关协作规范）
docs/project-brain/
├─ PROJECT_CONTEXT.md   ARCHITECTURE.md      DIRECTORY_GUIDE.md
├─ DATABASE.md          AI_WORKFLOWS.md      API_CONTRACTS.md
├─ TECH_DECISIONS.md    ENGINEERING_QUALITY.md   ROADMAP.md
├─ KNOWN_ISSUES.md      DEVELOPMENT_GUIDE.md   AGENT_HANDOFF.md
├─ MIGRATION_REPORT.md  （本报告）
├─ _FACTS.md            （自动生成事实包，可重跑）
└─ _ARCHIVE_dsh-workflow-agents.md （旧 DSH 专用规范，仅参考）
```

**结论**：知识资产已与 Harness 解耦；Antigravity 从 `AGENT_HANDOFF.md` + `AGENTS.md` 入场即可接手。等待审阅后开始新开发。
