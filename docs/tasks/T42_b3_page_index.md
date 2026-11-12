# T42 / B3：页级索引与五步课骨架施工单

> 状态：待实施；本文件只定义施工合同，不表示功能已完成。2026-11-12。
> 依据：`docs/audit/plugin-adoption-plan.md` 的协商结论优先于 `learning-model-borrow.md` 的早期设想。

## 1. 现状与实施边界

- 已只读核对 `srs.py`、`knowledge.py`、`router_learning.py`（无 services/learning.py）及 `models.py`。
- 现有 `chunks` 有 `document_id/ordinal/text/locator/source`，没有页级知识点索引；`parse_pdf()` 用 `p.N` 表示物理页，但跳过空文本页。
- 已有 PDF 质量检查和局部 OCR（`parsing.py/pdf_quality.py`），应复用，禁止对所有页无差别 OCR。
- `course_lessons` 有 `order_index/objectives/status`，没有显式前置图；与 T41 共用课程可达课时与六档能力筛选函数。
- `lecture_blocks` 缓存正文与题目；当前工作区 `teaching.py` 已有缓存 checkpoint 校验，实施前复核并保留，不能按旧审计认定仍缺失。
- 会话 `TeachingSession.rubric` 冻结题库，既有七阶段各两题共14题；`SessionTurn.payload` 存渐进交互。
- `LearningEvent.detail` 可回链 `BlockAttempt`；未判分 attempt.correct=False 不等于判错；checkpoint/填步不能冒充独立正确证据。
- 依赖门槛：B1六档与证据门禁须先集成验收；models出现六档字段不代表服务全链路已完成，禁止靠旧五档规则排变式。
- 执行顺序：索引模型与生成→抽核发布→页定位与 T41 接线→骨架生成→会话呈现→回归验收。
- 未来修改边界：后端 models/db/schemas、文档/教学/session 路由与 services、对应测试；前端仅资料预览和现有教学会话组件。
- models/db/schemas、课程可达规则与 T41 串行接线；标注执行者只写批次数据，禁止改共享代码。
- 本次不改代码、不 git commit；未来实施也不得擅自重启8000、覆盖未提交改动或提交。

## 2. 数据合同（拟新增）

| 表/字段 | 类型及规则 |
|---|---|
| `document_pages` | 每个 PDF 物理页一行，含空页；id UUID、user_id、document_id FK CASCADE、page_no int≥1；UNIQUE(document_id,page_no) |
| 页元数据 | `printed_label:str|null`（如 iv、12）、`text:text`、`extraction:text|ocr|blank|failed`、`warnings:list[str]`、`file_hash:str`、`version:int` |
| `page_index` 核心 | id UUID、user_id、`document_id` FK CASCADE、`page_no` int≥1、`point_id` FK knowledge_points CASCADE、`kind`、`note:text` |
| 索引约束 | 复合 FK(document_id,page_no)→document_pages；UNIQUE(document_id,page_no,point_id,kind)，允许一页多知识点/多用途 |
| `kind` 枚举 | `prerequisite|explanation|worked_example|fill_step|practice|variant|mixed|answer`；答案页不得作为学生练习页 |
| 索引追溯 | `chunk_ids:list[str]`、`confidence:float[0,1]`、`origin:auto|manual`、`batch_id`、`review_status:draft|approved|rejected`、`version:int`、时间戳 |
| `page_index_batches` | id、user_id、document_id、file_hash、from_page、to_page、model_version、seed、sample_pages JSON、audit JSON、status:draft|approved|rejected、时间戳 |

- 查询索引：page_index(user_id,point_id,review_status,document_id,page_no)；文档页范围由上述唯一键覆盖。
- 所有关联必须同用户、同学科；point 合并时同步迁移 page_index 并按唯一键合并，保留人工修订与审核追溯。
- `page_no` 始终从1起，封面/空白页均占号；`printed_label` 只显示，不参与跳转，不推断统一偏移。
- 页数从原 PDF 得到，禁止按提取出的非空页序号重排；非 PDF 本批仍用 chunk locator，不伪造物理页。
- 文件替换使旧 file_hash 批次失效；重分 chunk 后旧 chunk_ids 失效并重绑，禁止返回悬空来源。

## 3. 生成与人工抽核流程

