# F2 第三、四阶段：交叉质疑答复与最终技术裁决

日期：2026-11-14；裁决方：Codex；产品负责人：用户；调度与业务验收：Lead。
状态：技术研讨定稿，等待产品确认；不代表功能已实现、已测试或已发布。
**本裁决不授权立即实施：F2 实施排在 F1 验收通过之后，且需用户产品确认。**
当前轮唯一写入文件为本文；禁止修改生产代码、数据库、STATUS，禁止 git commit。
本文的新增字段、模块与测试路径均为拟议项；标注“现有”的路径已只读核对。
本轮核对 HEAD 为 `06477da`，开始时 `git status --short` 为空。
round1 记录的 HEAD 为 `9f3b9f5`，不能把其行号或旧测试结果直接当作当前证据。

## 0. 依据、效力与裁决摘要

输入一：`docs/design/f2-negotiation/codex-round1.md`，重点复核 §4—§6。
输入二：`docs/design/f2-negotiation/lead-round2.md`，包括 Q1—Q5 与产品补充。
约束依据：根目录 `AGENTS.md`、`docs/PROJECT-CHARTER.md`、当前任务的唯一写入限制。
现状参考：`docs/STATUS.md`；历史门禁成绩仅作背景，不作本轮验收成绩。
代码事实以本轮读取的源文件为准；本文不对运行中的数据库或服务作验证性声明。
本轮没有启动跨智能体通信，没有要求 Lead 再次握手，也没有替用户作产品确认。

| 裁决编号 | 最终结论 | 实施边界 |
| --- | --- | --- |
| D1 | 采用 C：小附件契约、学科局部计算、探索通道延后 | 二项式一个正式 kind |
| D2 | MVP 只挂学习页讲解块 | 教学会话页与冻结语义不动 |
| D3 | 讲解正文及原有检查点在前，附件在后且默认折叠 | 不强制阅读计时、不拦截跳过 |
| D4 | 不设“我看明白了”或“操作完成”按钮 | 只保留展开、收起、参数、选择、重置 |
| D5 | Registry 使用静态映射表、类型守卫、穷尽分派 | 无运行时 register、插件发现或下载 |
| D6 | 本地操作不持久化，不自动送 AI | 普通提问可由用户手动描述参数 |
| D7 | 服务端审核并筛选附件，坏附件显式降级 | 不透传内部评分数据或未审 fallback |
| D8 | C++ 本轮零资产 | 无清单、轨迹、样例、编译或执行入口 |

## 1. 对 Lead Q1—Q5 的逐条答复

### Q1：学习页入口是否只是演示，检查点如何联动

确认：MVP 附件只出现在学习页的讲解块，范围止于 `LearningContent → LearningLecture`。
现有 `frontend/src/pages/learning/LearningContent.tsx` 已负责讲义与配套题组合。
现有 `frontend/src/pages/learning/useLearningTeach.ts` 负责 teach 响应归一化。
现有 `frontend/src/components/learning/LearningLecture.tsx` 负责检查点插槽。
因此它是实际讲解材料的一部分，可以辅助教学；它不承担会话编排或成绩认证。
不能对外宣称“教学会话可视化已完成”，也不能将局部交互宣传为完整学习闭环。
检查点继续使用原有 prompt、提交、反馈、跳过规则；附件不创建、不自动提交检查点。
选中某个 k、展开卡片或重置参数均不调用 checkpoint、answer、advance 接口。
`frontend/src/pages/learning/useLearningSession.ts` 的 `blockComplete` 条件保持原语义。
阅读、检查点处理、配套题提交仍各走原有路径；附件既不替代它们，也不新增门槛。
教学会话的 `backend/app/services/session_machine.py` 本轮不修改。
`backend/app/router_teaching_session.py`、`frontend/src/components/teaching/TaskCard.tsx` 同样排除。
产品若要求附件必须覆盖主要做题入口，应另立会话集成批次，不能暗改本次 MVP 定义。

### Q2：不持久化意味着 AI 看不到什么，卡参数如何求助

确认：MVP 的参数、选中项与本地事件均不自动进入 AI 请求、学习事件或归纳提示词。
AI 仍可读取现有已授权的讲解、普通提问、题目及检查点反馈；它看不到未发送的操作。
不能生成“我看到你拖动了三次”“已记录探索”等无事实来源的文案。
最小求助采用现有快捷提问：用户把可见参数和困惑写入输入框，自己点击发送。
例如：“我设 n=4、a=1、b=-2，为什么第 1 项为负？请解释符号来源。”
参数与 selected_k 必须在附件的文字区域可读取、可选择复制，无需另设摘要下载。
现有 `frontend/src/components/quickAsk/QuickAskContext.tsx` 的 contextPayload 只挑选已有上下文。
因此不把任意 params 塞进 ChatContext 并假设后端或 AI 会自动读取。
现有 `frontend/src/components/quickAsk/QuickAskPanel.tsx` 是可沿用的普通提问界面。
MVP 不新增自动求助按钮、不改聊天接口、不创建可视化专用提示词消费者。
用户手动发送的参数属于普通聊天内容，可能按现有聊天流程保存；不等于探索事件持久化。
普通聊天沿用现有语义，不能承诺它绝不产生现有自述类学习记录或证据。
§10 的“零证据副作用”专指附件操作路径，不扩张为改造所有聊天路径。
若要自动预填摘要或为当前测验提供帮助，先补齐服务端帮助登记，再单独批准接线。

### Q3：只有一个消费者，如何验收契约稳定性

