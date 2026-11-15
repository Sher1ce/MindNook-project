# 小测验 / 随堂测考试模式技术裁决

> 日期：2026-11-15；裁决方：Codex；归属：教域，证据投影遵循知域接口。
> 本轮仅核对源码并写本文；未实现、未迁移数据库、未提交、未重启服务。
> 技术结论可用于切施工单；实现、Lead 独立审查和 PO 最终验收仍须分别完成。

## 1. 裁决依据与结论

- 产品依据：`quiz-exam-mode-spec.md` §1–§3，`decisions-2026-11-12.md` §14–§16。
- §15 修正 §14：随堂测允许问答/可视化；小测验两种计时模式均锁问答、禁可视化。
- §16 与规格确认：建议、自定义、严格三选一；只有严格模式倒计时并自动封卷。
- 严格模式允许提前交卷，包括有未答题时；未答不计正确或错误。
- 本文不改变产品契约；本地防误用不等于防止用户读取自己的数据库。

| 规格 §3 | 技术裁决 | 详细位置 |
|---|---|---|
| Q1 超时权威 | 服务端截止时间 + 截止前草稿 + 请求触发封卷；前端触发到点提交 | §4、§8 |
| Q2 attempt 落库 | 复用 QuizAttempt，开考即创建；扩展状态、时间、草稿、判分租约 | §3、§7 |
| Q3 刷新/多标签 | 服务端恢复；草稿 revision CAS；同一用户只允许一个进行中的小测验 | §5、§8 |
| Q4 答案隔离 | 独立公开白名单；历史答案、原文引用、揭示接口同样设守卫 | §6 |
| Q5 判分与证据 | 未答/待判/已判互斥；正确率分母为已判的已答题；只为已判作答写证据 | §9 |
| Q6 问答/可视化锁 | 前端交互锁 + 服务端轻量活动守卫；形成性检查不建立考试锁 | §6 |
| Q7 失败兜底 | 保存确认、不可变封卷、幂等重试、可恢复判分；离线晚到答案不追认 | §8 |

### 1.1 真实代码核对（本次工作区快照）

| 源文件 / 符号 | 已确认行为及影响 |
|---|---|
| `backend/app/services/quiz.py` | 实际为单数 quiz.py；输入所列 quizzes.py 不存在；空答案当前会判错 |
| `router_quizzes.py::_submit_quiz` | 判分后才创建 attempt；期间释放事务；不能直接承担截止时封卷 |
| `models/domain_teaching.py::QuizAttempt` | 只有 quiz_id、score、answers、results、submitted_at；score/提交时间非空 |
| `schemas/quiz.py::QuestionOut` | 已不含 answer/explanation/kp_analysis；仍有 source_quote、知识点关联 |
| `router_quizzes.py::quiz_out` | 附带 last_attempt 的答案/解析；历史复用场景仍有泄露通道 |
| `services/idempotency.py` | 已有用户+scope+key 唯一请求、payload hash 和租约；键目前可省略 |
| `services/knowledge_evidence.py` | 默认无提示/无答案即独立；回填仅显式跳过 pending，须扩展未答规则 |
| `frontend/src/pages/QuizPage.tsx` | 本地 Date.now 计时、刷新重置、必须全答才可提交；均不满足新契约 |
| `components/exam/ExamMode.tsx` | 现有锁随组件卸载释放，尚非持久考试状态；不作为服务端权威 |
| `components/LessonQuiz.tsx` | 当前没有考试锁；应保留随堂测允许求助的语义 |
| `router_review.py` | 列表可带答案，check 显式揭示并记录事件；只守 check 不够 |

核对范围是工作区文件，不是已部署实例。起始 git status 已有其他修改（含 quiz schema 和考试组件）。
本文不覆盖、回退这些修改；后续施工前须重新核对共享文件所有权与实际差异。

## 2. 概念、建议时长与兼容口径

- `activity_kind` 表示活动：`formative | summative | practice`；不得拿 strict/normal 区分活动。
- 历史 attempt 额外允许只读兼容值 legacy；新创建请求不得使用 legacy，不能伪装历史绕过考试。
- formative 为随堂测；summative 为小测验；practice 保留变式/独立练习的现有入口语义。
- 小测验的 `mode = normal | strict`；formative 的 mode/time_limit_seconds/started_at 均不要求填写。
- `timing_choice = suggested | custom | strict`，分别映射 normal、normal、strict。
- 建议/自定义的时长是参考目标，normal 不因超过目标自动交卷。
- `time_limit_seconds` 在 summative 两种模式均记录所选目标秒数；normal 的 deadline_at 恒为 null。
- `suggested_time_limit_seconds` 是后端按实际生成题目计算的建议值，不接受客户端回传覆盖。
- 秒数公式：90×选择判断数 + 120×填空数 + Σ解答题(240/360/540) + 600。
- 当前 QuestionType 只有 single_choice/true_false/short_answer/calculation，尚不支持填空。
- 本批只给现有题型计算；不因公式出现填空就新增题型、输入组件或判分器。
- short_answer/calculation 按 easy/medium/hard 取 240/360/540；缺难度按 medium，并返回说明。
- 建议响应带 `duration_rule_version=1` 及按题型/难度分组的 breakdown，单位统一为秒。
- custom/strict 必须传正整数秒；上限 86400；suggested 不允许另传秒数，避免两套权威。
- 生成耗时不计入考试；点击开始且服务端成功落库才计时，不能在生成成功时隐式开考。
- 生成前说明锁定规则；预备页只显示范围、题数、建议时长，首次开考响应才返回答题正文。
- 开始后 mode、目标时长、题集不得更改；要更换先提前交卷，再明确开始新 attempt。
- 本批不新增取消考试分支；返回列表、关标签或刷新不等于交卷，不会重置时限或解锁服务端。

