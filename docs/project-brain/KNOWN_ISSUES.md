# AI-learner 已知问题与排查记录（迁移用）

## 近期缺陷流水

每次开发或演示遇到问题，在此按日期追加。记录入口、复现现象、影响、已验证原因、状态和验收证据。上线状态单独回填。

### 2026-12-13 · 建课与逐课带学开发记录

- **建课。** 课程向导与会话正常建课入口复用课程规划。选资料时保留原片段定位，将导言用作简介背景，按正文主题定课时，按每课目标重检同节片段。只输入主题时，根据目标、基础和时长规划，并在界面明确标注通用知识。建课向导只报告真实等待状态，恢复时沿用原请求。
- **验收。** Python 合成资料用于区分导言、条件筛选和字典计数。初轮真实模型生成会被目标逐字匹配、示例标签和引用对应检查拦住。已兼容同义表述和「预期输出」，允许一个原文编号对应同一片段内的多个核对摘录。正式讲义仍须验证真实摘录、独立练习和答案边界。PRM 问题新增离线正反例，参考原文仍需补齐。
- **带学。** 课时页的练习判分提供回看概念、补例题和再次练习的入口。只使用讲义的练习和变式不会在资料库创建虚拟文档。生成建议或题目不会新增掌握证据，独立提交变式后使用现有证据写入路径。
- **适用范围。** 本次升级覆盖新建课流程。旧课程的讲义不会自动重写，现有整课重建入口沿用通用重建流程。老师发来的软件前沿技术原资料及其 `[L2]` 还需抽样复验。

验收结果：`scripts/verify_gate.py` 的 247 项回归、行数、架构、Ruff、TypeScript、ESLint 和生产构建通过。浏览器核对 390px 与 1280px 的课时开始、预览和唯一提问入口，考试前端 29 项通过。用临时 SQLite、自写 Python 材料和真实模型调用建课 API。有资料路径 33.2 秒生成 2 节正式讲义，目录不包含导言。无资料路径 21.5 秒生成 4 节正式讲义。两次成功样本都包含独立练习。本轮状态为本地待发布。

### 2026-12-12 · 成品讲义的教学质量

BUG-20261212-02：用户提供的《通用大模型与推理大模型的原理辨析》包含四个规定小节，但没有讲清训练方法、推理能力和部署方式的区别。原稿将 PRM 与「降低伪幻觉」笼统关联，数学辅导示例只描述选型流程，没有具体题目、输出或评价依据。法律机器人练习同时考查证据时效与推理，适合放在学完本课技能之后。未获得 `[L2]` 对应原文，引用是否支持相关论断待核。

已核对代码：`backend/app/services/teaching/course_generation.py:20` 检查规定标题和每节最少字符数，`backend/app/services/teaching/courses.py:155` 处理引用及编号。此前正式讲义实测通过的是生成、结构和引用检查，教学效果需另行验收。

用这节课作为质量样例，优先验证三项：

- 核心论断由紧邻的出处支持，能区分模型能力、训练方法和部署条件。
- 示例给出可复核的输入、步骤和结果。可用一道答案正确但中间步骤错误的数学题，让学生分别检查结果和过程。
- 主练习用新题检验学生能否定位第一个错误步骤。迁移练习再检验证据缺失与推理错误的区别。

用户补充：导言被独立编成教学单元。建课目前从所选资料的现有切片中抽取摘录，过滤明显封面、目录和过短片段，尚无面向教学的二次分段、内容职责分类或跨资料主题合并；大纲要求固定课时数。后续用包含封面、课程导言、重复主题和跨文件连续技术内容的资料组验收。导言用于交代课程范围，有实质概念和练习支撑的主题才独立开课，证据不足时允许缩减课时。当前看到的是课时内容，导言是否另外生成独立课程尚待核对。

建课升级的实施顺序和验收：

| 层次 | 要解决的问题 | 验收用例 |
|---|---|---|
| 资料归整 | 建课前按段落的教学用途识别导言、目录、正文、示例和练习。合并跨文件的同主题片段，保留原文位置。 | 只追加封面或导言时，可补充课程简介，学时要求相同的情况下课时数不变。追加重复讲义时不产生重复课时。 |
| 课程大纲 | 按学习目标和先修关系分课，按证据覆盖决定可教内容和课时数。 | 两份连续讲解同一个主题的材料应合为一个教学单元。新主题有充分正文和例子支撑、且符合学习目标时可独立成课。资料不足时缩减课时并说明缺口。 |
| 课时检索 | 按每课目标回资料库检索定义、适用条件、例子和反例，补取被切断的同节上下文。 | 跨切片的例子能保留完整输入、步骤和结果。跨文件证据可分别定位到选中资料的原文。 |
| 讲义验收 | 在标题和字数之外，检查核心论断是否受引用支持、示例是否可复核、练习是否测到学习目标。 | 用《通用大模型与推理大模型的原理辨析》验收，也覆盖标题齐全但内容空泛、引用有效但无法支持论断、以及练习跑题的样例。 |