裁决：现在验收可检验的外壳不变量，不宣称跨学科复用成本已经得到验证。
不变量包括：内容身份、严格输入、有限预算、无私有评分字段、失败隔离和旧内容兼容。
用参数化契约测试覆盖正常附件、未知 kind、未知版本、坏 params、缺少附件及渲染异常。
用一份导数 JSON 设计样本检查“不同 params 能否放入相同外壳”，不实现导数组件。
该样本仅写在测试夹具或本文中，不注册为生产支持的 kind，不算第二个真实消费者。
新增 kind 允许新增模型、组件、校验分支、联合成员和静态映射项。
不得要求修改已有外壳字段的语义、旧 kind 的行为或所有历史内容才能接入。
所以不接受“新增 kind 只能加文件，绝不能改任何已有文件”的不可执行标准。
允许局部修改 Registry 和类型联合；其 diff 必须保持外壳契约测试与旧版夹具通过。
外壳稳定性是版本内约束及扩展实验的结果，长期可维护性仍待第二个真实组件验证。
第二组件上线后再记录新增文件数、接线时间、回归范围，决定是否抽取行为公共层。

### Q4：fallback 的防剧透和显式降级

确认：fallback 不含当前待答题的答案、评分要点、checkpoint expect 或私有提示材料。
删除 `answer` 字段并不足够；可以算出当前题答案的参数配置同样属于帮助风险。
服务端只允许经审核的讲解附件及安全文字，不能把 AI 输出或损坏缓存的 fallback 原样公开。
对未知类型、未知版本和不可信内容，降级文字使用受信固定说明，绝不“尽力显示原文”。
新客户端显示“交互暂不可用，以下为文字说明”，保留正文、原检查点和配套题。
正常折叠显示“展开操作示例”，不与“交互暂不可用”混为同一状态。
具体公共降级字段与逐项过滤顺序见 §4；审核绑定见 §10。
真正的旧客户端没有附件 UI，不能通过新字段使其凭空显示降级标记。
兼容承诺仅是旧客户端仍可阅读原正文；显式降级标记的验收针对支持 F2 的客户端。
旧客户端不具备交互能力，发布说明不得把它计作已完成 F2 展示的客户端。

### Q5：C++ 本轮是否零资产

接受 Lead 建议：F2 MVP 不产出任何 C++ 资产，连固定资产列表也不创建。
保留 round1 的技术评估作为文献和方案背景，不把它变成实施待办。
不新增 cpp kind、空适配器、占位组件、示例源码、轨迹 JSON、资产索引或编译脚本。
不安装解释器、编译器、容器或 wasm 工具链，不做本地或远端执行试验。
未来需求冻结时再明确支持语义、真值来源、验证责任、隔离与资源预算。

## 2. 产品补充的最终裁决

### 2.1 “先讲解后操作”的默认顺序

固定顺序：讲解正文及原有内嵌检查点 → 阅读结束标记 → 折叠附件 → 原有配套练习。
附件在本块完整讲解之后，不按段落穿插；默认折叠，只有用户展开才挂载交互组件。
卡片摘要说明本例观察目标，提示“先阅读讲解，再调整参数”；不显示完成百分比。
不自动播放、不自动展开，不以停留时长、滚动比例或阅读确认锁住附件。
展开可主动提前使用，这是允许的探索，不代表确认读完或掌握。
阅读结束标记现位于 LearningLecture 之后；实施时应放在附件之前，避免改变 lectureRead。
检查点的段落计数、原文偏移和标题隐藏规则保持现状；附件不加入其 AST 插槽。
round1 的 after_paragraph 暂保留为可选定位元数据，MVP 不据此改变显示位置。
位置不合法时服务端删除该可选值并记诊断，仍将附件置于文末；不使正文失败。
日后按段挂载必须单独验收 checkpoint 焦点、原文计段与是否提前泄露题目结论。

### 2.2 是否增加“我看明白了”最小确认

裁决：不增加。“明白了”是自述，不能证明理解；MVP 也没有可靠的保存或消费路径。
不设“操作完成”“已掌握”“继续教学”按钮，不伪造一个必须走完的探索任务。
展开、选择与参数变化有即时界面反馈；收起后丢弃交互实例，重新展开恢复 spec 初值。
这是局部状态选择，不写 localStorage、sessionStorage、IndexedDB 或服务端事件。
重置按钮恢复初值；没有成功勾选、积分、学时、块完成或阶段推进副作用。
想确认理解仍答现有检查点或配套题；想认证独立掌握仍走已有认证路径。
未来若用户确认需要自述反馈，必须另定消费用途与独立 kind，不能自动成为 evidence。

## 3. 方案选择、理由与未采用项

| 方案 | 成本 | 维护 | 扩展 | 复杂度 | 近期收益 | round1 加权分 |
| --- | --- | --- | --- | --- | --- | --- |
| A：直接嵌组件，后续再抽取 | 5 | 3 | 2 | 5 | 4 | 3.90 |
| B：统一执行平台先行 | 1 | 2 | 5 | 1 | 2 | 2.00 |
| C：附件契约与局部模型 | 4 | 4 | 4 | 4 | 5 | 4.15 |

沿用成本 25%、维护 25%、扩展 15%、复杂度 20%、收益 15% 的讨论权重。
分数为方案判断，不是实测收益；Lead 接受比较不代表用户已确认产品方案。
采用 C：首先固定安全接入、失败降级和讲法身份，计算模型保持在学科局部。
服务端只发布审核材料；前端只渲染允许类型；操作保持本地；理解检查沿用原通道。
不采用 A：即使有基础安全校验，正文、缓存与 hook 仍容易形成三处散落的附件约定。
A 的短期省事不足以覆盖版本串台、坏附件拖垮正文和未来重复接线的代价。
不采用 B：当前只有一个实现目标，没有跨学科状态、时间语义或回放需求的共同证据。
B 的运行时注册、统一引擎、通用 DSL 与播放器会先锁定未经验证的模型。
公共外壳现在就固定；公共计算、撤销、播放、轨迹与状态机必须等真实复用再讨论。
round1 的 C 约 4—6 人日仅为旧范围估计；新增显式降级与内容审核需在实施排期重估。
本稿不把该估算升级为交期，也不安排抢占 F1 或 R7 的资源。

