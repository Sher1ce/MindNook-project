# F2 第一阶段：Codex 独立技术分析

日期：2026-11-14；性质：供交叉质疑的技术建议，尚非最终裁决。
本轮仅交付本文；不修改生产代码、数据库、STATUS、配置，不提交 Git。
依据：任务书、项目宪章、当前工作区源码；未将 Lead 的判断当作代码事实。
读取时 Git HEAD：`9f3b9f5`；初始 `git status --short` 为空。
外部资料仅补充 C++ 工具语义与安全边界，文中明确标出；未发送仓库内容。
本文中的新增字段、路径、接口均为拟议项，除标为“现有”的内容外尚未实现。

## 1. 核心立场与实施边界

建议选择 C：**讲解附件契约 + 学科局部计算 + 独立的探索事实通道**。
值得统一的是经过校验的嵌入入口、内容身份、失败降级和教学安全边界。
不建议现在建设跨学科执行平台，也不承诺数学与 C++ 共用状态引擎。
二项式为正式 MVP；导数切线仅用于桌面推演契约，不借此扩大本轮开发范围。
C++ 后续优先考虑人工复核的固定示例，不接受 AI 自报轨迹作为执行真值。
F2 MVP 可以不持久化探索事件；接口先给出契约，F3 有明确消费者时再接线。
“只记录操作、不参与掌握”必须由服务端路径保证，不能只靠前端标志。
先完成 F1 验收，再启动 F2 实施；本文不改变既定调度顺序。

## 2. 现有架构盘点：仅列与可视化相关部分

### 2.1 前端入口与状态所有权

| 真实位置 | 已有能力 | 对 F2 的意义与缺口 |
| --- | --- | --- |
| `frontend/src/pages/LearningPage.tsx:15` | 页面组合、深度/风格切换、学习小结 | 可复用学习入口；不在页面里堆计算内核 |
| `frontend/src/pages/learning/useLearningSession.ts:21` | `useState/useRef/useMemo` 管理块、题目、检查点 | 已有局部状态；无需为 F2 安装全局 store |
| 同文件 `:268` | `blockComplete` 依赖阅读、检查点和题目提交 | 播放完成不能偷偷加入掌握或阶段推进条件 |
| 同文件 `:184` | 创建会话并导航到 `/teaching/:id` | 学习页与会话页是两条实际路径 |
| `frontend/src/pages/learning/useLearningTeach.ts:89` | 请求 teach，手工挑选响应字段 | 只给 API 加字段会被这里丢掉，必须显式接线 |
| 同文件 `:64`、`:128` | generation 与 live 标记丢弃过期请求 | 可复用切块/换讲法的竞态处理方式 |
| `frontend/src/pages/learning/LearningContent.tsx:142` | 挂载 LearningLecture | 推荐 MVP 集成位置 |
| 同文件 `:143` | key 含块、深度、风格、teachNonce | 换讲法会重挂载，可视化不能假定实例永存 |
| `frontend/src/components/teaching/useTeachingSession.ts:15` | 会话恢复、动作锁、提示/揭示状态 | 服务端状态为权威，局部可视化不能越权 advance |
| `frontend/src/components/teaching/TaskCard.tsx:17` | 当前题干经 MarkdownAnswer 渲染 | 没有现成的结构化讲解附件槽 |

`frontend/package.json` 未声明 Redux、Zustand、通用图形运行时或公式求值器。
项目已有若干 Context，但用途是 toast、快捷提问、检查点等具体上下文。
因此可视化 state 放在组件内；只有真正跨组件的身份和摘要上交父层。
不要每次拖动都更新 `useLearningSession`，否则整页和 KaTeX 可能重复工作。
二项式只需局部参数、选中项；导数只需局部切点、割线间距。
实例销毁时取消计时器、动画和请求；恢复优先使用合法初值而非失效旧状态。

### 2.2 KaTeX、Markdown 与已有图示

| 真实位置 | 渲染路径 | 可复用边界 |
| --- | --- | --- |
| `frontend/src/components/MarkdownAnswer.tsx:1` | 静态引入 MarkdownAnswerBody | 源码明确说明同步 SSR 回归暂不兼容整体 lazy |
| `frontend/src/components/MarkdownAnswerBody.tsx:185` | remarkGfm + remarkMath → rehypeKatex | 普通讲解、题干长文复用 |
| `frontend/src/components/MathText.tsx:9` | ReactMarkdown + remarkMath + rehypeKatex | 参数标签、短公式复用；不承担数值计算 |
| `frontend/src/components/learning/LearningLecture.tsx:169` | 自身 Markdown 管线 + 检查点插槽 | 可扩展附件插槽，但需保留段落定位规则 |
| 同文件 `:181` | 没有检查点时直接走 MarkdownAnswer | 增附件后必须覆盖这条分支，避免附件消失 |
| `frontend/src/components/MarkdownAnswerBody.tsx:13` | Mermaid slim 按需加载 flowchart/sequence | 已有静态图示能力，不要另造 Mermaid 服务 |
| 同文件 `:69` | SVG 编码为 img，失败回退代码 | 可借鉴隔离与降级；图片本身不能提供变量交互 |
| `frontend/src/index.css:2` | 本地 `/katex/katex.min.css` | 沿用现有样式和字体资源 |

三条公式管线都有 `trust:false`、`maxExpand:1000`、`maxSize:20` 等限制。
F2 不需要直接操作 KaTeX DOM，也不通过 LaTeX 宏嵌入 React 控件。
交互图形用 React 管理的 SVG；公式仍交给 MathText，避免两套公式安全策略。
已有 Mermaid 适合流程图说明；不适合充当数值状态或内存执行的真实引擎。
不建议第一版借 Markdown 的任意代码围栏装入可执行配置。
附件数据与正文分开校验，可明确做到旧客户端只读正文、坏附件不拖垮讲解。

