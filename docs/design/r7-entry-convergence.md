# R7：复习 / 今日任务入口收敛设计

> 日期：2026-11-14；基线：`c28accd`，评审开始时工作区干净。
> 状态：设计交付，尚未实施；本次只读源码与 SQLite，仅写文档，禁止提交。
> 归属：跨域到期事实归一化为 shared；SRS / retention / 错题状态仍由复域拥有；计划编排归教域。
> 依据：`../audit/health-backend.md` §2.3、§5；下述结论以本次源码和只读数据为准。

## 1. 结论与范围

采用“一份到期事实、一个计划编排器、多个执行器”。
新增 `services/due_service.py`，统一 SRS、延迟复测、错题复做候选；它不扣配额、不写完成记录。
`GET /api/learning/plan` 是唯一面向今日任务的编排入口，负责日预算、SRS 配额、理由链、配对与冲刺模式。
前端先收敛到 plan；旧 GET 保留兼容薄封装并分阶段 deprecated，不在 R7 删除端点。
SRS 作答、retention 判定、错题订正 / 核验、生词调度保留各自事实写入口，不能因入口合并改变状态机。
“复习已做”“复做通过”“知识点掌握”是不同事实；计划完成也不构成掌握证据。

| 决策 | 结论 | 理由 |
| --- | --- | --- |
| `/today` 并入谁 | 前端使用 plan；旧响应由兼容适配器投影 | 消除同屏双队列，保留旧书签和旧客户端 |
| `/review/items` 并入谁 | `due=true` 退为复域候选查询；今日编排交给 plan | `due=false` 全量错题目录不是计划，必须保留 |
| `/retention/due` 并入谁 | 读同一 due_service，页面列表从 plan 获取 | 排期 / 作答 / 历史统计仍是独立业务 |
| `/cram/today` 并入谁 | 前端改为 `plan?mode=cram`；旧版投影保留 | 冲刺改变排序策略，不另造到期判据或预算 |
| 生词怎么办 | 由 plan 的 word 适配器保留；不塞入本次三类 due 接口 | 避免 TodayPage 迁移后丢失现有生词任务 |
| 是否立即删除旧端点 | 否；至少两个 Beta 发布周期后再评估 | 返回结构差异大，且还有目录和深链用途 |

R7 不改 SRS 间隔算法，不搬迁事件表，不批量补知识点，不清理历史事件，不重做整站导航。
下文的接口、开关、测试文件是实施要求，不能理解为当前已存在。

## 2. 现状盘点

### 2.1 四入口与新计划对照

所有路径带 `/api`；router 内部省略该统一前缀。入口族 `/retention` 实际列表路径是 `/retention/due`。

| 入口 / 源码 | 数据来源 | 到期或入选条件 | 配额、排序、截断 | 前端调用点 |
| --- | --- | --- | --- | --- |
| `GET /review/items`；`router_review.py:list_review` | `review_items` 联结 `questions`；章节 / 文档推导学科 | 默认 `due=true`：`due_at <= now`，当天已做两次不再到期；`due=false` 不判到期 | 默认 quota 为设置值或 10；学科轮转，学科内 due_at / id 升序；同日重试不占新题名额；默认 limit=50，最大 500 | `api/client/review.ts:reviewItems` → `pages/ReviewPage.tsx:load`；目录另用 `due=false, ignoreQuota=true, limit=500` |
| `GET /retention/due`；`router_retention.py:due` | `learning_events(kind=check).detail`，联结讲义块和课程；排除已有 retention 回答 | JSON `due_at <= now` 且 question 非空、讲义块仍存在；已有回答无论对错都结束本次排期 | 无分钟或数量配额；按规范化 due_at / event_id 升序 | `api/client/review.ts:retentionDue` → `PracticePage.tsx:RetentionModal`；同页 RetentionCard 另调 summary |
| `GET /today`；`router_today.py:get_today` | SRS due_queue + `user_words` + 六档薄弱点；完成读 `today_knowledge_completions` | SRS 同上；生词 due_at 到期且非 mastered；薄弱点没有时间到期概念，按组排除今日已回顾点 | **SRS 隐式沿用默认 quota**；生词 / 薄弱点无总预算；三类固定 3 / 1 / 5 分钟；生词 due_at / word 排序，薄弱点按 mastery_policy 后分组 | `api/client/knowledge.ts:today` → `TodayPage.tsx`、`TodayTasksCard.tsx`；卡片挂在 `LibraryPage.tsx` |
| `GET /cram/today`；`router_cram.py` → `services/cram.py:today` | 聚合知识点 + `wordbook.cram_items` | 知识点不是到期查询：六档较高且 wrong_count=0 才排除；生词 due_at 到期或 wrong_count>0 | 无日预算、无 SRS quota；limit 默认 10、最大 500；知识点分数 `0.4*(100-六档派生进度)+0.3*(importance/5*100)+0.3*(min(wrong_count,5)/5*100)`；生词另用 0.6 / 0.4 权重，合并后分数降序 | `api/client/knowledge.ts:getCramToday` → `CramPage.tsx:load`；可嵌入 PracticePage / TodayPage |
| `GET /learning/plan`；`router_learning.py:get_daily_plan` | SRS due_queue + `mistake_states` + 当前课时 / 讲义块 / 知识点 + `daily_task_completions` | SRS 到期；错题 corrected 且 redo_at 到期；当前课程和薄弱补练不是到期项；**尚未接 retention** | SRS quota 先裁剪；review / redo 同题合并，按 due_at 优先、同刻 review 优先；再课程 watch+practice 原子组、最后一条薄弱补练；总分钟不超 profile.daily_minutes，默认 30 | `api/client/learning.ts:learningPlan` → `DailyPlanPanel.tsx`；PracticePage 的 today / retest 分区挂载 |

