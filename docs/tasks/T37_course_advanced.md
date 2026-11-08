# T37 —— 课程生成进阶（下一阶段）

状态：待施工。本单承接 ROADMAP S2 C1–C6 与 T32，不代表功能已经实现。
本次仅编写本施工单；不改代码、不操作真实数据、不执行 git commit。

## 一、基线与范围

- 依据：`docs/ROADMAP.md` S2、`docs/tasks/T32_course_generation.md`、`docs/DEVNOTES.md` 课程章节及当前 `backend/app/services/courses.py`。
- 当前可多选资料，但统一检索最多 24 段，两阶段生成 4–8 课；练习请求目标为 4 题，入口校验 3–5 题。
- 已有 `request_id` 用户级幂等、`stable_version` 乐观锁、短写事务、来源变更复核、当前 quiz 最近服务端成绩及四种课时状态。
- 日志含历史约定：当前代码无成绩时要求显式 `self_completed` 或 `mastered`；不以旧日志的“可直接自主完成”作为实现依据。
- 本阶段交付：多文档整课、确定性动态调整、先修提示、三类模板、大纲 Markdown 下载与打印。
- 保留原 MVP 请求行为；不引入账号体系、跨课程依赖、自动跳过未学课时、整课讲义 PDF 导出。
- 后续实施预计涉及 models/db/schemas/router_courses/services、课程前端及 tests；本次不执行。

## 二、多文档整门课与来源

1. 新生成模式 `generation_mode=advanced`：选择 2–20 份同用户 ready 文档，指定 8–16 个基础课时（含端点）。
2. 文档 ID 去重后校验数量；逐文档、逐章节取摘要，按共同知识点合并跨章节资料，保留不同表述及冲突提示。
3. 先生成全课章节、目标、先修 DAG 和来源分配，再按课时检索并分批生成讲义；禁止直接把全文拼接进一次请求。
4. 每份选中文档须进入至少一个课时来源；资料与目标无关或不足以支撑课时数时返回 422，提示调整资料/目标，禁止编造或静默丢文档。
5. 每课至少一个有效原文来源。合并课须列全实际使用文档；来源编号由服务端生成，模型仅返回候选 chunk ID。
6. 课时下展示“文档标题 / 章节 / 原文位置”；编号在课时内按首次引用排序，正文引用与来源表一一对应。
7. 生成前冻结来源快照；发布前复核全部摘要及引用所用原文、ready 状态和用户归属，变化则 409，整课不落库。
8. 原文删除/重建后历史课程仍可读、可导出，来源标记不可用；不将课时讲义冒充原文，不把摘要写回原文 Chunk。

## 三、模板与节奏（版本 v1）

模板是参数预设，保存生成时快照；不声称符合官方考试大纲，不补造资料没有覆盖的考点。

| template_id | 场景与基础课时默认值 | 节奏 | 每课练习与难度 |
|---|---|---|---|
| `final_cram` | 期末突击，8 课 | 7 天、每日 2 课，末日集中复习；概念串联→典型题→综合回顾 | 5 题，medium，练习占时 50% |
| `cet` | 四六级，12 课；必填 `exam_variant=cet4/cet6` | 28 天、每周 3 课；词汇/阅读/语法/写作交替，末段综合训练 | 4 题，cet4=medium/cet6=hard，练习占时 40% |
| `postgrad_special` | 考研专项，16 课；必填 `specialty`（1–100 字） | 28 天、每周 4 课；基础→专题→综合题，逐课增加综合应用 | 5 题，hard，练习占时 60% |

- 模板课时数可用 `lesson_count` 覆盖为 8–16；不自动改变学习者目标。
- 可覆盖 `schedule_days`（1–90）、`lessons_per_day`（1–4）、`exercise_count`（3–5）；未填采用模板值。
- 时间分配：基础总分钟数=`duration_hours*60`，每课按模板阶段权重分配，整数余数按课序补齐，每课至少 15 分钟；练习时间包含在课时内。
- 周频率仅为默认排期；覆盖课时数/天数后按日期均匀排布，同日不超 lessons_per_day，容纳不下返回 422。
- `duration_hours` 不含后续复习课；复习课另加 20 分钟并显示新增负担。deadline 超出时提示，不删除复习要求。
- 四六级听力仅使用已有可读转写文本；本阶段不新增音频、口语或作文评分引擎，题型沿用现有 quiz 能力。