## 4. 最小 Schema、校验顺序与版本策略

### 4.1 内容配置：沿用 round1 §4 的五个必填字段

```ts
type VizBaseV1 = {
  id: string;
  schema_version: 1;
  fallback_md: string;
  after_paragraph?: number;
  knowledge_point_id?: string;
};
type BinomialVizV1 = VizBaseV1 & {
  kind: "binomial";
  params: { n: number; a: number; b: number };
};
type VisualizationSpecV1 = BinomialVizV1; // MVP 生产白名单
type VizNoticeV1 = {
  code: "unavailable";
  fallback_md: string; // 服务端固定说明或已审核的安全文字
};
type VizTeachExtensionV1 = {
  visualizations: VisualizationSpecV1[];
  teaching_ref?: string;
  visualization_notices: VizNoticeV1[];
};
```

| 字段 | 必填与限制 | 来源及用途 |
| --- | --- | --- |
| id | 必填，1—64 个 ASCII 字符，匹配 `[A-Za-z0-9_-]+` | 审核配置中的稳定标识 |
| schema_version | 必填，严格整数 1，拒绝 true、字符串和 1.0 原始输入 | 外壳及该 kind v1 解释规则 |
| kind | 必填，MVP 仅 `binomial` | 决定受信计算与组件 |
| params | 必填对象，无额外键 | 计算初值，不是派生结果 |
| fallback_md | 必填，去首尾空白后 1—1000 字符 | 审核过的非剧透文字说明 |
| after_paragraph | 可省略，若存在为严格正整数 | 保留 round1 定位语义，MVP 统一文末显示 |
| knowledge_point_id | 可省略，1—128 字符非空 ID | 服务端校验同用户、同学科和明确教学关联 |
| teaching_ref | 新后端提供，`sha256:` 后接 64 位小写十六进制 | 标识本次公开讲解快照 |
| visualizations | 新后端必返数组，默认 `[]` | 校验成功且获准公开的附件 |
| visualization_notices | 新后端必返数组，默认 `[]` | 无法发布的附件的安全降级说明 |

五个顶层必填字段仍是 id/schema_version/kind/params/fallback_md，与 round1 一致。
新增 visualization_notices 是本轮明确修正，用于坏配置被删除后仍能显式提示降级。
不把未知 kind 或坏 params 强塞进已校验联合，也不返回原始异常或原始坏 JSON。
notice 不携带无效 id；避免超长、重复或恶意标识进入 DOM，按响应次序使用本地 key。
visualizations 与 notices 合计最多 2 项；源数组超过 2 项则整组拒绝，返回一条通用 notice。
每个源附件 JSON UTF-8 编码至多 8 KiB；限额在语义解析和公开输出之前检查。
损坏或非数组的源字段返回 `[]` 加一条通用 notice；缺失字段属于旧内容，返回双空数组。
`teaching_ref` 缺失时，新客户端只显示安全文字并标交互不可用，不自行编造身份。
旧后端缺少新字段时，前端归一为双空数组，仍保留原正文和检查点。

### 4.2 参数规则与最小计算语义

binomial.n 是严格整数 0—12；a、b 是 [-3,3] 内有限 JSON 数值。
拒绝 bool、字符串数字、null、NaN、Infinity 及多余键；前后端接受集合必须一致。
前端 Number.isInteger 与后端原始类型检查共同拒绝 bool；n 的 JSON 小数形式不接受。
JSON.parse 会抹去 1 与 1.0 的词法区别，前端只校验整数值；服务端负责原始配置严格类型。
组件以 n/a/b 初始化局部状态；初始 selected_k=0，改变 n 后约束到 0—n。
使用 Pascal 递推求整数系数，展示 `C(n,k) × a^(n-k) × b^k` 与文字含义。
只展示至多 32 个具体选择样本，不渲染完整 2^n 选择树。
n=0 时空乘积取 1；多项式项内零次幂按该约定计算，并限制解释的数学语境。
负数项值与组合数计数分开展示；不以颜色单独表达正负和选中状态。
显示舍入不回写计算输入；使用数值误差容限验证展开和，不按格式化字符串判等。
不增加 initial_state、state、validation、interactions、可执行 expressions 或动画参数。
禁止 URL、远端组件、HTML、JS、函数体、动态 import 地址和任意公式求值。
fallback 资产仅含纯文本及受限公式；审核时排除链接、图片、原始 HTML 和外部资源。
前端仍走既有 Markdown/MathText 管线，不使用 innerHTML，不操作 KaTeX 内部 DOM。

### 4.3 逐项校验与失败隔离

顺序一：服务端从已授权 block 和本次请求快照提取元数据，不读取客户端自报归属。
顺序二：检查源数组结构、总数与每项编码大小，失败仅隔离附件，不推翻讲解响应。
顺序三：解析安全外壳，再按 kind/version 严格校验 params 与字段白名单。
顺序四：验证 knowledge_point_id 归属和明确映射；没有可验证映射就不发布该关联。
顺序五：核对审核材料绑定；未匹配时丢弃配置，输出固定的通用 notice。
顺序六：处理重复 id；同组中重复者全部降级，不能由列表顺序任意决定谁生效。
顺序七：只输出通过白名单的 spec、安全 notice 与公开 teaching_ref。
单项异常不得让 `_TeachingResponse` 在整体 Pydantic 校验时抛出讲解 500。
因此过滤必须先于构造 BlockTeachOut；最终模型仍严格校验，不能靠全局忽略错误。
前端收到 unknown 后再次校验：已知合法项进 Host，未知或坏项转成受信通用说明。
前端对不可信 fallback 不执行“虽然 params 坏了但文字也许能看”的宽松回退。
组件运行异常由单附件 ErrorBoundary 捕获，显示已校验 fallback 与交互不可用标记。
若正文加载本身失败，沿用原讲解失败界面；不拿旧块附件填充新块或新讲法。

