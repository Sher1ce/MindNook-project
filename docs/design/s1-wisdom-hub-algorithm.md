# S1 智慧库核心算法与后端工程规格书

> **联合定稿**：Gemini 4 Neon（Leader） × Codex `gpt-6.2-sol`（代码摸底与表结构验证） × Codex `gpt-6.2-astra`（核心算法精炼与边界复算）  
> **基准提交**：`34eff05`（已验证现有模块调用链与内存 SQLite DDL 兼容性，本规格书作为 S1-A / S1-B 编码实施蓝图）  
> **核心使命**：把过去高成本的一对一私教与定制教学团队，通过 Agent 机制低成本转化为 **「让 AI 教人，同时让 AI 学习人」** 的个性化教学决策层。

---

## 一、定位与双层融合架构

### 1.1 「三库合二为一」与职责边界

1. **资料库（Library，原始投喂与保真层）**：保留为经过 AI 审查、去重与勘误后的原始资料箱，继续负责文档解析、切片（Chunk）、引用锚点与版本管理，不退化。
2. **智慧库（AI 认知大脑 · 可追溯的教学决策层）**：将原孤立的「记忆库」与「AI 对资料/对话的知识消化」合二为一。它**首要服务于 AI Agent 自身决策与调用**（同时提供人类可检阅的学科脉络视图，并作为笔记整理的骨架与重点依据）。
3. **与既有掌握度证据的关系**：知识点六档掌握度（未学 → 见过 → 能跟做 → 能独立做 → 较稳定 → 扎实）仍由 `knowledge_evidence.py` 作为唯一写入口和权威裁定；S1 在其下方建立**子技能（Sub-skill）细粒度操作状态与修复/探索双队列调度**，两者通过 `evidence_id` 与 `source_ref` 严格追溯对照。

### 1.2 双层融合数据模型

- **客观知识层（AI 消化资料与学科脉络）**：
  - `document_profiles`：记录资料教学角色（`midterm_exam` / `final_exam` / `lecture` / `exercise` / `summary` / `unknown`）、考试阶段（`midterm` / `final` / `general` / `unknown`）、用户上传或对话绑定备注（如「这是我们历年的高数半期习题」）、覆盖考点画像。
  - `wisdom_nodes`（**线性主干**）：每学科常规 10–25 个稳定专题节点（短讲义允许 1–3 个），基于 `Chapter` 归属与 `knowledge_prerequisites.py` 反向拓扑序生成（先修在前），禁止全铺开退化回资料库。
  - `wisdom_links`（**从线性主干延伸出的网状记忆链**）：`prerequisite` / `shared_weakness` / `contrast` / `exam_combo` 等关联边，使跨章节共性薄弱点（如「换元与对数变形简化」）将「洛必达法则」与「不定积分换元法」贯通。
- **主观学情层（AI 学习用户）**：
  - 升级复用 `learner_memories`（`core`, `subject`, `chapter`, `event` 四层），关联 `wisdom_node_id` 与 `sub_skill_id`，引入 `memory_kind`（`legacy` / `wisdom_chapter` / `failure_mode`）及加急字段 `urgency`（`normal` / `urgent`）与 `urgent_until`。
  - **细粒度根因要求**：严禁停留在「洛必达法则掌握不好」一类粗标签，必须拆分为「正向可测子技能 + 触发条件 + 特异错误签名」（如子技能为「把变指数幂改写成可处理的等价式」，条件 `1^∞`，错误签名为「直接套用商的求导法则或取对数后丢失指数因子」）。

---

## 二、任意学科冷启动：两级自进化子技能体系

面向大学生任意课程（高数、线代、物理、计组、英语及用户自传讲义），不依赖人工预写全部词表，采用**「一级线性主干（学科展示与检索骨架）+ 二级学科内跨章复用子技能（正向能力命名、错误签名独立存储）」**：

> **关键设计原则**：合法替代解法必须判通过。例如面对 $1^\infty$ 型极限，学生若用等价无穷小 $e^{g\ln f}$ 或常规泰勒展开正确变形，同样应当通过；仅凭「没先手动写 $\ln y$」判错会让系统学出虚假盲点。

