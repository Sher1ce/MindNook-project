# 前端结构与质量审计（health-frontend）

> 只读审计：未改源码、未改数据、未 commit，未执行 build，未打开浏览器。
> 所有结论来自源码静态阅读、`grep`/`wc` 与现有 `frontend/dist` 产物快照；不证明运行时行为或测试覆盖。

## 0. 审计快照

| 项 | 值 |
|---|---|
| 审计时间 | 2026-11-13 19:11–19:26（Asia/Shanghai） |
| HEAD | `a980b50`（2026-11-13 19:07:01，`docs(release): 记录用户决定——不催发正式版...`） |
| 工作区 | 前端 15 个已修改文件 + 3 个未跟踪新组件（S4 页头改造并行进行中），本报告基于**工作区**，不是 HEAD |
| 未提交的前端文件 | `PageHeader.tsx`、`ActionMenu.tsx`、`Sidebar.tsx`、`SubjectDocumentRow.tsx`、`LibraryPage.tsx`、`SubjectDetailPage.tsx`、`index.css`、`s4.css`、`CategoryDialogs.tsx`、`CategoryTreePanel.tsx`、`PaperComparePicker.tsx`、`KnowledgeHeatmapPage.tsx`、`PaperAnalysisPage.tsx`、`TodayTasksCard.tsx`、`WeekGoalCard.tsx`；新增未跟踪：`ConfirmActionDialog.tsx`、`library/DocumentDeleteDialog.tsx`、`library/DocumentMoveDialog.tsx`（`git diff --stat`：+246/−123，不含新增文件） |
| `SubjectDetailPage.tsx` | HEAD 928 行，工作区 934 行（S4 未提交 +6）；本文引用**工作区**行号 |
| dist 快照 | 审计期间被并行任务重建于 19:19:12（不是我执行的 build）；`frontend/dist` 已 gitignore，主 chunk 为 `index-E5kfIL84.js` |
| 规模 | `frontend/src` 163 个 `.ts/.tsx`（24,004 行）+ 2 个 CSS（561 行）= 165 文件 / 24,565 行；26 个页面、109 个组件文件 |
| 阈值现状 | >900 行 4 个：`types.ts` 1411、`LearningPage.tsx` 1360、`client.ts` 1275、`SubjectDetailPage.tsx` 934；>600 行另加 `ChatPage.tsx` 755 |

参考文档：`docs/QUALITY-EXEMPTIONS.md`、`docs/ARCHITECTURE.md`、`docs/design/ia-and-automation-spec.md`、`docs/DEVNOTES_FRONTEND.md`。

## 1. 结论总览

| 级别 | 数量 | 条目 |
|---|---:|---|
| **P0** | 0 | 未发现会导致数据损坏、核心流程不可用或安全问题的前端缺陷 |
| **P1** | 3 | ①4 个巨石文件且质量豁免 2026-12-12 到期；②首屏主包 1.24 MiB、20 个路由页面全部 eager；③cartoon 皮肤「已订正」文字色对比度 3.87:1（低于 AA 4.5） |
| **P2** | 6 | ①SubjectDetail 进入即预取 9 个接口；②主题 token 被历史组件绕过、`theme.ts` 卡通的色板/圆角已过期；③菜单/确认框/按钮/卡片交互实现重复；④错误处理与请求出口不统一；⑤Service Worker 预缓存全部 3.17 MB 资源；⑥抽屉/资料选择器焦点与键盘语义缺口 |
| **P3** | 5 | ①死代码（6 函数、15 个 API 方法、18 个类型等）；②字号 token 失效、392 处任意 px；③题目类型形状重复、双 Tailwind 配置；④装饰图标缺 `aria-hidden`、`role="alert"` 偏多；⑤质量豁免表基线漂移、前端 ESLint 长期 SKIP |

总体判断：**前端工程底子不差**——统一 `ApiError`、统一 `Button/Modal/EmptyState/Toast`、统一主题变量、可访问性属性覆盖远超一般项目（256 个 `aria-label`、661 个 aria 属性、5/5 图片有 alt、无 `console.log`/`any`/`@ts-ignore`）。主要债务集中在 4 个历史巨石文件、历史页面（Writing*/Chat/DocumentSelect）绕过设计系统，以及「大而全」的首屏包。

---

## 2. 巨石文件（P1）

### 2.1 `api/types.ts` — 1411 行 / 170 个类型导出 / 101 个文件引用

内部结构（按实际声明行号）：

| 区段 | 行范围 | 行数 | 类型数 | 内容 |
|---|---:|---:|---:|---|
| 基础/系统/写作/资料包 | 1–86 | 86 | 12 | `KnowledgePack`、`Writing*`、`Health`、`Stats` |
| 资料与分类 | 87–176 | 90 | 10 | `Chapter`、`Classification*`、`Document`、`Subject`、`OcrPreview`、`ArchiveJob` |
| 对话/研究 | 177–301 | 125 | 18 | `ChatSession/Message`、`Research*`、`Citation`、`ChatContext` |
| 题目/测验 | 302–373 | 72 | 8 | `Question`、`Quiz`、`QuizResult`、`QuestionVariant` |
| 复习/卡片 | 374–447 | 74 | 8 | `Review*`、`Card`、`WebResult`、`ArxivResult` |
| 掌握度/证据/知识点 | 448–582 | 135 | 18 | `Mastery*`、`KnowledgeEvidence`、`KnowledgePoint`、`Cram*` |
| 摘要/好题/今日 | 583–647 | 65 | 9 | `DocumentSummary`、`GoodQuestion*`、`Today*` |
| 单词/画像 | 648–723 | 76 | 10 | `Word*`、`LearnerProfile` |
| 论文 | 724–801 | 78 | 9 | `Paper*`、`Compare*` |
| 课程 | 802–894 | 93 | 9 | `Course*`、`Lesson*` |
| 学习闭环 | 895–1080 | 186 | 24 | `Learning*`、`DailyPlan*` 前身、报告草稿 |
| 名言/检索/报告 | 1081–1241 | 161 | 20 | `Quote*`、`SearchResult`、`LearningReport`、`Retention*` |
| 错题三态（B2） | 1242–1353 | 112 | 11 | `Mistake*`、`SourceRef`、`AttemptRef` |
| 每日计划（B2） | 1354–1411 | 58 | 4 | `DailyPlan*` |

拆分方案（新增 `frontend/src/api/types/`，`types.ts` 退化为 barrel）：

