# S2 技术规格书：AI-First 自主工具调用 Agent 引擎

> 状态：正式立项（2026-11-22）
> 主力架构与后端实现：Codex（`sol`）｜ Leader 统筹、验收与前端集成：Gemini ｜ UI 轻量评审：Claude（`Sonnet 5.5`）
> 最低模型基线：`DeepSeek v4.1 flash`（原生 `tools` / `tool_calls` 协议）

## 1. 核心产品哲学（AI-First，而非功能孤岛）

1. **能力内聚在 Agent 内部（单一业务内核，防屎山）**：Agent 通过后端算法机制、正交工具库与 S1 智慧库，在当前对话引擎内直接完成多步推理、资料目录与段落精读、符号数学验算、对话内错题重测/判分与笔记/复习卡草稿沉淀。**工具层只做现有核心业务服务的薄包装，严禁另写平行业务逻辑；绝不靠“跳页”替代 Agent 自身解决问题的能力。**
2. **前端页面是人类的视觉便利工作台（交互形态分工）**：智慧库、巩固自测、英语单词写作、课程讲义、学习档案、掌握热力图等页面，只承载“高密度可视化、长篇系统阅读、沉浸式刷卡/整卷考试”等非对话态视觉便利。会话上方的 **Codex 风格悬浮建议条** 宁缺毋滥——在对话内已闭环完成的任务不弹无意义跳转，仅在适合进入专用工作台时提供可选直达入口，且数据状态与当前对话完全互通。
3. **S1「智慧库」是一切的核心（不能高估常驻主 Agent 自身能力）**：大模型的上下文窗口与单轮推理能力天然有限，不能指望常驻主 Agent“靠自己脑子记住一切并始终做对教学决策”。因此 **S1「智慧库」是全站真正的确定性核心（海马体与前额叶）**——由纯函数与持久证据外置维护学习者画像、子技能状态、跨章节 `shared_weakness` 记忆链与教学动作裁决；**S2 工具库**提供可验证的眼睛与手脚（查目录、SymPy 验算、单一业务内核）；而**重上下文深读与强权限隔离出题/判分**则留给按需唤醒的独立上下文子智能体，确保主 Agent 始终轻装上阵。全站入口（首页主对话、Q3 统一后的「问 AI」抽屉、巩固自测卡壳求助、英语作文批改、识图问错题等）均统一读取 S1 智慧库上下文并回流观测事件。
4. **产品底线不变**：严格继承 `exam_locked` 考试隔离、零泄题（`FORBIDDEN_PRIVATE_KEYS` + `kp_analysis` 剥离）、掌握度仅由 `knowledge_evidence` 可重放证据写入、AI 不静默覆盖原文或正式数据。

---

## 2. 引擎预算与防死循环策略（重体验、不死板）

- `MAX_AGENT_STEPS` 默认 **`6` 轮工具规划**（支持通过配置/环境变量调整，预留最终总结轮），支持单轮多工具并行调用，单回合总工具调用上限 `12` 次。
- **智能早停优先于死板截断**：模型拿到足够信息后会自然停止调用进入总结；后端仅设置三道软性安全护栏：
  1. 相同 `(tool_name, normalized_args)` 连续重复调用检测（防死循环早停并提示模型直接总结）；
  2. 统一墙钟截止时间（默认 `45s`，超限优雅降级为基于已有工具结果作答）；
  3. 注入模型上下文的工具结果总裁剪预算（`8 KiB` 级别，超长片段按相关性与页码摘要）。

---

## 3. 分批交付架构（S2-A → S2-B → S2-C）

### S2-A：ReAct 多步工具调用引擎与核心接入
- **核心文件**：`backend/app/config.py`、`backend/app/services/llm.py`、`backend/app/services/agent_engine.py`（新增）、`backend/app/services/ai_tools.py`、`backend/app/services/research.py`、`backend/app/router_chat.py`、`tests/test_s2a_agent_engine.py`。
- **能力范围**：
  - `llm.py` 新增原生 OpenAI `tools` / `tool_calls` 请求与流式/非流式解析（工具规划轮默认关闭 `thinking` 保证 DeepSeek `tool_calls` 稳定，按 `tool_call_id` 精确回填 `role: "tool"` 消息）；
  - `agent_engine.py` 封装有界多步 ReAct 循环：SSE 实时推送 `stage`（展示正在调用的工具与中文进度）、终稿阶段推送 `delta`；
  - 复用 `ai_tools.specs()` / `ai_tools.call()`，在调用、返回、落库三处复核 `exam_locked`，剥离 `FORBIDDEN_PRIVATE_KEYS` 与 `kp_analysis`，引用绑定真实 `document_id / locator`；
  - 兼容 S1 `wisdom_router` 策略状态与 `DIAGNOSE_STEP` 防泄题白名单。

