# MindNook v3.9 教学能力对标规划（Astra × Sol × Neon 联合方案）

> 目标：将 MindNook 的**教学严谨度、工具验算闭环与学情连续性**推进至对标顶级工程智能体（Codex / Antigravity），同时严守 **2C2G 单 Worker（应用容器上限 1400 MiB）+ SQLite** 资源约束与零额外 LLM 成本原则。

---

## 一、核心共识：先打透一条“微积分斜率闭环”，再横向复制学科

三方联合评审一致认为，MindNook 已具备 SymPy 数学工具、受限 Python 沙盒、`WisdomDiagnosis` 五态诊断、六档理解度证据与 `MindNookViz` 交互画板底座；v3.9 不盲目铺开全学科，而是先把两件可量化验收的事做到极致：
1. **答案站得住（Verify-First）**：MindNook 给出的斜率推导、等式与题目答案，发布前经确定性规则或 `verify_math` 独立复算通过；条件不足就追问，结果冲突或 `unknown` 就暂缓发布并诚实降级。
2. **学生真学会（诊断 → 最小提示 → 换条件独立迁移）**：把有作答依据的错因接到下一次教学动作，24–72 小时后在 `LoopCard` 或交互实验台用**未见异题族**独立复测通过。

---

## 二、分期实施路线（P0 → P1 → P2）

