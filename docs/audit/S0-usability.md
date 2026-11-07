# S0 运行时可用性审计（AI-learner）

- **版本**：前端 Beta 1.7（`frontend/package.json` 1.7.0-beta）· 后端 Beta 1.7（`/api/health`）；基线 git `416cea5`，审计期间工作区有未提交修改，以 23:15 重启后的运行版本为准。
- **审计时间**：2026-11-07 23:00–23:37（Asia/Shanghai）。
- **环境**：Windows；Edge headless 157（CDP 驱动，`--window-size=1440,900` / `390,844`）；后端 `uvicorn app.main:app --app-dir backend --port 8000`；数据为本地真实库（6 份资料、5 个学科、19 个知识点、10 条待复习、3 张卡片）。
- **模型预算**：真实模型调用 **8 次**（AI 出题 2、写作批改 2、对话本地 1、对话联网 1、自测生成 1、文本导入自动分类 1），未跑归档/批量重索引/校准大任务。
- **结论计数**：**P0 = 0 · P1 = 3 · P2 = 12（共 15 条）**。
- **环境说明**：审计期间前端 `dist` 于 23:11 被重新构建、后端于 23:15 由我重启加载当前代码；一次写作页白屏经查是旧 `index-lbISBETw.js` 已被删除后返回 HTML 的部署时序问题（MIME 报错），不计入产品缺陷。以下结论均以最终构建复测为准。

## 问题清单

