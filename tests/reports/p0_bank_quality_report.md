# 教域：冻结题库语义隔离诊断与修复

日期：2026-11-12。范围：`backend/app/services/session_machine.py` 与 `tests/`，未提交、未触碰 8000、未修改真实数据库；未新增 router/service 或修改共享模型。

## 结论与证据边界

修复后由 Lead 独立运行真实验收：**model 3/3（修复前1/3），3 次真实 `/answer` 均 200、independent → teach，目标通过**。相关回归161通过。架构覆盖91/91通过；最终 fast 质量门禁仍为 FAIL（5 个范围外 Ruff 问题、2 个其他并行文件超登记行数上限），全量门禁结果待 Lead 收口，不能宣称仓库门禁已通过。

修复前真实请求并非“恒 false”：3 个不同学科知识块均 POST 成功，最终 **model 1/3、template 2/3**；6 次语义核验中 5 次 false、1 次 true。5 次失败全部属于 `semantic_unsafe`，没有 `literal_leak`、`llm_error`、`json_parse_error`。核验 raw 都是合法 JSON，因此本轮证据不支持把退化归因于 JSON 或网络故障。

最关键的边界复核：对原先失败的 Go、结构化程序设计各第一份候选，保持题库数据不变，明确“只有 prompt 公开，answer/explanation/anchors 为私有评分对照”后，独立复核均返回 `safe:true,reasons:[]`。这支持**公开/私有字段边界含混以及隔离核验混入题型/锚点质量限制**为退化的重要解释；原核验只返回布尔值，无法证明原模型每次 false 的确切内部理由，也不能推断所有失败都属同一原因。

初次独立审计没有先明确字段公开边界，多条理由把私有 answer/explanation 本身含答案判作泄漏。这些理由是**无效的泄漏证据**，原始日志保留以说明不确定性；不得据此宣称存在真实公开泄漏。人工初看 Go 候选时发现反向题使用另一题相关正确代码，但按“完整答案/完整同义结论”标准，其是否构成实质泄漏仍须逐题判断，不把名称或局部条件直接等同完整答案。修复保留交叉泄漏检查，并同步加强生成约束。

## 修复前真实诊断

入口：`POST /api/teaching/sessions`，临时 `127.0.0.1:8010`，`uvicorn lifespan=off`。使用 SQLite backup API 从 `data/study.db?mode=ro` 复制数据库到 `tests/artifacts/bank-quality/before-20261112/study.snapshot.db`。所有新会话只落副本；没有执行迁移、资料恢复或 background jobs。

| 学科 / block_id | 首次核验 | 第二次核验 | 耗时 | 最终质量 |
|---|---|---|---:|---|
| 红岩 · Go 后端 / `82999c58-2393-46c3-90f1-c219ef9d1b66` | false | false | 57.94s | template |
| 结构化程序设计 / `ca588765-2753-4df2-a215-d4fca782f060` | false | false | 52.55s | template |
| 计算机网络 / `90bb14f1-d164-4c2d-8f54-eec364b761f0` | false | true | 53.00s | model |

六次原始核验依次为 `{"safe":false}` × 5、`{"safe":true}` × 1。生成耗时依次为 26.15、25.98、25.16、21.82、24.82、21.62 秒；核验耗时为 2.53、3.15、2.72、2.72、3.24、3.25 秒。

原始模型：`deepseek-chat`。修复前源码 SHA256：`a6dce07cae87c622f0d0046c9c03321f0f5c4af8218a227841ad4a5f206d200a`；生成提示词 SHA256：`f9ae33ea842936efeb489c8229edd9a554386932a9ab3844328c3a2689aa5aed`。原核验还限制 diagnose 为先修应用、检查锚点区分度，仅给 100 output tokens、不给 reasons；语义核验解析/调用错误会立即 fallback。

证据目录 `tests/artifacts/bank-quality/before-20261112/`：

- `metadata.json`：模型名、源码和提示词 hash；不含 API key。
- `calls.jsonl`：未经改写的真实调用包装结果、每次核验完整 raw、完整私有对照、公开题面摘要/字符数/hash、耗时、拒绝分类、3 次 POST 结果。
- `summary.json`、`server.log`：统计、原应用分类日志。
- `independent-audit.jsonl`：初次边界不明确的审计，前述将私有字段当作公开的理由无效。
- `explicit-boundary-audit.jsonl`：两份失败候选的明确边界复核及审计提示词 hash，均为 true。

这些证据含私有题库评分信息，属于隔离诊断资料；完整 reasons 不写入正常应用日志或公开 API。