### 2.2 对背景表述的校正

`/today` 调用 `due_queue(db, timestamp=...)`；该函数默认 `ignore_quota=False`，不是“完全无配额”。
真实冲突是 `/today` 没有覆盖全部任务的分钟预算、理由链、成对约束和计划完成账。
retention 的时间字段是 `detail.due_at`；`redo_at` 属于 `MistakeState`，不是 retention 字段。
cram 的知识点推荐无需到期，不能把它的全部列表直接改名为“到期事项”。
`reviewed_today` 当前按 ReviewItem 的 `last_review_date` 计不同题，不按 ReviewHistory 次数计；重试豁免不得丢失。
`redo_due` 当前默认只取 20 条；迁移时不能把这个截断误当成全库只有 20 条到期。

### 2.3 调用链与现有缺口

| 位置 | 当前行为 | R7 需修复的具体问题 |
| --- | --- | --- |
| `PracticePage.tsx` 的 `tab=today` | RetentionCard + DailyPlanPanel + LearningSuggestionCard + TodayPage 同时展示 | 同一屏出现三套任务来源，重复标题、计数与“下一步” |
| 同页 `tab=retest` | retention 单独弹窗，同时显示完整 DailyPlanPanel | 复测入口与日计划互不记账 |
| `TodayPage.tsx` | 客户端串起 review / word / knowledge，回顾完成写旧 complete | 顺序由前端维护，不消耗计划分钟 |
| `DailyPlanPanel.tsx`、`utils/dailyPlan.ts:planTaskHref` | review / redo 都只跳 `/practice?tab=review` | 不能定位具体任务；前端尚无调用 plan complete 的客户端方法 |
| `ReviewPage.tsx` | `check` 可揭示答案；`attempt` 推进 SRS；defer 也触发 onCompleted | “跳过 / 延期”不能被执行器误记为已完成任务 |
| `App.tsx` 旧路由 | `/today` 跳 `/practice`，默认 tab 为 review；`/review` 静态跳转 | 今日卡片可能落错分区；静态跳转会丢 item / subject_id 查询参数 |
| 客户端 / 类型组织 | 已拆为 `api/client/*.ts`、`api/types/*.ts`；后端 models / schemas 已拆包 | 体检旧文件名有漂移；实施须改实际模块而非重建单文件 |

### 2.4 只读数据快照与可复核查询

快照：2026-11-14 08:46 UTC 附近，`file:data/study.db?mode=ro`，开启 query_only 与读事务，`total_changes=0`。
SRS 共 4 条，due_at 均早于快照时刻；按 kp_questions 联结同用户知识点，**4/4 已映射**。
“4 条无映射”是历史风险，不是当前事实；仍需固定缺映射测试样本，不能删掉该门禁。
check 共 45 条：43 条仅含 answer / checkpoint_id / result，是课堂检查；另 2 条含 question / due_at，是复测排期。
retention 回答 1 条；上述 2 条排期尚待回答 1 条且已到期。不能把 43 条课堂检查计成坏 JSON 或待复测。
45 条 check 均无顶层知识点映射；两条复测能否通过块题 / lesson_points 唯一解析，仍须实施时核对。
mistake_states 当前 0 条、user_settings 当前 0 条；错题复做及额度冲突必须靠隔离测试库验证。

```python
import sqlite3
con = sqlite3.connect("file:data/study.db?mode=ro", uri=True)
con.execute("PRAGMA query_only=ON")
con.execute("BEGIN")
rows = con.execute("""
 SELECT r.id, count(kp.id) AS mapped
 FROM review_items r
 LEFT JOIN kp_questions m ON m.question_id=r.question_id
 LEFT JOIN knowledge_points kp
   ON kp.id=m.knowledge_point_id AND kp.user_id=r.user_id
 GROUP BY r.id
""").fetchall()
assert len(rows) == 4 and all(mapped > 0 for _, mapped in rows)
assert con.total_changes == 0
con.rollback()
con.close()
```

以上 4 条断言只用于复核本快照；未来数据增长时不能作为产品验收的固定数量。

## 3. 公共到期事实接口

### 3.1 分层与职责

调用关系：`各事实存储 → due_service → daily_plan → 页面 / 旧响应适配器`。
due_service 只负责归一化、同用户归属检查、时间判定和稳定标识；不调用 router，不启动 LLM，不写数据库。
各类候选一条一条保留；跨类型是否能共同完成，由计划编排判断，不在事实层吞并。
生词由 wordbook 适配器提供，薄弱点由 mastery_policy 提供；均不冒充本次 due_service 三类事实。

```python
def due_reviews(db, user, subject_id=None, kinds=None, *, as_of=None) -> list[DueItem]:
    """统一业务签名 due_reviews(user, subject_id, kinds)；db 为显式会话依赖。"""
```

`user` 为服务端注入的 UserContext，至少含 user_id；不能由前端自由传入其他用户 ID。
`kinds=None` 等于三类全选；空集合返回空列表；非法 kind 返回 422 `INVALID_DUE_KIND`。
`subject_id=None` 查询该用户全部学科，含无法归类项；指定他人 / 不存在学科一律 404。
`as_of` 默认为单次捕获的 UTC now；一次计划构建只取一次时间，学习日统一 Asia/Shanghai。
数据库无时区时间按 UTC 解释；有时区时间转换 UTC；外部统一 RFC3339 `Z`，不能用本地日期代替到期瞬间。
事实查询不受 quota / limit / minutes 影响；生产可内部分页扫描，不能暗中截成 20 / 50 条。

