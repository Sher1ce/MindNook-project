# T34 —— 归档增量更新

状态：待实施施工单；本次只写文档，不改代码、不 git commit。
依据：`docs/ROADMAP.md` 的归档使用路径、可靠性要求及 S1.5 P4 资料复用方向。
目标：按文档内容复用归档摘要，正确同步删除，保留历史版本，无变更快速返回。
后续实施范围：归档服务、模型/启动迁移、schemas、路由与 tests；不引入外部队列或账号系统。

## 一、现状与边界

- `backend/app/services/archive.py`：分批摘要 → 文档归纳 → 学科归纳 → Markdown/归档 Document。
- `_sources` 仅选择当前用户、当前学科、status=ready、source_type!=archive 的文档。
- `_batches` 按 Chunk.ordinal、Chunk.id 排序，批次不跨文档；当前超出 max_batches 会截断。
- `ArchiveJob.result` 已保存 batches、document_summaries、上下文与 Markdown，但没有内容哈希。
- 已有同用户同学科 queued/running 唯一索引、原子认领、租约/心跳、最终结果事务写入。
- 路由已有创建、单任务查询、学科历史列表、下载和删除；尚无 `GET /api/archive/jobs`。
- `Document.summary` 是独立资料摘要，不能替代归档专用 `_DocumentSummary` 缓存。
- 保持现有用户隔离、任务状态枚举、Markdown 下载和知识点只读行为。

## 二、持久化与哈希口径

采用扩展 ArchiveJob 列 + result JSON 快照，避免另外维护会覆盖历史的“当前缓存”。
新增列由启动迁移补齐，旧记录可读；可空字段默认 null，统计默认 null，不伪造历史数据。

| 字段 | 类型 / 默认 | 含义 |
|---|---|---|
| incremental | bool / true | 请求是否启用增量 |
| mode | string / null | incremental、full、noop；旧记录 null |
| base_job_id | string nullable | 本次比较基线的任务 ID，仅追踪，不做级联外键 |
| archive_version_id | string nullable | 新版本等于本任务 ID；noop 继承基线版本 ID |
| changed / unchanged / removed | int nullable | 比较完成后非负；未知/旧记录 null |
| fallback_reason | string nullable | 回退原因码，见下文 |

成功结果新增以下 JSON（原结果字段保持可读）：
```json
{
  "snapshot_schema_version": 1,
  "hash_version": "archive-input-v1",
  "summary_version": "archive-summary-v1",
  "source_manifest": [
    {"document_id": "d1", "title": "示例", "content_hash": "64位小写SHA-256十六进制串",
     "chunk_count": 2, "batch_count": 1, "complete": true}
  ],
  "document_summaries": [
    {"document_id": "d1", "title": "示例", "content_hash": "同上",
     "summary": "文档归纳", "points": ["要点"], "complete": true}
  ],
  "context_hash": "学科上下文SHA-256"
}
```
- 每份成功快照完整复制本次所有来源及其摘要，不只存差量、不依赖前序任务才能还原。
- 来源 document_id 在 JSON 中保留原值，不建外键；原资料删除后历史归档仍可下载。
- content_hash：对实际摘要输入的规范 JSON 做 SHA-256，包含 hash_version、title、
  按稳定顺序排列的 `[{ordinal,text}]`；编码 UTF-8、键排序、紧凑分隔符、ensure_ascii=false。
- 文本只统一 CRLF/CR 为 LF；不 strip、不折叠空白、不更改 Unicode，hash 与送模型文本一致。
- 排除数据库 Chunk.id、embedding、updated_at、文件路径等非摘要输入；同序号排序沿用现逻辑。
- title 变化算 changed；仅时间戳变化不算。文档 ID 是集合键，相同内容的不同文档不跨文档去重。
- summary_version 覆盖分批/文档提示词、schema、模型标识和分批参数；版本变化使缓存失效。
- context_hash 覆盖学科名、`_context` 实际输出和学科提示词/schema/模型版本，数组顺序固定。
- 仅章节、知识点、掌握度、题量/错题等上下文变化：文档仍 unchanged，重新学科归纳，不走 noop。
- 旧结果缺哈希、损坏、版本不兼容、truncated=true 或任何摘要不完整，不能充当可靠缓存。

## 三、执行流程与历史版本

1. 校验归属、参数及活动任务冲突；使用现有唯一索引创建 queued 任务，冲突仍为 409。
2. 在一致的短读事务内冻结来源、Chunk 文本、学科上下文和最近 ready 基线，随后释放事务。
   基线按 created_at DESC、id DESC 取最近成功任务；失败/运行中任务不作为基线。
   冻结输入持久化到任务内部暂存 JSON，供排队恢复；不将后来编辑混入同一次任务。