| 新文件 | 来源行 | 预计行数 |
|---|---:|---:|
| `types/base.ts` | 1–86 | ~86 |
| `types/document.ts` | 87–176 | ~90 |
| `types/chat.ts` | 177–301 | ~125 |
| `types/quiz.ts` | 302–373 | ~72 |
| `types/review.ts` | 374–447 | ~74 |
| `types/knowledge.ts` | 448–647 | ~200 |
| `types/words.ts` | 648–723 | ~76 |
| `types/paper.ts` | 724–801 | ~78 |
| `types/course.ts` | 802–894 | ~93 |
| `types/learning.ts` | 895–1080 | ~186 |
| `types/insight.ts` | 1081–1241 | ~161 |
| `types/mistake.ts` | 1242–1411 | ~170 |

**导出兼容**：`types.ts` 只保留 `export type * from "./types/document"` 等 12 行 barrel（TS 5.0，`isolatedModules` 下类型 `export *` 合法）。101 个现有 `import type { X } from "../api/types"` 调用点零改动。落盘前先做一次重名扫描（本文件内已存在 `LearningQuestion`/`Question` 等相近名，但跨域类型名目前不冲突）。风险低（纯类型、无运行时），预估 2–3h。

### 2.2 `api/client.ts` — 1275 行 / 146 个 `api.*` 方法 / 72 个文件引用

内部结构：

| 区段 | 行范围 | 行数 | 内容 |
|---|---:|---:|---|
| imports | 1–97 | 97 | 90 个类型导入 + 3 个 utils |
| HTTP 内核 | 98–156 | 59 | `ApiError`、`request`、`checkDocumentImport`、`json/id/remove` |
| SSE / 流式 | 157–458 | 302 | `StreamUnsupportedError`、`streamMessage`、`consumeEventStream` |
| 课程域 | 459–677 | 219 | 课程生成/课时/练习/tutor 流 + 非流式回退 |
| 论文/写作超时 | 678–697 | 20 | `writingRequest`（60/120s）、`paperRequest`（100/130s） |
| URL / 文档 | 698–723 | 26 | `documentRawUrl`、`archiveMarkdownUrl`、archive API、`ocrPreview`、`listDocuments` |
| B2 归一化 | 724–929 | 206 | 错题三态 10 个 + 每日计划 3 个 normalize 函数 |
| `api` 对象 | 930–1275 | 346 | 146 个方法（文档/聊天/测验/复习/知识/学习/单词/论文…） |

拆分方案（新增 `api/http.ts`、`api/sse.ts`、`api/domains/*`）：

| 新文件 | 来源 | 预计行数 |
|---|---|---:|
| `api/http.ts` | 98–156 | ~60 |
| `api/sse.ts` | 157–458 | ~300 |
| `api/domains/courses.ts` | 459–677 | ~220 |
| `api/domains/papers.ts` | 678–697 + 论文方法 | ~60 |
| `api/domains/catalog.ts` | 698–723 + 文档/学科/章节/包/归档/OCR 方法 | ~220 |
| `api/domains/mistakes.ts` | 724–929 归一化 + 错题方法 | ~250 |
| `api/domains/learning.ts` | 课程别名 + 学习/报告/计划方法 | ~180 |
| `api/domains/chat.ts` / `quiz.ts` / `review.ts` / `knowledge.ts` / `words.ts` / `system.ts` | 其余 `api` 方法 | 各 60–140 |
| `api/index.ts` | 组装 `{ ...catalogApi, ...learningApi, ... }` | ~50 |
| `api/client.ts` | barrel：re-export `request`/`ApiError`/`streamMessage` 等 + `api` | ~25 |

**导出兼容**：`client.ts` 仍是唯一公共入口；`request`、`streamMessage`、`streamCourseTutor`、`generateLessonBlocks`、`documentRawUrl`、`archiveMarkdownUrl`、`ocrPreview`、`listDocuments`、`checkDocumentImport`、`ApiError`、`StreamUnsupportedError` 全部原样 re-export；`api` 对象由 domain 子对象展开，146 个方法名不变。`ApiError` 必须只在一个模块定义一次，否则 `instanceof`（17 处）会跨模块失效。

顺带可消掉的重复：`streamMessage`（272–315）与 `streamCourseTutor`（528–570）有约 40 行相同的 fetch/404-501/Content-Type/`StreamUnsupportedError` 前置逻辑，可抽 `openEventStream()`；`json()` 还在 `api/categories.ts:37`、`components/teaching/api.ts:90` 各复制了一份。

风险中等（改动面大、无前端测试），预估 5–6h；分两步做（先抽 http/sse，再迁 domain 方法），每步跑 `npx tsc --noEmit` 并 smoke 聊天流式、课程生成、错题/计划页。

### 2.3 `pages/LearningPage.tsx` — 1360 行 / 单文件 1 个导出 / 1055 行页面组件

内部结构：

| 区段 | 行范围 | 行数 | 内容 |
|---|---:|---:|---|
| imports | 1–58 | 58 | 22 个组件/工具 + 15 个类型 |
| 本地类型与工具 | 59–188 | 130 | `LearningSessionState`、`isUnavailable`、`errorMessage`、`strip*Heading`、`normalizeStartBlocks/Progress`、`loadCompatibleSession` |
| `Breadcrumb` | 189–203 | 15 | 与 `PageHeader` 的 `breadcrumbs` prop 重复 |
| `LearningSummary` | 204–305 | 102 | 学习小结卡片 |
| 页面 state | 307–363 | 57 | 18 个 `useState` + 7 个 `useRef`（另有 5 个 `useEffect`/3 个 `useCallback`/1 个 `useMemo`） |
| 主加载 effect | 364–464 | 101 | 兼容会话 + 正式接口 + 助手 |
| 派生值 | 465–521 | 57 | active block/lesson、nextBlock、进度 |
| teach effect | 522–597 | 76 | 讲义加载与三级回退（API→block→lesson） |
| checkpoint/深度/风格 | 598–688 | 91 | 检查点状态、换讲法确认 |
| 提交与动作 | 689–822 | 134 | `submitAnswer`、`retryQuestion`、`summarizeBlock`、`goNext`、`finish` |
| 小结/加载/错误/空态 | 823–954 | 132 | 4 个渲染分支 |
| 页头/进度 | 955–996 | 42 | `PageHeader` + 进度条 |
| 主内容 JSX | 997–1271 | 275 | 讲义卡（1003–1111）、题目区（1113–1192）、块完成卡（1193–1262） |
| 侧栏 | 1273–1334 | 62 | 助教卡、学习路径、深度/风格控制 |
| Modals | 1335–1360 | 26 | 换深度确认、归纳师面板 |

拆分方案（页面文件保留 `export function LearningPage()` 编排 + 两个 Modal）：

