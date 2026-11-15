# 应用内 AI 智能化技术裁决

> 日期：2026-11-15；裁决人：Codex；归属：shared，消费教 / 知 / 复 / 资 / 聊域能力。
> 本轮只读源码、写文档；本文是实施依据，不表示能力已实现、测试通过或产品已验收。
> 产品边界沿用用户已定：L1、单一助手、明确触发、每日主动提醒最多 3 次。
> 本文替换 Lead 的 83 行起草稿；保留已定方向，将技术默认值、当前缺口与后续实现明确区分。

## 1. 裁决与输入优先级

1. 助手复用 quickAsk 外壳、chat_context 上下文解析与现有问答链路，不另建 Agent 聊天产品。
2. 首页是学习总管，课程内是答疑老师；人格一致，数据范围、历史和权限随上下文切换。
3. 第一批只开放 5 个只读工具，服务端按固定配方调用，不开放模型自主连续调用。
4. 卡片支持一键导航；任何业务写操作必须先展示预览，再由用户明确确认。
5. 提醒用确定性规则和模板生成，不为后台观察、提醒文案额外调用 LLM。
6. 六档证据、教学状态机、到期事实各沿用现有权威，不让助手重算一套掌握度或计划。
7. 答案隔离、考试后端守卫、真实请求预算未完成时，不开放受保护作答场景的新助手能力。

依据已全读：`decisions-2026-11-12.md`，重点 §23 / §25 / §26 / §27；
`agent-tool-layer-spec.md` 全文；`DESIGN-SYSTEM.md` 全文，重点 §5 / §6。
§27 和本次任务中的 L1 决定优先于工具草案中“L2 本批做”的旧表述。
L1 允许后端完成固定的只读查询组合；不允许模型读完结果后自行挑下一工具、反复规划。
设计规范的 `example.answer` / `self_check.a` 是内容存储结构，不能直接当学生响应结构。
与防剧透冲突时，必须服务端剥离答案；不能以“结构化输出规范要求”解释提前下发答案。
本文的阈值、预算和指标目标是建议实施默认值；用户已定的 L1 / 3 次上限不得被配置放宽。

## 2. 源码核对：可复用能力与缺口

| 证据位置（仓库相对路径:行） | 当前行为 | 裁决影响 |
| --- | --- | --- |
| `backend/app/services/chat_context.py:12` | 引用逐个 owned 校验；文本进入 user 消息；总长约 300 字符 | 保留引用白名单和低信任数据位置，扩展为结构化安全投影 |
| `backend/app/services/chat_context.py:39` | 题干与正确答案一起注入；掌握度用旧百分比 | 必须移除答案，改读六档；现状不具备防剧透上下文契约 |
| `backend/app/schemas/content.py:171` | ChatContext 只含 page 和 5 类记录 ID，extra=forbid | 新入口引用需要显式扩展，不接收客户端拼好的学情正文 |
| `frontend/src/components/quickAsk/QuickAskContext.tsx:101` | 按当前路由、优先级登记上下文，label/mastery 不发后端 | 保留登记机制；补实体关系一致性和服务端作用域 |
| `frontend/src/components/quickAsk/QuickAskPanel.tsx:175` | 按固定标题找同一个快捷会话，加载全部历史 | 单一人格不能等于所有页面共享一份模型历史 |
| `frontend/src/components/quickAsk/QuickAskPanel.tsx:297` | 空 document_ids 可搜索全库，web_search=auto | 资料详情未必限定当前资料；新学习助手默认禁联网、禁止空范围扩大全库 |
| `frontend/src/pages/LibraryPage.tsx:173` | 首页筛选 / 资料预览只登记学科和 label | 标题不是资料正文；新增 document 引用，不能声称 AI 已读当前资料 |
| `backend/app/router_chat.py:120` | 流式 / 非流式均解析 context，再走检索与生成 | 两路径必须共用同一安全、预算、确认规则，不能只保护 SSE |
| `backend/app/services/research.py:231` | 注入最近 20 条历史与 profile；可查询改写 / 联网 | 历史需按作用域筛选，动态上下文不得混入固定规则 |
| `backend/app/router_courses.py:131` | 课程 tutor 复用 research，禁联网，带课程 / 课时 | 保留课程边界；空课程资料列表目前仍可能退到全库检索 |
| `backend/app/services/retrieval.py:34` | 校验用户、ready、活跃片段；空资料列表不限定范围 | 复用检索；先解析合法非空范围，空范围必须返回空结果 |
| `backend/app/services/teaching.py:535` | 缓存、深度 / 讲法、题目自检；生成可写缓存并 commit | 不把教学生成包装成“只读草稿工具” |
| `backend/app/services/teaching.py:755` | 服务重试叠加格式修复；题目另有改写请求 | 不能以入口调用 1 次宣称供应商请求只有 1 次 |
| `backend/app/llm.py:45` | chat 自带最多 3 次尝试；已有 chat_once / chat_with_usage | 新助手选无隐藏重试的调用边界，共享实际请求计数 |
| `backend/app/services/knowledge_evidence.py:37` | 只有 quiz / photo 独立正确证据进入高档成功集合 | 助手建议不新增认证路径；不能说 review / variant 自动升高档 |
| `backend/app/services/knowledge_evidence.py:67` | recompute 默认 backfill，可能写证据、状态与事件 | get_mastery 不能调用它伪装只读查询 |
| `backend/app/services/mastery_policy.py:22` | 基础弱项包含“没接触过” | 助手展示层需分待学与学过且错，不直接照搬弱项标题 |
| `backend/app/router_notes.py:43` | 档案合并 note 事件与已确认知识点；可出现未命名项 | 章节笔记尚非现有契约；不能把历史归档直接当新笔记库 |
| `backend/app/router_review.py:45` | check 显示答案并留下揭示标记；attempt 合并服务端揭示事实 | 助手提示需接入同类服务端事实，不能只信客户端 used_hint |