交付拆分：

1. 第一批统一课程规划。有资料时按教材范围归整正文，按学习目标和证据覆盖分课；无资料时根据基础、目标和时长，用通用知识规划。两条路径共用课程大纲契约和学习目标验收。明确区分资料依据与通用补充。
2. 第一批落地课时检索和讲义验收。有资料时根据当前课目标重新检索定义、条件、完整示例和反例，允许补取同节相邻段落；两条路径都检查例子能否复现、练习是否检验本课目标。证据不足时标明缺口或缩减课时，不将阅读草稿计为正式讲义。
3. 第二批接入逐课带学。利用既有作答和复习反馈，先讲当前一课，按学生的回答补讲、换例子或安排变式练习。另验学生答错与答对后的两条推进路径。

首轮对照：用同一个 Python 入门目标分别跑无资料与有资料的课程，再用现有「软件前沿技术」资料复验课程分课和《通用大模型与推理大模型的原理辨析》的讲义质量。有资料路径需验证出处、资料范围和通用补充标记。两条路径分别记录生成耗时和正式讲义通过情况。

状态：两批已接入工作区并完成本地合并验收。资料建课按来源内的标题和段落划分教学用途，合并重复主题，按课时目标补检正文并保留可定位引用。只写主题时，同样先规划大纲，再编写讲义。原始线上课程、旧 `[L2]` 引用和老师发来的资料仍待用新版本单独复验。

### 2026-12-12 · 课时页开始学习与提问入口

- **开始学习重复确认。** 课时页面已显示讲义，页面末尾仍提示「开始本节课」，实际作用是把 `not_started` 改为 `in_progress`。把记录开始的动作与课程页「开始学习／继续学习」的导航合并；如果保留预览，只在用户主动开始学习时写状态。课时底部留给练习、完成和下一课。首次开始只更新学习状态，刷新和重复点击不重复计入，完成过的课时不回退。参考 `frontend/src/pages/LessonPage.tsx:126`、`backend/app/services/teaching/courses.py:457`。
- **课时内提问入口重复。** 右栏「向 AI 提问」按课程与课时 ID 限定范围，右下角「问 AI」是全局助手，在本页登记了课程标签与学科。桌面在课时页保留右栏作为唯一提问入口；窄屏用一个「问本节」按钮打开同一个课时答疑面板或抽屉。验收桌面和 390px 下入口唯一，课时限定、快捷提问和考试锁仍有效，全局对话入口可正常使用。参考 `frontend/src/pages/LessonPage.tsx:482`、`frontend/src/components/quickAsk/QuickAskFab.tsx:10`。

状态：课程目录中主动开始课时会记录学习状态，直接打开课时链接仍可预览，开始按钮放在页面顶部。桌面保留右栏课时助教，窄屏只显示「问本节」，返回课程总览显示全局悬浮入口。随堂练习判分后可按结果回看讲义、补例题或生成可判分的变式。改动在本地工作区，尚未发布。

### 2026-12-12 · AI 回复代码块对比度

BUG-20261212-01：浅色主题中的无标签字符图需要选中文字才看得清。代码组件覆盖了 Markdown 的深色背景，但无语言标签的代码仍继承原有浅色文字。已统一代码块的背景与正文颜色，语法高亮随深浅主题切换。390px 浏览器回归覆盖对话页的三套正式主题（纸墨、夜幕、薄雾）、两套通过查询参数加载的旧主题及纸墨讲义页。三套正式主题的未选中文字最低对比度为 6.64:1。复现与测试见 `tests/frontend_code_contrast_browser.cjs`。已上线，生产健康接口正常，公网 JS 与 CSS 资源和本地验收构建逐字节一致。

### 2026-12-11 · v3.9 教师演示

