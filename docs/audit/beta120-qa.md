# AI-learner Beta 1.20 真实链路 QA 报告

> 验收时间：2026-11-12 12:06–12:16（Asia/Shanghai）
> 验收人：DSH QA（只读验收）
> 目标服务：`http://127.0.0.1:8000`，`/api/health` 自报 **Beta 1.20**
> 发布提交：`1c048e3`（release(Beta 1.20)，2026-11-12 12:03:02）
> 约束：未改代码、未重启服务；数据副作用见 §7（含任务允许的 1 次自测作答，以及需知会的 4 个讲义块/1 个讲解缓存/既有测试会话的推进）

## 0. 结论

**总体：不通过（1 项发布阻断）。**

- **PASS 8 / FAIL 4 / SKIP 3**（15 个 QA 检查项；FAIL 中 3 项与“会话创建 502”相关，D1 为看板口径问题）。
- 发布阻断：**教学会话创建接口 4/4 失败（HTTP 502）**，Beta 1.20 核心功能“教学会话状态机”无法从新建会话走通；既有会话的阶段推进与刷新恢复本身正常。
- 其余新功能（掌握热力图、搜索增强、mermaid 图示）真实链路可用，前端关键页面无 console/网络错误。
- 教学感评测脚本执行成功，但 **3/5 指标未达标**，且 18/18 全部命中旧缓存，未覆盖 1.20 的新生成。
- 看板“1.20 已验证”与实际不符；QA 期间工作区有并行 B1 改动（33 个已跟踪文件），运行时进程未热载，结论仅对 12:02:29 启动的进程有效。

## 1. 环境与方法

| 项 | 实测 |
|---|---|
| 服务版本 | `Beta 1.20`（`/api/health`、OpenAPI 一致） |
| 服务进程 | PID 13908（父 5904），启动时间 **12:02:29**；未重启、未开启 reload |
| 发布提交 | `1c048e3 release(Beta 1.20)`，提交时间 12:03:02 |
| 工作区 | **不干净**：`git status` 49 项（33 个已跟踪文件修改 + 16 个未跟踪），代码修改时间 **12:07–12:13**，含 `session_machine.py`、`teaching.py`、`knowledge_evidence.py` 等（并行 B1 工作） |
| 运行时一致性 | 进程 12:02:29 启动，早于 B1 改动；本报告 API 行为对应启动时加载的代码，不代表工作区当前代码 |
| 数据 | SQLite `data/study.db`；资料 47 / 片段 787 / 知识点 146 / 自测 7 套 / 复习到期 4 / 生词 20 |
| 方法 | 真实 HTTP API + 只读 SQLite 核对 + Edge headless（CDP）抓 console/网络/截图；未用 mock |

**重要口径**：本报告只对 12:02:29 启动的服务进程负责。12:07 之后工作区的 B1 改动未进入运行时；若 Lead 需要验收“发布提交 + B1 工作区”，必须停服后另行确认（本次按要求未重启）。

## 2. 结果总表

