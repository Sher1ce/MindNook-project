# Q9：首页 AI = 全局学习助手（后端落地）

2026-11-15；shared 域；依据 ai-intelligence-ruling §3–8、决策 §25/27。
当前批次只实现后端，未接前端、未部署，产品验收归 PO。

## 1. 入口与上下文契约

`POST /api/ai/assistant/ask`：`{surface, anchors, question}`。
surface 为 home/course/document/notes/review；question 1–2000 字且不可全空白。
anchors 仅接受 subject_id/course_id/lesson_id/point_id/doc_id/note_id/review_item_id。
ID 为 1–64 字符，未知字段拒绝；不接收自报 user_id、学情正文或工具计划。
本地用户沿用配置 default_user_id；未增加身份认证体系。

| 入口 | 必要锚点 | facts 白名单 |
| --- | --- | --- |
| home | 无（不接受其他锚点） | today、review_due、progress、weak_points |
| course | course/lesson/point 至少一项 | course、lesson、point、mistakes、chunks |
| document | doc_id | document 元数据、quality 体检摘要 |
| notes | note_id（打开草稿即显式选择） | note.public_sections、mistakes、chapter_sources |
| review | review_item_id | current 题面、submission.student_answer、mistakes、mastery |

所有显式与派生引用先校验所有权；不存在和越权均 404。
校验讲次→课程、点→讲次/课程、资料→课程/点、笔记→范围、复习→题/点/学科。
入口与锚点不匹配返回 422；所属关系冲突返回 404。
不复用旧 quickAsk 历史，不改变旧接口或其既有行为。

白名单不读取 Question.answer/explanation/kp_analysis、检查点 expect、rubric、
教学块 questions/_teaching、原始证据 detail、错题 origin_snapshot/fix、审校备注或文件路径。
笔记仅取 summary/points/why_it_matters/how_to_use/pitfalls，逐项类型校验；
example.answer/self_check.a 不进入上下文。错因只投影 SafeErrorEnum，最多 Top3。
复习的 student_answer 只来自已提交 ReviewHistory，不接客户端答案、不读取整份判分 JSON。

首页复用 daily_plan.build_daily_plan 的现有只读 GET 投影（已核对不会生成或落库），
仅取最多 5 项的 id/kind/title/reason/estimated_minutes/state 及分钟摘要，不传 token/题目。
该服务仍依赖当前本地用户配置，非当前用户的内部调用省略 today，不跨用户借用档案。
进度复用 Q10 六档聚合最多 5 学科；真薄弱有证据、已接触且错误数>0，全局最多5、每科最多3。
到期总量复用 due_service 权威全量口径，明细最多5，不使用每日配额截断数。
课程只从显式范围交集读取公开活跃片段，最多5、每片≤800字、附 locator/版本；空资料不退全库。
资料入口本批仅注入体检摘要，未开放该入口的片段检索。

## 2. 体积、优先级与来源

build_context(db,user_id,surface,anchors) 返回 `{surface,facts,context_meta}`。
context_meta 包含 bytes/truncated/sources/used_tools/tool_calls/budget_exceeded/unavailable。
bytes 是整个上下文 JSON（ensure_ascii=False，UTF-8）的精确序列化字节数，≤8192。
高优先事实先入队：当前对象/题面/笔记、作答与错因、最后资料片段；
首页为今日摘要、到期事实、进度、弱点。超限丢弃当前单位及更低优先尾部，不截断 JSON。
每个事实单位与 SourceRef 同时保留或移除，sources 按 source 去重。
SourceRef：source/kind/id/version/locator；聚合任务事实使用服务端合成 task 引用。
知识点掌握事实使用 task:mastery/weak_point 聚合快照引用，不伪造单条 evidence ID。
片段和笔记来源仅来自当前公开数据；标题/正文含答案类标记的片段被剔除。
动态上下文只放 user 消息，system 规则固定；无原始正文写入日志。

## 3. ask 流程与降级

1. 白名单/归属/作答守卫 → build_context 固定配方。
2. 固定使用 get_mastery/get_review_due 等已注册只读 handler，不开放模型自主工具循环。
3. 工具调用前共享 ToolBudget 计数，包含失败和发布前复核；每请求≤8、单回合≤5。
4. 使用 chat_once（供应商 max_retries=0），每次调用前服务端计数；最多2次，含格式修复。
5. 总生成期限40秒、单次≤25秒；超时/配置/读取/预算/格式/引用失败返回安全降级。
6. Pydantic 校验结构，引用 source+locator 必须精确来自本次 sources，动作必须来自服务端完整白名单。
7. 发布前回滚读取事务并重读来源，校验版本、可见性、作答锁；失效则不发布生成正文。

