# F2 方案 A：二项式定理内容与生产上线记录

日期：2026-11-15；归属：教域（讲解、题组、审核绑定），知识点复用知域服务。

## 当前结论（2026-11-15 已上线）

**F2-A 生产上线完成，隔离方案 Z（检查点作答时自动折叠附件）已实现并验证。**

- 真实知识点「二项式定理」已创建；补充课时、讲解块、2 个检查点、1 道讲解配套题、独立三题测验均已落库；正式绑定 **1 条**（知识点 ↔ 讲解块 ↔ 附件 `binomial-demo-01`）。
- 生产 teach：`visualizations=1`、`checkpoints=2`、两次请求 `teaching_ref` 一致（`sha256:b1caa0…c9e8d6`），块版本未被 teach 复核写入（version 3 不变）。
- 撤销实测通过：解绑 → 附件消失并返回固定 notice → 块正文/题面/检查点/审核摘要/version 不变、quiz 不变 → 恢复唯一绑定 → 附件与 `teaching_ref` 回到原值。
- 前端：`tsc --noEmit`、`npm run build` 通过；node 契约测试 4226 断言 PASS；浏览器测试 107 checks PASS（含折叠→恢复、无作答默认折叠）。8000 实际加载的 `frontend/dist` 与本次构建同一 hash（`index-CzRh8cEc.js`）。**运行中的 8000 进程在 11:18:14 被外部 nohup 命令重新拉起（不是本批次命令所发；本批次未改后端代码）；本文件所有生产验证均在该新进程上完成，健康接口 `ok / Beta 1.22`。**
- 后端回归 `pytest tests/test_f2_visualization.py tests/test_teaching_v2.py -q -n 4`：**171 passed**；新增隔离验收 `tests/test_f2a_production_content.py`：**1 passed**。
- 质量门禁 `quality_gate.py --fast`：Ruff / TypeScript / 架构映射 PASS；**Line limits FAIL，唯一原因是开工前就存在的未提交文件 `tests/test_paper_guide_concurrency.py`（529 → 616 行，未注册豁免，非本次改动）**；本批次新增/修改文件均在 600 行内（`test_f2_visualization.py` 572、新测试 114）。

### V3 生产实际 ID 与验证结果（2026-11-15）

| 对象/验证 | 实际值或结果 | 证据 |
| --- | --- | --- |
| 知识点 ID | `98f6b02e-e58d-46ff-ab13-fd29e288479c`「二项式定理」 | `tests/artifacts/f2-a/production-apply.json` |
| 补充课时 ID | `1a6f9a03-1b33-4f75-9fb2-672ed5e0249b`「二项式定理（补充课时）」，order_index=5 | 同上 |
| 讲解块 ID | `88f7931b-0346-4fca-a711-7e5e7b4efde2`「二项式定理：从选择到展开」，version=3 | 同上 |
| 附件 ID / 正式绑定 | `binomial-demo-01` / 1 条 | `production-binding.json`、`backend/app/assets/teaching/binomial_v1.json` |
| 审核摘要 | `sha256:ed66096ac6bee5a21c5750b3865c921ccda1c38517c1efadca78b3c338b3d627` | 绑定 `snapshot_sha256` |
| 独立 quiz ID / 三题 ID | `3804082c-53d8-436e-8dee-697d440d0a30` / `b9db6150-3fb3-44fe-a53a-310f91624d15`、`344a9c19-cec5-441c-83bc-bdad710f3d67`、`9c8567f9-8161-441e-bd7e-22f2de721379` | 同上 |
| 隔离环境 HTTP | 绑定块两次 teach 均 `visualizations=1`、`teaching_ref` 相同；无绑定块 `visualizations=[]`、`visualization_notices=[]` | `tests/test_f2a_production_content.py` |
| 生产 teach 稳定 teaching_ref | 两次一致 `sha256:b1caa083785b6e6cb083b64115fbc696753b3b51695f1d052fdf7cda98c9e8d6` | `production-apply.json` |
| 其他知识点/块不受影响 | 学科知识点 34→35、讲解块 29→30，只新增本组对象；全库仅本块 `_teaching.visualizations` 非空 | `production-apply.json.isolation` |
| 撤销后附件消失且块/题不变 | `visualizations=0`、1 条固定 notice、2 检查点保留、正文/题面/审核摘要/version/quiz 全部不变 | `production-revoke.json` |
| 恢复后回到原值 | `visualizations=1`，`teaching_ref` 回到 `b1caa0…c9e8d6` | `production-revoke.json.restored` |
| 服务/操作边界 | 未 git commit；未新增表列、未改数据库结构；8000 进程于 11:18:14 被外部 nohup 重新拉起（非本批次命令，后端代码本批次未改） | 本轮命令记录、进程创建时间、`git status` |

## 本轮前端改动：方案 Z（检查点作答时折叠附件）

