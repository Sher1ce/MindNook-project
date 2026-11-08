# S1 视觉审计（AI-learner Beta 1.8）

- **审计对象**：`http://127.0.0.1:8000`，前端 `1.8.0-beta`，后端 `/api/health` 返回 `{"status":"ok","version":"Beta 1.8"}`；Beta 1.8 发布基线 `52e7361`，审计期间并行开发把 HEAD 推进到 `94a3f55`（S2 课程后端 / T34 文档），工作区另有未提交的课程模块 WIP（侧栏因此多出「课程」入口，不在本次 12 页清单内）。
- **审计时间**：2026-11-08 09:59–10:35（Asia/Shanghai）。
- **环境**：Windows；Edge 157.0.4341.42 headless（CDP 驱动）；服务 `uvicorn app.main:app --app-dir backend --port 8000`；本地真实库（6 份资料、5 个学科、18 个知识点、10 条待复习、3 张卡片、3 次写作提交）。
- **结论计数**：**P1 = 1 · P2 = 12（共 13 条）**；设计检查器在 **1440 / 768 / 390** 三个宽度 **0 FAIL / 0 WARN**。
- **视觉结论**：设计方向成立，可进入发布收尾；P1 需先修，12 条 P2 均不阻塞发布，按 Top 5 排期即可。
- **证据目录**：`docs/audit/screens-b18/`（32 张：12 页 × 1440/390 主截图，加载/空态 4 张，补充全页 3 张，768 抽查 1 张）。

## 1. 设计检查器结果（原文）

命令（按任务单执行，服务端 dist 最终版复跑于 10:28）：

```bash
"C:/Program Files/nodejs/node.exe" \
  "C:/Users/aa159/.agents/skills/design-taste-frontend/scripts/inspect.mjs" \
  "http://127.0.0.1:8000/library" --app --out .taste-skill/inspect-b18
```

```text
TASTESKILL · INSPECT   http://127.0.0.1:8000/library

MEASURED (first viewport listed)
  hero headline   "资料库"  1 words · 1 line(s) · 24px (1.7vw) · Instrument Sans 400 · tracking 0em · leading 1.33
  @768px          1 line(s) · 24px
  @390px          1 line(s) · 24px
  typefaces       Instrument Sans 100%
  sizes in use    13 / 15 / 16 / 18 / 24 / 32 px
  colour          page #ffffff · sections #f9fafb · button #ffffff
  page            1.5 screens · 161 words · 0 images · hero media none
  headings        4 · longest 1 line(s) · median - words

FINDINGS  none. Measurements are clean — now judge the pictures.
RESULT: 0 FAIL, 0 WARN — measurements pass.
```

两次运行（10:00、10:28）结果一致，均为 0 FAIL / 0 WARN；上表为 10:28 的原文。`0 images / hero media none` 对 app screen 属正常，不按营销页的图片门槛计。

## 2. 方法与环境说明

- **视口**：Edge 的 `--window-size` 在 headless 下不等于 CSS 视口（实测 `--window-size=1440,900` → `innerWidth=1406, innerHeight=803`；`--window-size=390,844` → `518×747`，Edge 有最小窗口宽度）。若直接截图，390 会得到“约 518px 布局被裁到 390”的假溢出。因此 1440/390 截图使用 **Edge headless + CDP `Emulation.setDeviceMetricsOverride`**（1440×900 与 390×844，390 开 `mobile=true`），得到真实视口；浏览器仍是任务指定的 `msedge.exe`。
- **Edge 叠加层**：Edge 会在页面右下角注入 Copilot 悬浮球（不在 DOM 中，`elementFromPoint` 落回页面容器），会污染截图。截图时用 feature flags 关闭该浏览器 UI；证据中不含它，也不作为产品问题。
- **只读**：全程仅 GET 与页面交互，未提交答题、评分、卡片翻转、上传或任何写接口；未改 `frontend/src`、未改后端。
- **构建时序**：主截图采于 10:09–10:12 的 dist（10:03 重建，`index-BKurfIp7.js`）；审计期间 10:22 又被并行开发重建为 `index-BeuYho26.js`（课程 WIP）。10:33 对 `/library`、`/knowledge` 的 **1440 截图**用当前 dist 重拍，逐像素一致（ImageChops diff = 0）；10:28 检查器同样 0/0。因此下列视觉结论对当前版本仍成立。
- **尺寸**：主截图为 1440×900 / 390×844 首屏；另附 3 张 390 全页（聊天、单词、卡片）与 4 张加载/空态，用于看首屏以下的证据。