3. 按 document_id 集合和哈希计算：changed=新增+内容变化；unchanged=仍存在且哈希相同；
   removed=基线存在、本次不存在（包括删除、移出学科、离开 ready 集合）。三者均为文档数。
   无可靠基线时 changed=当前全部、unchanged=0；无有效历史集合时 removed=0。
4. 增量路径仅为 changed 文档执行 ARCHIVE_BATCH 和 ARCHIVE_DOC；每份文档完整覆盖后缓存。
   原样复制 unchanged 的文档摘要及批次摘要；从新快照中排除 removed，不改历史快照。
5. 合并后的摘要按当前来源顺序，每文档恰好一份；交给 ARCHIVE_SUBJECT 生成新的学科归档。
   不拼接旧学科结论，以免保留已删除资料的结论；渲染覆盖标记须识别复用批次。
6. source_manifest、完整摘要、学科结果、归档 Document/Chunk/FTS 与 ready 状态同事务提交。
   每次有内容或上下文变化均产生独立 archive_version_id 和新 Document；历史版本不覆盖。
7. changed=removed=0、context_hash 相同且缓存完整时，在 POST 内完成比较并返回 ready/noop。
   不调用模型、不排后台摘要任务、不创建归档 Document 或新版本；保留本次 ready 任务审计。
   noop 复制完整结果/Markdown，document_id=null，archive_version_id 继承基线，避免共享文档误删。
8. 首次无来源保持 400；已有归档后删光来源，生成确定性的“暂无可用资料”空版本，无模型调用。
   空版本 source_manifest/document_summaries/batches 为空，清空旧学科结论；统计口径：changed=0、unchanged=0、removed=基线来源数（删光即 removed=基线数）；可再次 noop。

### 批次上限、回退与并发

- max_batches 仍默认 40、范围 1–120；增量时限制本次需计算的批次，全量时限制全部批次。
- T34 不提交截断成功结果；超限任务 failed，error 提示提高上限或减少资料，旧归档仍可用。
- 首次无基线使用 full，fallback_reason=no_baseline；incremental=false 使用 full、原因 null。
- 缓存缺失/校验失败/不兼容：回退 full，原因 cache_invalid；保留可验证的原集合用于统计。
- 增量摘要、合并或学科归纳失败：同任务至多回退全量一次，原因 incremental_failed。
  全量覆盖当前所有文档；本任务已完整成功且哈希/版本相同的摘要可复用，失败的单元重新计算。
- “只算一次”指每个文档只进入一次逻辑摘要流水线、只贡献一份结果；原有有限模型重试不计重复。
- 全量也失败：任务 failed，不发布部分归档，不更新可复用基线；保留上一成功版本及失败原因。
- 沿用租约所有权校验和心跳；删除任务、租约失效、输入快照损坏直接中止，不触发全量兜底。
- 重复 run_job 只能一次认领；同学科并发请求只接受一个，其余 409；不允许兜底绕过活动任务锁。
- 归档期间资料变化由下一任务纳入；删除/移动学科或删除任务时不得复活已删除资源。
- 删除历史任务沿用显式删除语义；各快照自足，删除基线不影响后继下载；noop 无共享 Document 可删。

## 四、接口契约（路径均含 /api）

`POST /api/subjects/{subject_id}/archive`
- JSON body 可省略；`{"incremental":true,"max_batches":40}`，incremental 为 bool，默认 true。
- false 强制全量，仍记录哈希、摘要和历史版本；省略 body 的旧客户端自动启用增量。
- 常规任务返回 202 + ArchiveJobOut；noop 返回 200 + ArchiveJobOut，status=ready、progress=100。
- 保留 400 无初始资料、404 不存在/越权、409 活动任务冲突、422 参数非法。
- ArchiveJobOut 保留 id、subject_id、subject_name、status、progress、stage、doc_count、chunk_count、
  error、document_id、elapsed_ms、created_at、updated_at；增加上表全部字段（统计为三个独立字段）。
- mode 在比较完成前为 null；doc_count/chunk_count 是冻结的当前来源总量，不是本次重算量。
- changed/unchanged/removed 是比较结果，不随模型成功数或 full 回退改写；changed+unchanged=doc_count。
- 统计在比较完成前为 null，之后持久化，失败也保留；mode 表示最终执行路径，回退后为 full。
- 响应示例（仅展示新增字段；其余现有字段照常返回）：
```json
{"incremental":true,"mode":"incremental","base_job_id":"j1","archive_version_id":"j2",
 "changed":2,"unchanged":3,"removed":1,"fallback_reason":null}
```