| 演化阶段 | 可执行规则与准入/退场约束 |
|---|---|
| **1. Seeded（冷启动种子）** | 复用既有 `Chapter`、`KnowledgePoint`、题目和资料定位；预置少量跨学科通用操作类型（`识别条件`、`选择表示`、`执行变换`、`解释关系`、`引用依据`），结合资料切片填入具体对象、条件与可观察产物。导入资料即建技能，学生初始能力统一为 `unobserved`。 |
| **2. Candidate（结构化候选收集）** | 每个原始事件（对话/错题/自评）最多提取 2 条候选。LLM 仅按受限 Schema 填写 `(operation, object, condition, observable_output, error_signature, source_id, locator)`。「计算不熟」「概念不清」等无法设计区分题的宽泛表达只写入观察记录，不进入可测技能。 |
| **3. Cluster / Merge（确定性防碎片合并）** | 在同一 `(user_id, subject_id, operation)` 内，用规范键与字符二元组倒排召回 Top-5 候选。规范化时统一空白、批准术语别名与变量占位符，但**严禁剥离负号 `−`、指数、单位、否定词、量词与定义域**。相似度定义：<br>$$s = 0.4\,J_{\text{对象}} + 0.3\,J_{\text{条件}} + 0.3\,J_{\text{作答特征}}$$<br>（$J$ 为规范词元 Jaccard，未知字段不计匹配）。**自动合并**必须同时满足：判分契约一致、无适用条件冲突，且与目标簇内**所有现有成员**均满足 $s \ge 0.88$（严禁 $A\approx B, B\approx C \Rightarrow A=C$ 传递合并）。$s \in [0.70, 0.88)$ 仅挂载为候选别名。合并保留旧 ID、别名映射与版本号，支持撤销回放。 |
| **4. Promoted（晋升为可计分受控技能）** | 须同时满足：① 至少 **3 个去重独立来源**，且覆盖至少 **2 个独立题族或材料位置**（同题改数字、教材复制、同一会话重复总结各自仅计 1 个来源）；② 拥有可复用的冻结判分契约；③ 通过「一正例、一典型错例、一合法替代解法或应弃判边界」3 样例回放。容量限制：每节点最多 **12 个活跃候选**，每周最多晋升 **2 个**，连续 30 天无新增支持的候选自动归档。历史自述或整题错不会随晋升追溯改分，只有出题时冻结的 `direct` 绑定可改变技能分。 |

---

## 三、对话优先的可验证闭环：对话微检验（Dialogue-Native Micro-Check）

针对「Agent 重对话交互、学生不一定频繁去刷正式题库」的场景，在首页对话中内嵌轻量单步微检验，使其既能真正学会「只聊不刷题」用户的卡点与局部突破，又不被聊天吹水污染长期掌握度：

### 3.1 事务契约

- **出题冻结**：下发微检验时，后端同事务写入私有记录，冻结 `check_id, user_id, session_id, knowledge_point_id, direct_subskill_id, family_id, prompt_version, private_grading_contract, expires_at`；**下发给前端与对话气泡的公开载荷严禁包含标准答案、判分锚点与私有解析**。
- **提交与裁判**：客户端提交 `check_id + raw_answer + idempotency_key`。服务端核验归属、有效期、提示与揭示流水以及首答唯一性后，返回 `pass` / `signature_error` / `other_wrong` / `abstain`（空答、无法解析、存在未覆盖的合理替代解法统一弃判 `abstain`；学生可随时跳过或要求直接讲解）。

### 3.2 分层证据权重 $q_i$ 与防刷封顶

| 证据输入来源 | 基础权重 $q_i$ | 资格与限制说明 |
|---|---:|---|
| 正式测验/拍照判分中独立、已判分且唯一直接绑定该技能的作答 | **1.00** | 完整支持正负证据与跨时迁移晋升 `solid`；综合大题仅知总分时不得盲目归因到子步骤。 |
| 对话微检验无提示首答：一步表达式、数值+单位、有限结构或唯一出处材料答案（本地确定性解析/规则判分通过校验） | **0.50** | 支持验证局部通过；命中预先登记的特异错误签名时支持根因诊断。 |
| 对话微检验无提示首答：$\ge 4$ 个有区分度选项的冻结诊断选择题 | **0.25** | 仅用于引导下一步探测与优先级调整；**仅凭选择题结果不锁定根因**；自报蒙猜计 `0`。 |
| 自述困惑、普通聊天总结、无受控规则的纯 LLM 开放式打分、已获提示或已看同族解法、重复提交 | **0.00** | 可调整教法或记为「在帮助下完成」；严禁篡改能力状态。 |