## 3. 总体视觉判断

方向是成立的：**中性外壳 + 6 个低饱和学科色（身份）+ 3 个状态色（数据）**，没有渐变、玻璃、彩色侧栏或大面积色块；知识卡与单词卡都把颜色用在“学科/状态”该在的位置。页面骨架、左边缘、卡片圆角、按钮高度和字号层级基本统一，1440 与 390 均无页面级横向溢出。

问题集中在收尾层：**加载态不可见、移动端奇数统计卡的孤儿单元、学科身份色碰撞、聊天移动端首屏被会话列表占满，以及少数卡片/表单的细节**。没有发现配色过量、对比度不足或字号过小的系统性问题。

## 4. 问题清单

### P1（阻塞核心任务 / 整屏不可用）

| ID | 页面 | 现象 | 证据 | 级别 | 一句话建议 |
|---|---|---|---|---|---|
| S1-01 | 对话 `/chat` | 打开即选中最近会话 `tutor测试`，`GET /api/chat/sessions/…/messages` 返回 **500**，消息区整块显示「消息加载失败」；同时出现常驻 toast「服务器处理失败，请稍后重试」。toast 在 1440 遮住「发送」按钮下缘，在 390 遮住错误卡的「重试」。后端日志已定位：`ResponseValidationError: web_search_skipped_reason` 收到 `'fetch_failed'`，但 Literal 只允许 `off/no_config/hit_local/timeout/error/no_results`。 | [chat-1440.png](screens-b18/chat-1440.png) · [chat-390.png](screens-b18/chat-390.png) · [chat-390-full.jpg](screens-b18/chat-390-full.jpg) | **P1** | 后端把 `fetch_failed` 加入枚举（或映射为 `error`）；前端保留输入框可用，错误改内联并放在 composer 上方，toast 不遮主操作。 |

> 说明：这是运行时可复现的功能阻塞，不是样式回归；但它让 `/chat` 的默认状态不可用、消息气泡/引用样式无法验收，因此按 P1 记录。`curl` 复测同样为 `500 {"detail":"服务器处理失败，请稍后重试"}`。定位：`backend/app/schemas.py:170` 的 Literal 缺少 `fetch_failed`，而 `backend/app/services/research.py:360` 会写入该值。

### P2（明显但可绕过 / 收尾级）