## 四、动态调整规则 v1

- 默认开启 `auto_adjust=true`；在 advanced 课程 complete/master 成功后同事务评估，也可手动调用 adjust。
- 证据仅取本课当前 quiz、同用户最新一次已提交 QuizAttempt（submitted_at DESC、id DESC），以及该次逐题判分。
- 客户端 `score`、旧 quiz 成绩、其他课程错题不作证据。自评/master 无有效成绩时只更新完成状态，不推断掌握好坏。
- `wrong_ratio=错题数/有效判分题数`（部分得分题未满分计错）；零题或判分未就绪不调整，返回 `no_evidence`。
- 低表现：score<60 或 wrong_ratio>=0.5。插入一个关联本课错题知识点的复习课，排在最早可执行位置，先于依赖本课的未开始课。
- 中等表现：60<=score<85 且 wrong_ratio<0.5，保留现有顺序；不插课。
- 高表现：score>=85 且 wrong_ratio<0.5，将与本课共享知识点的第一个可执行未开始基础课提前到待学区首位。
- “第一个”按调整前 order_index、id 排序；无共享知识点、无可执行候选时保持顺序，不自动跳章或标记完成。
- 低表现优先于高表现；同一次证据仅执行一个分支。规则由服务端实现，LLM 只负责生成复习讲义，不能决定排序或完成状态。
- 每基础课最多插入 1 个复习课，全课最多 4 个；达到上限返回 `review_limit` 提示重做原课，不无限延长课程。
- 复习课默认 20 分钟、3 道 medium 题；来源继承并验证原课引用，知识点仅取该次错题映射，无映射时取原课目标并提示。
- 已有复习课不重复插入、不重置成绩；复习课自身低分标记 needs_review，禁止递归生成复习课。
- 原课低于 60 分仍为 needs_review；复习课完成不自动完成原课，须重做原课达标或显式 master。
- 低分原课已有待完成复习课时，下一课优先指向该复习课，完成后返回原课重测，避免始终推荐原课造成复习课不可达。
- 原课已 completed 时（如 70 分但错题率高）保持 completed；插入复习课仍计入后续必修总数。
- 复习内容生成在事务外完成；失败时原完成操作照常成功，返回 adjustment.status=failed 与重试提示，不发布半个复习课。
- 成功完成记录先入库；第二个短事务以完成后的版本发布调整，409 时保留完成结果并返回 adjustment.status=conflict，禁止覆盖新进度。
- 自动调整的“同事务评估”仅指确定证据/规则及记录事件；模型调用及调整发布不占用完成事务。

## 五、先修关系与进度一致性

- `prerequisite_lesson_ids` 指向同课程课时 ID；禁止自环、重复、跨课程、跨用户引用及任何环，服务端拓扑校验。
- 生成时先使用临时 lesson key 校验 DAG，写入时映射真实 ID。自动排序必须是合法拓扑序。
- 先修满足定义：所有先修课 status=completed；自主完成/master 也算，needs_review 不算。无先修即可开始。
- 未满足时详情显示 blocked_by 列表及“建议先完成……”提示；start 返回 409，不提供隐式绕过。
- 允许阅读锁定课讲义；exercise/complete/master 同样检查先修，避免绕过 start。历史已完成课仍可回看。
- 复习课继承原课的先修，不依赖低分原课自身；原课不反向依赖复习课，避免形成环。
- 已开始/已完成/needs_review 课时冻结相对位置、正文、quiz_id 和状态；只对 not_started 区域重排和插入。
- 若冻结位置与新先修关系冲突则拒绝编辑/调整并提示 409，不移动历史课或撤销完成记录。
- next_lesson 先按复习转向规则，再按 in_progress→needs_review→not_started 的顺序筛选先修满足项，各组按课序。
- 无可执行课但仍未结课时返回 next_lesson=null 及 blocked_lessons，不能伪报结课。
- ID 永久稳定，路由和成绩关联均按 ID；order_index 仅展示，发布后整理为 1..N 且唯一，不按序号迁移成绩。
- total/total_lessons 含已插入复习课；completed 仍仅统计 completed，percent=round(completed/total*100,1)。
- 例：原 4/8=50%，插入一课后为 4/9=44.4%，明确提示“新增复习课，完成数未减少”；全部必修完成才结课。
- 每次成功变更递增 stable_version；状态、顺序、总数、事件结果在同一短事务发布，响应 progress 必须来自同一快照。