| 新文件 | 来源 | 预计行数 |
|---|---|---:|
| `hooks/useLearningSession.ts` | 307–363、364–464、465–521 | ~230 |
| `hooks/useLearningTeach.ts` | 522–597、598–688 | ~180 |
| `components/learning/LearningSummaryPanel.tsx` | 204–305 + 823–836 | ~120 |
| `components/learning/LearningLecturePanel.tsx` | 1003–1111 | ~110 |
| `components/learning/LearningQuestionsPanel.tsx` | 1113–1192 | ~80 |
| `components/learning/LearningNextStepCard.tsx` | 1193–1262 | ~70 |
| `components/learning/LearningAside.tsx` | 1273–1334 | ~65 |
| `components/learning/LearningProgressHeader.tsx` | 955–996 | ~45 |
| 复用 `PageHeader breadcrumbs` | 189–203、957–966 | −15 |

**导出兼容**：`App.tsx` 只 import `{ LearningPage }`，只要页面文件保留该导出即可；hooks 返回显式对象（`session/loading/error/reload` 等），组件用 props 传 `session/activeBlockId/...`，不引入新 Context。拆分后页面约 350–420 行。风险中等（教学主流程、回退分支多），预估 7–9h；建议先补一条手工验收清单（正常课程、无课程、无讲义、兼容模式、换深度、提交/重试）。

### 2.4 `pages/SubjectDetailPage.tsx` — HEAD 928 / 工作区 934 行 / 780 行页面组件

内部结构：

| 区段 | 行范围 | 行数 | 内容 |
|---|---:|---:|---|
| imports | 1–64 | 64 | 22 个组件 + 类型 |
| 5 个 fetcher | 65–78 | 14 | subject/documents/knowledge/courses/due |
| `useSubjectResource` | 79–110 | 32 | 通用异步资源 hook（本文件用了 7 次） |
| `ResourceState` | 111–152 | 42 | loading/error/children 三态 |
| 页面 state/actions | 153–306 | 154 | 9 个资源 + 8 个状态 + 5 组动作（生成知识点/课程/自测/归档/导入） |
| 页头/统计 | 307–435 | 129 | back/upload/stats |
| 标签导航 | 436–468 | 33 | 6 个 tab |
| 资料面板 | 469–496 | 28 | documents tab |
| 知识点面板 | 497–544 | 48 | knowledge tab |
| 课程面板 | 545–578 | 34 | courses tab |
| 学习面板 | 579–650 | 72 | learning tab |
| 记录面板 | 651–787 | 137 | 筛选 + 时间线（本次最大的 tab） |
| 归档面板 | 788–933 | 146 | 归档列表/操作 |

拆分方案：

- `hooks/useSubjectResource.ts`（79–110）+ `components/AsyncSection.tsx`（111–152），供其它页复用；
- `components/subject/SubjectStats.tsx`（409–435）；
- `components/subject/SubjectTabNav.tsx`（436–468）；
- `components/subject/SubjectDocumentsPanel.tsx`（469–496，props：`subjectId/documents/onRefresh`）；
- `SubjectKnowledgePanel.tsx`（497–544）；
- `SubjectCoursesPanel.tsx`（545–578）；
- `SubjectLearningPanel.tsx`（579–650）；
- `SubjectRecordsPanel.tsx`（651–787，props：`subjectId` + 自带筛选状态）；
- `SubjectArchivesPanel.tsx`（788–933）。

**导出兼容**：页面仍 `export function SubjectDetailPage()`；各面板 props 显式、不依赖页面闭包；`useSubjectResource` 可先留在页面文件，等其它页迁移后再上提。拆完页面约 280–330 行。

**冲突风险高**：该文件正在被 S4 并行修改（工作区 +10/−4 行），`PageHeader`/`ActionMenu`/`s4.css` 也在改。**建议等 S4 合入后再做**，否则冲突概率高。

---

## 3. 组件重复（P2 / P3）

### 3.1 重复组清单

| # | 重复组 | 现状证据 | 建议公共件 | 级别 |
|---|---|---|---|---:|
| 1 | 面板容器绕过 `Card` | `Card` 仅 5 行；29 处直接写 `rounded-panel border border-line bg-ground`（PaperCompare 7、SubjectDetail 6、其余 14 文件各 1–2）；另有 24 处 `bg-white`（见 §7） | `Card` 增 `padding`/`tone` 变体，或 `Panel` | P2 |
| 2 | 链接伪装成按钮 | 14 处 `<Link className="button-secondary ...">`，高度混用 `h-9` 与 `min-h-11`：`LearningPage.tsx:291/869/925/932/939`、`CourseDetailPage.tsx:79/106/194`、`LessonPage.tsx:182/208`、`EquipmentGrid.tsx:131`、`ReviewPage.tsx:214` | `ButtonLink`（`asChild` 或 `LinkButton`） | P2 |
| 3 | 手写按钮 | 95 个原生 `<button>`；其中 24 处重复同一串 `transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] disabled:active:scale-100`（SubjectsPage 5、LibraryPage 2、WordPractice 2、DocumentSelect 2、ClassifyConfirm 2…） | `Button`/`IconButton`，或抽 `interactive()` class helper | P2 |
| 4 | 自定义菜单 | `ActionMenu` 仅 4 处使用；`SubjectsPage.tsx:103–110` 和 `CategoryTreePanel.tsx:294–328` 各自实现「外部点击关闭 + Escape + 定位 + portal」；SubjectsPage 弹层还是 `bg-white rounded-lg` | 统一到 `ActionMenu` 或抽 `useDismissableLayer` | P2 |
| 5 | 确认框两套范式 | `ConfirmActionDialog` 仅 4 处使用（CategoryTreePanel、DocumentDeleteDialog、SubjectDocumentRow ×2）；7 处仍用阻塞式 `window.confirm`（`ArchiveHistory.tsx:31`、`CardsPage.tsx:67`、`ChatPage.tsx:336`、`QuizPage.tsx:96/135`、`SubjectsPage.tsx:59/70`）；`NotesArchivePage.tsx:125–129` 又手写一套 | 全部改用 `ConfirmActionDialog`（表单场景可保留 Modal 内两步确认） | P2 |
| 6 | 对话框表单内核 | 47 个文件有 `[error,setError]`，25 个组件用 `Modal`；`CategoryDialogs.tsx` 3 个对话框、`CourseWizardModal`、`ImportModal`、`SubjectModal`、`DocumentMoveDialog`、`ConfirmActionDialog` 各自维护 `busy/lock/error` | `useAsyncAction` + `DialogForm`（统一 busy/lock/error/role=alert） | P3 |
| 7 | 状态徽章 | `Badge` 之上有 4 套：`CourseStatusBadge`（课程/课时 ×2）、`MistakeStatusBadge`、`MasteryStatusBadge`、`UnderstandingState`；颜色映射又散在 `utils/courses.ts`、`utils/mistakeStates.ts`、`components/MasteryStatusBadge.tsx` | 保留领域 meta，抽 `StatusBadge`（tone/icon/label/aria） | P3 |
| 8 | 空态 | 56 处 `<EmptyState>`（好）；仍有 13 处内联小空态（`KnowledgeDetails.tsx:140/142`、`WordSearch.tsx:56–57`、`WordExamples.tsx:86`、`WritingCompare.tsx:51`、`WritingReport.tsx:35` 等） | `InlineEmpty`（text-only 小空态） | P3 |
| 9 | 统计块 | `StatTile` 3 个页面在用；`SubjectDetailPage.tsx:409–435` 自己写 `<dl>`，`WritingHistory.tsx:73` 自己写 5 列指标卡 | 统一 `StatTile`/`StatGrid` | P3 |
| 10 | 弹层 | 38 处 `<Modal>`（好）；抽屉 `LibraryCategoryLayout.tsx:116–128` 用 `role="dialog"` 的 div，`QuickAskPanel`/`Sidebar` 用原生 `<dialog>` | 抽屉改原生 `<dialog>` 或加焦点陷阱 | P2（见 §8） |