| ID | 页面 | 现象 | 证据 | 级别 | 一句话建议 |
|---|---|---|---|---|---|
| S1-02 | 对话 390 | 会话列表 + 会话头 + 模式条占满首屏：整页高 1196px，输入框 top ≈ **1016px**（首屏 844px），核心输入在首屏外约 172px；必须先滚过 4 条会话和错误卡。 | [chat-390.png](screens-b18/chat-390.png) · [chat-390-full.jpg](screens-b18/chat-390-full.jpg) | P2 | `<768` 把会话列表收进下拉/抽屉，聊天区 `100dvh` 内部滚动，composer 吸附底部。 |
| S1-03 | 全局加载态 | `Skeleton` 组件用 `bg-surface`（`#f9f9f9`）铺在白色页面上（≈1.02:1），/knowledge 加载时整页看起来是空白；实测骨架区像素为 `(249,250,251)`，与 `#fff` 几乎不可分。 | [knowledge-loading-1440.png](screens-b18/knowledge-loading-1440.png) · [knowledge-loading-390.png](screens-b18/knowledge-loading-390.png) | P2 | 骨架至少用 `#f0f0ee` 或 1px 边框/12% 灰调，保证“正在加载”可被看见；保留 3×80px 的真实布局尺寸。 |
| S1-04 | 学科身份色 | 5 个学科中有 **3 个同色**：高等数学、结构化程序设计、英语四级都分配到 `--subject-blue #496989`（hash 碰撞）；学科页三张卡片的圆点、资料库筛选条三枚圆点完全一样，削弱“6 色身份”的辨识。 | [subjects-1440.png](screens-b18/subjects-1440.png) · [library-1440.png](screens-b18/library-1440.png) | P2 | 按“创建顺序/当前最少使用”分配 6 色直到用尽，而不是对 UUID 取模；或尊重已保存的学科色。 |
| S1-05 | 错题本 / 考试救急 / 英语写作 390 | 奇数统计卡在 2 列网格留下空半行：错题本「已掌握 0」、考试救急「危急 3」各自独占左半行；写作 5 个统计卡（3/5.7/1/1/1）最后一张「单句翻译」同样落单。 | [review-390.png](screens-b18/review-390.png) · [cram-390.png](screens-b18/cram-390.png) · [english-writing-390.png](screens-b18/english-writing-390.png) | P2 | 最后一张奇数卡 `grid-column: 1 / -1`，或 3 个统计时改成 3 等分窄列。 |
| S1-06 | 学科 `/subjects` 1440 | 5 张卡放进 3 列，第二行只剩 2 张 + 一个空单元；卡片下方还有约 325px 空白，整页下半屏读数“未完成”。 | [subjects-1440.png](screens-b18/subjects-1440.png) | P2 | `xl:grid-cols-5` 或 `repeat(auto-fit,minmax(210px,1fr))`，让 5 张卡在一行收齐。 |
| S1-07 | 自测 `/quiz`、卡片 `/cards` 1440 | 「资料范围」下拉被拉满整张卡：实测触发按钮宽 **1094px**，值只有左侧几个字，chevron 在 1370px；与左侧 82/61px 的「题目数量/难度」形成极端宽度差。 | [quiz-1440.png](screens-b18/quiz-1440.png) · [cards-1440.png](screens-b18/cards-1440.png) | P2 | 把 DocumentSelect 限制在 420–480px，或表单改两列；不要用一个 1094px 的控件承载 6 个字。 |
| S1-08 | 英语写作 390 | 「主题（可选）」一行挤了输入框 + 生成题目 + “通常约 10 秒”：输入框实测仅 **127px**，占位文字「例如：校园生活、传统文化」被截断；按钮和提示贴在一起。 | [english-writing-390.png](screens-b18/english-writing-390.png) | P2 | 主题输入独占一行；生成题目与耗时提示移到下一行，提示可右对齐或放在按钮下。 |
| S1-09 | 英语单词卡 390 | 自评三键不一致：「认识」「模糊」是 1px 边框的 secondary，**「忘了」是 ghost（border 0、文字 `#636361`）**，看起来像禁用/次要链接；且三个按钮在“未翻面”的正面就已可见可点。 | [english-words-390.png](screens-b18/english-words-390.png) · [english-words-390-full.jpg](screens-b18/english-words-390-full.jpg) | P2 | 三键统一 secondary 样式；翻面前禁用（或先翻面再出现自评），保持三档等权。 |
| S1-10 | 卡片 `/cards` 390 | 筛选行右侧「点击卡片翻面」被挤成两行（实测 68×48px）；卡面 358×375px，问题在上、答案链接在下，中间约 180px 空白。1440 的三张卡同样有约 120px 中段空白。 | [cards-390.png](screens-b18/cards-390.png) · [cards-390-full.jpg](screens-b18/cards-390-full.jpg) · [cards-1440.png](screens-b18/cards-1440.png) | P2 | 提示移到卡片上方/筛选行下方；问题在卡面垂直居中，或把卡高压到 280px 左右。 |
| S1-11 | 资料库 390 / 768 | 学科筛选条是 `overflow-x-auto`（scrollWidth **1150** / clientWidth **358**），但右缘直接切断「计算机网络…」，没有渐隐或“可横滑”提示；390 下三个导入入口折成三行（粘贴文本/网页链接一行，arXiv 单独一行），768 下 arXiv 也单独掉到第二行。 | [library-390.png](screens-b18/library-390.png) · [library-768.jpg](screens-b18/library-768.jpg) | P2 | 筛选条加右缘渐隐/箭头；`<md` 把粘贴/网页/arXiv 收进「+ 导入」菜单，768 保持一行。与 S0-07 同源，1440 已修复，390 仍在。 |
| S1-12 | 识图 `/ocr`、英语写作 | 两张表单页用 ①② 作为步骤标记（「① 选图 / ② 识别 / ③ 使用」「① 选题 / ② 作答」）。圆圈序号是 house style 明确禁止的装饰性编号；它们既不是数据，也没有真正的步骤进度组件支撑。 | [ocr-390.png](screens-b18/ocr-390.png) · [english-writing-390.png](screens-b18/english-writing-390.png) | P2 | 去掉圆圈数字，仅保留标题；若顺序重要，用真实 `<ol>` 或顶部步骤条（带完成态）。 |
| S1-13 | 390 表单控件 | select/input 高度 36–42px：题目数量/难度 36、知识点筛选 40、资料库搜索 42；按钮已是 44px，但输入类控件仍低于 44px 触控下限。 | [quiz-390.png](screens-b18/quiz-390.png) · [knowledge-390.png](screens-b18/knowledge-390.png) · [library-390.png](screens-b18/library-390.png) | P2 | `<md` 下给 select/input 加 `min-height: 44px`，与按钮同一触控基线。 |