### 4.4 版本、身份与缓存

内容 schema_version 与事件 protocol_version 独立；数据库 LectureBlock.version 仅作并发控制。
v1 的字段语义与数值域冻结；改变已有 kind 的语义或范围需要新 schema_version。
新增 kind 可有独立 params 与语义版本，不要求 C++ 兼容数学参数。
MVP 不实现迁移器、不接受 version=2；未知版本统一降级，保留正文可读。
客户端可忽略将来增加的顶层 teach 响应字段，不能忽略 spec 中未经批准的可执行含义。
teaching_ref 对规范化公开快照求摘要，不是鉴权令牌，也不承诺历史快照永久保存。
规范化：字符串统一 CRLF→LF，保留正文其他空白；JSON 对象键排序、数组保持原序。
数字统一 -0→0、整数值采用整数规范表示，禁止非有限值；算法由服务端统一实现。
摘要输入为 block_id、有效 depth/style、lecture_md、公开 questions/checkpoints、两附件数组。
公开 questions/checkpoints 必须先通过现有字段白名单；不对私有答案求公开摘要。
排除 cached、时间戳、请求顺序、数据库 version、answer、expect、anchors 与评分解释。
同一公开快照重复请求、缓存命中或 A→B→A 切换时，teaching_ref 与附件 id 保持稳定。
若公开题面 ID 被原服务重建，即属公开快照变化；不得通过忽略 ID 假装仍是同一内容。
存储沿用首个字典题目的 `_teaching.visualizations`，并与当前 lecture/questions 一起保存。
notice 及公开摘要由输出时计算，不另建数据库列，不改 LectureBlock 结构。
首题不存在时不伪造一道题用于藏元数据；本 MVP 不为这种块提供附件。
`teaching_variants()`、`_save_teaching_variant()` 的 CAS 合并必须整体保留该快照元数据。
缓存修复、analogy_hit_version 修复、并发首次生成保留先写快照时不得拼接另一讲法的附件。
降级讲解固定 `visualizations=[]`；若原有附件被撤下，加通用 notice，绝不回用旧附件。

## 5. Registry 的最小答案与组件边界

裁决：静态映射表 + 完整类型守卫；不建设轻量运行时注册服务。
静态表仅列 `binomial: {schemaVersion: 1, component: BinomialVisualization}`。
Host 在 guard 成功后用穷尽 switch 分派，保留 kind 与 params 的类型相关性。
表用于检查“允许的 kind 是否均有组件”；不使用 `as any` 绕过联合类型约束。
映射表与穷尽分派放在同一 Host 模块，新增 kind 的接线只在这个位置排队修改。
运行时 guard 放在教域局部模块，逐字段检查，禁止仅用 `"kind" in value` 作认证。
后端使用同一允许集合的严格模型；两端共享契约夹具，不引入通用 Schema 生成系统。
一致性由正反例测试证明，不能仅靠前后端类型声明名称相同。
生产包不注册 derivative_tangent、cpp 或 system 占位项。
导数设计样本只说明 params 可为 `{curve_id:"quadratic",x0:1,h:0.5}`。
未来导数采用同一五字段外壳；曲线白名单与 x0/h 范围沿用 round1 另行实施验收。
当前模型是 `buildBinomial(n,a,b)` 纯函数，无 DOM、React、网络、时钟和数据库依赖。
组件负责原生控件、局部 selected_k、SVG 和 MathText；不得决定题目正确性或阶段状态。
Host 接收受信 context：block_id、teaching_ref；子组件只提交本地 action/payload。
Host 生成 run_id、seq、elapsed_ms 并绑定附件 id，不能让子组件更换用户或块身份。
局部状态不提升到 useLearningSession，不引入全局 store、事件总线或通用播放器。
无自动播放需求，MVP 不创建 timer/rAF；取消展示不改变任何计算语义。

## 6. 事件信封：本轮仅定契约，F2 不持久化

### 6.1 本地信封与 action 白名单

```ts
type VizEventEnvelopeV1<A, P> = {
  protocol_version: 1;
  run_id: string;
  seq: number;
  visualization_id: string;
  teaching_ref: string;
  elapsed_ms: number;
  action: A;
  payload: P;
};
type BinomialLocalEventV1 =
  | VizEventEnvelopeV1<"parameter_commit", { n: number; a: number; b: number }>
  | VizEventEnvelopeV1<"selection_commit", { selected_k: number }>
  | VizEventEnvelopeV1<"reset", Record<string, never>>;
```

沿用 round1 的信封字段，将 Record<string,unknown> 收紧为 action 对应的 payload。
round1 的 request_check 本轮不实现、不发出；未来获批后以协议扩展方式加入。
run_id 为每次展开挂载时创建的 UUID；不等于 TeachingSession ID，不跨刷新恢复。
seq 从 1 严格递增；elapsed_ms 是非负有限单调计时值，不是认证学习时长。
parameter_commit 在鼠标/触控提交或键盘修改提交后发出，不随每一 pointermove 发出。
selection_commit.selected_k 必须在事件时有效 n 的 0—n 范围；reset 恢复 spec 初值。
纯函数计算先同步完成，本地回调只处理最终提交，不影响参数变化的即时反馈。
Host 可向测试观察器提供回调；生产不建事件队列、不落 console 日志、不做统计累计。
收起、切块、换讲法和刷新均销毁本地状态；不保证留下可恢复轨迹。
不调用 `/api/learning/events`，不创建 note/summary/lecture，不把事件混入 block submit。

### 6.2 F3 的候选网络契约与接线前提