### 3.2 判断

重复主要不是「没有公共件」，而是**历史文件不知道公共件存在**：`Button/Modal/EmptyState/Toast/Card/ActionMenu/ConfirmActionDialog` 都已具备，但 Writing 系列、Chat、DocumentSelect、SubjectsPage、CategoryTreePanel 仍各自手写。优先把**高复用、低风险**的 `LinkButton` 和 `ConfirmActionDialog` 推平，再迁移面板/按钮；状态徽章与统计块收益低，可延后。

---

## 4. 请求一致性（P2）

### 4.1 出口统计

| 指标 | 数量 | 说明 |
|---|---:|---|
| 全源码 `fetch(` | 7 | 5 处在 `client.ts` 内（request、chat stream、course tutor ×2、report pdf），2 处在页面/组件 |
| 走 `api/client.ts` 的文件 | 72 | `import { api }` 47 个文件；`api.` 调用 208 处 |
| 直接使用 `request()` 的模块 | 3 | `client.ts`、`api/categories.ts`、`components/teaching/api.ts`；`NotesArchivePage.tsx:53` 还直接 `request<ArchivePage>` |
| 绕过 `api` 对象的外部 `fetch` | 2 | `ArchiveDialog.tsx:87`（归档 Markdown 下载）、`PaperComparePage.tsx:94`（对比导出） |
| `api` 方法总数 / 从未被 `api.X` 调用 | 146 / 15 | 见 §5.2 |
| 后端端点未进 `api` 对象 | 2 | `/notes/archive`（NotesArchivePage 内联 request）、`/papers/comparisons/{id}/export`（页面硬编码 fetch） |

**好的部分**：所有 JSON 请求都过 `request()`（`client.ts:108–144`），统一处理网络失败、非 JSON、`{detail:string}` 与 B2 `{detail:{code,message}}`、AbortError、状态码；流式接口有 `StreamUnsupportedError` 回退；15 个 `api` 方法虽未被调用，但请求层没有第三套实现。

### 4.2 不一致点

| # | 不一致 | 证据 | 影响 |
|---|---|---|---|
| 1 | 错误类型不统一 | `request` 抛 `ApiError`；`ArchiveDialog.tsx:87–93` 抛普通 `Error`；`PaperComparePage.tsx:94–99` 自己解析 `detail` 后抛 `Error` | 调用方只能 `instanceof Error`，全仓仅 17 处检查 `ApiError`，无法按状态码/错误码分流 |
| 2 | 错误文案提取重复 | 5 个本地实现：`LearningPage.tsx:91`、`InsightsCards.tsx:32`、`SummarizerPanel.tsx:25`、`NotesArchivePage.tsx:25`、`WordExamples.tsx:9`；其余大量 `error instanceof Error ? error.message : ...` | 文案与降级策略漂移；`WordExamples` 的 409/503/504 映射无法复用 |
| 3 | 展示面不统一 | 218 个 catch：toast 86、`setError` 28、静默/回退 53、其它 51；`Toast.tsx:15` 对非 Error 用 `String()`（对象会显示 `[object Object]`） | 同类失败有时弹 toast、有时内联 `role="alert"`、有时静默；用户感知不一致 |
| 4 | 超时策略不统一 | 仅 `writingRequest`（60/120s）和 `paperRequest`（100/130s）有超时（`client.ts:678–697`）；普通请求与 SSE 无超时，仅靠调用方 AbortSignal | 长请求可能无限等待 |
| 5 | base path 两套 | `request` 自动加 `/api`；`documentRawUrl`/`archiveMarkdownUrl` 返回带 `/api` 的完整路径；PaperComparePage 手写 `/api/...` | 改前缀时容易漏改；建议 URL helper 统一返回相对路径或统一完整路径 |
| 6 | 端点注册不一致 | 两个端点只存在于页面（见 4.1）；`api.categories` 在独立模块而非 `api` 对象 | 查找/复用/测试入口分散 |

建议：新增 `utils/errors.ts` 的 `toErrorMessage(cause, fallback)` 与 `ApiError` 状态码映射；把两个 blob 下载收敛为 `api.downloadArchiveMarkdown()` / `api.exportPaperComparison()`（内部返回 `Blob`，错误统一 `ApiError`）；`NotesArchivePage` 的列表接口提进 `api`。预估 3–4h，冲突低。

---

## 5. 未使用代码（P3）

口径：导出名在**全仓其它文件**中无引用，且定义文件内除声明外无使用；类型导出额外检查是否仅被同文件引用。

### 5.1 完全未引用（6 个函数 / 1 个 import / 1 个孤儿文件）

| 符号 | 位置 | 说明 |
|---|---|---|
| `isMasteryStatus` | `components/MasteryStatusBadge.tsx:45` | 无调用 |
| `contextHasTarget` | `components/quickAsk/QuickAskContext.tsx:225` | 无调用 |
| `findLesson` | `utils/courses.ts:296` | 无调用 |
| `normalizePlanKind` | `utils/dailyPlan.ts:16` | 无调用 |
| `isObjectiveQuestion` | `utils/learning.ts:40` | 无调用 |
| `mistakeStatusLabel` | `utils/mistakeStates.ts:47` | 无调用（`mistakeStatusMeta` 直接取 label） |
| 未使用 import `Flame` | `components/TodayTasksCard.tsx:3` | 唯一一个真正未使用的 import |
| `pages/WordsPage.tsx` | 1 行 | `export { WordsTab as WordsPage }`；App 的 `/words` 已 302 到 `/english?tab=words`，无任何引用 |

### 5.2 `api` 对象中从未被调用的方法（15 个）

| 行 | 方法 | 行 | 方法 |
|---:|---|---:|---|
| 966 | `verifyMistakeRedo` | 1186 | `profileInsights` |
| 1032 | `updateChapter` | 1234 | `variant` |
| 1033 | `deleteChapter` | 1235 | `quizAttemptAnswers` |
| 1038 | `listWritingTasks` | 1239 | `deleteQuiz` |
| 1093 | `recomputeKnowledgePoint` | 1260 | `retentionFromWrong` |
| 1094 | `createKp` | 1269 | `deleteReview` |
| 1095 | `updateKp` |  |  |
| 1096 | `deleteKp` |  |  |
| 1109 | `courseProgress` |  |  |