1. 仅处理近期课程要用的 PDF/教辅区间，按物理页读取文本与标题；每批≤30页，记录文件哈希、模型版本与随机种子。
2. 枚举完整页清单；复用现有质量警告，空文本且有图像、未知PUA、缺数学符号或破碎行的页进入弱页队列。
3. 弱页复用本地 OCR，保留文本层与恢复来源；公式/答案歧义仍标 failed，转人工，禁止凭模型补造公式。
4. 空白页标 blank；目录/过渡页保留清单且允许零条 point 映射，不能为凑覆盖率强配知识点。
5. LLM按标题连续区间生成候选 `{from_page,to_page,point_id,kind,note,confidence}`，point_id只允许现有同学科ID。
6. 服务端校验页范围并展开为逐页 page_index draft；note说明对应内容，不把一个区间无条件复制到跨章页。
7. 人工100%检查：OCR页、failed页、confidence<0.85页、章节交界页、每段首尾页、练习与答案交界页。
8. 对其余页按固定seed随机抽 `max(3,ceil(N×20%))` 页（N不足3全检），分层覆盖每种kind与每个知识点，重叠样本只计一次。
9. 对照原页图像核对物理页/印刷标签、知识点、kind、公式、来源定位；人工检查单位为页，并检查该页全部映射。
10. 出现任一错页、错知识点、答案误作题目或公式语义错误，本批升级100%全检；修正后复检问题页与相邻页。
11. 发布门禁：应核页全部通过、致命问题为0；保存样本、检查人、逐页结论、修订前后值；通过才原子置approved。
12. 断点重跑复用 `(file_hash,range,model_version)` 草稿；人工approved条目不得被自动覆盖，需显式带version修订。

## 4. 索引接口（均为拟新增，路径含实际 `/api` 前缀）

- `POST /api/documents/{id}/page-index/generate`：`{from_page:int,to_page:int}`，同步处理单批，200返回 `{batch_id,status:"draft",pages_total,weak_pages,failed_pages,sample_pages,items}`；超30页422。
- `GET /api/documents/{id}/pages?point_id=&kind=&from_page=1&to_page=&offset=0&limit=100`。
- `GET /api/points/{id}/pages?kind=&offset=0&limit=100`：此为拟新增别名入口，复用现有知识点授权，不能假设已有 `/points` router。
- 两个GET默认仅approved，返回 `{items,total}`；items元素 `{id,document_id,page_no,printed_label,point_id,kind,note,chunk_ids,version,preview_url}`。
- `preview_url` 指向已鉴权的 `/api/documents/{id}/raw#page=N`；前端“打开第N页”用物理page_no定位，附“印刷页X”辅助显示。
- `PATCH /api/documents/{id}/page-index/{entry_id}`：`{version,point_id,kind,note,printed_label?}`，200返回更新项；标签更新写document_pages。
- `POST /api/documents/{id}/page-index/{batch_id}/review`：`{decision:"approve"|"reject",checks:[{page_no,passed,note}],reviewer_note}`；服务端重算应核集合，禁止漏检发布。
- 错误：404文档/知识点不存在或非本人；422页越界/非PDF/非法枚举/跨学科；409版本冲突、待修错误或抽核不全；503生成失败，不发布部分结果。
- T41适配：索引 `document_id` 映射任务 `source.doc_id`，来源 `{doc_id,chunk_id?,page_no?}` 至少一项定位；有物理页优先填page_no，不能拿printed_label代替。
- 仅approved且文件哈希有效的页参与任务来源；缺索引退回已验证chunk，绝不猜页；返回题目范围时排除answer kind。

## 5. 五步骨架与会话合同（拟新增）

| 顺序 / step | 必备内容与现有阶段映射 |
|---|---|
| 1 `prerequisite_boundary` | 前置知识、适用条件、失效反例；diagnose先验证前置，teach先呈现边界 |
| 2 `worked_example` | 完整例题每步含 `action/reason`，理由必须指明依据；teach内第二个内容步骤 |
| 3 `fill_step` | 同构题只留关键一步，提交后才给理由；映射checkpoint |
| 4 `independent_variant` | 改条件的未见变式，要求独立说明理由；映射practice |
| 5 `cross_unit_mixed` | 至少两个已学单元、列出point_ids与组合理由；映射variant |