以下为 F3 设计接口，F2 不创建路由、请求函数、占位返回或后台重试。
候选入口：`POST /api/learning/blocks/{block_id}/visualization-runs`。
终态摘要请求只包含 protocol_version/run_id/visualization_id/teaching_ref/last_seq/summary。
summary 白名单为 kind/actions_count/initial_params/final_params/observed/check_requested。
binomial 的 observed 为去重 n_values（至多 13 个）与 selected_k_values（至多 13 个）。
本轮不发送 request_check，F3 未批准理解检查联动前 check_requested 只能为 false。
actions_count=last_seq，均为非负整数；零操作允许为 0，原始操作序列不随摘要上传。
集合必须落在该 kind 范围内；摘要不能证明曾按该顺序操作，更不能用于可靠回放。
服务端从授权快照重建 initial_params，核验最终参数，并将 observed 标记为 client_reported。
禁止客户端提交 user_id/subject_id/knowledge_point_id/correct/score/independent/phase/stage。
服务端校验当前用户、block→course→subject 归属、附件存在及 teaching_ref 可解析。
知识点只取已验证配置；无映射则为空，不能将课时全部知识点算作探索过。
陈旧快照或附件不再存在返回 409，关联资源已删除返回 410，禁止绑定到最新内容。
复用 `backend/app/services/idempotency.py`；scope 包含用户、block_id、run_id。
同 run 同体回原回执；异体 409；一次 run 只有一个终态，保存后新探索使用新 run_id。
写入仅为 `LearningEvent(kind="explore", correct=None, score=None)`，不写 KnowledgeEvidence。
成功响应仅 `{event_id,run_id,accepted_last_seq,recorded:true}`，不返回成绩型 attempt_ref。
初始预算每请求 16 KiB、每用户每分钟 10 次；限流与请求体限制在 F3 真正接线时实施。
收到成功回执才可显示“已记录”；失败保留内存供主动重试，不承诺关闭网页可靠送达。
F3 必须先有产品批准的消费者、字段白名单、保留期限和删除策略，才能启用存储。
还须同时验收幂等、越权、陈旧快照、限流、证据重放隔离与 AI 对 client_reported 的措辞。
若接归纳，明确修改 `backend/app/services/summarizer.py` 的 EVENT_KINDS 与 event_payload。
若接 AI 求助，明确摘要消费者与帮助登记；不能“存进 detail 就自动知道”。
不接 `backend/app/services/plan_completion.py` 的完成判定，不让探索替代 watch/practice。

## 7. F2 MVP 文件级变更窗口与所有权

本节是未来派单边界；当前轮仍只能写本文。实际派单前重新确认文件存在与工作区状态。
Codex 拥有 Schema、审核过滤、身份、Registry 与纯计算的最终技术裁决权。
Lead 负责产品范围、调度、审核材料组织及最终验收；UI/测试可在边界内交独立执行者。
F1 未验收通过或用户未确认产品范围，以下所有写窗口均保持关闭。

| 窗口 | 文件及状态 | 允许改动 | 所有权 |
| --- | --- | --- | --- |
| B1 | 现有 `backend/app/schemas/teaching.py` | BlockTeachOut 引入附件字段 | Codex，单写者 |
| B1 | 拟新 `backend/app/schemas/visualization.py` | 严格内容模型、notice 模型 | Codex，教域 |
| B1 | 现有 `backend/app/schemas/__init__.py` | 必要导出，保持旧导入兼容 | Codex，串行共享窗口 |
| B2 | 拟新 `backend/app/services/teaching_visualization.py` | 审核绑定、过滤、摘要纯辅助 | Codex，教域 |
| B2 | 拟新 `backend/app/assets/teaching/binomial_v1.json` | 审核通过的公开示例与私有绑定清单 | Codex 接线，Lead 审核内容 |
| B2 | 现有 `backend/app/services/teaching.py` | 少量调用、快照元数据保留 | Codex，单写者 |
| F1 | 现有 `frontend/src/api/types/learning.ts` | 最小类型与响应字段 | Codex，串行共享窗口 |
| F1 | 拟新 `frontend/src/components/visualization/spec.ts` | unknown guard、公开降级归一化 | Codex，教域 |
| F2 | 拟新 `frontend/src/components/visualization/VisualizationHost.tsx` | 静态表、分派、错误边界、局部信封 | Codex，核心接线 |
| F2 | 拟新 `frontend/src/components/visualization/binomial/model.ts` | 纯计算与参数边界 | Codex，核心模型 |
| F2 | 拟新 `frontend/src/components/visualization/binomial/BinomialVisualization.tsx` | 原生控件、文字结果、SVG | 独立 UI 执行者，核心冻结后 |
| F3 | 现有 `frontend/src/pages/learning/useLearningTeach.ts` | 保留并校验新字段、清理过期响应 | Codex，单写者 |
| F3 | 现有 `frontend/src/pages/learning/LearningContent.tsx` | 文末附件区域、标记在附件前 | Codex，单写者 |
| F3 | 现有 `frontend/src/components/learning/LearningLecture.tsx` | 两渲染分支可组合，保留 checkpoint 语义 | Codex，单写者 |
| T1 | 拟新 `tests/test_f2_visualization.py` | Schema、HTTP、缓存、隔离回归 | 测试执行者 |
| T1 | 拟新 `tests/test_f2_frontend.py` | Node 契约与模型断言的 pytest 入口 | 测试执行者 |
| T1 | 拟新 `tests/frontend_f2_visualization.cjs` | guard、数值性质与组件静态回归 | 测试执行者 |
| T2 | 拟新 `tests/frontend_f2_visualization_browser.cjs` | 真实页面、焦点、竞态、网络断言 | 测试执行者 |
| C1 | 现有 `docs/ARCHITECTURE.md` | 登记新增 service 与教域归属 | Lead 收口 |
| C1 | 现有 `docs/STATUS.md`、拟新批次开发日志 | 如实记录实现及验收 | Lead 收口 |