| ID | 页面/流程 | 操作 | 预期 | 实际 | 严重度 | 证据 |
|---|---|---|---|---|---|---|
| S0-01 | 考试救急 / 知识点 | 打开考试救急与知识点详情，比较条目 | 同一概念只出现一次，错题不重复 | 19 个知识点中至少 5 组 11 条近义重复：`函数定义域求法`/`函数自然定义域`/`分式函数定义域`、`函数的连续性与间断点`/`函数连续性与间断点分类`、`函数极限的定义`/`函数极限定义与左右极限`、`无穷小的比较`/`无穷小的比较与等价替换`、`数列极限的定义`/`数列极限定义与证明`；同一题以“求函数 y=1/(x^2-4)…”和“求函数 y = 1/(x^2-4)…”出现两次，重复项分别进入考试救急和错题本 | P1 | [cram-list-current-1440.png](screens/cram-list-current-1440.png)、[knowledge-detail-1440.png](screens/knowledge-detail-1440.png)；`/api/knowledge-points` 19 条实查 |
| S0-02 | 自测 | 生成并提交 3 题（100 分），从“历史自测”点“查看” | 显示上次成绩、我的答案与解析 | 打开的是空白作答页：`已作答 0 题`、无“本次自测得分”、答案全清空；历史只存 `last_score`，“查看”实际是重做 | P1 | [quiz-result-1440.png](screens/quiz-result-1440.png)、[quiz-history-reopen-1440.png](screens/quiz-history-reopen-1440.png)；`QuizPage.tsx` `open()` 将 result/answers 清空 |
| S0-03 | 英语学习-写作-对比 | 同一题提交两次后打开“对比最近两次” | “已解决”仅当该原文已不在新作文中 | 第二次作文仍含 `which harms their health and study`，但对比页把它列为“已解决（4条）”；比较逻辑只比对两次报告 `sentence_fixes[].original` 集合，未做正文 diff | P1 | [writing-compare-1440.png](screens/writing-compare-1440.png)；`writing_submissions.content`（id `08624030…`）仍含该句；`WritingCompare.tsx:32-35` |
| S0-04 | 英语学习-写作-出题 | AI 出题后刷新页面/切换标签 | 已生成的题目可恢复或继续作答 | 回到“先点 AI 出题”，当前题目区为空；题目其实已保存到 `/api/writing/tasks`（如 `4583a7d8…`），但 UI 没有恢复入口，只能再花约 10 秒重新出题 | P2 | [writing-task-1440.png](screens/writing-task-1440.png)、[writing-page-1440.png](screens/writing-page-1440.png)；任务仍在 `/api/writing/tasks` |
| S0-05 | 错题本 | 打开一道待复习题，不选择答案，尝试看答案 | 可“直接看答案”或跳过 | “查看答案”在未选择选项时 `disabled`，必须先猜一个选项才能揭晓；没有“不会/跳过”入口 | P2 | [review-before-answer-1440.png](screens/review-before-answer-1440.png)、[review-revealed-1440.png](screens/review-revealed-1440.png) |
| S0-06 | 考试救急 | 打开页面，对照顶部统计与列表 | 显示全部 19 个薄弱项，或明确“仅显示前 10 条/加载更多” | 顶部显示“薄弱（<60）19”，接口默认只返回 10 条；页面没有截断说明、没有分页或加载更多，且列表中混有单词项，统计口径与列表不一致 | P2 | [cram-list-current-1440.png](screens/cram-list-current-1440.png)；`/api/cram/today` `summary.weak=19` 但 `items.length=10` |
| S0-07 | 资料库-学科筛选 | 1440 下选中“高等数学”；390 下横向滑动学科条 | 所有筛选和“+ 新建”可见，或明确可横向滚动 | 1440 下“+ 新建”被容器右侧截掉 24px（按钮 right=1422，行 right=1398；`scrollWidth 1150 > clientWidth 1126`）；390 下“新建”完全在屏幕外，横向条无渐隐/滚动提示 | P2 | [library-subject-current-1440.png](screens/library-subject-current-1440.png)、[library-390.png](screens/library-390.png)；DOM 量测 |
| S0-08 | 知识点详情 | 点击“来源资料”中的资料标题 | 打开该资料的详情/预览 | 链接指向 `/library?subject=<学科ID>`，落到学科资料列表，不定位到所点文档；标题与目标不一致 | P2 | [knowledge-detail-source-1440.png](screens/knowledge-detail-source-1440.png)；实际 `href=/library?subject=0a43099a…` |
| S0-09 | 英语学习-单词 | 把 `abbreviation` 加入生词本，进入“今日任务”/“生词本” | 未学过的词显示“新词”；状态文案一致且中文化 | 练习卡把刚加入、`review_count=0` 的 `abbreviation` 标为“复习”（因为 `due_at=now` 被归入 review 队列）；生词本列表又显示“新词 · new”，暴露英文枚举且与练习页不一致 | P2 | [words-390.png](screens/words-390.png)、[words-wordbook-current-1440.png](screens/words-wordbook-current-1440.png) |
| S0-10 | 英语学习-写作-历史/对比 | 查看历史列表与同题对比 | 显示可读的题面或题号 | 每行显示 `题目 ID：311eeea8-6135-4fa7-b47f-f73692cdb4d1`；对比页标题区也显示“当前题目：<uuid>”，像调试信息 | P2 | [writing-page-1440.png](screens/writing-page-1440.png)、[writing-compare-1440.png](screens/writing-compare-1440.png) |
| S0-11 | 对话 | 新建会话并发送问题 | 会话以首问自动命名，列表可区分 | 新建会话一直叫“新对话”，可产生多个同名会话；当前列表已有“联网验证2”×3、“联网验证”×3 | P2 | [chat-390.png](screens/chat-390.png)、[chat-new-session-1440.png](screens/chat-new-session-1440.png) |
| S0-12 | 识图 | 用 `D:\tmp\exam_shot.png` 预览，检查 blocks/校准 | 印刷体代码关键符号准确，或对低置信内容提示 | 耗时 8,626 ms；代码块把 `double d` 读成 `doubled`、`9 9)` 读成 `9 (6`，但页面显示“已 AI 校准”，容易被理解为内容已校准可信；结构化预览可复制/核对 | P2 | [ocr-recognized-1440.png](screens/ocr-recognized-1440.png)；`/api/ocr/preview` `blocks[1].text` |
| S0-13 | 卡片 | 打开“卡片”列表 | 同一排卡片等高，“点击查看答案”对齐 | 第三张卡片比前两张短约 90px（第三张底边约 677，前两张约 770），按钮不在同一水平线；视觉上像布局坏了一角 | P2 | [cards-list-current-1440.png](screens/cards-list-current-1440.png) |
| S0-14 | 资料库-粘贴文本 | 导入文本触发低置信度分类，刷新页面 | “分类待确认”状态和 AI 建议可恢复 | 建议只在本次导入的组件 state 中；刷新后文档 `classification=null`，页面没有“待分类”提示，章节/知识点建议丢失，只剩“移动到学科” | P2 | [library-paste-result-1440.png](screens/library-paste-result-1440.png)；该文档 API `classification=null` |
| S0-15 | 自测-历史 | 打开“历史自测” | 只列自测记录 | 两条“手动录入”错题记录以“1 题 · 未提交”混入历史自测，看起来像两次放弃的自测 | P2 | [quiz-390.png](screens/quiz-390.png)；`GET /api/quizzes` 标题“手动录入” |

