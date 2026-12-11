# API 契约 v1（前后端唯一事实来源）

Base URL: `http://127.0.0.1:8000/api`
单用户本地模式，无需鉴权。所有时间为 ISO8601 字符串，所有 ID 为 uuid4 字符串。
错误统一 `{"detail": "中文说明"}`；缺 Key 返回 503。

## 0. 健康检查

`GET /health`
```json
{"status":"ok","version":"0.1.0",
 "llm":{"configured":true,"model":"deepseek-chat"},
 "search":{"tavily_configured":false},
 "embeddings":{"mode":"hybrid","model":"BAAI/bge-small-zh-v1.5"}}
```

`GET /stats`
```json
{"documents":3,"chunks":420,"quizzes":2,"review_due":7,"cards":12}
```

## 1. 文档库

Document 对象：
```json
{"id":"doc_...","title":"材料力学 第3章","filename":"ch3.pdf","source_type":"pdf",
 "source_url":null,"tags":["材料力学"],"status":"ready","chunk_count":58,
 "char_count":21044,"error":null,"created_at":"2026-11-03T09:10:00"}
```
`source_type`: `pdf|docx|md|txt|html|url|text|arxiv`
`status`: `processing|ready|failed`

| 方法 | 路径 | 请求 | 返回 |
|---|---|---|---|
| GET | `/documents?q=&tag=` | - | `[Document]` |
| GET | `/documents/{id}` | - | `Document` + `"preview": "前 500 字"` |
| POST | `/documents/upload` | multipart: `file`, `tags`(逗号分隔,可选) | `Document`（同步解析完返回） |
| POST | `/documents/text` | `{"title":"...","text":"...","tags":[]}` | `Document` |
| POST | `/documents/ingest-url` | `{"url":"https://...","tags":[]}` | `Document`（trafilatura 抓正文） |
| POST | `/documents/ingest-arxiv` | `{"pdf_url":"https://arxiv.org/pdf/...","title":"可选"}` | `Document` |
| PATCH | `/documents/{id}` | `{"title":"可选","tags":["可选"]}` | `Document` |
| POST | `/documents/{id}/reindex` | - | `Document`（重建分块与索引） |
| DELETE | `/documents/{id}` | - | `{"ok":true}` |

## 2. 对话

ChatSession：`{"id","title","document_ids":[],"created_at","updated_at","message_count"}`
ChatMessage：
```json
{"id":"msg_...","session_id":"...","role":"assistant","content":"...",
 "citations":[{"index":1,"document_id":"doc_...","document_title":"材料力学 第3章",
               "locator":"p.12","quote":"原文片段 ≤200 字"}],
 "created_at":"..."}
```

| 方法 | 路径 | 请求 | 返回 |
|---|---|---|---|
| POST | `/chat/sessions` | `{"title":"可选","document_ids":[]}` | `ChatSession` |
| GET | `/chat/sessions` | - | `[ChatSession]` |
| GET | `/chat/sessions/{id}` | - | `ChatSession` |
| GET | `/chat/sessions/{id}/messages` | - | `[ChatMessage]` |
| POST | `/chat/sessions/{id}/messages` | `{"content":"...","document_ids":[]}`（空=全库） | `{"user_message":ChatMessage,"assistant_message":ChatMessage}` |
| PATCH | `/chat/sessions/{id}` | `{"title":"..."}` | `ChatSession` |
| DELETE | `/chat/sessions/{id}` | - | `{"ok":true}` |

回答规范：依据检索到的资料作答；正文用 `[1][2]` 标注引用，必须与 `citations[].index` 对应；资料不足时明确说"资料中未找到"，补充的通用知识需以 `[通用知识]` 开头。

## 3. 出题与自测

Question（下发时不含答案）：
```json
{"id":"q_...","ordinal":1,"type":"single_choice","stem":"...",
 "options":[{"key":"A","text":"..."}],"source_document_id":"doc_...","source_quote":"..."}
```
`type`: `single_choice|true_false|short_answer`