### 2.3 lecture_blocks 与 teaching_variants 的真实结构

`backend/app/models/domain_teaching.py:154` 的 `LectureBlock` 不是内容节点联合类型。
字段是 `id/course_id/lesson_id/order_index/title/content_md/teaching_md/questions`，
以及 `source_doc_ids/version/status/created_at`；没有 `type` 或 `visualizations` 列。
`content_md` 是原始讲义；`teaching_md` 是当前生成讲解，二者不能混为一谈。
`questions` 是 JSON 列；当前讲解元数据放在首个字典题目的 `_teaching` 中。
依据：`backend/app/services/teaching.py:265` 的 `teaching_metadata()`。
`_teaching` 当前承载 `depth/style/checkpoints/used_analogies/teaching_variants` 等。
`teaching_variants()` 在同文件 `:528` 读取缓存，键为 `depth:style`。
每个快照是 `{lecture_md, questions}`，快照内部剔除递归的 `teaching_variants`。
`_save_teaching_variant():542` 以 `LectureBlock.version` 做比较更新并合并其他讲法。
这是可复用的持久化与并发保护，不应另建第二份风格缓存。
但 `version` 会随缓存切换增长，不适合直接作为公开附件的不可变内容身份。

`teaching_out():247` 显式构建响应；`_TeachingResponse:233` 还会做 Pydantic 校验。
`backend/app/schemas/teaching.py:461` 的 `BlockTeachOut` 当前返回：
`block_id/lecture_md/questions/difficulty/cached/depth/style/checkpoints/used_analogies/degraded`。
只在内部 JSON 增字段而不更新这里，不能指望 HTTP 自动保留字段。
`frontend/src/api/types/learning.ts:78` 的 `LearningTeach` 又是另一道显式类型边界。
最小闭环必须同时覆盖存储快照、公开白名单、响应类型、hook 归一化和组件挂载。
首题元数据方案可以短期复用，但它依赖非空题目；不是长期通用内容数据库。
第一版不要为此重写讲解存储；出现无题讲解附件需求后再单独评估迁移。

### 2.4 教学会话路径不能靠讲解字段自动获得 F2

`backend/app/router_teaching_session.py` 调用 `services/session_machine.py`。
`session_machine.py:404` 创建会话，`rubric` 冻结题库，持久化当前 phase/status。
`:156` 的 `question_out()` 只返回 `{id,prompt}`，`:551` 的 public_turn 逐角色白名单。
`FrozenQuestion:60` 中的 `answer/explanation/anchors` 是服务端私有内容。
这些接口不读取 `BlockTeachOut.visualizations`，前端 hook 也不保留该拟议字段。
因此先在 LearningPage 做 MVP 是明确范围选择；不能称“自动覆盖完整教学会话”。
会话集成若获批准，应冻结当前题目的公开附件及内容引用，再经 question_out 白名单返回。
不能在 resume 时读取“块的最新讲法”替代冻结资源，否则恢复前后教材会漂移。
不新增 `phase=visualize`；可视化属于 teach/remedy 的辅助材料。
展示材料后仍由独立作答驱动服务端阶段迁移。

### 2.5 知识点、事件与证据

| 真实模型/服务 | 现有字段或规则 | F2 复用判断 |
| --- | --- | --- |
| `models/domain_knowledge.py:13` KnowledgePoint | `user_id/subject_id/understanding_status/version/calibrated` | 用真实 ID 挂接；不用名称猜关联 |
| `models/domain_teaching.py:199` LessonPoint | `lesson_id/point_id/order_index` | 只证明课时关联，不能任意指定某个附件的教学对象 |
| `models/domain_shared.py:87` LearningEvent | `kind/block_id/knowledge_point_id/detail/idempotency_key` | 可作为未来探索摘要的事实存储，无须先建事件数据库 |
| `models/domain_knowledge.py:62` KnowledgeEvidence | `source/correct/independent/used_hint/used_answer/dedupe_key/detail` | 是有认证含义的证据，不是遥测垃圾桶 |
| `services/knowledge_evidence.py:37` | quiz/photo 独立正确才打开后三档的基础门禁 | 操作事件不能冒充 quiz/photo |
| 同文件 `:43` | 只要证据 rows 非空就可能到“见过” | “不参与门禁”不能仅解释为“不进后三档” |
| 同文件 `:55` | 独立性或正确性未知还会影响 calibrated | 探索写证据也可能制造待校准噪声 |
| 同文件 `:201` | 有 kind 白名单，session 镜像不重复入证据 | 新探索 kind 可以保持与证据转换隔离 |

`KnowledgeEvidence.source` 的 CHECK、服务 SOURCES、输出 Literal 都没有 `explore`。
三处位置分别为 `models/domain_knowledge.py:65`、`services/knowledge_evidence.py:20`、
`schemas/knowledge.py:69`；扩展 source 涉及真实迁移和回放规则，不是一行配置。
公开 `POST /api/learning/events` 当前只允许 note/summary/lecture，见 router_learning.py:623。
`GET /api/learning/events?kind=...` 还有独立白名单，当前也不接受 explore。
把 `detail.event_type=viz_summary` 塞进 note 虽然能存，却会落入 self 证据转换路径。
所以反对用 note 偷渡探索；推荐未来专用入口写 `LearningEvent(kind="explore")`。
只加接口而不处理消费者也不完整：summarizer 的 EVENT_KINDS 与 event_payload 都有限制。
`services/summarizer.py:33` 仅取 lecture/practice/note，`:131` 只摘特定文字字段。
`services/plan_completion.py:219` 则按 lecture/practice 核验计划回执；探索不能顶替。

## 3. 对五个问题的独立回答

### Q1：统一可视化系统是否值得

