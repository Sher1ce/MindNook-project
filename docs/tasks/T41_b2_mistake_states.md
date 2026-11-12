# T41 / B2：错题三态与每日任务理由链施工单

## 目标与施工边界

- 交付：服务端强制区分待验证、已订正、已复做对；每日计划可解释、可定位、受预算和学习顺序约束。
- 本单仅为设计，本文提到的新增表、字段、接口、测试均待实现；本次不改代码、不提交。
- 实施负责人：Codex；Lead 验收。先数据/证据适配，再状态接口，再计划服务与前端接线。
- 允许实施范围：`backend/app/{models.py,schemas.py,db.py,router_mistakes.py,router_learning.py,router_review.py,router_quizzes.py}`、相关 services、前端错题/今日任务消费组件与 tests；共享文件串行改。
- 不改课程完成判据、SRS 间隔算法，不重启 8000，不 git commit；B1 同文件在施工时先等待交接。
- 依据：`docs/audit/plugin-adoption-plan.md`（协商结论优先）、`docs/audit/learning-model-borrow.md`；配对按本次用户要求执行，watch 可为材料阅读，不强制视频。

## 已核实基线与依赖

| 实际来源 | 现状与接入要求 |
|---|---|
| `services/srs.py` | `ReviewItem.status=learning/mastered` 是复习调度状态；`review_date` 使用北京时间日界，不得替换为错题三态 |
| `services/knowledge.py` | `kp_questions` 关联题目/知识点；`touch` 及 `record_quiz_errors` 维护计数，不是独立正确证据门禁 |
| `services/learning.py` | 不存在；已改读 `router_learning.py`，现有 `/learning/suggest` 仅返回 suggestion，无 `/learning/plan` |
| `models.py` | 无 mistakes 表；现有 `questions/quiz_attempts/review_items/review_history`；手录 `/mistakes` 实际创建 Question+ReviewItem |
| `learning_events/block_attempts` | 一次块作答同事务双写，event.detail.attempt_id 可去重；BlockAttempt.correct=False 也可能未批改，必须结合事件 `correct` 与 `detail.graded` |
| `course_lessons`、`services/courses.py` | 有 order_index/status/objectives/estimated_minutes；`course_lessons` 排序与 `next_lesson` 选择入口已存在，无显式知识点前置图 |
| profile | 后端 `profiles.daily_minutes` / `ProfileData.daily_minutes` 承载预算；产品 `profile.minutesPerDay` 映射到此字段，不另造独立预算 |

- B1 为前置依赖：核对当时 models 已有六档默认值/independent/dedupe_key，`knowledge_evidence.py` 尚为旧五档评分；不能据此认定六档门禁已完工。
- 核实日期为 2026-11-12；B1 工作区仍在变动，开工先复核门禁实现与接口，不能覆盖并行修改。
- B2 只调用验收后的 B1 统一证据与档位适配器；未校准按最低档安全排题，不能用 mastery 分数猜六档。

## 数据设计：新增 mistake_states，不污染 questions 与 review_items.status

| 字段 | 类型、约束、含义 |
|---|---|
| id / user_id | UUID 字符串主键 / 当前用户，客户端不得指定 user_id |
| item_key | string(200)，UNIQUE(user_id,item_key)；`question:{question_id}` 或 `block:{block_id}:{question_key}`，不按题干模糊合并 |
| question_id / block_id / question_key | nullable FK questions / nullable FK lecture_blocks / nullable string；两种题源择一，块题 key 不冒充 questions 外键 |
| subject_id / point_ids | nullable FK subjects / JSON string[]，只收服务端核实的同用户知识点关联；缺关联允许留空并待人工校准 |
| status | enum `pending/corrected/redo_passed`，默认 pending；中文展示待验证/已订正/已复做对 |
| cause / fix | nullable text；后两态必须 trim 后非空，各 1–2000 字；cause 为错因、fix 为修正方法，不复用答案纠错表的 reason |
| cycle / version | int≥1，默认 1；cycle 是再次错答后的处理轮次，version 用乐观锁 |
| origin_ref / last_wrong_ref | JSON `{kind,id,question_key}`，kind=manual/quiz_attempt/review_history/learning_event；存初始与本轮最近错答出处 |
| corrected_at / redo_at / redone_at | nullable UTC 时间；redo_at=corrected_at+24h，且复做须不同北京时间学习日 |
| redo_evidence_id | nullable FK knowledge_evidence；多知识点证据 ID 列表存审计事件，取同一原始作答，不能按点重复算作答 |
| calibration_reason | nullable text；缺判分、独立性、关联或来源的具体原因，未校准时非空 |
| origin_snapshot | JSON object；原始 `{stem,answer,reference_answer,graded,correct,source,occurred_at,attempt_key}`，未知值为 null，手录 answer=my_answer |
| created_at / updated_at | UTC 时间；索引(user_id,status,redo_at)、(user_id,question_id) |