响应：`{answer_md,citations:[{source,locator}],suggested_actions:[{kind,label,target}],used_tools,degraded}`。
answer_md 按当前任务契约返回简短结论/依据/下一步；使用结构化外层，非 Q11 笔记完整结构。
无引用降级时 citations=[]，返回固定缺口说明；不保留无依据的模型断言。
动作最多两项，可 practice/reteach/generate_note/open_review/open_document/open_note/open_course；
target 只能是当前上下文生成的实体引用，无任意 URL、代码或执行授权。

未结束 TeachingSession 或未提交 Quiz 存在时，所有入口（包括 home）返回409。
本批未新增 attempt 级 assistance 写入；因此先保守全用户锁定，避免帮助后仍被当成独立作答。
此策略会阻止与活动题不相关的问答，是明确的接入限制，后续需独立设计细粒度守卫。
不写 KnowledgeEvidence、不更改六档、不推进教学状态机、不创建练习或笔记。

## 4. hints 与设置

`GET /api/ai/assistant/hints`：仅首页打开时评估，无定时器/后台推送/LLM。

| kind | 本批确定性条件 |
| --- | --- |
| repeated_wrong | 同点近24h最近两条有效去重证据均错，排除空判分与 self/correction/explain |
| asset_issue | 资料 status=failed，或 ready 且 clean_stats.unknown_glyphs>20 |
| review_backlog | due_service 全量到期条数≥10 |

错误证据只读；累计 wrong_count 不触发；未知 OCR 统计不猜测；processing 不视为异常。
有未结束作答时 hints=[]。多信号优先错误、资料、积压，使用 last_kind 避免连续重复同类。
每次响应最多一条；无信号/关闭/已达限额时不领取额度。
限额以固定北京时间学习日计，跨标签/重启共享；签发即消耗，不因网络丢包退还。
ai_hint_ledger(user_id,date,count,last_kind) 复合主键唯一，count CHECK 0..3。
INSERT ON CONFLICT DO NOTHING + UPDATE WHERE count<3 RETURNING 原子领取，同事务复查设置。
建表和 user_settings.ai_proactive_hints 默认 true 列由 init_db 幂等迁移，保留旧计数。
设置读写：GET/PUT `/api/ai/assistant/settings`，`{ai_proactive_hints:bool}`；不改变复习配额。
偏好/频控数据库读取失败时不发提醒；响应 `{hints:[...],ledger:{used,limit:3}}`。
本批按本次任务简化 ledger 合同，不含裁决完整版 delivery 去重、2h冷却、稍后24h及分类开关。
重复 GET 在有持续信号时可再次领取，仍受全日3次硬上限；前端不得轮询。

## 5. 前端接入与度量

同一助手面板随页面提交 surface/anchors，勿传客户端拼接学情或跨页旧模型历史。
渲染 citations 为来源依据，聚合 task/evidence 展示学习事实，chunk 引用定位公开片段。
只在用户打开首页时取 hints；多标签展示去重由前端协调，服务端始终保证计数上限。
动作卡先导航/预览：练习、重讲、生成笔记等必须再明确确认并走原有业务接口；本接口不执行。
设置页显式保存总开关；拿到在途提醒时如已关闭，丢弃展示。
409 显示作答锁定；degraded 显示缺口说明与下一步，不渲染被拒模型输出。
结构化日志 assistant_ask：surface/question_len/tool_calls/llm_calls/cited/action_clicked=null。
只记录长度与计数；action_clicked 当前未知，后续前端点击遥测另接，不伪报点击成功。
Q11 笔记生成/确认/复习关联继续走 notes_agent；Q9 只读其公开内容并返回建议。

## 6. 验证与交接

专项测试位于 tests/test_assistant_context.py、test_assistant_ask.py、test_assistant_hints.py。
真实供应商/生产数据库/8000 服务均未修改或调用；验收证据见 docs/audit/q9-assistant-*。
完整门禁需要 Lead 组织独占冻结窗口；本批交付专项回归、架构检查与 fast 门禁结果。