说明：`retentionFromWrong` 的内部逻辑已被 `learningSubmit` 内联调用（`client.ts:1129–1133`），方法本体是重复出口；其余可能是后端契约预留。前端零调用、后端也未被前端触达，可标记 deprecated 或删除；保守做法是保留但注明「未接线」。

### 5.3 无外部消费者的类型（18 个）

`types.ts:32 WritingDimension`、`:197 ResearchStageName`、`:368 QuizAttempt`、`:471 MasteryMapWeakPoint`、`:498 EvidenceSource`、`:561 CramKnowledgeItem`、`:570 CramWordItem`、`:577 CramItem`、`:631 TodayCategory`、`:724 PaperContent`、`:745 PaperCheckQuestion`、`:765 CompareCell`、`:1082 QuoteCategory`、`:1085 Quote`、`:1165 WeeklyReportStats`、`:1207 RetentionFailedItem`、`:1267 MistakeOriginSnapshot`、`:1395 DailyPlanDeferred`。

注意：它们多数仍被**同文件**其它类型引用（如 `EvidenceSource` 被 `KnowledgeEvidence` 用），不是完全死代码；属于「导出过度」。可保留为契约文档，或在 barrel 拆分时降级为文件内类型。

### 5.4 其它

- **仅内部使用的导出 61 个**：如 `client.ts` 的 `listCourses/listCoursePage/getCourse/.../getCourseProgress`（被同文件 `api` 对象引用）、`paperRequest`、`types.ts` 的多数内部类型、`api/categories.ts CategoryTree`。可改为非 `export`，减少公共面。
- **未引用的 Tailwind 主题组**：`frontend/src/tailwind.config.js:15–25` 的 `subject.*`、`status.*` 颜色，全仓 0 个 `bg-subject-*`/`text-status-*` 类；`status` 实际通过 `positive/negative/warning` 使用。
- **未引用的 CSS token（14 个）**：`index.css:37`（`--sidebar-width/--gap/--pad`）、`:47`（`--fs-title/--fs-greeting/--fs-section/--fs-kpi`）、`:35/:84`（`--sidebar-active-text`）、`:43/:65/:90/:109/:130`（`--illus-cream`，只定义未使用）。其中 `--fs-*` 的失效与 392 处任意 px 的字号直接相关（见 §7）。
- **静默 catch**：53 处，绝大多数有注释且是合理降级（localStorage 不可用、SSE 取消、已提交成功后的刷新失败）；`.catch(() => {})` 9 处集中在流取消与 `KnowledgePage.tsx:43` 章节名加载，不构成正确性问题。

### 5.5 质量门禁与文档漂移（P3）

- `docs/QUALITY-EXEMPTIONS.md:36–40` 的前端登记仍写 `LearningPage 1382`、`SubjectDetailPage 1024`，而当前工作区是 **1360 / 934**（HEAD 928）；`types 1411`、`client 1275`、`ChatPage 755` 与现状一致。登记规则要求「缩短后同步下调上限；已降至 ≤600 必须移除登记」（`QUALITY-EXEMPTIONS.md:17`），当前表未同步，属于治理记录漂移，不影响本次结论但会误导下次门禁。
- `QUALITY-EXEMPTIONS.md:7` 明确「当前没有 ESLint 配置，`npx eslint src` SKIP」：`frontend/package.json` 无 eslint 依赖，仓库也没有 `eslint.config.*`/`.eslintrc*`。前端目前只有 `tsc --noEmit` 把关，未使用变量、Hooks 依赖、a11y 规则都无自动检查。
- 四个 >900 行文件都已在表中登记（12-12 到期）；到期前若未拆分，质量门禁会转为 FAIL。

### 5.6 类型形状重复（P3）

同一个「题目」概念有 4 套声明：`Question`（`types.ts:307`，最完整）、`LearningQuestion`（`:936`，`options?: unknown` 兼容形态）、`PaperCheckQuestion`（`:745`）、`MistakeResult.question` 的内联对象（`:599`）。`Document` / `DocumentDetail` / `ResearchIngestResult` 也有部分字段重叠。拆分 `types.ts` 时可先抽 `QuestionBase`（`id/stem/type/options`）让前两者复用，`MistakeResult.question` 改为 `Pick<Question,...>`；不要强合并 `Question` 与 `LearningQuestion`（一个来自题库、一个来自学习接口，字段宽容度不同）。

## 6. 包体积与性能（P1 / P2）

### 6.1 产物快照（19:19 build，gitignored）

| 文件 | 原始 | gzip | 占比 |
|---|---:|---:|---:|
| `index-E5kfIL84.js`（主包） | 1,298,620 B（1.24 MiB） | 383,403 B | 68% of assets |
| `index-DwcTNFcM.css` | 91,114 B | 18,136 B | 其中 KaTeX CSS 约 24 KB 被并入 |
| mermaid 相关 6 chunk（`slim`+`inline`+4×`index`+`source-view`） | 452,994 B | 163,310 B | 懒加载，合计 24% |
| `WritingCompare` chunk | 4,907 B | — | 已懒加载 |
| `dist/katex/fonts` | 1.2 MB / 60 个 woff2 | — | 仅在公式页按需下载，但会被 SW 全量预缓存 |
| **dist 总计** | **3.3 MB** | JS+CSS 约 578 KB | — |

主包内已确认包含：`katex`/`remark`/`rehype` 标记、页面文案（抽查「论文对比」「学习小结」「学科归档」均命中），说明**路由页面与 Markdown/KaTeX 都在首屏主包里**。

### 6.2 静态性能结论