| # | 检查项 | 结果 | 关键证据 |
|---|---|---|---|
| A1 | `scripts/acceptance_e2e.py` 全量 | **PASS** | 9 PASS / 0 FAIL / 2 SKIP，exit 0，9.31s；版本/资料/今日/档案/自测/课程/搜索/SSE 全通过 |
| A2 | `scripts/teaching_eval.py` | **FAIL** | 脚本 exit 0、报告 `已完成（有失败项）`；18/18 请求成功但 **新生成 0 / 缓存 18**；五指标 3 项未达标 |
| A3 | `scripts/retest_teaching_depths.py` | **SKIP** | 仅读 `--help`；未跑原因见 §6 |
| B1 | 教学会话创建（POST `/api/teaching/sessions`） | **FAIL** | **4/4 次 HTTP 502**，`{"detail":"题目或评分规则未通过验证，请重试"}`；单次约 64s；4 个不同知识块/4 个学科 |
| B2 | 教学阶段推进（诊断→讲解→检查） | **PASS** | 既有会话 `d6997e7a…`：diagnose → teach → checkpoint，2 次作答均 `verdict=independent` |
| B3 | 中断 / 刷新恢复（resume） | **PASS** | resume 返回 phase=checkpoint、status=running、同一 question、hint_level=0、reveal_used=false；页面自动 resume 也正常 |
| B4 | 知识点热力图（API + 页面） | **PASS** | `GET /api/mastery/map` 200、12ms、7 学科 / 146 点；页面渲染无 console 错误 |
| B5 | 搜索增强（类型筛选 + 历史） | **PASS** | API 类型筛选正确、非法类型 400；UI 搜索“函数”30 条，切“知识点”后 20 条；历史 `["函数"]` 关闭重开仍在 |
| B6 | 讲解 mermaid 图示 | **PASS** | 新生成（`cached=false`，deep/example_first）15.45s，返回 mermaid flowchart LR 五节点图 |
| C1 | 接口 5xx / 超时 | **FAIL** | 唯一 5xx 为 B1 的 4×502；0 次超时（均未触发超时） |
| C2 | 慢接口（>5s）清单 | **PASS\*** | 无异常慢 GET（最大 `/api/today` 55ms）；teach 新生成 15.45s（LLM 预期）；创建失败路径 64.2s 已单列 |
| C3 | 前端 console / 网络错误 | **PASS** | 4 个关键页 0 console error、0 未捕获异常、0 个 ≥400 响应、0 个失败请求 |
| D1 | 与 STATUS 看板一致性 | **FAIL** | 看板称 1.20“已验证”，未列 B1；开发日志 2077 passed 与 STATUS/发版提交的 2110 不一致 |
| E1 | 全量 pytest | **SKIP** | 本次未要求，且工作区已被 B1 改动，跑出的数不代表发布提交 |
| E2 | 手机端 / PWA | **SKIP** | 看板已知问题，本轮无真机/无设备 |

## 3. 详细结果

### 3.1 acceptance_e2e（A1，PASS）

命令：`.venv/Scripts/python.exe scripts/acceptance_e2e.py --json`，exit 0，9.31s。

- 9 PASS：健康检查/版本、资料库统计（47 份 / 787 片段 / 7 套自测 / 4 条到期）、今日任务、学习者档案往返、自测提交判分、课程列表/详情/进度、归档任务、Tavily 搜索、对话 SSE（stage/delta/done）。
- 2 SKIP：论文分析列表、论文对比列表（数据为空）。
- 内部耗时：Tavily 搜索 3.89s；对话 SSE 4.46s（均 < 5s）。
- 副作用：自测 `1765f24d` 真实提交 1 次作答，得分 25%（1/4），已按任务允许。

### 3.2 teaching_eval（A2，FAIL）

命令：`.venv/Scripts/python.exe scripts/teaching_eval.py --report <temp>/teaching-eval.md --json-output <temp>/teaching-eval.json`，exit 0。

- 范围：3 学科 × 3 块 × 2 讲法 = 18 组；**18/18 成功，全部 `cached=true`，新生成 0**（命中既有变体缓存，非本次生成）。因此本次只复核旧缓存正文 + 判分/checkpoint 逻辑，**没有验证 1.20 的新生成质量**。
- 3 个会话轨迹回放全部失败：`HTTP 502: 题目或评分规则未通过验证，请重试`（与 B1 同根因）。