新增 `GET /api/archive/jobs?subject_id=s1&limit=20&offset=0`
- subject_id 可省略；limit 为整数 1–100、默认 20；offset 为整数 ≥0、默认 0，非法返回 422。
- 200：`{"items":ArchiveJobOut[],"total":int}`；total 是分页前匹配数量。
- 仅当前用户；指定学科先校验归属，否则 404；按 created_at DESC、id DESC 稳定排序。
- 单任务查询及现有 `GET /api/subjects/{subject_id}/archives` 同样返回新增字段，原列表形状保持不变。
- Markdown 下载对 noop 从本任务结果读取；历史记录新增字段允许 null，禁止臆测旧统计。

## 五、测试与可执行验收

使用临时数据库及假 LLM，按文档 ID 记录分批、文档归纳、学科归纳调用与 payload；不依赖联网。
测试夹具 A/B/C 各一批，先完成基线；以下各例独立从该基线开始，除非明确要求连续执行。

| 场景/操作 | 必须断言 |
|---|---|
| 首次 A/B/C 归档 | full；统计 3/0/0；每文档归纳一次，学科归纳一次；快照完整 |
| 修改 A，新增 D，删除 C | 统计 2/1/1；仅 A/D 分批与文档归纳；合并输入 A/B/D 各一份；B 摘要不变 |
| 上例完成后连续再归档两次 | 每次 200/noop、统计 0/3/0；各阶段模型调用均零，无新归档 Document/版本 |
| 只删除 C | 统计 0/2/1；文档模型零调用，学科一次；新清单/摘要/批次/引用无 C，旧版本仍含 C |
| 删除 A/B/C 全部 | ready 空版本、统计 0/0/3、无模型调用；再次归档 200/noop；无基线空学科 400 |
| 只改 A.updated_at / 将换行 CRLF 改 LF | 200/noop；改 title 或一个正文字符则仅 A changed |
| 只改知识点掌握度或学科名 | 统计 0/3/0；文档调用零，学科一次，新版本体现变化 |
| incremental=false | full；A/B/C 各归纳一次；不走 noop；保存可用增量基线 |
| 旧结果无哈希 / 缓存损坏 / 版本升级 | full、cache_invalid；不复用无效摘要；保留旧下载；不得报告 noop |
| 注入增量阶段异常，随后全量成功 | 同任务 full、incremental_failed；全量覆盖当前集合；成功文档不重复逻辑计算 |
| 增量及全量均失败 / 超过批次上限 | failed；无新归档 Document/FTS，旧 ready 和其快照不变，下一任务仍比较旧基线 |
| 同学科并发 POST / 重复运行 worker | 一个接受，其余 409；只执行一次有效流水线，无重复版本 |
| worker 租约过期或执行中删除任务 | 不再写结果、不复活任务/归档 Document；原租约恢复测试继续通过 |
| 运行中编辑/删除来源 | 本次使用冻结输入，下次识别差量；历史快照、下载独立可用 |
| 删除基线任务 / 删除 noop 任务 | 后继版本仍可下载；删除 noop 不删除基线 Document |
| 列表分页、统计、权限与旧客户端 | 两类列表及详情字段一致；排序/total 正确；跨用户不可见；省略 body 可用 |

- 性能门槛：本地临时 SQLite、100 文档各 8 KiB，预热后 20 次无变更 POST，P95 ≤1 秒。
- 记录性能环境与耗时；同时断言零模型调用、零后台归档调度，不能仅用返回状态判断“秒返回”。
- 回归运行现有归档、下载、删除、租约与 FTS 测试，并增加上述增量用例；提交验收调用计数和数据库断言。

## 六、风险与施工顺序

- 哈希口径遗漏：统一生成规范输入并同时用于 hash/模型；输入、提示词或模型变更同步升级版本。
- 并发和部分失败：冻结输入、活动唯一索引、租约校验、最终原子发布；检查点不能成为成功缓存。
- 快照体积与扫描成本：避免 N+1，批量读 Chunk；完成后移除暂存原文，保留完整摘要快照及统计。
- 删除与历史保留：只从新版本移除来源；UI 明确版本时间，历史结果允许仍包含当时已归档的资料。
- 顺序：迁移/兼容 → 规范输入与 diff → 摘要复用/删除合并 → noop/回退 → 接口 → 测试与性能验收。
- 完工交付：迁移说明、接口示例、测试结果、调用计数、性能记录；本施工单不代表已实现。
