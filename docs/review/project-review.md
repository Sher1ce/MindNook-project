# AI-learner 项目技术评审材料（初稿）

> 评审对象：AI-learner（仓库 `D:\Projects\study-agent`），线上版本 **Beta 1.20**（2026-11-12 发布，`docs/STATUS.md` §一）。
> 材料口径：仓库文档 + 代码实测 + SQLite 只读查询（2026-11-12）。数字均注来源；无法从仓库证实的标「待核」。
> 说明：本稿为技术评审初稿，不替代验收报告；涉及"运行中服务"的结论只对应 2026-11-12 12:02 启动的进程（`docs/audit/beta120-qa.md` §1）。

## 1. 项目一句话与解决什么问题

AI-learner 是一个**本地优先、单用户的个人学习助手**：把散落在多个 AI 对话里的课程资料按学科归档，变成"会教、会练、会记"的学科助手，并提供跨会话、带证据的长期学习档案。

问题来自真实使用史（`docs/PROJECT-CHARTER.md` §一，含用户原话）：资料曾被分别发给 ChatGPT / DeepSeek 的不同对话，造成 ① 资料散落、无长期保存机制；② 聊天记录难回翻；③ 每个对话各自为政，换个对话就忘了学过什么、错在哪。因此核心不是"知识库管理"，而是"AI 如何调取资料讲解、出题、判分并记进档案"（同文件引述用户原话）。定位三句：会教/会练/会记的学科助手；每学科 = 一位老师 = 一个团队；知识库是后台燃料（同文件 §二）。

规模：118 次提交（`git log --oneline | wc -l`）；后端 100 个 `.py` / 19,191 行，前端 145 个 `.ts/.tsx` / 20,990 行（`find` + `wc`）；32 个 `router_*.py`、55 个服务模块、47 张表（`grep -c __tablename__ backend/app/models.py`）。

## 2. 目标用户与使用场景

- **用户画像**：在校大学生，应试导向（期末 / 四六级 / 保研），要求讲解详细、启发式、不一次性给答案，要口诀与易错点（`PROJECT-CHARTER.md` §三）。真实材料印证：126 个学习文件（高数 7 / 四级 111 / 其他 8），1.03GB（`STATUS.md` §四）。
- **使用方式**：本机单人，数据不出机器，Key 只存本地 `.env`（`README.md`）；默认用户 `default_user_id="local"`、CORS 仅放行 localhost:5173（`config.py:31`、`main.py:89`）。
- **典型场景**：导入教辅 → 生成知识点 → 听讲解过 checkpoint → 做题判分 → 错题进复习 → 今日任务/考前救急；辅以论文分析与对比、单词与写作批改、截图 OCR。

## 3. 已实现功能清单（按模块）

> 数据类数字来源：`sqlite3 file:data/study.db?mode=ro` 只读查询（2026-11-12）。与 `STATUS.md`（47 份 / 787 片段）的差异：B1 增 1 份图片 OCR 文档（+22 段），QA 增 4 个讲义块（25→29）。

