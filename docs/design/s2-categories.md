# S2 分类树：资域接口与迁移协议

本次只新增分类树、分类归属与可逆迁移接口。`subjects`、`chapters` 及原有外键 ID 原样保留，迁移只写新增 `subjects.category_id`；分类 CRUD 不写学科/章节名称等旧字段。旧 subjects/chapters 业务写接口继续兼容。“旧结构永久只读”目前仅落实到分类与迁移入口；是否需要封禁现有业务写接口，已向用户提出澄清，仍待确认。

旧 `subjects` / `chapters` 作为分类层级来源标为 **legacy / deprecated**，保留其全部字段和原 ID 映射，分类迁移永久不改写这些旧字段。`chapters.subject_id`、文档/课程的现有关联仍有效，`courses.subject_id` 继续表示课程所属学科；deprecated 不代表删除字段或停用这些外键。上述业务写接口尚未封禁，这是当前与“全局永久只读”解释的明确差异。

所有接口位于 `/api/categories`，归属资域。用户从服务端 `default_user_id` 取得，客户端不能指定用户。跨用户 ID 与不存在 ID 均返回 404。参数错误 422、名称/结构/回滚冲突 409、总量限制 413。分类写入仅支持 SQLite；其他数据库返回 503，避免在缺少等价串行机制时提供不安全写入。

## 存储与升级

- `categories(id,user_id,parent_id,name,sort,note,created_at,updated_at)` 使用邻接表。`parent_id` 外键 RESTRICT，`note` 可空，根节点为 NULL。
- `subjects.category_id` 外键指向分类，删除时 SET NULL；业务 force 删除会先显式上移归属。
- `category_migrations` 保存用户、规范化 proposal SHA256、状态和 JSON 快照；每用户每 proposal 唯一。
- `init_db()` 注册独立 `category_models.py` 元数据，create_all 建新表，按现有风格幂等增加旧表列与索引。S2 列/索引升级失败阻止启动，不重建 subjects/chapters，不猜测性回填。
- 独立错题迁移 CLI 显式注册新分类元数据，保证离线 create_all 可解析 Subject 外键。
- 全部分类写请求在任何读取前 `BEGIN IMMEDIATE`，序列化防环、同级重名与迁移重放检查；数据库另有根与非根名称唯一索引。名称 trim 后比较 Python Unicode casefold，同级重名拒绝，不自动改名或合并。

## 树、CRUD 与归类

`GET /tree?parent_id=&depth=2&include_counts=false&offset=0&limit=100&max_nodes=500`

`parent_id` 省略时返回根分页；传分类 ID 返回其直接子节点分页。`depth` 相对本次返回节点计层，1 只返回当前层。按 sort、created_at、id 稳定排序。响应：

```json
{
  "items": [], "total": 0, "offset": 0, "limit": 100,
  "has_more": false, "next_offset": 0, "node_count": 0,
  "truncated": false, "unassigned_subject_count": null
}
```

节点含 id/parent_id/name/sort/note/created_at/updated_at、children、has_children、children_truncated。深度或总节点预算导致隐藏子节点时 children_truncated=true；用 parent_id 懒加载。根分页 next_offset 只推进实际返回的根，避免节点预算跳过根节点。深度、节点预算外的子树计数仍完整。

include_counts=true 增加 direct_subject_count、subject_count、doc_count/document_count（等价）、course_count。后三者均包括所有子孙；文档/课程通过现有 subject_id 归属计算，双重校验对象与学科 owner。未关联学科的资料/课程不推定归类。响应不内嵌学科数组，避免小节点预算下无界展开；未分类学科仅返回数量。

配置环境变量：`CATEGORY_MAX_DEPTH=12`（1..100）、`CATEGORY_MAX_NODES=1000`（1..10000）、`CATEGORY_MAX_TOTAL=10000`（1..100000）。API depth/max_nodes 超过运行配置返回 422。完整树读取受总量限制，树结构异常拒绝；单次输出受节点预算限制。

| 方法与路径 | body/参数 | 行为 |
|---|---|---|
| POST 空路径 | `{name,parent_id:null,sort:0,note:null}` | 新建，检查深度与同级名称 |
| PATCH /{id} | 可选 `{name,sort,note}` | note:null 清空；name/sort 不能显式 null |
| POST /{id}/move | `{parent_id:null,sort?:0}` | 根/父节点变更，拒绝自己、子孙及整棵子树超深 |
| DELETE /{id} | `force=false` | 有直接子分类或学科时 409 |
| DELETE /{id} | `force=true` | 子分类与学科上移到被删节点父级，根的学科变未分类 |
| POST /assign | `{subject_id,category_id:null}` | 单学科归属或解除归属 |
| POST /assign | `{subject_ids:[],category_id:null}` | 额外批量形式，最多1000，原子校验全部用户归属 |