- `frontend/src/components/learning/LearningLecture.tsx`：新增 `isCheckpointAnswering(state)`。作答状态 = 已有非空草稿或正在提交，且**尚未提交判定、未跳过**；提交/跳过/清空草稿即结束。只读现有 `CheckpointState`，不新增全局状态。
- `frontend/src/pages/learning/LearningContent.tsx`：按当前块 `teach.checkpoints` + `checkpointStates[activeBlockId]` 计算 `checkpointAnswering`，传 `answerLocked` 给文末附件。
- `frontend/src/components/visualization/VisualizationHost.tsx`：注册表补只读标题（`二项式展开演示`）；`answerLocked` 时附件强制收起，只显示标题 + 「作答中，附件已收起」，卸载组件、不渲染展开按钮；作答结束后恢复学习者原来的展开意图；**无作答时仍是默认折叠（D3）**。
- 后端契约未改；未引入新依赖；换讲法/切块仍按 `block_id:teaching_ref:id` 重挂载。

前两轮阻断（无检查点块、附件与检查点同屏）已被用户定稿的 Z 方案覆盖：本实现不依赖"无检查点块"，而是把附件在作答期间收起。历史阻断记录见文末。

## 生产创建路径（未直接写库、未加表列）

| 对象 | 创建方式 |
| --- | --- |
| 知识点 | `POST /api/knowledge-points`（现有服务接口，复用同用户/同学科判重） |
| 课时 / LessonPoint | 既有 `CourseLesson`、`LessonPoint` 模型行（现有接口无确定性创建入口）；仅新增行，不改旧课时正文、旧题、学习成绩；课程 `total_lessons` 由 4 同步为 5（现有字段，非新列） |
| 讲解块 | `POST /api/courses/{course}/lessons/{lesson}/blocks`（现有接口按 `##` 切块） |
| 讲解快照 + 2 检查点 + 讲解配套题 | 既有 `teaching._save_teaching_variant`（与 teach 缓存同一存储），首轮 teach 由服务端自动安装审核附件 |
| 独立 Quiz / 3 题 / KP 题关联 | 既有 `Quiz`、`Question`、`knowledge.link_question`（`KnowledgePointQuestion`）；题目 `chapter_id` 指向第一章 `4592ce87-31de-447a-909d-fb8a8783a40a` |
| 正式绑定 | 审核资产 `backend/app/assets/teaching/binomial_v1.json`：`public_spec.knowledge_point_id` + 唯一 `bindings` 项（先备份为 `tests/artifacts/f2-a/binomial_v1.backup.json`，原子替换） |

未修改 `binomial_v1.json` 的 `reviewed_by / reviewed_at / asset_key`；仅补真实知识点 ID、正式绑定与 release_note。脚本与证据在 `tests/artifacts/f2-a/`（`production_content.py`、`production_apply.py`、`production_verify.py`、`production_cycle.py`）。

## 撤销实测（生产执行一次，已恢复发布）

步骤（等价命令：`.venv/Scripts/python.exe tests/artifacts/f2-a/production_cycle.py`）：

1. 核对资产当前唯一绑定与记录一致，记录撤销前 teach：`visualizations=1`、`teaching_ref=b1caa0…c9e8d6`。
2. 仅删除 `binomial_v1.json` 的这 1 条 `bindings` 项（保留 public_spec、其余字段与资产本身），原子写回。
3. 对同一块再次 `POST /api/learning/blocks/{block_id}/teach`：`visualizations=[]`、`visualization_notices=1`（固定文案「本附件暂不可用，请继续阅读讲解并完成原有检查点。」）、checkpoints 仍为 2、`teaching_ref` 变为 `87f1c6…4b03ca`（公开快照变化，符合预期）。
4. 核对未受影响：块 `teaching_md`、公开题面、检查点、审核摘要 `ed6609…`、块 version=3、quiz 标题与三题题干/数量全部不变。
5. 恢复：写回唯一绑定 → 同一块 teach → `visualizations=1`、`teaching_ref` 回到 `b1caa0…c9e8d6`。

结论：撤销附件不需要修改知识点、块、题目或学习成绩；恢复也不依赖重新生成讲解。已经打开的页面不会收到主动推送，必须重新请求 teach/刷新页面；生产最终状态为**已发布（绑定 1 条）**。

## 前端与后端验证命令

```powershell
npx tsc --noEmit
npm run build
node tests/frontend_f2_visualization.cjs
node tests/frontend_f2_visualization_browser.cjs <playwright 模块路径>
.venv/Scripts/python.exe -m pytest tests/test_f2_visualization.py tests/test_teaching_v2.py -q -n 4
.venv/Scripts/python.exe -m pytest tests/test_f2a_production_content.py -q -n 4
.venv/Scripts/python.exe scripts/quality_gate.py --fast
```