值得做统一的“教学附件接入能力”，暂不值得做统一的“仿真平台”。
验收口径是学生能改变参数、解释规律、完成新的理解检查，而非组件种类数。
公共能力必须减少重复安全接线、避免讲法串台、保证旧内容仍可读。
MVP 成功标准：一个二项式附件完成上述链路，并能独立关闭而不影响讲解。
导数契约能表达只是设计可行性证据，不是可维护性已验证的证明。
不采纳“共用 20%”作为预算依据；目前没有组件样本或工时数据支撑比例。
收益应通过第二个组件的实际接入成本与回归范围衡量。

### Q2：三类能共用什么底层

| 层 | 数学 | 程序执行 | 系统过程 | 统一程度 |
| --- | --- | --- | --- | --- |
| 资源外壳 | id/kind/schema_version/fallback_md | 同左 | 同左 | 可统一 |
| 教学绑定 | block、讲法引用、知识点 | 同左，另有代码/轨迹身份 | 同左，另有场景身份 | 通用绑定加独立扩展 |
| 初始参数 | n/a/b 或 curve_id/x0/h | example_id/input | policy/jobs/seed | 各 kind 独立校验 |
| 计算状态 | 系数/项、曲线采样 | frame/object/lifetime | queue/clock/resource | 不统一字段 |
| 本地命令 | set_n/select_term | next/seek_trace | enqueue/tick | 不强制命令全集 |
| 时间含义 | 参数探索，没有必然时间轴 | 语义步骤索引 | 模拟时钟 | 不共用一个 time |
| 摘要传输 | 参数范围和检查请求 | 轨迹位置和关注对象 | 调度对比结果 | 统一信封，payload 分型 |

对象能画成节点和连线，不等于它们具有同一执行语义。
系统模拟可借鉴 C++ 的离散步骤消费方式，但只有真实接入后才抽出播放器。
不要在第一版 Schema 同时放任意 `state/events/validation/interactions`。
参数与派生状态只能有一个权威；动画进度永远不能成为计算输入的隐藏来源。

### Q3：统一与独立的能力清单

统一：类型判别、运行时校验、未知类型降级、身份、挂载/销毁、错误边界。
统一：教学上下文由父层提供，客户端无权声明成绩、独立性或下一阶段。
统一：摘要若启用，走同一种异步回执、限额和幂等策略。
独立：领域计算函数、取值边界、数值精度、图形布局、交互控件和错误解释。
独立：数学局部参数状态；C++ 轨迹消费状态；系统模拟确定性状态机。
暂缓：插件发现、动态下载组件、统一时间线、全局事件总线、DSL、通用撤销框架。
Registry 的必要性是“有确定的允许类型集合”，不是“必须有 Registry 类”。

### Q4：教学与证据的具体集成

讲解内容：新增 `BlockTeachOut.visualizations` 附件数组，不新增 LectureBlock.type。
配置存储：短期放到当前快照首题的 `_teaching.visualizations`，随讲法一起保存。
公开响应：仅经 `teaching_out()` 的附件白名单输出，绝不透传整个 `_teaching`。
探索事件：未来新增受限入口写 LearningEvent explore；不创建 KnowledgeEvidence。
理解检查：调用现有 checkpoint/answer；不能把“选中正确项”直接当后端判分。
独立掌握：采用不同参数的新题，经现有 quiz/photo 认证路径取得证据。
现有块题和会话结果多进入 lesson/variant，不承诺它们自动打开独立掌握门禁。
AI 反馈：明确消费经服务端校验的摘要，并把“观察到操作”与“判分结论”分开。
展示答案或实质提示时，必须先由服务端记下帮助状态，再发对应受限内容。

### Q5：何时才允许抽象

至少两个已实现的消费者具有相同输入不变量和相同失败处理，才提炼可执行公共层。
仅“都有播放按钮”“都有 state”不足以满足抽象条件。
还需能写出与学科无关的测试，且公共实现比两个局部实现更短、更易定位错误。
抽象不得要求任一消费者增加无意义字段或承担另一学科的状态迁移。
必须给出抽取前后变更文件数、依赖数和回归范围；没有改善则保留重复的小代码。
安全边界例外：类型白名单、输入校验、答案隔离，从第一个组件起就必须明确。
约束相同的两个数学组件只足以验证数学复用，不能替 C++ 执行模型背书。
新增一种 kind 可以增加新的 params 子类型；这不是通用外壳设计失败。

## 4. 最小 Schema：配置与运行状态分开

### 4.1 对外类型草案

建议类型最终归属 `frontend/src/api/types/learning.ts`，通过现有 types barrel 使用。
以下是讨论契约，不是本轮写入生产代码的实现。

```ts
type VizBase = {
  id: string;                    // 同一讲解快照内唯一，1..64 字符
  schema_version: 1;             // 配置解释协议版本，不是块的乐观锁
  fallback_md: string;           // 安全、完整的文字替代，1..1000 字符
  after_paragraph?: number;      // 原始 lecture_md 空行分段，含标题，从 1 起
  knowledge_point_id?: string;   // 可缺省；存在时服务端校验归属与教学关联
};
type BinomialViz = VizBase & {
  kind: "binomial";
  params: { n: number; a: number; b: number };
};
type TangentViz = VizBase & {
  kind: "derivative_tangent";
  params: { curve_id: "quadratic" | "cubic"; x0: number; h: number };
};
type VisualizationSpec = BinomialViz | TangentViz;
// BlockTeachOut / LearningTeach 的拟议新增公开字段：
type VizTeachExtension = {
  visualizations?: VisualizationSpec[]; // HTTP 新后端默认 []，旧后端可缺省
  teaching_ref?: string;               // 公开内容规范化摘要的 sha256 标识
};
```