1. **路由未拆包（P1）**：`App.tsx:6–27` 静态 import 20 个页面模块，30 条 `<Route>`（含重定向/兜底）全部 eager；全仓只有 `WritingCompare` 与 mermaid 使用 `lazy/import()`（`WritingHistory.tsx:9`、`MarkdownAnswer.tsx:15–17`）。pages 目录 26 个页面共 7,175 行（占 src 30%），加上页面独占组件，预计路由级 `React.lazy` + `Suspense` 可把主包原始体积降 30–40%（粗略估算，需构建实测）。
2. **KaTeX/ReactMarkdown 全量进主包**：`MarkdownAnswer.tsx:1–7` 静态导入 `react-markdown/remark-gfm/remark-math/rehype-katex`；`index.css:2` 又把 `katex.min.css` 并进全局 CSS。只有部分页面真正渲染公式，可考虑把 `MarkdownAnswer` 做成 `lazy` 边界（或至少把 KaTeX CSS 改为按需加载）。
3. **Service Worker 预缓存全部产物（P2）**：`vite.config.ts:38–52` 的 `offlineShell` 把 dist 下所有文件写进 `FILES` 并 `cache.addAll`。当前 `sw.js` 预缓存 **102 个文件 / 3,167,390 B**，包括 mermaid 6 个 chunk、60 个 KaTeX 字体、所有图标；首次安装后会把本可懒加载的资源全部下载一遍。建议只预缓存 `index.html` + 主 JS/CSS + 字体，其余走 runtime cache（或设置总体积上限）。
4. **SubjectDetail 进入即打 9 个请求（P2）**：`SubjectDetailPage.tsx:176–184` 创建 7 个 `useSubjectResource`（subject/documents/knowledge/courses/events/due/archives）+ `useDailyInsight` + `useWeeklyInsight`，每个资源在 effect 中立即请求（`79–110`），即使用户停留在「资料」tab。建议按 tab 懒加载（`enabled` 参数）或至少在 `records`/`archives` tab 激活时再取。
5. **没有 manualChunks / 预加载策略**：`vite.config.ts` 无 `rollupOptions.output.manualChunks`，React、KaTeX、Markdown 与业务代码混在主包；`index.html` 只 preload 主 JS/CSS，没有 modulepreload 懒 chunk（按需加载时会有一次往返，可接受）。
6. **字体**：4 个 woff2 共 84 KB，`font-display: swap`，无问题。

### 6.3 裁剪优先级

路由懒加载（收益最大、改动最小）→ SW 选择性预缓存 → Markdown/KaTeX 延迟 → manualChunks（可选）。不建议先做细粒度 vendor 拆包，收益/风险比低于路由拆分。

---

## 7. 样式体系（P2 / P3）

### 7.1 五皮肤变量覆盖

- 5 套皮肤：`paper`（默认）、`sunny`、`night`、`mist`、`cartoon`，注册表在 `theme.ts:43–112`，token 在 `index.css:14–136`。
- `index.css` 共 76 个自定义属性；149 个十六进制色值**全部位于 5 个 `:root[data-theme]` 块内**，第 160 行以后 0 个硬编码色值——这是很健康的 token 化。
- 但皮肤覆盖不完整：`sunny` 只覆盖 34 个 token、`mist` 33 个、`cartoon` 44 个，其余依赖 paper 继承。核心 token 中未覆盖的有：
  - sunny：`--radius-control`、`--shadow-float`、`--font-sans`、`--star`、`--mastery-0/5-ink`、`--sidebar*`（9 个）
  - night：`--shadow-float`、`--font-sans`、`--mastery-0/5-ink`（4 个）
  - mist：`--radius-control`、`--shadow-float`、`--font-sans`、`--font-display`、`--star`、`--mastery-0/5-ink`、`--sidebar*`（10 个）
  - cartoon：`--radius-control`、`--shadow-float`、`--font-sans`、`--mastery-0/5-ink`、`--sidebar*`（8 个）
  
  继承本身是合理设计（保持一套默认），但没有文档说明；新增皮肤时容易漏掉 `--status-corrected`、`--star` 这类「只在部分皮肤显式定义」的 token。

### 7.2 绕过 token 的硬编码（P2）

| 问题 | 数量/位置 | 典型证据 |
|---|---:|---|
| `bg-white` 代替 `bg-ground` | 24 处 / 11 文件 | `ChatPage.tsx:535/541/679/715`、`WritingHistory.tsx:73/74/76/81`、`DocumentSelect.tsx:76/87/89/130`、`CardsPage.tsx:156/169/180`、`SubjectsPage.tsx:83/105`、`WritingTab.tsx:80/92`、`WritingReport.tsx:15`、`WordPractice.tsx:198`、`QuestionInput.tsx:33`、`ClassifyConfirm.tsx:74`、`ChatMessageItem.tsx:43` |
| TS/TSX 硬编码十六进制 | 87 处，其中 53 处是插画 `var(--illus-*, #fallback)` 的回退色（可接受）、25 处是 `theme.ts` 的 swatch 副本（重复源）、9 处散落 | `KnowledgeDetails.tsx:56` `#a96b00`、`:48` `color-mix(..., white)`；`SubjectModal.tsx:25` 默认 `#496989`；`WordPractice.tsx:151/152/173/174` 的 `var(--illus-*, #fallback)`；`EquipmentGrid.tsx:52` `color-mix(..., white)` |
| 非主题圆角 | `rounded-lg` 26、`rounded` 44、`rounded-full` 30；主题类 `rounded-panel/control/row` 共 257 处 | `DocumentSelect.tsx:76/87/89/109`、`CardsPage.tsx:156/169/180`、`SubjectsPage.tsx:105` |
| 任意字号 | 392 处 `text-[Npx]`，其中 `text-[13px]` 346 处、`text-[12px]` 24 处；而 `--fs-*` 6 个 token 中 4 个（title/greeting/section/kpi）全仓 0 引用 | `Card.tsx`、`StatTile.tsx`、`EmptyState.tsx` 等全在用 13px |

结论：五皮肤在**颜色**上基本统一，但在**背景、圆角、字号**上仍被历史组件绕过；`bg-white` 在 cartoon（`--ground:#fffdf3`）与 mist（`#fbfcfd`）下会露出纯白块，是最容易肉眼发现的不一致。

### 7.3 主题元数据双源且已过期（P2）

`theme.ts` 为设置页预览维护了 5 套 `swatch` 与 `radius` 描述，这些值是从 `index.css` **手工复制**的，已经和 CSS 漂移：

| 皮肤 | `theme.ts:107`（cartoon） | `index.css:116–135`（cartoon） | 状态 |
|---|---|---|---|
| canvas | `#f3f8ea` | `#eaf4d3` | **不一致** |
| ground | `#ffffff` | `#fffdf3` | **不一致** |
| accent | `#2c8429` | `#14801b` | **不一致** |
| radius | 「面板 28 / 行 16」 | panel 28 / row 18 | **不一致** |

其余 4 套的 swatch 与 CSS 一致。设置页预览（`SettingsPage.tsx:137–142`）因此会把卡通皮肤画成另一套配色。建议：要么运行时 `getComputedStyle(document.documentElement).getPropertyValue("--canvas")` 生成 swatch，要么在 `theme.ts` 里只存 id/文案，预览色用 CSS 变量类；至少加一条「改 CSS 必须同步 theme.ts」的注释/校验。

### 7.4 对比度

按 CSS 值计算（sRGB，未考虑透明度/抗锯齿）：