### 3.2 DueItem 契约

| 字段 | 类型 / 空值 | 精确定义 |
| --- | --- | --- |
| `id` | string，必填 | `srs:<review_item_id>` / `retention:<check_event_id>` / `redo:<mistake_id>:<cycle>`；跨日稳定 |
| `kind` | enum，必填 | `srs`、`retention`、`mistake_redo` |
| `subject_id` | string 或 null | 同用户学科；无法确定保留 null，不借用其他用户或相邻学科 |
| `knowledge_point_id` | string 或 null | 真实映射的主要点；多点详情另取，缺映射保留事实并交 plan deferred |
| `due_at` | RFC3339 UTC string，必填 | SRS.due_at / check.detail.due_at / MistakeState.redo_at，不是生成时间 |
| `priority` | int，必填 | `min(365, floor(max(0, as_of-due_at).total_seconds()/86400))`，仅表示逾期整天数 |
| `reason` | string，必填，1–160 字 | 例如“间隔复习已到期”“讲义延迟复测已到期”“订正后等待期已结束”；不能包含答案 |

列表稳定排序为 `(due_at ASC, kind_rank ASC, id ASC)`，kind_rank：srs=0、retention=1、mistake_redo=2。
priority 是解释性数据，不是掌握度，也不替代默认排序；冲刺额外权重只属于 plan 策略。
内部可保留已批量加载的 SourceRef / QuestionRef / block_id / cycle 等上下文，避免按 ID 反复查询。
公共 DueItem 保持上述七字段；题干、选项、答案、个人作答均不放入聚合列表。

```json
{
  "id": "retention:check-123", "kind": "retention",
  "subject_id": "subject-1", "knowledge_point_id": null,
  "due_at": "2026-11-14T08:00:00Z", "priority": 0,
  "reason": "讲义延迟复测已到期"
}
```

### 3.3 三类事实的准入规则

| kind | 选择条件 | 排除条件 / 关联校验 |
| --- | --- | --- |
| srs | 本用户 ReviewItem + 本用户 Question，`due_at <= as_of` | 同学习日 reviews_today>=2 排除；不按 status=mastered 一刀切，沿用 is_due |
| retention | 本用户排期 check、有非空 question 和合法 due_at，且 due_at<=as_of | 同用户 retention.detail.check_event_id 已引用即排除；块 / 课程需归当前用户；课堂 checkpoint check 不参与 |
| mistake_redo | 本用户 MistakeState.status=corrected，redo_at 非空且<=as_of | pending / redo_passed 不进入；保留 cycle；损坏或跨用户题源禁止执行并进入诊断 |

SRS 学科沿用 review_rows 的章节 → 题源文档 / review 文档 → 文档章节回退，并逐关联验证用户归属。
知识点沿用 points_for_question 的稳定创建时间 / ID 顺序；不以同名分组代表点替换真实映射。
retention 优先顶层 knowledge_point_id，其次 detail 中显式 ID，再按块内同题显式映射 / 唯一 lesson_points 解析。
多个知识点有歧义时不套用“块内第一题”或“课时第一个点”；knowledge_point_id=null，plan 记录 point_unmapped。
JSON detail 先判对象类型；课堂检查判别在前；疑似排期但时间非法 / question 缺失进入 invalid_schedule 诊断。
invalid_schedule 不输出伪造 due_at；诊断可由内部 `scan_due(...).issues` 给 plan，公开 due_reviews 仍只返回列表。
issue 含 source_id / reason_code / subject_id，不回显答案；GET 只返回诊断，不在读路径修 JSON 或写审计行。
缺块 / 缺题源项返回 source_missing 诊断及待修数量，不静默归零；原始记录保持不变。

## 4. 唯一计划编排入口

### 4.1 API 与新增字段

保留 `GET /api/learning/plan?day=YYYY-MM-DD&subject_id=...&course_id=...`，新增可选 `mode=normal|cram`。
day 省略为当前学习日；R7 仅支持当天编排，非当天明确 422 `UNSUPPORTED_PLAN_DAY`，不以旧日期套当前到期数据。
normal 是默认；mode 不影响同一事项的任务 ID、完成账和日预算，切模式不能再次获得配额。
保持既有 day / timezone / minutes_budget / total_minutes / completed_minutes / remaining_minutes / tasks / deferred。
新增 `mode`、`generated_at`、`policy_version="r7-v1"`；额度摘要及原始到期计数如下。

| 字段 | 类型 | 口径 |
| --- | --- | --- |
| `due_counts` | `{srs:int,retention:int,mistake_redo:int}` | 全日未按预算裁剪的事实数，不能直接称“剩余任务数” |
| `review_quota` | `{limit:int,used:int,remaining:int,retries:int}` | 全用户当日 SRS 不同题配额及当前到期重试数 |
| `tasks[].due_ids` | string[]，默认 [] | 对应 DueItem.id；合并任务可含多个事实 |
| `tasks[].action` | `{kind:string,ref_id:string}` 或 null | 精确执行定位；kind=review_item / retention_check / mistake / word / lesson |
| `tasks[].kind` | 原枚举 + retention / word | 保留 review / redo / watch / practice，不能将未知 kind 默认转 practice |
| `tasks[].target_point` | string 或 null | 知识类任务仍必需真实知识点；word 允许 null，且不使用六档字段 |
| `tasks[].source` | SourceRef 或 null | 知识类沿用资料定位门禁；word 以词条 action 定位，显式采用独立门禁 |
| `deferred[]` | 原字段 + subject_id / due_ids | 新增 invalid_schedule / source_changed；保留 point_unmapped / source_missing / quota / budget 等 |