- **防刷上限**：每道微检验仅首次有效提交计分，同一 `family_id` 在一个诊断周期内只贡献 1 次；每技能每 UTC 日最多采纳 2 个不同题族的微检验；时间衰减后，**所有微检验对某技能的正负有效权重之和封顶 `2.0`**（超额按比例同缩），防止单次高密度对话把后验推向极端。

### 3.3 子技能状态判定顺序与证据桥接

按以下优先级顺序判定子技能实时状态：
1. `blind_spot`：最近 2 次可归因独立作答来自不同题族、复现同一特异错误签名，且之后尚无同目标的独立通过（首次出错只入 `fragile` 并触发核验）。
2. `solid`：同目标至少 2 次 `direct` 绑定的正式独立通过（$q_i = 1.00$），来自不同题族且相隔 $\ge 24\text{ 小时}$，最近一次通过后无待核实新错（**微检验单独绝不可授予 `solid`**）。
3. `local_pass`：最近一次在未展示解法的新题族上独立完成目标步骤（用于承接从 `blind_spot` 转出的「这一步已独立做对一次」，并自动预约跨时复测）。
4. `fragile`：已有有效直接作答，尚未满足上述稳定/盲点边界，或存在正反冲突。
5. `unobserved`：尚无有效直接作答（若伴随用户自述困惑/急诊标记，仍立即触发帮助或短探测）。

**既有证据表兼容规则**：对话微检验写入现有 `knowledge_evidence` 时，采用 `source="lesson"` 搭配服务端新增子类型字段（`chat_micro`），避免破坏既有 SQLite `CHECK` 约束；同时**必须修改 `knowledge_evidence.py` 的六档聚合分支**，使 `chat_micro` 对父知识点最多支持「见过」，防止把单步微检验成功误判为整题「能跟做」。

---

## 四、核心数学模型：双队列调度、无人工似然表探测与自动跨章发现

### 4.1 衰减加权 Beta 后验与三队列解耦

保留 45 天半衰期衰减，设合格直接作答按前述规则完成上限缩放后的有效权重为 $w_i = q_i \cdot 2^{-d_i/45}$（$d_i$ 为距今 UTC 天数），二元结果 $y_i \in \{0,1\}$：

$$a = 1 + \sum_i w_i y_i, \qquad b = 1 + \sum_i w_i (1 - y_i), \qquad \theta \sim \mathrm{Beta}(a, b)$$

引入来源重要度基数 $I \in \{0.4\text{（普通资料）},\, 0.7\text{（教学目标）},\, 1.0\text{（明确考纲/半期重点）}\}$，结合已核实主观自述强度 $M \in [0,1]$ 与到期自动清零的急诊权重 $U = 2^{-\text{age}/3} \cdot \mathbf{1}[\text{未到期}]$ 构成有效重要度：

$$I_{\text{eff}} = I \cdot (1 + 0.1 M + 0.2 U)$$

> **$M/U$ 隔离原则**：$M$ 与 $U$ 只改变调度优先级与探测时机，绝不伪造或直接篡改技能能力状态；所有权重/分数仅供内部排序使用，严禁在 UI 直接展示为「已校准真实准确率」。

将「修哪里」「探哪里」「何时复测」彻底解耦为三条独立计算通道：

1. **修复队列（Repair Queue）** —— 仅近 30 天存在未闭环直接错误者准入：
   $$D = I_{\text{eff}} \cdot \Pr(\theta < 0.60)$$
2. **探索队列（Exploration Queue）** —— 优先探测重要且后验不确定性最高的未知/半熟点（归一化 Beta 后验方差，同一技能主动推荐冷却 `24h`）：
   $$X = 12\, I_{\text{eff}} \cdot \frac{a b}{(a+b)^2 (a+b+1)}$$
   （注：由于在 $\mathrm{Beta}(1,1)$ 下 $\frac{1 \times 1}{4 \times 3} = \frac{1}{12}$，系数 `12` 将最大不确定性恰好归一化到 $I_{\text{eff}}$。）
