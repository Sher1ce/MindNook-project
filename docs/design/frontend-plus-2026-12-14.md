# MindNook 全站前端 Plus 评审与施工单

评审依据为用户的课程目录、练习、设置和主题截图，以及 App.tsx 路由、各页组件装配、共享样式。下表是代码走查与验收清单。截图外的体验判断须以浏览器复验。Neon 独立复核，Hydrogen 实施。

## 优先修改

1. CourseLessonDirectory 逐行显示 estimated_minutes 和 objectives.length。截图里连续出现相同的「约 1 小时 · 3 个目标」。用实际学习目标帮助学生选课，突出当前可读的一课；排队状态在章内弱化，失败保留原因和重试。资料没有给出的时长或成果不可编造。
2. LessonQuiz 用 h3 包住 MathText，index.css 为所有 h1/h2/h3 设展示字体。截图中 GOPATH 和 Go Modules 在题干与选项字形明显不同。文档标题可用展示字体，题干和答案使用正文族与自然行宽；已有 Markdown 行内代码用等宽字，保留 KaTeX、复制内容及原文空格。随堂练习、独立测验和考试一起核查。
3. SettingsPage 位于应用 Layout 内，再增加自身导航。账号页字段横跨整个内容区，修改密码默认展开。设置独立导航，提供返回原工作区的路径；压缩目录与表单宽度，按需展开密码。保留历史深链、原权限检查、草稿和移动端返回。
4. 产品决定公开主题收敛到纸墨与夜幕。旧 mist 迁移 paper，更新预渲染、选择器、预览、图表及 iframe 主题桥和现行规范。仅迁移设备上的主题值。删除重复「仅此设备」提示，名言保留自己的账号级保存行为。升级主题须逐项验证正文、次级信息、代码、图表、控件与焦点。

## 逐页功能评审矩阵

| 页面或入口 | 具体观察、施工方向与验收路径 |
|---|---|
| 未登录、注册、邀请、桌面登录 | AuthPage 已区分桌面与落地页。主要入口始终可见，表单报错靠近字段，关闭弹层回到触发点。检查备案号。 |
| 首页、聊天 | HomePage 装配复习、学习入口和 AgentWorkspace；ChatPage 复用工作台。有会话时突出最新交流，空态保留输入和续学。核查流式工具步骤、引用栏、画板放大、移动键盘和停止/重试。 |
| 全局框架 | Layout、PageHeader、快捷搜索、侧栏、问 AI、反馈及 404。PageHeader 在手机把主操作投到 body，须核查它与底部按钮、浮动问答的遮挡；搜索返回原焦点。 |
| 课程列表与两类建课向导 | 课程卡突出标题和下次可读课，生成失败可恢复；资料选择、五维偏好、默认快建、聊天确认和返回编辑持续可用。 |
| 课程详情 | 见优先项 1。另查单章多课、旧课无章节、首课已就绪后续排队、失败重试与课程讨论。 |
| 课时页 | 阅读正文居首，微测验、互动实验、块编辑和讨论按学习顺序进入。验看预览、开始、做题、判分、下一节、单一助教入口和旧课纯文本。 |
| 练习中心、今日任务、冲刺 | PracticePage 同时承载新版和旧版计划、复测、子导航。保留入口参数，让学生能直接继续待办。核查任务全空、完成回执、开关两态和移动端返回。 |
| 自测、考试 | 输入、计时、交卷、待判和显示答案各有明确动作；长选项换行对齐答案正文。用题干截图、公式及带空格的命令验证。 |
| 错题、好题 | 错题复做在读题时收起统计，复做后显示反馈；好题库区分扫描候选与已收藏。筛选无结果时可就地清空。 |
| 资料库及资料详情 | LibraryPage 有分组、上传归类、去重、移动和批量删除。浏览态和多选态分别测试；明确选中数量与范围。详情页优先原文定位，索引健康和管理操作按需展示。 |
| 学科列表及学科详情 | 学科档案提供新建、归档与历史；详情六个分页覆盖资料、知识、课程、学习、记录及归档。核查选中学科不丢失，归档确认对象明确，空学科可导入资料。 |
| 按学科学习、教学会话 | LearningPage 区分学习与小结；TeachingSessionPage 含阶段、时间线、作答框。进行中以当前任务为中心，完成后显示下一步；恢复不丢答案。 |
| 知识点、知识地图 | 从学科到知识点详情、管理及证据；从分布、依赖和六档可回到所选知识点。无证据有清楚说明，图例和状态同时提供文本。 |
| 智慧库与全部记忆 | memories/wisdom 共用 MemoriesPage。区分学科筛选、节点详情和管理操作。单条详情、无观察、错误恢复与清除确认各自可辨认。 |
| 笔记归档、详情、工作区 | 归档页兼任 workspace 入口。分清查找、编辑和生成；笔记详情的编辑/删除，工作区重命名、保存、导出和预览保留键盘路径和反馈。 |
| 单词、写作 | EnglishPage 分页承载两种任务。词汇突出本轮作答及反馈；写作突出原稿和修改建议；验证切页、长文本和软键盘。 |
| 学习卡片 | CardsPage 包含资料筛选、翻面、删除确认；正反面需要可读状态，键盘可操作，验收无卡及长答案。 |
| 工具、识图 | ToolsPage 已是简洁列表，保留。OCR 路径核查选图、识别、核对、复制/归类、失败重试；窄屏原图和识别稿可切换阅读。 |
| 论文研究与对比 | 研究页包含资料选择与解读分区；对比页已有可聚焦横向表格。保留表内横滚，整页不溢出；长标题、缺失维度和来源跳转分别核查。 |
| 个人设置与站点管理 | 覆盖账号、模型、外观、学习、数据；管理员概览、成员、邀请、反馈均验证直达及返回。角色、邀请掩码、危险动作二次确认、失败保留输入继续生效。 |