- `depth=deep` 骨架五项齐全；每项 `{step,order,title,source:{doc_id,chunk_id?,page_no?},point_ids,content_md,question_ids,availability,blocked_reason}`。
- `availability=ready|deferred`；低档、未校准或前置未满足时变式/混合保留教师端骨架占位但不向学生发题，待条件满足才生成并冻结新题库。
- 共用T41六档筛选：没接触/见过仅基础与跟做；能跟做仅填步与基础独立验证；能独立做起开放变式；混合要求各知识点均达能独立做且课程前置可达。
- 不把七阶段换成五阶段：summarize仍归纳，retest仍按原会话复测语义；每日SRS到期复习与此分开。
- 新rubric版本 `teaching-session/b3-v1` 保存五步内容、来源快照、当前step游标、可达阶段队列与冻结题库；旧版本仍走旧七阶段控制器，禁止热改进行中会话。
- 只为可达阶段冻结题库，每阶段保留两道不同情境验证题；新版本校验按可达阶段计数，不再无条件要求14道。
- teach的边界/例题作为独立内容turn渐进给出；例题与后续验证题必须不同，题面隔离检查覆盖完整公开例题，禁止提前泄露验证答案/锚点。
- `POST /api/teaching/sessions` 保留必填 `{subject_id:string,block_id:string}`，拟可选新增 `{depth:"deep"}`，默认保持兼容；返回增补 `{skeleton_version,step,content,blocked_steps}`，只返回当前可公开内容。
- 拟新增 `POST /api/teaching/sessions/{id}/advance`：`{expected_version:int}`，配Idempotency-Key；仅推进无需作答的内容step，不接受客户端指定跳到某步。
- 原answer接口继续只收 `{answer,hint_level_used?,idempotency_key?}`；服务端判定推进，响应增补 `{step,content?,next_question?,deferred_steps}`。
- GET/resume重建当前step与已公开内容，返回同一question_id；并发版本409，跨用户404，非内容step的advance409；同key同body重试不新增turn。
- unknown不推进；错答走error_remedy；看答案/提示后只给新验证题，不给独立证据；deferred也不授掌握度或标记已学会。
- checkpoint优先填步和变式，至少各1个（可执行时），字段 `{id,step,after_paragraph,question_id,prompt}`；解析答案仅服务端保存。
- normalize/validate覆盖新生成、缓存命中和恢复；after_paragraph必须在对应step正文范围且不在代码围栏；同版本同内容checkpoint ID稳定。
- lecture缓存加`skeleton_version`与来源哈希；旧缓存不能假装五步齐全，验证失败重生成或返回明确降级状态，禁止把模板补齐算验收通过。
- 展示仅扩展当前教学会话与资料预览，不新开“五步课管理”页；来源点击与任务来源共用页定位组件。

## 6. 迁移与回退

- 按现有 `db.py` 初始化/幂等补列机制新增表和索引；先在数据库副本迁移，前后核对文档/chunk/会话/作答数量及外键。
- 历史locator只有可验证 `p.N` 才候选映射；物理总页与空页清单须回源PDF补齐，段落号/印刷页号不能自动转换。
- 不批量扫描全部材料：先迁一份文本PDF、一份扫描/混合PDF、含封面空页与印刷偏移的样本，审核后逐课程扩展。
- 旧缓存和旧rubric保留原版本，不改历史turn、事件、attempt；新功能开关关闭时恢复原来源与原会话流程。
- 回退保留新增表/审核流水，只停新读写；禁止删除原资料、伪造独立证据或覆盖人工标注。

## 7. 测试与可执行验收（未来实施者必须完成）

- 新增 `tests/test_b3_page_index.py`：封面/空页/罗马印刷页不偏移；一页多点；区间展开幂等；越界、跨用户、跨学科、版本竞争拒绝。
- 测索引重建原子回滚、人工标注不覆盖、文件替换失效、point合并迁移；文本优页不调用OCR，弱页失败不发布假文字。
- 固定seed验证20%抽核与100%必核集合；漏核409；任一严重错误升级全检，未修完不能approve。
- 新增 `tests/test_b3_five_steps.py`：五步顺序/逐步理由/来源完整；低档deferred不发变式；混合不足两个合格单元不发题。
- 测新旧rubric并存、内容advance不能跳检查点、并发409、幂等重试、断点恢复、提示/揭示隔离；公开例题不泄露验证答案。
- 测缓存命中与新生成同样拒绝代码段checkpoint；ID稳定；旧缓存缺骨架需重生；降级结果不得当正常五步课。
- 仓库根运行 `.\.venv\Scripts\python.exe -m pytest tests/test_b3_page_index.py tests/test_b3_five_steps.py tests/test_session_machine.py tests/test_teaching_v2.py -q`。
- 再运行 `.\.venv\Scripts\python.exe -m pytest -q`；前端执行 `npm --prefix frontend run build`，记录通过/失败数及已有失败，不得宣称未运行项通过。
- 真实链路：上传含封面+空白+印刷页偏移PDF→生成区间→按清单抽核→批准→知识点/每日任务跳物理第N页；原页内容与point/kind一致。
- 用高档deep会话逐步完成五项，填步/变式才出现检查点；刷新与resume定位一致，记录每步API与数据库关联。
- 用低档用户验证后两步被延期且课程顺序未绕过；截图保存五步渐进、跳页定位、延期说明，并附审核批次导出与测试日志。
- 完成标准：上述自动化与真实链路均通过，审核问题为0；Lead验收后再更新STATUS；本施工单交付不授权实现或提交。