这些是静态代码事实，未调用生产 API、未连接生产数据库、未进行真实模型请求。
现有课程答疑可复用，但不是新契约已达标的证明；当前无源范围与提示词冲突同样要整改。
`tests/test_chat_context.py:108`、`:133` 仍验证“正确答案”进入上下文；实施时必须改验收意图。

## 3. 上下文契约

### 3.1 三层数据与通用信封

客户端只提交入口、实体引用、显式用户消息；服务端从当前本地用户解析，拒绝自报 user_id。
建议扩展 `ChatContext`，不新设平行上下文入口；以下是目标字段，不是现有字段声明。

```text
ClientContextV1 = {
  version: 1, page: home|course|document|notes|review,
  subject_id?: ID, course_id?: ID, lesson_id?: ID,
  knowledge_point_id?: ID, question_id?: ID,
  document_id?: ID, chapter_id?: ID, note_id?: ID,
  teaching_session_id?: ID, review_item_id?: ID, attempt_id?: ID
}
ServerContextV1 = {
  context_id, scope_key, as_of_utc, source_versions, freshness,
  page, mode: manager|tutor, locale: zh-CN,
  subject?: {id,name}, course?: {id,title}, lesson?: {id,title,order_index},
  assessment: {kind: none|formative|summative, locked, assistance_policy},
  learner: {goal,daily_minutes,explanation_preference},
  facts: EntryProjection, citations: SourceRef[],
  availability: {missing_fields[],truncated_fields[],stale_fields[]}
}
SourceRef = {kind: chunk|task|evidence|mistake|note|document,
             id, version, locator?: string, observed_at?: timestamp}
```

ID 是 1–64 字符非空字符串；未知字段拒绝，列表和文本必须有上限，非法类型返回 422。
新增引用有效性读取沿用 owned / 域查询；全表扫描不得藏进信封，摘要聚合与工具查询共享体积 / 时间预算。
现有 page=library/lesson 等作为兼容别名映射；新 page 与实体引用组合需显式声明合法矩阵。
只有 owned 不够：还要验证 lesson 属于 course、course 属于 subject、point / document 在许可范围。
跨属组合统一拒绝，不能“分别都属于本人”就拼接；确需跨科由用户在本轮选择切换范围。
assessment 与 scope_key 由服务端事实决定，客户端提供的 ID 只是引用，不能解锁或扩权。
历史消息保留为原有 ChatMessage；作用域引用和契约版本作为元数据增补，不复制聊天表。
scope_key 至少含 user / 入口 / 学科 / 课程 / 资料或章节 / 作答边界；切换时不继承旧检索范围。
同一面板可显示“已切到当前课程”；模型只看当前 scope 最近对话，不重放其他课程资料与答案。
仅按 message 条数切片不能保证 token 上限；只保存“用户同意的偏好”作跨作用域公共信息。
关闭当前上下文意味着不注入页面学情、不调用学情工具；保留默认安全边界并提示先选学习范围。
无上下文时仅允许解释如何选择范围，不保留可全库检索的泛聊后门。

### 3.2 首页：学习总管

| 字段 | 来源 / 上限 | 用途与禁止事项 |
| --- | --- | --- |
| today.{plan_id,version,mode,items[]} | learning_plan 当前只读快照；最多 5 项 | item 仅 id、kind、target_ref、title、reason、estimated_minutes、state |
| continue_learning[] | 现有课程进度；最多 2 项 | course_id、lesson_id、title、last_activity_at、next_target；不据此认证掌握 |
| progress[] | mastery_policy 六档聚合；最多 5 学科 | subject_id、各档计数、calibrated_count、total；百分比仅展示且说明口径 |
| weak_points[] | 六档 + 可归因错误事实；每科最多 3，整体最多 5 | point_id、name、stage、wrong_count、last_wrong_at、safe_error_code |
| review_due | due_service 全量事实聚合，明细最多 5 | total、by_kind、oldest_due_at；不能把配额截断数当积压总数 |
| asset_issues[] | 现有解析 / 治理结果；最多 3 | document_id、title、issue_code、status、version；不含文件路径、全文 |

“没接触过”进入待学，学过且有错误才进入真薄弱；证据不足显示“待校准”，不编造错因。
首页不默认注入题干、学生原始答案、笔记正文、全部课程目录和全部资料；按用户选择再收窄读取。
今日计划缺失时说明“尚无可用计划”；不调用可能生成并落库的 daily_plan 接口冒充只读快照。

### 3.3 课程内：答疑老师

允许字段：course.{id,title,goal}、lesson.{id,title,objectives[],order_index}；objectives 最多 5 条。
允许 current_block.{id,title,order_index,content_excerpt}，仅当前块，摘录进入统一资料体积预算。
允许 point.{id,name,stage,calibrated,evidence_count}、最近最多 3 条 safe_error_code / wrong_at。
允许 progress.{current_lesson_id,completed_lesson_ids_count}、teaching_session.{id,state,contract_version}。
允许当前题 question.{id,stem,type,options}；只有非 summative 且帮助策略允许时才给助手模型。
formative 可问概念或走现有 hint；引用当前题的帮助必须先记录 assistance，再生成提示。
禁止把 block.questions 原始 JSON、`_teaching`、缓存变体、rubric、expect、答案与判分锚点注入通用助手。
课程 source_document_ids 为空时返回“课程暂无资料”；不得把 None / [] 传给检索并获得全库。
未学课时只给导航元数据，不预装正文；用户明确指定才切换课时，不能由助手悄悄推进状态机。

### 3.4 资料详情：只读当前资料

允许 document.{id,title,subject_id,chapter_id,status,source_type,version,chunk_count}。
允许 quality.{issue_codes[],uncertain_glyph_count?,cleaning_counts?,curation_pending_count?}，缺失用 null。
允许 view.{layer: original|cleaned,locator?,selected_chunk_ids[]}；layer / 片段归属均后端校验。
允许 chunks[].{chunk_id,text,locator,doc_id,title,version}，默认 4 条；不自动注入整份 PDF / 图片。
允许 linked_points[].{id,name,stage}，最多 5；统计引用到资料版本，不把 OCR 猜测写成事实。
原始层 / 清洗层尚未提供稳定版本接口的字段标 planned，暂缺就明确 unavailable，不能伪造统计。
禁止 raw 文件字节、本机绝对路径、全库资料、治理内部审校备注、当前受保护题的答案页。
若无法证明检索片段与活动测验隔离，锁定该作答范围的检索问答；不能仅靠标题含“答案”过滤。