remaining_minutes 继续表示 `max(0, budget-completed_minutes)`，不是“还可追加排程”。
新增 `unallocated_minutes=max(0,budget-total_minutes)`；前端显示“还可排”使用它，避免两种剩余混淆。
过滤学科 / 课程前完成全日排程，再过滤展示；due_counts、review_quota、分钟摘要始终标明全日口径。
deferred 有明确学科时同步过滤；null 诊断保留在全局修复摘要，不泄漏其他学科详情。

### 4.2 编排顺序与配额归属

normal 顺序：有效到期事实 → 当前课时 watch+practice 原子组 → 生词到期任务 → 至多一条薄弱补练。
每条 review=3 分钟、redo=4 分钟、retention=4 分钟、word=1 分钟；新授估时沿用既有算法。
先验证映射 / 来源并记录 deferred，再对可执行 SRS 按学科轮转分配剩余名额；坏数据不能占满名额。
SRS 设置 quota（默认 10）只约束 SRS 首次题，不限制 retention / redo / word；总分钟约束所有任务。
重试沿用“同学习日已做过该 ReviewItem 且未达两次”的口径，不占新题名额，但仍需要分钟。
SRS 同学科 due_at / id 升序，轮转分配名额；再与其余已准入到期事项按统一 due_at 顺序编排。
因 quota / budget 未选中只返回 deferred，不修改源 due_at；真正延期仍须显式调用原 defer。
已完成分钟先从总预算扣除；课程配对装不下整组延期，已完成半组只安排剩余半组。
plan 的 GET 只是预览，不占位；执行开始重验事实、配额和 token，拒绝已失效来源，返回 409 `SOURCE_CHANGED`。
新 UI 在执行 POST 上传可选 `plan_context={task_id,task_token}`；旧客户端不传时维持原手动练习契约。
计划内 SRS 在写事务提交前再核对首题配额，和本次调度更新原子提交；不能只在 GET 或判分前检查。
超额返回 409 `REVIEW_QUOTA_EXCEEDED`；旧 ignore_quota 手动练习是兼容例外，不得借此生成新的计划分钟。

单次任务完成 ID 继续用服务端哈希；v2 键包含学习日、原始事项身份与 attempt_slot。
SRS attempt_slot 为当天第 1 / 2 次，避免第一次完成后十分钟重试被 completed_ids 吞掉；redo 键包含 cycle。
mode 不入任务键；retention 用 check ID；不使用前端数组序号或知识点名称作完成键。
保留当日 v1 token 校验和旧完成快照读取；v1 已完成 SRS 折算为 slot=1，兼容映射在读层完成。
新旧键不能重复扣分钟；实施时用 token version / canonical obligation key 识别同一完成，次日自然切 v2。
完成快照同时保存每个 due_id 的 slot / cycle 与 action_refs；下次构建按这些义务键消除已尝试项。
合并前后任务 ID 即使变化，同一义务也只能记账一次；needs_work 的旧轮次不能因拆回单项而再次扣分钟。

### 4.3 同题去重和完成语义

仅有同一知识点或相似题干不能合并；必须同一用户、同一持久化 question_id / 明确块题键。
SRS + redo 可共用一次作答；due_ids 与 question_refs 保留两类引用，估时取较大值 4，不把分钟相加。
retention 仍用讲义判定协议，R7 默认不与 SRS / redo 合并；显示“延迟复测”，避免假称一次作答已满足全部核验。
提交链路：事实执行器成功 → 如有 redo 引用则提交原 redo-verification → plan complete 幂等记账 → 刷新共享计划。
新增响应 `attempt_ref={kind,id,question_key}`，只作为记录引用；复用已有 ReviewHistory / LearningEvent / WordReview 等主键。
plan complete 请求新增 `action_refs: AttemptRef[]`；服务端核对归属、事项匹配、学习日、SRS slot / redo cycle。
核对依据是已提交动作的时间 / 轮次快照；不能因成功作答已推进 due_at 或状态而拒绝后续记账。
redo 不通过时可记录本次已尝试分钟，但返回 `outcome=needs_work`；不得把订正状态改成 redo_passed。
完成账代表投入任务，掌握度 / 复做通过只能由原证据与状态机判定；UI 分开显示“已练习”和“已复做对”。
延期、只打开详情、展示答案均不能当作作答完成；课程阅读完成依赖既有块学习事件，不写做题证据。
事实提交后记账失败时，保存 action_refs，提示“结果已保存，计划待同步”；只重试 complete，不重新提交答案。
各执行 POST 增加可选 Idempotency-Key，复用既有幂等设施；同键异载荷 409，重试回原记录，避免重复判分。
跨午夜已保存事实仍有效，旧日 token 的 complete 返回 INVALID_TOKEN；提示已跨日，不在新日补扣昨日分钟。
开始执行不强占预算；并发 complete 沿用写锁与预算校验，超额 409，保留已产生的真实学习记录。

### 4.4 执行详情与完成请求示例

新增 `GET /api/learning/plan/tasks/{task_id}/content`，请求头 `X-Plan-Task-Token` 传服务端签名令牌。
详情只验令牌身份、当前学习日、源归属和当前可执行状态，不重新运行带 quota / limit 的列表来找题。
响应为 `{task_id,action,prompt,options,block_id,source}`；action 为计划中相同定位，options 无选择题时为空数组。
prompt 为该动作真实题干 / 词条 / 课程阅读内容；不含 answer、correct_answer、explanation 或评分锚点。
这仍属于 plan 的单任务读取，不新增编排器；答案展示继续使用显式揭示接口并留下服务端记录。
请求缺 token / 格式错误为 422 INVALID_TOKEN，源越权 / 不存在 404，已结束或来源改变 409 SOURCE_CHANGED。
新增 content 路由与 complete 接线若使 router_learning 增长，先把既有计划路由抽成教域独立模块并登记架构。