## 六、数据结构增补（实施时幂等迁移）

所有新表含 user_id、created_at；ID 为字符串，时间为 UTC ISO 8601；保留现有字段和状态枚举。

| 实体 | 新增字段 / 约束 |
|---|---|
| courses | generation_mode:`mvp/advanced` 默认 mvp；base_lesson_count:int；template_id:str/null；template_version:int/null；template_snapshot:JSON/null；auto_adjust:bool 默认 false |
| courses | schedule_days:int/null；lessons_per_day:int/null；duration_hours:int/null；source_snapshot_hash:str/null；旧课 base_lesson_count=原课时数 |
| course_lessons | kind:`standard/review` 默认 standard；review_of_lesson_id:str/null（同课程）；prerequisite_lesson_ids:JSON[str] 默认 [] |
| course_lessons | chapter_title:str/null；knowledge_point_ids:JSON[str] 默认 []；sources:JSON[SourceRef] 默认 []；exercise_count:int 默认 4；difficulty:`medium/hard` 默认 medium |
| course_adjustments | id、course_id、trigger_lesson_id、trigger_attempt_id:null可用、request_id、rule_version=1、base_version、applied_version:null可用 |
| course_adjustments | status:`pending/applied/noop/failed/conflict`；reason:`low_performance/high_performance/steady/no_evidence/review_limit/no_candidate`；error_code:str/null |
| course_adjustments | score:float/null、wrong_question_ids:JSON[str]、before_order/after_order:JSON[str]、inserted_lesson_ids:JSON[str]；只保存服务端证据快照 |

- SourceRef：`{document_id:str, chunk_id:str, document_title:str, heading:str|null, locator:str|null, content_hash:str, excerpt:str}`。
- excerpt 为原文校验通过的短摘录（最多 300 字），正文引用不得仅依赖摘录；读取派生 `available:bool`，不持久化过期可用状态。
- 模板快照包含本单模板默认值、覆盖后的节奏/题量/难度及版本；后续模板升级不修改历史课程。
- 调整事件唯一 `(user_id,course_id,request_id)`；有证据时另唯一 `(course_id,trigger_lesson_id,trigger_attempt_id,rule_version)`。
- 复习课唯一 `(course_id,review_of_lesson_id)`（仅 review），order_index 更新避免中间态唯一冲突；事务外不可见临时序号。
- 课程删除级联清理新增事件/课时；继续保留原 quiz、作答、文档、知识点。旧课 sources=[] 显示“历史课程未记录课时来源”。

## 七、接口契约（增量）

统一路径前缀 `/api`；下列 id 均须校验当前用户归属。`?` 表示可省略；新增响应字段向后兼容。