## 3. Q2：状态模型与数据权威

裁决复用 `quiz_attempts`，不另造平行的考试成绩表；需要迁移，不能仅加前端计时器。
代价是原先“查到 attempt 就已提交”的假设必须整体清点，不能只改一个提交路由。

| 字段 | 类型 / 新旧 | 权威与约束 |
|---|---|---|
| quizzes.activity_kind | 新增 String；旧行可暂为 null | 新生成必填；服务端确定，客户端不能降级活动类型 |
| activity_kind | attempt 新增 String | 开考时复制不可变；旧 attempt 标 legacy，不推断独立性 |
| contract_version | 新增 Integer，默认 0 | 新小测验为 1；0 保留历史解读路径 |
| status | 新增 String，默认 submitted | 新小测验为 in_progress；封卷后 submitted，不再变回 |
| mode | 新增 nullable String | 新 summative 必填 normal/strict；旧记录 null |
| timing_choice | 新增 nullable String | suggested/custom/strict；与 mode 联合校验 |
| time_limit_seconds | 新增 nullable Integer | 已选择目标；strict >0；历史 null |
| duration_rule_version | 新增 nullable Integer | 固定开始时采用的建议规则版本 |
| started_at | 新增 nullable DateTime | 服务端开考 UTC；旧记录不补造 |
| deadline_at | 新增 nullable DateTime | strict=started_at+limit；normal=null |
| draft_answers | 新增 JSON，默认 {} | 截止前确认保存的答案及逐题求助标记 |
| revision / draft_saved_at | 新增 Integer / nullable DateTime | 草稿单调版本与最后持久确认时间 |
| question_snapshot | 新增 JSON | 开考冻结题目、评分依据、关联知识点及 prior exposure；仅服务端 |
| answers | 现有 JSON | 封卷后的不可变答案；进行中不作为最终答案使用 |
| submitted_at | 现有 DateTime 改 nullable | 手动为封卷时刻；超时为 deadline_at；进行中 null |
| finalized_at / submit_reason | 新增 nullable DateTime / String | 实际落库时刻；manual/timeout/legacy |
| timeout_unanswered_count | 新增 Integer 默认 0 | 仅 timeout 时统计未答；其他情况 0 |
| score | 现有 Float 改 nullable | 已判题平均得分；无已判题为 null，不伪造 0 分 |
| grading_state | 新增 String 默认 complete | pending/running/partial/complete，与封卷状态正交 |
| grading_token / lease_expires_at | 新增 nullable String / DateTime | 判分接管与 fencing；过期执行者不得提交结果 |
| results | 现有 JSON | 逐题结果、证据上下文；version=1 时包含未答占位 |
| start_key | 新增 nullable String | 用户范围内唯一；响应丢失仍可定位开考记录 |

- 约束：新版本 in_progress 的 submitted_at/score 为 null；submitted 后 answers 不再接受写入。
- strict 的 deadline_at 必须存在且等于 started_at+time_limit_seconds；normal 不设 deadline。
- `question_snapshot` 必须含题目版本/内容、参考答案、评分上下文、知识点 IDs，避免判分中途漂移。
- 参考答案来源在开始时固定；参考来源不足的题提交后 pending，不得延长考试等 AI 找答案。
- 若需要模型整理参考答案，安排在预备阶段；开考后不再更换判分依据；AI 参考的可靠性仍需明确标示。
- 一个用户最多一个 `activity_kind=summative AND status=in_progress`：SQLite 部分唯一索引兜底。
- 另建 `(user_id,start_key)` 唯一索引；历史 null 不冲突；`(user_id,status,deadline_at)` 用于补结算。
- 严格超时但未落库的行仍占活动槽；开始下一场前必须先完成该行的轻量封卷。
- grading pending 不占考试活动槽；已经封卷即可恢复问答，但尚未生成的解析不能凭空展示。
- 不给所有旧课程/变式自动创建 in_progress 行；它们维持旧入口，逐步使用统一结果语义。

## 4. Q1：无服务端定时任务的超时权威

### 4.1 推荐方案与保证范围

采用持久 deadline、持续草稿保存、前端到点触发和服务端请求时补封卷。
服务端为答案接收与截止判断的唯一权威；浏览器倒计时只负责展示和触发请求。
无请求、后端关闭或系统休眠时，不可能保证数据库恰在截止瞬间写入，这一点必须明示。
可保证：恢复服务后截止仍有效，过期答案不进入评分，封卷以截止前持久草稿为准。