## 实现

1. 核验输入拆为 `public_prompts` / `private_reference`，首段说明私有 answer、explanation、anchors 包含答案合法。只因公开题面含完整答案、完整同义结论/解析、完整交叉泄漏、照抄或纯是非猜测判 unsafe。名称、中性情境、无答案值的公式符号，以及要求解释依据/条件的开放判断题正常。
2. 返回协议改为严格 `{"safe":bool,"reasons":[str]}`；拒绝字符串/数字布尔、缺字段、非字符串理由、空白理由、safe 与理由矛盾、额外字段。解析和类型失败归 `llm_error`；网络/模型失败同类处理。对**同一候选**重试核验一次；连续失败才 fallback，不把基础设施失败伪装为内容不合格。
3. 真正 unsafe 时携带私有 reasons，按题号和证据定向重新生成完整 14 题一次；第二批仍 unsafe 才走模板。生成提示同步允许中性公式条件，禁止用反向题、正确代码示范或完整类比结论给其他题答案。
4. 模板去除 Markdown 标题、表头/分隔/数据表行、围栏及其代码、空行和纯装饰行。优先含动作动词的完整句；普通短正文或无句号正文仍可后备；行内绝对值 `|x|` 不当作表格。公开题面只引用**原始行号**与任务，不粘贴私有原文；每题仍有 3 个 anchors。
5. 进程内加锁累计 model/template 数量与比例、reasons 类别；仅记录 `answer_leak` / `cross_question` / `copy_or_guess` / `other`，不记录完整原因或答案。**连续 3 次有效 unsafe 核验**输出明确的“反复内容拒绝，检查生成与原因”的诊断提示；成功核验或核验调用错误重置连续计数。

## 回归验证

新增 `tests/test_bank_quality.py`：**19 passed，1 条既有 Starlette/AnyIO 弃用 warning**，覆盖 safe 保留 model、公开/私有输入结构、unsafe reasons 定向重生成恢复 model、二次 unsafe 模板无泄漏、严格 JSON/字段类型与网络失败同候选重试、连续 N=3 提示、Markdown 清洗、无句号/公式竖线后备、无外侧竖线的 Markdown 表头、结构化空资料 422 且无半成会话。

此前首轮与既有模块合跑为 74 passed / 1 failed；失败是新增测试将原始行号写成 11，实际为 10，已改正并重跑新增测试通过。Lead 随后独立运行以下相关模块，**161 passed、1 warning，36.70s**：`test_session_machine.py`、`test_bank_quality.py`、`test_teaching_quality.py`、`test_teaching_robust.py`、`test_b1_evidence.py`、`test_knowledge_evidence.py`。全量质量门禁由 Lead 运行，不能把此处相关测试通过写成全门禁通过。

修改文件的 Ruff 检查通过。`session_machine.py` 为 **600 行**，以 UTF-8 `splitlines()` 及二进制换行计数双重确认，未超豁免门槛；没有新增架构 inventory 扫描范围内的服务或路由。早前 PowerShell 默认编码计数曾误报600，实际为614；已经仅精简 docstring/注释14行，去除 docstring 后可执行 AST 完全相同。`tests/artifacts/bank-quality/comment-trim-verification.json` 保存校验和。真实 after 启动时源码 hash 为 `98e2d79c72e146cc3a3b926e9d68e948eb463e723096f2c4791d89f293b434fb`，注释精简后为 `fe0b5fa5b06940fb7d0d123a8ac48bedf5de06c000bc8efe79bc47eb0c4e5cd9`；模型提示词、业务与测试语义均未改变。

Lead 架构覆盖检查为 **91/91 PASS**。`tests/artifacts/bank-quality/quality-gate-final-fast.log` 为 **OVERALL FAIL, exit=1**：

- Backend Ruff：5 处错误，分别为 `router_knowledge.py` 未使用 `now`、`router_words.py` 未使用 `Field`、`services/arxiv.py` E731、`services/insights.py` E402、`services/mistake_migration.py` 未使用 `datetime`。
- Frontend TypeScript：PASS；Frontend ESLint：缺配置而 SKIP，未验证。
- 行数：`daily_plan.py` 729 > ceiling700、`mistake_states.py` 835 > ceiling758。这些属于其他并行改动，执行者未触碰、未回退，也未抬高豁免。
- `--fast` 跳过 pytest，不代替完整批次验收。完整门禁已结束，结果如下。