每实例五个必填顶层字段：id/schema_version/kind/params/fallback_md。
after_paragraph 与 knowledge_point_id 是教学挂接的两个可选字段。
不强制 AI 编造尚未入库的知识点 ID；无映射时仍能展示，不能写点级证据。
教学上下文 block_id/subject_id 取外层已授权响应，不在每份 params 重复。
没有 `initial_state`：params 是计算初值，本地 UI state 自己初始化。
没有 `events`：事件类型由受信组件代码定义，不能让内容作者新增行为。
没有 `validation`：执行规则在组件校验器与 Pydantic 模型中，不能从配置注入。
没有通用 `explanations`：静态讲解由正文和 fallback 承担；动态结论由计算层生成。
没有任意 URL、HTML、JavaScript、函数表达式、远端包名或组件源码。
不添加动画配置；减少动态偏好属于视图层，不影响知识状态。

### 4.2 两个具体配置与参数规则

```json
{
  "id": "binomial-choices", "schema_version": 1, "kind": "binomial",
  "params": {"n": 4, "a": 1, "b": 2}, "after_paragraph": 3,
  "fallback_md": "观察每个因子选 a 或 b，相同 b 次数的选择归成一项。"
}
```

```json
{
  "id": "tangent-slope", "schema_version": 1, "kind": "derivative_tangent",
  "params": {"curve_id": "quadratic", "x0": 1, "h": 0.5},
  "fallback_md": "改变两点间距，比较割线斜率与切点处的瞬时变化率。"
}
```

binomial：n 必须为 0..12 整数，a/b 为 -3..3 有限数；布尔、字符串不转数字。
组件初始选中 k=0；改变 n 后将 k 限制到 0..n，选中项属于局部视图状态。
用 Pascal 递推得到整数系数；展示 `C(n,k)*a^(n-k)*b^k` 及对应选择含义。
最多展示 32 个具体选择样本，不在 DOM 展开全部 2^n 个排列。
n=0 明确解释空乘积为 1；零底数零次幂按此多项式项的约定处理。
该约定不推广成“所有数学语境下 0^0 恒等于 1”。
负 a/b 的数值正负与组合数计数分开显示，避免把项值误认为选择数量。
tangent：curve_id 只允许内置 quadratic(x²) 或 cubic(x³)，不解析任意公式。
x0 为 -3..3 有限数，h 为 -1..1 有限数；曲线展示域固定为 [-4,4]。
h=0 时显示已知解析导数，禁止计算 0/0，也不假装完成数值极限证明。
二次与三次割线斜率分别可用 `2*x0+h`、`3*x0²+3*x0*h+h²` 稳定计算。
切线使用相应解析导数与点坐标；小 h 时不直接用两次函数值相减。
曲线采样最多 401 点；拖动不触发网络或 LLM 请求。
这些字段足以表达初值、变化对象、选项和降级文字；不需要通用状态图。

### 4.3 校验、版本与身份

后端按 kind 使用判别联合、严格数字与 extra=forbid；前端输入一律先视为 unknown。
响应每讲法最多 2 个附件、单附件编码不超过 8 KiB；这是建议初始预算。
限制必须在内容进入响应前生效；不能只等 React 渲染时拦截。
坏附件独立降级，不抛弃整段 lecture_md；未知版本显示安全文字替代。
fallback_md 仍走现有 Markdown 安全管线，不能用 innerHTML 直出。
after_paragraph 非法时放讲义末尾并记诊断；不把附件插到公式、代码或列表内部。
重用 LearningLecture 的原文偏移→完整 AST 节点规则，不能先删除标题再计段。
id 在同一 teaching_ref 内稳定；不能在每次 render 时用随机数重建。
teaching_ref 建议由服务端对规范化公开正文、depth/style、附件与检查点题面求摘要。
不包含 cached、时间戳、数据库当前 version，也不包含答案、expect 或评分 anchors。
它只负责区分内容，不是授权令牌，也不表示历史快照已永久归档。
旧讲法被替换且摘要无法解析时，后端应拒绝陈旧事件，不能绑定到当前内容。
小型可选字段向后兼容；修改 kind 的语义必须升 schema_version 并保留降级。
本轮不建设通用迁移器，第一版只接受 version=1。

## 5. 映射表、计算层与局部事件

### 5.1 Registry 的最小答案

需要编译期的允许类型表，不需要运行时注册服务。
拟议 `frontend/src/components/visualization/VisualizationHost.tsx` 归教域。
Host 接收 `spec/context/onEvent`；用 switch(spec.kind) 形成穷尽分派即可。
可保留 `isVisualizationSpec(unknown)` 类型守卫，必须检查每个必需字段及范围。
若采用映射表，需保证 kind 与 params 的类型相关性，避免一次泛型断言绕过检查。
只有两个分支时 switch 比 `registerPlugin()`、依赖容器和动态工厂更易审查。
不要创建“math/code/system”三级路由树；这些标签暂时不是运行时需求。
AI 选型只从允许 kind 中给建议；服务端验证后才可发布配置。
第一版可由人工挑选二项式材料和配置，不把开放式 AI 选型当上线前提。
Registry 元数据中的说明可未来用于提示词，但不能携带可执行函数。

### 5.2 计算与动画的具体落点

拟议 `visualization/binomial/model.ts`：纯函数 buildBinomial(n,a,b)，无 React/DOM。
拟议 `visualization/binomial/BinomialVisualization.tsx`：局部控件、选项、SVG 与 MathText。
导数接入后另建 `visualization/tangent/model.ts`，不预建 generic simulation engine。
视图一次收到新的参数，纯函数先算出确定结果；动画只插值位置、透明度等呈现属性。
取消动画、切换 reduced-motion 或后台挂起后，最终数值和选中项必须一致。
第一版没有自动播放需求就不加 timer；二项式选择变化可直接重绘。
未来 C++ 使用 trace[cursor] 快照；回退是切换已验证状态，不是运行反向 C++。
未来系统模拟的 tick、随机种子与调度规则在其内核；requestAnimationFrame 不决定模拟时钟。
纯函数提取是为了语义测试与复算，不要求现在把两个模型抽成同一接口。