### 阶段 0（前置并发安全与契约加固）
- **修复微检验两处实际竞态**（[wisdom_micro_checks.py](file:///D:/Projects/study-agent/backend/app/services/wisdom/wisdom_micro_checks.py#L240)、[wisdom_diagnosis.py](file:///D:/Projects/study-agent/backend/app/services/wisdom/wisdom_diagnosis.py#L342)）：
  - **提示 vs 提交并发**：在短写事务内重读状态裁定胜者，提示先落库则本次作答必标为辅助，提交先完成则提示端返回结束态。
  - **诊断推进绑定**：将 `check_id`、诊断版本、有效期与题族绑定，原子签发下一题，拒绝旧卡推进状态；判分计算放写事务外，最终提交、证据与状态推进同事务落库。

### P0 · Verify-First 发布门与可信验算感知（优先级最高）
1. **聊天解题「1 计划 + 1 验算 + 1 成稿」**：
   - 在 [agent_engine.py](file:///D:/Projects/study-agent/backend/app/services/agent/agent_engine.py#L409) 与 [agent_stream.py](file:///D:/Projects/study-agent/backend/app/services/agent/agent_stream.py#L62) 中，对明确需验算的求导、等式与固定答案题，首轮仅收集结构化候选与工具参数（进度事件照常推），验算通过后再由服务端把精确值注入成稿；普通问答维持现有流式直出。
   - **2C2G 资源护栏**：复用 [heavy_work.py](file:///D:/Projects/study-agent/backend/app/services/platform/heavy_work.py#L24) 单槽无等待准入，单轮最多 **1 次验证调用、2 次模型调用**，设 2 秒增量预算；若建课/PDF 正在占槽则优雅跳过自动验算并如实标明，超时或 `unknown` 降级为开放引导，绝不误标「已验算」。
2. **讲义自检与代码夹具发布门**：
   - [teaching.py](file:///D:/Projects/study-agent/backend/app/services/teaching/teaching.py#L235) 在现有「防直接抄讲义」检查后、缓存落盘前追加数学正确性门禁（按内容指纹缓存）；单课时生成再做内容验算，避免 [course_bootstrap.py](file:///D:/Projects/study-agent/backend/app/services/teaching/course_bootstrap.py#L314) 建课串行验全册超时。
   - 代码例程沿用 [AGENTS.md](file:///D:/Projects/study-agent/AGENTS.md#L15) 安全边界，优先使用验收夹具并在子集解释器内运行校验。
3. **前端「单行验算印章 + 极简收据」**（不破坏 P0–P2 清爽界面）：
   - 原地升级 [ChatMessageItem.tsx](file:///D:/Projects/study-agent/frontend/src/components/ChatMessageItem.tsx#L337-L405) 的 `ThinkingTrace` 摘要行：由后端结构化 `tool_trace` 驱动语义印章（`✓ 符号已验算` / `○ 验算未闭环` / `✓ 沙盒已试跑`），点击按需展开 3 行极简证明收据（输入 → SymPy/沙盒操作 → 精确结果）。

### P1 · 诊断式脚手架教学与跨会话学情注入
1. **接入错因信号与独立性防呆**：
   - 打通 [wisdom_router.py](file:///D:/Projects/study-agent/backend/app/services/wisdom/wisdom_router.py#L290) 与 [wisdom_policy.py](file:///D:/Projects/study-agent/backend/app/services/wisdom/wisdom_policy.py#L119) 中「提示后需复测」「已识别混淆且有对照原文」信号，先聚焦**“函数值与斜率混淆”**与**“斜率符号判断错误”**两类错因。
   - 锁定错因后，从授权资料选取带 `document_id` 与 `locator` 的非泄题原文短引用，再由 `LoopCard` 承接 24–72 小时后的未见异题族独立复测。
2. **「不惹人厌」的苏格拉底教学法则**（注入会话规则 + 升级 [MicroCheckCard.tsx](file:///D:/Projects/study-agent/frontend/src/components/chat/MicroCheckCard.tsx)）：
   - **每轮必给半步推进**：禁止零信息增量纯反问，只卡 1 个 10 秒内可答的最小决策点；
   - **反例优先于说教**：命中错因时用 `verify_math` / 沙盒代入极小具体反例（如 $x=0$）展示矛盾；
   - **3 级渐退提示 + 2 轮熔断**：第 1 次方向锚点 → 第 2 次半成品骨架 → 第 3 次或点「先看解法再测一题」直接给完整示例并跟一道 15 秒微迁移题；连续 2 轮未命中或用户显式急迫时立刻熔断进 `DIRECT_EXPLAIN`。
3. **有界首轮学情注入**（`<= 960` UTF-8 字节）：
   - 在 `knowledge` 域新增只读轻量投影（复用专题快照归属检查），在首轮上下文组装（[research.py](file:///D:/Projects/study-agent/backend/app/services/agent/research.py#L298)）仅注入最多 **2 个近期未解决错因 + 2 个一跳薄弱先修**，超限按优先级删整项，不重算证据。

### P2 · 跨学科交互实验台协议化与复制
1. **抽象版本化实验台协议**：
   - 从 [SlopeTransferPilotCard.tsx](file:///D:/Projects/study-agent/frontend/src/components/viz/pilot/SlopeTransferPilotCard.tsx) 与 [calculusBoard.ts](file:///D:/Projects/study-agent/frontend/src/components/viz/pilot/calculusBoard.ts) 抽离 `InteractiveTransferLabCard` + `{template_id, version, params}` 严格白名单调度。
   - 补齐两项关键教学体验：**Step 1→2 预测 vs 实测冲突对照条**（显式触发认知顿悟），以及 **`phase="transfer"` 隐藏实时读数防抄答案模式**（提交后切 `review` 用动画定位复盘）。
2. **按验证节奏扩学科**：
   - 先用物理单位换算（复用 [wisdom_grader.py](file:///D:/Projects/study-agent/backend/app/services/wisdom/wisdom_grader.py)）和 **二项/正态分布实验台**（`prob_dist_lab`）验证同一条链路，再扩展 **算法与数据结构步进**（`algo_stepper`）与 **力学/电路矢量实验台**（`physics_vector_circuit`）。

---

## 三、可量化验收门槛（v3.9 发布门禁）

| 验收维度 | 指标与建议门槛 |
|---|---|
| **答案可靠性** | 冻结 100 道人工盲测题（80 道支持范围 + 20 道歧义/边界/不可导）。支持题中结论、关键等式与题钥均正确 **≥ 95%**（弃答计入分母）；边界题误标「已验证」 **0 次**，流式提前泄答 **0 次**。 |
| **教学有效性** | 前测做错学生随机对照：24–72 小时后**首次、无提示、未见异题族独立通过率**相比 v3.8 提升目标 **+10 个百分点**（同时单列复测到达率与区间）。 |
| **2C2G 资源稳定性** | 1400 MiB 容器上限下混跑建课、PDF 与并发聊天教学请求：含答案首段 P95 增量 **≤ 2 秒**，OOM **0 次**，默认路径新增 LLM 请求 **0 次**，并发提示与重试零重复记证据。 |

---

## 四、实施留档（2026-12-11）

- **阶段 0（并发安全与契约加固）**：完成微检验提示/提交短写事务裁定与诊断版本绑定，`check_id`、证据写入与状态推进同事务落库。
- **P0（Verify-First + 前端单行验算印章 + 静态 SVG 渲染修复）**：
  - 聊天支持「1 计划 + 1 验算 + 1 成稿」（2 秒增量预算、降级开放引导），讲义数学题钥按指纹复用校验结果；
  - 前端 `ThinkingTrace` 展示单行验算印章（`✓ 符号已验算` / `○ 验算未闭环` / `✓ 沙盒已试跑`）与按需展开的 3 行极简收据；
  - 修复模型在正文直接输出裸 `<svg ...>...</svg>` 或 ```` ```svg ```` 围栏被转义为纯文本的问题，统一提升为沙盒隔离渲染卡片。
- **P1（诊断式脚手架与首轮有界学情/记忆自动注入）**：
  - 修复新会话首轮无法读取智慧库/记忆库与个人档案的问题：普通模式与智慧库简报均在 `<= 960` UTF-8 字节预算内注入档案目标/偏好、在学课程与近期活跃记忆，并放开自然语言学情自述边界；
  - 打通 `confused_pair_identified` / `needs_post_help_verify` 路由信号与 `MicroCheckCard` 3 级渐退提示。
- **P2（跨学科交互实验台协议化与模板扩展）**：
  - 切线斜率画板补齐「预测 vs 实测对照条」及 `phase="transfer"` 实时读数隐藏防抄模式；
  - 新增 `prob_dist_lab`（二项/正态分布）与 `physics_vector_circuit`（力学/电路矢量合成）离线实验台模板。