| 方法 | 路径 | 请求 | 返回 |
|---|---|---|---|
| POST | `/quizzes/generate` | `{"document_ids":[],"count":10,"types":["single_choice","short_answer"],"difficulty":"medium"}` | `{"id","title","created_at","questions":[Question]}`（无答案） |
| GET | `/quizzes` | - | `[{"id","title","created_at","question_count","last_score":null}]` |
| GET | `/quizzes/{id}` | - | 同 generate 返回 |
| POST | `/quizzes/{id}/submit` | `{"answers":[{"question_id":"q_...","answer":"A"}]}` | 见下 |
| DELETE | `/quizzes/{id}` | - | `{"ok":true}` |

submit 返回：
```json
{"quiz_id":"...","score":80,"correct_count":8,"total":10,
 "results":[{"question_id":"q_1","correct":true,"your_answer":"A",
             "correct_answer":"A","explanation":"...","source_quote":"..."}]}
```
副作用：错题写入复习队列（同一题重复错则 `wrong_count+1` 并重置间隔）。

## 4. 错题本 / 间隔重复

ReviewItem：
```json
{"id":"rev_...","question_id":"q_...","document_id":"doc_...","stem":"...",
 "type":"single_choice","options":[],"correct_answer":"A","explanation":"...",
 "wrong_count":1,"interval_days":1,"ease":2.5,"due_at":"2026-11-04T09:00:00",
 "status":"learning"}
```

| 方法 | 路径 | 请求 | 返回 |
|---|---|---|---|
| GET | `/review/items?due=true&limit=50` | - | `[ReviewItem]` |
| POST | `/review/items/{id}/attempt` | `{"answer":"A"}` | `{"correct":bool,"next_due_at":"...","interval_days":3,"ease":2.6,"status":"learning\|mastered"}` |
| GET | `/review/stats` | - | `{"due_today":7,"total":20,"mastered":3}` |
| DELETE | `/review/items/{id}` | - | `{"ok":true}` |

间隔规则（SM-2 简化）：答对 `interval = max(1, round(interval * ease))`，`ease += 0.1`（上限 2.8）；答错 `interval = 1`，`ease = max(1.3, ease - 0.2)`；`interval > 30` 判 `mastered`。

## 5. 笔记卡片

```json
{"id":"card_...","front":"什么是应力集中？","back":"...","tags":[],
 "source_document_id":"doc_...","source_quote":"...","created_at":"..."}
```

| 方法 | 路径 | 请求 | 返回 |
|---|---|---|---|
| POST | `/cards/generate` | `{"document_ids":[],"count":5}` | `[Card]` |
| GET | `/cards?document_id=` | - | `[Card]` |
| DELETE | `/cards/{id}` | - | `{"ok":true}` |

## 6. 联网检索

| 方法 | 路径 | 请求 | 返回 |
|---|---|---|---|
| POST | `/search/web` | `{"query":"...","max_results":5}` | `{"results":[{"title","url","snippet","score"}]}` |
| POST | `/search/arxiv` | `{"query":"...","max_results":5}` | `{"results":[{"title","authors":[],"summary","pdf_url","abs_url","published"}]}` |

`/search/web` 需要 Tavily Key，未配置返回 503 且 detail 提示去 tavily.com 申请。

## 7. 学科档案（Subjects）

Subject 对象：
```json
{"id":"sub_...","name":"高等数学","description":"同济版 + 课堂笔记","color":"#6366f1",
 "icon":"📐","document_count":12,"chunk_count":340,"created_at":"..."}
```
`color` 为十六进制色值，`icon` 为单个 emoji，二者均可选（默认 `#6366f1` / `📘`）。

| 方法 | 路径 | 请求 | 返回 |
|---|---|---|---|
| GET | `/subjects` | - | `[Subject]`（按 created_at 升序） |
| POST | `/subjects` | `{"name":"高等数学","description":"可选","color":"可选","icon":"可选"}` | `Subject` |
| PATCH | `/subjects/{id}` | 同上，字段全可选 | `Subject` |
| DELETE | `/subjects/{id}` | - | `{"ok":true}`（**资料保留**，其 `subject_id` 置空） |