| 组合 | paper | sunny | night | mist | cartoon |
|---|---:|---:|---:|---:|---:|
| `--text` on `--ground` | 16.37 | 15.69 | 18.18 | 14.36 | 15.53 |
| `--muted` on `--ground` | 6.02 | 6.44 | 5.85 | 5.90 | 6.30 |
| `--status-positive` | 5.43 | 4.98 | 5.33 | 4.91 | 5.29 |
| `--status-negative` | 5.42 | 5.57 | 5.27 | 5.37 | 5.33 |
| `--status-warning` | 5.30 | 5.16 | 4.73 | 4.91 | 4.64 |
| `--status-corrected` | 5.30 | 5.84 | 5.29 | 5.72 | **3.87** |

在统计的核心语义组合中唯一失败：**cartoon 的 `--status-corrected:#2f7fe8` 用作 13px 文字（`MistakeStatusBadge.tsx:20/26`，色值来自 `utils/mistakeStates.ts:22` + `index.css:122`）只有 3.87:1，低于 WCAG AA 普通文字 4.5:1**。把卡通该 token 调深（如 `#1f63b8` 附近）即可，同时要检查 `color-mix` 10%/32% 的浅底是否仍可读。其余皮肤所有语义色 ≥4.6。

### 7.5 Tailwind 配置

`frontend/tailwind.config.js`（根，基础 token）与 `frontend/src/tailwind.config.js`（通过 `index.css:3` 的 `@config` 引入，追加 `subject/status` 色）是两套配置。Tailwind 3.4 支持 `@config`，所以 src 配置确实生效；但 src 追加的 `subject.*`、`status.*` 颜色 **全仓 0 使用**，属于可删的配置债，也增加了「改根配置以为生效、实际走了 src」的认知成本。

---

## 8. 可访问性（P1 / P2 / P3）

### 8.1 做得好的部分

| 检查 | 结果 |
|---|---|
| `<img>` 无 alt | **0/5**（`MarkdownAnswer.tsx:94/100`、`Sidebar.tsx:47`、`LibraryPage.tsx:520`、`OcrPage.tsx:215` 全部有 alt，装饰图 `alt="" aria-hidden`） |
| 图标按钮无标签 | 逐文件解析 364 个 `<Button>` + 95 个原生 `<button>`，**未发现真正的纯图标无 `aria-label`** |
| 表单标签 | 103 个 input/textarea/select 中仅 1 个真正无标签（`LibraryUploadZone.tsx:51` 的隐藏 file input，外层 `role="button"` 有 `aria-label`，可接受） |
| 语义化 | 256 个 `aria-label`、661 个 aria 属性、17 个 `aria-live="polite"`、12 个 `tabIndex`；skip-link（`Layout.tsx:54`）；Modal 使用原生 `<dialog>` + `showModal` + 焦点恢复（`Modal.tsx:7–18`）；数据页有 `aria-current`/`aria-selected`/`role="tablist"` |
| 标题 | 25 个页面用 `PageHeader` 渲染 `h1`；`Layout.tsx:54–60` 用 MutationObserver 在无 h1 时补 `sr-only h1` |
| 可点击 div | 仅 2 处 `onClick` 在非交互元素，均为遮罩层（`LibraryCategoryLayout.tsx:118`、`QuickAskPanel.tsx:414`），无内容区 click div |

### 8.2 具体问题

**P1 — cartoon「已订正」对比度 3.87:1**（见 §7.4；证据：`index.css:122`、`utils/mistakeStates.ts:22`、`MistakeStatusBadge.tsx:20/26`）。

**P2 — 移动端分类抽屉没有焦点陷阱**：`LibraryCategoryLayout.tsx:116–128` 用 `role="dialog" aria-modal="true"` 的普通 div 实现抽屉，没有 `inert`/focus trap；Escape 关闭（`49–58`）和 autoFocus 关闭按钮（`125`）有，但 Tab 可以移到背景页面。同时遮罩是 `aria-hidden` 的 `div onClick`，键盘用户只能靠 Escape。建议改成 `<Modal>`/原生 `<dialog>`（`Modal.tsx` 已具备完整行为），或加 `inert` + 焦点环。

**P2 — `DocumentSelect` 的 combobox 键盘语义不完整**：`DocumentSelect.tsx:64–131` 声明了 `role="combobox"`/`aria-haspopup="dialog"`，弹层却是 `role="dialog"`（不是 listbox），没有 ↑/↓/Home/End/`aria-activedescendant`，只能 Tab 逐个 checkbox；Escape 可用（`31–42`）。作为全站「资料范围」选择器，建议按 ARIA combobox/listbox 模式实现，或在弹层内加方向键移动。

**P3 — 装饰图标缺 `aria-hidden`**：50 处 lucide 图标未标 `aria-hidden`（`DailyPlanPanel.tsx:318–321`、`CategoryTreePanel.tsx:299/302/305/323`、`EquipmentGrid.tsx:87/94/104` 等）。多数旁边有可读文字，影响有限；统一加 `aria-hidden="true"` 成本很低。

**P3 — `role="alert"` 数量偏多**：82 处。多数是合理的错误提示，但同一屏多个 alert（`DailyPlanPanel` 5 个、`PaperAnalysisPage` 3 个）可能造成重复播报；建议错误容器统一走 `role="alert"`，普通状态用 `role="status"`，并避免同一错误同时 toast + alert（与 §4 的错误展示不统一相关）。

> 未发现：无 alt 图片、无标签图标按钮、`tabIndex` 正数、`window.confirm` 之外的键盘不可达内容区。

---

## 9. 拆分与收敛建议清单（性价比排序）