3. **复测队列（Retention Queue）** —— 沿用现有 `retention.py` 及半衰期 $H = 7 \cdot 2^{\min(3, k)}$ 天（$k$ 为最近失败后间隔 $\ge 24\text{h}$ 跨题族连续独立成功次数）**仅用于安排下次复测到期时刻**；取消原公式对 $p$ 重复乘遗忘因子 $f$ 的计算，消除无历史通过时的 `days_since_last_pass` 未定义问题。

自主教学推荐预算默认采用 **4 修复（含到期复测）: 1 探索** 混合出队，空队列自动互补。

#### 数值边界验证（$I_{\text{eff}} = 1$）

| 典型教学情形 | 原初稿 $W_e$ | 新修复分 $D$ | 新探索分 $X$ | 调度行为效果 |
|---|---:|---:|---:|---|
| 从未测过，$\mathrm{Beta}(1,1)$ | `0.350` | *不入修复队列* | **`1.000`** | 高考纲未知点顺利拿到探索机会，普通冷门未知点不会挤占修复名额 |
| 刚有 1 次权重 1 独立错误，$\mathrm{Beta}(1,2)$ | `0.475` | **`0.840`** | `0.667` | 极高优先级入修复队列进行区分核验，但不武断锁死根因 |
| 半熟波动（$p=0.70, C=0.80 \Rightarrow N=3.219$） | `0.310` | `0.281` | `0.405` | 若近 30 天有错仍参与修复，主动把高优先级让位给刚出错的盲点 |

---

### 4.2 五态诊断状态机与「零人工似然表」区分题生成

#### 触发机制（防止普通提问误入诊断）
采用**明确求诊入口 + 轻量规则打分**双保险：
- 正向信号：点击「还是不会」/ 明确求诊（`+4`）、第一人称重复掌握困惑如「学过几次仍一知半解」（`+2` + `+2`）、近期相关独立失误或蒙猜标记（`+1`）、带明确知识范围（`+1`）。
- 排除信号：纯概念询问（「洛必达法则是什么定义」）、首次接触询问、转述他人、明确否定求诊。
- 阈值：`score ≥ 4` 且具备求诊/重复卡点信号时直接进入诊断（同事务建档 `urgency="urgent"`，默认有效期 `7` 天）；边界情形先发起 1 句确认提问，普通概念提问走常态教学。

#### 五态流转：`Probe → Verify → RootCauseLock → MicroDrill → Closure`
- **零人工似然表候选区分算法（基于主动学习假设分割思想）**：
  1. 针对当前卡点保留 **2–3 个可检验假设** $h \in H$，外加开放逃生出口 `other`。题面严禁提前泄题式提示策略选择（例如要测学生是否「知道要取对数」，不能直接命令「请先取对数」，必须允许所有合法等价路线）。
  2. 基于来源材料/既有题库/参数化规则提出至多 3 道候选题 $t$，由服务端校验正例、错例与假设响应签名 $S_h(t)$ 后计算**可区分假设对比例**：
     $$J(t) = \frac{\sum_{h < k} \mathbf{1}\big[S_h(t) \cap S_k(t) = \varnothing\big]}{\binom{|H|}{2}}$$
     若任一假设签名未知则该对贡献 0；`other` 不入分母。优先选 $J(t)$ 最大且预计作答成本最低的题。
  3. 首次命中特异签名仅缩小假设集；换用独立题族验证并获第二次正向支持，方进入 **`RootCauseLock`**。若出现合法替代解法、自相矛盾、多根因缠绕或无可用区分题，**至多 2 轮区分探测**即终止收敛，给出最小帮助并记录「根因待定」开放假设。
- **状态收口与反证重开**：`MicroDrill` 必须采用**同根因、不同题族**的微练习；若学生使用提示或查看解法，该次仅记「辅助完成」。`Closure` 输出三类结案态之一：`待验证` / `已通过当场验证`（再经 $\ge 24\text{h}$ 跨题族独立作答方可标为 `resolved`）/ `已安排延迟复测`。支持随时跳过、退出、断点恢复与后续反证自动重开。