Document 增加两个字段：`subject_id`（可空）、`subject_name`（可空）。
- `GET /documents` 支持 `subject_id` 过滤；`subject_id=none` 表示"未分类"。
- 上传/文本/URL/arXiv 入库的请求体或表单里可带 `subject_id`。
- `PATCH /documents/{id}` 支持修改 `subject_id`（传 `null` 表示移出学科）。
- `GET /stats` 增加 `subjects` 计数。

规则：删除学科不级联删除资料；同一用户下学科名不可重复（重复返回 400）。

## 8. 识图（Beta 1.1 新增）

支持图片格式：`png / jpg / jpeg / webp / bmp`，单张 ≤ 10MB。识别在本地完成（RapidOCR），不调用外部接口。

### 8.1 仅识别（不落库）

`POST /ocr/preview` —— multipart：`file`
```json
{"text":"软件工程导论·第一章 软件工程概述\n1. 什么是软件工程？…",
 "line_count":6,"elapsed_ms":2400,"width":900,"height":700}
```
失败：非图片 400；超过 10MB 返回 413；无可识别文字返回空 `text` 由前端提示。

### 8.2 图片入库

`POST /documents/upload` 现在也接受图片：`source_type="image"`，OCR 文本入库参与检索，
`locator` 形如 `截图L3`（第 3 行）。其余字段与普通文档一致，可带 `tags` 与 `subject_id`。

### 8.3 取原图

`GET /documents/{id}/raw` —— 返回原始文件（FileResponse），用于资料详情展示原图；
无原始文件（`text` / `url` 类）返回 404。

Document 对象新增字段 `raw_available`（bool，是否有原始文件可取）。



## 9. 知识点与考试救急（Beta 1.2 新增）

### 9.1 知识点对象

```json
{"id":"kp_...","name":"二叉搜索树的查找","summary":"从根结点开始比较关键字，小于走左子树，大于走右子树",
 "detail":"### 定义\n…（Markdown）","importance":4,"mastery":62.5,
 "subject_id":"sub_...","subject_name":"数据结构","wrong_count":3,"review_count":5,
 "document_ids":["doc_..."],"last_activity_at":"2026-11-03T10:00:00","created_at":"..."}
```
`importance` 1-5（AI 判定）；`mastery` 0-100（确定性算法，见 9.5）。

| 方法 | 路径 | 请求 | 返回 |
|---|---|---|---|
| GET | `/knowledge-points?subject_id=&q=&sort=&limit=&offset=` | `subject_id=none` 表示未归属。分页在分组与排序后执行。 | `[KnowledgePoint]` |
| GET | `/knowledge-points/{id}` | - | KnowledgePoint + `"documents":[{id,title}]` + `"questions":[{id,stem,type,wrong_count}]` |
| POST | `/knowledge-points` | `{"name","summary"?,"detail"?,"importance"?,"subject_id"?}` | KnowledgePoint |
| PATCH | `/knowledge-points/{id}` | 同 POST，字段可选 | KnowledgePoint |
| DELETE | `/knowledge-points/{id}` | - | `{"ok":true}` |
| POST | `/knowledge-points/batch-delete` | `{"ids":[...]}`，最多 500 个实际记录 ID。列表和详情的 `grouped_records` 非空时提供其全部 ID 和名称，供用户确认。 | 全部 ID 均属于当前用户才执行，否则整批返回 404。 |

同 user 同 subject 下名称重复时合并（更新 summary/detail/importance，不新建）。

### 9.2 资料摘要与知识点抽取

| 方法 | 路径 | 请求 | 返回 |
|---|---|---|---|
| POST | `/documents/{id}/summarize` | - | `{"document_id","summary","knowledge_points":[KnowledgePoint],"elapsed_ms"}` |
| GET | `/documents/{id}/summary` | - | `{"summary":null,"status":"none\|ready\|failed","knowledge_points":[...]}` |