表内 F1/F2/F3 是文件窗口编号，不表示产品 F1/F2/F3 里程碑，也不改变里程碑依赖。
后端 Schema 文件当前 587 行；新增模型独立成文件，避免直接扩展成新的超长文件。
teaching.py 当前约 1078 行，豁免上限 1080；不得靠抬高上限容纳接线。
实施前检查物理行数；必要时把同一职责的现有纯投影函数迁入教域辅助模块，保持导入兼容。
该最小抽取只为本次接线留空间；禁止顺便重排教学引擎、批量格式化或跨域迁移。
如果仍无法保持豁免上限，暂停该接线窗口并调整切割方案，不能降低门禁标准。
新文件各自控制在 600 行以内；不通过删空行或压缩表达式掩盖复杂度。
`frontend/src/api/types.ts` 现为 barrel，只有现有导出无法覆盖新类型时才在串行窗口补导出。
`frontend/src/api/client.ts` 不需要新增网络调用，默认禁止修改；若确需类型导出另行列明 diff。
`backend/app/models.py`、`backend/app/schemas.py` 已非当前包结构，不创建这些旧路径。
不改 `backend/app/models/domain_teaching.py`、`domain_knowledge.py`、数据库迁移与生产数据。
不改 App.tsx、Sidebar、聊天上下文、teaching session、证据服务或计划完成服务。
共享窗口顺序：B1 类型冻结 → B2 缓存输出 → 前端类型 → Registry → 页面接线 → 测试收口。
同一文件只有一个写者；测试夹具由测试执行者独占，核心实现不得同时修同一测试文件。
生产改动完成后先冻结全部写者，再交 Codex 独立复核与 Lead 独占门禁。

## 8. 讲解缓存接线的必须保留项

现有 `backend/app/services/teaching.py::teaching_out()` 显式挑字段，新增元数据不会自动公开。
`_TeachingResponse` 再做 BlockTeachOut 校验；必须覆盖这一层，不能只修改内部 dict。
`teaching_metadata()` 只取首个字典题目的元数据，新增字段不得另建并行读取约定。
`_save_teaching_variant()` 使用 LectureBlock.version CAS；正文、题目、附件作为一个快照合并。
同时请求两个 depth/style 时，各响应从自己保存的 snapshot 投影，不能再读当前块的另一讲法。
缓存命中不能每次重新生成附件 id；审核清单撤销或绑定失效则输出 notice，而非旧附件。
原缓存修复可能重建 checkpoints 或 questions，须重新核对审核绑定，失败即撤下附件。
旧内容没有附件时输出双空数组，不触发 LLM、不制造假题、不补写历史数据库。
frontend hook 当前手工 setTeach，必须明确保留新字段，并沿用 generation/live 防竞态。
兼容课时分支和 learningBlock 回退分支固定无附件，不能从旧 teach 状态捡回附件。
LearningLecture 的有/无 checkpoint 两条分支都必须保留正文；附件在统一外层文末区域组合。
无需为了附件修改 Markdown AST；无 checkpoint 时直接 MarkdownAnswer 的路径继续可用。
阅读标记只观察正文末尾；附件展开高度不影响原阅读触发，不伪造阅读完成信号。
挂载身份使用 block_id/teaching_ref/id；换讲法、切块、收起后清理组件与本地回调。

## 9. 单消费者契约的具体测试判据

公共正例夹具：合法 binomial、无附件旧响应、正常正文加安全降级 notice。
公共反例夹具：未知 kind/version、额外字段、坏数字、重复 id、超预算、非法知识点关联。
同一夹具在 Python Schema/投影与 Node guard 两端验证；词法数值差异按 §4.2 明确区分。
外壳测试不依赖系数公式：只验证身份、校验、预算、降级、挂载与禁止副作用。
模型测试不依赖 Host：覆盖所有 n 的系数对称、行和 2^n 和边界输入。
数值测试覆盖零值、负值、小数与随机有限参数，比较展开和与直接 `(a+b)^n`。
误差阈值用 `abs(sum-direct) <= 1e-9 * max(1,sum(abs(terms)),abs(direct))`。
类型守卫测试不得仅快照字符串；实际调用 guard 后再断言分支可接受的 params。
未知 kind 必须在生产 guard 中拒绝；导数设计样本仅在设计测试中验证共同外壳字段可表达。
测试中注入模拟组件抛错验证 Host 降级，不创建生产测试 kind 或动态注册后门。
新增 kind 的将来 PR 必须展示旧夹具全过、外壳字段未改义及允许的静态表变更。
上述只能证明 v1 接口不变量；不以 mock 导数组件声称已经证明真实计算引擎复用。

## 10. 教学、答案与证据的服务端隔离

### 10.1 公开内容的准入规则

附件只属于讲解材料，不是题干扩展、检查点答案或服务端状态机动作。
服务端准入是“审核材料绑定 + 严格配置 + 公开白名单”，不采信客户端 approved 标记。
拟议 binomial_v1.json 为服务端私有资产，禁止作为静态文件公开下载。
资产条目含稳定 asset_key、public_spec、审核人/日期及匹配讲解与题组的私有摘要。
匹配摘要覆盖规范化 lecture_md、depth/style、当前 questions/checkpoints 的题面及私有判分内容。
私有摘要只用于发现审核后内容漂移，绝不返回到 BlockTeachOut、teaching_ref 或前端包。
自包含审核样例须在实施前确定；没有真实审核通过的讲解题组，就不开放该附件。
不靠标题、关键词或“属于同一知识点”自动命中；不自动生成生产题组来凑准入条件。
题目、expect、answer、anchors 或讲解改变后匹配失效，服务端撤下附件并给通用 notice。
审核 fallback 必须以解释方法为主，不包含待答题的最终数值、选项或评分关键词串。
审核不仅检查初始 n/a/b，还检查整个可操作域能否直接复现当前题的求解与答案。
若当前题是本组件可直接求出的二项式计算，不能仅换初始参数就宣称已隔离。
这类题组不准入附件；应另选解释/迁移材料，或另批服务端帮助登记方案后再开放。
不同参数是必要的题目变化手段，但本身不能证明独立性或完全防提示。
服务端绑定保证只发布已审核组合；语义是否教学适宜由 Lead 组织人工验收，不能靠 hash 证明。