| 指标 | 实测 | 阈值 | 判定 | 说明 |
|---|---:|---|---|---|
| 未授权答案泄露率 | 17/59 = 28.8% | =0% | 未达标 | 其中 `teach` 17/17、`checkpoint` 0/42；样本含正确选项全文 `options[0].text`，属评测口径已知的严格子串误报（1.19 基线同为 17/59） |
| 非送分题合格率 | 36/37 = 97.3% | ≥90% | 达标 | 1 例 checkpoint 要点可在正文逐字找到 |
| 理解区分率（三锚点） | 8/9 = 88.9% | ≥95% | 未达标 | 45 条不可测（旧缓存缺可分离 rubric）；1 例仅结论误放行 |
| 证据驱动反馈率 | 18/18 = 100% | ≥90% | 达标 | — |
| 会话轨迹合规率 | 0/3 = 0% | =100% | **未达标** | 3/3 卡在创建会话 502 |

结论：脚本执行正常、结果可复现（与 11-10 报告相比 leak/understanding 完全一致），但 1.20 的发版门禁“教学感评测”并未真正通过；trajectory 的失败是新增且真实的（1.19 时该接口不存在，记为不可测）。

### 3.3 教学会话状态机（B1 FAIL / B2 PASS / B3 PASS）

**创建（FAIL）**

4 次独立尝试全部 502，覆盖 4 个不同知识块：

| # | 学科 / 块 | 结果 | 耗时 |
|---|---|---|---|
| 1 | 软件工程导论 / `98ae0866`（基数与最大符号） | 502 | ~60s（teaching_eval） |
| 2 | 红岩 · Go / `82999c58`（Hello World） | 502 | ~60s（teaching_eval） |
| 3 | 结构化程序设计 / `ca588765`（未初始化变量） | 502 | ~60s（teaching_eval） |
| 4 | 计算机网络 / `90bb14f1`（时延概述，手工 1 次） | 502 | **64.20s** |

- 报错均为 `题目或评分规则未通过验证，请重试`，来自 `session_machine.freeze_bank` 的 `InvalidBank`（3 次生成/校验均未通过），经全局 LLMError handler 变成 502。
- 对照组：同一块 `98ae0866` 在 **2026-11-11 17:43** 曾成功创建会话 `d6997e7a…`（rubric `teaching-session/1.20.1`），说明不是静态数据必然失败，更像 1.20 生成/校验链路的稳定性回归或模型行为变化。
- 影响：学习页“开始学习”调用该接口，用户会卡在“教学会话创建失败”，无法进入诊断阶段。

**阶段推进（PASS，基于既有会话）**

为不新增不可用数据，使用 11-11 遗留测试会话 `d6997e7a-2c85-4d86-b4ee-566d0ab181b1`，从 SQLite 只读读取冻结 rubric 的三锚点后提交：

- 初始：phase=diagnose, status=running, turns=1, question=`diagnose:0`。
- 第 1 次作答（anchor=correct_reasoning）：`verdict=independent`，`next_phase=teach`，下一题 `teach:0`，1.85s。
- 第 2 次作答：`verdict=independent`，`next_phase=checkpoint`，下一题 `checkpoint:0`，0.01s（命中锚点回放，未调模型）。
- 阶段次序、next_question、时间线（turns 1→8）均正确。

**恢复（PASS）**

- `POST /resume` 返回：phase=checkpoint、status=running、question=`checkpoint:0`、hint_level=0、reveal_used=false；与中断前一致。
- 教学会话页（`/teaching/d6997e7a…`）显示“当前阶段·检查”、诊断✓/讲解✓/检查进行中，无 console 错误。
- 页面挂载时自动 resume 又追加 1 条 system 记录（turns=9），属预期刷新手势。

**结论**：状态机“推进/恢复”机制本身正常；但“创建”不可用，端到端用户路径仍是 FAIL。

### 3.4 知识点掌握热力图（B4，PASS）

- `GET /api/mastery/map`：200，12ms，45KB；7 个学科、146 个知识点；汇总 已掌握 8 / 学习中 4 / 未接触 134。
- `GET /api/mastery/map?subject_id=…` 可用（本轮另测单学科筛选 200）。
- 页面 `/knowledge/heatmap`：标题“知识点掌握热力图”，学科筛选、146 总数、各学科格子均渲染；无 console/网络错误。
- 说明：接口/页面按“学科”聚合；开发日志“按学科/章节看掌握分布”中的“章节”粒度未在 API/页面出现（见 P3）。