| 模块 | 已实现内容 | 证据 |
|---|---|---|
| 资料导入 | PDF/DOCX/MD/TXT/网页/arXiv/图片；版面感知重抽、PUA 可见占位、解析质量警告 | `router_documents.py`、`services/parsing.py`、`pdf_layout.py`、`pdf_quality.py`；chunks 中 `pdf_layout` 27 段、`ocr_fallback` 35 段、6 份文档带警告（DB 查询） |
| 带出处问答 | 多轮对话 + `[1]/[W1]` 引用 + SSE 流式 + 研究助理 | `router_chat.py:190–266`；`acceptance_e2e` 对话 SSE PASS（QA §3.1） |
| 知识点/掌握度 | 六档枚举、证据门禁、一次只升一档、待校准标记 | B1 提交 `88a7e71`；`tests/test_b1_evidence.py`（14 项）+ `test_b1_checkpoint_cache.py`（7 项）；截图 `docs/audit/b1-knowledge-cartoon.png` |
| 讲解 | 三档 depth × 四 style、checkpoint、类比、mermaid 图示 | 1.16–1.20 日志；`services/teaching.py`；`tests/test_teaching_v2.py`（453 行） |
| 教学会话 | 诊断→讲解→检查→练习→纠错→变式→归纳→复测；rubric 冻结、三锚点、三级提示、揭示门禁、中断恢复 | 1.20 日志 §1–2；`services/session_machine.py`；`TeachingSessionPage.tsx`；⚠️ 创建接口 502（见 §7） |
| 练习判分 | 单选/判断/简答、三锚点判分、变式、防抄题 | 7 套自测 / 34 题（DB）；`services/quiz.py`、`answer_key.py` |
| 错题复习 | SRS 阶梯 (1,3,7,14,30)、日配额 10、答错自动排 3 天复测 | `services/srs.py:9`；4 条到期（DB） |
| 课程 | 一份资料生成 4–8 课时，逐课上课/判分/进度 | 实有 7 门 × 4 课时（DB）；`router_courses.py` |
| 今日任务/学情 | 下一步建议、本周学情、周报、学习报告 PDF | 1.14/1.15/1.18 日志；`learning_report.py`、`insights.py` |
| 英语 | 单词本 20 词 + 写作批改 | `router_words.py`、`router_writing.py` |
| 论文 | 分析与 2–5 篇六字段对比 | `router_papers.py`；QA 因数据为空 SKIP |
| 视觉与端 | 五套皮肤、26 页/27 路由、73 个组件、PWA manifest、移动端样式 | `frontend/src/theme.ts`；`App.tsx`；`docs/screenshots/`（23 张，含 beta110/18/19、mobile.jpg） |
| 搜索/归档 | 全局搜索、学科归档（后台任务） | `router_search.py`、`archive.py`；acceptance 归档 PASS |

**设计未实现（与"已实现"严格区分）**：

- **页级索引**（PDF 页 → 单元）：无 `page_index` 表（`grep -rn page_index backend/app` 0 命中），仅有片段定位 `p.N`；B3 施工单 `docs/tasks/T42_b3_page_index.md` 只是设计。
- **错题三态 / 每日任务理由链**：B2，施工单 `T41_b2_mistake_states.md` 已写，代码未实现（`STATUS.md` §七 待办）。
- **课程报告**（目录→分章要点→300 字总结 + 引文语义校验）：B4，`router_courses.py` 无 report 端点。
- **复盘图、记忆卡阶梯、强制看课配对**：协商结论明示后置或不搬（`docs/audit/plugin-adoption-plan.md` §一）。
- **六档迁移落库**：代码已提交，但运行库仍是旧五级标签（初步理解 4 / 基本掌握 5 / 熟练掌握 3 / 未接触 134），`knowledge_evidence` 为 0 行（DB 查询）→ 需重启或调 `/api/knowledge/recompute` 才生效；是否已执行「待核」。

## 4. 技术架构

**前端**：React 18.3.1 + TS 5.7.2 + Vite 6.0.5 + Tailwind 3.4.17（`frontend/package.json`）；26 页面、27 条路由（含通配）、73 个组件；五套皮肤（纸墨/晴日/夜幕/薄雾/卡通）只换 CSS 变量、布局统一（`theme.ts`、`index.css` 的 `[data-theme]`）；SSE 用 `fetch` + `ReadableStream` 手写帧解析（`api/client.ts:253–289`）；KaTeX 0.16.47 + remark-math/rehype-katex，mermaid 13.0.0-alpha.2。

**后端**：FastAPI 0.115.6 + SQLAlchemy 2.0.36 + Pydantic 2.10.4（`backend/requirements.txt`）；32 个路由模块、55 个服务模块；SQLite WAL + 外键（`db.py:96–97`）；后台归档任务用**行级租约 + 心跳线程 + 过期回收**（`archive.py:43–69、87`），另有幂等与限额机制。

**数据/检索**：不用 Chroma 等外部向量库；向量以 float32 BLOB 存在 `chunks` 行内（809/809 已写入），检索 = FTS5 BM25 + 向量余弦 + RRF 融合（k=60，`retrieval.py:86–129`）；语义检索依赖 `fastembed` + `BAAI/bge-small-zh-v1.5`，装不上自动退化为纯 FTS5（`embeddings.py`），属可选增强。

**模型**：DeepSeek（OpenAI 兼容 SDK，`api.deepseek.com`、`deepseek-chat`、60s 超时、外层 3 次尝试，`llm.py`）；Tavily 联网检索（`websearch.py:38–44`）；RapidOCR onnxruntime 1.4.4 本地 OCR（`ocr.py:24–26`）。