| 方案 | 裁决 / 取舍 |
|---|---|
| 仅浏览器 setTimeout 自动提交 | 否决；刷新、后台节流、断网、休眠会失效 |
| 每次启动进程内 timer | 不采用；重启丢失，仍需请求时恢复，多进程还会重复 |
| 系统任务/cron/Celery | 本批不做；违反无定时任务约束，增加运行依赖 |
| 请求时结算 + 浏览器提交/恢复触发 | 采用；实现小，截止判断可靠，空闲时物理落库可能延迟 |

### 4.2 截止判断与封卷事务

1. 校验用户/quiz/attempt 归属，开启短写事务；SQLite 使用 BEGIN IMMEDIATE 或等价写串行化。
2. 事务拿到写权后采样服务端 UTC now；排队等待写锁的时间算入考试时间。
3. 已 submitted 则读取既有封卷结果，不重新合并答案、不重新制造证据。
4. strict 且 now >= deadline_at：忽略请求携带的新答案，以持久 draft_answers 封卷。
5. 未到期的 manual：校验 revision，接受 final answers 快照并在同一事务内封卷。
6. timeout 的 submitted_at=deadline_at，finalized_at=当前落库时刻；手动二者均为当前时刻。
7. 固定 answers、未答数、submit_reason、待判占位，CAS status=in_progress→submitted 并提交。
8. 事务提交成功才确认“已交卷”；模型判分在此后独立进行，耗时不影响是否按时。

- 截止判定为 `<` 按时、`>=` 超时；不接受客户端 started_at/finished_at/持续时间作为证据。
- 不引入网络宽限期：临界点请求晚到，即使用户称已点提交，也只保留此前持久草稿。
- 普通模式 elapsed_seconds=submitted_at-started_at；严格模式上限为目标秒数，判分耗时不算作答用时。
- 服务端草稿与封卷使用同一写锁和状态条件，避免超时结算后仍有草稿覆写。
- 写锁超时/事务失败返回可重试错误；没有提交确认就不能声称答案已被接收。
- 服务启动时可做一次有界的过期行封卷扫描；不是必需守时机制，也不启动定时循环。
- 补结算也由开始/保存/提交/reconcile、受保护学习操作触发；不在普通 GET 中调用 LLM 或写结算。
- GET 可返回 `effective_status=expired`，即使物理 status 仍为 in_progress；前端立即禁止编辑并 reconcile。
- UTC 墙钟是本地持久权威；浏览器时间修改无效，操作系统改钟仍影响它。
- 同进程可用 monotonic 辅助检测明显回拨并提示；跨重启没有可信时钟，不承诺抵御管理员改钟。

## 5. API 形状（拟新增契约，不代表当前已有）

统一前缀 `/api/quizzes`；时间输出 ISO 8601 UTC（带 Z 或 +00:00），时长为整数秒。
写接口显式使用 `Idempotency-Key`（1–200 字符）；若仍支持 body 同名键，两处不同返回 422。
mode、started_at 等权威字段只由服务端输出；请求传入未定义的权威字段返回 422。

### 5.1 创建题卷

`POST /generate`；请求示例：
```json
{"document_ids":["d1"],"count":10,"types":["single_choice","calculation"],"difficulty":"medium","activity_kind":"summative"}
```
响应 200：`id,title,created_at,activity_kind,question_count,suggested_time_limit_seconds,duration_rule_version,duration_breakdown`。
summative 的创建/预备详情不返回 questions 正文、last_attempt、答案或内部快照。
formative 从可信课程入口明确设置，不允许在 summative 开考请求中改活动属性绕锁。
`GET /{quiz_id}` 对新小测验返回上述预备元数据和 active_attempt_id，不隐式开考或重置时钟。
旧调用的兼容范围与 contract_version 关联；新旧前端须协调发布，不宣称响应删字段向后兼容。

### 5.2 开始 / 恢复

`POST /{quiz_id}/attempts/start`；请求三选一：
```json
{"timing_choice":"suggested"}
{"timing_choice":"custom","time_limit_seconds":5400}
{"timing_choice":"strict","time_limit_seconds":7200}
```
上面为三个独立 JSON 请求示例。响应首次 201、同 key 同 payload 重放 200：
```json
{"quiz_id":"qz1","attempt_id":"a1","activity_kind":"summative","contract_version":1,"status":"in_progress","effective_status":"in_progress","mode":"strict","timing_choice":"strict","time_limit_seconds":7200,"started_at":"2026-11-15T02:00:00Z","deadline_at":"2026-11-15T04:00:00Z","server_now":"2026-11-15T02:00:00Z","revision":0,"draft_answers":{},"draft_saved_at":null,"questions":[{"id":"q1","ordinal":1,"type":"single_choice","stem":"题干","options":[{"key":"A","text":"选项"}]}],"locks":{"ask":true,"visualization":true}}
```
`GET /{quiz_id}/attempts/{attempt_id}` 恢复相同结构，server_now 为本次值，started_at 永不重写。
`GET /attempts/active` 是前端启动/路由切换的锁恢复入口；静态路由须注册在 `/{quiz_id}` 前。
该入口返回 attempt_id/quiz_id、状态、mode、时间字段及 locks，不返回题干、答案或解析。
同用户另一场进行中，start 返回 409 EXAM_ALREADY_ACTIVE 和可恢复的 attempt_id。
同 quiz 的另一开考键同样不得静默新建；已提交后明确再次开考才生成新 attempt。
幂等重放先确认原开考身份，再读取当前投影；不得重放旧 server_now 或已过时的草稿。