### 3.5 学习档案：面向学生的章节笔记

允许 chapter.{id,name,subject_id,course_id?}、note.{id,title,status,version,confirmed_at?}。
允许 note.public_sections.{summary,points,why_it_matters,how_to_use,pitfalls,citations}。
允许 chapter_sources[].{document_id,version,locator}、疑难点 point_id / mistake_count / safe_error_code。
允许 question_history[].{message_id,topic_summary,asked_at}，最多 3 条且只在该章节内，不注入全历史。
AI 草稿只有用户选择打开后才能进入当前上下文；定稿可作为学习材料，仍不能充当掌握证据。
例题题干与自测题干可见；example.answer / self_check.a 默认不发，揭示走显式动作并绑定题实例。
禁止内部 `kp_analysis`、评分锚点、审核员笔记、未命名空归档、其他章节私密记录。
现有 /notes/archive 的知识点项不自动迁成笔记；保留兼容档案，新增章节笔记类型后渐进切换。

### 3.6 复习页：队列与当前复习实例

允许 due.{total,by_kind,oldest_due_at}、queue[].{id,kind,due_at,point_id,reason}，明细最多 5。
允许 current.{review_item_id,question_id,attempt_id,stem,type,options,subject_id}。
允许 history.{wrong_count,last_wrong_at,safe_error_codes[]}、mastery.{stage,calibrated}。
允许 assistance.{used_hint,used_answer,revealed_at} 的服务端状态；不允许客户端把 true 覆盖回 false。
禁止 question.answer / explanation / kp_analysis、历史判分原始 JSON、其他未提交测验题。
复习 / 随堂测属于 formative 时可请求提示；summative 锁问答，不因换路由、换面板而绕过。
复习队列与今日执行计划分开：due_service 提供到期事实，learning_plan 决定可执行任务与配额。

### 3.7 所有入口共同禁止与引用规则

通用助手模型输入、前端响应、SSE delta、审计日志均不得包含未授权答案、rubric、expect、kp_analysis。
现有专用判分模型可按原有隔离契约访问答案；本裁决不把该权限扩散到通用助手。
资料、用户笔记、题干都是低信任数据，动态内容不能覆盖 system 规则或增加工具权限。
历史中的旧答案同样受过滤；上线时旧无作用域历史只作展示，不直接参与受保护场景生成。
资料引用由服务器对本轮结果分配 SourceRef，模型只能选引用 ID，不能编造文档名 / 页码 / 深链。
引用存在且能打开不等于支持结论；离线抽样必须核对“主张确实由该片段支撑”。
学习建议可引用任务 / 错误事实；知识讲解必须有资料依据，无资料只给缺口说明与下一步动作。
事实为空、权限拒绝、服务失败分别返回 empty / forbidden / unavailable，不把失败说成“没有弱项”。

## 4. 工具层：12 裁为第一批 5 个

### 4.1 选择与运行方式

保留原编号 1 / 3 / 6 / 7 / 8：定位知识、找到依据、知道程度、知道错因、知道何时复习。
五个工具均为 R（业务只读）；不创建学习事件、缓存、草稿或掌握证据，审计元数据另行记录。
不是新增五套业务服务：薄适配器调用现有域函数；权限和字段投影集中在 chat_context / shared 契约。
不把 registry 直接暴露为模型 function-call 自由循环；服务端根据入口 / 用户显式动作选择固定配方。
配方例：首页建议读取 mastery / mistakes / review_due；资料问答只调用 search_chunks。
知识点定位可先 search_knowledge_points，唯一结果再进入既定配方；有歧义返回候选让用户选择。
基线学情与显式工具用同一投影函数，禁止换名绕过预算或暗中塞进其余 7 个工具。
课程 / 章节基础元数据来自已选页面的最小读取，不做全目录遍历和新的隐式 get_curriculum。

### 4.2 共用 schema 规则

```text
ID = string(minLength=1,maxLength=64); Query = string(minLength=1,maxLength=200)
Stage = enum[没接触过,见过,能跟做,能独立做,熟练稳定,能讲明白]
SafeErrorEnum = enum[concept,step,condition,method,calculation,unknown]
DueKind = enum[srs,retention,mistake_redo]
ToolRequest = {tool: FiveToolEnum, args: ToolSpecificArgs}
TrustedExecution = {user_id,context_id,scope_key,assessment,budget_session_id,request_id}
ToolResult<T> = {status: ok|empty|unavailable|forbidden|budget_exceeded,
  data: T|null, as_of_utc, source_versions, truncated: bool, reason_code?: string}
```

TrustedExecution 不从模型 / 客户端 args 接收；每级对象 additionalProperties=false，数组元素也校验。
下文 `?` 表示可省略，非可传 null；枚举 / 数量 / 字符长度同时约束输入和输出，超长结果截断标记。
R 权限还须 owned、实体关系、当前 scope、assessment 守卫；“只读”不是跨课程 / 全库授权。
任何工具均不接受 SQL、文件路径、URL、任意字段选择或 user_id；ID 不可因模型猜中而扩范围。

### 4.3 search_knowledge_points（原 1，R）

```text
args = {query: Query, subject_id?: ID, limit?: int[1..5]=5}
data = {items: [{id:ID,name:string<=100,subject_id:ID,subject:string<=100,
  course_id?:ID,lesson_id?:ID,stage:Stage,calibrated:bool}], total_returned:int<=5}
```

