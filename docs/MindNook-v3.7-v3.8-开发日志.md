# MindNook v3.7 ～ v3.8 开发日志与架构档案

> 仓库：`D:\Projects\study-agent` · 线上：`https://mindnook.cn` · 架构：`FastAPI + React18/TS + SQLite + LangGraph`（2C2G 单 Worker 容器）
> 本文档持续记录每次版本迭代、验收门禁证据、架构决策与下一阶段路线。

---

## 一、已提交并部署上线的里程碑（`main` 分支）

| Commit | 里程碑 | 核心交付内容 |
|---|---|---|
| `717ef0d` | **v3.6-M2 基线** | 零资料两阶段并行课程生成、120s 超时保护、`lesson_refiner.py` 单课精修、课时微测验写证据、交互画板报错回传、内置 `web_search` 与 `[W1]` 溯源、`verify_gate.py` / `deploy_cloud.py` 门禁与发布脚本 |
| `f0a98ee` | **Wave 4（v3.7）** | 首页「今日 3 分钟复习」卡片（`QuickReviewCard.tsx` + `quick_review.py`）、上传资料自动归类与课程/章节推荐（`document_ingest.py`）、2C2G 并发信号量护栏（`heavy_work.py`）与每日只读 SQLite 安全备份（`backup_sqlite_daily.py`，保留 7 天） |
| `b777494` | **混合搜索与反爬架构强化** | 拆分搜索源与抓取层（`web_search_sources.py` / `websearch.py` / `research_web.py`）；学术与权威查询并行融合 Tavily 与本地公开源（Wikipedia / arXiv / Crossref）；Tavily 异常自动回退；优先抓取公开权威域，遇到 WAF/JS 挑战在预算内调用 Tavily Extract，失败再降级摘要；保留逐跳 SSRF 与非压缩安全校验 |
| `739fd3a` & `5797deb` | **RAG 升级与课程证据校验** | 新增离线 RAG 黄金评测集（`tests/test_rag_eval.py`，Recall@3 / Context Precision@3 / MRR@3 = 1.00）；用户级 SHA-256 入库去重并修复仅开 FTS5 重索引 `TypeError`；移除课程超时静默落库通用占位骨架，接入 `course_evidence.py` 逐课证据与结构校验；跳过无标题/无章节片段无效父窗口查询 |
| `532a72a` | **视觉复用与超大 PDF 拆卷** | 未显式配 `VISION_MODEL` 时自动复用 DeepSeek V4.1 等多模态主 Key/模型识图与弱页补识（`ocr_vision.py` / `document_repair.py`）；新增可插拔页面转写适配器 `ocr_transcription.py`；新增 `inspect-upload` 与 `upload-split`（支持最大 50MB/600 页按 50 页拆卷后台入库）及前端预警弹窗 `LargeUploadDialog.tsx` |

---

## 二、当前工作区已验证待提交的升级（P1/P2 工作流 + 交互动画引擎）

### 1. 后端工作流与模板升级（已同步更新 `docs/AI-learner-Beta1.23-开发日志.md` 与 `docs/project-brain/AI_WORKFLOWS.md`）
- **P1-1 首轮正文实时透传**：拆分出 `backend/app/services/agent/agent_stream.py`（登记至 `docs/ARCHITECTURE.md`），区分首轮正文流与工具帧；纯正文即时透传（通过考试锁与可视化围栏守卫），若供应商在开启正文后追加工具帧则中断并原子回滚。
- **P1-2 提示词冲突清理**：清理 `prompts.py` 与 `agent_engine.py` 关于 `[通用]` 标签的冲突；求导/极值题优先引导调用 `verify_math` 验算。
- **P1-3 沙盒试错优化**：`ai_tool_code.py` / `ai_tool_docs.py` 明确受控有界循环语法、步数/时间上限与报错改写提示。
- **P1-4 请求内密钥缓存**：`user_llm_secrets.py` 引入请求级缓存（`RequestLLMOverride`），认证请求复用查询与解密结果，消除多余 SQLite 查询并恢复 `test_backend_p1_extra.py` 全绿。
- **P2-1 搜索与改写时限收敛**：`research.py` / `research_web.py` 改写单次上限 2.5 秒、多次预搜索共用 8 秒；支持快模型配置分流。
- **P2-2 动画模板库扩充**：拆出 `backend/app/services/agent/viz_template_extra.py`（登记至 `docs/ARCHITECTURE.md`），新增梯度下降等高线、排序对比、切线与黎曼和三大高交互模板，并更新 `viz_verifier.py` 校验。