### 5.3 保存草稿（严格超时可靠性的必要接口）

`PUT /{quiz_id}/attempts/{attempt_id}/draft`：
```json
{"expected_revision":3,"answers":[{"question_id":"q1","answer":"A","used_hint":false,"used_answer":false}]}
```
- answers 为完整草稿快照；缺失题表示清空；question_id 不得重复或越出冻结题集。
- 响应 200：`attempt_id,status,revision,draft_saved_at,server_now`；每次成功 revision+1。
- revision 不匹配返回 409 DRAFT_CONFLICT，前端读取服务端版本后让用户选择，不能静默覆盖。
- 同键同内容只应用一次；相同旧键重放可返回该次确认，UI 不得据旧确认回退本地 revision。
- 截止后先补封卷，返回 409 EXAM_EXPIRED 与 attempt_id；迟到正文不保存。
- 封卷后保存返回 409 EXAM_CLOSED；GET/reconcile 获取权威结果。
- 前端编辑防抖保存（建议 500ms）并在切题时冲刷；必须显示保存中/已保存/保存失败。
- 本地 IndexedDB 仅缓存答案和待发送请求，不存参考答案，不替代服务端保存确认。

### 5.4 手动提交 / 提前交卷

`POST /{quiz_id}/attempts/{attempt_id}/submit`：
```json
{"expected_revision":4,"answers":[{"question_id":"q1","answer":"A","used_hint":false,"used_answer":false}]}
```
允许部分答案、空数组与空白字符串；不要求做完所有题；前端可确认剩余未答数量。
未到截止可原子接收此最终快照；提交失败重试使用原 key/原 payload，不能换键伪装新交卷。
到期则同一入口转 timeout，只用服务端草稿，响应明确 `late_payload_ignored=true`。
封卷即成功：判分完成返回 200，未完成返回 202；202 不是“未交卷”。
响应包括以下统一结果壳（示例为提前交卷且尚待判）：
```json
{"quiz_id":"qz1","attempt_id":"a1","activity_kind":"summative","mode":"strict","time_limit_seconds":7200,"started_at":"2026-11-15T02:00:00Z","deadline_at":"2026-11-15T04:00:00Z","submitted_at":"2026-11-15T03:00:00Z","finalized_at":"2026-11-15T03:00:00Z","status":"submitted","submit_reason":"manual","grading_state":"pending","late_payload_ignored":false,"total":2,"answered_count":1,"unanswered_count":1,"timeout_unanswered":0,"graded_count":0,"pending_count":1,"correct_count":0,"wrong_count":0,"accuracy":null,"score":null,"results":[{"question_id":"q1","grading_status":"pending","correct":null,"score":null},{"question_id":"q2","grading_status":"unanswered","correct":null,"score":null}],"locks":{"ask":false,"visualization":false}}
```
API 的 `timeout_unanswered` 是整数；唯一数据库映射为 timeout_unanswered_count，不另存第二份计数。
results 进行中不返回；已封卷的 pending/unanswered 禁止被旧布尔渲染器显示为“错误”。
提交结果中的逐题字段限定为 question_id/your_answer/grading_status/correct/score 及不剧透的状态说明。
完整参考字段、解析和原文引用只出现在显式 answers 响应；不能把现有 GradeResult 原样当提交响应。
answers 响应包含 quiz_id/attempt_id/results/snapshot_available；逐题参考来源沿用现有 AnswerReference 契约。
版本 1 的 correct/score 可空、grading_status 新增 unanswered；前后端类型与历史投影必须一起适配。
结果按冻结 ordinal 排序；统计由不可变答案和结果计算，不信任请求的 count/score/timeout 字段。

### 5.5 自动交卷与失败恢复

`POST /{quiz_id}/attempts/{attempt_id}/reconcile`，请求 `{}`，不接受 answers 或客户端超时标记。
strict 到期则执行同一封卷函数；未到期返回 200 的当前进度；已封卷返回同一结果壳。
前端倒计时归零立即调用，建议键 `timeout:<attempt_id>`；它不提前封卷。
normal 不自动封卷；该接口仅恢复状态/重试尚未完成的判分，不能把 normal 改成 strict。
窗口聚焦、网络恢复、页面恢复时调用；可见考试页低频检查（建议每 5 秒），非后端定时任务。
如需恢复判分，reconcile 在轻量封卷后争取判分租约；本次请求有界处理，余题维持 pending。
只允许显式 reconcile/submit 驱动模型调用；读取状态不启动长耗时任务。

### 5.6 错误与旧入口兼容