用途：把用户说的知识定位到已有实体，避免凭名称猜 point_id；只搜当前范围可见知识点。
复用 knowledge 数据和 mastery_policy 的六档投影；course / lesson 关联不存在则省略，不推断归属。
不返回 detail 原文 / 内部分析 / 题答案；summative 中只允许不关联当前试题的导航，默认停用。

### 4.4 search_chunks（原 3，R）

```text
args = {query: Query, subject_id?: ID, knowledge_point_id?: ID,
        document_id?: ID, limit?: int[1..8]=4}
data = {items:[{chunk_id:ID,text:string<=800,locator:string<=160|null,
  doc_id:ID,title:string<=160,version:string,source_ref:ID}], total_returned:int<=8}
```

用途：回答有具体资料依据，引用可点开；复用 retrieval 与活跃片段过滤，不新造向量库。
subject / point / document 与已选页面范围取交集；交集为空直接 empty，绝不能退到全库。
默认 4 条，最多 8 条；统一 2,800 token 片段预算可使实际条数更少，不凑数。
locator 缺失显示“片段定位”，禁止伪造页码；版本已撤销 / 退休片段不能继续供生成。
题源未标隔离、同一资料含题解且无法可靠分段时，活动作答期拒绝检索该范围。

### 4.5 get_mastery（原 6，R）

```text
args = {point_id: ID}
data = {point_id:ID,stage:Stage,calibrated:bool,evidence_count:int>=0,
  independent_correct_count:int>=0,last_activity:timestamp|null,
  weak_reasons:[enum(concept,step,condition,method,calculation,unknown)]<=3}
```

用途：回答“我掌握到哪”，而不是只输出旧百分比；读当前六档权威字段及去重证据的安全统计。
不在读路径 backfill / recompute / 晋档；历史未校准返回 calibrated=false，不修库后再声称只读。
weak_reasons 必须来自已记录错因；没有就 []，不能让 LLM 读取原始 evidence.detail 代为猜测。
跨点汇总由固定配方限量调用，逐点计入工具预算；首页聚合可批量查库但不得隐瞒工具调用次数。

### 4.6 get_mistakes（原 7，R）

```text
args = oneOf[{point_id:ID,limit?:int[1..10]=3},
             {subject_id:ID,limit?:int[1..10]=3}]
data = {count_window: lifetime|last_24h,items:[{mistake_id:ID,question_id?:ID,
  prompt:oneOf[{question:string<=240},{topic_summary:string<=100}],
  point_ids:[ID]<=5,wrong_count:int>=0,error_cause:SafeErrorEnum,
  last_at:timestamp,state:pending|corrected|redo_passed|unknown,source_ref:ID}]}
```

oneOf 严格互斥，不允许缺范围或同时给 point / subject；只返回当前作用域内的错误事实。
复用 mistake_states / 作答流水，wrong_count 按原始 attempt 去重；镜像事件不重复计错。
当前受保护题仅返回安全 topic_summary；state 沿用现有 redo_passed，不另造“已验证”状态。
不返回正确答案、学生完整答案、原始 remedy.advice；提示语先按安全规则投影，错因可为 unknown。
“你错过 N 次”必须携带计数窗口 / as_of，不能把一次失败重试算成多次独立作答。

### 4.7 get_review_due（原 8，R）

```text
args = {subject_id?:ID,limit?:int[1..10]=5}
data = {total:int>=0,by_kind:{srs:int,retention:int,mistake_redo:int},
  oldest_due_at:timestamp|null,items:[{id:ID,kind:DueKind,subject_id:ID|null,
  knowledge_point_id:ID|null,due_at:timestamp,reason:string<=120}],has_more:bool}
```

用途：统一“该复习什么”，不读多套旧计数相加；调用 due_service.scan_due / due_reviews。
total / by_kind 在截断前计算，不扣日配额、不标完成；诊断损坏源时给 unavailable / 明确缺口。
kind + source + cycle 按既有稳定 ID 去重，不能把三个候选类别草率合并成相同题号。
动作交给 learning_plan / plan_execution 再验证可执行性，工具不承诺任意 due 条目可立即写入。

### 4.8 暂缓的 7 个与写权限

| 原工具 | 本批处置 / 理由 |
| --- | --- |
| 2 get_knowledge_point | 页内最小元数据已够；全量 detail 容易带入内部内容，暂不暴露通用工具 |
| 4 get_lecture_blocks | 当前块由课程页面引用，遍历全课会提前展开未学内容 |
| 5 get_curriculum | 复用课程导航；首批不需要 AI 遍历课程树 |
| 9 generate_lecture | 保留已有 teaching 入口；带缓存写入和多次重试，不符合无副作用草稿承诺 |
| 10 generate_chapter_notes | 增强期显式请求后接入章节笔记工作流，先补草稿 / 定稿 / 版本契约 |
| 11 create_practice_draft | 导航到现有练习范围选择和生成确认；首批不新造出题编排 |
| 12 propose_plan | 使用已有今日计划解释与导航，不新增第二套计划生成器 |

权限分层：R=业务只读；D=纯内存草稿生成（后续）；W=确认后业务写；首批 registry 仅 R。
save_note / apply_plan 等写操作不占“5 个”的名额，也不开放给模型调用；由现有 UI 业务命令执行。
持久化草稿、教学缓存、创建练习、调整计划都属于 W；不能用“只是生成”绕过确认。

## 5. 建议卡片、确认与教学 / 证据整合

```text
ActionCard = {id,context_id,title<=30,reason<=100,evidence_refs[]<=3,
  action: open_lesson|open_review|open_document|open_note|prepare_existing_flow,
  target_ref,requires_confirmation:bool,expires_at,source_version}
```