## 5. Top 5 最影响观感/使用的问题

1. **S1-01 对话 500**：默认会话打开即报错，整块消息区不可用，还伴随遮挡 composer 的 toast。这是本次唯一的 P1；先修后端枚举，再调 toast 位置。
2. **S1-02 移动端对话首屏被会话列表占满**：输入框在 1016px，首屏 844px，用户看不到“可以输入”这件事。收会话列表、composer 吸底是收益最大的一处移动端布局改动。
3. **S1-03 加载骨架隐形**：`#f9f9f9` on `#fff`，加载时页面像空白；会给“卡住了/没数据”的错觉。改一个灰阶就能解决。
4. **S1-04 学科身份色碰撞**：设计方向承诺 6 色身份，实际 5 个学科里 3 个同蓝；在学科页和资料库筛选条上最刺眼。分配算法应从 hash 改为去重。
5. **S1-05 移动端统计卡孤儿单元**：错题本/考试救急/写作三页都出现空半行，是最容易被一眼看到的“没对齐”。

## 6. 设计方向核对

### 6.1 颜色

| 角色 | Token | 落地位置 | 判断 |
|---|---|---|---|
| 学科身份 ×6 | `#496989 / #76618b / #467773 / #856d45 / #946171 / #617582` | 知识点卡 3px 顶带 + 8px 圆点、学科卡圆点、资料库筛选 chip 圆点、单词卡 CET 级别条（blue/purple） | 低饱和、克制，方向正确；**S1-04 碰撞**削弱身份。 |
| 状态数据 ×3 | `#427456 / #a45151 / #89652b` | 掌握度环（20/35 红、50 琥珀）、错误次数红字、救急优先级徽章、写作分档 pill | 颜色只落在数据/状态上，且有文字伴随，不依赖颜色单独传意；通过。 |
| 外壳 | `#fff / #f9fafb / #eaeaea` 等 | 页面、卡片、分隔 | 中性、无渐变、无玻璃；通过。 |