404 表示不存在或不属于当前用户；422 表示字段/题集错误；409 表示状态、版本或幂等冲突。
503/数据库忙和网络失败可重试；返回 Retry-After；业务已封卷时优先返回 202 的已交卷状态。
旧 `POST /{quiz_id}/submit` 仅给 legacy/formative/practice 使用，不得创建新 summative 的第二条成绩。
新小测验走旧 submit 返回 409 EXAM_ATTEMPT_REQUIRED，并给出恢复入口，不能绕过计时权威。
旧计划 plan_context 的精确题集/全部已答校验维持原契约；本批不把计划任务转换为整卷考试。

## 6. Q4/Q6：答案、笔记与问答/可视化隔离

### 6.1 进行中响应白名单

| 层 | 允许字段 |
|---|---|
| 题卷元信息 | quiz_id/title/activity_kind/question_count、建议时长及规则依据 |
| attempt | attempt_id/status/effective_status/mode/timing_choice、服务端时间、revision、locks |
| 当前作答 | 本用户 draft_answers、draft_saved_at；不得混入历史作答 |
| 题目 | id/ordinal/type/stem/options；必要题干图片仅限已审核的题面资源 |

白名单以外默认不返回，包括 answer、correct_answer、reference_*、explanation、kp_analysis、评分锚点。
source_quote、source_document_id、knowledge_points 的 detail/关联链接也不在考试题目白名单中。
需要原文才能作答的题，原文须审核后成为 stem 的组成部分，不能附带整段含答案的引用。
question_snapshot、last_attempt、历史 results、reference_steps、判分提示词均不得落进开考/恢复响应。
正式实现用独立 ExamQuestionOut/ExamProgressOut，不对 ORM __dict__ 或宽 schema 删几个键碰运气。
kp_analysis 无论进行中或提交后均不得下发；可以提供审核后的学习建议，不直通内部笔记。

### 6.2 服务端轻量守卫与已有揭示语义

- 全局锁只由服务端尚未封卷的 summative attempt 派生，不接受请求 `exam=false` 绕开。
- 前端统一 store 跨路由恢复，BroadcastChannel 仅通知其他标签重新查询，不承担权威。
- 小测验进行中，问答和可视化入口/读取附件/生成调用返回 409 EXAM_ACTIVE；两种 mode 一致。
- guard 在模型调用、检索或附件返回前执行；已打开的问答/动画须停止或隐藏。
- 正在流式问答与 start 竞态：前端开考前终止本地流；服务端后续输出前检查活动状态并停止。
- 后端各进程都查持久状态，不能只用进程全局变量；跨设备/公网权限体系不在本批。
- 同题所有答案路径都要守卫：历史 attempts/answers、quiz.last_attempt、review 列表及 check。
- 错题详情、好题/知识点关联题、variant 返回、答案纠正等若能透露本场题答案，也须守卫。
- 守卫按当前 attempt 冻结 question IDs 及已有等价题关联匹配；不做全文语义去重服务。
- 历史结果中有本场同题则整份揭示请求拒绝，避免只过滤一层后在解释/引用中漏出答案。
- 其他课程的 formative 检查仍可正常作答；若与本场同题，其揭示动作受同题保护。
- 没有活动 summative 时，review 的显式揭示及服务端 answer_revealed 事件保持原语义。
- formative 本身从不建立锁；若另一标签已有 summative，须先结束那场考试再求助，不能借切页面解除它。
- 封卷后可显式 GET `/{quiz_id}/attempts/{attempt_id}/answers` 看解析；该请求不重判。
- 公共统计可返回掌握度和学习建议；答题页不预取历史解析，也不把解析留在共享缓存中。
- 开考前已看过同题答案的事实不能由锁抹去，须标为 prior exposure，见 §9。
- 不阻止用户打开外部资料、控制台或 SQLite；不能把这套约束描述为监考/防作弊认证。

## 7. 迁移、幂等与回滚

### 7.1 迁移步骤

1. 使用仓库既有备份流程制作一致 SQLite 备份（含 WAL 的一致视图），先在副本演练。
2. 以显式目标引擎实现幂等 schema 迁移；不依赖 create_all 给已有表补列。
3. 新 quizzes.activity_kind 先可空；新创建入口明确写入，历史按关联分组生成核对清单。
4. 现存 QuestionVariant 对应 quiz→practice；当前 CourseLesson.quiz_id→formative；其他暂留 legacy。
5. 孤立的旧课程 quiz 不能仅靠标题推断成 summative；旧卷若要用于新考试需明确转换/复制并审核。
6. SQLite 重建 quiz_attempts：score/submitted_at 改 nullable，复制旧 ID/JSON/分数/时间不改值。
7. 历史行置 contract_version=0、status=submitted、submit_reason=legacy；started_at/mode 保留 null。
8. 保留外键、旧索引及用户归属；再补新列/部分唯一索引/可表达的 CHECK 约束并记录迁移版本。
9. 比对前后行数、旧字段摘要、ID 集合；运行 foreign_key_check/integrity_check；连续跑两遍迁移。
10. 任一步失败，回滚事务或从备份恢复副本；生产迁移期间须独占写入，不和活跃服务竞态执行。

迁移函数需识别“旧表”“完整新表”和临时重建表状态，不能见列存在就宣称全部迁移完成。
真实库迁移/服务停机窗口由 Lead 后续安排；本轮未运行任何迁移或生产数据库写入。