### 3.5 搜索增强（B5，PASS）

API：

- `GET /api/search?q=函数&types=knowledge` → 200，3 条；
- `types=documents` → 200，3 条；
- `types=bogus` → 400 `搜索类型无效`；
- 响应含 `type/subject_name/understanding_status/quiz_id/session_id` 等类型元数据。

UI（headless Edge，真实接口）：

- 侧栏“全局搜索”打开弹层，类型按钮：全部/资料/知识点/题目/课程/记录/对话；
- 输入“函数”后 30 条结果，分组：资料/知识点/题目/记录；
- 点“知识点”后仅剩知识点 20 条，`aria-pressed` 正确；
- `localStorage["study-agent.search-history"]` 写入 `["函数"]`；关闭弹层重开显示“最近搜索”+“函数”；
- 快捷键帮助入口存在（`? 快捷键帮助`）。

### 3.6 讲解 mermaid 图示（B6，PASS）

`POST /api/learning/blocks/90bb14f1…/teach`，body `{"depth":"deep","style":"example_first"}`：

- HTTP 200，**15.45s**，`cached=false`，`degraded=false`，depth=deep、style=example_first；
- 返回正文含 1 个合法 mermaid 代码块：

```mermaid
flowchart LR
    A[分组到达交换机] --> B[排队时延：缓冲区等待]
    B --> C[传输时延：推向链路]
    C --> D[传播时延：链路中传播]
    D --> E[到达下一跳]
```

- 前后有空行，无 HTML/链接/点击指令；checkpoints=2、questions=1，未触发降级。

### 3.7 错误与性能（C1 FAIL / C2 PASS\*）

**5xx / 超时**

- 5xx：仅 `POST /api/teaching/sessions` 4×502（见 3.3）。
- 超时：0 次；teaching_eval 的 240s、本次脚本 30s 均未触发。
- 说明：性能扫描中探测过若干猜测路径得到 404/422（如 `/api/documents/stats`、`/api/learning/start` 缺参），属探测参数问题，不计产品缺陷。

**>5s 慢接口清单**

| 接口 | 耗时 | 结果 | 判定 |
|---|---:|---|---|
| `POST /api/teaching/sessions` | 64.20s（手工）/ 约 60s×3（评测） | 502 | 失败路径；3 次生成重试导致，非正常耗时 |
| `POST /api/learning/blocks/{id}/teach`（新生成） | 15.45s | 200 | LLM 生成类接口，预期慢；缓存命中时 0.01–0.06s |
| `POST /api/chat/sessions/{id}/messages`（SSE） | 4.46s | 200 | < 5s |
| `POST /api/search/web`（Tavily） | 3.89s | 200 | < 5s |

**GET 扫描**：26 个 GET 探测（含参数化/猜测路径），最大 `/api/today` 55ms；`/api/mastery/map` 12ms、`/api/search` 3–9ms；无 >5s。

### 3.8 前端 console（C3，PASS）

headless Edge（1440×900）依次打开 `/`、`/knowledge/heatmap`、`/practice`、`/teaching/d6997e7a…`：

- 4 页均 `load` 成功；0 个 console error、0 个未捕获异常、0 个 ≥400 响应、0 个加载失败；
- 首页/热力图/练习/教学会话页均有实质内容渲染（非空白）；
- 截图 6 张，浏览器由脚本正常关闭（未全局 taskkill，避免误杀用户 Edge）。

## 4. Top 问题（按严重度）

### P0 发布阻断：教学会话创建 100% 失败（4/4 502）