Lead 完整运行 `.venv\Scripts\python.exe scripts/quality_gate.py`：**OVERALL FAIL，exit=1**，原始输出保存在 `tests/artifacts/bank-quality/quality-gate.log`。其中全量 pytest 为 **2280 passed、1 failed、1 warning，639.92s**；失败项为 `test_b2_mistake_states.py::test_wrong_attempt_keeps_corrected`，不属于本次修改。该门禁采用 `--tb=no`，原始失败摘要仅保留断言失败及测试名，没有完整断言上下文。

随后单独复跑该失败项（`--tb=short`）为 **1 passed，0.45s**，结果在 `tests/artifacts/bank-quality/b2-failure-detail.log`。运行期间工作区有其他 B2 并行改动，无法仅凭这次复跑确定原失败原因；**未重跑全量，不能据此将整批结果改写为 PASS**。本次相关 161 项测试保持通过。

完整门禁在注释精简前执行行数扫描，原日志同时记录 `session_machine.py:614`；该项已经以不改变可执行 AST 的方式降至600，后续 `quality-gate-final-fast.log` 不再列此文件超限。其余 Ruff 与行数问题仍按前述日志记录，不修改其他执行者文件、不抬高豁免、不宣称全门禁通过。

## Lead 真实验收

使用新的 label，避免覆盖已有证据：

```powershell
.venv\Scripts\python.exe tests/manual_bank_quality_live.py --label after-20261112 --answer --require-model 2
```

脚本拒绝使用已占用的 8010，不停止他人进程；通过隐藏子进程只启动 8010，隔离副本、禁用 lifespan/background jobs。结束或请求失败均在 finally 终止自己启动的进程。每块记录创建耗时/质量、核验 raw/reasons、失败分类及 reasons 分布；额外由真实模型仅依讲义与公开题面作答，POST `/answer`，不重放私有 anchor。验收断言 3 块中至少 2 块为 model，至少一次独立作答推进到 teach。失败保留全部证据，不自动改标签重跑粉饰结果。

复核既有失败题库，不创建新会话、不启动服务器：

```powershell
.venv\Scripts\python.exe tests/manual_bank_boundary_audit.py before-20261112
```

修复后真实结果由 Lead 独立运行并达到目标：

| 学科 | before质量 / 耗时 | after质量 / 耗时 | 真实 `/answer` |
|---|---|---|---|
| 红岩 · Go 后端 | template / 57.94s | model / 45.00s | 200，independent → teach |
| 结构化程序设计 | template / 52.55s | model / 48.19s | 200，independent → teach |
| 计算机网络 | model / 53.00s | model / 24.52s | 200，independent → teach |

原始证据为 `tests/artifacts/bank-quality/after-20261112/calls.jsonl`、`summary.json`、`metadata.json`、`server.log`。after 拒绝分类为 `semantic_unsafe:1`、`literal_leak:1`；语义 reasons 类别计 `answer_leak:7`。这是**模型报告的理由数量，不是经人工确认的泄漏数量**。

Go 首候选仍存在核验误判：checker 声称 checkpoint:0 的公开题面含“输出会是bye并换行”，实际公开题面仅给 `fmt.Printf("bye\n")` 并要求判断输出；该完整结论来自私有答案。第二候选则通过。因此字段边界混淆和模型不稳定仍有残留，不能宣称误判已彻底根除。一次真实批次 model3/3 也不等于普遍成功率保证。

执行者的 before 与 Lead 的 after 都已正常退出；after summary 记录 `port_released:true`，所有会话落副本，未对8000或真实DB执行写入。之后另一个 DSH 任务使用 `lead-after-20261112` 标签占用8010，进程命令已核对为其独立副本验证；本任务没有终止该进程，因此不声称全局8010在最终时刻空闲。

## 已知限制

- 表格-only 或仅标题/围栏代码、清洗后完全没有正文时，若模型候选不可用，返回 422“讲义块缺少可用于出题的正文”，不编造规则、不创建半成会话。有真实表格数据但没有正文的资料本轮同样属于此限制；尚未实现表格事实转私有评分依据。
- 模型判定存在不稳定性；两份明确边界复核支持字段边界混淆解释，但并非对全部历史失败的因果证明，也不保证未来每个 block 一次生成通过。
- before 创建约53–58秒，after约25–48秒。本轮实际耗时下降；增加 reasons 预算与最多一次核验重试仍可能延长其他异常路径，不能仅凭3例保证延迟上界。
- 不修改旧会话冻结 rubric，不放宽答案字段公开白名单，不把模板评分标准重放当作独立学习证据。