### 5.3 本地事件契约

```ts
type LocalVizEvent = {
  protocol_version: 1;
  run_id: string;                // 一次挂载/探索会话，非 TeachingSession ID
  seq: number;                   // 从 1 单调递增，不是全局时间
  visualization_id: string;
  teaching_ref: string;
  elapsed_ms: number;            // performance 时钟，非认证学习时长
  action: "parameter_commit" | "selection_commit" | "reset" | "request_check";
  payload: Record<string, unknown>; // 实现时按 kind+action 分型并运行时校验
};
```

binomial parameter_commit：payload={n,a,b}；selection_commit：payload={selected_k}。
tangent parameter_commit：payload={curve_id,x0,h}；不需要 selection_commit。
reset：payload={}，恢复该 spec 初值；request_check：payload={}，只是申请理解检查。
不把 pointermove、动画帧或每个中间滑块值上报；在松开或键盘确认后发 commit。
本地 seq 用于顺序与去重，不假设不同 run_id 的事件可相互排序。
Host 绑定 teaching_ref/id，子组件不能指定另一个用户、块或知识点。
schema_version 是内容版本，protocol_version 是传输版本，二者变化原因不同。
MVP 不需要通用事件总线；回调即可，模型更新同步完成，网络摘要异步完成。

### 5.4 快照、暂停与回放的边界

二项式的快照是 `{n,a,b,selected_k}`；导数是 `{curve_id,x0,h}`。
不把 SVG 坐标、DOM 节点、动画进度、KaTeX HTML 写进业务快照。
需要本地撤销时保留最近 20 个已提交参数快照，重新纯函数计算即可。
当前没有暂停/继续的计算过程，不提供假装运行的播放控制条。
离散 trace 未来可定义 cursor/status，但其 trace_id/source_digest/semantics_version 属于该 kind。
不把探索摘要承诺为完整回放：只存统计就无法重建每次操作顺序。
若未来需要可审计回放，另行批准原始命令日志、版本冻结、限额与留存方案。
“摘要足够 AI 提问”和“事件流足够重放”是不同验收目标。

## 6. 与讲解、会话和证据集成的最小切割线

### 6.1 F2 MVP 的拟议修改窗口

| 所有权/文件 | 拟议改动 | 必须保持的边界 |
| --- | --- | --- |
| 教：`backend/app/schemas/teaching.py` | 增附件类型、BlockTeachOut 两个可选字段 | 不扩散私有评分字段 |
| 教：`backend/app/services/teaching.py` | 保存/合并附件、生成公开 teaching_ref、白名单输出 | 不重写现有深度风格缓存 |
| 教：`frontend/src/api/types/learning.ts` | 新增判别联合与 LearningTeach 字段 | 由现有 barrel 暴露 |
| 教：`frontend/src/pages/learning/useLearningTeach.ts` | 校验并保留新响应字段 | 旧后端缺省为 []，保留 generation 保护 |
| 教：`frontend/src/pages/learning/LearningContent.tsx` | 把附件与 teaching_ref 交给讲义组件 | 不把拖动状态提升到整页 |
| 教：`frontend/src/components/learning/LearningLecture.tsx` | 挂载附件、处理无 checkpoint 分支 | 保持检查点内容身份、段落定位与焦点 |
| 教：拟议 `frontend/src/components/visualization/` | Host、局部模型、二项式组件 | 小文件分工，不造单个大组件 |

上表是未来实施边界，不授权当前轮修改任何这些文件。
teaching.py 当前较长，落地时应把新增校验/摘要小能力放教域独立模块。
新增 service 必须登记 `docs/ARCHITECTURE.md`；不能藏在 shared 规避领域主责。
跨领域通用传输以后才考虑 shared；“多学科”仍然可以属于教域。
新增模型/Schema应基于当前包结构，不去修改已经拆掉的 models.py/schemas.py。
接口 barrel 如果需改动只做导出，安排单一所有权窗口，禁止多执行者并改。
内部 `_teaching.visualizations` 必须在 analogy_hit_version 缓存修复分支也保留。
`_save_teaching_variant()` 合并时整个快照一起保存，避免讲法正文和附件跨版本拼接。
降级讲解返回 `visualizations=[]`，不能沿用上一讲法的附件。
只给已审核样例挂配置；不能根据标题含“二项式”就自动命中所有相关材料。

### 6.2 未来探索摘要的 HTTP 协议

建议新增 `POST /api/learning/blocks/{block_id}/visualization-runs`，MVP 可暂不实现。
不复用公开 note 入口，不为每次拖动发 POST，不接入 WebSocket 或消息队列。
请求草案如下，客户端不得提交 user_id、correct、score、independent 或 stage。

```json
{
  "protocol_version": 1,
  "run_id": "client-generated-uuid",
  "visualization_id": "binomial-choices",
  "teaching_ref": "sha256-of-public-snapshot",
  "last_seq": 8,
  "summary": {
    "kind": "binomial", "actions_count": 8,
    "initial_params": {"n": 4, "a": 1, "b": 2},
    "final_params": {"n": 5, "a": 1, "b": 2},
    "observed": {"n_values": [4, 5], "selected_k_values": [0, 1, 2]},
    "check_requested": true
  }
}
```