| 方法 / 路径 | 请求字段 | 成功响应 |
|---|---|---|
| GET `/courses/templates` | 无 | `{items:[{id,version,name,default_lesson_count,schedule_days,lessons_per_day,weekly_lessons,exercise_count,difficulty,practice_ratio,required_fields}]}`；无需周频率时 weekly_lessons=null |
| POST `/courses/generate` | 保留 document_ids/subject_id?/goal?/duration_hours?/request_id?；新增 generation_mode?=`mvp`、lesson_count?、template_id?、exam_variant?、specialty?、schedule_days?、lessons_per_day?、exercise_count?、auto_adjust? | 原 CourseDetail，追加本单课程/课时字段；advanced 的 auto_adjust 默认 true |
| GET `/courses/{id}` | 无 | 原详情 + template_snapshot、generation_mode、auto_adjust、base_lesson_count；lessons 含 kind/review_of_lesson_id/prerequisite_lesson_ids/chapter_title/knowledge_point_ids/sources/exercise_count/difficulty/blocked_by |
| PATCH `/courses/{id}` | 原编辑字段；新增 auto_adjust?:bool、expected_version?:int | CourseOut + progress；切开关不追溯执行旧成绩 |
| PATCH `/courses/{id}/lessons/{lesson_id}` | 原编辑字段；新增 prerequisite_lesson_ids?:str[]、expected_version?:int | CourseLessonOut + blocked_by、progress；先修修改仅限 not_started |
| POST `/courses/{id}/lessons/{lesson_id}/start` | 保留 expected_version? | 原 `{lesson,progress}`；先修未满足返回 409 |
| POST `/courses/{id}/lessons/{lesson_id}/complete` | 保留 score?/self_completed?/expected_version?；新增 adjustment_request_id?:str | `{lesson,progress,adjustment:AdjustmentResult|null}`；不信任客户端 score |
| POST `/courses/{id}/lessons/{lesson_id}/master` | 保留现有掌握入口参数；新增 adjustment_request_id?:str | 同 complete；有服务端成绩按规则评估，无成绩不推断掌握度 |
| POST `/courses/{id}/adjust` | `{request_id:str,expected_version:int,trigger_lesson_id:str}` | `{adjustment:AdjustmentResult,progress}`；仅 advanced，读取该课最近有效完成证据 |
| GET `/courses/{id}/progress` | 无 | 原字段 + `{base_total:int,review_total:int,blocked_lessons:[{id,blocked_by:str[]}]}`；next_lesson 追加 kind/blocked_by |
| GET `/courses/{id}/outline/export` | `format=md`（仅支持 md）；expected_version?:int | UTF-8 `text/markdown` 附件，文件名 `course-{id}-outline.md`；响应头 X-Course-Version |

- advanced 必须提供 template_id（本单三选一）；lesson_count 未填用模板默认；duration_hours 沿用原校验且总分钟必须满足每课≥15。
- mvp 省略新增参数保持 4–8 课；传入 advanced 专属参数却未选择 advanced 返回 422，避免静默忽略。
- request_id/adjustment_request_id 长度 1–200；生成幂等沿用原行为：同用户同键返回已有课程，即使载荷不同。客户端重新生成必须换键。
- 自动调整未传键时服务端以 lesson ID + attempt ID（无成绩时完成事件 ID）生成键；完成事件与证据快照随完成事务保存。
- adjust 仅消费已保存的完成事件，不接受客户端 attempt ID/错题数组；失败可同键重试，applied/noop 重放不重复变更且返回最新 progress。
- 调整重试始终消费原冻结证据；新成绩用新键；证据唯一约束跨键防止重复插课。显式 adjust 不受 auto_adjust 开关限制。
- AdjustmentResult：`{id,status,reason,error_code,trigger_lesson_id,trigger_attempt_id,base_version,applied_version,inserted_lesson_ids,before_order,after_order,message}`。
- advanced 新增结构修改及显式 adjust 必填 expected_version≥1；旧接口保留可选兼容；自动调整内部使用完成后的版本做 CAS。
- blocked_by 为未完成先修 ID 数组；来源 available 与 blocked_by 为读取时派生，不接受客户端写入。
- 422：数量/模板参数/非法 DAG/资料不足；404：不存在或越权；409：版本/来源变化、先修未满足、调整进行中；502：模型或结构失败；504：总时限耗尽。
- 新接口错误 `{detail:{code:str,message:str,blocked_by?:str[],current_version?:int}}`；旧接口保留原字符串 detail，先修冲突使用新结构，客户端兼容两种。
- 同键 pending 返回 409 `ADJUSTMENT_PENDING`，禁止重复模型调用；失败/冲突重试须提供当前版本并重新认领事件。

## 八、大纲导出与界面验收