**Agent 协作**：Lead（DSH）+ Codex CLI + DSH 子代理。分工按 `AGENTS.md` §二：架构与大规模实现→Codex，并行数据整理→子代理，验收/发版→Lead；约束"同一文件同时只允许一个执行者"，共享文件（App.tsx/Sidebar/schemas/models）由 Lead 串行接线（§四）；协商走 agent-collaboration 桥接（超时 600s，`STATUS.md` §八），结论落 `.agent-collab/*.json`（7 份）；过程日志 `logs/codex_*.log` 共 115 份。

## 5. 关键数据流

**文字**：导入 → 解析（pdfplumber 取字 + `pdf_layout` 版面重建，`pdf_quality` 检测符号缺失/竖排/PUA，必要时整页 OCR 回填并标 `ocr_fallback`）→ 分页（locator `p.N`）→ 分块（固定 80 字重叠 + 结构化节号）→ 向量化 → 入 `chunks` 与 `chunk_fts` → 检索（BM25 + 余弦 + RRF）→ 讲解/出题 → 作答判分 → 证据（独立正确/提示/看答案）→ 六档掌握度 → 复习调度 → 今日任务/学情建议。

```mermaid
flowchart LR
  A[导入资料<br/>PDF/网页/图片] --> B[解析与分页<br/>pdf_layout + 质量检测]
  B -->|符号缺失/版面破碎| B2[整页 OCR 回填<br/>标记 ocr_fallback]
  B --> C[分块<br/>80 字重叠 + 节号]
  B2 --> C
  C --> D[向量化<br/>bge-small-zh → BLOB]
  D --> E[(chunks + FTS5)]
  E --> F[检索<br/>BM25 + 向量 + RRF]
  F --> G[讲解/出题<br/>三档 × 四风格 + checkpoint]
  G --> H[作答与判分<br/>quiz + answer_key]
  H --> I[证据<br/>独立/提示/看答案]
  I --> J[六档掌握度<br/>1/2/3 条 + 24h 间隔]
  J --> K[复习调度<br/>1/3/7/14/30]
  J --> L[今日任务/学情]
  K --> L
  L --> G
```

## 6. 技术难点与解法

**① 数学 PDF 抽取**：审计实测根号 **100% 丢失**（文本层无 `√` 字形）、第二章 **40%** 与答案文档 **44–59%** 的行为 1–2 字竖排、分式上下行错位致 8 个小问中 5 个答案值"消失"（`textbook-ingest-quality.md` §2.2）。T38 解法（Beta 1.10 落地）：字符聚类重建行、60% 水平重叠 + 行距阈值合并竖排、上下标包裹、`stacked` 分式、PUA 可见占位、符号完整性检测触发整页 OCR 回填、节号归一化；修复后根号 0→**71**、短行 39.2%→**3.5%**、1.5 节答案值恢复、"1.3 节第 1 题"检索由假阴性转为 3 条 section 1.3 引用（1.10 日志 §4）。**但**当前 809 段中仅 27 段标 `pdf_layout`、35 段 `ocr_fallback`，其余 747 段来源为空（早期入库），是否都已走新版面管线「待核」。

**② 讲解质量与防剧透**：checkpoint 响应只返回 `id/after_paragraph/prompt/hint`，参考要点 `expect` 仅服务端（1.17 日志）；"看过答案/用过提示"记为辅助、不算独立（`session_machine.py` 的 `hint_level`、`was_revealed`）；提示分三级、答错不揭示。五指标实测：非送分题 97.3%、证据驱动反馈 100% 达标，但泄露率 28.8%（17/59，属"正确选项全文"子串误报）、理解区分率 88.9%、会话轨迹 0/3 未达标（QA §3.2）。

**③ SSE 流式与上下文**：事件分 `stage/delta/citations/meta/done/error`（`router_chat.py:210–241`），前端逐帧解析并渲染引用；上下文用固定字符预算（`MAX_CHARS=300`）按字段均分，避免长题干挤掉正确答案（`chat_context.py:52–53`）。断线重连与并发写库未做端到端验证「待核」。

**④ SRS 调度**：阶梯 (1,3,7,14,30)、日配额 10、按学科分组、答对升级/答错重置；与掌握度**分账**（复习不进证据门禁）。

**⑤ 六档证据门禁**：只有 `quiz/photo` 且独立正确、未用提示、未看答案的作答计数；1 条→能独立做，≥2 条且跨 24h→熟练稳定，≥3 条 + 当堂讲解→能讲明白；旧流水缺独立性字段则留 NULL、标"待校准"，不伪造（`knowledge_evidence.py:37–56`）。这是"自评不算会做"铁律的代码化。