## 走查通过项（未发现问题）

- 资料库：列表、`q=导数` 搜索（1 条）、学科筛选（高等数学 3 条）、标签筛选（验收 1 条）均正确；粘贴文本导入成功（1 片段、ready），并触发低置信度分类确认。
- 学科：列表、进入学科（跳到 `/library?subject=…`）、新建/删除临时学科正常。
- 知识点：列表、学科筛选（计算机网络为空状态）、排序（重要度）正常；详情显示掌握度、答案/解析入口。
- 单词：`aband` 前缀查词、`放弃` 中文查词、加入生词本、闪卡翻面并推进 1 次、选择题选项生成均可用。
- 写作：AI 出题、提交批改（8/15、9/15）、历史、同题重写筛选与对比弹窗均可打开。
- 对话：本地 `导数的定义` 有引用回答；开启“联网兜底”问 2026 诺贝尔物理学奖，成功联网并给出 `[W1]…` 与 5 条网页来源；事实与外部检索一致。
- 自测：3 题生成、作答、提交判分、结果页（100 分）正常。
- 识图：`/api/ocr/preview` 返回 `blocks` 4 块、`calibrated=true`、`line_count=35`，页面显示“已 AI 校准/耗时/尺寸”。
- 错题本：复习推进 1 次；“模糊”按 quality=3 生效，待复习从 10 降到 9。
- 考试救急：原因文案可读（“错 2 次 · 重要度 4 · 掌握度 20，建议优先复习”）。
- 设置：语言模型、hybrid 检索、Tavily、后端服务四项健康状态正常；移动端无页面级横向溢出（12 个页面 `scrollWidth=390`）。
- 失败路径：`POST /documents/text {}` → 422 “请求参数不符合要求：body.title、body.text”；`GET /documents/nope` → 404 “未找到指定记录”；`POST /documents/ingest-url` 非法 URL → 422 中文提示；网页导入弹窗内联显示错误并变为“重试导入”，均可读。

## Top 5 最影响使用的问题与修法

1. **S0-01 知识点/错题重复**：同一概念拆成多条，直接稀释“考试救急”的可信度。修法：导入/生成时按名称归一化 + 语义相似度合并，重复题按题干去空格/标点后去重。
2. **S0-02 历史自测不能回看**：点“查看”变成重新作答，用户无法复盘。修法：保存每次 attempt 的答案/结果快照，历史“查看”展示报告，另设“重做”。
3. **S0-03 对比“已解决”误判**：未修改的句子被算作已解决，批改对比不可信。修法：对两次作文正文做 diff，或至少校验 `original` 是否仍存在于最新 `content`。
4. **S0-04 AI 出题结果刷新即丢**：题目已入库但 UI 无恢复入口，白等 10 秒并重复消耗调用。修法：把当前 task_id 写入 URL/localStorage，或提供“继续上次题目”入口。
5. **S0-05 错题本强制先作答**：不会的题只能瞎猜才能看答案。修法：增加“直接看答案/跳过”，揭晓答案不依赖选项。

## 测试覆盖与临时数据

- **未测/受限**：归档与批量重索引（按要求不跑）；OCR 校准大任务；断网模拟（按要求不做）；浏览器通知权限（headless 无法可靠授权）；图片“保存入库”（只做 preview，避免污染）；真机触控/横屏仅用 390 视口模拟。
- **临时数据**：临时资料《【审计临时】导数复习笔记》和临时学科《【审计临时】测试学科》已清理；对话审计会话已删除。仍保留：生词本 `abbreviation`/`ambition`、1 份 3 题自测（100 分）、2 次写作提交与对应 AI 题目。原因是删除接口受本次只读审计约束未继续清理，请按需在界面删除。
- **截图**：全部位于 `docs/audit/screens/`；命名 `page-操作-宽度.png`，桌面 1440×900、移动 390×844。