### 2. 前端画板宿主引擎与主题皮肤（前端研发线）
- 新增 [vizHostRuntime.ts](file:///D:/Projects/study-agent/frontend/src/components/vizHostRuntime.ts) 与重构 [InteractiveCanvasCard.tsx](file:///D:/Projects/study-agent/frontend/src/components/InteractiveCanvasCard.tsx)：
  - 统一 `.card / .mn-card`、`.controls`、`.param-group`、`.btn`、`.slider`、`.num-input`、`.seg`、`.badge`、`.stage`、`.legend`、`.step-note`、`.code-pane` 皮肤样式，补齐 `--bg`、`--accent-soft`、`--warn`、`--positive`、`--negative` 变量透传。
  - 提供 `window.MindNookViz.createPlayer`（dt 帧率无关 + `prefers-reduced-motion`）、`springTo`、`bindDrag`、`bindHover`、`setupCanvas` 及 `postMessage` 实时切换主题（不丢失运行中动画状态）。
  - 390px 移动端常驻画板工具栏，新增“出题检验”联动按钮。

### 3. 门禁与回归证据（2026-12-10）
- 统一门禁 `verify_gate.py --frontend`：`lines`（全部 `<= 600` 行，后端 288 个文本文件最长 600 行）、`arch`（0 错误）、`ruff`、`tsc`、`lint`、`build` 全 `[PASS]`；核心门禁 **168 passed**，含扩展回归共 **333 项通过**。

---

## 三、v3.8 架构与产品方向讨论（Astra 只读评审结论）

- **核心焦点**：「昨天靠提示才会的题，今天换个条件，学生能不能独立做对？」
- **P0 闭环打通**：
  1. 首页「今日 3 分钟复习」与「今日任务」消费同一份到期义务与完成回执，答完同步消项并给出下一步建议（不止展示 `grade.correct`）。
  2. 挑 1 门课、2 类可可靠判定错因打通「找出错在哪一步 → 看一段原文 → 到期换条件再做」，避免一次算错写成长期弱点；同时拉齐 `retention.py` 模型判分与 `knowledge_evidence.py` 六档证据的语义。
- **P1 交互迁移**：`MindNookViz` 试水「先预测 → 操纵图 → 换条件迁移题」；RAG 评测从检索向“论断支持度与拒答”扩展。
- **2C2G 技术债收口**：
  1. 跨入口作答沿用同一原始作答引用与去重键，严防提示后答对记成独立掌握；
  2. 优化 `quick_review.py`（满 3 题提前返回，避免全量拉取活跃记忆在 Python 排序）与 `HomePage.tsx` 并发轻请求；
  3. 严守掌握度唯一写入入口与域边界。

---

## 四、前端与动画美化升级方案（Claude Sonnet 5.5 只读方案，已归档）

> 结合 `impeccable`、`emil-design-eng`、`animate`、`choreograph`、`ui-motion-patterns`、`design-taste-frontend` 六项设计 Skill，严格保留 `paper / night / mist` 三套主题、备案号 `渝ICP备2026031528号` 与单文件 `<= 600` 行红线。

### 1. 现状诊断（影响高级感的 5 处关键问题）
1. **「昨天错的那一步」缺少视觉主角**：`QuickReviewCard.tsx` 限高滚动、每项同权重按钮、作答提交反馈仅一行文字，选项缺非颜色对勾。
2. **首页右侧概览缺少层级**：6 块等权重靠发丝线分割；`CheckinCard.tsx` 存在渐变底与 uppercase 等 AI 味残留，且“到期错题”与快测重复。
3. **动效体系分裂且触及 Layout 属性**：CSS keyframe 与 Motion 混用、`!animate-none` 硬压；`Layout.tsx` `padding-left`、`index.css` `grid-template-columns`、dock `layout="position"` 触发主线程重排；右栏展开同时折叠侧栏并重排聊天正文；`prefers-reduced-motion` 粗暴抹杀全部过渡。
4. **资料库与讲义阅读质感待收口**：资料库列表前叠 4～5 层控件、复选框触屏不可见、骨架屏 `h-48` 跳动；`LessonPage.tsx` 首屏先见工具按钮；`night` 主题代码块用 `bg-text text-ground` 偏刺眼。
5. **交互画板需从“看演示”升级为“教学三步闭环”**：桌面端工具栏默认隐藏、`放大` 弹窗新建 iframe 导致操纵状态丢失、`vizHostRuntime.ts` 圆角硬编码且缺少预测/操纵/观察协议。

### 2. 分波落地路线
- **Phase 1（1–2 天，高颜值低成本 polish，不改业务行为）**：
  - 新建 `styles/motion.css`（统一时长 `--dur-press/fast/base/sheet` 与 `--tint-*` 派生底色，`index.css` 仅加 `@import` 保持 `<= 600` 行）；
  - 降级列表 `hover`（去 `translateY` 与浮影）、`prefers-reduced-motion` 改为“保 opacity 去位移”；
  - `Skeleton variant="rows"` 消除资料库与讲义跳动；资料库行补元信息与触屏复选框；`CheckinCard` 去渐变与 uppercase；
  - 新建 `styles/lesson.css` 优化 `.markdown-lesson` 排版与 `night` 代码块；画板工具栏常显、骨架等高、选项补非颜色对勾。
- **Phase 2（3–5 天，v3.8 闭环交互重构，需先拆分 `AgentWorkspace.tsx` ≤450 行）**：
  - `QuickReviewCard` 升级为 `LoopCard`（`components/home/loop/*`）：三态同卡切换（主角续做卡 → `role=radiogroup` 键盘无动画作答态 + `self_reported_guess` → 正向巩固/温和错因讲解判分态），390px 手机端底部专注抽屉；
  - 右栏 `<1280px` 覆盖式展开不折叠侧栏（待确认）；资料库控件收拢为单行；讲义工具下移、底部吸底操作条、CSS `scroll()` 阅读进度条及 `<Link viewTransition>` 下钻。
- **Phase 3（3–5 天，画板“预测 → 操纵 → 迁移验算”三步卡）**：
  - 拆分 `vizHostRuntime.ts` 为 `components/viz/runtime/{theme,style,sdk,protocol}.ts`，补齐 `--radius-*` / `--status-*` / `--subject-*`；
  - 扩展 `mindnook:phase` / `canvas-interact` / `canvas-outcome` / `canvas-state` 协议，实现同 iframe `clip-path` 原地放大不丢操纵状态，并联动 LoopCard 提交迁移作答证据。

---

## 五、v3.8 P0 后端复习闭环与前端 Phase 1 升级落地（2026-12-10）

### 1. v3.8 P0 后端复习闭环与快测性能优化（后端研发线）
- **快测 2C2G 查询优化与白名单元数据透传**：
  - [quick_review.py](file:///D:/Projects/study-agent/backend/app/services/review/quick_review.py) 在 SRS 到期队列凑满 3 题后直接提前返回，跳过 `LearnerMemory` 活跃记忆全表读取与 Python 排序。
  - 新增模块 [review_metadata.py](file:///D:/Projects/study-agent/backend/app/services/review/review_metadata.py) 与契约 [quick_review.py (schema)](file:///D:/Projects/study-agent/backend/app/schemas/quick_review.py)（已登记至 [ARCHITECTURE.md](file:///D:/Projects/study-agent/docs/ARCHITECTURE.md)），为首页快测列表和开测响应补充 `knowledge_point_id`、`knowledge_point_name`、`source_document_id`、`source_locator`、`independent_count`，答案与解析继续严格留在服务端。
- **独立证据与延迟复测语义对齐**：
  - 对齐 [review.py (router)](file:///D:/Projects/study-agent/backend/app/routers/review/review.py)、[srs.py](file:///D:/Projects/study-agent/backend/app/services/review/srs.py)、[retention.py](file:///D:/Projects/study-agent/backend/app/services/review/retention.py) 与 [knowledge_evidence.py](file:///D:/Projects/study-agent/backend/app/services/knowledge/knowledge_evidence.py)：提示作答或靠猜作答（`self_reported_guess`）保留原始记录但不计入独立做对次数；同一幂等键重试复用原回执；延迟复测与正式六档掌握度边界分离。

### 2. 前端 Phase 1：保留交互动效活力与体验打磨（前端研发线）
- **动效体系与课时阅读质感**：
  - 新增 [motion.css](file:///D:/Projects/study-agent/frontend/src/styles/motion.css) 与 [lesson.css](file:///D:/Projects/study-agent/frontend/src/styles/lesson.css)，并在 [index.css](file:///D:/Projects/study-agent/frontend/src/index.css) 顶部引入（全文件保持 `<= 600` 行）：提供基于合成器属性（`transform` / `opacity`）的 `.mn-press`、`.mn-card-lift`、`.mn-reveal`、`.mn-check-pop` 与 `.mn-skeleton`；保留 `prefers-reduced-motion` 下克制的状态渐变并移除位移循环。
  - [lesson.css](file:///D:/Projects/study-agent/frontend/src/styles/lesson.css) 修正 `night` 主题代码块刺眼亮底问题，配合 [MarkdownAnswer.tsx](file:///D:/Projects/study-agent/frontend/src/components/MarkdownAnswer.tsx)、[MarkdownAnswerBody.tsx](file:///D:/Projects/study-agent/frontend/src/components/MarkdownAnswerBody.tsx) 与 [LessonPage.tsx](file:///D:/Projects/study-agent/frontend/src/pages/LessonPage.tsx) 接入 `.markdown-lesson` 排版与纯 CSS `scroll()` 课时阅读进度条。
- **骨架屏、资料库与首页精简**：
  - [Skeleton.tsx](file:///D:/Projects/study-agent/frontend/src/components/Skeleton.tsx) 新增 `variant="rows"` 结构化行骨架，并在 [LibraryPage.tsx](file:///D:/Projects/study-agent/frontend/src/pages/LibraryPage.tsx) 替换原 `h-48` 色块；[DocumentGroupList.tsx](file:///D:/Projects/study-agent/frontend/src/components/library/DocumentGroupList.tsx) 补齐类型/分块元信息并通过 `.mn-touch-visible` 保证触屏复选框常显。
  - [CheckinCard.tsx](file:///D:/Projects/study-agent/frontend/src/components/home/CheckinCard.tsx) 移除海报渐变与全大写标签；[HomePage.tsx](file:///D:/Projects/study-agent/frontend/src/pages/HomePage.tsx) 将概览统计合并为紧凑三分栏并补充平滑进度条与卡片悬停反馈。
- **快测闭环、微检验与交互画板**：
  - [review.ts (client)](file:///D:/Projects/study-agent/frontend/src/api/client/review.ts)、[review.ts (types)](file:///D:/Projects/study-agent/frontend/src/api/types/review.ts) 与 [QuickReviewCard.tsx](file:///D:/Projects/study-agent/frontend/src/components/home/QuickReviewCard.tsx) 消费后端新增字段，选择题隐藏冗余文本框并补齐非颜色对勾动效，提交后展示下次复测天数、累计独立做对次数与直达资料原文链接。
  - [MicroCheckCard.tsx](file:///D:/Projects/study-agent/frontend/src/components/chat/MicroCheckCard.tsx) 补齐对勾弹入与面板展开动效；[InteractiveCanvasCard.tsx](file:///D:/Projects/study-agent/frontend/src/components/InteractiveCanvasCard.tsx) 与 [vizHostRuntime.ts](file:///D:/Projects/study-agent/frontend/src/components/vizHostRuntime.ts) 统一等高骨架与桌面端常显工具栏，去除 `transition-[height]` 高度抖动并补全语义主题变量透传。

### 3. 门禁与验收记录（2026-12-10）
- 统一门禁 `verify_gate.py --tests tests/test_wave4_quick_review.py tests/test_review.py tests/test_b2_mistake_states.py tests/test_retention.py tests/test_retention_loop.py tests/test_knowledge_evidence.py tests/test_rag_eval.py --frontend` 全项 `[PASS]`：
  - `lines`（全部 `<= 600` 行）、`arch`（0 错误）、`ruff`、`pytest`（**93 passed**）、`tsc`、`lint`、`build` 全绿。
  - 已知既有基线说明：扩展回归中 [test_b1_evidence.py:166](file:///D:/Projects/study-agent/tests/test_b1_evidence.py:166) 要求证据接口返回原始答案（已在 `HEAD` 基线复现，与本次改动无关）。

## 六、v3.8 Phase 2 / 3 收口、文件分类树与门禁验收（2026-12-10，已完成）

- 起点为 `main` 的 `051930b`。后端线负责共享复习义务、回执和试点判分，前端线负责首页复习流程、右栏与画板交互，发布线负责统一验收和打包上线。
- 首个教学试点选择微积分的切线斜率符号和斜率数值。预测、拖动和查看演示只推进界面流程。换条件后由学生提交的作答才进入服务端判分和证据判定，答案在作答前不可见。
- 前端验收包含 390px、不同主题、键盘作答、猜测标记、失败重试、缩放不丢画板状态及减少动态效果偏好。后端验收包含跨入口完成回执、重复提交、提示和猜测语义、考试锁、用户隔离。
- 新增 `tests/test_v38_rag_claim_support.py` 的离线标注样例，验证检索到的中值定理论断能补齐跨页条件、区分单点反例，并保证引用定位与作用域准确；定向测试及 Ruff 通过。该测试不衡量真实模型的论断正确率或拒答率。
- 两条开发线均完成后执行统一门禁及隔离联调，再从验收版本打包上传并记录线上探活。

### 交互设计协商

Sonnet 5.5 主导设计，Hydrogen 对照 Phase 2 / 3 实现核对。参考 Claude Code 和 Codex 的信息层级、侧栏渐进披露和操作反馈，沿用 MindNook 的主题、排版与教学节奏。

首轮草案把几项实质风险列为验收重点：窄屏右栏和资料来源共用覆盖区；按 Esc 只关闭最上层并归还焦点；同一画板放大不重载；切线横拖即时联动且尽量不拦截页面纵向滚动；步骤切换给键盘和读屏用户明确的当前位置。保留按压、勾选、判分和抽屉转场，减少遮罩模糊及导致布局重排的动画。Hydrogen 正逐项核对，待 Sonnet 基于反馈确定发布前范围。

### 初版联调核对

- Sol 已交付最终 [API 契约](checkpoints/v3.8-phase23-api.md)，报告 161 项定向测试通过。主协调独立复跑复习义务、画板判分、R7 执行和资料引用，共 30 项通过。前端 LoopCard 已回传轮次令牌，微积分试点已接入开测与提交接口。
- Hydrogen 的初版通过 14 项隔离浏览器断言。整合验收还需覆盖首页作答后进入今日任务的状态、覆盖层的焦点和顺序、同一画板放大及触屏操作；最终改动合齐后再跑统一门禁。
- Hydrogen 的第二轮在 390×844 隔离预览复现了三处发布前需处理的问题：焦点在画板 iframe 内时 Esc 未退出；带 transform 的祖先会让放大画板定位和可视区异常；触屏纵滑落在切线画布上时页面不滚，尝试 `pan-y` 后可滚但还需区分斜拖。Sonnet 正根据实测反馈收敛发布范围。
- 共享回执与计划记账分别验收：后端测试覆盖首页与 R7 并发提交同一回执、显式传回执后的分钟去重。当前前端仍需核实实际入口如何消费该回执，以及完成后是否正确刷新今日任务，不能以该后端测试替代浏览器联调。

### 最终收口与华为 ICT 大赛目录树整理
- **交互细节收口**：
  - [sdk.ts](file:///D:/Projects/study-agent/frontend/src/components/viz/runtime/sdk.ts)、[protocol.ts](file:///D:/Projects/study-agent/frontend/src/components/viz/runtime/protocol.ts) 与 [InteractiveCanvasCard.tsx](file:///D:/Projects/study-agent/frontend/src/components/InteractiveCanvasCard.tsx)：新增 `mindnook:canvas-escape` 跨帧通知，焦点在隔离画板内部时按 `Esc` 同样可退出放大态并归还焦点；将画布拖动 `touch-action` 收敛为 `pan-y`，避免移动端纵向页面滚动被画布完全拦截。
  - [motion.css](file:///D:/Projects/study-agent/frontend/src/styles/motion.css)：将 `@keyframes mn-reveal-in` 终态收敛为 `transform: none`，消除动画结束后祖先元素残留包含块对 `fixed` 放大浮层的潜在定位影响。
- **结构树与模块分类归档**：
  - 新增 [PROJECT_TREE.md](file:///D:/Projects/study-agent/docs/PROJECT_TREE.md)，面向华为 ICT 大赛评审与团队协作，按「分层架构 + 业务域」对前后端、测试、门禁、运维脚本与文档体系进行树状索引与职责标注。
- **最终门禁与浏览器验收（2026-12-10）**：
  - `verify_gate.py --tests tests/test_v38_review_obligations.py tests/test_v38_slope_transfer.py tests/test_v38_rag_claim_support.py tests/test_wave4_quick_review.py tests/test_r7_plan_execution.py --frontend` 全项 `[PASS]`：`lines`（全部 `<= 600` 行）、`arch`（0 错误）、`ruff`、`pytest`（**30 passed**）、`tsc`、`lint`、`build` 全绿。
  - 隔离浏览器端到端回归 [frontend_v38_phase23_browser.cjs](file:///D:/Projects/study-agent/tests/frontend_v38_phase23_browser.cjs) 全项通过（**14/14 passed**，覆盖 390px、键盘 `radiogroup`、覆盖式右栏、同 `iframe` 放大保状态、`calculus_tangent` 斜率迁移提交、CSP 兼容与 `prefers-reduced-motion`）。

---

## 七、工作台与对话界面三批体验升级（P0 / P1 / P2，2026-12-10）

> 面向华为 ICT 大赛演示与日常高频学习场景，围绕「降低顶栏与装饰重量、突出对话正文与输入主角、保留 60fps 交互动效与五套主题兼容」分三批落地：

### 1. 第一批（P0）：首屏减重与核心交互修正
- **复习条智能折叠**：[LoopCard.tsx](file:///D:/Projects/study-agent/frontend/src/components/home/loop/LoopCard.tsx) 在无到期复习题时收敛为无边框 `h-8` 轻提示行，有题时默认折叠为胶囊点击展开，加载态保持等高骨架避免跳动。
- **顶栏面包屑降噪**：[AgentWorkspaceHeader.tsx](file:///D:/Projects/study-agent/frontend/src/components/chat/AgentWorkspaceHeader.tsx) 将主标题改为轻量面包屑，重命名铅笔改为 hover/focus 显示（支持双击标题重命名），导出收进 `…` 溢出菜单。
- **用户气泡与思考行轻量化**：[ChatMessageItem.tsx](file:///D:/Projects/study-agent/frontend/src/components/ChatMessageItem.tsx) 去掉用户气泡上方「你」标签与重边框（`cartoon` 主题保留边框），操作按钮移至气泡下方右对齐悬停显现（触屏常显）；思考过程改为 13px 淡字行并展示耗时与失败警示圆点，流式态改用轻量文字 shimmer。
- **输入胶囊与弹层定位**：[AgentComposer.tsx](file:///D:/Projects/study-agent/frontend/src/components/chat/AgentComposer.tsx) 修复 `DockPopover` 触发容器 `relative` 锚点定位，发送键改为 36px 圆形按钮并保留按压缩放反馈，`.agent-dock::before` 渐隐高度增至 28px。

### 2. 第二批（P1）：高阶导航、悬浮反馈与侧栏降噪
- **上下文空态欢迎页**：[AgentEmptyWelcome.tsx](file:///D:/Projects/study-agent/frontend/src/components/chat/AgentEmptyWelcome.tsx) 与 [HomePage.tsx](file:///D:/Projects/study-agent/frontend/src/pages/HomePage.tsx) 将 3 条建议移至输入框上方为轻量单行图标入口，结合 `heroCourse` 与 `reviewDue` 生成动态建议。
- **全时段居中悬浮「回到底部」药丸**：[useAgentChat.ts](file:///D:/Projects/study-agent/frontend/src/components/chat/useAgentChat.ts) 暴露滚动距底距离，[AgentWorkspace.tsx](file:///D:/Projects/study-agent/frontend/src/components/chat/AgentWorkspace.tsx) 在距底超过 240px 时于输入区上方居中弹出毛玻璃药丸（仅动画 `opacity` 与 `transform`）。
- **桌面端迷你时间轴刻度尺**：新增 [ChatMessageMinimap.tsx](file:///D:/Projects/study-agent/frontend/src/components/chat/ChatMessageMinimap.tsx)（`>= 1024px` 且来源面板关闭时显示，最多 30 格），支持悬停摘要、点击平滑跳转与 `IntersectionObserver` 当前位置高亮。
- **上下文 Token 与左侧栏降噪**：[AgentComposer.tsx](file:///D:/Projects/study-agent/frontend/src/components/chat/AgentComposer.tsx) 支持顶部逐项移除非默认上下文 token 并显示快捷键轻提示；[Sidebar.tsx](file:///D:/Projects/study-agent/frontend/src/components/Sidebar.tsx)、[Layout.tsx](file:///D:/Projects/study-agent/frontend/src/components/Layout.tsx) 与 [index.css](file:///D:/Projects/study-agent/frontend/src/index.css) 将激活项从实心块改为 `bg-active` 柔底 + accent 图标（`cartoon` 保留实心），新增「＋ 新对话」入口并压缩底部账号与设置区。

### 3. 第三批（P2）：列宽对齐、代码块与下拉列表精雕
- **统一列宽与对齐**：[AgentWorkspace.tsx](file:///D:/Projects/study-agent/frontend/src/components/chat/AgentWorkspace.tsx)、[AgentComposer.tsx](file:///D:/Projects/study-agent/frontend/src/components/chat/AgentComposer.tsx) 与 [ChatMessageItem.tsx](file:///D:/Projects/study-agent/frontend/src/components/ChatMessageItem.tsx) 统一消息列与输入区为 `max-w-3xl`（助手正文保持 `68ch`），消除 390/1024/1440px 下左右边缘错位。
- **代码块圆角 Token 化与流式光标**：[MarkdownAnswerBody.tsx](file:///D:/Projects/study-agent/frontend/src/components/MarkdownAnswerBody.tsx) 改用主题圆角 token（触屏常显复制按钮）；流式助手消息末尾增加仅动画 `opacity` 的温和光标（`prefers-reduced-motion` 下静止）。
- **会话下拉相对时间**：新增 [formatRelativeTime.ts](file:///D:/Projects/study-agent/frontend/src/utils/formatRelativeTime.ts)，[AgentWorkspaceHeader.tsx](file:///D:/Projects/study-agent/frontend/src/components/chat/AgentWorkspaceHeader.tsx) 与侧栏共用相对时间格式并在生成中的会话展示状态圆点。

### 4. 整体验收（2026-12-10）
- `verify_gate.py --frontend` 全项 `[PASS]`（`lines` 全部 `<= 600` 行、`arch` 0 错误、`ruff`、`tsc`、`lint`、`build` 全绿）。
- 隔离浏览器回归 [frontend_v38_phase23_browser.cjs](file:///D:/Projects/study-agent/tests/frontend_v38_phase23_browser.cjs) **14/14 passed**；五套主题、390px 窄屏与 `prefers-reduced-motion` 定向检查通过，桌面流式场景中位帧间隔 **16.7ms**（约 60fps）。

### 5. 全站二级页去模板化体检与收口（2026-12-10）
- [EmptyState.tsx](file:///D:/Projects/study-agent/frontend/src/components/EmptyState.tsx)：非 `cartoon` 主题下将 20+ 二级页的大块填充矩形与居中卡通书堆改为克制的虚线分割与极简短横线（`cartoon` 主题保留插画）。
- [QuickAskFab.tsx](file:///D:/Projects/study-agent/frontend/src/components/quickAsk/QuickAskFab.tsx) 与 [motion.css](file:///D:/Projects/study-agent/frontend/src/styles/motion.css)：右下角「问 AI」按钮改用轻盈毛玻璃胶囊，消除客服弹窗感。
- [s4.css](file:///D:/Projects/study-agent/frontend/src/styles/s4.css) 与 [PaperAnalysisPage.tsx](file:///D:/Projects/study-agent/frontend/src/pages/PaperAnalysisPage.tsx)：桌面端页头按钮高度从 `48px` 收拢至 `36–38px` 并增加顶栏底部分割线，论文研究分栏改为紧凑分段胶囊。