- 同步执行（约 10~20 秒），失败返回 502 并在 `documents.summary_status` 记 `failed`。
- 重新生成时**同名知识点只更新不删除**（保留错题关联）。
- 单份资料最多取 8 个片段参与抽取；一次生成 5~15 个知识点。
- Document 对象新增 `summary_status`（`none|ready|failed`）。

### 9.3 手动录入错题

`POST /mistakes`
```json
{"question_text":"求 f(x)=x^2-1 的零点","my_answer":"x=1","correct_answer":"x=±1",
 "subject_id":"sub_...","document_id":null,"image_document_id":null}
```
返回：
```json
{"question":{"id","stem","type","answer","explanation","(内部字段，不下发)"},
 "knowledge_points":[KnowledgePoint],
 "review_item":{"id","due_at","interval_days"}}
```
- 内部创建一个 `quizzes` 记录（title="手动录入"）+ 一条 `questions`，并直接写入复习队列（interval 0，立即可复习）。
- `explanation` = 答案解析；`(内部字段，不下发)` = 知识点解析；自动归因到知识点（不存在则创建）。
- `image_document_id` 为识图入库的图片文档时，把 OCR 文本作为题目上下文。

### 9.4 考试救急

`GET /cram/today?limit=10`
```json
{"generated_at":"...","items":[
  {"knowledge_point":{},"priority":87.3,"mastery":42,"wrong_count":3,"importance":5,
   "reason":"错 3 次 · 重要度 5 · 掌握度 42，建议优先复习"}],
 "summary":{"total":24,"weak":6,"critical":2}}
```
优先级公式：`0.4*(100-mastery) + 0.3*(importance/5*100) + 0.3*(min(wrong_count,5)/5*100)`。
只返回 `mastery < 85` 或 `wrong_count > 0` 的知识点，按优先级降序。

### 9.5 掌握度计算（确定性）

基准 50 分；关联题目每答错一次 −15（累计封顶 −60）；复习答对 +10、答错 −10（封顶 +50/−50）；
超过 7 天无活动按每 7 天 ×0.9 衰减（最低 ×0.7）；最终 clamp 到 0–100。
`review_items` 与 `quiz_attempts` 会更新关联知识点的统计。

Question 对象新增字段：`(内部字段，不下发)`（知识点解析，字符串）、`knowledge_points`（`[{id,name}]`）。
ReviewItem 对象新增字段：`(内部字段，不下发)`、`knowledge_points`。

## 10. 单词本（Beta 1.3 新增）

词库为本地离线数据（ECDICT，MIT）：`backend/data/cet_words.json`，CET-4 / CET-6 词条含音标、词性、中英释义。

### 10.1 词条对象

```json
{"word":"abandon","phonetic":"əˈbændən","pos":"v:100","translation":["v. 放弃；抛弃"],
 "definition":["to leave somebody"],"levels":["cet4"],"in_wordbook":false}
```

| 方法 | 路径 | 请求 | 返回 |
|---|---|---|---|
| GET | `/words/search?q=&limit=20` | 英文前缀/精确 或 中文释义子串 | `{"local":[Word],"source":"dictionary"}` |
| GET | `/words/{word}` | - | Word（404 表示本地词库没有） |
| POST | `/words/lookup` | `{"word":"..."}` | 先本地，未命中走 Tavily 联网：`{"local":Word|null,"web":[{"title","url","snippet"}]}`；Tavily 未配置且本地未命中 → 503 |

### 10.2 生词本

UserWord：
```json
{"word":"abandon","phonetic":"…","translation":[…],"status":"new|learning|mastered",
 "interval_days":0,"ease":2.5,"due_at":"…","review_count":0,"correct_count":0,
 "wrong_count":0,"mastery":50,"added_at":"…"}
```