- Markdown/打印包含：标题、目标、模板/节奏、版本、当前进度、章节/课序/课时 ID、目标、预计时长、题量/难度、先修、复习关联及逐课来源。
- 输出标记来源不可用和未满足先修；不含题目答案、个人逐题作答或完整原文，Markdown 正确转义标题和定位文本。
- 课程详情新增“下载 Markdown”“打印大纲”；打印使用同一版本的大纲快照和浏览器打印，可另存 PDF，不新增服务端 PDF 依赖。
- 打印视图隐藏导航/操作按钮，A4 下表头重复、课时块合理分页，长标题/中文/公式及不可用来源提示不裁切。
- 展示自动调整开关、调整原因、变更前后顺序及新增分钟；409 刷新详情；先修提示能定位到未完成课时。

## 九、上下文预算、可靠性与实施顺序

- 初始预算配置：单次输入≤16000 tokens、输出预留≤4000 tokens、每批最多 2 课；实际还须满足模型窗口减安全余量 1024 tokens。
- 每文档分章节摘要最多 1200 tokens，全课规划摘要≤12000 tokens；逐课检索最多 8 段，优先已分配章节，超长单段先切分。
- 全课最多 40 次模型调用（含一次/批格式重试），总 deadline 600 秒；按剩余预算启动下一批，不能最后几课被截断却报告成功。
- 预算无法覆盖全部文档时返回 422 `CONTEXT_BUDGET_EXCEEDED`，提示拆课/减少资料；模型超时 504，均无半成品课程。
- 摘要压缩可能丢失章节关联：记录逐文档覆盖清单，逐课回源校验；冲突资料并列说明，不自动选一个结论。
- 调整模型调用前释放事务；发布时复核版本、来源和冻结课时；并发完成/插课只允许一个版本获胜，另一方冲突重试。
- 进度下降来自分母增加，须展示前后值；已有成绩/quiz 关联按 ID 保留，禁止通过重排覆盖历史状态。
- 实施顺序：迁移与契约→模板/来源分配与预算→DAG/先修→调整事件与并发→导出/打印→集成验收。

## 十、测试与完成标准（后续实施时执行）

1. FakeLLM：2/20 文档与 8/16 课端点、去重、跨章节同主题合并、逐文档覆盖、每课来源合法；1/21 文档及 7/17 课拒绝。
2. 来源：伪造 chunk/摘录、跨用户、生成期间重建/删除、来源失效展示；失败无课程残留，历史导出可读。
3. 规则边界：59.9/60/84.9/85 分、错题率 0.49/0.5；高分但半数错题先走低表现，零题/自评/旧卷不推断。
4. 重排：共享知识点、无候选、冻结课时、拓扑序；复习课可达、原课重测恢复、原课完成数不被撤销、复习课不递归。
5. 幂等/并发：同证据不同键只调整一次；失败同键重试、pending 认领、双连接完成/插课/删课冲突；无孤立课时或覆盖成绩。
6. 先修：自环/环/跨课程/越权拒绝，needs_review 阻挡；start/exercise/complete/master 不可绕过；已完成历史可回看。
7. 进度：插课前后 4/8→4/9、重复 complete、不移动成绩、next_lesson/blocked_lessons、所有响应 stable_version 快照一致。
8. 模板：三种预设与必填项、覆盖边界、容量不足、题量 3–5、难度/时间分配；旧 MVP 请求及旧库重复启动迁移保持兼容。
9. 预算：长文涵盖末章、多批失败/超时/调用上限、释放 DB 事务、晚到模型结果不得写库；失败不保留部分课程。
10. 导出：UTF-8/Markdown 转义/版本快照/越权；浏览器 A4 打印长标题、中文、公式、16+4 课无截断，下载内容与打印一致。
11. 自动化执行现有课程及新增 advanced 定向测试，再跑全量 pytest；前端构建/类型检查及课程生成到重排、导出浏览器闭环通过。
12. 真实资料人工验收：至少 3 份跨章节资料生成 12 课，逐课核对来源；低分插复习、高分重排、先修提示及打印均可复现，记录调用数/耗时/预算。

完成条件：以上自动化与人工验收留有结果；真实模型未验收项必须明确标注，不以 FakeLLM 通过替代教学质量验收。