```json
{
  "task_token": "<server-signed-v2-token>",
  "idempotency_key": "<stable-client-request-id>",
  "action_refs": [{"kind": "review_history", "id": "history-123", "question_key": "question-1"}]
}
```

请求仍发 `POST /api/learning/plan/tasks/{task_id}/complete`；分钟只信 token，不接受客户端自报。
返回保留 task_id / completed_minutes / remaining_minutes，新增 outcome=completed|needs_work 和 saved_action_refs。
新增 verification_state=verified|legacy_unverified；该字段只说明动作回执核验情况，不表示掌握或答对。
`saved_action_refs` 是验证后的引用，供网络重试与 UI 对账，不包含学生答案或模型判分文本。
新增失败码 ACTION_REQUIRED / ACTION_MISMATCH 返回 422；BUDGET_EXCEEDED / IDEMPOTENCY_CONFLICT 保持 409。
v1 无 action_refs 的旧请求保留原记账含义，标为 legacy_unverified；只读历史，不视为新证据或复做通过。
v2 任务缺动作回执必须拒绝；retention 用 learning_event 回执，word 用 word_review 回执，watch 用块学习事件回执。

### 4.5 冲刺模式与生词保留

cram 先取同一 due_service，再取现有六档薄弱点 / 生词候选补位；推荐项单列 reason，不增加 due_counts。
cram 不加入新授课程组，normal 仍保留课程配对；已完成课程分钟在两种模式下都计入同一日预算。
到期任务始终先于非到期推荐；到期项内按 `priority DESC, due_at ASC, kind_rank, id`，完全确定性排序。
同一知识点多事项仍保留题目身份；薄弱推荐排除已有可执行任务目标，避免知识点卡和作答重复。
非到期知识点保留原 0.4 / 0.3 / 0.3 公式，生词保留原 0.6 / 0.4 公式；分数不能晋六档。
normal / cram 共用配额、完成账、时长上限；冲刺不默认扩大预算，改日分钟仍走已有档案设置。
word 仅增加计划包装：action.ref_id 为用户词条，source 可空、target_point=null、level/stage 不适用。
生词候选与完成仍由 wordbook 提供；未来合并单词 SRS 属另一任务，R7 不替换其算法。

## 5. 兼容策略与前端影响

### 5.1 旧 API 的最终归宿

| 路径 | 兼容阶段行为 | deprecated / 删除策略 |
| --- | --- | --- |
| `GET /today` | 外形保留 TodayOut；启用投影后由 normal plan 的待做 review / word / 弱点 practice 生成三类；watch / retention / redo 由新页展示 | 前端先迁移，再标整条 GET deprecated；旧 total 仅指可投影三类，文档声明不是完整计划 |
| `POST /today/knowledge/{id}/complete` | 仍写旧“已回顾”标记，不推断掌握或伪造 plan token；新 UI 不再调用 | 保留旧端行为并 deprecated；不自动双写新完成账 |
| `GET /review/items?due=true` | 调 due_service 的 srs，再复用复域配额选择器和原 ReviewOut 序列化；保留 item_id / subject_id / quota / ignore_quota | OpenAPI 标注整个混合 GET deprecated，但说明 `due=false` 目录暂保留；不直接删除 |
| `GET /review/items?due=false` | 继续 review_rows 目录，保留 limit 最大 500 和 ignore_quota 行为 | 后续独立目录 API 建立后再迁移；R7 新页面可继续用于“全部错题” |
| `GET /retention/due` | 同源过滤 retention 并投影旧 event_id / block_id / question / due_at，无计划预算 | 列表 GET deprecated；summary、check、from-wrong、answer 不废弃 |
| `GET /cram/today` | 新前端迁移后，由 cram plan 按知识点 / 词聚合旧 CramOut；无法表达的执行字段留在新 plan | GET deprecated；limit 只影响兼容返回长度；旧形状不再用于执行或声称原始到期数 |
| review attempt / history / settings / defer 等 | 保留各自写入 / 查询职责；新增 plan 上下文不要求旧客户端传 token | 不随“列表编排废弃”一起标废弃 |

兼容模式必须显式标为兼容结果；旧接口不承诺呈现新 plan 的全部任务，不把 retention 硬塞入 ReviewOut。
保留旧序列化器 / 合同测试；deprecated 的是编排用途，不是立刻返回 410 或重定向到不兼容 JSON。
OpenAPI 使用 `deprecated=True` 和替代路径说明；附 `Link: </api/learning/plan>; rel="successor-version"`。
两个发布周期内保留；清理前需旧调用统计连续 14 天为零、深链和回滚演练通过，另行批准删除。
deprecated 不隐含 Sunset 日期；没有确定撤除日时不编造该响应头。

### 5.2 页面与调用迁移表