force 发现上移后的同级重名，整次 409，保留原树及学科归属，不静默重命名/合并；异常跨用户入边同样阻止删除。`GET /api/subjects` 兼容增加 category_id 输出、offset 分页、category_id 分类筛选及 uncategorized=true；后二者互斥，筛选分类也先校验 owner。列表保持原默认最多100条。

## 用户确认的迁移

`POST /migration/preview` 无需 body，严格只读，不存 proposal、不存快照、不回填学科。根据未归类学科名建议根分类，课程名建议子分类，文档数量/标题作为证据；置信度是规则依据强弱，非校准概率（学科关联0.95、课程标题0.65）。既有同名根跳过并给 warning。预览只读取有界候选学科、SQL 聚合计数，以及每学科最多10条课程和资料标题；输出节点受1000与剩余分类容量双重限制。超量、未关联记录等情况通过 warnings 保留人工决策。

```json
{
  "proposal": {
    "version": 1, "revision": "每次只在内存生成的新UUID",
    "nodes": [
      {"key":"math","parent_key":null,"name":"数学","sort":0,
       "note":null,"confidence":0.95,"evidence":[]}
    ],
    "assignments": [
      {"subject_id":"既有学科ID","category_key":"math","expected_category_id":null}
    ]
  },
  "warnings": []
}
```

用户可编辑 proposal 后 `POST /migration/apply {proposal}`。客户端节点 key 只在本次 proposal 内标识，不作为数据库 ID，不接受外部已有分类 parent_id 或 owner。未知顶层/节点字段拒绝。evidence 仅是说明，不授权任何数据写入。全部 subject_id 与非空 expected_category_id 重新校验当前用户，当前归属不符 expected 时 409；拒绝重复映射、重名、缺失父节点、循环及超深。

节点按父先子后落库，生成全新 UUID；只更新确认的学科 category_id，并同时保存 before/after 归属、生成分类的完整字段与时间戳、key→ID 及旧 subject/chapter ID 清单。校验、分类、映射和快照共用单个事务，任一失败全部撤销。

成功响应 `{migration_id,status:"applied",idempotent:false,category_ids:{key:id}}`。同一用户规范化后的完整 proposal（含 revision）重放返回相同 migration_id 和 idempotent:true，不重复新建。某方案回滚后重放旧 proposal 返回409；再次预览产生新 revision，可重新确认和 apply。无 revision 的手工 proposal 也接受，但回滚后需自行提供新 revision 才构成新的确认。

## 回滚与后续编辑保护

`POST /migration/rollback` 可不带 body：选择当前用户最近一个 applied 快照；也可传 `{migration_id}` 精确定位。显式已回滚快照返回 idempotent:true。快照永久保留，不清除历史。

回滚先逐项检查，以下任一情况409且不写入：

- 生成的分类缺失、改名、改备注、移动、排序变化或时间戳变化。
- 任意后加分类指向生成分类（包括异常跨用户入边）。
- 后加学科归入生成分类，或原迁移学科删除、用户变化、category_id 已变。
- 需要恢复的原分类已删除或失去当前用户归属。

通过后只反向恢复快照中的 subject.category_id，再按叶先根后删除生成分类，快照标记 rolled_back。学科改名、旧章节内容编辑等继续保留，因为反向操作从不写这些字段。迁移后有结构/归属编辑时没有强制覆盖式回滚；用户需人工处理冲突或保留当前树。检测基于当前状态与分类时间戳，学科归属改走又改回的历史不单独追踪，但当前有效数据不会被静默丢弃。

预览不会自动使用真实在线模型，不调用网络。本批未自动执行真实数据迁移、没有修改运行中8000服务、没有提交。

## 验收（2026-11-12）

- 专项：`.venv\Scripts\python.exe -m pytest tests/test_categories.py -q`，49 passed。
- 完整：根目录 `.venv\Scripts\python.exe scripts/quality_gate.py`，OVERALL PASS / exit=0；pytest 2335 passed，1条Starlette依赖弃用警告，562.63秒。Ruff、TypeScript、行数PASS；ESLint缺配置，明确SKIP。
- 架构：`.venv\Scripts\python.exe scripts/check_architecture.py`，94/94，0 errors。
- 独立静态复审无阻塞；`git diff --check` 通过。完整门禁记录见 `docs/audit/s2-quality-gate.txt`。

完整验收结束后检测到本批执行者之外的并行前端变更。随后快速门禁实际为FAIL：`frontend/src/api/client.ts` 1299>1275、`frontend/src/api/types.ts` 1444>1411，超过存量行数预算；Ruff/TypeScript仍PASS。未修改这些前端文件、未抬高豁免、未重复未受影响的后端全量测试。当前工作区不能宣称完整门禁PASS，详情见 `docs/audit/s2-final-fast-gate.txt`。