- **色彩过量**：没有。彩色只出现在 8px 点、3px 带、环形进度与状态徽章上，未形成大面积色块。
- **对比度**：对 12 页 × 1440/390 的全部可见叶子文本做颜色/背景采样，**未发现低于 4.5:1 的文本**；也未发现 <11px 的文本。灰色次级文案（`#636361` on white ≈ 6.0:1）安全。
- **一致性**：同一学科在资料库、学科页、知识点卡上的颜色由 ID hash 固定，跨页稳定（这是优点）；但 hash 造成的碰撞见 S1-04。

### 6.2 知识点卡与单词卡

- **知识点卡**：学科色 3px 顶带 + 圆点 + 环形掌握度 + 重要度 5 格色阶，四项都在；环的红色（20/35%）与琥珀（50%）和 `masteryTone` 阈值一致，数字同时可读。符合 S1-C 方向。
- **单词卡**：词卡形态、CET6 紫色 24×4 级别条、翻面按钮都在；`data-raised` 才出现的浮起阴影也符合“仅浮起态”。结构上符合；细节问题见 S1-09（自评三键）与 S1-10（卡片中段空白）。
- **卡片页的知识卡**是“笔记卡”，不是知识点卡，没有学科带/圆点；如果产品希望它也承担学科身份，需要再补一条身份线，但当前不算违背方向。

### 6.3 类型、间距、溢出

- **字体**：Instrument Sans 100% 加载，13/15/16/18/24/32 六档；h1 24px/400；数字 tabular；没有 48px+ 的展示型数字。通过。
- **间距/框架**：1440 下内容左缘 276、右缘 1404（侧栏 240 + 36 外边距），390 下左右 16；卡片 gap 16、面板圆角 22、内容宽 1128。左边缘基本一条线。通过。
- **溢出**：12 页在 390/1440 的 `documentElement.scrollWidth - clientWidth` 全部为 **0**；只有资料库筛选条是内部横向滚动（S1-11）。
- **768**：侧栏折成 64px 图标轨，所有导航都有 `aria-label` 与 `title`；问题是资料库检索区换行（S1-11）。

### 6.4 空态 / 加载态

- **加载**：Skeleton 存在但不可见（S1-03），这是本轮最值得修的“状态”问题。
- **空态**：知识点无结果（[knowledge-empty-1440.png](screens-b18/knowledge-empty-1440.png)）、写作未出题、识图等待图片都有清晰的图标+一句说明+下一步；结构完整。知识点空态的「去资料库」和“搜索无结果”的因果略不匹配（更适合“清除搜索”），但不计入 P2 计数。
- **错误态**：对话错误卡的文案与重试按钮本身清楚；问题是 500 让默认页一直停在这里（S1-01）。

## 7. 走查通过项

- 检查器（`/library`）1440/768/390 **0 FAIL / 0 WARN**；该页无标题缺失、无 hero 遮挡；“无空白半屏”只代表检查器所测页面。
- 12 个页面均有唯一 h1（英语两 tab 共用「英语学习」；其余为 `资料库/学科档案/知识点/对话/自测/错题本/考试救急/识图/学习卡片/设置`），24px/1 行。
- 390：无页面级横向溢出；移动菜单可打开，关闭键 44×44，12 个导航项全部带文字；768 图标轨每项有 `aria-label` + `title`。
- 数据一致：今日任务 27 = 错题 9 + 单词 0 + 薄弱 18；学科计数 3+0+0+0+3 = 6；考试救急 总 18 / 薄弱 18 / 危急 3；错题本 待复习 9 / 总 10 / 已掌握 0；均能从列表/统计对上。
- 空态/错误态文案均有“下一步”，不是空白框；写作历史分档 pill 已使用正/负状态色（差 1-3 红、及格 7-9 绿），状态色落在数据上。
- 表单与卡片在 1440 的右侧边界统一（1404），未发现卡片停短或孤立 KPI（1440）；卡片正面的中段空白是设计取舍，见 S1-10。

## 8. 截图索引