| 编号 | 入口与复现现象 | 原因与状态 |
|---|---|---|
| BUG-20261211-01 | 掌握热力图与知识点列表计数不一致。热力图显示 94 个，列表中 Linux 从 52 变为 51，Go 从 36 变为 29。详情在 0 条证据时仍出现 45% 掌握度。 | 地图按库记录计数，列表按同学科近似名称分组。详情另展示旧百分比。已上线统一计数及零证据展示修复，公网健康和新页面资源已验证。 |
| BUG-20261211-02 | 知识点能打开详情，详情和学科列表却没有删除入口。 | 旧单删 API 未接入这些页面。已接入详情删除、学科/章节列表多选和当前页全选；合并项确认时展示实际待删除记录。课程删除保留知识点是现有行为，截图中每条记录的生成来源待核。 |
| BUG-20261211-03 | 上传「软件前沿」课程资料慢且报错，从会话生成，以及在课程页面手选资料生成，均曾失败。 | 讲义请求曾将输出额度用在推理上，导致正文为空。资料建课的讲义生成阶段已关闭该模型的推理模式，并保留有界重试。真实模型已用 5 份资料生成 6 节正式讲义。上传耗时仍待复验。 |
| BUG-20261211-04 | 生成课程内容质量偏低，细节和例子不足。 | 已为资料建课增加四个必填小节和逐节正文校验。同一批资料生成的 6 节讲义均通过校验，每节附有原文位置。 |
| BUG-20261211-05 | 配置搜索服务后，读取部分目标页时仍遇到拦截。 | 定向回归覆盖搜索正文复用、拦截页识别、正文补读和摘要回退。真实目标页仍待复验。 |
| BUG-20261211-06 | 资料建课的阅读草稿将封面一行字当成课时正文，后面只跟通用任务。 | 已过滤封面及过短片段，讲义必须包含足量的小节正文。使用同批资料的真实模型验收得到 6 节正式讲义，每节均通过校验。 |

BUG-20261211-01/02 的后端回归见 `tests/test_mastery_overview.py`，覆盖合并计数、跨账号批删拒绝、删除后详情和列表同步，以及保留原课程。隔离浏览器脚本 `tests/frontend_knowledge_management_browser.cjs` 已通过 390px 的地图跳转、单删取消与失败重试、全选批删。知识点新增管理契约见 `docs/API.md`。

知识点验收：`scripts/verify_gate.py` 的知识域定向回归 122 项通过，架构、行数、Ruff、前端类型检查、ESLint 与构建通过。已上线知识点管理补丁。截图所指知识点确实存在于库中，线上只读核对未发现关联课时、资料、错题或掌握证据，具体生成历史待核，未自动清理。

早期建课补丁 `3445904` 已部署，公网探活和新前端资源通过。第一轮用同批资料在数据库临时副本中生成 3 节阅读草稿，耗时 22 秒。随后上线分批生成补丁，课程后端回归通过 34 项。

### 2026-12-12 · 正式讲义验收

在服务器上以只读方式打开生产 SQLite 创建临时副本，选取「软件前沿技术」5 份资料（57 个正文片段），以真实模型生成 8 学时课程。54.05 秒内产出 6 节正式讲义，`degraded=False`。逐节去掉引用附注后校验，6/6 均包含达到正文长度要求的核心概念、完整示例、易错点和独立练习。课文长 897–1,191 字符，每节有 1–3 条带原文位置的引用，引用覆盖所选资料中的 4 份。只向临时副本写入课程。

`scripts/verify_gate.py --frontend` 通过。`tests/test_courses.py`、`tests/test_courses_frontend.py`、`tests/test_chat_web.py`、`tests/test_search.py`、`tests/test_websearch_waf.py` 共 231 项通过。会话建课覆盖选定上轮所提方案、重试与确认，也覆盖取消或转问其他问题时的权限限制。

> 目的：让接手的人**不重复踩坑**，并能判断每条记录现在是否仍然成立。
> 来源：`docs/audit/health-check-summary.md`（P0/P1）、`docs/QUALITY-EXEMPTIONS.md`（超限文件与复查期限）、`docs/AI-learner-Beta1.23-开发日志.md` §4（两次数据事故）、`docs/checkpoints/2026-11-15-1620-stop.md`（未完成项），以及 2026-11-18 的代码/只读库复核。
> 状态口径：**已修** = 有代码或验收证据；**待修** = 已确认仍在；**部分** = 主路径已改、收尾未完；**仅风险** = 未爆发但需规避；**【待确认】** = 证据不足或互相矛盾，禁止当成结论引用。
> 证据一律写 `路径:行号`；测试类证据写命令与结果。

---

## 0. 速览

| 类别 | 数量 | 状态 |
|---|---|---|
| P0 | 2 | 均已修（1 条含"历史清理"收尾说明） |
| P1（体检合并清单） | 13 | 8 已修、3 部分、2 待确认 |
| 数据事故 | 2 | 均已修 + 有拦截规则 |
| 密钥/隐私 | 1 | **待办**（密钥轮换） |
| 发版阻断 | 4 | 1 已澄清、1 记录过期、2 待确认/待修 |
| 技术债 | 6 | 5 待修、1 待确认 |
| 风险项 | 9 | 仅风险，不阻断开发但影响发版判据 |
| 文档-代码漂移 | 4 | 影响进度判断，建议随发版一并回填 |

---

## 1. P0（体检报告 2 项）

### KI-01 真实学习库快照曾被 git 跟踪（33MB）