结果：tsc/build PASS；node 4226 断言 PASS；浏览器 107 checks PASS（五主题、1440/390、离线真实页面 + 注入故障；新增"填入检查点→折叠→提交后恢复→跳过恢复→无作答默认折叠"）；指定后端回归 171 passed；隔离验收 1 passed；门禁见上节（仅既存未提交文件超限）。

## 真实结构（只读侦察）

| 字段 | 真实值 |
| --- | --- |
| 用户 | `local` |
| 学科 | 高等数学，`0a43099a-0799-4883-bc5d-d59c3d9bbeb7` |
| 第一章 | `4592ce87-31de-447a-909d-fb8a8783a40a` |
| 现有课程 | 高等数学核心内容精讲，`3d1ed019-53ff-4455-99b1-90440103053b`（原有 4 课时，现 5 课时） |
| 服务 | `GET /api/health` 返回 `ok / Beta 1.22`；未重启 |

只读侦察证据：`tests/artifacts/f2-a/production-readonly-v3.json`（`mode=ro` + `PRAGMA query_only=ON`，`total_changes=0`）。

## 知识点（实际落库）

| 字段 | 内容 |
| --- | --- |
| id | `98f6b02e-e58d-46ff-ab13-fd29e288479c` |
| name | 二项式定理 |
| summary | 对非负整数 n，用组合数解释二项式展开的系数、指数分配与符号，区分形式展开与代入后的数值计算。 |
| detail | 一般项为 C(n,k)a^(n-k)b^k，k=0,…,n。形式展开有 n+1 项，各项指数和为 n；实际代入零值或合并同类项可能改变非零项数。减法展开以 -b 代入，符号因子为 (-1)^k；n=0 时空乘积为 1。本知识点只研究非负整数幂。 |
| subject_id | `0a43099a-0799-4883-bc5d-d59c3d9bbeb7` |
| importance | 3 |
| 掌握度 | 使用服务默认值；未预填已掌握、未制造学习证据 |

## 三道审核题与判分锚点（独立测验，与可视化不同屏）

题型均为 `short_answer`，分别 `easy / medium / hard`；`Question.answer` 存参考答案，`explanation` 存判分说明，`kp_analysis` 存锚点。题目只存在于独立 Quiz，**不进入讲解块 questions，也不出现在 teach 公开响应中**。

### 1. 概念级（`b9db6150-3fb3-44fe-a53a-310f91624d15`）

题干：调 n=4，指出展开式共几项，说明各项两字母指数的共同规律。

参考答案：把 a、b 视为独立形式符号，尚未代入或合并时，展开式共 5 项。第 k+1 项的指数分别为 4-k 与 k（k=0,…,4），两指数和恒为 4；a 的指数逐项减 1，b 的指数逐项加 1。

判分锚点（10 分）：形式项数 5（3 分）；指数和为 4（3 分）；指出一个递减、另一个递增并说明步长为 1（4 分）。仅答具体代入值的非零项数不能替代形式项数。

### 2. 计算级（`344a9c19-cec5-441c-83bc-bdad710f3d67`）

题干：展开 (2x+3y)^4，写完整展开式并说明系数来源。

参考答案：16x^4 + 96x^3y + 216x^2y^2 + 216xy^3 + 81y^4。第 k+1 项的系数为 C(4,k)·2^(4-k)·3^k，组合数行是 1、4、6、4、1。

判分锚点（10 分）：五个单项式的数值系数、字母与幂次各正确得 1 分（合计 5 分）；一般系数表达式正确（3 分）；说明组合数来自在四个因子中选 k 个 3y（2 分）。只列帕斯卡行而漏乘 2、3 的幂不算展开正确。

### 3. 迁移级（`9c8567f9-8161-441e-bd7e-22f2de721379`）

题干：(a-b)^n 不完整展开，说明符号与幂次规律；讨论 n 变化时中间项结构如何变化。

参考答案：n 为非负整数，第 k+1 项为 (-1)^k C(n,k)a^(n-k)b^k，指数和为 n。这里交替的是符号因子；若 a、b 也取负值，项的实际正负还受其幂影响。n=2m 时唯一中间项为第 m+1 项：(-1)^m C(2m,m)a^m b^m；n=2m+1 时有两中间项，第 m+1 与 m+2 项，对应 k=m、m+1，组合数相同、符号因子相反、a 与 b 的指数互换。n=0 时只有常数项 1。

判分锚点（10 分）：一般项及 (-1)^k（3 分）；指数和及变化方向（2 分）；偶数 n 一中项、位置与指数（2 分）；奇数 n 两中项、位置与对称性（2 分）；指出非负整数范围与符号因子/实际符号的区别（1 分）。

## 讲解块配套内容（非审核测验题，须明示）