- 对 question_id/block_id 删除使用 SET NULL；保留 item_key、原始题/答案/判分/来源快照及转态事件，断链标待校准，不继续认证。
- 新增 `LearningEvent(kind="note")` 审计，detail 固定含 `event_type="mistake_transition",mistake_id,cycle,from,to,cause,fix,origin_ref,evidence_ids,version`；原始历史不覆盖。
- 单次错答由服务端适配器归一为 `{attempt_key,question_key,answer,graded,correct,independent,used_hint,used_answer,occurred_at,point_ids}`；缺失独立性为 null。
- 唯一 attempt_key：quiz=`quiz_attempt:{id}:{question_id}`；review=`review_history:{id}`；块优先 `block_attempt:{id}`，关联 event 使用同 key；手录=`manual:{question_id}`。

## 状态机与证据门禁

1. 已判错或用户手录错题创建 pending；未知判分保留待批改，不从 False 占位造错题。
2. pending → corrected：提交 cause+fix，服务端记录 corrected_at/redo_at；不写独立正确证据、不升档、不把 due_at 提前复习当通过。
3. corrected → redo_passed：新作答时间≥redo_at，且晚于 last_wrong_ref 和本轮订正；北京时间日期不同；题目为原题或有明确同知识点变式关联。
4. 只接收服务端已判 `graded=true,correct=true,independent=true,used_hint=false,used_answer=false` 的原始作答；自评 quality、旧答案、讲解、照片上传本身均不算。
5. 使用 B1 原始作答 dedupe_key 复用/创建证据，禁止为复做另复制 quiz 证据；B1 决定来源类型与能否升级，B2 不能把普通 review 改名 quiz 绕门禁。
6. 本轮同证据重复请求幂等；错误/提示/看答案不进 redo_passed，保持 corrected 并记录反馈，由 SRS 按既有算法调度。
7. corrected/redo_passed 后发生新的已判错作答：cycle+1 → pending，清空当前 cause/fix/订正与复做时间、证据引用，旧值保留审计；旧证据不能认证新轮。
8. 订正后修改 cause/fix 必须带 version，重置 corrected_at/redo_at；redo_passed 不允许直接改为已通过，必须重新订正一轮。
9. 状态、审计、证据去重在同事务落库；version 冲突回滚，不重复累计 knowledge/SRS 计数。

## 接口契约（均挂 /api；新增部分不得误报已存在）

| 方法 / 路径 | 输入 | 输出 |
|---|---|---|
| 现有 POST `/mistakes` | 保持 MistakeIn；手录 my_answer 须进入原始快照 | 保持原 question/review_item 等；追加 `mistake: MistakeStateOut` |
| 新增 GET `/mistakes` | `status?`,`subject_id?`,`offset=0`,`limit=50(1..200)` | `{items: MistakeStateOut[],total:int}` |
| 新增 GET `/mistakes/{id}` | 同用户 id | `MistakeStateOut` 含上述状态字段、source、last_attempt_ref、transitions[] |
| 新增 POST `/mistakes/{id}/correction` | `{cause:string,fix:string,version:int,idempotency_key:string}` | `{mistake: MistakeStateOut,transition_id:string}` |
| 新增 POST `/mistakes/{id}/redo-verification` | `{attempt_ref:{kind,id,question_key},version:int,idempotency_key:string}`；不接收客户端 correct | `{mistake: MistakeStateOut,verified:bool,rejection_reason:string|null,evidence_ids:string[]}` |
| 新增 GET `/learning/plan` | `day=YYYY-MM-DD?`（默认今日北京时间）、`subject_id?`,`course_id?`；只读预览 | `DailyPlanOut`，与 suggest 共用同一调度服务 |