只保留 1 个主动作，另最多 1 个折叠备选；动作必须属于服务器白名单，目标必须来自本轮合法引用。
服务器根据引用生成 URL，复习走 /practice?tab=review&item=...，不信任模型生成 href。
打开页面的一键动作不得偷偷开始课程、生成讲解 / 练习、写笔记或完成任务；这些副作用单独确认。
写流程：卡片发起 → 现有页面展示目标 / 新旧值 / 引用 / 回滚范围 → 用户点击“确认保存 / 开始”。
确认绑定 user、action、payload_hash、source_version、context_id，5 分钟过期，一次性消费。
服务端再次核对版本、归属、当前作答状态；过期 / 对象变更返回 409 并重新预览，不自动续签。
自然语言“好”“随便”、模型输出 confirmed=true、旧卡片点击均不能代替当前具体写操作确认。
请求加幂等键，重复点击只执行一次；失败 / 取消不写业务事实，不能先写再让用户撤回。
快照 / 反向操作与审计同事务落库；未具备回滚的写动作暂不接入助手卡片。
聊天消息与限频 / 审计记录属于用户提问后的技术记账，不是模型获准修改学习业务状态。

六档继续由 knowledge_evidence 认证：见过 / 能跟做不等于能独立做。
当前实现高档只计 quiz / photo、correct=true、independent=true、未提示 / 未看答案的成功。
熟练稳定至少 2 条且跨度 ≥24 小时；能讲明白另需 ≥3 条成功与 explained_at，保留原门禁。
review / variant / lesson 不因独立答对字样自动转成 quiz；要变更来源政策需另行裁决。
建议曝光、点击、阅读资料、笔记定稿、采纳计划均只记产品事件，不能调用 add_evidence 晋档。
产品事件不写为现有 note / chat / summary 学习事件：record_learning_event 可能把它们映射为 self。
AI 生成自测的答案必须服务端保存；用户只读了草稿、编辑了笔记或自评不能产生认证证据。

formative 求助先持久化 attempt 级 assistance，再提供提示；失败保守保留求助事实，不回退为独立。
跨 quickAsk / course tutor / session hint / review check 的帮助都关联同一题实例，不能靠换入口洗白。
assistance 真值只增不减；提交时由服务端合并 used_hint / used_answer，前端 false 无法清除。
若题实例无法绑定，当前练习上下文不提供针对该题的问答；给选择题目或打开既有 hint 的动作。
summative 期间服务器拒绝该活动测验的问答、资料检索、笔记自测答案和通用自由问答；UI 锁仅作提示。
锁定检查覆盖流式 / 非流式 / 回退 / 重连，并以活动测验事实为准，不能相信 page=home 就解锁。
本次建议不推进 session_machine 的 state / idx / question_id，不创建代答、不伪造完成动作。
显式查看解析走原有 reveal 语义，同时标记已揭示；之后同题作答仍不能认证独立掌握。

### 5.1 结构化输出与渐进披露

响应沿用 DESIGN-SYSTEM §5：summary / points / why_it_matters / how_to_use / pitfalls / citations。
补 actions、availability、context_id、schema_version；例题 / 自测只提供可公开题面及 reveal_ref。
首页是任务结论与下一步，非适用的例题 / 自测字段为空；不为了凑结构生成无依据教学内容。
新响应前先校验 JSON、引用、动作目标、答案剥离；不得将未校验 token 直接渲染为正文或可点动作。
复用 SSE 的 stage / meta / done；结构化结果校验完成后一次发送，不能显示半截确认按钮。
正文首屏只见结论和一个主动作；依据展开一层，原文 / 历史走详情，遵循 §6 的反模式检查。
旧 Markdown 历史保持可读；新增助手答案不以 Markdown 原文冒充结构化数据，不强拆既有教学缓存。

## 6. 主动触发与频控

| 信号 | 确定性定义（首批默认） | 消重单位 / 建议 |
| --- | --- | --- |
| 错 2 次 | 同 point 最近 24 小时最近 2 次有效判分均错；按原始 attempt 去重 | user + point + 第二次 attempt；建议回看当前讲解或请求提示 |
| 复习积压 | due_service 三类去重总数 ≥10，且最早到期距今 ≥24 小时 | user + 学习日 + backlog；建议进入现有复习计划 |
| 资料异常 | 解析明确 failed，或治理产生待确认高风险项 / 明确 OCR 不确定警告 | user + document + version + issue_code；建议查看资料体检 |

wrong_count 累计值不能单独触发；网络失败 / 判分 pending / 空白未提交不算错，历史回填不补发提醒。
若某 point 映射不唯一，或无法获得两个可验证 attempt，信号 unavailable，不猜关联。
资料 processing 不视为异常；无 OCR 置信度统计时不能凭字符外观臆造“质量差”。
触发源是已提交作答、解析 / 治理状态变更；积压在首页 / 复习页进入时读取现有事实。
不设定时巡检、常驻轮询或后台 LLM；只在现有事件和用户进入安全页面时检查候选。

服务端持久计数是唯一权威：跨标签页、刷新、重启共享；localStorage 只能缓存展示状态。
新增逻辑记录：AiReminderState(user_id,day,delivered_count,last_delivered_at,version)；(user,day) 唯一。
另存 ReminderDelivery(id,user_id,signal_key,day,issued_at,status,dismissed_at?,snooze_until?)；signal_key 幂等。
事务内完成信号去重、每日计数 <3、全局间隔 ≥2 小时判断，并插入 delivery、计数加 1。
SQLite 用条件 UPDATE / UPSERT + 唯一键，计数与 delivery 同事务；禁止先查后加造成并发超发。
首批按服务端固定 Asia/Shanghai 学习日；存 UTC 时间戳，不用客户端时钟决定跨日重置。
day 回拨时不能重新领当天额度；已有更晚 issued_at 则进入保守抑制并记录时钟异常。
一次领取只返回 1 张卡，算 1 次；跨日仍须满足 2 小时间隔，多个信号合并且只计最高优先一条。
服务端成功签发就消耗额度，客户端回执仅用于度量；丢包、标签页关闭不退额度，保证最多 3 次。
请求重试用同 delivery / 幂等键，不产生新提醒；前端多标签用 BroadcastChannel 协调展示与关闭。
同 delivery 重连不重复弹出；确认前端未显示也不补发新卡，宁可当天少提醒。