- **现象**：`data/study.db` 快照进入 git 历史（含聊天、作答、档案），出现在 1.20.1 提交里。
- **影响面**：隐私（个人学习数据随仓库扩散）；仓库体积 `.git` 67M。
- **根因**：早期未把 `data/` 纳入 `.gitignore`，构建产物被误提交。
- **当前状态**：**已修**。停止跟踪 + gitignore（`a586d6b`）；2026-11-13 重写历史移除 29 个对象，`.git` 67M→41M，备份在 `D:\backups\`（`docs/AI-learner-Beta1.22-开发日志.md:69`）。
- **残余风险**：任何曾克隆旧仓库的副本仍含数据；发布前需再确认无 `*.db` 被跟踪。
- **证据**：`docs/audit/health-check-summary.md:20`；1.22 日志 §7。

### KI-02 架构检查曾 FAIL 且不在门禁里（4 模块未登记）

- **现象**：`orchestrator×3 + curation_gc` 未登记领域归属；门禁不跑架构检查，坏归属能合入。
- **影响面**：领域边界失效，后续改动落错位置无人拦。
- **根因**：`check_architecture.py` 是独立脚本，未接入 `quality_gate.py`。
- **当前状态**：**已修**。补登记（`2652aba`）+ 接入门禁（`scripts/quality_gate.py:227`）；2026-11-18 实测 **137/137 modules、0 errors**。
- **证据**：`health-check-summary.md:21`；`docs/audit/q1-quality-fast.log`；本次 `quality_gate.py --fast` 输出。

## 2. P1 合并清单（13 项）

| # | 问题 | 影响面 | 根因 | 当前状态 | 证据 |
|---|---|---|---|---|---|
| KI-03 | 掌握度四套表示（六档/五档/0–100/字面量）+ 三套薄弱判据 | 同一知识点在不同页面可能被判"弱/不弱" | 历史演进各写一套 | **已修（验收待登记）**：六档唯一权威，`mastery_policy.is_weak/weak_points` 统一 | `services/mastery_policy.py`；`health-check-summary.md:43-47`；`STATUS.md:112-118` |
| KI-04 | 前端 20 路由全 eager，主包 1.24MiB / 383KB gz | 首屏慢、首包大 | 无代码分割 | **已修**：19 个 `lazy()`，仅首页/学习/资料库 eager | `frontend/src/App.tsx:17-40` |
| KI-05 | 死代码：后端 6 函数、前端 6 函数/15 未接 API/18 类型 | 误读、误改风险 | 迭代遗留 | **【待确认】**：未逐项复核，R0 计划中"删死代码"无验收记录 | `health-check-summary.md:29` |
| KI-06 | `schemas.py` 1460 行 / 158 类 | 冲突面大、评审难 | 单文件集中 | **已修**：拆到 `schemas/` 包 + 门面 re-export（41 导入方零改动） | `backend/app/schemas/__init__.py:1-20`；`health-check-summary.md:30` |
| KI-07 | `types.ts` 1411 / `client.ts` 1275 行 | 同上 | 同上 | **已修**：退化为 24 / 60 行 barrel，实现拆到 `api/types/*`、`api/client/*` | `frontend/src/api/types.ts`；`frontend/src/api/client.ts`；`ARCHITECTURE.md` §7 D3 |
| KI-08 | `models.py` 被 92 模块导入（共享耦合面） | 改表牵连全仓 | 单文件集中 | **已修**：拆 `models/` 10 个域文件 + 门面 | `backend/app/models/__init__.py:1-12`；`health-check-summary.md:32` |
| KI-09 | 复习/今日任务 4 套入口（`/review` `/retention` `/today` `/cram`） | 数字口径不一、前端重复实现 | 四套事实各自演进入口 | **已修但默认关**：`due_service` + R7 兼容投影；`R7_COMPAT_PROJECTION=false`、`R7_PLAN_ENABLED=false` | `services/due_service.py`；`services/entry_compat.py`；`config.py:41-45` |
| KI-10 | 日志真空：185 处 `except` 无日志、102/116 模块无 logger | 线上问题难定位 | 无日志规范 | **部分**：99 个 service 文件中 26 个有 `logger`（实测 `grep -l getLogger`）；关键路径未逐条验收 | `health-check-summary.md:34`；`grep -l "getLogger" backend/app/services/*.py` |
| KI-11 | `LearningPage` 1360 行 | 单页维护成本 | 历史堆叠 | **已修**：205 行，抽到 `components/learning/` 9 个组件 | `frontend/src/pages/LearningPage.tsx`；`health-check-summary.md:35` |
| KI-12 | `SubjectDetailPage` 930 行 | 同上 | 同上 | **已修**：302 行，拆到 `pages/subject/` | `frontend/src/pages/SubjectDetailPage.tsx`；`ARCHITECTURE.md` §7 D5 |
| KI-13 | STATUS 数据漂移 + README 版本滞后 | 读者引用错数字 | 人工维护未随库更新 | **部分**：README 已到 1.22，但测试基线/真实数据仍停在 11-13（见 KI-19、KI-22） | `health-check-summary.md:37`；`README.md:3` |
| KI-14 | 门禁盲区：覆盖率/隐私/文档漂移/skip/包体积都不查 | 坏数据、坏依赖可合入 | 门禁只覆盖 lint/tsc/行数/架构/pytest | **部分**：架构 + 行数已接入；其余 5 项未做 | `scripts/quality_gate.py:182-241`；`health-check-summary.md:67-74` |
| KI-15 | cartoon 皮肤「已订正」对比度 3.87:1 | 可读性/A11y | 色板 token 过期 | **【待确认】**：有 5 皮肤对比度复核截图，未找到文字结论 | `docs/audit/r0-contrast-cartoon.png` 等 5 张 |

## 3. 数据事故（发生在 Beta 1.23 开发日，2026-11-15）

### KI-16 清洗层误删数学符号（ε / −）

- **现象**：`text_clean` 把 ε、负号等当装饰删除，清洗后语义改变。
- **影响面**：资料净化层（检索/抽取/讲解的事实基础）被悄悄改写，属最危险一类。
- **发现方式**：dry-run 后人工比对（不是测试发现）。
- **根因**：装饰符号判定未对数学符号做白名单，公式边界保护不足。
- **修复**：数学符号白名单 + 公式定界整段保护 + "数学 token 守恒"断言；重算 40 份资料（ε=85 与源一致）。
- **状态**：**已修**；规则写入 `services/text_clean.py:1-20` 的硬约束注释。
- **证据**：`docs/AI-learner-Beta1.23-开发日志.md:38`；`checkpoint 2026-11-15-1620-stop.md:23`。

### KI-17 reindex 产生 521 组重复 chunk

- **现象**：apply 后自查唯一性发现同一文本被重复写入 chunk 表（1453 条中 521 组重复）。
- **影响面**：检索重复命中、证据/引用重复、资料体检数字虚高。
- **根因**：`index_document` 增量写入未做硬替换，重复索引叠加。
- **修复**：`replace=True` 硬替换 + `scripts/dedupe_chunks.py`（保留最新/幂等/FTS 同步）→ 1453→932；落库前备份 `data/backups/study-pre-dedupe-152441.db`。
- **状态**：**已修**，新增 13 项测试（1.23 日志:39；commit `4655154`）。
- **证据**：1.23 日志 §4；`checkpoint:14`、`:24`。

### KI-18 只读查询脚本意外打印含密钥配置

- **现象**：F2 复核的查询脚本首轮异常把配置（含 API Key）打印到输出/日志。
- **影响面**：若日志或产物被外传即泄漏；相关密钥应视为已暴露。
- **当前状态**：**待办**：调用已修正、产物不保存密钥，但**密钥轮换未执行**（文档明确写"需要轮换"）。
- **处置建议**：更换 DeepSeek/Tavily Key，清理历史日志中的明文，再在 `.env` 更新。
- **证据**：`docs/STATUS.md:71`；`docs/checkpoints/2026-11-15-f2-mvp.md:11`。

## 4. 发版阻断与失败记录

### KI-19 完整门禁曾 7 failed（R7 ACTION_MISMATCH）——记录已过期，但未重跑全量

- **现象**：2026-11-15 F2 交付期间完整门禁多次 `2692 passed / 7 failed`，全部集中在 `test_r7_plan.py` / `test_r7_plan_execution.py`（提示回执不属于当前学习日）。
- **影响面**：当时阻断发布；后续读者会误以为"现在还有 7 个失败"。
- **根因（当时推测）**：固定 11/14 时钟与 ORM 默认日期未统一（`STATUS.md:81`）。
- **当前状态**：**【待确认】已过期**。2026-11-18 定向复跑 `tests/test_r7_plan.py tests/test_r7_plan_execution.py` → **36 passed**（命令见 §8）。全量门禁未重跑，所以不能宣称"全绿"。
- **证据**：`tests/artifacts/f2/r7-baseline.log:64-71`；本次复跑输出。

### KI-20 F2-A 生产状态口径冲突：文档说空、库与资产里有绑定

- **现象**：`STATUS.md:83`、`docs/checkpoints/2026-11-15-f2-mvp.md:3` 多处写"生产 `bindings=[]`、真实库查不到二项式知识点/讲义块"；但实测：
  - 资产 `backend/app/assets/teaching/binomial_v1.json` 的 `bindings` 已有 1 条（`block_id 88f7931b-…`，mtime 2026-11-15 11:34）；
  - 生产库 `data/study.db`（只读）确实存在该知识点 `98f6b02e-…` 与讲义块 `88f7931b-…`，且该块 `questions` JSON 中含 `binomial` / `visual` 标记；
  - `tests/artifacts/f2-a/production-apply.json` 记录 2026-11-15T03:34Z 对 8000 生产库执行过 apply（`created: true`）。
- **影响面**：**安全与合规判断**——F2 的"未上线"结论可能不成立；若资产与讲解块摘要漂移，还可能命中错误附件或错绑知识点。
- **根因**：疑似生产 apply 后未回滚/未回写文档；后续 readonly 复核可能查了不同条件（如按名称关键字查不到中文名）。
- **当前状态**：**【待确认】必须由 Lead + PO 定论**：确认是否已上线、是否需回滚 `bindings`；在定论前，任何文档不得写"已上线"或"未上线"。
- **证据**：`backend/app/assets/teaching/binomial_v1.json`；`tests/artifacts/f2-a/production-apply.json`；本次只读查询（`total_changes=0`）。

### KI-21 exam 迁移口径：检查点说"未迁移"，实测列已存在

- **现象**：`checkpoint:42` 写"生产库未做 exam 迁移（等前端接入后一起）"；实测生产库 `quiz_attempts` 已有 27 列，含 `deadline_at`、`draft_json`、`contract_version`、`question_snapshot` 等 exam 字段。
- **影响面**：迁移文档若照抄会误判数据库状态；但 `EXAM_MODE_ENABLED=false`，无考试数据产生。
- **根因**：`db.init_db()` 启动即跑 `create_all` + `migrate_exam_schema`（`backend/app/db.py:173-177`），8000 重启后结构已升级，而 checkpoint 仅指"未写入考试业务数据"。
- **当前状态**：**已澄清**（结构已迁移、业务未启用）；文档表述需修正。
- **证据**：`backend/app/config.py:20`；本次只读 `PRAGMA table_info(quiz_attempts)`；`checkpoint:42`。

### KI-22 真实数据数字已漂移（STATUS §四 不可直接引用）

- **现象**：`STATUS.md:177-178` 记 39 资料 / 907 片段 / 295 知识点（2026-11-13）；2026-11-18 只读实测为 **40 资料 / 932 片段 / 306 知识点 / 4 条复习错题**。
- **影响面**：发版说明、验收计数、迁移基线都会引用这些数字。
- **根因**：11-15 的 reindex/清洗回填/去重改变了片段数，STATUS 未回填。
- **当前状态**：**待修**（随 1.23 发版更新）。
- **证据**：`STATUS.md:170-185`；本次只读 SQL 计数（见 §8）。

## 5. 技术债

| # | 项 | 现状 | 影响 | 证据 |
|---|---|---|---|---|
| KI-23 | ESLint 未配置 | 门禁明确 SKIP，前端 lint 等于未验证 | 前端坏味道无拦网 | `frontend/`（无 eslint 配置）；`scripts/quality_gate.py:199-211` |
| KI-24 | 18 个文件超 600 行登记豁免 | 最早 2026-11-26 到期 3 条（`daily_plan`、`mistake_states`、`test_b2_mistake_states`）；2026-11-29 到期 2 个前端验收脚本；其余 13 条 2026-12-12 | 到期未拆/未续期 → 门禁 FAIL | `docs/QUALITY-EXEMPTIONS.md:28-45`；`quality_gate.py --fast` WARN 输出 |
| KI-25 | 豁免基线滞后 | `archive.py` 记 691、实测 684；`daily_plan.py` 750/726；`teaching.py` 1080/1035；行数已回落但表未下调 | 未来增长到旧基线也不会告警 | `docs/QUALITY-EXEMPTIONS.md:29-33`；实测 `wc -l` |
| KI-26 | 覆盖率未测 | 发版条件要求 services ≥70%，门禁未接 `--cov` | A5 无法勾选 | `RELEASE-CRITERIA.md:34`；`health-check-summary.md:72` |
| KI-27 | 死代码未复核 | 体检报告列了清单但无删除验收 | 误读风险 | `health-check-summary.md:29` |
| KI-28 | 包体积未设阈值 | 懒加载后未设 800KB 告警 | 回涨无人拦 | `health-check-summary.md:74` |

## 6. 风险项（未爆发，但影响判据）

| # | 风险 | 触发条件 | 缓解 | 证据 |
|---|---|---|---|---|
| KI-29 | Q9 助手守卫过严可能全用户 409 | 任意未结束 `TeachingSession` / 未交 `Quiz` 存在时提问（含首页） | 已按入口+时效收敛（仅 course/review + 近 2 小时）；仍需前端真实链路复验 | `STATUS.md:230`；commit `d178c09` |
| KI-30 | 主动提醒无完整投递去重/2 小时冷却/分类静音 | 前端轮询 `/assistant/hints` | 服务端条件 UPDATE 限 ≤3 次/日；**前端不得轮询** | `STATUS.md:230`；`router_ai.py:51` |
| KI-31 | 关键功能默认关闭（orchestrator/exam/paper_guide/R7） | 迁移后以为"功能坏了" | 开关清单见 `PROJECT_CONTEXT.md` §5 与 §7.2；开启需回归 | `config.py:19-20`、`config.py:43-48` |
| KI-32 | 单用户、无鉴权 | 服务暴露到局域网/公网 | 仅绑 `127.0.0.1`；多用户属"不做" | `README.md:108`；`config.py:30-31` |
| KI-33 | 服务手动启动、无自动备份 | 机器重启/误删库 | 手动 `scripts/backup_restore.py backup`；备份在 `data/backups/` | `README.md:112` |
| KI-34 | 只在 SQLite 验证，未验证 PostgreSQL | 迁移到多用户/云端 | 单机阶段不触发；上云前补 | `STATUS.md:17` |
| KI-35 | 手机真机未验证 | 发布会演示移动端 | 仅 headless 390px；真机需实测触控/滚动 | `STATUS.md:194`；`checkpoint` 未完成项 |
| KI-36 | 老 chunk locator 变为「清洗层#N」 | 引用回跳页码 | 已接受：不再保留原页码 | `checkpoint:43` |
| KI-37 | F2 资产摘要漂移会命中错误附件 | 讲解块内容改动而 `snapshot_sha256` 未重审 | 服务端校验摘要，不匹配返回固定 notice | `services/teaching_visualization.py`；`STATUS.md:83` |

## 7. 文档-代码不一致（影响进度判断的，本次复核发现）

> 架构/目录/库表层漂移（表数 64 vs 65、services 计数、barrel 拆分、页面路由口径、版本串）已在 `ARCHITECTURE.md` §7 与 `DIRECTORY_GUIDE.md` §12 记录，本文不重复。以下四条是我在写迁移文档时新发现的。

| # | 漂移 | 文档怎么说 | 实测/代码 | 处置建议 |
|---|---|---|---|---|
| KI-38 | 历史路线图过期 | `docs/ROADMAP.md:4` "当前版本 Beta 1.11"、S0–S3 阶段规划 | 项目已到 Beta 1.22 发布 / 1.23 开发 | 在文件头加"历史，已迁移到 project-brain/ROADMAP.md"，避免读者拿它当现状 |
| KI-39 | 7 个门禁失败被当成现状 | `STATUS.md` 多处"完整门禁 2692 passed / 7 failed" | 2026-11-18 定向复跑 36 passed | 发版前重跑全量并替换记录（KI-19） |
| KI-40 | F2 生产状态 | "生产 bindings=[]、真实库无命中" | 资产 1 条 binding + 生产库有知识点/块 | **最高优先**：Lead/PO 定论后统一口径（KI-20） |
| KI-41 | checkpoint HEAD 落后 | `checkpoint:4` "HEAD d178c09" | 当前 HEAD `472208d`（多一笔留档提交） | 属正常时间差，引用时注明"检查点当时 HEAD" |

## 8. 排查手册（照着跑）

### 8.1 门禁与定向测试

```bash
# 静态项（Ruff / tsc / 行数 / 架构；跳过 pytest）
.venv/Scripts/python.exe scripts/quality_gate.py --fast

# 全量（需独占窗口，约 140 秒；别与其他任务并跑）
.venv/Scripts/python.exe scripts/quality_gate.py

# 只复跑 R7 计划相关（2026-11-18 实测 36 passed，约 24 秒）
.venv/Scripts/python.exe -m pytest tests/test_r7_plan.py tests/test_r7_plan_execution.py -q --tb=no
```

### 8.2 只读查库（禁止写生产库）

```python
import sqlite3
con = sqlite3.connect("file:data/study.db?mode=ro", uri=True)
con.execute("PRAGMA query_only=ON")
cur = con.cursor()
for t in ("documents", "chunks", "knowledge_points", "review_items"):
    print(t, cur.execute(f"select count(*) from {t}").fetchone()[0])
print("changes:", con.total_changes)   # 必须为 0
```

### 8.3 常见症状 → 先查哪里

| 症状 | 先查 | 说明 |
|---|---|---|
| 问答 409"已有进行中的学习/测验" | `services/assistant_context.py:75` 的 `guard_assessment`（调用点 `assistant_ask.py:93`）与未结束 `TeachingSession`/`Quiz` | 设计上有意阻断；已按入口+2 小时收敛（KI-29） |
| 引用点不动 / 落到资料库根 | `frontend/src/utils/assistantView.ts` 的 `citationLink()` | 应按 `document_id` 跳详情（checkpoint 未完成 4） |
| 讲解里出现答案/rubric | `services/teaching.py` 的公开/私有一分 | 铁律：不得下发答案锚点（`PROJECT-CHARTER.md:40`） |
| 检索结果重复 | `chunks` 唯一性、`index_document(replace=)` | 参考 KI-17 去重脚本 |
| 资料数字对不上 | 只读 SQL 计数（§8.2） vs `STATUS.md` §四 | STATUS 数字会漂移（KI-22） |
| 考试相关接口 404 | `EXAM_MODE_ENABLED` | 默认 false，`exam_mode.require_enabled()` 直接 404 |
| 论文导读 404 | `PAPER_GUIDE_ENABLED` | 默认 false（`config.py:48`） |
| 可视化附件不显示 | 资产 `bindings`、`snapshot_sha256`、摘要 | 不匹配时服务端返回固定 notice（KI-37） |

### 8.4 证据都在哪

- 验收日志：`tests/artifacts/`（按批次分子目录）、`docs/audit/*.log`、`docs/audit/*.json`、截图 `docs/audit/*.png`
- 运行日志：`logs/`（历史任务日志；运行期服务日志按启动方式落 stdout）
- 备份：`data/backups/`（含 `study-pre-dedupe-152441.db`、`backup-2026*.zip`）
- 检查点：`docs/checkpoints/`（最新 `2026-11-15-1620-stop.md`）

## 9. 使用本文的注意事项

1. **不要把 11-15 的记录当现状**：F2 门禁失败、生产 bindings、exam 迁移三处均已变化（KI-19/20/21）。
2. **不要用 `--fast` 证明发版**：它跳过 pytest（`QUALITY-EXEMPTIONS.md:5`）。
3. **不要写生产库做"验证"**：所有复核用 `mode=ro + query_only` 并核对 `total_changes=0`。
4. **发现口径冲突先报 Lead/PO**，不要自行选一个写进文档（KI-40 就是这么产生的）。

---

## 附：Lead 复核补充（2026-11-18，按只读实测）

> 以下逐条给出结论，覆盖子文档中的【待确认】与过期记录。

| 编号 | 事项 | 结论（含证据） |
|---|---|---|
| KI-20 | F2-A 二项式可视化是否上线 | **已上线**。资产 `backend/app/assets/teaching/binomial_v1.json` 含 1 条 binding；生产库存在知识点 `98f6b02e…`、讲解块 `88f7931b…`、独立 quiz（3 题）。由 Lead 于 2026-11-15 执行 `production_apply.py --apply`（输出 `result=APPLIED`）。旧 STATUS 的 `bindings=[]` 是**上线前**记录。撤销方式见 `docs/tasks/f2-a-content.md` |
| KI-19 | 门禁是否 7 failed | **已过期**。R7 跨日 bug 于 2026-11-15 修复（`models/` 20 处 `default=lambda: now()`）；最近一次全量门禁 PASS（约 3004 passed / 188s）。文档中任何 "7 failed" 均指修复前 |
| KI-21 | 表定义与库表漂移 | `Base.metadata` 65 张，库中 64 张，缺 `knowledge_drafts`（详见 `DATABASE.md` 附节） |
| KI-22 | 文档中的测试数 | README/STATUS 曾写 2454；**当前口径以最近门禁为准（约 3004 passed）**，发版时统一更新 |
| KI-23 | 行数豁免临期 | `docs/QUALITY-EXEMPTIONS.md` 中 3 条（`daily_plan.py`、`mistake_states.py`、`b2_mistake_states`）复查日 **2026-11-26**，到期后门禁将转红，需在到期前拆分或续期 |
| KI-24 | 功能开关默认关闭 | `exam_mode_enabled`、`paper_guide_enabled`、`orchestrator_enabled`、`r7_plan_enabled`、`paper_guide`… 默认 **False**。文档描述"已实现"时须补一句"开关默认关，开启后生效" |
| KI-25 | 助手预算口径偏差 | 裁决写上下文 16 KiB / 工具 ≤8；实现为 `assistant_context.MAX_CONTEXT_BYTES = 8 KiB`、每次请求工具 ≤5。属保守实现，非缺陷，但文档需对齐 |
| KI-26 | 隐私表述 | "数据只在本机处理"需限定：**数据存储与检索在本机**，讲解/判分/笔记等任务会将必要片段发送至 DeepSeek API；导出包不含密钥 |
| KI-27 | `get_mistakes` 状态值 | 实现 `mistake_states.STATUSES = pending/corrected/redo_passed`（3 值）；裁决稿提到的 `unknown` 未实现 |