summary.kind 必须与已授权配置一致；tangent 的 observed 只允许 x0_range/h_range。
actions_count 必须是有限非负整数，last_seq 与计数一致，集合去重且按领域范围限长。
服务端把观察标记为 client_reported；范围合法不证明学生真的做过这些操作。
初版每 run 只提交一次终态摘要；HTTP 超时重试必须重发完全相同的请求体。
服务端按当前用户+block_id+run_id 形成幂等 scope/key，并比较 payload hash。
同键同体返回同回执，同键异体返回 409；不能静默吞掉更新后的摘要。
复用 `services/idempotency.py`，不建立第二套幂等记录。
服务端验证用户、块、课程学科、附件存在、teaching_ref 和知识点关联。
旧快照不存在时返回 409/410 的明确错误，不回退到块的最新附件。
成功写 `LearningEvent(kind="explore", correct=None, score=None)`，detail 存规范化摘要。
知识点 ID 来自已验证配置；无映射保持空，不把整节课所有知识点都算“探索过”。
响应建议为 `{event_id,run_id,accepted_last_seq,recorded:true}`，不返回可冒用的成绩回执。
前端仅在读到成功响应后标“已记录”；失败保留内存摘要供主动重试。
不保证关闭网页时可靠发送；本地参数即时生效，摘要失败不阻塞阅读。
每用户每分钟建议 10 次、每请求 16 KiB；真正上线时明确限流与请求体边界。
现有 request_limits.py 只对上传/OCR 有限额，不能宣称已保护新的 JSON 入口。

### 6.3 如何保证不影响掌握、计划和归纳

保留 record_learning_event 对 explore 的跳过；禁止另行 add_evidence(source="explore")。
不要用 source=lesson/self 或 note 临时替代，否则重算可能改变前两档和校准状态。
验收要比较六档、evidence_count、calibrated、explained_at、wrong_count 的前后值。
不能只测“没有升到能独立做”，也不能只测写入当下，必须覆盖 backfill/recompute。
plan_completion 不接受 explore；不生成能当 watch/practice 完成的 attempt_ref。
扩展 GET events 的筛选白名单后，探索可见但不进入做题正确率和独立题数。
AI 提问采用显式摘要消费者；不是“写了 detail，所有提示词就自动知道”。
若接 summarizer，须同时调整 EVENT_KINDS 与 event_payload 白名单，并限制摘要长度。
AI 可说“你比较了 n=4 与 n=5”，不能说“你已理解组合数”。
AI 生成理解检查仍走已有服务端校验，不能采信客户端的“答对”事件。

### 6.4 答案隔离与会话后续窗口

数学交互能自行计算结果；仅隐藏页面上的答案文本不能防止构成实质提示。
MVP 只挂在讲解上下文，理解检查换新参数；不声称当前交互本身是独立测验。
冻结题库与附件若使用相同参数或同一结论，必须按辅助材料暴露审查。
会话扩展应在 FrozenQuestion 的公开附件字段中冻结资源，经 question_out/public_turn 输出。
已有 question_out 只给 id/prompt，hook、TaskCard、resume/detail 都需要对应窗口。
内容若提供提示，先服务端登记该 question_id 的帮助，再允许返回材料。
已有 reveal() 适合显式完整解析；不该为普通教学演示滥用 reveal 并泄露整份答案。
部分提示应使用单独的服务端帮助动作并参与 assisted 判定，不能依赖客户端开关。
现有 session_machine.py:484 会看服务端提示和 reveal 历史，可在此接入受控帮助事实。
不靠 detail.session_id 冒充控制器状态；不让 request_check 自动跳转 phase。
当前会话证据与块题证据的映射口径有差异，F2 不顺便重写六档政策。

## 7. C++ 执行可视化专项：技术评估，当前不开发

### 7.1 四条路线比较

| 路线 | 真正能提供什么 | 主要缺口 | 建议 |
| --- | --- | --- | --- |
| AST 静态分析 | 声明、语法结构、类型、源码位置 | 不直接给循环实际次数、别名变化或对象生灭轨迹 | 可作解析前端，不单独当运行引擎 |
| 受控原生执行追踪 | 某编译器/输入下的真实运行观测 | 隔离、插桩、调试信息、优化、UB、资源预算 | 成本最高，未来独立研究 |
| 教学解释器 | 显式受限状态、可解释错误、稳定步进 | 要实现并验证语言子集，容易“长得像 C++”却语义不同 | 自由输入需求确认后才立项 |
| 预设步骤数据 | 审核样例的确定播放与问题设计 | 不能任意改代码；轨迹可能与展示源码不一致 | 适合最早教学试点 |