### S2-B：多学科正交工具矩阵扩展与安全沙箱
- **核心文件**：`backend/requirements.txt`（新增 `sympy`）、`backend/app/services/ai_tool_docs.py`（新增）、`backend/app/services/ai_tool_math.py`（新增）、`backend/app/services/ai_tool_subjects.py`（新增）、`backend/app/services/ai_tools.py`、`tests/test_s2b_tools.py`。
- **新增工具（覆盖通用资料 + 数学 + 英语 + 计算机/论文）**：
  - `list_documents`：列出当前范围可见资料清单、学科与用途标签；
  - `list_courses`：读取用户已有的课程、章节与讲次目录（支持关键词匹配，例如回答 TCP 时发现存在《计算机网络 · TCP 的三次握手》讲次）；
  - `get_document_outline`：读取指定资料的章节/标题/分段结构概览；
  - `read_document_section`：按资料 ID 与段落序号范围连续精读原文（排除答案类资料）；
  - `get_wisdom_status`：读取指定学科/知识点的 S1 子技能状态、5 态 CAS 诊断进度与关联记忆链；
  - `verify_math`：通过**白名单 AST 表达式树**构造 SymPy 对象（求导、积分、极限、化简、方程求解、等式比对），并在低权限隔离子进程中运行（隔绝文件与网络、限制 CPU/内存/超时即杀并返回 `unknown`），**严禁任意 `eval/exec` Python 代码执行**；
  - `grade_english_essay`（英语学科）：在对话内直接调用内置 `writing.py` 作文批改引擎，返回分项诊断、语法纠错与地道改写建议；
  - `lookup_vocab`（英语学科）：查询内置词库与用户生词本状态；
  - `get_paper_summary`（科研/跨学科）：读取已解析论文的结构化拆解要点，支持在对话内追问或跨篇对比。

### S2-C：对话内错题重测闭环与 Codex 风格顶部悬浮条
- **后端核心**：`backend/app/models/domain_chat.py`、`backend/app/db.py`、`backend/app/schemas/agent_actions.py`、`backend/app/router_review.py`、`backend/app/router_chat.py`、`backend/app/services/agent_actions.py`。
- **关键契约**：
  - `pull_mistake_drill`：返回隔离答案的 `drill{drill_id, stem, expires_at, metadata}`；
  - `grade_and_record`：按用户提交 `drill_id` 与答案确定性判分，通过 `knowledge_evidence` 原子幂等写入真实学习证据，提示与揭晓由服务端记录；
  - `save_note_or_card_draft`：仅生成笔记/记忆卡草稿，不静默覆盖正式数据；
  - `suggest_workspace_actions`：结合系统内建「全站能力自知清单」（课程学习、巩固自测/错题重测/今日任务/考试救急、英语单词写作、智慧库、掌握热力图、学习档案、资料库、识图、论文分析、多篇对比、知识包）与真实查询到的课程/讲次/节点 ID，输出 `actions{message_id, items:[{kind, target_id, route, label, reason_code}]}` 随消息落库后推送前端。
- **前端核心**：`frontend/src/components/chat/{AgentWorkspace,SessionActionBar,InChatDrillCard,AgentToolTrace}.tsx`、`frontend/src/api/client/core.ts`、`frontend/src/api/types/chat.ts`、`frontend/src/components/chat/useAgentChat.ts`。
  - 在会话顶部（紧贴导航栏下方、对话流上方，仿 Codex 顶部动作条）弹出可选建议跳转条，支持精确带参数直达（如 `/courses/:courseId/lessons/:lessonId` 直达《计算机网络 · TCP 的三次握手》）或单条忽略/收起，且数据与当前对话完全互通。
  - **代码渲染增强（计算机学科）**：在 `MarkdownAnswerBody.tsx` 中为 fenced 代码块增加**语言标签、语法高亮与右上角一键复制按钮**，对齐主流 Coding Agent 阅读与复用体验。

---

## 4. 关联待办登记：新一轮 Q3（今天不动工，纳入后续收口）

- **Q3（右侧「问 AI」抽屉与主对话引擎及智慧库统一）**：
  - 现状：课程等页面右侧「问 AI（Ctrl K）」目前走独立的 `/api/assistant/ask` + 旧 `TUTOR_SYSTEM` 模板，既不走 S1 智慧库与 S2 Agent 引擎，也不会自动在首页「最近对话」生成同步会话。
  - 目标：统一接入主对话引擎（`agent_engine` + S1 智慧库），在课程/题目等页面通过「问 AI」提问时自动在首页创建带页面上下文的会话（如 `课程 · 集合与函数`），上下文与学习证据全面纳入智慧库并在左侧「最近对话」同步可见。