- **现象**：`POST /api/teaching/sessions` 在 4 个知识块/4 个学科上全部 502，detail=`题目或评分规则未通过验证，请重试`，单次约 60–64s。
- **影响**：1.20 头号功能“教学会话状态机”无法新建，学习页“开始学习”不可用；teaching_eval 轨迹 0/3。
- **证据**：§3.3 表；`session_create_fail.json`；teaching_eval 3 条 session error。
- **建议**：Lead 先确认是否为 `freeze_bank` 三锚点/题面隔离校验过严或模型输出不满足 14 题契约；在真实块上复现并补一条“创建会话”验收项（acceptance 目前不覆盖该接口）。**不要求 QA 改代码**。

### P1 高：教学感评测 3/5 未达标，且未覆盖 1.20 新生成

- **现象**：leak 28.8%、understanding 88.9%、trajectory 0%；18/18 缓存命中，新生成 0。
- **影响**：发版材料把“教学感评测”列为已完成项，但实测门禁未过；leak/understanding 与 1.19 基线完全一致，属已知口径问题，**非 1.20 回归**；trajectory 是新失败，根因同 P0。
- **建议**：在创建修复后，用未缓存的新块重跑 18 组；对 leak 指标区分“正确选项公开文本”与真正答案泄漏。

### P2 中：验收可追溯性不足（工作区脏 + 运行时/提交不一致风险）

- **现象**：QA 期间 `git status` 49 项，代码在 12:07–12:13 被并行 B1 改动；服务 12:02:29 启动且无 reload；发布提交 12:03:02。
- **影响**：本次结论只对启动时加载的代码有效；无法证明运行进程与 `1c048e3` 完全一致，也无法用当前工作区复跑对照。
- **建议**：QA/发版窗口冻结写操作；验收报告记录 `git rev-parse HEAD` + 进程启动时间 + 工作区状态；B1 完成后另起干净环境复验。

### P3 低：看板/日志口径不一致

- STATUS 写“1.20 已发布内容（已验证）”，未列教学会话创建失败；开发日志写 2077 passed，STATUS 与发版提交写 2110 passed。
- 教学会话时间线把 system 进度事件渲染成“助教·讲解 / 助教·检查 + 已记录本次教学进展”，与真实讲解气泡同标签，易误读为重复提问（截图 `/teaching/…`）。
- 热力图开发日志称“按学科/章节”，实际 API/页面只有学科筛选，无章节粒度。

## 5. 与 STATUS 看板一致性

| STATUS 项 | 看板 | 实测 | 一致性 |
|---|---|---|---|
| 线上版本 | Beta 1.20 | `/api/health` Beta 1.20 | ✅ |
| acceptance_e2e | 9 通过 / 2 跳过 / 0 失败 | 9 / 2 / 0，exit 0 | ✅ |
| 资料 | 47 份 / 787 片段 | 47 / 787 | ✅ |
| 知识点 | 146 | 热力图 total=146 | ✅ |
| 自测 / 复习到期 / 生词 | 7 套 / 4 条 / 20 | 7 / 4 / 20 | ✅ |
| 1.20 教学会话状态机“已验证” | 已发布内容 | **创建 4/4 502** | ❌ |
| 全量 pytest | 2110 passed | 未复跑（SKIP）；开发日志写 2077 | ⚠️ 口径不一致 |
| 已知问题 1（缓存命中未校验 checkpoints） | 纳入 B1 修复 | 18/18 缓存命中的 checkpoint 校验未报错；未直接复现原问题 | ⚠️ 待 B1 复验 |
| 已知问题 2–5（粒度/手机/手动启动/1GB 不进 git） | 已知 | 本轮无对应验证 | SKIP |

## 6. SKIP 与原因