---

### 4.3 线性主干 + 网状记忆链：跨章节 `shared_weakness` 自动发现（S1-B）

- **候选生成**：当两个主干节点 $A, B$ 共享同一已晋升子技能 ID、兼容适用条件且曾观测到同一错误签名时，建立候选 `shared_weakness` 边（候选阶段 $G(B)=0$，允许在正常探索轮安排 1 次 $B$ 章短题观察）。
- **方向性对照启用（消除采样偏差）**：禁止仅在 $A$ 出错后推送 $B$ 导致伪相关。从**事先排定的探索/常规练习**中采集与 $A$ 无中间教学干预的同技能、不同题族、可比难度 $B$ 作答，按「此前 $A$ 同签名出错（$r_1$）」与「此前 $A$ 正常通过（$r_0$）」两组分别以 $\mathrm{Beta}(1,1)$ 更新：
  $$c_{A \to B} = \Pr(r_1 - r_0 > 0.15)$$
  **启用阈值**：90 天滚动窗口内两组各自独立样本 $\ge 6$ 次、覆盖 $\ge 3$ 个自然日且 $c_{A\to B} \ge 0.90$。反向独立评估；样本不足自动退回候选。
- **1-hop 严格有界传播**：仅当 $A$ 在本轮入选且近期复现同一错误签名时，对直连 1-hop 节点 $B$ 施加探测优先级加成：
  $$G(B) = \min\!\Big(0.15,\; \max_A 0.15 \cdot c_{A\to B} \cdot \mathbf{1}[\text{A 近期复现同签名错误}]\Big)$$
  **严禁二跳传播，且 $G(B)$ 只能影响出题/复习优先级，绝不直接改写节点 $B$ 的能力状态。**

---

## 五、个性化教学策略引擎（Pedagogical Action Policy）与 `WisdomRouter`

### 5.1 `WisdomRouter` 四步确定性路由（0 次 LLM）

1. **许可范围解析与交集裁剪**：
   - 将请求锚点与明确选中的学科、阶段词规范化（`半期/期中/中段考试` 统一映射为 `midterm`）。
   - 修复既有旧契约坑点：首页目前默认下发 `document_ids: []` 代表全库，S1 适配器将其解析为「用户未固定单份资料」，再按「显式资料 ∩ 会话绑定资料 ∩ 课程许可 ∩ 笔记范围 ∩ `document_profiles` 阶段筛选」求交集，输出严格三态 `unrestricted | restricted(ids) | empty`（`empty` 立即阻断召回并返回可执行范围澄清，严禁静默回退全库）。
2. **主干节点与资料画像联合打分（初选上限：4 节点、6 资料）**：
   $$\mathrm{Score}_0(\text{node}) = 0.30 \cdot \text{主题匹配} + 0.25 \cdot \text{考情强度} + 0.35 \cdot \text{节点薄弱优先级} + 0.10 \cdot \text{当前学习目标匹配}$$
   $$\mathrm{Score}(\text{doc}) = 0.45 \cdot \text{阶段可信度} + 0.25 \cdot \text{入选节点覆盖} + 0.20 \cdot \text{主题匹配} + 0.10 \cdot \text{可引用锚点完备度}$$
   - 无明确专题词时「主题匹配」固定取 `0.5`，由考情与学情主导；考情强度取 $\min(1, \log(1+n)/\log 6)$（$n$ 为当前阶段可追溯去重题数）；阶段可信度按用户明确备注 `1.0`、受控规则 `0.8` 区分。
3. **限定资料集内的多查询 RRF 检索**：
   - 生成最多 3 个确定性查询（用户专题词 + 优先节点受控别名 + 已确认子技能/错误签名），将**许可文档集 + 安全片段白名单**下推至 FTS5、可选向量检索与章节三条召回路径。
   - 按 $\text{RRF}(r) = \frac{1}{60+r}$ 融合归一化后计算最终片段分：`0.55×召回分 + 0.25×资料分 + 0.20×节点匹配 - 0.15×同题族重复惩罚`。每份文档最多取 2 片、总计最多 **6 个片段**，先裁剪再编号引用；资料外通用补充须显式标注 `[通用]`。