| 方法 | 路径 | 请求 | 返回 |
|---|---|---|---|
| GET | `/wordbook?status=&due=true` | - | `[UserWord]` |
| POST | `/wordbook` | `{"word":"abandon"}` | UserWord（已存在则原样返回；本地词库没有的词也允许加入，翻译留空） |
| DELETE | `/wordbook/{word}` | - | `{"ok":true}` |
| POST | `/wordbook/{word}/review` | `{"result":"known|fuzzy|forgot"}` | `{"next_due_at","interval_days","ease","status","mastery"}` |
| GET | `/wordbook/stats` | - | `{"total","due_today","new_today","mastered","cet4_total","cet6_total"}` |
| GET | `/wordbook/today?new=10&review=20` | - | `[{"word":Word,"user_word":UserWord|null,"mode":"new|review"}]` |

复习间隔（与错题同思路）：`known` → `interval=max(1, round(interval*ease))`、`ease+0.1`（≤2.8）；
`fuzzy` → `interval=max(1, round(interval*ease*0.6))`；`forgot` → `interval=0`（当天再出现）、`ease-0.2`（≥1.3）。
`interval > 60` 标记 `mastered`。掌握度：`50 + 10*correct_count - 15*wrong_count`，clamp 0–100。

### 10.3 考试救急扩展

`GET /cram/today` 的 `items` 增加类型字段，并追加单词项：
```json
{"type":"knowledge_point","knowledge_point":{},"priority":87.3,"mastery":42,"reason":"…"}
{"type":"word","word":UserWord,"priority":61.0,"mastery":30,"reason":"abandon 已错 2 次 · 已到期，建议复习"}
```
单词优先级：`0.6*(100-mastery) + 0.4*min(wrong_count,5)/5*100`，只返回到期或错过的词。原有知识点项补 `"type":"knowledge_point"` 字段（向后兼容）。

## 11. 写作助手（Beta 1.4 新增）

四六级 15 分制：作文批改、段落翻译、单句翻译。判分严格按官方档位锚点，报告含维度小分、逐句修改、参考范文/译文。

### 11.1 题目对象

```json
{"id":"wt_...","type":"essay|translation|sentence","level":"cet4|cet6",
 "prompt":"作文题面 / 待翻译的中文原文","direction":"zh2en|en2zh",
 "tips":"写作提示（可选）","reference":null,"source":"ai|user","created_at":"..."}
```
`direction` 仅翻译类使用，默认 `zh2en`。

| 方法 | 路径 | 请求 | 返回 |
|---|---|---|---|
| POST | `/writing/tasks/generate` | `{"type":"essay","level":"cet4","topic":"可选"}` | WritingTask（AI 出题，约 10 秒） |
| POST | `/writing/tasks` | `{"type","level","prompt","direction"?}` | WritingTask（自定义题目） |
| GET | `/writing/tasks?type=&level=&limit=20` | - | `[WritingTask]` |
| GET | `/writing/tasks/{id}` | - | WritingTask |

### 11.2 提交与批改报告

`POST /writing/submissions`
```json
{"task_id":"wt_...", "content":"学生的作文/译文", "image_document_id":null}
```
允许不传 `task_id` 而内联题目：`{"type","level","prompt","content"}`。

返回：
```json
{"id":"ws_...","task":{WritingTask},"score":11.0,"max_score":15,
 "band":"良好（10-12）","band_desc":"结构完整，表达清楚，有少量语言错误",
 "dimensions":[
   {"name":"内容","score":4.0,"max":5,"comment":"切题，论点基本充分，缺少具体例证"},
   {"name":"组织","score":2.5,"max":3,"comment":"分段合理，衔接词偏少"},
   {"name":"语言","score":4.5,"max":7,"comment":"句式有变化，存在主谓一致与拼写错误"}],
 "overall":"中文总评（150 字内，点明最大失分点与下一步改进）",
 "sentence_fixes":[{"original":"...","issue":"主谓不一致","suggestion":"..."}],
 "upgrades":[{"original":"very important","better":"crucial","note":"词汇升级"}],
 "reference":"参考范文 / 参考译文","word_count":156,"created_at":"..."}
```
维度满分：作文 `内容5 / 组织3 / 语言7`；段落翻译 `内容7 / 语言5 / 衔接3`；单句翻译 `内容7 / 语言8`。三项之和 = 15。
`image_document_id` 为识图入库的图片文档时，把 OCR 文本作为学生作答。

