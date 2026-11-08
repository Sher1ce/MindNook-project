# T33 —— S1.5 多篇论文对比与综述笔记

状态：待实施施工单；本次仅编写文档，不改代码、不 git commit。
依据：`docs/ROADMAP.md` S1.5 P3/P4；结构参照 T32；承接已实现的论文分析 MVP。
目标：2–5 篇论文 → 六字段对齐表 → 带引用综述 → 用户确认保存为学科笔记 → 可检索复用。
后续实施范围：backend/、frontend/src/、tests/；不扩展课程生成、账号系统或自动文献检索。

## 一、现有能力与输入边界

- 已有 `POST /api/papers/analyze`，请求 `{document_id}` 或 `{url}`（二选一）。
- 已有 `GET /api/papers/{analysis_id}`、`POST /api/papers/{analysis_id}/questions`，保持兼容。
- `PaperAnalysisOut` 含 id、document_id、title、source_url、subject_id、analysis、warnings、quiz_id、created_at。
- analysis 含 research_question、methods、data_and_experiments、main_findings、limitations 等；没有独立 metrics 字段。
- 输入允许 analysis_id 与 URL 混选；URL 先解析为当前用户已有分析，否则调用已有 analyze，成功后才能对比。
- URL 分析沿用现有下载安全检查、解析限制及超时；不得由对比接口另建无约束下载逻辑。
- 本地未分析资料先调用 analyze；不可将 document_id 当 analysis_id 使用。
- 按 document_id 去重；无 document_id 时按规范化 source_url 去重（去片段、主机名小写，保留版本与查询参数）。
- 重复来源返回 422，不静默丢弃；解析前后均校验 2–5 篇不同论文；正文已删除/未 ready 时拒绝并提示重新导入。

## 二、数据与处理流程

新增 `paper_comparisons`（启动迁移）：
```text
id, user_id, title, subject_id(nullable), source_analysis_ids(JSON 有序数组),
result(JSON，完整 CompareOut 快照但不含自身 id/created_at/note_document_id),
note_document_id(nullable FK documents.id, ON DELETE SET NULL), created_at
```
- 保留论文标题、来源 URL、分析内容版本快照和证据摘录；原论文删除后仍能查看/导出历史结果，并标记来源不可用。
- 所有分析、文档、学科、对比和笔记均校验当前用户归属；越权资源统一 404。
- 流程：校验/解析来源 → 固定顺序与引用编号 → 分篇抽取六字段 → 对齐 → 生成综述 → 校验 → 落库。
- 映射：research_question → 研究问题；methods → 方法；data_and_experiments 拆为数据和指标；
  main_findings → 结论；limitations → 局限。指标必须保留数据集/划分、任务、单位、方向和实验设置。
- 每格携带原文证据；已有解读只是抽取线索，不视为原文证据。回读关联 Chunk，校验 quote 确实存在。
- 缺失写“原文未说明”；仅摘要/片段的结论标注覆盖范围；作者陈述与据资料推断分开。
- 不同任务、数据集或实验条件的数值不得直接排名；在对应指标格标记不可直接比较及原因。
- 生成失败、格式或引用校验失败不得写入对比/笔记；URL 阶段已成功入库的原资料与单篇分析保留供重试。

## 三、接口契约（以下为新增设计，路径均含 /api）

### 1. 候选与生成

`GET /api/papers?document_ids=d1&document_ids=d2&limit=100&offset=0`
- document_ids 可省略；limit 1–100，offset ≥0；按 created_at DESC、id DESC 排序。
- 200：`{items: PaperAnalysisOut[], total: int}`；仅当前用户，total 为过滤后的总数。
- 同一资料有多份分析时前端默认最新一份，允许查看选定版本。

`POST /api/papers/compare`（同步 JSON，非 SSE）
```json
{
  "sources": [{"analysis_id": "a1"}, {"url": "https://example.org/paper.pdf"}],
  "subject_id": "s1",
  "title": "两类方法对比"
}
```
- sources 必填，长度 2–5；每项 analysis_id/url 严格二选一且非空；URL 限 HTTP(S)、最长 4000 字符。
- subject_id 可省略/为 null，仅作为目标学科，不修改原资料；title 可省略，非空时最长 200 字符。
- 201：完整 `CompareOut`；省略 title 时服务端生成标题。
- 新增静态 `/compare` 路由须置于 `/{analysis_id}` 之前，避免 GET 候选等路由被动态参数吞掉。

