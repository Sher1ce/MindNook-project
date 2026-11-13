# 资料治理管线：导入后自动整理

> 2026-11-13 更新。对应实现：`backend/app/curation_models.py`、`curation_schemas.py`、`router_curation.py`、`router_documents.py`（版本读取）、`services/curation.py`、`curation_changes.py`、`curation_queue.py`、`curation_rules.py`、`curation_gc.py`。资域。本文描述当前工作区源码与验证结果，不代表 8000 运行中的服务已加载本批代码。

## 目标与确认过的约定

- 资料导入完成（`documents.status == "ready"`）后自动建立治理任务，给出可审计的整理建议；**重索引完成且没有活动任务时同样自动入队**，活动任务期间被跳过的写入在任务结束后补扫（详见「重索引与补扫」）。
- 低风险自动应用：标题空白规范化、上下文明确的 OCR 文字错字、内容完全一致的重复标记。
- 高风险只进待确认：跨学科/跨单元归属、重复但内容相近、公式/数字/结论相关提示、拆分、需要人工判断的知识点关联。
- 原文永远保留：原件文件不写；被替换的 `chunks` 实体不删除，只退出「当前片段」；引用仍可按旧 `chunk_id` 解析。退休片段可显式回收（默认 dry-run），回收前校验历史版本引用并写审计（详见「退休片段清理」）。
- 不确定就标「待核」：例如 `TOP` 出现在数字/公式/结论上下文时只生成 review 项，绝不自动改写。
- 可追溯、可回滚：建议保存 before/after/evidence；任务应用前、应用后、用户确认前、回滚前都写不可变版本快照；**版本快照提供只读接口**，排障不再需要直接查库。
- 重复资料仅关联、不合并：两份 `documents` 与各自 `chunks` 原样保留。
- `split` / `other` 这类纯待核建议可以**显式确认**（`confirm=true`）：只写「已核对」标记与书面理由，不生成子文档、不改原文，并计入 curation 报告。

## 数据模型

| 表 | 作用 | 关键约束 |
|---|---|---|
| `curation_jobs` | 一次治理任务：冻结输入、租约、摘要、回滚时间、补扫标记 | `UNIQUE(user_id, document_id, auto_key)`；部分唯一索引 `(user_id, document_id) WHERE status IN ('queued','running')` 保证单文档单活动任务；`rescan_requested` 表示「任务期间发生过需要补扫的写入」 |
| `curation_items` | 一条建议/决定：kind、risk、status、before/after、evidence、reason | `status ∈ {pending, auto_applied, accepted, rejected}`；`rolled_back_at` 单独标记回滚 |
| `document_versions` | 不可变 JSON 快照：文档字段 + 未退休 chunk 字段 | `reason` 取值 `curation_input / curation_output / before_accept / before_rollback / reindex` |
| `curation_retired_chunks` | 已退出「当前片段」的 `chunks.id` | 主键引用 `chunks.id ON DELETE CASCADE`；用于检索/列表排除，不删实体 |
| `curation_gc_runs` | 退休片段清理的审计：dry-run 与显式删除各一条 | `document_id` 可空（全用户范围）；`dry_run / scanned / reclaimable / deleted / protected / details` 不可变；`details` 含保护原因、保护样本、被删样本、limit 与 deferred |

`active_chunk()` = `NOT EXISTS (SELECT 1 FROM curation_retired_chunks WHERE chunk_id = chunks.id)`。所有对用户展示/检索/摘要/统计/引用校验的 chunk 读取都必须带这个条件；按 `chunk_id` 直接取实体（历史引用、回滚）不带。

`CurationJob.input_snapshot` 与 `DocumentVersion.snapshot` 都包含：文档 id/user/title/subject_id/chapter_id/tags/char_count，以及当前 chunks 的 `id/ordinal/text/heading/locator/section_id/source`。`input_hash` 是整个快照的 SHA-256；`auto_key` 只由「标题空白归一 + 每段 OCR 规则归一后的文本」生成（不含 chunk id），用于自动任务幂等。

## 流程