| 排序 | 动作 | 收益 | 工时 | 冲突风险 | 备注 |
|---:|---|---|---:|---|---|
| 1 | 清死代码：6 个函数、15 个未接 API 方法、18 个类型导出、1 个未用 import、`WordsPage.tsx` | 约 250–300 行死代码/公共面收敛；零行为变化 | 0.5h | 低 | 先做；删除前 `grep` 复核同名 |
| 2 | 修 cartoon `--status-corrected` + 同步 `theme.ts` swatch/圆角 | 修掉唯一 AA 对比度失败；设置页预览不再骗人 | 1h | 低（`theme.ts`/`index.css`；`index.css` 正被 S4 改，需协调） | 顺手把 swatch 改为读 CSS 变量 |
| 3 | 路由级 `React.lazy` + `Suspense`（20 个页面） | 主包预计降 30–40%，首屏收益最大；改动只在 `App.tsx` | 2h | 中（`App.tsx` 干净，但需验证所有入口） | 先对 20 个页面路由包一层 `Suspense`，保留同步 fallback |
| 4 | 更新 `QUALITY-EXEMPTIONS.md` 前端基线（LearningPage 1360、SubjectDetail 934、ChatPage 755） | 避免门禁按过期基线误判；记录清晰 | 0.3h | 低 | 表里 LearningPage 1382、SubjectDetail 1024 已高于现状；12-12 到期前处理 |
| 5 | 统一错误层：`toErrorMessage` + 两个 blob 下载进 `api` + `NotesArchivePage` 列表入口 | 错误文案/类型一致；少 5 个重复 helper | 3–4h | 低 | 冲突小；与 §4 合并做 |
| 6 | 用 `ConfirmActionDialog` 替换 7 处 `window.confirm` + `NotesArchivePage` 手写确认 | 交互/视觉/a11y 一致，可测试 | 2h | 低 | 涉及 ArchiveHistory/Cards/Chat/Quiz/Subjects，均不在 S4 改动集 |
| 7 | SW 选择性预缓存（主包+字体，其余 runtime cache） | 首访少下约 1.6 MB（mermaid 453 KB + KaTeX 字体 1.2 MB）；避免流量浪费 | 2h | 中（`vite.config.ts`，需验证离线） | 或给 `cache.addAll` 分组/上限 |
| 8 | 收敛 UI 原语：`LinkButton`、`IconButton`、`Panel/Card padding`、`InlineEmpty`、`StatTile` | 消 14+24+29+13+2 处重复；后续新页不再分叉 | 8–10h | 高（会碰 `PageHeader`/`Sidebar`/`LibraryPage`/`SubjectDetail` 等 S4 文件） | **等 S4 合入**；先做非 S4 文件（Writing/Chat/DocumentSelect/SubjectsPage） |
| 9 | 拆 `api/types.ts` 为 12 个域文件 + barrel | 单文件 1411→~15 行；101 个 import 零改动 | 2–3h | 低 | 纯类型；每步 `tsc --noEmit` |
| 10 | 拆 `api/client.ts`：http/sse/domains + barrel | 1275→~25 行；SSE 重复减 ~40 行；域边界清晰 | 5–6h | 低（文件干净）但爆炸半径大 | 先抽 http/sse（可独立验证），再迁 domain |
| 11 | a11y 焦点/键盘修复：抽屉 `<dialog>`/inert、DocumentSelect combobox | 键盘用户可完成分类/资料选择 | 2–3h | 中（`LibraryCategoryLayout` 不在 S4？`Sidebar` 在） | 抽屉改 `Modal` 最省 |
| 12 | 拆 `LearningPage.tsx`：2 hooks + 6 组件 | 1360→~380 行；教学状态更可测 | 7–9h | 中（文件干净，但行为复杂） | 先拆展示组件，再抽 hooks；配手工验收清单 |
| 13 | 拆 `SubjectDetailPage.tsx`：1 hook + 7 组件 | 934→~300 行；tab 懒加载顺带做 | 6–8h | **高（S4 正在改）** | 放到 S4 之后；先冻结该文件 |
| 14 | 决定字号策略：删 `--fs-*` 或映射到 utility | 消 392 处任意 px 的失控感 | 1h（决策）+ 2h（迁移） | 低 | 视觉零变化，但需要设计确认 |
| 15 | 菜单/状态徽章/表单内核统一（`ActionMenu`、`StatusBadge`、`useAsyncAction`） | 去掉 2 套菜单、4 套徽章、47 文件重复状态 | 6–8h | 中 | 收益低于前面项，放最后 |

**Top 3 建议**：①路由懒加载；②清死代码 + `client/types` 拆 barrel；③修 cartoon 对比度并让 `theme.ts` 从 CSS 取值。

---

## 10. 「不修也行」

- **15 个未接线的 `api` 方法、18 个无外部消费者的类型、61 个仅内部使用的 export**：类型/接口层零运行时成本，可当后端契约文档保留；只建议在注释里标 `@deprecated`/`未接线`，避免误用。
- **1 行 `pages/WordsPage.tsx`**：不影响构建（未被引用），删不删都行；保留可兼容旧 import 路径。
- **50 个未加 `aria-hidden` 的装饰图标**：多数有相邻文字，读屏影响有限；等下一次 a11y 专项一起扫。
- **82 个 `role="alert"`**：不构成功能缺陷，只影响播报体验；除非做读屏验收，否则不必单独立项。
- **392 处 `text-[13px]` 等任意字号**：今天视觉一致，不影响五皮肤切换（字号不随皮肤变）；只有当设计要「按皮肤调字号」时才需要迁移。
- **6 个 mermaid 懒 chunk（453 KB）**：本身已懒加载，只有「SW 首次全量预缓存」放大了它；修 SW 即可，不必拆 mermaid。
- **两处 blob 直接 `fetch`**：当前能工作；若不想动请求层，至少给它们补统一的 `ApiError` 包装即可。
- **29 处手写面板容器**：如果近期不加第六套皮肤、也不改 ground 色，它们不会立刻出问题；但 `bg-white` 的 24 处建议顺手清（成本低、肉眼可见）。

---

## 11. 局限与复现

- **只读、静态**：未运行 `tsc`/`vite build`/浏览器，未验证运行时行为、视觉效果、真实首屏耗时与内存；包体积数字来自 19:19 的现有 dist 快照，可能不含 S4 未提交改动。
- **行号会漂移**：S4 正在改 `PageHeader`/`ActionMenu`/`Sidebar`/`SubjectDetailPage`/`LibraryPage`/`index.css`/`s4.css`；引用行号以本快照为准。
- **计数口径**：`grep`/`wc` + 简化的 JSX 正则（图标按钮、输入框标签、未使用导出均有启发式误差）；「未使用」结论已对同文件使用与 barrel 再导出做人工复核，但仍建议删除前再 grep 一次。
- **对比度**：按 CSS 十六进制值计算，未考虑 `color-mix` 实际混色、透明叠层和字体抗锯齿；cartoon 3.87 的结论对纯色文字成立，`color-mix` 浅底上的文字需截图复核。
- **未覆盖**：运行时错误边界、状态管理一致性、API 契约与后端实际返回的偏差、i18n、移动端真机、动画性能。

### 复现命令（只读）

```bash
git rev-parse --short HEAD
find frontend/src -name '*.ts' -o -name '*.tsx' | xargs wc -l | sort -rn | head
grep -rn 'fetch(' frontend/src --include='*.ts' --include='*.tsx'
grep -rn 'window.confirm' frontend/src --include='*.tsx'
grep -rn 'bg-white' frontend/src --include='*.tsx'
grep -rn 'text-\[13px\]' frontend/src --include='*.tsx' | wc -l
grep -rn 'role="alert"' frontend/src --include='*.tsx' | wc -l
grep -rn 'aria-label' frontend/src --include='*.tsx' | wc -l
ls -lhS frontend/dist/assets | head
cat frontend/dist/index.html
```

---

**审计结论一句话**：前端没有 P0；3 个 P1 分别是「四个巨石文件 + 12-12 到期」「1.24 MiB 全 eager 主包」「cartoon 语义色 3.87 对比度」。先做零风险的死代码清理与对比度/主题修复，再做路由懒加载，最后在 S4 合入后拆 `SubjectDetailPage` 与 `LearningPage`。