- `MistakeStateOut.source={doc_id:string,chunk_id:string|null,page_no:int|null}` 或 null（仅手录无资料允许）；状态读接口不制造来源。
- 新接口错误统一 `{detail:{code,message}}`：404 NOT_FOUND（含越权）；422 INVALID_CORRECTION/INVALID_REF；409 VERSION_CONFLICT/TOO_EARLY/STALE_ATTEMPT/INVALID_TRANSITION/IDEMPOTENCY_CONFLICT。
- 新作答已判错或非独立：200、verified=false、rejection_reason 明确；未批改：409 UNGRADED。幂等键作用域(user,id,operation,key)，请求摘要不同返回 409。
- 兼容既有 review/quiz/block 提交：成功写原始作答时挂统一适配器；补齐 used_answer/独立性/attempt_key 追踪，旧记录缺字段不得默认 independent=true。
- review 的 `/check` 仅预览判分且展示答案，不能认证复做；真正作答入口记录已展示答案的服务端标记，防止 used_answer=false 伪装独立。
- 每日完成记账拟新增 `daily_task_completions(user_id:string,day:date,task_id:string,minutes:int,task_snapshot:JSON,completed_at:UTC)`；复合主键前三项，索引(user_id,day)，minutes>0。task_snapshot 保留完整任务；同日跨学科统一汇总。
- minutes 由服务端依据材料长度/题量与任务级别估时，写入签名 task_token；客户端不能随报分钟。GET 仅读 completion，签名不写库；历史学习事件不直接猜算完成分钟。
- 拟新增 POST `/learning/plan/tasks/{task_id}/complete`：输入 `{task_token:string,idempotency_key:string}`，签名载荷含用户/日期/任务快照/分钟；返回 `{task_id,completed_minutes,remaining_minutes}`；伪造或跨日 token→422。
- 完成事务使用 SQLite 写事务串行保护该用户当日预算，先查复合唯一键，重复直接返回原记账；再校验签名与预算，并插入完成行。并发超预算→409；待做候选排除已完成 ID，不能重复扣分钟。

## 每日计划字段与排序

`DailyPlanOut={day,timezone:"Asia/Shanghai",minutes_budget:int,total_minutes:int,completed_minutes:int,remaining_minutes:int,tasks:Task[],deferred:Deferred[]}`。

| Task 字段 | 契约 |
|---|---|
| id / kind / pair_id | 稳定哈希任务 ID / watch、practice、review、redo / nullable string；watch 与 practice 必须共 pair_id 且同 target_point、lesson_id |
| reason | 非空一句话（≤160 字），说明该点的证据缺口/到期原因、为何选这份材料这段与这道题；模板也须使用实际数据 |
| source | `{doc_id:string,chunk_id:string|null,page_no:int|null}`；至少 chunk_id/page_no 一项非空；page_no 是 1 起物理页 |
| target_point / minutes | 同用户 knowledge_point ID / 正整数；所有任务合计≤minutes_budget |
| course_id / lesson_id / block_id | nullable string；课程任务必须带前两项且属于同一课程 |
| question_refs / level / due_at | `{kind,id,question_key}[]` / basic、guided、variant、mixed / nullable UTC 时间；review/redo 必须有题引用 |
| prerequisite_point_ids | string[]；必须来自共享课程前置解析，不由 LLM 临时发明 |
| task_token | 服务端签名字符串，覆盖用户、日期、任务 ID、分钟数；完成记账时验证 |
| status | pending/completed；已完成任务从 completion.task_snapshot 恢复展示，配对内完成一半时另一半仍保留 |

1. 服务端读取 profile、统一证据与评价，预算等于 daily_minutes；先形成全学科的稳定全日计划，再按学科/课程过滤展示，不分别分配整份预算。
2. 先取 `review_queue.due_queue`（保留日配额、两次上限、学科轮转），并入已到 redo_at 的复做，按到期优先且稳定排序；同题 review/redo 合并一次、保留双重理由。
3. 再按 `course_lessons/next_lesson` 选当前课时；提取共享 eligible_lessons/points 解析器供 plan、suggest、learning/start 使用，禁止各造一套顺序。
4. 新增结构化 `lesson_points(lesson_id,point_id,order_index)` 关联表；沿用课时序，前课未完成不安排后课新授；可插入已学前课复习，不把复习视为解锁新课。
5. lesson_points 仅回填可核实的题目/讲义知识点映射；objectives 自由文本不可靠时留待确认，不按名称猜点。多前置必须全部达标，环/缺绑定阻断并报告。
6. 六档准入：没接触/见过→basic；能跟做→guided；能独立做及以上→variant；mixed 要所有参与点至少能独立做且前置已满足。练习结果仍须经 B1 才能升档。
7. 新授按 watch+practice 原子组估时入队；不能只保留一半。review/redo 是独立任务，不强塞 watch；需要补讲时另加成对任务。
8. 先切出可独立完成的小组/小题，再检验预算；不能截断教材来源、强缩分钟或超额。预算不足保留空计划/较少任务，deferred 记录剩余原因。
9. deferred=`{candidate_id,reason_code,required_minutes:int|null}`，reason_code=budget/source_missing/point_unmapped/prerequisite/stage/quota；漏项必须可解释。
10. 来源按已验证 chunk 优先兼容 B2；B3 就绪再加 page_no。核验 chunk 属于 doc/用户且支持目标点，locator 不可猜作物理页，缺来源不输出任务。
11. suggest 保持 `{suggestion}` 外形，但使用同一候选和排序；空计划返回 suggestion=null。GET 预览不写任务/证据，不推进课程，不重复消耗预算。
12. 令全日计划 G=今日完成快照（ID 去重）+预算内待做任务；`completed_minutes=Σ今日completion.minutes`，`remaining_minutes=minutes_budget-completed_minutes`；`total_minutes=ΣG.minutes=completed_minutes+ΣG.pending.minutes≤minutes_budget`。
13. tasks 为 G 按学科/课程过滤后的完整任务，含已完成项；无过滤时 `Σtasks.minutes=total_minutes`，有过滤时 `Σtasks.minutes≤total_minutes≤minutes_budget`；返回的三个分钟汇总仍为全日口径，禁止重新分配整日预算。

