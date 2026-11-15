# Q11：学习档案中的个性化章节笔记

日期：2026-11-15。归属知域；本批只实现后端，不代表上线或 PO 验收。

## 模型与兼容

- 新建 `ai_notes`，不复用 `KnowledgeNote`（它是知识点归纳批次）。
- 字段：id/user_id/subject_id/course_id?/lesson_id?/chapter_key/title/
  content_json/status(draft、confirmed)/degraded/citations_json/created_at/updated_at/version。
- 增加 scope_json 保存服务端解析的知识点、资料 ID；生成 token/到期时间/llm_calls 用于并发与预算。
- 部分唯一索引 `(user_id, chapter_key) WHERE status='draft'`；不同用户完全隔离。
- `Base.metadata.create_all` 幂等建新表；既有笔记、知识点及归纳批次不迁移、不覆盖。
- `ReviewItem.note_id` 为可空外键，删除笔记 SET NULL；init_db 幂等补列。
- `/notes/archive` 保留历史档案，空文本与内部事件不展示，不删除历史数据。

## 范围与公开输入

- 请求只接受 lesson_id 或 point_ids，二选一；未知字段拒绝，ID/数量/文本长度有界。
- 讲次校验 user → course → subject → lesson_points；单次最多 50 点且须同科。
- 点集合去重排序后 SHA256 作为 chapter_key；讲次使用 `lesson:<id>`。
- 资料来自知识点资料关系；讲次再与课程 source_document_ids 取交集。
- 讲次没有映射点时仅使用该课程显式资料，不回退全库。
- 标题取讲次、共同章节名、知识点名，空标题回退课程/学科；拒绝仍空。
- 只读本人、同科、ready、活跃 chunk；排除归档/测验/错题/笔记来源及答案/检查点相关片段。
- 最多 8 片段，每片 800 字；引用使用真实 `chunk:<id>` + 精确 locator。
- 学情只读六档、校准状态、真实 wrong_count 与已记录错因的安全枚举；不读判分答案。
- 提问只取资料集合完全落在本范围的 user 消息，投影为知识点话题，最多 3 条；不注入原文。
- 不读 LectureBlock.questions、教学 rubric、Question.answer 或错题原始快照。

## 结构、防剧透与降级

- 存储严格遵循 DESIGN-SYSTEM §5：summary、points、why_it_matters、how_to_use、
  pitfalls、example{question,answer}、citations、self_check[{q,a}]。
- points 3–5 条、自测恰好 3 条；所有文本非空、有上限，嵌套未知字段拒绝。
- citation 必须精确匹配本次服务端公开片段白名单；坏 ID/定位/跨用户/退休片段均不接受。
- 缺字段、格式错误、坏引用最多重生成一次，仍失败落为明确“待补”的骨架，degraded=true。
- 无公开资料返回 422，不调用模型、不创建笔记；骨架只是引用真实资料的人工整理提纲。
- 使用无隐藏重试的 chat_once：供应商前持久计数，单次生成最多 2 请求。
- 总预算 40 秒、每请求最多 25 秒并受剩余时间限制；供应商失败/超时直接骨架。
- 同范围先持久化非空骨架抢占；生成中重复调用 409 + Retry-After，不另收费。
- 60 秒租约过期后首次读取/重试发布骨架，不再次调用模型；token 防止迟到结果覆盖。
- 资料在生成期间撤回则删除本次占位并返回 409；不得发布已无有效公开来源的文本。
- 处于 running/paused/interrupted 教学会话的整科范围，以及资料/知识点关联的未提交题组，
  拒绝生成、列表正文、详情、编辑、确认及复习关联；防止换路由读取资料绕过作答。
- 默认所有响应服务端剥离 example.answer、自测 a，遵循智能化裁决 §3.5。
- 本批不开放答案揭示；不得由前端折叠隐藏代替服务端剥离。原创例题/自检不复现既有练习。

## 接口与状态

| 方法 | 路径 | 行为 |
| --- | --- | --- |
| POST | /api/notes/generate | `{lesson_id}` 或 `{point_ids}`；已有 draft 复用 |
| GET | /api/notes | subject_id/course_id/lesson_id/status 组合筛选；limit/offset 分页 |
| GET | /api/notes/{id} | 当前用户安全正文 |
| PATCH | /api/notes/{id} | `{version,title?,content_json}`；只编辑公开字段，冲突 409 |
| POST | /api/notes/{id}/confirm | draft→confirmed，重复确认幂等；不再允许修改 |
| DELETE | /api/notes/{id} | 删除本人笔记，复习关联置空 |
| POST | /api/notes/{id}/review/{item_id} | 显式关联现有复习项；仅定稿、同用户、知识点相交 |
| GET | /api/notes/review/{item_id} | 按复习项读取已关联定稿材料；默认无答案 |

- 编辑用完整 PublicContent（不含答案）；服务端保留未改题干的答案，改题干时标待补。
- 空内容、空标题、未命名占位标题、坏引用编辑返回 422，不覆盖已有有效内容。
- 乐观锁条件更新 version + draft + 无生成 token；并发确认/编辑只有一个写入成功。
- 定稿后再生成会创建新 draft；原定稿不被覆盖，单章允许历史定稿版本。
- 列表不展示正在生成的占位；范围被锁时返回 409，不把正文交给浏览器。

## 证据隔离与复习

- 生成、编辑、确认、删除和关联复习均不写 KnowledgeEvidence、不回填、不晋档、不写学习计分事件。
- 笔记是学习材料；ReviewItem 的 note_id 只是材料指针，不改变 SRS 到期时间或队列配额。
- 调度沿既有 ReviewItem.note_id 引用定稿材料；旧复习接口字段集合保持冻结，材料走笔记专用读取接口。
- 不自动新建练习、复习项或全新笔记复习队列；用户显式操作才建立关联。

## 前端接入建议与限制

- 学习档案使用新 `/notes` 列表；按学科→课程→讲次分组，保留旧 archive 兼容入口。
- “生成笔记”只提交范围 ID；409 生成中按 Retry-After 提示重试，复用返回 draft.id。
- 按 content_json 字段渲染；编辑提交完整公开结构和返回 version，409 时刷新合并。
- degraded 展示“骨架待补”；确认是学生显式动作，不能把生成完成视为学生认可。
- example/self_check 默认没有答案字段；禁止假定存储 schema 等于响应 schema。
- 定稿可选择现有同点复习项关联，复习页沿 `/notes/review/{item_id}` 打开安全正文。
- 本批不改 frontend，不实现导出、答案揭示、独立笔记 SRS 或后台主动生成。
- 片段选择有界且保守过滤，资料不足/锁定会拒绝；语义正确性仍需学生与 Lead 审核。
- 真实供应商与生产库未在开发测试中调用；最终独立审查及 PO 验收由 Lead 组织。

## 本批验证

- Q11 54 项；连同旧档案及复习 / R7 / 今日 / 到期回归，共 146 passed（2 workers）。
- 最终供应商隔离投影调整后 Q11 再跑 54 passed；架构 127/127、0 errors；fast 门禁 PASS。
- 日志见 `docs/audit/q11-pytest-final.log`、`q11-pytest-latest.log`、`q11-quality-fast-latest.log`。
- 按用户约束未跑全量门禁、未改 frontend、未提交、未重启 8000；实现交付待独立审查与 PO 验收。