### 7.2 幂等与并发边界

- create/start/submit/reconcile 的 key scope 分别为 quiz.generate、quiz.start:<quiz_id>、quiz.submit:<attempt_id>、quiz.reconcile:<attempt_id>。
- 草稿 scope=quiz.draft:<attempt_id>；payload fingerprint 不包含幂等键本身，包含规范化业务字段。
- 用户+scope+key 相同且内容不同返回 409 IDEMPOTENCY_CONFLICT；进度与结果须重新走当前白名单投影。
- 不缓存含答案的宽响应并在考试状态变化后原样返回；幂等表缓存也属于答案隔离审计面。
- 同 key 重放和不同 key 竞争是两层问题：request key 负责重试，attempt 状态 CAS 负责唯一封卷。
- 两个合法 manual 提交竞争：先成功封卷者胜；后者返回既有结果并注明未采用新正文。
- timeout/manual 竞争使用 §4 同一截止判断；不因前端声明 manual 就取得优先权。
- 封卷事实、最终答案和该次请求的接收事实在同一事务持久；判分后续不撤销交卷。
- 不能直接把“先封卷 commit、再 LLM”塞进现有 idempotency.execute(action)：当前 helper 的原子边界不适用。
- 新流程须单独保存接收结果/attempt 关联，再以租约处理判分；不扩大通用 helper 的隐式事务职责。
- start_key 用客户端预先持久生成的 UUID；跨 quiz 重用同一用户 start_key 返回冲突，不能串到另一题卷。
- 判分回写校验 token、租约和 attempt，所有结果/证据/错题/复习副作用在一个短事务内提交。
- 事务失败不留部分证据；租约过期可显式接管，旧执行者结果全部拒收；已判题不重复判分。
- 复用现有证据键 `quiz:<attempt_id>:<question_id>`；数据库已有证据唯一约束继续兜底。

### 7.3 回滚方式

- 新增功能开关 QUIZ_EXAM_ENABLED，默认关闭；只有新旧响应、迁移、读者适配同时就绪才开启。
- 软回滚关闭“新生成/开考”，保留已开考的保存、交卷、reconcile 和历史读取，避免留下无法结束的试卷。
- 活动考试须先封卷；pending 判分仍保留人工可见状态，不能悄悄删除 attempt 或证据。
- 不允许直接切回完全不认识新 schema/未答结果的旧二进制：nullable 时间和新状态会击穿旧读取逻辑。
- 真正退旧版本需停写，导出迁移后事实，再恢复完整迁移前备份；明确会丢失备份后的在线写入。
- 不在线删列/清理新 JSON，不做“删除考试证据使测试变绿”的回滚；恢复新版本后再审核重放。
- 读者清点至少覆盖 router_quizzes、courses、variants、knowledge_evidence、mistake_states、mistake_migration。
- 列表最后成绩必须筛 status=submitted；进行中记录不能盖住上次成绩；无已判题显示“无可判分作答”。

## 8. Q3/Q7：刷新、多标签、网络与判分恢复

- 刷新从 attempt_id 恢复，不从 quiz_id 新开考；丢失 ID 时通过 active 入口定位。
- 倒计时按 deadline_at-server_now 校准，显示阶段用 performance.now 推进；聚焦重新同步。
- 不每秒减本地计数作为唯一机制；后台休眠后必须立即向服务器同步并停止过期编辑。
- 多标签可以读同一 attempt；草稿冲突返回 409，禁止最后写入者无提示覆盖其他标签。
- 封卷通知其他标签退出编辑；即使通知丢失，后端状态校验仍拒收迟到保存。
- 正常提交前尽力冲刷草稿；未到期 manual 可携最终快照原子封卷，避免最后一次编辑丢失。
- 倒计时到零不再发送新草稿冒充截止前保存，只调用无答案 reconcile。
- 服务不可达时前端本地冻结，显示“时间已到，等待确认交卷”；不能显示伪造的“交卷成功”。
- 恢复后只结算服务端截止前确认的草稿；本地尚未确认的答案不能因自报完成时间而追回。
- normal 无 deadline，可恢复连接后继续/提交；仍记录服务端 started_at 到 submitted_at 的总经过时间。
- 已封卷但响应丢失：按原 key 重试或 GET 状态；不得因为超时再造一条 attempt。
- 主观题模型失败：交卷仍有效，相关题 pending/null；已判的客观题可展示，统计只包含已判题。
- 判分不依赖后台任务常驻；请求内有界处理，用户显式重试触发接管，不保证无人操作时自动判完。
- 结果允许 grading_state=partial；只有全部已答题判完才 complete，未答题不阻止 complete。
- 等待判分不继续锁问答；明确的封卷事实优先于模型成功与否，避免永久锁死。
- 题卷删除、重新生成替换、答案纠正不得破坏活动快照；活动卷操作返回 409，封卷后按历史策略处理。

## 9. Q5：未答统计、判分、证据及复习

### 9.1 统计定义