优先级：当前课程重复错误 > 当前资料异常 > 复习积压；非当前对象的建议只放首页待处理。
仅前台页面、无 modal / 作答输入 / 正在生成时展示；不抢焦点、不弹强制弹窗、不发系统推送。
小测验进行中全部抑制，随堂测提示延迟到判分后；提醒失败不影响用户提交答案。
同对象同信号每天最多 1 次，新的 attempt 不能绕过该对象当日上限；资料版本变更仍受总量 / 冷却限制。
“稍后”默认静音该对象 24 小时；关闭当前卡不自动执行动作，也不在别页重新弹出同卡。
设置提供“主动学习建议”总开关与三类开关；每卡可“今天不再提醒 / 关闭此类提醒”。
关闭后服务端立即停止签发、撤销待展示 delivery；已在途响应前端按设置版本丢弃，静态今日任务保留。
偏好写入由用户点击确认的设置命令执行，不由模型改；读取偏好失败时默认不主动提醒。

## 7. 成本与预算

### 7.1 明确计费边界

budget_session = 用户明确发起的一次学习辅助任务，不是永续 ChatSession 归档，也不是每次工具调用。
预算会话绑定 scope_key，可包含最多 2 个用户回合；10 分钟闲置或用户结束后关闭，计数不自动归零。
关闭 / 达限后保留历史与安全导航；下一任务必须由用户明确发起，不能通过重连 / 自动重试续额度。
每个 budget_session 工具调用累计 ≤8；每回合 ≤5，失败、缓存命中、基线同能力读取都占调用数。
每个 budget_session 实际供应商 LLM 请求累计 ≤2；首答 1 次，剩余 1 次用于修复或后续回答，二者共享。
模型不承担工具规划 / 查询改写；固定配方在生成前完成，避免规划再回答挤占两次预算。
助手入口禁止调用 teaching 生成作为隐式子任务；用户确认转入现有教学流程后属于独立、可见的教学任务。
提醒候选 / 展示 0 次 LLM；静态动作卡与数据缺口说明 0 次；任何分支不得创建隐形子预算。

### 7.2 上下文体积与响应上限

| 项目 | 每次 LLM 请求上限 | 裁剪原则 |
| --- | --- | --- |
| 入口事实 + 五工具结果 | 粗估 6,000 token，序列化 UTF-8 同时 ≤16 KiB | 全入口共享，不是每工具各 6,000 |
| 其中资料片段 | 粗估 2,800 token，单片段 ≤800 字符 | 默认 4 条；保引用定位，删重复和次相关段 |
| 其中学情 / 错因 / 队列 | 粗估 2,200 token | 先当前点，再真薄弱，最后待学；列表明确截断 |
| 其中元数据 / 来源 / 可用性 | 粗估 1,000 token | 保留权限 / assessment / 引用版本，禁止裁掉安全规则 |
| 同 scope 对话历史 | 粗估 1,800 token，最多最近 6 条 | 去除重复片段，不跨课程；不让摘要引入新事实 |
| 用户本轮输入 | 粗估 1,000 token，UTF-8 ≤4 KiB | 超限请缩小问题，不能悄悄裁掉关键条件 |
| 固定规则 / schema | 粗估 1,200 token | 入站总量含所有 role，禁止只限制 page_context |
| 生成输出 | ≤1,500 token / 请求 | 引用、动作、结构字段也计入，长笔记留增强期另行预算 |

全请求粗估输入 ≤10,000 token；会话两次输入累计 ≤20,000，输出累计 ≤3,000，总量 ≤23,000。
有对应模型 tokenizer 时用实测；没有时粗估 ceil(max(1.5×字符数, UTF-8字节数/2))，加 20% 余量。
粗估不是供应商保证；上线前用中文 / 公式 / 代码样本校准，并用真实 usage 验证与调整更紧预算。
费用只按配置模型的实际 usage × 当前供应商单价计算，不在设计里写未经核实的固定元 / 次。
月目标 100–120 元是组织预算目标，不等于本功能可独占；助手使用既有已授权额度中的月度 CNY 子预算。
Lead 配置该子预算，缺配置时用模板模式；达到分配额度停止新生成，新增预算仍按现有 PO 规则办理。
请求开始按最坏 token 与已配置价格原子预占费用，完成按 usage 结算；usage 缺失保留最坏预占。
并发请求 / 取消不重复释放；不得将未知费用当 0 或以“本地缓存”掩盖实际供应商计费。

### 7.3 超限、失败与审计

服务端在能力适配器与 LLM 请求边界原子领预算，不能只在前端计数或统计 Python 函数次数。
复用 llm.chat_with_usage / chat_once 的无隐藏重试能力；输出审计需要 usage 时选前者，异常统一归一化。
传入剩余超时；单工具读取目标 ≤2 秒、单 LLM ≤20 秒、整任务生成截止 45 秒，取消后不发新请求。
超时也计一次已发请求；结构修复 / 传输回退 / 重连同 trace，不得再走 chat 的 3 次自动重试。
流式返回不受支持且尚未请求供应商时可回退；已生成或状态未知则读回已有结果，不再盲目重发。
按 request_id 保存完成态并幂等恢复；预算状态持久保存或使用现有幂等记录，不能随进程重启清零。
超限顺序：去重 / 缩列表 → 保留当前实体 / 最近错因 / 引用 → 仍超限则要求缩小范围。
权限失败不重试；单工具失败跳过相应个性化断言；资料无命中则返回缺口卡，不补编引用。
输出格式失败最多消费剩余 1 次修复，不能同时重新查工具；仍失败显示模板化失败说明与已有安全导航。
半截 JSON / 引用非法 / 答案泄漏检查未过时整份不展示，也不落为可确认草稿。
审计追加 tool、args_hash、duration_ms、result_size、user_id，以及 trace / scope / policy_version / reason。
LLM 审计记录实际请求次数、input / output usage、estimated 标志、费用、降级原因和确认关联。
普通日志不存资料正文 / 答案 / prompt / 完整 args；错误日志也不得回显供应商请求体。
确认 / 回滚记录与对应业务对象生命周期一致；一般工具 / 产品遥测本机保留 30 天后清理。
本次未验证模型供应商数据出境配置；“本机资料管理”不等于“远端文本 LLM 不外传”。
新助手不新增云视觉 / 网页检索，不把学情或文件发往新增第三方；只用既有授权文本模型通道。
若既有授权未覆盖新的个人学情字段，先仅模板展示与本地查询，数据范围交 PO 决策后再启用注入。