| 页面 | 1440 | 390 | 补充 |
|---|---|---|---|
| 资料库 | [library-1440.png](screens-b18/library-1440.png) | [library-390.png](screens-b18/library-390.png) | [library-768.jpg](screens-b18/library-768.jpg) |
| 学科 | [subjects-1440.png](screens-b18/subjects-1440.png) | [subjects-390.png](screens-b18/subjects-390.png) | — |
| 知识点 | [knowledge-1440.png](screens-b18/knowledge-1440.png) | [knowledge-390.png](screens-b18/knowledge-390.png) | [加载 1440](screens-b18/knowledge-loading-1440.png) · [加载 390](screens-b18/knowledge-loading-390.png) · [空态 1440](screens-b18/knowledge-empty-1440.png) · [空态 390](screens-b18/knowledge-empty-390.png) |
| 英语-单词 | [english-words-1440.png](screens-b18/english-words-1440.png) | [english-words-390.png](screens-b18/english-words-390.png) | [390 全页](screens-b18/english-words-390-full.jpg) |
| 英语-写作 | [english-writing-1440.png](screens-b18/english-writing-1440.png) | [english-writing-390.png](screens-b18/english-writing-390.png) | — |
| 对话 | [chat-1440.png](screens-b18/chat-1440.png) | [chat-390.png](screens-b18/chat-390.png) | [390 全页](screens-b18/chat-390-full.jpg) |
| 自测 | [quiz-1440.png](screens-b18/quiz-1440.png) | [quiz-390.png](screens-b18/quiz-390.png) | — |
| 错题本 | [review-1440.png](screens-b18/review-1440.png) | [review-390.png](screens-b18/review-390.png) | — |
| 考试救急 | [cram-1440.png](screens-b18/cram-1440.png) | [cram-390.png](screens-b18/cram-390.png) | — |
| 识图 | [ocr-1440.png](screens-b18/ocr-1440.png) | [ocr-390.png](screens-b18/ocr-390.png) | — |
| 卡片 | [cards-1440.png](screens-b18/cards-1440.png) | [cards-390.png](screens-b18/cards-390.png) | [390 全页](screens-b18/cards-390-full.jpg) |
| 设置 | [settings-1440.png](screens-b18/settings-1440.png) | [settings-390.png](screens-b18/settings-390.png) | — |

## 9. 覆盖与限制

- **检查器范围**：按任务单只跑了 `/library`（1440/768/390）；其余 11 个页面以人工截图走查为准，不能把 0 FAIL / 0 WARN 外推为“全站检查器通过”。
- **只读**：未提交自测、未揭晓错题答案、未翻转/评分单词卡、未点击卡片翻面、未上传文件、未触发生成类接口；因此“答对/答错、评分后、翻面后”的状态色只在代码中确认，未做视觉验收（写作历史的“差/及格” pill 是已渲染数据，已纳入核对）。
- **对话**：500 使消息气泡、引用 `[1]`/`[W1]`、KaTeX、研究进度条等无法在本次截图验收；只验收了会话壳、模式条、composer 与错误态。
- **加载**：只在 `/knowledge` 做了受控加载（暂停 `/api/knowledge-points`），Skeleton 为共享组件；其他页的骨架未逐一截图。
- **768**：只按检查器看了 `/library`，其余页面以 390/1440 为主；768 的筛选折行问题只记录资料库。
- **构建**：审计期间 dist 被并行开发重建两次（10:03、10:22），侧栏的「课程」是未提交 WIP；`/courses` 不在任务页清单，未审。已抽验当前 dist 与交付截图像素一致。
- **真机**：390 为 CDP 移动视口模拟，未上真机；安全区、软键盘、触控反馈未覆盖。

## 10. 清理

- 截图结束后已执行 `taskkill //F //IM msedge.exe`，无 `msedge.exe` 残留（系统里仍有与本次审计无关的 `msedgewebview2.exe`，未处理）。
- 审计开始时 8000 端口无服务，由本次审计启动的 uvicorn 仍在运行（`127.0.0.1:8000`，health 正常），方便后续复核；不需要时可停止。
- 临时脚本与中间全页图在 `D:\tmp\b18qa\`（仓库外），交付物只写入 `docs/audit/`。