```
导入/重解析 commit
  └─ Session before_flush：观察 Document 进入 ready 或新增 Chunk → 记下 document_id
  └─ Session before_commit：对每个 ready 文档 create_job(commit=False)
       快照 → input_hash → 活动任务检查 → auto_key 去重 → 建 job + curation_input 版本
       活动任务输入不同（409）→ request_rescan 置位，本次用户写入照常提交
  └─ Session after_commit：把 job.id 提交给 lifespan 持有的 ThreadPoolExecutor
  └─ run_job(job_id)：
       queued→running（token + 120s 租约）
       读已冻结快照，规则分析（只读；可选 8s 模型辅助，单次不重试）
       heartbeat → BEGIN IMMEDIATE（SQLite 单写者）
       重新快照并比对 input_hash（期间被改则 409 / failed）
       逐条落 CurationItem：
         risk=low 且 kind∈{title_normalize, ocr_fix, duplicate} → 立即应用 + auto_applied
         其余一律 high + pending（不静默应用）
       写 curation_output 版本、summary、done
  └─ 收尾 rescan_after_job：若本任务期间有写入被跳过 → 建一个补扫任务并提交
```

- 启动时 `recover_jobs()` 把过期 `running` 租约改回 `queued`，再提交所有 `queued`；lifespan 里每 10 秒的恢复巡查重复这一动作，并调用 `follow_up_rescans()` 处理「任务在 `run_job` 之外结束」而遗留的补扫标记。租约 120 秒，分析阶段有 heartbeat 续租。
- 失败（异常、期间资料被改、租约被抢）只把任务标 `failed`，内容与索引保持原样；快照版本仍可审计；失败收尾同样执行 `rescan_after_job`，不会丢掉补扫。
- 自动入队遇到「该文档已有活动任务且输入不同」时**不阻断用户写入**：跳过本次自动入队并在活动任务上置 `rescan_requested`，等该任务结束补扫；手动 `POST /scan` 遇到同一冲突返回 409。
- 幂等：相同标题+相同文本（按 OCR 规则归一后）的自动任务复用同一 job，不会重复产生建议；手动扫描与补扫总是新任务。

## 规则与风险分级

规则实现都在 `services/curation_rules.py`，只读、有预算：最多 200 个 chunk / 200,000 字符参与分析；重复检查最多 500 份其他 ready 资料、单份最多 2,000,000 字符。超预算写入 `summary.warnings` 并跳过，**不**据此判定整篇重复。

| kind | 触发 | risk | 处理 |
|---|---|---|---|
| `title_normalize` | 标题连续空白折叠后与原文不同 | low | 自动应用；before/after 都落库 |
| `ocr_fix` | 同一行有 `TOP/IP` 或「TOP 协议 + 三次握手/可靠传输/传输控制」上下文，且该行不含数字、`=<>$`、公式命令、结论/定理/证明等字样 | low | 自动应用：新建 chunk、旧 chunk 退休，FTS/字符数同步 |
| `duplicate`（精确） | 全快照文本 SHA-256 与其他资料当前 chunk 全文一致 | low | 自动应用 = 写入持久关联项；两份资料不合并 |
| `duplicate`（相近） | 前 8000 字 `SequenceMatcher ≥ 0.94` 且非精确 | high | pending；接受也只是记录关联 |
| `misfile` | 学科名/描述词面得分 ≥2，且比当前学科高 2 分以上、目标学科不同 | high | pending；接受后改 `subject_id` 并清空章节 |
| `knowledge_map` | 原文包含已有知识点名；或模型返回带逐字引文的候选（≤3 条） | high | pending；接受后建立 `kp_documents` 关联 |
| `split` | 出现选择题/判断题/填空题/计算题/证明题或 `A.` 等题号线索 | high | pending；`confirm=true` 后仅写「已核对」标记与理由（不生成子文档、不改原文），计入报告 |
| `other` | 含 `TOP` 但数字/公式/上下文不足；`$` 或括号不配对；页码存在间隔 | high | pending；`confirm=true` 后仅写标记与理由，不改原文 |

防御性兜底：即使某条建议自带 `risk="low"`，只有 kind 在自动白名单内才自动应用；其余一律降为 `high + pending`。任何一条被用户 accept 前都会重新校验 evidence 里的 `chunk_id` 仍在当前片段中、引文仍逐字存在；不满足返回 409，原状态不变。

模型辅助仅在配置了 `DEEPSEEK_API_KEY` 时启用：单次请求、`max_retries=0`、超时 8 秒、`temperature=0`、只读 8 段、每段 1000 字；输出必须是 `{"points":[{name,chunk_id,quote}]}`，`quote` 必须逐字出现在对应 chunk 里，否则整条丢弃。超时/格式错误/未配置都降级为纯规则，并在 `summary.warnings` 留一条说明。