| 页面 / 模块 | 目标行为 | 需保留的功能 / 定位 |
| --- | --- | --- |
| PracticePage | `tab=today` 只挂统一计划；retention 卡片改为同一计划的筛选提示，去掉并列旧 TodayPage 队列 | `tab=quiz` 手动自测、好题库继续保留；学习推荐作为解释或空态入口，不另算今日队列 |
| ReviewPage | 今日复习列表来自计划的 review / redo；拆出可接收 action / task 上下文的执行器 | 全部错题目录、历史、配额设置、显式延期、MistakeStateBoard 保留；它们不重新编排今日任务 |
| TodayPage | 收缩为统一计划的兼容容器或移除旧串行队列；统一 PlanTaskRunner 接管执行和记账 | 保留 WordPractice、课程深链、知识点详情；不再以“回顾按钮”冒充完成一次补练 |
| CramPage | 使用同一计划状态，切 `mode=cram`；按钮定位 action.ref_id | 通知基于计划中的推荐 / 到期分类，不把知识点数叫到期题数；保留用户通知开关 |
| TodayTasksCard / LibraryPage | 摘要读取共享 normal plan，显示 pending tasks 与已完成分钟 | XP / streak 保持原口径，不作为掌握或服务端完成证据 |
| DailyPlanPanel / dailyPlan utils | 接收共享状态，支持 retention / word、精确 action、任务状态和 deferred | 去掉 unknown kind→practice 的隐式兜底；未知任务展示不可执行提示 |
| App / Sidebar 深链 | `/today` → `/practice?tab=today`；旧 `/review?item=...&subject_id=...` 完整保留查询参数 | `/cram` → 对应冲刺视图；刷新 / 浏览器返回不能丢 task / item / event |

引入 `useDailyPlan` 共享 provider / cache，key 为 user / day / mode；同页只发一次 plan 请求。
执行器 URL 建议 `/practice?tab=today&task=<task_id>`；retention 筛选可用 `filter=retention`，不新建一级导航。
URL 只传 ID，不传完整 token；刷新重新取 plan，任务已结束则显示结果 / 下一项，不能按数组位置继续。
Review / retention / redo / word 成功后统一失效 normal 与 cram 缓存及统计摘要，模式间不残留旧计数。
retention summary 保留近 7 日通过率用途；待做数来自 plan，原始到期数只以 due_counts 明确标注。

### 5.3 移动端入口建议

沿用现有“练习”一级导航，在页内提供“今日”与手动练习分区；不再增加复习 / 复测 / 冲刺一级入口。
首页“开始”直达今日，冲刺放今日的模式切换，复测作为任务类型筛选；浏览器返回保留筛选和当前题。
一次展示一个任务，返回列表后焦点回原任务；复测弹窗内容改由公共执行器使用，避免双层弹窗。
390px 与 1440px 验证同一任务序列、深链、长理由换行和剩余分钟；移动端不得只靠 hover 或颜色区分类型。
不在 R7 引入新视觉体系；前端验收需键盘、触屏、读屏状态提示和手机真实设备记录。

## 6. 实施批次、验收与回滚

### 6.1 四步迁移与放行标准

| 步骤 | 交付边界 | 可执行验收 | 回滚点 |
| --- | --- | --- | --- |
| M1：due_service | 新增只读候选 / 类型 / JSON 归一化，旧入口暂不切；更新 ARCHITECTURE | `pytest -q ../tests/test_due_service.py`；三类边界、隔离、空映射、课堂 check、坏排期、21+ redo、读查询零写入全部通过；固定时刻对比旧 SRS / retention 集合 | 默认开关关闭，生产行为完全仍走旧实现；新服务无迁移数据可撤销 |
| M2：plan 接入 | 接三类 due、word 包装、模式、配额、slot / cycle、完成引用；旧端只做影子对比 | `pytest -q ../tests/test_b2_daily_plan.py ../tests/test_r7_plan.py ../tests/test_review_v2.py ../tests/test_retention.py ../tests/test_retention_loop.py`；预算 / 配对 / 并发 / 双记账断言通过 | 关闭计划开关恢复旧构建；保留 v1/v2 快照兼容读取和已完成分钟，不能重置学习记录 |
| M3：前端收敛 | 共享计划、执行器、深链、首页摘要；旧页面回退包保留 | `npm run build`；R7 浏览器脚本对隔离测试库验证单请求、所有 action、切模式、旧深链、执行后记账重试；1440 / 390 截图；网络记录无旧今日列表请求 | 关闭前端开关使用旧页面；后端保持新完成读取能力，旧页面提示旧兼容视图不重复补扣 |
| M4：旧端 deprecated | 旧响应投影上线，OpenAPI / Link / 说明 / 调用计数；保留目录和写接口 | `pytest -q ../tests/test_r7_compat.py ../tests/test_today.py ../tests/test_review.py`；旧字段 / limit / due=false / ignore_quota / item 定位合同通过；调用清单仅剩目录及明确旧客户端 | 关闭兼容投影开关恢复旧序列化行为，撤 deprecated 标记无需改数据；暂不删除任何端点 |

pytest 命令均从 backend 执行，解释器为 `../.venv/Scripts/python.exe -m pytest`；npm 命令从 frontend 执行。
新增测试文件 / 浏览器脚本在实施批次创建，本设计交付不冒称这些测试已存在或已通过。
建议新增开关：`R7_PLAN_ENABLED=false`、`R7_COMPAT_PROJECTION=false`、`VITE_R7_PLAN_ENABLED=false`。
启用顺序：服务影子校验 → 后端计划 → 前端 → 旧投影；关闭顺序反向，v2 读取兼容必须始终保留。
运行旧二进制回退前，应验证它能读取 v2 完成快照；否则只回退策略开关，不能直接恢复旧构建。
影子校验只在本地隔离库 / 显式诊断工具运行，不在每次 GET 里双算并记录数据库。
M3 前备份 DB；R7 原则上不做 DDL，若实施发现确需表 / 索引迁移，应另列迁移评审和工时。