**⑥ 多智能体分工与冲突**：文件边界派单 + 共享文件 Lead 串行 + 协商最多 3 轮并落档（`AGENTS.md` §四–五）。实际暴露的问题：QA 窗口与 B1 并行改动重叠，导致"运行进程 ≠ 工作区代码"，结论只能对 12:02 启动的进程负责（QA §1、P2）。

## 7. 工程质量

- **测试**：`tests/` 下 71 个 `test_*.py` + 18 个 `.cjs` 前端渲染/浏览器测试，1028 个 test 函数；参数化后基线 **2110 passed**（`STATUS.md` §三，2026-11-12 00:00）；B1 提交自报 **2178 passed**（`88a7e71`）。当前工作区有未提交的 P0 修复（`session_machine.py`、前端 `api/client.ts`/`types.ts` 及其测试），全量基线「待核」。
- **构建/验收**：`npm run build` = `tsc --noEmit && vite build`（`package.json`）；`acceptance_e2e` 9 PASS / 0 FAIL / 2 SKIP（QA §3.1）；前端 4 个关键页 0 console error（QA §3.8）。
- **留档**：宪章 + 状态看板 + 3 份检查点 + 21 份版本开发日志 + API/DEVNOTES；`docs/` 共 108 份 md / 14,116 行（`ls docs/checkpoints`、`ls docs/AI-learner-Beta*.md`、`find docs -name "*.md" | wc -l`），压缩上下文后有固定恢复顺序（`CHARTER.md` §七）。
- **已知问题（诚实清单）**：① 教学会话创建 4/4 返回 502（P0，Codex 修复进行中，未提交，结论待复测）；② 教学感评测 3/5 指标未达标；③ 缓存命中曾不校验 checkpoints（Codex 发现，B1 已加校验，运行时未复验）；④ 知识点粒度不齐；⑤ 手机/PWA 无真机验证；⑥ 服务手动启动、备份手动脚本；⑦ 1GB 材料库不进 git；⑧ 文档口径漂移：README 停在 Beta 1.12、SRS 写 1/3/7/15/30 而代码为 1/3/7/14/30，测试数 2077/2110/2178 三个版本并存。
## 8. 局限与未完成

- **页级索引与五步课骨架**（B3）、**课程报告与复盘图**（B4）、**错题三态与任务理由链**（B2）：均只有施工单，未实施。
- **部署**：无 Docker/CI、无安装包，靠 `start.bat` 与手动 uvicorn（仓库无 `.github/`、`Dockerfile`）；无开机自启与定时备份。
- **单用户单机**：无账号、云端、多端同步（`CHARTER.md` §八明确 S3 前不做）；手机端仅 PWA 壳与一张 `mobile.jpg`，未真机验证。
- **效果样本小**：48 份资料 / 809 片段 / 146 知识点，均为个人真实资料；性能数字（片段查询 630µs→447µs，1.19 日志）只代表本机小库，缺规模与并发验证。
- **评测口径不足**：教学感评测混合缓存与新生成、泄露率指标存在子串误报，尚不能作为发版硬门禁。

## 9. 个人贡献界定（按事实）

- **用户主导**：初衷与定位、八条铁律、关键设计决策（服务端状态机、SRS v2、五套皮肤 token 化、六档门禁）（`PROJECT-CHARTER.md` §一/四/六）；优先级与开工顺序（`STATUS.md` §七、`AGENTS.md` §七）；每批验收与发版指令（`STATUS.md` §一"用户要求暂停"、检查点 2026-11-12）；真实资料与数据（48 份、146 知识点、材料库 126 文件）。
- **AI 代理实现**：Codex CLI 承担大规模后端/架构/评审（115 份 `logs/codex_*.log`、`docs/audit/teaching-design.md`、插件机制评审）；DSH 子代理承担可并行的数据整理、审校、前端接线（`STATUS.md` §五"子代理完成"）；Lead 负责任务拆解、文件边界、联调、验收与提交（`AGENTS.md` §一–四）。
- **归属说明**：118 次提交作者统一为 `lead <lead@local>`（`git log --format="%an"`），提交身份不区分用户与代理，单看 git 无法量化"手写代码比例"；实现归属应以派单记录、Codex 日志与开发日志为准。文档无法证实之处（如哪些产品判断由用户独立完成）**由用户自行补充**。