## 接口契约（均在 `/api` 下）

| 方法与路径 | 参数/返回 | 说明 |
|---|---|---|
| `GET /curation/jobs` | `document_id?`、`status? ∈ queued/running/done/failed`、`limit 1..100=20`、`offset≥0` | `{items,total}`；按 `created_at,id` 倒序；不回传 `input_snapshot/lease_token/auto_key`；含 `rescan_requested` |
| `GET /curation/items` | `document_id?`、`status? ∈ auto_applied/pending/accepted/rejected`、`limit/offset` | `{items,total}`；含 `before/after/evidence/reason/decided_at/rolled_back_at` |
| `POST /curation/scan/{document_id}` | 无 body | 202 + job；文档非 ready 409；活动任务输入相同则返回该任务 202，输入不同 409 |
| `POST /curation/items/{id}/accept` | `confirm=true?` | 200 + item；重复接受幂等 200；已拒绝/已回滚/任务未完成/有活动任务/证据过期 → 409；`split`/`other` 无 `confirm` → 409（状态不变），确认后写 `after.acknowledged/acknowledged_at/note` 并计入报告 |
| `POST /curation/items/{id}/reject` | 无 body | 200 + item；不改内容；之后不能反悔接受（409） |
| `POST /curation/jobs/{id}/rollback` | 无 body | 200 + job；只允许 done 且无活动任务；冲突 409 且整次原子不写；已回滚再调用幂等 200；同时清掉该文档的补扫标记 |
| `POST /curation/gc/retired-chunks` | `document_id?`、`confirm=false`、`limit 1..5000=500` | 默认 dry-run 只报告；`confirm=true` 才删除；返回审计字段 + `deleted_sample/deferred` |
| `GET /curation/gc/runs` | `document_id?`、`limit 1..100=20`、`offset≥0` | `{items,total}`；按时间倒序，dry-run 与删除都留档 |
| `GET /documents/{id}/versions` | `limit 1..200=50`、`offset≥0` | `{items,total}`；只回传元数据（reason/hash/title/chunk_count 等），不回传整份快照 |
| `GET /documents/{id}/versions/{version_id}` | 路径参数 | 单版本完整快照（含 chunks 全文）；版本必须属于该文档与该用户，否则 404 |

用户身份一律取服务端 `default_user_id`，客户端不能指定；跨用户 ID 与不存在 ID 都 404。参数错误 422。所有写接口先取 SQLite `BEGIN IMMEDIATE` 单写者锁再读校验，避免应用与回滚交错。

## 快照、应用与回滚

应用是逐字段校验的原子操作（`curation_changes.apply_item`）：

- `title_normalize`：当前标题必须仍等于 before，否则 409；写 after。
- `ocr_fix`：当前片段必须仍是 before 指向的 chunk 且文本未变；新建 chunk（沿用 ordinal/heading/locator/section/source，`embedding=NULL`），把旧 chunk 写进 `curation_retired_chunks`，旧 FTS 行删除、新 FTS 行插入，更新 `char_count`；item.after 记录新 `chunk_id`。
- `duplicate`：不写文档，只保留 item 作为「已确认关联」的事实。
- `misfile`：当前学科/章节必须仍等于 before；接受后写目标学科、章节置空。
- `knowledge_map`：按用户+学科+精确名称复用或创建知识点，再幂等建立 `kp_documents` 关联。
- `split` / `other`：不调用 `apply_item`，走 `acknowledge_review`：在 `after` 里写 `acknowledged=true`、`acknowledged_at` 与书面 `note`（说明未生成子文档/未改原文的理由），文档内容一字不动。任务 summary 同时给出 `reviewed` 总数与 `reviewed_kinds` 分类计数（curation 报告）。
- 其余 kind：拒绝自动执行，409 提示人工编辑原文后重扫。

回滚（`rollback_job`）在单事务内：

