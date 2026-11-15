# Q1 单词目标与两阶段会话（后端实现）

2026-11-15；依据 word-goal-plan-spec、decisions §17、DESIGN-SYSTEM §5。
仅后端实现，待 Lead 独立审查及 PO 验收；不代表生产已部署。

## 模型与归属

全部新增模型归复域：`backend/app/models/word_learning.py`，门面注册元数据。
启动沿用 `Base.metadata.create_all`，缺表才创建；无需改写既有记录。
测试在仅有 user_words 的旧库上重复建表，逐字段验证旧记录不变。

| 表 | 内容与约束 |
| --- | --- |
| word_goals | id/user_id/book/target_per_week/start_date/deadline/status/created_at |
| word_task_completions | id/user_id/goal_id/date/words_done/groups_done/created_at；user+goal+date 唯一 |
| word_stage_quizzes | id/user_id/goal_id/week_start/quiz_id/status/created_at；user+goal+week 唯一 |
| word_plan_days | user+goal+date 唯一；当日词键快照，保持分组不随一次作答而漂移 |
| word_learning_sessions | user+goal+date+group_index 唯一；词键、自评、私有题目、作答、结算 |

会话 kind=group/stage_quiz；stage=flashcard/choice/finished。
周测直接从 choice 开始，group_index=-1，仅由服务端创建。
weekly quiz_id 引用 word_learning_sessions，**不引用通用 quizzes 表**。
知识点以 user+word 的确定 UUID 关联，跨目标复用；不修改 user_words 的 SRS 语义。

## 计划派生

- 当前用户最多一个 active 目标；新建目标将旧 active 目标置 paused，保留历史。
- 接受 CET4/CET6 及 CET-4/CET-6 别名；每周 1–5000 词，非整数/未知词库 422。
- 日期以 Asia/Shanghai 自然日派生；start_date 与 deadline 含当天。
- 工作日配额 ceil(target_per_week/5)，周末、起始日前、截止日后为 0。
- 每组最多 10 词，余数形成尾组；100/周→20/天→2组，101/周→21/天→3组。
- 只选指定本地词库、有释义、未标 mastered 的词；到期复习优先，再按本地频率排序。
- 已结算词从后续新词中排除，到期复习可重排；各组不重复。
- GET 可预览指定日期并落分组快照；开始会话只允许服务端今日，不能伪造历史进度。
- 快照保留已分配词序；外部 SRS 后续改变掌握状态不会回写已生成的分组。
- 缺词按实际可用词数返回，daily_quota 保留目标数；不补造词、不重复 mastered 充数。
- 完成数表示本组已学习并完成待测子集，**不表示全部词已掌握**。

## HTTP 契约

与现有 words 路由相同，通过服务端 default_user_id 获取用户；不接受 body user_id。
在 main 中先注册新路由，再注册 `/words/{word}`，防止 plan 被当成单词。

| 接口 | 输入 / 输出 |
| --- | --- |
| POST /api/words/goals | `{book,target_per_week,start_date?,deadline?}` → goal |
| GET /api/words/plan?date=YYYY-MM-DD | `{goal,date,daily_quota,done:{words_done,groups_done},groups,stage_quiz}` |
| POST /api/words/sessions | `{goal_id,group_index}` → session；组索引从0开始，重复开始返回原会话 |
| GET /api/words/sessions/{id} | 恢复当前阶段、未泄露答案的题目、已有作答和结算 |
| POST /api/words/sessions/{id}/self-check | `{ratings:{word_id:known/fuzzy/forgot}}`；也接受认识/模糊/不认识 |
| POST /api/words/sessions/{id}/answer | `{word_id,option:"A"/"B"/"C"/"D"}` → 判分/该题答案/evidence_id/next_due_at |
| POST /api/words/sessions/{id}/finish | → `{session_id,words_done,tested,correct_count,wrong_words,accuracy}` |
| POST /api/words/stages/{id}/quiz | → 已生成的周测会话，重复调用复用 |

groups 元素：`{index,words:[{word_id,word,phonetic,translation,examples,...}],state,session_id}`。
session 返回 `{id,goal_id,date,group_index,kind,stage,words,questions,answers,summary,...}`。
flashcard 阶段给词卡；choice/finished 阶段 words=[]，questions 不含 correct_option。
questions 元素 `{word_id,stem,options:[{key,text}]}`，stem 必为题干单词，四选一。
answers 仅包含已经作答的词，当前题判分后才能返回其正确选项。
不支持答案提示/提前揭示；客户端不得把闪卡释义展示在选择题作答面板。
本批不调用 LLM：结构化题目来自本地词条，证据保留词键/选项/选择与会话来源。

## 状态机与证据规则

- 自评必须恰好覆盖本组所有词；认识随机抽最多2词验证，其余全测。
- 抽样结果与私有正确选项持久化；相同自评重试复用，改变自评409。
- 闪卡、自评、未测的认识词、看例句不写证据，不创建 UserWord，不推高掌握。
- 只有服务端选择题判分写 KnowledgeEvidence；source=lesson，detail.kind=word。
  现有 source CHECK 不含 word，故不扩大枚举；independent=true、hint/answer=false。
- dedupe_key=`word-session:{session_id}:{word_id}`；同选项重试返回原结果，改选项409。
- 同事务写 UserWord/WordReview SRS、证据、六档重算与会话作答；任一步失败全部回滚。
- 错题执行现有 forgot 复习规则，due_at=now、status=learning，进入现有生词复习队列。
- 全部待测题作答后才允许 finish；未完成409；完成后重复 finish 不累加进度。
- 组结算只增加一次实际组词数与组数；周测结算不增加每日任务完成数。
- SQLite 在读前 BEGIN IMMEDIATE，跨线程/进程串行写；PostgreSQL 使用按用户事务锁。
  唯一约束作为最终防线；所有入口显式按用户过滤。当前验收只覆盖 SQLite。

## 每周自动小测

- week_start 取周一，GET plan 时检查本周至查询日的已结算词数。
- 规格未指定 N；工程默认 N=min(10,target_per_week)，常规目标完成第一组后即可出现。
  常量 `word_plan.STAGE_THRESHOLD=10`，如产品调整只改该常量及对应测试。
- 随机抽取本周已结算词最多10个去重词，不足则按实际数量，随机四选项；抽样持久化。
- user+goal+week 唯一；并发 GET 只创建一次；下一周重新计数、生成新记录。
- 未到的未来日不触发自动周测；周末仍可查看本周周测，但不安排新组。
- 性质为随堂测，独立会话不进入通用未提交 Quiz 的问答/笔记锁；不锁可视化。
- 作答、证据及错词复习复用单词会话接口；finish 后 status=completed。

## 前端接入建议与边界

1. 用 plan 展示目标、配额、组状态；有 session_id 时 GET 恢复，不重建本地随机分组。
2. flashcard 阶段提交完整 ratings；渲染返回 questions，明确展示 stem。
3. answer 必须串接服务端结果；重试提交原选项，409 刷新会话；前端不自行计分。
4. finish 后刷新 plan；显示 accuracy 与 wrong_words，下一组使用0起索引。
5. stage_quiz.id 请求 `/stages/{id}/quiz`，再用其 quiz_id/session.id 走单词 answer/finish。
   可复用随堂测界面，但不能调用 `/quizzes/{id}/submit`。
6. 用户隔离沿用当前项目单用户设置机制，不新增认证；正式多用户需复用统一认证入口。

本批不改前端、不重启8000、不写生产库、不提交。迁移随下次正常应用启动生效。
fast 门禁不替代全量独占门禁，最终产品验收由 PO 签字。