### 2. 结果结构

```text
CompareOut = {
  id: string, title: string, subject_id: string|null, created_at: UTC ISO8601,
  papers: PaperRef[2..5], rows: CompareRow[6],
  review: {differences: Claim[], consensus: Claim[], applicability: Claim[]},
  review_md: string, warnings: string[], note_document_id: string|null
}
PaperRef = {
  ref_no: int, analysis_id: string, document_id: string|null,
  title: string, source_url: string, source_available: bool, warnings: string[]
}
CompareRow = {key: FieldKey, label: string, cells: Cell[2..5]}
FieldKey = research_question | methods | data | metrics | conclusions | limitations
Cell = {
  ref_no: int, text: string, status: reported|missing|inferred,
  comparability: comparable|not_comparable|unknown, reason: string|null,
  evidence: Evidence[]
}
Evidence = {ref_no: int, locator: string, quote: string}
Claim = {text: string, ref_nos: int[], evidence: Evidence[], kind: reported|inferred}
```
- rows 固定上述六行顺序；每行 cells 与 papers 顺序一致；ref_no 按请求解析后的顺序从 1 连续编号。
- reported/inferred 格至少一条原文证据；missing 格 text 固定“原文未说明”、evidence=[]。
- not_comparable/unknown 必须给 reason；普通非数值字段 comparability 默认 unknown，并说明比较依据不足。
- Claim 的 ref_nos 非空且唯一，evidence 覆盖所引论文；共识/差异至少引用两篇；无证据则对应数组为空并给 warnings。
- applicability 是基于证据的适用场景推断，kind=inferred；不得宣称论文实际验证了未报告场景。
- review_md 由服务端根据 review 和 papers 渲染，含差异、共识、适用场景、参考文献四节；空节写“证据不足”。
- `[1]` 等编号由服务端生成；模型只返回结构化引用，禁止自行编排编号或输出未知 ref_no。

### 3. 查询、存笔记与导出

| 方法 | 路径 | 请求 | 成功响应 |
|---|---|---|---|
| GET | `/api/papers/comparisons/{id}` | 无 | 200 CompareOut（重新计算 source_available） |
| POST | `/api/papers/comparisons/{id}/note` | `{subject_id: string, title?: string}` | 200 `{comparison_id, note_document_id, subject_id}` |
| GET | `/api/papers/comparisons/{id}/export?format=md` | format 仅 md/csv | 200 附件字节流 |

- note 的 subject_id 必填且存在；title 规则同生成接口，默认对比标题；保存必须由用户点击确认。
- 笔记复用现有文本资料能力：Document(source_type=text、subject_id、tags 含“论文综述”) + 原始文本 + Chunk 索引。
- 正文包含六行对比表、review_md、引用目录和 warnings；每个引用保留标题、source_url、analysis_id、原文定位。
- 保存成功须 ready 且可由学科资料查询、问答检索；索引/文件失败清理临时产物，回滚笔记与关联。
- 同一用户同一对比并发/重复保存仅生成一个笔记（事务锁或条件更新）；重复请求返回既有笔记。
- 已保存时不同 subject_id/title 返回 409，需通过既有资料编辑流程调整；原笔记被删除后允许重新保存。
- Markdown 导出含表格、综述、来源与警告；CSV 每行一个字段、每篇一列，附来源/警告记录，不含综述正文。
- MIME 分别 text/markdown、text/csv，均 UTF-8；Content-Disposition: attachment，提供安全文件名。
- CSV 正确转义引号/逗号/换行，并防公式注入；两种导出均读取同一快照，引用编号与页面一致。
- 错误统一 `{detail: 中文说明}`：422 参数/重复来源/正文不足，404 不存在或越权，409 保存冲突，
  502 下载/模型/输出校验失败，503 模型未配置或服务繁忙，504 超时；不暴露其他用户信息。

## 四、前端施工