4. **严格 Token/字节预算序列化简报（$\le 1,800\text{ tokens}$ 且 $\le 8\text{ KiB}$）**：
   - 内部槽位分配参考：**路由与下一步指令 `160` + 学情摘要 `260` + 资料引用 `900` + 受控历史 `300` + 页面安全投影 `180`**。
   - 超预算按「历史 → 低分片段」顺序整体裁剪（保证引用句柄完整性）；**只允许向提示词投影子技能标签、状态与目标动作**，用户自述原文、上传备注原文、内部评语不裸漏或跨权限注入，答案/私有评分锚点彻底隔离。

### 5.2 确定性教学主动作签发（让低成本模型像私教一样教）

针对低成本模型（如 `GLM-4-Flash` / `deepseek-chat`）拿到背景上下文后仍容易退化为“泛泛教科书式长文”的问题，服务端在路由结束时根据 `(考试锁与揭示权限 → 学生本轮明确意图 → 子技能状态/诊断状态/轮次)` **确定性地签发唯一主动作**，限制 LLM 本轮可填写的结构化槽位、允许引用集合与最大字数：

| 主动作（`action`） | 服务端确定性触发条件 | 学生侧收到的教学呈现约束 |
|---|---|---|
| `DIRECT_EXPLAIN` | 用户明确要求讲解、点击跳过诊断、或本轮诊断预算已满 | 聚焦当前卡点一步给出直白拆解 + 至多 1 个异题举例（受保护原题走揭示权限控制）。 |
| `EXAM_SPRINT_PLAN` | 明确请求备考规划且存在阶段范围或截止时间 | 输出至多 3 步备考清单，明确标出唯一第 1 步当前行动，复用既有计划服务。 |
| `SCAFFOLD_HINT` | 学生主动求提示或诊断判定卡壳且愿意继续 | 仅提供 1 个关键脚手架提示 + 下一步要求；同题族立即标记为 `assisted`。 |
| `MICRO_VERIFY` | 刚提交活动微检验待反馈，或帮助后需验证独立突破 | 先基于服务端本地判分返回精确反馈；若需检验迁移，下一轮发未见题族单步题。 |
| `CONTRAST_DRILL` | 已定位 2 个易混条件/方法且存在对照材料 | 只呈现 2 个仅改变 1 个关键条件的微情境，要求学生先做一个对比判断。 |
| `DIAGNOSE_STEP` | 表达重复卡点、根因尚不清、存在合格区分题且本轮诊断 $< 2$ 题 | 下发 1 道允许合法等价路线的短题及单步作答要求；若无合格可判短题自动降级 `DIRECT_EXPLAIN`。 |

**教法个性化演进**：S1-A 起同步记录 `wisdom_policy_logs`（`action, difficulty, family_id, assisted, next_unprompted_new_family_pass`）；S1-B 基于同技能、相近难度下不同适用教法的收缩后测通过率 $\frac{s+2}{n+4}$（至少各累积 $\ge 5$ 次可比后测才用于打破平局）自动调整教法倾向，同时尊重用户显式教学偏好即时生效。

---

## 六、SQLite 增量表结构、服务拆分与上线前硬护栏

### 6.1 SQLite 增量表设计（沿用 `user_id TEXT NOT NULL` + UTC 时间列规范）