### 6.2 必须落入测试的验收矩阵

| 场景 | 输入 / 操作 | 预期 |
| --- | --- | --- |
| 到期边界 | due_at 等于 as_of、晚 1 微秒；UTC 跨北京时间午夜 | 等于入队，未来不入队；同一时间戳跨端一致 |
| SRS quota | quota=10，今日已做 8 个不同题，另有 4 新到期和 1 重试 | 最多 2 首次题 + 1 重试；重试仍占分钟，subject 筛选不重新发额度 |
| 缺映射 | 4 条历史型 SRS 无 kp，另有一条映射正常题 | 4 条仍可在原始目录查到且有 point_unmapped；正常题可进入剩余额度 |
| retention 混合事件 | 43 条课堂检查、2 条排期、1 条回答，再加入坏时间排期 | 课堂检查全部忽略；只输出未回答且到期者；坏排期显示诊断，不整页 500 |
| redo 截断 / 轮次 | corrected 21 条，加 pending / redo_passed；同题新 cycle | 21 条候选均可解释；仅 corrected 到期入队；新轮次不被旧完成吞掉 |
| 一题多事实 | 同题 SRS+redo，另有同知识点 retention | 合并前两者留双引用、计 4 分钟；retention 独立；不按知识点误合并 |
| 日内重试 | 首次答错，10 分钟后再次取 plan；第二次后再取 | 重试 slot=2 可排；第二次后当天不再排；两次分钟分别幂等 |
| 分钟 / 配对 | 日预算 10、已做 6，新授成对总计 9 | 整组 deferred=budget；summary 不超过 10，GET 不写完成行 |
| 模式 / 筛选 | normal→cram→normal；切 subject / course；双标签页提交 | 同一事实 ID 与完成账共享；预算不重置；最多一次记账，超额 409 |
| 执行与记账 | 作答成功、complete 网络失败、重试；延期；redo 核验未过 | 不再判分 / 排期；只重试完成账；延期不完成；未过不标 redo_passed |
| 来源与隔离 | 跨用户 ID / 资料下架 / 缺块 / 多 kp 歧义 | 越权 404；失效来源明确 deferred 或 409；不猜映射、不回显答案 |
| 生词 / 旧合同 | 今日 word 完成，访问旧 due=false 目录与旧 item 深链 | word 分钟正确记账；无六档伪映射；目录完整且深链定位不丢 |

### 6.3 批次门禁与生产只读验证

每个实施批次结束在根目录运行 `.venv/Scripts/python.exe scripts/quality_gate.py`，完整 PASS/FAIL 和详情入日志。
新增 / 删除服务同步 `docs/ARCHITECTURE.md` 并运行 `.venv/Scripts/python.exe scripts/check_architecture.py`。
全量门禁独占运行；事前采样 CPU，超过 85% 不启动；`QG_PYTEST_WORKERS=2` 起步，高负载降到 1。
只保留服务与门禁，无其他执行者写文件，不并行 OCR / build / 截图；不能用 --fast 替代全量结果。
前端 build、浏览器截图在门禁结束后单独执行；所有作答 / 写入 E2E 使用临时数据库与独立端口，不触碰 8000。
生产只读核对：在同一 SQLite 读事务 / as_of 下比较三类原始来源集合与 due_service IDs，无意外丢项。
对比不要求今日计划长度等于原始到期数；逐项必须可归入 task、deferred 或有依据的合并引用。
性能基准：隔离库 1000 条混合候选测 20 次，记录查询数和中位耗时；对原 plan 中位数回归超过 20% 则分析后再放行。
读路径不得出现逐候选查完成事件的 N+1；完成事件、kp、source 批量取，测试记录查询数随候选增长的变化。

## 7. 风险与处理建议

| 风险 | 当前证据 / 影响 | 处理建议与放行条件 |
| --- | --- | --- |
| “4 条无知识点映射” | 当前已 4/4 映射；未来导入仍可能复现 | 保留原始 due，plan deferred；独立数据修复审批，补映射后下一次读恢复；禁止读接口自动猜点 |
| retention JSON 多态 | 43 条课堂 check 与 2 条排期共用 kind，且排期无显式 kp | 先区分事件形状、再解析 due_at；新排期写 detail.schema_version / purpose；不迁移课堂记录；歧义映射阻止执行 |
| SRS 与 plan 双配额 | SRS 题数和计划分钟单位不同，旧列表还能 ignore_quota | SRS 只算一次首题额度、全任务算分钟；旧手动练习允许兼容绕 quota，但不宣称是已排计划，不补发预算 |
| 真实数据缺复做覆盖 | 当前 mistake_states=0 | 必须隔离库构造 corrected / cycle / 21+ 数据，不能拿生产空列表当验收通过 |
| GET / complete 无事实联动 | 当前 complete 仅校验签名 / 分钟，前端尚未接 | 增加 action_refs 服务端验证与执行幂等；回调成功 / 失败 / 延期明确区分；不能仅信 task_token 就称已做题 |
| SRS 日内重试被完成 ID 吞掉 | 旧任务键未区分当天两次复习 | 引入 slot、v1 兼容映射，保留两次上限；跨模式 / 新旧键联合去重 |
| 同题合并虚假通过 | 现有 _merge_due 拼引用不等于已有共同核验闭环 | 复用原 redo-verification，保留两类事实和失败结果；retention 暂不跨协议合并 |
| 来源与答案边界 | 旧 ReviewOut 包含 correct_answer / explanation；通用查询易扩大暴露 | 新 plan / due 不带答案，执行详情用显式揭示并沿用服务端标记；不因聚合查询复制旧答案字段 |
| 旧页面 / 新预算并存 | 旧“已回顾”与 DailyTaskCompletion 不同口径 | 不双写、不重置；先前端切换，再废弃旧标记入口；兼容视图注明统计范围 |
| 文件行数治理 | daily_plan=742、mistake_states=848、router_learning=730 | 新归一化 / 策略 / 兼容分文件，复用已有服务，不抬豁免上限；替换旧函数使存量文件不增长 |
| 回滚后的快照兼容 | 新 kind、slot / cycle 对旧 UI 未知 | 先部署兼容读再切流；回滚不删完成行 / 学习事件；无法识别新 kind 时不可执行而非转 practice |