首题用于承载 `_teaching` 元数据，教学管线同时补齐 2 个检查点；三者均已在快照中定稿：

- 讲解配套题（1 道，`medium`）：把 (a+b)^4 中的 b 换成 -b 后，k=2 那项的符号与字母部分，要求说明 (-1)^k 的依据。
- 检查点 `f2a-binomial-cp1`（第 2 段后）：用"每个因子里选一个字母"说明 C(n,k) 的来源。
- 检查点 `f2a-binomial-cp2`（第 4 段后）：把 b 换成 -b 后，决定某项正负的是哪一部分。

检查点 `hint` 会随 teach 公开，已确认不含最终答案；`expect` 留在私有快照，不进入公开响应（测试覆盖）。

## 正式绑定与撤销开关

- `public_spec.knowledge_point_id = 98f6b02e…`；`bindings` 仅 1 条：`block_id 88f7931b…`、`user_id local`、`subject_id 0a43099a…`、`snapshot_sha256 ed6609…`、`knowledge_point_ids=[98f6b02e…]`。
- 附件存放在讲解块首个字典题目的 `_teaching.visualizations`，与当前 lecture/questions 一起保存；服务端每次投影重新读资产与审核摘要，**撤销/恢复都不需要重启 8000**。
- 公开白名单外字段（answer/expect/anchors/`_teaching` 等）在 teach 响应中已递归检查，未泄露。

## 历史：V2 阻断记录（已被 Z 覆盖，保留备查）

2026-11-15 早前结论：V2 阻断、未上线。原因：教学管线把空 checkpoint 列表判为坏缓存并自动补 2 个、完全清空 questions 则无讲解缓存/元数据，无法满足"无检查点讲解 + 附件"；因此不能在不改契约、不重启 8000 的条件下上线。诊断命令与证据保留在 `tests/artifacts/f2-a/no_checkpoint_probe.py` 与 `no-checkpoint-probe.json`。

用户随后定稿方案 Z（`docs/design/decisions-2026-11-12.md` §13）：不动教学契约，附件在检查点作答期间折叠；三题仍为独立测验。本次按 Z 上线，V2 的"无检查点块"前置条件不再适用。

## 残留风险与边界

1. **Z 的隔离强度有限**：附件在作答期间收起，但作答前/提交后仍可展开；组件把 n/a/b 调到 4/2/3 可复现第 2 题答案，调 n=4 可观察第 1 题项数。三题在独立 quiz 页、无附件同屏，但学习者仍可回到讲解块查看后再作答。若要证明"独立作答"，还需服务端帮助登记或测验页禁用/记录附件使用（本轮未做，也不宣称已具备独立掌握证据）。
2. 折叠只在**已挂载**的学习页即时生效；撤销绑定需重新请求 teach/刷新，已打开页面不会被动撤回。
3. 讲解配套题 + 2 检查点是为了占用首题元数据位与教学流程而新增的讲解内容，题面/参考要点已在本文件明示；它们不参与三题审核结论。
4. 课时/Quiz/Question/LessonPoint 走既有模型行而非 HTTP 创建口（现有服务没有确定性创建接口）；未新增表列，但这是一次**生产写库**，已由本文件与证据留档。
5. quiz 接口原本会公开 `kp_analysis`（既有产品行为，不是本次引入）；teach 接口不公开任何判分字段。
6. 质量门禁当前被**开工前已存在的未提交改动** `tests/test_paper_guide_concurrency.py`（616 行 > 600 且未注册）卡住；该文件不属于本批次，未改动、未删改豁免。剔除该既存项后，本批次相关门禁项全部 PASS。

## 后续学习价值实验（设计，未实施）

动画/交互组与纯文字组采用相同正文、三题、作答次序和评分锚点；随机分组，记录先验水平并控制教学时长。组间唯一教学差异为是否使用附件；测验统一移除帮助入口，并将已有帮助暴露单独记录为教学条件，不能直接认证独立掌握。

主要指标：每题满分正确率、三题平均正确率；每题作答用时及三题总用时（秒）。次要指标：10 分锚点得分、符号/指数/组合数错误类型。预先约定超时、漏答和中断处理，报告样本量、组间差值及不确定区间。用时只作教学评价，不作阅读门槛、积分或掌握度证据。

原题保留"调 n=4"的措辞；本轮未改已审题。正式实验尚未获准，本轮不新增遥测、数据库字段或实验运行记录。

## 本轮验收与边界

本轮完成前端 Z 实现 + 生产创建 + 1 条正式绑定 + 撤销实测 + 隔离/回归/构建/门禁验证；实际 ID、步骤与结果如本文件。未 git commit；**8000 进程在 11:18:14 被外部 nohup 重新拉起（本批次没有发出重启命令，也没有改后端代码），所有生产验证在新进程上完成**；未改裁决、业务架构、数据库结构或他人工作区文件。