| 阶段 | 表结构 / 列增量 | 关键约束、索引与失效语义 |
|---|---|---|
| **S1-A** | `documents.wisdom_source_revision INTEGER NOT NULL DEFAULT 0`<br>`document_profiles(document_id, user_id, role, stage, intent_source, user_note, note_message_id?, profile_status, source_revision, profile_json, updated_at)` | `PK(document_id)`，外键级联删除；索引 `(user_id, stage, role, profile_status, document_id)`。资料改挂、重切片、勘误治理或退役时同事务递增 `wisdom_source_revision`，写入时校验 `expected_revision` 防陈旧覆盖。与既有答案标志 `doc_role` 彻底隔离。 |
| **S1-A** | `wisdom_nodes(id, user_id, subject_id, node_key, title, spine_order, status, outline_json)`<br>`wisdom_node_chapters(node_id, chapter_id)`、`wisdom_node_points(node_id, point_id)` | `UNIQUE(user_id, subject_id, node_key)`，活跃节点序号学科内唯一；映射表各自复合主键，同用户下主归属唯一。若 `KnowledgePoint` 压缩成节点出现环，输出冲突边交由调整归属后发布新版。 |
| **S1-A** | `wisdom_subskills(id, user_id, subject_id, operation, canonical_key, title, object_desc, condition_desc, observable_output, error_signatures_json, aliases_json, grading_contract_json, status, version)`<br>`wisdom_node_skills(node_id, sub_skill_id, importance)`<br>`wisdom_question_skills(question_id, node_id, sub_skill_id, attribution)` | `UNIQUE(user_id, subject_id, canonical_key)`；`status` 为 `seeded / candidate / promoted / archived`；`attribution` 为 `direct / supporting`，仅冻结的合格 `direct` 绑定参与子技能评分。 |
| **S1-A** | `wisdom_profile_anchors(id, document_id, source_revision, node_id, chunk_id, locator, kind, question_key?, text_hash)` | `UNIQUE(document_id, source_revision, node_id, chunk_id, locator, kind)`，索引 `(node_id, document_id)`。混合未切清边界片段禁止加入受保护考试场景白名单。 |
| **S1-A** | `learner_memories` 增量：`wisdom_node_id?`, `sub_skill_id?`, `memory_kind DEFAULT 'legacy'`, `urgency DEFAULT 'normal'`, `urgent_until?`<br>`wisdom_observations(id, user_id, memory_id, origin_key, focus_key, origin_kind, evidence_id?, message_id?, verification, observed_at)` | 部分唯一索引 `UNIQUE(user_id, wisdom_node_id, sub_skill_id)` 仅覆盖两外键非空且 `memory_kind IN ('wisdom_chapter','failure_mode')`；节点/技能删除 `SET NULL`。`wisdom_observations` 以 `(user_id, origin_key, focus_key)` 去重，**旧 `memory_bank.py` 归并/恢复逻辑必须显式过滤 `memory_kind = 'legacy'`**。 |
| **S1-A** | `wisdom_micro_checks(check_id, user_id, session_id, knowledge_point_id?, direct_subskill_id?, family_id, prompt_version, public_prompt, private_grading_contract_json, status, answer_payload?, outcome?, idempotency_key?, expires_at, created_at)`<br>`wisdom_policy_logs(id, user_id, session_id, sub_skill_id, action, difficulty, family_id, assisted, followup_outcome?, created_at)` | 私有判分契约与答案锚点严禁投影到公开响应与证据明细；唯一幂等约束 `(user_id, check_id, idempotency_key)` 保证并发或重试不重复记证据。 |
| **S1-A** | `wisdom_jobs(id, user_id, kind, origin_key, document_id?, message_id?, expected_revision?, status, not_before, lease_token?, lease_until?, attempts, llm_calls)`<br>`chat_sessions.wisdom_llm_calls INTEGER NOT NULL DEFAULT 0` | `UNIQUE(user_id, kind, origin_key)`，索引 `(status, not_before, lease_until)`；复用持久化租约模式，发 LLM 请求前先扣减会话计数（每会话上限 2 次）并释放 DB 事务。 |
| **S1-B** | `wisdom_links(id, user_id, from_node_id, to_node_id, kind, sub_skill_id?, confidence, sample_stats_json, provenance_json, status)`<br>`wisdom_diagnoses(id, user_id, session_id, node_id?, sub_skill_id?, phase, version, probe_ref?, hypotheses_json, started_at, expires_at)` | 禁止自环，使用 `COALESCE(sub_skill_id, '')` 参与唯一索引避免 SQLite 放过 NULL 重复；诊断表以部分唯一索引保证每会话至多 1 条活跃状态机记录，采用 `version` CAS 防并发推进冲突。 |

### 6.2 模块划分建议（遵守 `<= 600 行/文件` 与 `check_architecture.py`）