AST 与解释器并不互斥：前者可以给后者输入；也可辅助受控插桩。
Clang 的官方介绍强调 AST 保留接近源码及标准的结构，适合源码工具；
它没有因此成为动态内存执行轨迹。[Clang AST 官方文档](https://clang.llvm.org/docs/IntroductionToTheClangAST.html)
我的技术判断是：仅凭 AST 不能直接回答每一步指针具体指向哪个存活对象。
受控执行也只能报告某次运行，不能把一次未报错解释为程序不存在 UB。

### 7.2 首次 C++ 试点的内容真值

固定源码、固定输入、固定语义说明、固定已复核轨迹作为一个不可拆分资产。
AI 可以提出解说和检查题候选，不能直接发布未经验证的状态转移。
每个资产需 `example_id/source_digest/trace_digest/semantics_version`。
另记录 `provenance`：manual_reviewed 或 isolated_toolchain，并记录验证工具版本。
源码编辑或输入改变后旧 trace 立即失效，不允许只换左边代码而继续右边播放。
未验证内容标“讲解草稿”，不展示为“真实执行”；第一版可完全不提供代码编辑器。
所谓“零执行风险”只覆盖不运行代码，不能覆盖错教语义、恶意配置或资源耗尽。
轨迹校验器还要验证对象引用、栈平衡、步骤上限及文本大小。

### 7.3 教学子集与明确排除项

第一组：初始化的整数变量、赋值、显式简单表达式、if、受限 for/while。
第二组：固定长度数组、边界检查、普通函数、值参数与有上限递归。
第三组：局部对象取址、解引用、引用绑定、别名；先不用机器地址。
第四组才加入 new/delete、简单 Node 与链表，并显式标记生命周期。
链表与堆分配不是第一组能力，不能和“整数排序”捆绑报价。
先排除模板、宏展开教学、STL 内部、异常、继承、多线程、并发、volatile、汇编。
排除 reinterpret_cast、指针整数互转、任意 I/O、文件、网络、系统调用与外部库。
表达式求值顺序不能默认左到右；第一版拒绝多副作用的模糊教学例子。
整数模型必须声明位宽和溢出规则；不得悄悄使用 JavaScript Number 代替完整 C++。
有符号溢出、空指针、悬空解引用、越界、未初始化读取应给出明确诊断并终止。
这代表教学子集的保守停止策略，不声称覆盖所有 C++ 标准允许或禁止的情况。

### 7.4 指针、对象与调用栈的建议局部模型

未来 C++ 内核最少需要 frames、objects、bindings、cursor 和 terminal_status。
对象字段候选为 `object_id/type/storage/lifetime/value`，storage 区分 stack/heap。
指针表示 `{target_object_id,offset}` 或 null，并保留失效目标身份用于解释 dangling。
引用表示绑定关系，不把它画成可以随意重新绑定的普通指针变量。
栈帧要有 frame_id/function/source_span/locals，递归的同名变量按帧区分。
生命周期至少区分 uninitialized/alive/destroyed，不把值 0 等同于未初始化。
逻辑地址如 O3+1 要注明是示意；不能冒充不同机器上的真实内存地址。
每步提供 source_span、执行前后快照或可验证增量、诊断；不只给自然语言故事。
回退通过快照或从起点重放确定转移实现，不构造“撤销 delete”的真实运行。
这些字段属于 C++ trace 子契约，不进入数学 params 或通用 VizBase。

### 7.5 执行安全与部署现实

任务书明确禁止服务端执行未验证的 AI 生成代码；本建议不放宽此限制。
不能在 FastAPI/uvicorn 进程或同权限子进程中 compile/run 任意 C++。
静态扫描、AST 白名单、编译通过、timeout 都不独立构成安全沙箱。
若未来允许受控执行，编译与运行都放到隔离 worker，禁网、无宿主凭据/生产 DB。
只读资产、临时写区、CPU/内存/输出/进程数限额、硬超时与进程树回收都要验收。
Windows 本地运行环境不能直接套用 Linux seccomp 命令；隔离方案需另行选型验证。
原生调试器或插桩进程不是权限隔离；Sanitizer 也不是沙箱。
AddressSanitizer 官方明确其运行库不面向安全敏感约束，不能代替隔离。
[AddressSanitizer 安全说明](https://clang.llvm.org/docs/AddressSanitizer.html#security-considerations)
UBSan 能检查若干未定义行为类别，但不能推论覆盖整个 C++ UB 空间。
[UndefinedBehaviorSanitizer 官方说明](https://clang.llvm.org/docs/UndefinedBehaviorSanitizer.html)
WebAssembly 提供宿主隔离边界，但线性内存中的相邻对象仍可能相互破坏。
因此 wasm 内存边界检查不等于 C++ 对象级指针正确性验证。
[WebAssembly 官方安全模型](https://webassembly.org/docs/security/)
浏览器 Worker 只能提供线程隔离与可终止性，不自动消除网络/宿主 API 权限。
若用 wasm，仍要约束 imports、内存、运行预算和结果真值，不能凭“前端执行”免审。
本轮不安装编译器、解释器、Docker、wasm 工具链，也不启动任何代码执行试验。

## 8. 对 Lead 分析的反对与修正

1. **反对直接增加 evidence source=explore。** 当前 DB CHECK、服务与响应均不支持。
   即使迁移成功，证据非空也可能改变“见过”和 calibrated；与“不参与六档”冲突。
   修正：探索先存 LearningEvent，和 KnowledgeEvidence 保持服务端隔离。
2. **反对“AI 生成预设步骤即可视作零风险方案”。** 不执行代码仍可能稳定地教错。
   修正：固定资产、源码/轨迹摘要、人工或隔离工具验证，AI 解说不拥有执行真值。
3. **反对“若 C++ 需要大改契约就说明设计错”。** 把数学状态扩展成对象生命周期本就不同。
   修正：只要求外壳稳定；允许新增 kind 的独立 params/trace 版本，不预先强塞兼容。
4. **修正“集成点只有三个”。** 缓存合并、公开白名单、hook 丢字段、会话冻结都是真切割线。
   修正：按第 6 节列变更窗口，分别验收学习页与会话，不用概念图代替接线成本。
5. **修正“两个组件后才允许所有抽象”。** 安全白名单和版本边界不能等第二次再补。
   修正：先固定接入约束，行为复用必须等两个真实消费者；两个数学组件不代表三学科。
6. **不接受“共用 20%”作为已测结论。** 目前只是直觉，不能据此承诺开发成本。
   修正：用第二组件新增文件数、测试差异和接线耗时回看抽象是否产生收益。

## 9. A/B/C 方案比较

评分 1..5，5 最有利；成本=投入较少，复杂度=负担较低，收益=近期教学收益。
权重：成本 25%、维护 25%、扩展 15%、复杂度 20%、收益 15%；均为当前技术估计。

| 方案 | 成本 | 可维护 | 扩展 | 复杂度 | 收益 | 加权分 |
| --- | --- | --- | --- | --- | --- | --- |
| A 轻量：组件直接接讲解，第二个后再抽取 | 5 | 3 | 2 | 5 | 4 | 3.90 |
| B 平台：统一 Schema/Registry/事件状态与回放引擎先行 | 1 | 2 | 5 | 1 | 2 | 2.00 |
| C 附件契约：小外壳、独立模型、探索通道延后 | 4 | 4 | 4 | 4 | 5 | 4.15 |

A 的 3.90 是在它仍遵守基本安全校验的前提下，不包含随意 eval/无校验配置。
B 的扩展高分是潜力，不表示现在已经消除了 C++ 语义与沙箱成本。
C 与 Lead A+ 的差别：不把事件写证据、不承诺全学科统一状态、不预建运行时 Registry。
估算假设：熟悉仓库的一名执行者、现成审核样例，包含相应测试但不含 F1/C++。
A 约 3..5 人日；B 约 12..20 人日且语义目标仍不充分；C 约 4..6 人日。
C 的范围：二项式计算/界面约 2..3 日，附件与缓存接线约 1..1.5 日，验收约 1..1.5 日。
这些不是并行后的日历承诺；共享文件串行窗口、F1 优先级与门禁等待会增加历时。
导数实际开发另估 1..2 日；探索持久化约 2..3 日；会话受控材料约 2..4 日。
原生沙箱或教学解释器不能按上述组件工时估算，应单独需求冻结与概念验证。

## 10. 风险清单：按概率 × 影响排序

概率与影响各 1..5；分值用于本轮排序，不是统计事故概率；同分优先处理教学真值。

| 排名 | 风险 | P×I | 触发/证据 | 缓解与验收 |
| --- | --- | --- | --- | --- |
| 1 | 交互显示了当前检查题答案，却仍认证独立 | 4×5=20 | 组件本地可计算结论；session 有服务端 assisted 规则 | 新参数检查、内容隔离审查、受控帮助先登记 |
| 2 | 探索被混入证据，污染六档或校准状态 | 4×5=20 | calculate_understanding 按 rows/correct 推导 | explore 独立 kind，重算前后所有认证字段不变 |
| 3 | AI 预设 C++ 轨迹与源码语义不符 | 4×5=20 | 配置合法不等于执行正确 | 固定资产、摘要绑定、状态转移复核 |
| 4 | 风格切换或恢复时正文、附件和事件串版本 | 4×4=16 | 当前快照可切换、组件 key 重建 | 快照合并、teaching_ref、拒收陈旧事件 |
| 5 | 只加字段没接 hook/白名单，无 checkpoint 时附件丢失 | 4×3=12 | 已查到三处显式字段筛选/回退 | 真 HTTP→hook→两分支浏览器链路 |
| 6 | 平台抽象提前锁定错误状态模型 | 3×4=12 | 数学参数与 C++ 生命周期差异大 | 外壳小契约、真实复用后提取行为 |
| 7 | 数值边界导致 NaN/错误系数/割线精度误导 | 3×4=12 | n=0、负值、h≈0 | 有界输入、稳定解析式、边界与性质测试 |
| 8 | 动画或图形挤占阅读，键盘/读屏无法操作 | 3×3=9 | 图形有信息但无文字等价物 | 原生控件、文字结果、reduced-motion、手机验收 |
| 9 | 上报重复、断网丢摘要、伪造观察被 AI 当成绩 | 3×3=9 | 异步网络与客户端非可信 | 单终态幂等、明确回执、client_reported 标签 |
| 10 | 任意 C++ 编译/执行突破宿主或耗尽资源 | 1×5=5 | 本轮禁止执行，概率低是因范围被排除 | 保持禁令；放开前独立隔离验收 |

第 10 项一旦批准自由执行，概率重新评估为至少 3，不能沿用本表低排序。
风险负责人建议：教学隔离与契约归 Codex 复核，样例内容归 Lead 组织学科验收。

## 11. 后续可执行验收与本轮交付核验

未来单元验收：二项式系数对称/行和、展开和与直接幂一致，覆盖 n=0、零值和负数。
导数若实施：解析斜率、h=0、正负 h、小 h 与有限坐标，不靠截图判断数学正确。
契约验收：拒绝未知 kind/version、NaN、布尔数字、超长文本、重复 id 和非法关联。
缓存验收：并发两讲法保留各自附件、缓存命中 ID 稳定、降级不串用旧资源。
隔离验收：附件响应不含 expect/answer/anchors；本题同参数材料不得绕过帮助认证。
浏览器验收：无 checkpoint/有 checkpoint 两路径，切块/快速换讲法/刷新/失败降级。
交互验收：键盘可调参数、有文字结果、取消动画与减少动态设置不改变数值终态。
事件验收若启用：同键同体不重复、异体 409、陈旧快照拒绝、断网不阻塞阅读。
证据验收：事件保存、历史回填、完整重算后六档及校准字段不受探索影响。
计划验收：explore 回执不能完成 watch/practice；正确率和独立题数不受操作数量影响。
未来门禁命令仍为仓库根目录 `python scripts/quality_gate.py`，fast 不替代完整验收。
全量门禁要在所有执行者停止写入后独占运行，并按 CPU 红线调整 worker 数。
本轮只有静态阅读、官方资料核验与本文的格式/范围校验，不运行 pytest/build/截图。
未运行全量门禁：当前轮是只读设计且活动 Codex 未停止，不满足项目独占前提。
因此本文不报告代码测试 PASS，不借用 STATUS 中任何历史测试数作为本轮成绩。
按本轮“唯一写入文件”约束不更新 STATUS/ARCHITECTURE/检查点，交接由本文承载。
交叉质疑优先议题：接受附件模式否、探索是否独立于证据、C++ 谁负责验证真值。
正式实施前再确定审核样例、教学目标和验收负责人；本稿不自行启动下一阶段。