1. 校验 job 已完成、未回滚、该文档没有活动任务。
2. 先写 `before_rollback` 版本快照。
3. 选出该 job 下所有**仍然生效**的 `auto_applied` 与 `accepted` 项（`rolled_back_at IS NULL`），按实际应用时间倒序逐条撤销：
   - 标题恢复 before；OCR 把 before 的旧 chunk 重新设为当前（删除退休标记、重建 FTS、恢复字符数）；
   - 误分类恢复原学科/章节（目标实体已不存在则 409）；
   - 知识点关联删除 `kp_documents` 行（知识点本身保留，避免删掉用户后来补充的内容）；
   - 重复关联、`split`/`other` 的核对标记不产生数据变化，只标回滚。
4. 给每个被撤销项和 job 写 `rolled_back_at`，重算 summary（`reviewed` 随之归零），清掉该文档的补扫标记，一次提交。

任一条撤销冲突（例如用户之后又改了标题/学科、或该 chunk 已被后续重索引退休）→ 整次回滚 409，所有改动保持回滚前状态，不会出现「回滚一半」。重复调用返回同一 job（幂等）。

历史引用不悬空：`chunks` 实体只退休不删；`chat_messages.citations` 保存的是引文快照，`document_versions` 保存整份文本，按 `chunk_id` 的旧引用在 GC 后仍能读回原文（见下）。重索引、OCR 修正、回滚都遵循同一机制；删除文档时其 job/item/version/退休标记随外键级联清理。

## 退休片段清理（GC）

实现：`services/curation_gc.py`，接口 `POST /curation/gc/retired-chunks` 与 `GET /curation/gc/runs`。

- 默认 `confirm=false` 是 **dry-run**：只扫描、只报告 `scanned/reclaimable/protected/reasons/sample`，不删任何片段，但同样写一条 `dry_run=true` 的审计。
- `confirm=true` 才删除。删除前在 `BEGIN IMMEDIATE` 写锁内**重新扫描**，避免扫描与删除之间插进新的引用；单批最多 `limit` 个（默认 500，上限 5000），超出部分记 `deferred` 留给下一批。
- 删除前逐项检查引用，命中任一条件即**保留**：
  1. 该 chunk 被任何 `curation_item` 的 `before/after/evidence` 引用（回滚与证据复核还要读实体）；
  2. 该 chunk 被某个 `document_versions` 快照引用，且快照里**没有**逐字保存同一份文本（历史版本不自包含，删除会破坏审计）。
- 通过检查的片段：删除 `curation_retired_chunks` 标记、删除对应 FTS 行、删除 `chunks` 实体；`document_versions` 快照里的全文仍可审计，版本详情接口照常可读。
- 审计（不可变）：每条 dry-run/删除都写 `curation_gc_runs`，含扫描数、可回收数、删除数、保护数、保护原因计数、保护样本、**被删片段样本**（`deleted_sample`，最多 20 个 id）、`limit` 与 `deferred`。重复调用幂等：没有可回收片段时 `deleted=0`，仍留一条审计。
- `document_id` 可限定单文档；跨用户/不存在的文档 404。候选只取当前用户的退休片段。

## 重索引与补扫

- `index_document` 不再 `DELETE chunks`：写 `reindex` 版本 + 退休旧片段 + 插入新片段，因此重索引本身会触发 `before_flush` 观察器。
- **无活动任务**：重索引提交时自动建治理任务（与导入同一路径）；若解析结果与上一任务的 `auto_key` 完全一致（标题+归一文本+定位都没变），直接复用该任务，不重复建 job。
- **有活动任务且输入不同**：`create_job` 返回 409，自动入队侧把该活动任务 `rescan_requested=true` 后照常提交用户写入，不阻断重索引。
- 活动任务结束时（正常 done / 失败 / 租约被接管后的恢复巡查）调用 `rescan_after_job`：在写锁内确认标记仍存在、文档仍 ready、没有新的活动任务，建一个**手动**补扫任务并提交，然后清掉该文档所有补扫标记。重复调用幂等，同一文档只补一个任务。
- 若任务在 `run_job` 之外结束（进程重启、租约被抢），lifespan 每 10 秒的 `follow_up_rescans()` 巡查兜底；标记持久化在库里，不随进程丢失。
- 回滚会清掉补扫标记：回滚恢复的是治理前原文，补扫会把低风险改动再次自动应用，语义冲突。
- 跳过重索引的保护仍然生效：若重新解析出的内容与某个已完成任务的输入完全一致、且该任务的 OCR 修正仍全部生效，则直接跳过重索引，避免把用户已确认的 OCR 结果静默还原。

