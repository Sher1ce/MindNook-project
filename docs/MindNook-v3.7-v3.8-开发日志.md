# MindNook v3.7 ～ v3.8 开发日志与架构档案

> 仓库：`D:\Projects\study-agent` · 线上：`https://mindnook.cn` · 架构：`FastAPI + React18/TS + SQLite + LangGraph`（2C2G 单 Worker 容器）
> 本文档持续记录每次版本迭代、验收门禁证据、架构决策与下一阶段路线。

---

## 一、已提交并部署上线的里程碑（`main` 分支）

| Commit | 里程碑 | 核心交付内容 |
|---|---|---|
| `717ef0d` | **v3.6-M2 基线** | 零资料两阶段并行课程生成、120s 超时保护、`lesson_refiner.py` 单课精修、课时微测验写证据、交互画板报错回传、内置 `web_search` 与 `[W1]` 溯源、`post_codex_gate.py` / `deploy_cloud.py` 门禁与发布脚本 |
| `f0a98ee` | **Wave 4（v3.7）** | 首页「今日 3 分钟复习」卡片（`QuickReviewCard.tsx` + `quick_review.py`）、上传资料自动归类与课程/章节推荐（`document_ingest.py`）、2C2G 并发信号量护栏（`heavy_work.py`）与每日只读 SQLite 安全备份（`backup_sqlite_daily.py`，保留 7 天） |
| `b777494` | **混合搜索与反爬架构强化** | 拆分搜索源与抓取层（`web_search_sources.py` / `websearch.py` / `research_web.py`）；学术与权威查询并行融合 Tavily 与本地公开源（Wikipedia / arXiv / Crossref）；Tavily 异常自动回退；优先抓取公开权威域，遇到 WAF/JS 挑战在预算内调用 Tavily Extract，失败再降级摘要；保留逐跳 SSRF 与非压缩安全校验 |
| `739fd3a` & `5797deb` | **RAG 升级与课程证据校验** | 新增离线 RAG 黄金评测集（`tests/test_rag_eval.py`，Recall@3 / Context Precision@3 / MRR@3 = 1.00）；用户级 SHA-256 入库去重并修复仅开 FTS5 重索引 `TypeError`；移除课程超时静默落库通用占位骨架，接入 `course_evidence.py` 逐课证据与结构校验；跳过无标题/无章节片段无效父窗口查询 |
| `532a72a` | **视觉复用与超大 PDF 拆卷** | 未显式配 `VISION_MODEL` 时自动复用 DeepSeek V4.1 等多模态主 Key/模型识图与弱页补识（`ocr_vision.py` / `document_repair.py`）；新增可插拔页面转写适配器 `ocr_transcription.py`；新增 `inspect-upload` 与 `upload-split`（支持最大 50MB/600 页按 50 页拆卷后台入库）及前端预警弹窗 `LargeUploadDialog.tsx` |

---

## 二、当前工作区已验证待提交的升级（P1/P2 工作流 + 交互动画引擎）

### 1. 后端工作流与模板升级（已同步更新 `docs/AI-learner-Beta1.23-开发日志.md` 与 `docs/project-brain/AI_WORKFLOWS.md`）
- **P1-1 首轮正文实时透传**：拆分出 `backend/app/services/agent/agent_stream.py`（登记至 `docs/ARCHITECTURE.md`），区分首轮正文流与工具帧；纯正文即时透传（通过考试锁与可视化围栏守卫），若供应商在开启正文后追加工具帧则中断并原子回滚。
- **P1-2 提示词冲突清理**：清理 `prompts.py` 与 `agent_engine.py` 关于 `[通用]` 标签的冲突；求导/极值题优先引导调用 `verify_math` 验算。
- **P1-3 沙盒试错优化**：`ai_tool_code.py` / `ai_tool_docs.py` 明确受控有界循环语法、步数/时间上限与报错改写提示。
- **P1-4 请求内密钥缓存**：`user_llm_secrets.py` 引入请求级缓存（`RequestLLMOverride`），认证请求复用查询与解密结果，消除多余 SQLite 查询并恢复 `test_backend_p1_extra.py` 全绿。
- **P2-1 搜索与改写时限收敛**：`research.py` / `research_web.py` 改写单次上限 2.5 秒、多次预搜索共用 8 秒；支持快模型配置分流。
- **P2-2 动画模板库扩充**：拆出 `backend/app/services/agent/viz_template_extra.py`（登记至 `docs/ARCHITECTURE.md`），新增梯度下降等高线、排序对比、切线与黎曼和三大高交互模板，并更新 `viz_verifier.py` 校验。

### 2. 前端画板宿主引擎与主题皮肤（`AGY` 实现）
- 新增 [vizHostRuntime.ts](file:///D:/Projects/study-agent/frontend/src/components/vizHostRuntime.ts) 与重构 [InteractiveCanvasCard.tsx](file:///D:/Projects/study-agent/frontend/src/components/InteractiveCanvasCard.tsx)：
  - 统一 `.card / .mn-card`、`.controls`、`.param-group`、`.btn`、`.slider`、`.num-input`、`.seg`、`.badge`、`.stage`、`.legend`、`.step-note`、`.code-pane` 皮肤样式，补齐 `--bg`、`--accent-soft`、`--warn`、`--positive`、`--negative` 变量透传。
  - 提供 `window.MindNookViz.createPlayer`（dt 帧率无关 + `prefers-reduced-motion`）、`springTo`、`bindDrag`、`bindHover`、`setupCanvas` 及 `postMessage` 实时切换主题（不丢失运行中动画状态）。
  - 390px 移动端常驻画板工具栏，新增“出题检验”联动按钮。

### 3. 门禁与回归证据（2026-12-10）
- 统一门禁 `post_codex_gate.py --frontend`：`lines`（全部 `<= 600` 行，后端 288 个文本文件最长 600 行）、`arch`（0 错误）、`ruff`、`tsc`、`lint`、`build` 全 `[PASS]`；核心门禁 **168 passed**，含扩展回归共 **333 项通过**。

---

## 三、v3.8 架构与产品方向讨论（Astra 只读评审结论）

- **核心焦点**：「昨天靠提示才会的题，今天换个条件，学生能不能独立做对？」
- **P0 闭环打通**：
  1. 首页「今日 3 分钟复习」与「今日任务」消费同一份到期义务与完成回执，答完同步消项并给出下一步建议（不止展示 `grade.correct`）。
  2. 挑 1 门课、2 类可可靠判定错因打通「找出错在哪一步 → 看一段原文 → 到期换条件再做」，避免一次算错写成长期弱点；同时拉齐 `retention.py` 模型判分与 `knowledge_evidence.py` 六档证据的语义。
- **P1 交互迁移**：`MindNookViz` 试水「先预测 → 操纵图 → 换条件迁移题」；RAG 评测从检索向“论断支持度与拒答”扩展。
- **2C2G 技术债收口**：
  1. 跨入口作答沿用同一原始作答引用与去重键，严防提示后答对记成独立掌握；
  2. 优化 `quick_review.py`（满 3 题提前返回，避免全量拉取活跃记忆在 Python 排序）与 `HomePage.tsx` 并发轻请求；
  3. 严守掌握度唯一写入入口与域边界。

---

## 四、前端与动画美化升级方案（Claude Sonnet 5.5 规划中）

> 待 `Claude Sonnet 5.5` 返回后补充完整组件设计、动效规范与实施排期。