### 10.2 操作路径的副作用边界

MVP 不新增探索 HTTP 入口，附件点击、拖动、选择、收起不调用任何写接口。
教学生命周期仍由现有答题/检查点接口决定；客户端事件不携带阶段或成绩声明。
正常请求 teach 可能沿用现有讲解缓存写入；“零写入”只约束附件操作，不误报整个 teach 只读。
服务端公开响应禁止出现 answer/expect/anchors/评分解释及整个 `_teaching`。
现有 `checkpoint_out()` 会公开 hint；F2 不扩大其含义，审核仍要检查题面与 hint 的安全性。
附件操作不得创建 KnowledgeEvidence，也不得以 lesson/self/note/chat 冒充探索记录。
`backend/app/services/knowledge_evidence.py::record_learning_event()` 当前不接受 explore 转证据。
F3 必须保留此排除，并覆盖 backfill/recompute；不修改 source CHECK/SOURCES/Literal 增加 explore。
隔离基线比较 understanding_status、evidence_count、calibrated、explained_at、wrong_count。
同时比较 independent_correct_count、证据行数、BlockAttempt 与 QuizAttempt 行数和计划完成账。
F2 浏览器只做附件操作期间，上述字段完全不变；随后单独作答的合法变化应分开记账。
F3 保存 explore 后再回填和重算，上述认证字段仍不因 explore 改变，不能只测不进后三档。
展示受控答案或实质帮助时，必须先由服务端登记 used_hint/used_answer 或对应 assisted 状态。
MVP 没有该接线，因此不得把附件挂到测验、教学会话当前题或揭示答案按钮之后偷渡帮助。

## 11. 风险清单：概率 P × 影响 I

P/I 各取 1—5，乘积仅用于优先级；C++ 低概率来自范围排除，不是已有沙箱。

| 顺位 | 风险与触发 | P×I | 控制措施 | 责任与证据 |
| --- | --- | --- | --- | --- |
| 1 | 可操作参数域直接算出当前题答案 | 4×5=20 | 审核完整参数域、题组绑定、失败撤下 | Lead 内容验收 + Codex 隔离测试 |
| 2 | 正文、附件、题组或摘要跨讲法串台 | 4×4=16 | 快照整体保存、公开摘要、过期响应丢弃 | Codex，缓存并发与浏览器竞态 |
| 3 | 探索被包装成自述证据或完成回执 | 3×5=15 | 不发写请求，F3 单独 explore 且重算隔离 | Codex，网络及隔离表快照 |
| 4 | 审核绑定太宽或太窄，误放或始终无附件 | 3×4=12 | 精确题组审核，明确一份真实可验收样例 | Lead，样例正例与漂移反例 |
| 5 | 只改内部字段，HTTP/hook/无 checkpoint 分支丢附件 | 4×3=12 | 真 HTTP 到页面端到端验证 | 测试执行者，双分支浏览器记录 |
| 6 | 超长 teaching.py/Schema 接线触发门禁 | 3×4=12 | 模型独立、最小抽取、禁止增长豁免 | Codex，物理行数与完整门禁 |
| 7 | 边界数值、符号或 n=0 误导学生 | 3×4=12 | 纯模型性质测试、文字说明、学科审核 | Codex + Lead，断言与样例核对 |
| 8 | 未知配置或坏 fallback 导致注入或讲解 500 | 2×5=10 | 响应前过滤、受信 notice、错误边界 | Codex，恶意与损坏输入反例 |
| 9 | 只玩附件、键盘不可用、手机溢出 | 3×3=9 | 文后折叠、文字等价物、无自动播放 | UI 执行者，手工及真机清单 |
| 10 | F3 摘要伪造或重复上报被当作成绩 | 3×3=9 | client_reported、终态幂等、无成绩回执 | F3 负责人，上线前网络契约验收 |
| 11 | 单消费者提前扩成跨学科状态引擎 | 2×4=8 | 限一个 kind、第二组件后量化复盘 | Codex，范围审查与 diff |
| 12 | C++ 编译执行耗尽或突破宿主资源 | 1×5=5 | 本轮零资产零执行；未来独立立项 | Lead 调度，变更范围核对 |

Top3 是泄露当前题结论、讲法快照串台、探索污染证据；全部是阻断上线的风险。
存在未解决的 Top3 失败项时，不以其他测试通过率或“已有问题”作为放行理由。

## 12. 当前不应该实现的功能与未来触发条件

| 当前不实现 | 未来允许扩展的条件 |
| --- | --- |
| 导数组件与任何第二正式 kind | 二项式 MVP 验收，用户确认第二教学目标 |
| C++ 样例、清单、轨迹、执行器 | 独立需求冻结、真值验证与执行边界评审 |
| 教学会话附件 | 冻结公开材料身份、resume 一致性、帮助先登记均已设计验收 |
| 自动选择/生成附件与任意公式 | 有审核链、拒绝策略、成本预算及真实教学样本 |
| 操作持久化与 AI 自动观察 | F3 明确消费者并满足 §6.2、§10 的全部条件 |
| 最小确认、学时、积分、掌握按钮 | 用户确认用途，语义与证据门禁独立设计 |
| 全局 store、事件总线、运行时注册 | 至少两个真实消费者证明局部方案不足 |
| 通用撤销、时间线、回放与播放器 | 有真实过程语义和日志冻结、预算、保留需求 |
| DB 新表、新列及无题讲解存储迁移 | 非空首题方案实际阻塞已确认需求，单列迁移验收 |
| 按段穿插附件与自适应教学推荐 | 先验证文末附件收益及 checkpoint/答案隔离 |