旧路径 words/workspace/today/quiz/review/good-questions/cram 按现有重定向复验；review 带 item 与 subject_id。抽屉、对话框、错误重试、空态、考试锁、加载与有数据状态分别记录。可保留现有良好页面；逐项记录保留依据或修改结果。

## 交付标准

纸墨、夜幕各验 390px 和桌面。提供代表截图和按页面/功能列出的实测或未测结果。用合成数据覆盖普通成员、管理员与本地模式。保留阅读位置、键盘焦点、减少动态效果、动画状态反馈和备案号。项目命令使用 post_codex_gate.py --frontend。生产发布另行处理。

## 保留与修改逐页记录（2026-12-14 实测）

| 页面 / 模块 | 决策与实测记录 | 证据 / 备注 |
|---|---|---|
| 主题与预渲染 (`index.html`, `theme.ts`, `index.css`) | **已收敛为 paper/night**，旧 `mist`/`sunny`/`cartoon` 本机无闪烁迁回 `paper`，调优 `--accent`（`#a64625` / `#dd7f60`）与 `:focus-visible` 2px 偏移；新增 `--font-code` | `frontend_plus_matrix_browser.cjs [1]`, `settings_redesign [10-TWO-THEMES-AND-KB]` |
| 未登录 / 注册 / 桌面登录 (`AuthPage`, `AuthModal`) | **微调保留**：保留现有双栏排版、焦点回归与底部 ICP 备案（`渝ICP备2026031528号` -> `beian.miit.gov.cn`）；为表单必填校验增加字段级 `aria-invalid` | `frontend_v41_browser.cjs` 390px 验证 ICP 链接 |
| 首页与对话 (`HomePage`, `AgentWorkspace`, `CheckinCard`, `AssistantHints`) | **修复后保留**：修复 KP 接口失败时误用 `stats.cards` 问题（改为 `—`）；补齐 `CheckinCard` 空数组防御与 `AssistantHints` 会话级关闭持久化；保留对话流式交互与右栏切换 | `frontend_plus_matrix_browser.cjs [1]`, `frontend_v38_phase23_browser.cjs` 14/14 |
| 全局框架 (`Layout`, `Sidebar`, `PageHeader`, `FeedbackModal`) | **修正并保留**：`Sidebar` 直达 `/ocr`、补齐 `/cards` 与 `/subjects` 入口、去写死版本号 `v3.9`；`FeedbackModal` 阻止粘图冒泡底页；移动端清空幻影 `64px` 底部留白回退 | `frontend_plus_matrix_browser.cjs [8]` |
| 课程与课时 (`CourseLessonDirectory`, `LessonPage`, `InteractiveCanvasCard`) | **优先项 1 完成**：展示真实 `objectives`、避免机械重复 `约 1 小时`、高亮「当前可读」、弱化排队态并保留失败重试；热力矩阵与沙箱 iframe 夜间对比度实测 ≥ 8.37:1 / 13.74:1 | `frontend_plus_matrix_browser.cjs [2][4]`, `frontend_code_contrast_browser.cjs`, `frontend_v41_browser.cjs` |
| 巩固自测、考试与好题 (`PracticePage`, `QuizPage`, `ExamSession`, `LessonQuiz`, `QuestionInput`, `GoodQuestionsPage`) | **优先项 2 + 深链完成**：题干保留 `<h2>`/`<h3>` 语义与 KaTeX，切换无衬线体与 `68ch` 行宽，内联命令强制等宽+保留空格，长选项正文对齐；`390px` 好题仅留单底主按钮；旧 `/quiz` 保留参数并在切出/返回清理 | `frontend_plus_matrix_browser.cjs [3][8]`, `frontend_v41_browser.cjs` |
| 资料库与详情 (`LibraryPage`, `DocumentDetailPage`, `DocumentContent`, `DuplicateMergeModal`) | **修复并保留 S2 扁平树**：正文加载失败支持重试且自动恢复净稿视图；删除成功回原筛选页、失败留详情；修正折叠恢复文案为真实能力；**旧 `frontend_library_verify.cjs`（针对 S2 前旧结构）为历史失效门禁**，现行资料库由 `frontend_wave4_upload_classification.cjs` (14/14) 与 `v38_phase23` (14/14) 实测通过 | `frontend_plus_matrix_browser.cjs [6]`, `frontend_wave4_upload_classification.cjs` |
| 学科档案、智慧库、笔记、工作区 (`SubjectsPage`, `MemoriesPage`, `NotesArchivePage`, `WorkspacePage`, `KnowledgeDetails`) | **深度修复**：去重返回面包屑；`MemoriesPage` 竞态锁+重试；`KnowledgeDetails` 来源直达资料；`100/500` 边界提示；工作区草稿保留、防同名覆盖、编辑态打印 | `frontend_plus_matrix_browser.cjs [5][8]` |
| 英文、写作、卡片、识图、论文 (`CardsPage`, `WordPractice`, `WritingHistory`, `WritingReport`, `OcrPage`, `PaperComparePage`) | **夜幕白底与流程清零**：全部 `bg-white` 换为 `bg-ground`，卡片背面长答案可滚，识图提问提供直通会话链接，导出下载补 `credentials: "same-origin"`；论文分析 `PaperAnalysisPage` 现有功能已通过编译与规范核查（留作常规保留） | `frontend_plus_matrix_browser.cjs [4]` |
| 独立设置工作区 (`SettingsPage`, `AccountSecurityPanel`, `LLMConfigPanel`, `PersonalSettingsSections`, `DataManagementPanel`, `Admin*`) | **优先项 3 + 4 完成**：`/settings` 脱离应用侧栏，提供「返回工作区」与 `390px`「返回设置目录」，密码修改按需展开；改 BaseURL 禁空密钥；本地模式排除云额度；并发/倒序审批独立响应；停用邀请与清密钥二次确认后果 | `frontend_settings_redesign_browser.cjs` 26/26, `frontend_plus_matrix_browser.cjs [7]` |
| 门禁命令核查 (`verify_gate.py --frontend`) | 原清单提及的 `post_codex_gate.py` 已在仓史（`bf8b18e9`）重命名为 `scripts/verify_gate.py`；运行 `python scripts/verify_gate.py --frontend` 全部 5 项通过（lines≤600 / arch / tsc / lint / build） | 截图产物位于 `tests/artifacts/frontend-plus/` 与 `tests/artifacts/settings-redesign/` |