## 8. 文件清单、排程与工时

以下为未来实施清单，本次只新增此文档并在 STATUS 留设计交付记录。
新文件均控制在 600 行内；括号是域，不代表本次已新增。

| 层 | 文件 / 模块 | 预期修改 |
| --- | --- | --- |
| 后端新增 | `services/due_service.py`（shared） | 三类归一化、稳定 ID、时间与归属、诊断聚合 |
| 后端新增 | `services/plan_policy.py`、`services/plan_completion.py`（教） | 额度 / 模式 / 合并策略、slot 与新旧键兼容、动作引用验证；从 daily_plan 抽出相应职责 |
| 后端新增 | `services/entry_compat.py`（shared） | 旧 TodayOut / CramOut 投影；不倒依赖 router |
| 后端修改 | `services/daily_plan.py`、`services/review_queue.py`、`services/retention.py`、`services/cram.py` | 换数据源、共享配额选择、JSON 安全读、冲刺策略转交；保留旧分支供开关回滚 |
| 后端修改 | `router_learning.py`、`router_today.py`、`router_review.py`、`router_retention.py`、`router_cram.py`；必要时新增教域 `router_learning_plan.py` | 查询参数 / content 详情 / 响应接线、兼容标记、动作回执；共享写入执行规则不散落到列表 router |
| 后端修改 | `schemas/review.py`、`schemas/__init__.py`、`config.py`；必要时 `router_words.py` | 新字段 / kind / action_refs / receipt / 开关；保持 facade 导入兼容；生词补可验证回执 |
| 后端条件修改 | `services/mistake_states.py`、`services/wordbook.py`、`services/idempotency.py` | 仅复用 / 提供稳定读或幂等回执；不改状态准入和 SRS 算法，不扩大大文件 |
| 后端测试 | `tests/test_due_service.py`、`test_r7_plan.py`、`test_r7_compat.py`；既有 review / retention / today / b2 测试 | 上述矩阵与旧响应合同、零写入、幂等和预算竞争 |
| 前端新增 | `hooks/useDailyPlan.tsx`、`components/PlanTaskRunner.tsx`（shared） | 共享计划 provider / 失效、精确执行、完成同步 |
| 前端修改 | `pages/PracticePage.tsx`、`ReviewPage.tsx`、`TodayPage.tsx`、`CramPage.tsx` | 单一队列、可复用执行器、旧页面收缩 |
| 前端修改 | `components/DailyPlanPanel.tsx`、`TodayTasksCard.tsx`、`utils/dailyPlan.ts` | 共享状态、完整 kind、真实任务计数、deep link、剩余分钟 |
| 前端修改 | `api/client/learning.ts`、`review.ts`、`knowledge.ts`、`api/types/plan.ts`、`report.ts` | plan complete / 参数 / action receipt / 类型；保持现有 barrel 导出 |
| 前端条件修改 | `App.tsx`、`Sidebar.tsx`、`components/WordPractice.tsx`、`MistakeStateBoard.tsx`、`pages/LibraryPage.tsx` | 深链和菜单定位，执行回执回传；共享文件单执行者串行接线 |
| 文档 / 验收 | `docs/ARCHITECTURE.md`、`docs/STATUS.md`、当版开发日志、`tests/frontend_r7.cjs` | 域登记 / 留档 / 隔离浏览器链路；不新增虚构上线或测试记录 |

models 无计划性改动；如实施触及 ORM / 公共 barrel，必须重新评审兼容性，提交仍需届时另获授权。
schemas / types / client 及共享页面同一时刻只给一个执行者；后端策略与前端准备可按文件边界并行，重任务串行。

| 工作包 | 人日 | 交付 |
| --- | ---: | --- |
| M1：到期归一化、JSON / 映射诊断、单测 | 1.5–2.0 | 统一七字段与源集合对比 |
| M2：计划策略、模式、slot / cycle、幂等完成 / 回执、生词保留 | 3.0–4.0 | 一个编排器及可靠完成闭环 |
| M3：共享计划 / 执行器 / 四页收敛 / 深链 | 2.0–3.0 | 主界面只用 plan，手机路径可用 |
| M4：兼容薄封装、deprecated、合同回归 | 1.0–1.5 | 老客户端可用且退出路径清楚 |
| 独立复核、独占全量门禁、截图 / 真机、回滚演练、留档 | 1.5–2.0 | 可复核验收证据 |
| 合计 | **9.0–12.5** | 单人等效；含实施测试，不含等待两个发布周期 |

前提：复用现有幂等设施 / 临时库测试，不建新调度存储；数据人工补映射、DDL 迁移、状态机重构另估。
执行顺序 M1→M2→M3→M4；Codex 负责设计边界与独立复核，明确实现任务可按 AGENTS 分给执行者。
放行前须有完整门禁结果、逐项验收证据、旧接口差异说明和回滚记录；此设计不构成发布授权。