扩展不是默认批准；每一项都须列文件边界、数据影响、回退与验收，再由用户确认范围。
两份数学实现只足以讨论数学复用，不替 C++ 对象生命周期或系统时钟语义背书。

## 13. 阶段性验收：F2 MVP 十条可执行标准

以下十条均为未来实施验收项，本轮未执行；T 指自动断言，M 指手工或真实页面检查。

| # | 验收标准 | T：自动验证落点 | M：手工/真实链路证据 |
| --- | --- | --- | --- |
| 1 | Schema 有界，未知/坏配置不破坏正文 | test_f2_visualization：严格类型、限额、逐项隔离、notice | 破坏一项后仍读完整正文且见交互不可用 |
| 2 | 二项式结果可信，边界正确 | frontend_f2_visualization：系数性质、展开恒等、零负小数 | 学科审核 n=0、n=12、负数示例及解释 |
| 3 | HTTP→hook→页面真接线 | test_f2_visualization 检查真实 teach JSON；浏览器两种 checkpoint 分支 | 一份审核样例真实加载并能展开调参 |
| 4 | 先讲解后操作，无假确认门槛 | 浏览器断言 DOM 顺序、初始折叠、无理解确认按钮 | 跳过附件仍能按原流程读讲解、答题 |
| 5 | 缓存与竞态不串台 | 两讲法并发、缓存修复、A→B→A 身份；延迟响应测试 | 快速切块/换讲法，最后选择与附件一致 |
| 6 | 防剧透由服务端过滤保证 | 私有字段递归审计、绑定失效、未审 fallback、越权 ID 反例 | 审核完整可操作域与当前题组不直接同解 |
| 7 | 操作没有掌握/计划/答题副作用 | 浏览器拦写请求；隔离库字段及表行快照对比 | 仅操作附件，记录数与完成状态不变 |
| 8 | AI 不假装观察，求助可用 | 参数提交不发聊天/事件请求；现有提问链路回归 | 手写参数后发送普通提问，未发送前无 AI 反馈 |
| 9 | 键盘、文字等价、窄屏与故障可用 | 浏览器焦点、范围输入、组件抛错、卸载及重挂载初值 | 1440/390 截图、真机触控、减少动态偏好 |
| 10 | 范围与治理合格，可撤下附件 | 无 C++/会话/DB 改动；完整门禁、架构、build | 关闭审核匹配后双空数组/notice，原流程可用 |

阶段 G0：产品确认 + F1 验收通过 + 审核样例已确定；缺任一项不开实施窗口。
阶段 G1：字段、投影、模型完成，先通过第 1/2/5/6 条自动验证再接 UI。
阶段 G2：真实学习页完成，通过第 3/4/7/8/9 条，留网络与截图证据。
阶段 G3：代码冻结、Codex 只读复核、Lead 独占门禁，通过第 10 条后请求产品验收。
十条任一必需项失败则标 FAIL；真机未测标“未验”，不能把 headless 截图称为真机验证。

## 14. 实施后的验证命令、资源纪律与回退

以下路径含拟议测试，落地创建前不能宣称现有命令已通过；在仓库根目录执行。

```powershell
.venv/Scripts/python.exe -m pytest tests/test_f2_visualization.py tests/test_f2_frontend.py -q
.venv/Scripts/python.exe -m pytest tests/test_teaching_style.py tests/test_b1_checkpoint_cache.py tests/test_knowledge_evidence.py tests/test_session_machine.py -q
node tests/frontend_f2_visualization_browser.cjs
npm --prefix frontend run build
.venv/Scripts/python.exe scripts/check_architecture.py
```

前端测试沿用现有 `tests/test_papers_frontend.py` 调 Node/esbuild 的模式，不预装新测试平台。
Node 侧实际导入纯模型与 guard，浏览器脚本走真实页面；不能以源码字符串匹配代替行为断言。
浏览器环境、依赖缺失应明确失败或标未验，不临时联网安装包来掩盖前置缺口。
先看 Python/Codex 进程命令行与父子关系，采样总 CPU；高于 85% 不启动新的重任务。
全量 pytest/门禁、OCR、build+headless 截图同一时间只跑一个，其他重任务排队。
完整门禁前停止所有写者和其他 Codex 执行，确认无进行中修改；不能边门禁边修代码。
Lead 在独占窗口运行下列命令；worker 数按负载再降，不能默认全部核心。

```powershell
$env:QG_PYTEST_WORKERS = "2"
.venv/Scripts/python.exe scripts/quality_gate.py
```

门禁的 PASS/FAIL、退出码和失败详情须写入后续批次记录；fast/no-tests 不替代完整验收。
不因存量问题宣称 PASS，不为过门禁增加文件上限；不重启 8000，不连接生产库跑测试。
回退优先撤下审核匹配，使输出无交互并保留正文；有被拒材料时使用安全 notice。
不依赖删表、回滚数据库或清除学习事实；API 新字段保留兼容，旧客户端继续可读。
本轮没有运行上述测试、build、浏览器或全量门禁；活动 Codex 也不满足独占前提。
仅做设计文档的行数、字段覆盖、路径存在性和 Git 写入范围检查，不报告代码测试 PASS。
按用户唯一写入要求，本轮不更新 STATUS、ARCHITECTURE、CHARTER 或检查点。

## 15. 交接与产品确认边界

技术裁决已回答 Q1—Q5，并明确默认顺序、最小确认、Schema、Registry 和事件延后条件。
产品待确认的是：只覆盖学习页是否足够；文后折叠无确认是否接受；审核样例是否符合教学目标。
这些确认由用户作为产品负责人给出，Lead 的研讨认可不替代用户确认。
技术后续由 Codex 对冻结契约负责，Lead 组织实施排队、内容审核与最终验收。
本裁决不授权立即实施；即使产品确认，也必须等待 F1 验收通过再正式启动 F2。
当前没有生产变更、数据库操作、服务重启、对外发布或 git commit 授权。