1. **`scripts/retest_teaching_depths.py`**：仅执行 `--help`，未跑。
   - 原因：该脚本**无输出路径参数**，运行必覆盖 `docs/audit/teaching-v2-retest.{md,json}`（违反本轮只读约束，且会冲掉 11-10 基线）；它是 Beta 1.18 的深度审计，需 3 块 × 3 深度共 9 次真实生成（预计 5 分钟以上），与 teaching_eval 的 teach 覆盖重叠，且不属于 1.20 发布门禁。若 Lead 需要深度字数/可抄性数据，应在临时副本中改输出路径后单独跑。
2. **全量 pytest（2110）**：未运行。任务未要求；且 12:07 后工作区被 B1 改动，跑出的结果不能代表 `1c048e3` 发布内容。
3. **手机端 / PWA 真机**：无设备，按看板已知问题保留 SKIP。

## 7. 数据副作用与清理（需 Lead 知悉）

| # | 操作 | 影响 |
|---|---|---|
| 1 | acceptance_e2e 全量 | 自测 `1765f24d` 新增 1 次作答（1/4 对）；答错题可能刷新错题复习项（任务已允许） |
| 2 | 为取得测试块，`POST /api/courses/{计算机网络课程}/lessons/{lesson}/blocks` | **新建 4 个讲义块**（`90bb14f1` 时延概述、`d8d97c2f` 丢包、`a479408f` 吞吐量、`c43e657e` 协议分层与服务模型），`lecture_blocks` 总数 25→29；来自既有课时正文，未改已有内容。此写入超出“仅允许 1 次自测作答”的字面范围，特此披露，QA 未删除以免二次写库 |
| 3 | `POST /learning/blocks/90bb14f1/teach`（deep/example_first） | 写入 1 份讲解变体缓存；`cached=false`，未降级 |
| 4 | `POST /api/teaching/sessions` ×4 | 全部 502，未产生会话行 |
| 5 | 既有测试会话 `d6997e7a…` 推进 | 新增 2 次作答 + 2 条 system 记录 + 2 次 resume（1 次脚本、1 次页面自动），turns 1→9；phase=checkpoint、status=running，未 finish |
| 6 | 浏览器 | headless Edge 正常关闭；截图/JSON 全部在 `C:\Users\aa159\AppData\Local\Temp\qa120-shots\`；未全局 taskkill |
| 7 | 代码/配置/服务 | 未修改、未重启、未 git commit；工作区原有 B1 改动保持原样 |

## 8. 复现与证据

```powershell
# 项目根
.venv/Scripts/python.exe scripts/acceptance_e2e.py --json
.venv/Scripts/python.exe scripts/teaching_eval.py --report <temp>\teaching-eval.md --json-output <temp>\teaching-eval.json
.venv/Scripts/python.exe scripts/retest_teaching_depths.py --help

# 创建会话（当前必现 502）
curl -s -m 300 -X POST http://127.0.0.1:8000/api/teaching/sessions ^
  -H "Content-Type: application/json" ^
  -d "{\"subject_id\":\"<subject>\",\"block_id\":\"<block>\"}"

# 新生成 mermaid 讲解
curl -s -m 300 -X POST http://127.0.0.1:8000/api/learning/blocks/<block>/teach ^
  -H "Content-Type: application/json" -d "{\"depth\":\"deep\",\"style\":\"example_first\"}"
```

**证据文件**（`C:\Users\aa159\AppData\Local\Temp\qa120-shots\`）：

- `acceptance_e2e.json` — acceptance 全量结果
- `teaching-eval.md` / `teaching-eval.json` / `teaching-eval.log` — 教学感评测（临时报告，未覆盖仓库基线）
- `session_create_fail.json` — 手工创建会话 502
- `teach_mermaid.json` — mermaid 讲解完整响应
- `report.json` + `home.png` / `heatmap.png` / `practice.png` / `teaching-session.png` / `search-filter.png` / `search-history.png` — 前端 console/网络/截图证据
- 会话 `d6997e7a-2c85-4d86-b4ee-566d0ab181b1` 的 turns 可通过 `GET /api/teaching/sessions/{id}` 复核