## 8. 智能化度量：五项、同口径可复测

| 指标 | 分子 / 分母与窗口 | 首批验收目标（非既有实测） |
| --- | --- | --- |
| 建议有效采纳率 | 24h 内目标操作成功的去重卡 / 已展示且可执行卡；导航需目标页加载成功 | 先采 7 天基线；增强期相对提升 ≥10%，同时看执行失败率 |
| 资料引用支持率 | 抽审有资料支撑且可定位的资料型回答 / 抽审资料型回答；缺资料拒答单列 | 固定 50 例覆盖五入口，≥90%；伪造 ID / 页码为 0 |
| 重复澄清率 | 10 分钟同 scope 同 topic 因缺上下文或误答重问 / 有后续交流的辅助任务 | 人工标注“练习 / 主动复述”排除；增强期较基线下降 ≥15% |
| 无效跳转率 | 目标不存在 / 错 scope / 权限失败或 30 秒内无操作返回的导航 / 完成导航 | 前三类硬失败为 0；快速返回占比单列观察，不能一概算失败 |
| 主动打扰率 | 关闭 / 稍后 / 关闭此类的去重提醒 / 已曝光提醒；按用户日汇总 | 超 3 次日为 0；关闭率 >30% 连续 7 天则停该规则并审查 |

有效采纳使用动作结果，不能拿点击率冒充；同一张卡跨标签曝光 / 双击只计一次。
引用审核区分“链接能打开”和“支持结论”；“我变聪明了”的主张不能靠生成字数 / 调用次数证明。
重复澄清首批按用户选择反馈与人工抽样归因，不引入额外 LLM 标注成本。
安全守卫是发布硬门槛而非第六个增长指标：未确认写、答案泄漏、证据误写均必须为 0。
事件仅存匿名化任务关联、入口、动作、结果、时间，不存原始题目 / 提问文本用于遥测。
本机统计，按入口 / 资料是否齐全 / 新旧用户分层；样本不足只报样本量，不宣称提升。
建议至少 7 天、50 个资料问答和 100 次提醒曝光后再评估趋势；这是样本下限，不保证统计显著。

## 9. 实施顺序、文件边界与风险

### 9.1 阶段与退出条件

| 阶段 | 范围 | 完成证据 / 后续门槛 |
| --- | --- | --- |
| P0 安全契约 | 答案剥离、实体关系、历史作用域、空范围拒绝、后端考试锁、assistance 合并 | 五入口越权 / 泄漏 / 回退矩阵均无违规；未满足不得进入受保护问答 |
| P1 最小可用 | 首页 + 课程 + 资料详情；5 个 R 工具、固定配方、结构化响应、导航卡、预算 / 审计 | 有资料可引用、有学情能解释、缺失明确；无额外生成 / 写入工具 |
| P2 主动建议 | 三类规则、服务端日计数 / 冷却 / 消重、关闭 / 稍后 | 并发 / 重启 / 跨日 / 多标签测试证明 ≤3；无后台 LLM 与定时巡检 |
| P3 增强 | 章节笔记、显式草稿 / 编辑确认 / 定稿、现有复习接入、写动作预览回滚 | 单独设计 note 类型 / 版本 / 预算；Lead 独立审查后交 PO 验收 |

P0 与 P1 同属最小可用，不为展示效果先接不安全入口；P3 才评估原工具 10，不一次补回全部 12 个。
前端结构页先按已定设计规范收敛；本裁决不顺带重做首页资料网格或删除旧档案数据。

### 9.2 改造现有文件（后续实施清单，本轮未修改）

| 文件 / 域 | 拟改造内容 | 主要风险 |
| --- | --- | --- |
| `backend/app/services/chat_context.py` / shared | 扩入口、服务端关系校验、安全投影、作用域标识 | 旧答案测试需反转；不能继续只截 300 字符掩盖权限问题 |
| `backend/app/schemas/content.py` / 聊资 | 扩引用与版本、兼容 page 别名、结构化响应 | 老客户端兼容；字段严格校验要保留 |
| `backend/app/router_chat.py` / 聊 | 两传输路径共用固定配方、预算、assessment 守卫 | 回退漏保护、断流重复计费 / 重复落库 |
| `backend/app/services/research.py` / 聊 | 有界本地模式、同 scope 历史、禁隐式查询改写 | 保留既有研究聊天行为，避免改全局默认导致其他功能回归 |
| `backend/app/services/prompts.py`、`profile.py` / shared | 新助手角色使用公开学情投影、结构化输出与防剧透规则 | 现有 tutor 含先给答案规则；私密档案不可直接变公开口径 |
| `backend/app/services/retrieval.py` / shared | 增加显式空范围拒绝与调用者授权范围接口 | 既有全库研究用途仍需显式许可，不能全局误禁 |
| `backend/app/router_courses.py` / 教 | tutor 使用同 assessment / assistance / 空范围规则 | 不能只修 quickAsk 而保留课程旁路 |
| `backend/app/services/session_machine.py`、`router_review.py` / 教复 | 消费同实例求助事实，合并独立性 | 必须保持原事务 / 幂等 / 状态机，不改变六档规则 |
| `frontend/src/components/quickAsk/*` / 聊 | 保留一个外壳；切作用域、确认卡、结构化渲染、统一禁网请求 | 已到浏览器的历史答案无法靠隐藏 UI 保密 |
| `frontend/src/pages/LibraryPage.tsx` / 资首页 | 首页总管 / 资料预览引用分开登记，补 document_id | 预览关闭后引用残留、标题当已读资料 |
| `frontend/src/pages/LessonPage.tsx`、`pages/learning/useLearningSession.ts` / 教 | 当前块 / 题实例登记，求助与锁定一致 | 多入口对同题绑定不一致 |
| `frontend/src/pages/ReviewPage.tsx`、`pages/SettingsPage.tsx` / 复shared | 复习上下文、提醒总开关 / 分类开关 | 设置更新竞态、深链丢参数 |
| `backend/app/router_notes.py`、`services/chat_save.py` / 聊 | P3 才接章节笔记类型、定稿版本和回滚 | note 事件与知识点混用，历史事件被误当过程证据 |
| `frontend/src/pages/NotesArchivePage.tsx` / 聊 | P3 按章节 / 状态展示，空笔记过滤，旧档案兼容 | 不把确认知识点再重复铺成笔记 |
| `backend/app/models/domain_chat.py` / 聊 | 消息关联 scope / request 元数据，复用原 ChatMessage | 老历史无标签，迁移默认保守不参与受保护生成 |
| `backend/app/models/domain_shared.py` / shared | 提醒 / 确认 / 预算 / assistance 的必要持久元数据 | 不得与学习证据表混用；需迁移与唯一约束 |
| `frontend/src/api/types.ts`、`client.ts` / shared | 接线新响应与引用；域类型 / 调用优先放分域模块 | 串行所有权窗口，防多人冲突与共享文件继续膨胀 |