- **知域（Knowledge Domain）**：`wisdom_spine.py`（主干映射与拓扑）、`wisdom_subskills.py`（两级词表、Jaccard 去重归并、晋升回放）、`wisdom_scoring.py`（纯函数：Beta 后验与修复/探索/复测计算）、`wisdom_observations.py`（来源去重、记忆加急与撤销重算）；S1-B 新增 `wisdom_links.py` 与 `wisdom_diagnosis.py`。
- **资域（Resource Domain）**：`document_profiles.py`（用途备注、考情锚点与 `wisdom_source_revision` 失效）、`retrieval.py`（扩展显式 `unrestricted / restricted(ids) / empty` 范围接口与安全白名单过滤）。
- **shared 与入口适配**：`wisdom_router.py`（只读路由、动作策略签发与 8 KiB 简报序列化）、`wisdom_micro_checks.py`（微检验生命周期与确定性本地判分器）、`wisdom_jobs.py`（基于 `lifespan` 的租约后台任务），并将现有 `chat_context.py`、`research.py`、`notes_context.py` 接入统一简报投影。所有新增模块均须登记至 `docs/ARCHITECTURE.md`。

### 6.3 上线前必须先封堵的 4 条硬护栏（已锚定现有代码风险）

1. **先封住答案与跨权限记忆泄漏口（最高优先级）**：
   - `backend/app/services/chat_context.py:41` 当前直接把 `question.answer` 与旧百分比拼入上下文（对应测试 `tests/test_chat_context.py:140` 甚至断言「正确答案」字样），必须切换为作答隔离白名单投影；
   - `backend/app/services/prompts.py:31,318` 中 `TUTOR_SYSTEM` 鼓励答错后直接给正确答案、`chat_system` 全量拼接检索正文；
   - `backend/app/router_chat.py:148`（普通对话）、`backend/app/services/research.py:232`（**首页实际走的流式 SSE 入口** `useAgentChat.ts:404`）均直接拼入 `profile.py:71` 的全局 5 条记忆，S1 必须同时改造同步与流式链路，SSE 须在校验无泄露后再放行正文；
   - `backend/app/memory_models.py:197`（自评变式直接返回 `answer/explanation`）与 `backend/app/router_knowledge.py:152`（`GET /evidence` 返回开放 `detail`）须纳入受保护题目揭示策略；
   - `backend/app/services/memory_bank.py:183,372` 的旧归并/恢复按未出现标签一键关闭记忆，须显式限制为 `memory_kind = 'legacy'`。
2. **模型只负责受控措辞，服务端掌握事实、判分与动作**：
   - 对所有结构化提炼/教学简报采用 `extra="forbid"` 的严格 Pydantic 模型、受控枚举、允许引用集合校验；
   - 微检验判分**严禁**直接复用 `session_machine.py:417` 的 LLM 开放式判分器作为能力证据裁判，仅接受受控表达式等价/数值单位/材料唯一出处规则，无法覆盖合理解法时宁可弃判。
3. **断网、严格本地与低成本模型护栏**：
   - 路由、Beta 评分、Jaccard 去重、动作签发、本地确定性判分均 **0 次 LLM**；
   - 单会话 S1 后台预算上限 `llm_calls <= 2`（发请求前预扣，重试计入额度）；`Tavily` 等外部检索绝不携带私有记忆或用户备注；超时/坏 JSON/缺 Key 直接返回 `degraded=true` 的确定性教学模板。
4. **量化验收门槛（「教错、记错、没学到人」零容忍）**：
   - **S1-A 交付边界与验收**：高数等学科先行跑通「带备注上传（如历年半期习题）→ 首页提问半期复习 → 范围精准交集检索并引用 → 表达一知半解卡点 → `DIAGNOSE_STEP` 单步微检验（含确定性局部判分与答案零泄漏）→ 子技能状态变化并驱动下一轮换题策略变化」。要求：流式与非流式范围完全一致、重复投递仅产 1 条证据、聊天微检验永不单独授予 `solid`、越界/空范围/超 8 KiB 预算断言均为 `0`。
   - **S1-B 交付边界与验收**：全学科受审自进化 `wisdom_links` + 完整 5 态多轮诊断锁 + 近似聚类批处理 + 基于后测通过率的教法排序。以独立按时间切分的真实练习/会话回放集验证：普通提问误触发诊断率 $\le 5\%$、诊断触发精确率 $\ge 90\%$、已锁定根因精确率 $\ge 90\%$，用下一次未提示异题族作答校准修复/探索排序优于仅按时间倒序基线。