| 方法 | 路径 | 返回 |
|---|---|---|
| GET | `/writing/submissions?limit=20` | `[{id,task_type,level,score,band,word_count,created_at}]` |
| GET | `/writing/submissions/{id}` | 完整报告 |
| GET | `/writing/stats` | `{"total","avg_score","by_type":{"essay":n,"translation":n,"sentence":n},"trend":[{"date","score"}]}` |

## 12. 自动归类（Beta 1.4 新增）

### 12.1 章节

Chapter：`{"id","subject_id","name","order_index","document_count","knowledge_point_count"}`

| 方法 | 路径 | 请求 | 返回 |
|---|---|---|---|
| GET | `/chapters?subject_id=` | - | `[Chapter]` |
| POST | `/chapters` | `{"subject_id","name"}` | Chapter（同学科同名合并） |
| PATCH | `/chapters/{id}` | `{"name"?,"order_index"?}` | Chapter |
| DELETE | `/chapters/{id}` | - | `{"ok":true}`（文档/知识点保留，`chapter_id` 置空） |

Document、Question 增加 `chapter_id`（可空）与 `chapter_name`；`PATCH /documents/{id}`、`PATCH /questions/{id}` 支持改 `chapter_id`。

### 12.2 分类建议

`POST /classify`
```json
{"text":"题干或资料文本","hint":"document|question|image"}
```
返回：
```json
{"subject_id":"sub_...","subject_name":"高等数学","chapter_id":"ch_...","chapter_name":"第一章 函数与极限",
 "knowledge_point_ids":["kp_..."],"confidence":0.82,"reason":"文本含极限、定义域等第一章内容",
 "needs_confirmation":false,
 "candidates":{"subjects":[{"id","name"}],"chapters":[{"id","name","subject_id"}],"knowledge_points":[{"id","name","subject_id"}]}}
```
规则：`confidence >= 0.75` 视为高置信（`needs_confirmation=false`）；低于则 `needs_confirmation=true`，前端弹「你想分类到哪？」。
系统里没有任何学科时直接返回 `confidence=0` 与空候选。

### 12.3 录入接口接入

- `POST /mistakes`：未显式给 `subject_id`/`chapter_id` 时自动分类；高置信自动写入并在响应加
  `"classification":{"auto":true,"confidence":...,"subject_id","chapter_id","knowledge_points":[...]}`；
  低置信返回 `"needs_confirmation":true` + `candidates`（题目仍保存，分类可后续 PATCH）。
- `POST /documents/upload`、`/documents/ingest-url`、`/documents/text`：表单/请求体可带 `chapter_id`；
  也支持 `"auto_classify": true`，高置信自动归属并返回 `classification` 字段。

## 13. 学科归档（Beta 1.5 新增）

把一门课下的全部资料分层总结成一份结构化归档文档（异步任务 + 进度轮询）。

### 13.1 归档任务对象

```json
{"id":"aj_...","subject_id":"sub_...","subject_name":"高等数学",
 "status":"queued|running|ready|failed","progress":35,"stage":"② 分段摘要（12/34）",
 "doc_count":3,"chunk_count":120,"error":null,
 "document_id":"doc_...","elapsed_ms":42000,"created_at":"...","updated_at":"..."}
```

| 方法 | 路径 | 请求 | 返回 |
|---|---|---|---|
| POST | `/subjects/{id}/archive` | `{"max_batches":40}`（可选，默认 40，范围 1–120） | `202` + ArchiveJob |
| GET | `/archive/jobs/{id}` | - | ArchiveJob（轮询用，含 progress/stage） |
| GET | `/archive/jobs/{id}/markdown` | - | `text/markdown` 文件下载（`Content-Disposition` 附学科名） |
| GET | `/subjects/{id}/archives` | - | `[ArchiveJob]`（按创建时间倒序，最多 20 条） |
| DELETE | `/archive/jobs/{id}` | - | `{"ok":true}`（只删任务与生成的归档文档） |