## 迁移与执行顺序

1. 在脱敏数据库副本备份并记录现有行数，沿用 `db.py` 的幂等建表/升级方式，新增表、约束、索引；提供 dry-run 报告与可重复运行的回填入口。
2. review_items + 对应 Question 生成 pending；quiz results 仅 grading_status=graded 且 correct=false 才采错答，results=null 不凭总分推每题结论。
3. BlockAttempt 必须能关联事件并确认已判错；跨表按 attempt_key 去重。manual 为用户自报错题，标明证据来源，不能计成独立作答。
4. 旧 mastered、连续正确、quality=5 均不回填 redo_passed；有旧答对但缺 cause/fix/独立性/时序，仍 pending，并写 calibration_reason。
5. 补齐 lesson_points、验证全部跨用户引用；无映射单独清单。回填不改旧作答、ReviewItem.status/due_at/计数，不生成虚拟 quiz。
6. 迁移第二次运行新增数=0；保留 dry-run/实际计数对照、重复归并数、缺证据数。关闭 B2 功能开关可回旧读路径，保留新表与审计供恢复。
7. 后端契约稳定后串行接错题徽标、订正表单、复做状态、理由/来源/分钟展示；先验证源定位，再接每日计划；本次交付不运行迁移。

## 测试与可执行验收（实施后执行）

- 新增 `tests/test_b2_mistake_states.py`、`test_b2_daily_plan.py`、`test_b2_migration.py`；TestClient+临时 SQLite，冻结 UTC/北京时间，模型与网络 stub。
- 定向命令（仓库根）：`.venv\Scripts\python -m pytest -c backend/pytest.ini tests/test_b2_mistake_states.py tests/test_b2_daily_plan.py tests/test_b2_migration.py -q`。
- 全量命令（根）：`.venv\Scripts\python -m pytest -c backend/pytest.ini tests -q`；前端在 frontend 运行 `npm run build`。

| 场景 | 必须通过的断言 |
|---|---|
| 三态 | 空 cause/fix→422；有效订正仅 corrected，独立正确证据数不变；前端不可直接 PATCH status |
| 新证据 | 旧 attempt/同日/不足24h/错点/未批改/看答案/用提示/猜测均不能通过；跨天且满24h新独立正确→redo_passed |
| 幂等与并发 | 同原始作答双写只一份证据；同请求重放版本和计数不变；并发一胜一冲突；失败事务无残留 |
| 再错 | 已通过后新错答→新 cycle/pending；旧 cause/fix 和证据可审计、不能再次认证 |
| 来源 | task 每项 reason/source/target_point/minutes 合法；doc+chunk或物理页可打开；无来源进 deferred，不伪造页码 |
| 预算/配对 | 预算1/10/30分钟、到期超额、多个学科、重复生成均不超日上限；每个 watch 恰有同组 practice，装不下整组延期 |
| 完成记账 | 伪造分钟/跨用户token→422；同task并发仅一行；不同task并发不超额；完成watch后practice与完成快照仍成对；全日与过滤任务分钟公式均成立 |
| 顺序/档位 | 到期在新授前；课序不跳；未接触不出变式；mixed 任一点未独立即阻断；suggest/start 与计划当前课时一致 |
| 迁移/隔离 | 空库、旧库、二次迁移、未知判分、删除来源、跨用户全部覆盖；旧 SRS 数值不变；缺证据未被认证 |

- 真实链路在测试账户/数据库副本执行：录错→订正→冻结次日时钟并独立复做→看三态与审计；生成10分钟计划→点源材料→完成一组→重取计划核对总预算与复习优先。
- Lead 留存接口 JSON、源定位截图、状态截图、定向/全量测试与 build 结果；所有断言通过才接收 B2，按本次约束不提交。