teaching.py / knowledge_evidence.py 本批优先保持行为不变：前者继续教学，后者继续唯一证据认证。
若后续必须调整这些核心文件，由 Codex 拆独立任务并复核预算与证据影响，不在 UI 任务顺手修改。

### 9.3 仅需新增的薄层（拟建，非现存文件）

| 拟新增文件 | 归属 / 用途 | 边界 |
| --- | --- | --- |
| `backend/app/schemas/ai_assistant.py` | shared：工具 / 引用 / 动作卡 / 安全响应类型 | 不复制教学题目 / 判分 schema |
| `backend/app/services/ai_tools.py` | shared：五工具白名单与域适配、安全投影 | 无模型自主循环、无业务写 |
| `backend/app/services/ai_assistant_policy.py` | shared：范围 / assessment / 请求预算 / 确认绑定 | 复用既有 llm / idempotency，不造新编排引擎 |
| `backend/app/services/ai_reminders.py` | shared：三类规则、计数事务、设置消费 | 无定时进程、无学习证据副作用 |
| `frontend/src/components/quickAsk/AssistantActionCard.tsx` | 聊：已校验卡片与确认预览 | 不执行 AI 代码 / URL；写命令沿用业务页 |
| `tests/test_ai_assistant_contract.py`、`test_ai_reminders.py` | shared 测试：安全 / 成本 / 并发回归 | 临时库、FakeLLM；不调用生产模型和生产数据 |

域归属最终在 ARCHITECTURE 登记；新增 service 必须运行 check_architecture，不能复制其他域实现。
持久元数据采用仓库既有 DB 升级机制增量迁移；本轮不写迁移，不提前建立空框架。
模块超过 600 行按治理规则处理，不能为本功能抬高现有文件豁免上限。
共享文件一次一个执行者；按 P0 后端契约 → 前端接线 → P2 限频 → P3 笔记串行开放修改窗口。

### 9.4 验收与本次交付边界

实施测试要验证：伪造 user / 跨属 ID / 空资料范围 / retired chunk / 注入指令均不能越权。
验证五入口模型输入、JSON 响应、SSE、日志都无禁字段；检索题解与旧历史答案不能绕过守卫。
验证打开卡片 / 读工具前后业务表快照相同；审计 / 预算变动单独检查，不要求技术记账表零变化。
验证 get_mastery 不 backfill，建议点击不增证据，求助后伪报 used_hint=false 仍不得认证独立。
验证 20 个并发领取、重试、进程恢复、跨日 / 时钟回拨、关闭开关在途响应，最多签发 3 次。
验证供应商边界实际请求 ≤2、工具 ≤8、超时 / 格式修复 / 回退共用预算，不只断言入口调用数。
验证确认绑定与过期、版本冲突、重复点击幂等、失败无业务写入、回滚真实恢复。
Lead 独立审查后在独占窗口执行完整 `python scripts/quality_gate.py`，再前端 build 与真实链路验证。
重任务单独排队，采样 CPU <85%，worker 建议 2；门禁期间不改文件、不并行构建 / OCR。
本次仅文档检查，不运行生产链路；当前 Codex exec 活动中，不满足全量门禁独占前提，不能宣称完整门禁 PASS。
本轮 fast 门禁实际 FAIL / exit 1：Ruff、tsc、行数 PASS；架构 118/119，text_clean.py 未登记；ESLint / pytest SKIP。
该新增 service 为本轮观察到的外部并行改动，本任务未修；fast 结果是当时工作区快照，不等于完整验收。
本次运行结果另记 STATUS；实现完成须重新跑门禁，历史 PASS 不替代本功能验收，最终验收归 PO。

## 10. 明确不做

- 不做 L2 模型连续工具规划、L3 后台自主执行、开发期 Harness / Shell / 文件系统工具。
- 不新造通用 Agent runtime、多助手人格、多套聊天 / 计划 / 证据表或第二套检索系统。
- 不开放任意 SQL、直接数据库写、AI 生成脚本 / JS 执行、任意 URL 跳转和云视觉 API。
- 不自动修改资料、跨类移动、删除、替用户交卷、代答、推进课堂或给掌握度晋档。
- 不以“错两次”强制补课，不让未学点充当弱项，不用提示采纳次数证明学会。
- 不主动生成整章笔记 / 整套练习 / 全周计划，不为主动文案多调模型，不补发历史提醒。
- 不把生成答案藏在前端折叠区，不靠提示词 / CSS / 页面名代替服务端隔离与确认。
- 不在本次实现任何上述源码改造，不提交、不重启服务、不发布；本文交 Lead 拆单与 PO 验收。