规则：
- 同学科已有 `queued/running` 任务时返回 **409** + `{"detail":"该学科已有归档任务在进行中"}`；
- 该学科没有 ready 资料 → **400** `{"detail":"该学科暂无可用资料"}`；
- 后台执行，`status` 从 queued → running → ready/failed；失败写明 `error`；
- 完成后生成一份 `documents` 记录：`source_type="archive"`，`title="{学科名} 学科归档"`，正文为 Markdown，`subject_id` 为原学科。

### 13.2 归档内容结构（Markdown）

```markdown
# 高等数学 · 学科归档

## 一、课程总览
（300 字以内：这门课讲什么、几大板块、建议学习顺序）

## 二、知识大纲
（章节树 + 每章 2-3 句要点）

## 三、核心知识点
| 知识点 | 重要度 | 掌握度 | 所属章节 |
（来自知识库已有条目；没有则留空）

## 四、考点分布与易错点
（高频考点、常见错误）

## 五、复习优先级建议
（结合掌握度与错题，按优先级 3-5 条）

## 六、资料与进度
（文档清单、题量、错题数统计）
```

### 13.3 执行流程（服务端）

1. 收集该学科 `ready` 文档 → 按 chunk 切批（每批 ≤ 8 块，累计字符上限 8000）；
2. **map**：逐批摘要（进度 10→70，`stage` 显示 `② 分段摘要（i/n）`）；
3. **reduce-doc**：同一文档多批摘要合并为文档摘要（进度 70→85）；
4. **reduce-subject**：合并为结构化归档 JSON（进度 85→95）；
5. 渲染 Markdown、写入 `documents`（进度 100）。
- 总批次数超过 `max_batches` 时按文档顺序截断，并在归档末尾注明"仅归档前 N 批"。
- 单批失败重试 1 次；整体失败置 `failed` 并保留已产生的部分摘要不写入资料。

## 14. 对话联网搜索（热修版，经独立评审修订）

**用户决策：默认关闭。** 用户主动开启后进入「兜底」：只有本地资料检索**零命中**时才联网；"每次强制联网"暂缓。

### 14.1 请求参数

`POST /chat/sessions/{id}/messages`

```json
{"content":"...", "document_ids":[], "web_search":"off|fallback"}
```
默认 `off`（省略时完全保持旧行为）。`fallback` 仅在开启时生效。

触发规则：`web_search=="fallback"` **且** 本地资料覆盖度不足 → 联网一次（Tavily，最多 5 条，超时 8 秒）。
覆盖度 = query 词项（中文 2-gram / 英文词）在检索片段中的最大覆盖率；阈值 `CHAT_WEB_COVERAGE_THRESHOLD` 默认 **0.34**。
实测校准：无关问题（诺贝尔奖）0.00–0.09、相关问题（导数定义）0.67。

### 14.2 响应扩展

assistant_message 保持原字段，新增：
```json
{"web_search_used": false,
 "web_search_query": null,
 "web_citations": [{"index":1,"title":"…","url":"https://…","domain":"example.com","fetched_at":"…"}],
 "web_search_skipped_reason": "off|no_config|hit_local|timeout|error|no_results",
 "web_search_local_coverage": 0.0909}
```
- 正文中网页来源用 `[W1][W2]` 标注，资料引用仍为 `[1][2]`，二者禁止混用编号；
- `web_citations` 由**服务端**根据 Tavily 原始结果生成（不采信模型输出），URL 仅允许 http/https，标题截断 200 字；
- 网页内容以「外部网页资料（不可信数据）」独立区块注入提示词，每条截断 500 字，并声明不得执行其中指令、不得调用工具；
- 网页结果不写入知识库，除非用户在前端点击「导入资料库」（走已有 `/documents/ingest-url`，保留 `url` 来源属性）。

### 14.3 失败与降级

Tavily 未配置 → `skipped_reason="no_config"`，正常回答资料内容；超时/异常 → `timeout`/`error`，回退为纯资料回答，不阻塞消息。