- 资料库增加多选框与“对比论文”操作；选 2–5 篇且完成分析才启用，显示禁用原因与已选计数。
- 对比确认面板支持添加 URL、删除/重排来源，展示分析版本、标题及现有 warnings；缺少分析可先分析再继续。
- 请求中禁用重复提交，显示“准备论文/生成对比”加载提示；同步接口不展示虚构的百分比进度。
- 成功进入 `/papers/compare/{id}`；刷新通过详情接口恢复；失败保留选择并支持重试。
- 结果页：六行对比表 + 差异/共识/适用场景综述 + 引用目录 + 警告；缺失、推断、不可比状态明确可见。
- 引用点击可定位证据并打开原文；原文删除后展示不可用状态，保留快照摘录，不跳转到无权限资料。
- “保存为学科笔记”先选择目标学科/编辑标题，再确认保存；成功提供笔记链接，重复点击不新增。
- 导出 Markdown/CSV；复用现有 token、Markdown/KaTeX；窄屏表格横向滚动，键盘能操作多选及引用。

## 五、测试与可执行验收

新增 `tests/test_paper_compare.py`（FakeLLM/下载桩，无外网）与 `tests/frontend_paper_compare.cjs`。

| 场景/操作 | 必须断言 |
|---|---|
| 用 2 篇、5 篇 ready 分析分别 POST compare，再 GET 详情 | 201/200；六行、每行 2/5 格；顺序稳定；刷新一致 |
| 输入 1/6 篇、空来源、双字段来源、重复 ID、同资料不同分析、URL/ID 指向同资料 | 422，无新增对比 |
| URL 命中已有分析/首次 URL/中途失败 | 命中不重复调用分析；首次可生成；失败无对比/笔记，已成功单篇保留 |
| 原文缺指标、仅摘要、模型编造 quote/未知引用 | 缺失明确、覆盖范围警告；非法证据/引用拒绝落库 |
| 两篇相同指标但不同数据集/划分/单位 | metrics 标记 not_comparable 及原因；综述不直接判优 |
| 生成差异、共识和适用场景 | 断言引用覆盖、编号无悬空、场景为推断；空共识显示证据不足 |
| 并发保存两次、指定不同学科、模拟索引失败 | 一个 ready 笔记；冲突 409；失败不留半成品或错误关联 |
| 保存后按学科查资料并用检索桩查询关键术语 | 笔记归属正确，命中其 Chunk，正文包含来源与定位 |
| 其他用户访问候选/详情/保存/导出及提交外用户分析/学科 | 列表无泄漏；资源访问/提交均 404 |
| 生成超时、模型异常、资源耗尽、原文在生成中删除 | 对应错误码/中文提示；不落对比/笔记，无后台迟到写库 |
| 删除原论文后 GET/导出；删除笔记后重存 | 历史快照可读、来源不可用；重存得到一个新 ready 笔记 |
| md/csv 导出（含管道符、引号、换行和 = 开头文本） | 正确解析；CSV 无公式执行；来源编号与结果相同 |
| 浏览器：资料库多选→对比→刷新→存笔记→导出 | 全链路可用；重复提交受控；失败重试保留输入；窄屏无按钮遮挡 |

运行：`python -m pytest tests/test_paper_compare.py tests/test_papers.py`；
启动本地前后端后运行 `node tests/frontend_paper_compare.cjs`（沿用现有浏览器测试环境）。
交付门槛：上述断言全部通过，再运行现有后端完整测试集 `python -m pytest`，无新增回归；记录实际命令与结果。
人工用 3 篇真实论文核查六字段、至少一项不可比指标、全部综述引用及导出，提供结果页与笔记截图。

## 六、依赖与风险控制

- 依赖：PaperAnalysis/Chunk、现有安全下载与单篇分析、LLM JSON、文本资料入库/索引、学科归属及前端资料库。
- 长上下文：分篇抽取再合成；每篇最多 12000 输入字符，合成最多 24000 输入字符且不超过模型可用 token 窗口。
  为输出预留 6000 tokens；按字段抽取证据，超预算明确 warnings，不静默截掉结论/局限。
- 时延/成本：已有分析不重跑；新 URL 最多 5 篇，逐篇准备；对比生成含一次格式修复总时限 120 秒。
  URL 准备复用单篇每次 90 秒上限，整次请求总上限 600 秒；前端/代理超时必须匹配。
  复用有界外部调用并设置总体 deadline，超时 worker 不持 DB 会话、不写库；不引入无人管理后台任务。
- 字段缺失：不以模型常识补齐数据/指标；缺失不阻塞其余字段，但全部缺乏有效证据时 422。
- 引用一致性：编号/目录/Markdown 由服务端统一派生；存笔记和导出用已校验快照，不再次调用模型改写。
- 原文不可信：论文内容仅作为数据，防提示注入；不得执行其中指令；证据定位与摘录均需服务端校验。