## 验证

- pytest 治理相关共 **62 passed**：`tests/test_curation.py`（25）、`test_curation_jobs.py`（8）、`test_curation_rules.py`（11）、`test_curation_governance.py`（18）。覆盖：自动触发与幂等、标题/OCR 真实写入、精确/相近重复、误分类 pending→accept、reject 不可反悔、accept 后整任务回滚（含标题/文本/学科/FTS/chunk 引用/版本）、回滚冲突原子性、租约抢占与恢复、快照失败阻断建任务、用户隔离、非法筛选 422、失败导入不建任务；以及本轮四项残留的幂等/越权 404/dry-run 不删/confirm 生效、版本列表与详情按文档与用户双重匹配、GC 分批 `limit/deferred/审计被删样本`、reindex 内容不变复用任务、活动任务期间重索引后自动补扫、split/other 确认只标记并写入报告。
- 全量 pytest：**2454 passed / 1 warning**（`tests/` 全量，2026-11-13 运行，719 s；工作区当时同时包含其他批次的 S3/S4 改动与新增用例，本轮治理相关新增 4 项，治理合计 62 项全绿）。
- 真实链路（本轮）：临时端口 8012 + `data/study.db` 一致性副本（sqlite3 backup API，源库只读）+ 临时上传目录；启动+健康检查 66 ms，6 项断言全 PASS、总流程 3073 ms：版本列表/详情（total=2、详情含 chunks、幂等、跨用户 404×2）→ 文本导入后覆盖原文再 reindex 自动入队（732 ms，2 个旧片段退休）→ GC dry-run（reclaimable=2、库内容不变）→ GC confirm（删除 2、重复调用 deleted=0、审计 3 条、GC 后版本详情仍可读第一代正文、跨用户 404）→ split accept（无 confirm 409；confirm=true 只写标记+理由；报告 reviewed=1、reviewed_kinds={"split":1}）。证据见 `docs/audit/curation-governance-8012.txt` 与同名 `.json`。
- 既有验证（上一批）：`docs/audit/curation-e2e-8011.txt`（8011 端口 32/32 断言，导入→自动 job→accept→rollback 全链路）。
- 测试隔离说明：pytest 的 `lazy_curation` fixture 把自动入队替换为「显式 `drain_tasks` 才执行」，避免后台线程污染与治理无关的查询计数断言；真实线程池调度由 8011/8012 端到端覆盖。

## 已知限制 / 待决策

1. `split`、`other` 的确认只是「已核对」标记：rules 没有拆分边界与子文档正文，生成子文档会凭空发明结构，因此真实拆分仍需人工编辑原文后重扫；标记与理由已进报告，前端也还没有治理页面（本批只做后端）。
2. GC 是显式批处理：默认 dry-run，不自动定期清理；单批受 `limit` 限制，剩余部分下次再跑；`curation_gc_runs` 审计行目前无保留期策略。
3. GC 的保护口径是「curation item 引用 + 历史版本引用」。聊天引文存的是引文快照（`chat_messages.citations` 含 quote），删除实体不会让页面悬空，但按 `chunk_id` 回查实体将不可用。
4. 自动 OCR 修正的新 chunk `embedding=NULL`，向量检索暂时少这一段，FTS 仍可命中；下次重索引/摘要可重建。
5. 回滚只撤销 `auto_applied`/`accepted`；`rejected` 与 `pending` 不处理，`pending` 在回滚后也不能再接受。用户后来手工改回 before 状态时，misfile/知识点撤销按幂等处理，标题/OCR 仍按冲突 409 处理。
6. accept 创建的知识点在回滚时只解除关联、不删除；若用户希望删除候选知识点需走知识点接口。
7. 重复检测是预算内的精确 hash + 前缀相似度，不是语义去重；超过 2MB/500 份只给 warning，不会误报为精确重复。
8. 模型辅助失败一律降级规则，不阻塞导入；模型建议本身不是事实，必须用户 accept 且逐字引文校验通过。
9. 写锁优化只对 SQLite 实现（`BEGIN IMMEDIATE`）；其他数据库未验证，按默认隔离级别提交。
10. 补扫动作由任务收尾或恢复巡查（lifespan 每 10 秒）驱动；若进程在这之间被强杀，标记仍在库里，下次启动 `recover_jobs()` 后会补上，不会丢任务。