- `total` 为冻结题数；trim 后空白/缺项为 unanswered；“0”“False”是有效非空作答。
- 每题 grading_status 只有 unanswered、pending、graded；未答和待判的 correct/score 均为 null。
- unanswered 不调用参考答案解析、LLM 或 grade_question，避免当前空答案判错逻辑污染结果。
- `answered_count = graded_count + pending_count`；`total = answered_count + unanswered_count`。
- `wrong_count = graded_count - correct_count`；半对仍按现行判分 correct=false，并保留部分得分。
- `accuracy = correct_count / graded_count`（0–1）；graded_count=0 时 null。
- `score = 100 × Σcredit / graded_count`；无已判题为 null；score 与 accuracy 不混称整卷成绩。
- 同时显示完成度 answered_count/total 与待判数，避免只答一道得到 100 分被解读为整卷掌握。
- `timeout_unanswered = unanswered_count` 当且仅当 submit_reason=timeout，否则为 0。
- 提前交卷的未答标签为“未答”；超时封卷显示“超时未答 X 题”；不能把 pending 算进 X。
- 最终参考答案仅显式揭示时读取；已判反馈/得分可以先给，内部笔记永不进入公开结果。

### 9.2 证据门禁与可重放要求

- 只为 `status=submitted AND grading_status=graded AND answer.strip()非空` 的真实作答写证据。
- 未答、待判、仅打开题目均不调用 record_question_evidence；也不创建等价的 LearningEvent 作答证据。
- 证据 source 继续用 quiz；mode/activity_kind/submit_reason 放 detail，不引入 exam 新来源绕开门禁。
- `used_hint/used_answer` 来自服务端已有揭示事实与本次单调累计标记，客户端 true 不能被后续 false 撤销。
- 开始前同题已揭示答案/已有带解析尝试，snapshot 记录 prior exposure；本批保守视为 used_answer=true。
- 后端无可靠来源证明未受助时，independent=null，不能由“锁着问答”或默认 false 推导成独立正确。
- 现有 record_question_evidence 自动计算 independent，无法表达 unknown；施工须扩展知域接口或用其 add_evidence 接口。
- 使用底层接口时仍由知域统一重算；证据关联采用冻结知识点 IDs 并复核归属，不随实时题目关联漂移。
- formative 的求助标记同样累计；允许问答不代表必定非独立，也不代表默认可认证独立。
- 服务端阻止的求助请求没有返回内容，不算已用提示；成功揭示才登记并影响对应题独立性。
- 问答若无法可靠定位题目，则对当前活动中可能受助题保守标记；本批不做文本推理识别求助对象。
- 证据 created_at 使用实际作答封卷时刻 submitted_at，判分晚完成不把同一次考试伪装成隔日练习。
- 当前门禁：独立正确 source∈{quiz,photo}；1 条支持能独立做；2 条且跨度≥24h 支持熟练稳定。
- 能讲明白还需≥3 条独立正确及 explained_at；strict/满分/计时结束都不额外晋档，不改六档算法。
- 连续重复同题且已看过解析按 assisted 处理，不靠重复开考堆独立正确数。
- 必须同时适配 backfill_point 与 record_learning_event：version=1 仅消费 graded 非空作答。
- 不能只修实时写入；当前回填只跳 pending，会把 unanswered 的 null 正误也造为暴露证据，污染校准。
- 对 legacy 缺字段记录保留未知独立性与待校准语义，不批量补造“考试独立作答”。
- 证据去重沿用 attempt+question；多知识点每点复用该键并受知识点维度唯一约束，不按日期去重。
- 已判错误才调用 record_wrongs/record_quiz_errors/mistake_states；pending/unanswered 一律跳过。
- 未答只在结果给补练建议；本批不自动安排 SRS、不增 wrong_count、不推动错题三态。
- 不自动完成 R7 计划任务、课程完成标记或复习完成账；若后续接入须另定与 plan_context 的契约。

## 10. 可执行测试清单（后续实现验收，不是本轮运行结果）

测试使用临时 SQLite 文件、FakeLLM 和可注入服务器 clock；并发测试用独立连接，不能只测内存单连接。
建议新增 `tests/test_quiz_exam_mode.py`、`tests/test_quiz_exam_migration.py`，归属教域测试。

| ID | 执行动作与断言 |
|---|---|
| T01 | 按四种现有题型/三难度核算建议秒数；按实际题数而非请求题数计算；缺难度说明 |
| T02 | suggested/custom→normal，strict→strict；非法秒数/多传 started_at/矛盾选项→422 |
| T03 | 生成不创建活动考试；start 才计时；同 key 重试 started_at/attempt ID 不变 |
| T04 | formative 允许问答/可视化；summative 两种 mode 都锁；正常超目标不封卷 |
| T05 | 注入 now=deadline-1ms、deadline、deadline+1ms，分别验证手动/超时/超时 |
| T06 | 截止前草稿 A、截止后提交 B：最终 A，late_payload_ignored=true，submitted_at=deadline |
| T07 | 提前交卷缺题/全空成功；未答 correct=null；空格、0、False 分类正确 |
| T08 | 超时但已经全答，timeout_unanswered=0；已答主观题 pending 不计超时未答 |
| T09 | 刷新/关标签/重新打开 active：同一开始时间、草稿、锁和 deadline；不产生新 attempt |
| T10 | 两连接同 revision 草稿竞争只有一成功；相同保存键重试不增 revision |
| T11 | manual/manual、manual/timeout 不同 key 并发只封卷一次，副作用/证据各一次 |
| T12 | 同 key 不同 payload→409；start 响应丢失后恢复；不同键第二场→EXAM_ALREADY_ACTIVE |
| T13 | 进度响应/生成/详情/active 递归断言白名单，无 reference_*、原文引用、历史结果或内部快照 |
| T14 | 考试中访问同题 review 列表/check、历史 answers、variant、错题详情均不泄露答案 |
| T15 | 封卷后显式 answers 可读解析；kp_analysis 在所有时段均不出现；无活动时保留 review 揭示事件 |
| T16 | 答对1、答错1、未答1、待判1：total4/answered3/graded2/pending1/unanswered1/accuracy0.5 |
| T17 | 全空或全 pending 的 score/accuracy=null；UI 不显示 0 分、不把 null 渲染为错误 |
| T18 | 未答/pending 无证据、错题、wrong_count/SRS 改动；独立性未知不晋能独立做 |
| T19 | 提示 true 后 false、同题历史揭示、重复看解析再开考均不能清除受助事实 |
| T20 | 相同结果执行重算/事件重放两次，未答仍无证据，证据数/独立正确数/六档一致 |
| T21 | 同场多题不满足24h；判分隔日完成仍按封卷时间；严格满分不跳过 explained_at 门禁 |
| T22 | 封卷后注入模型超时/坏JSON：已交卷202、答案不可改；reconcile 仅补 pending |
| T23 | 判分租约中止后接管；旧 token 回写拒绝；事务失败无半份证据/错题副作用 |
| T24 | 两次迁移摘要相同、旧 ID/分数/JSON/时间不变；模拟中断恢复；外键/完整性检查通过 |
| T25 | 进行中不成为 last_score；courses/variants/mistake 回放不把 null 时间当提交时间 |
| T26 | 软关闭禁止新开考但可结束旧考试；备份恢复在副本演练，核对迁移后事实损失边界 |
| T27 | 两标签、浏览器时钟改动、休眠、offline→到期→online：仅已确认草稿计分，无重复成绩 |
| T28 | 服务器关闭跨截止后恢复：请求补封卷；页面明确等待确认，不接受离线晚到答案 |
| T29 | 8000 不参与测试；越权 quiz/attempt/qid→404/422；旧 submit 不能绕过新考试状态 |
| T30 | 新开考与旧问答流竞态、跨路由切换、已打开可视化，服务端守卫和前端锁均正确 |

后续命令（仓库根目录执行；本轮未执行）：
```powershell
.venv\Scripts\python.exe -m pytest tests/test_quiz_exam_mode.py tests/test_quiz_exam_migration.py tests/test_quizzes.py tests/test_knowledge_evidence.py tests/test_b1_evidence.py tests/test_review.py -q -n 2 --tb=short
.venv\Scripts\python.exe scripts/check_architecture.py
npm --prefix frontend run build
$env:QG_PYTEST_WORKERS='2'
.venv\Scripts\python.exe scripts/quality_gate.py
```
上面新增测试文件须先实现；命令不是现有测试已通过的声明；浏览器用项目现有工具补双标签/断网场景。
重任务串行，CPU<85%；全量门禁需无其他执行/写入任务的独占窗口，不能和浏览器构建并跑。
新增 router/service 同步 ARCHITECTURE.md；共享 schema/types/client 改动须 Lead 排独占修改窗口。

## 11. 明确不做什么及本轮交付状态

- 不实现本方案、不修改业务/测试/配置源码、不迁移或写生产库、不提交、不重启任何服务。
- 不新增题型、题库、考试编排平台、监考、摄像头、切屏统计、可信时间服务或公网多用户认证。
- 不引入定时任务/消息队列，不承诺后端停机时仍能按秒完成数据库封卷或模型判分。
- 不追回服务器未确认的离线答案，不按客户端时间认定按时，不给考试增加隐式宽限期。
- 不改六档定义/24h门禁，不凭满分升级，不将未答归入错误，不批量纠正历史独立性。
- 不把 formative 强制改为考试，不把 R7 计划、变式和课时完成逻辑顺手重写。
- 本轮只新增本文；不另改 STATUS/CHARTER/台账，交由 Lead 将裁决纳入下一批施工与收口记录。
- 本轮检查为文档行数、覆盖项、Markdown 围栏、空白及源文件引用；不代表功能已验收。
- 全量 quality_gate 未运行：工作区已有并行修改且本轮 Codex 活跃，不满足 AGENTS §12 独占前提。
- 门禁状态为 NOT RUN，不沿用旧 PASS；后续 Lead 在冻结源码和独占资源后执行完整批次门禁。
- 主要风险：无请求时只能逻辑过期；旧 attempt 读者和历史证据回放遗漏会造成泄露、统计或门禁污染。
- PO 待验收重点：断网丢失未确认编辑的提示是否清楚、三选一语义、未答统计与正常模式不强制交卷。
