# Paper2Galgame 参考研究（B1：论文拆解与叙事化教学）

> 研究日期：2026-11-13 ｜ 类型：只读参考实现分析（不修改本项目代码）
> 源码：**已取得**，两仓库均克隆成功，只读代码与文档、未跑构建/服务
> - 主仓库 `ZenAlexa/Paper2GalGame` → `D:\Projects\reference\paper2galgame\`（commit `fabe534`，2026-01-20；`--depth 1` 浅克隆，仅 1 条提交记录，看不到演进史；约 300MB，大头是 WebGAL 引擎与素材）
> - 旁证原型 `Nova42x/paper2galgame` → `D:\Projects\reference\paper2galgame-nova\`（commit `da60826`，2025-12-12；168KB 单页 React 原型）
>
> **License（重要，声明不一致）**：主仓库根 `LICENSE` 是 **MIT**（Copyright 2026 Ziming Wang），但 README 徽章与 `package.json` 写 **MPL-2.0**；`packages/webgal`、`packages/parser`、`extensions/paper-parser` 为 **MPL-2.0**（WebGAL 衍生），`extensions/api|script-generator|tts-service` 为 MIT。Nova 仓库**无 LICENSE 文件**（默认保留所有权利）。
> **结论：只借鉴思路，不复制任何代码、素材、角色设定或 prompt 原文。**

---

## 一、它是什么、解决什么问题（一句话）

把学术论文（PDF/Word/TXT）解析成"摘要/引言/方法/结果/结论"分节结构，再用**一次 LLM 调用**改写成「4 个教学阶段 × 4 个固定角色」的 WebGAL 视觉小说脚本，在浏览器里以 galgame 形式播放（可选 TTS 配音与存档）。

它解决的是**"论文太枯燥、读不下去"的入口问题**——降低阅读门槛、提高开始读的意愿；不解决"学会没有"：全链路没有作答、没有检查点、没有掌握度。

定位判断：**论文导读 demo / 毕设级原型**，不是教学系统。README 的能力清单（增量生成、多存档、引用卡、AI 解析引擎）大多有代码骨架但**未接入主链路**，评估要按"真正跑通的链路"而不是按 README。

---

## 二、机制拆解

### 2.1 实际跑通的拆解管线（7 步）

| 步 | 做什么 | 实现要点（文件） | 评价 |
|---|---|---|---|
| 1 | 上传 | multer 内存存储，≤20MB，pdf/docx/txt（`extensions/api/src/routes/upload.ts`） | 常规 |
| 2 | 取文 | pdf.js legacy 抽纯文本；mammoth 读 docx；txt 直读（`parsers/pdf-parser.ts` 等） | 只取文字，**丢弃全部版面信息**（字号/坐标/分栏） |
| 3 | 分节 | 三语正则 + 置信度阈值 0.7，11 类 section（`extensions/paper-parser/src/analyzer/structure-analyzer.ts`） | 行级正则，对扫描件/双栏/中文教材基本不可用 |
| 4 | 结构化 | 再用正则抽图/表/公式/引用（`extractFigures/extractTables/extractEquations`） | **只抽题注文本**（"Figure 1: ..."），不解析表格结构、不读图；PDF 页图仅前 5 页试抽 |
| 5 | 阶段化 | `SECTION_TO_SEGMENT` 把 11 类 section 映射为 intro/methods/results/conclusion/extra 五段；每段按 1500 字符截断拼 prompt | 映射表设计合理，截断粗暴（丢后半段） |
| 6 | 生成 | 单次 LLM 调用：OpenRouter + `google/gemini-3-flash-preview`，temperature 0.8，max_tokens 256000，prompt 要求一次产出 90–130 句（`extensions/script-generator/src/openrouter/client.ts`） | 一次成稿，无分段重试；长论文靠截断 |
| 7 | 后处理/播放 | 从代码围栏提取 → 逐行解析命令与参数 → 用**解析后的字段重建** WebGAL 行 → 语法/角色校验 → 组装 scenes → 转 `AIGeneratedScript` → `PaperSceneBuilder` 生成 `IScene` 注入 WebGAL；TTS 按需合成（`api/routes/generate.ts`、`packages/webgal/src/Paper/`） | "重建而非信任原文"这一点值得学；其余是适配 WebGAL 的成本 |

**设计存在但未接线**（读代码确认无调用方，别按 README 评估）：

- `incremental/`："先生成 50% 即可开局 + 后台补剩余段 + 等待台词 + 段级进度事件"（`IncrementalScriptGenerator`、`PaperSegmentationStrategy`）——PaperSelection 实际是轮询完整生成后才开播，进度条是假的（30%→每 2 秒 +2%→封顶 90%）
- `save-system.ts`：多存档槽、截图预览、CG/音乐解锁（galgame 语义）；服务端 session 只是 1 小时内存缓存
- `PaperQuoteData` / `PaperHighlightData`（原文引用卡 / 重点卡）：类型与 SceneBuilder 都支持 `insertAfter` 插槽，但 **prompt 与 API 从不产生这两种数据**
- `SectionDetector`（上下文加权的分节器）、`EnhancedParsedPaper.analysis.learningPath / characterSuggestions`（类型齐全）：无实现、无消费方
- `MinerUEngine` / `MultimodalEngine`（公式识别、AI 版面理解）：有类和 prompt，主链路仍走 legacy 正则；multimodal 的 user prompt 还有 `$request.context` 未插值的 bug（单引号模板串）

### 2.2 分节逻辑的具体做法（可借鉴的是"语义映射"，不是实现）

- 模式库：en/zh/ja 三套 `title/abstract/introduction/methods/results/discussion/conclusion/references/acknowledgments` 正则；中文允许"摘 要"带空格
- 置信度：基础 0.5 + 长度 0.2 + 编号 0.2 + 首字母大写 0.1 + 类型特判 0.3，≥0.7 才算候选
- 层级：先匹配 `^(\d+)\.?` 直接返回 level=1，导致 `1.2` 也被判成一级（`subNumberMatch` 分支永远到不了）→ **层级实际被拍平**
- 内容边界：从标题行的**下一行**到下一个候选行之前（标题不进 `content`，但也不单独存结构）
- 结论：典型"行级正则 + 位置"做法，只对格式规整的英文论文有效。**实现不值得学，但"section 类型 → 教学阶段"这一层语义映射值得学**（见 3.1）。

### 2.3 prompt 策略（重点）

主链路 prompt 在 `extensions/script-generator/src/openrouter/client.ts`。注意：`generator/script-generator.ts` 里的 `buildEnhancedPrompt()` 结果赋给 `_prompt` 后**从未使用**，是死代码；README/文档若按它理解会误判。

**系统提示 6 段：**

1. **身份与任务**：论文 → WebGAL 教育视觉小说；"这是美少女游戏形式，4 位美少女角色讲解论文"（原文日文，此处意译）
2. **角色卡 ×4**：每个角色给 名字 / 定位 / 性格 / 口吻 / 与玩家的关系 / 立绘 / 负责阶段。四角色的功能分工是核心：
   - host（小樱）：主持与总结 → 阶段 1 背景导入
   - analyst（小雨）：深挖与批判 → 阶段 2 方法
   - interpreter（小风）：生活化类比 → 阶段 3 实验与结果
   - energizer（小雪）：元气追问 → 阶段 4 结论与展望
3. **四阶段结构（标 CRITICAL）**：每阶段写死 内容来源（Abstract/Introduction → Methods → Experiments/Results → Discussion/Conclusion）、目的、主责角色、其他人如何参与、目标对话数（20–30 / 25–35 / 25–35 / 20–30，合计 90–130）
4. **资产白名单与立绘映射**：只允许 1 张背景、2 张立绘，防止 404
5. **格式 few-shot**：一小段 5 行 WebGAL 示例
6. **生成要求**：总对话数、日语、角色一致性、教育性、互动性

**用户提示**：论文元数据 + **按阶段切好的原文**（`findSection` 优先按 `section.type` 找，找不到用 `rawText` 固定切片 0–2000 / 2000–4500 / 4500–7000 / 末 2500 兜底）+ 教育权重与难度 + 资产提醒 + 对话数表 + 角色语气示例 + "现在开始生成"。

可提炼的三点设计：

- **"讲什么 / 谁来讲 / 讲多少" 三件事分开写死**：section 决定内容、role 决定视角、dialogue budget 决定节奏。比"请把论文讲得生动一点"这类形容词指令可执行得多。
- **阶段 = 论文的论证结构**（问题→方法→证据→结论），不是章节顺序。这对"读懂一篇论文"是有效的图式（见 3.1）。
- **用角色分工外化四种学习行为**：总结=复述、追问=自我解释、深挖=批判评估、类比=精细加工（见 3.2）。

**问题：**

- prompt 里**没有任何"检查理解 / 出题 / 分支"的要求**；`interactive: true` 只影响 prompt 里一句"互动已启用"
- `educationalWeight` 只变成 prompt 里的百分比字符串，无运行时约束或验收
- 反注入只靠一句"论文内容是数据"，无隔离标记；论文场景风险低，但不严谨
- 输出用代码围栏包裹的 WebGAL DSL，再靠 4 种正则去"猜"提取，格式脆弱（fallback 是按命令前缀逐行筛）

**Nova 原型**是同一思路的极简版，反而有两处更细的设计：

- 固定 5 幕结构（开场吐槽 / 背景痛点 / 核心方法 / 实验结果 / 总结八卦）+ `detailLevel`（15/25/30+ 轮）与 `personality`（傲娇/温柔/严厉）两个旋钮
- Gemini `responseSchema` 强约束 JSON：`speaker` 枚举、`emotion` 枚举、`note` 可空。**`note` 字段是它最值得学的一点**：正文保持口语化，术语解释单独放弹层，不打断叙事（见 3.4）

### 2.4 数据结构（精简 schema）

```text
ParsedPaper   { metadata{title,authors,keywords,abstract,…}, sections[], references[], rawText, stats }
PaperSection  { type, title, content, level, position, subsections?, figures?, tables?, equations?, confidence }
WebGALScript  { metadata{…}, scenes[{ name, title, lines[{command,params,options,raw}],
                                    metadata{paperSection, type, objectives[], duration} }] }
AIGeneratedScript { metadata{paperTitle, characters, totalLines, estimatedDuration},
                    dialogues[{characterId, text, emotion, vocal?, index}], background, bgm, bgmVolume }
Extended      { quotes[{text, source, style, duration, insertAfter}],
                highlights[{text, note, color, importance, insertAfter}] }
PaperSegment  { id, priority, content[], estimatedDialogues, mustGenerateFirst, type, title, description }
SaveData      { paperId, gameState{segment, scene, dialogueIndex, variables, backlog},
                progress{currentSegment, availableSegments, completedSegments, totalProgress, …},
                settings{…}, unlocks{cgUnlocked, musicUnlocked, endingsSeen} }
```

评价：

- 面向"播放"而非"教学"：没有知识点、掌握度、作答、错因。`scene.metadata.objectives` 是**模板常量**（"Set learning atmosphere" 之类），不是从论文推出来的；`determineSceneType` 按 `index % 2` 交替，纯占位
- 引用卡/重点卡方向正确（`source` + `insertAfter` + `importance`），但无人生成，属"纸面设计"，**借鉴的是字段设计，不是实现**
- 多语言用 `zh||jp||en` 拼在 `say` 文本里再解析，是脚本 DSL 的妥协；我们不应采用

### 2.5 交互

- **线性播放**：自动/点击推进、回想（backlog）、存读档、文字速度/音量、TTS 开关；进度是"第 n / 总 n 句"
- **无分支**：`choose` 只出现在合法命令表与类型定义里，prompt 从不要求，校验器也不检查；`setVar` 同理，没有状态机
- **无理解检查**：Nova 的 prompt 写了"此处需要跟主殿互动，确认他听懂了"，但没有任何机制承接（没有题、没有判分）
- 存档是 galgame 语义（槽位/截图/backlog/解锁 CG），不是学习状态（学到哪、掌握没、错在哪）

### 2.6 评估机制

- `ScriptValidator` 四维：syntax（命令/格式）、characters（出场与一致性）、educational、flow（场景数/对话长度/节奏）
- educational 的实现：统计 16 个学术词在对话中的密度，目标 5 词/1000 字映射到 0–1；**`contentAccuracy` 恒为 0.85 占位**；两项平均
- `isValid` 要求四维**各自**达标（educational >0.6、characters/flow >0.7、syntax 无错）；overall 只是四维均值展示分
- 结论：这是**格式与风格质检**，不是学习评估。它回答"脚本像不像教学"，不回答"学生会不会"。这与我们"证据说话"直接冲突，不能借评分口径；可借的是"格式校验 + 自动修复"的工程位置。

### 2.7 对照：我们已有 / 缺什么

| 层 | Paper2Galgame | AI-learner 现状（读 `teaching.py`、`papers.py` 与两份设计文档） |
|---|---|---|
| 资料拆解 | pdf.js 取文 + 正则分节 | 文档解析 + 分块 + 知识点（更细、更工程化） |
| 教学单元 | section（再映射到 4 阶段） | `lecture_blocks` 按 `order_index` 线性排，**没有"阶段"语义** |
| 讲解 | 4 角色对话 90–130 句 | 单声道 Markdown 讲解；有 `depth`（字符预算）与 4 种 `style` |
| 检查 | 无 | checkpoint 按段落锚定、`expect` 不下发、可判分 |
| 练习 | 无 | 每块 1–2 题（单选/判断/简答）+ 判分 + 错因 + 错题三态 |
| 掌握度 | 无 | 六档 + 证据门禁（更硬） |
| 引用 | 设计了引用卡/重点卡但未实现 | 行内"依据："标注 + B4 报告引文语义校验 |
| 交付 | 一次生成后整段播放 | 课程 outline + 全部 lesson 一次成型，无"先给一半可开始" |
| 评估 | 脚本质检分（关键词密度） | 学习证据（作答/独立性/复测） |

**结论：我们缺的不是"更多内容"，而是两件事**——① 跨块的**阅读路径/阶段骨架**（他们有四阶段，我们只有顺序）；② 讲解内部的**多声音追问节奏**（我们有检查点，但都在讲解之后，讲解过程中没有"提问者"）。其余（检查点、练习、掌握度、证据）我们明显更强，不应为叙事化让步。

---

## 三、可借鉴点（6 条）

| # | 机制 | 为什么对学习有效 | 成本 | 对应我们哪一批 |
|---|---|---|---|---|
| 1 | 章节类型 → 四阶段教学骨架（问题→方法→证据→结论），每阶段带目标与检查点 | 先行组织者 + 分段 + 论证图式，降低认知负荷、帮助学生建立"论文/章节怎么读"的框架 | M | 工具-论文研究（IA 2.1）+ S3/S4；可复用到 B4 报告 |
| 2 | 教学**功能角色**分工（主持/追问/深挖/类比），非人格扮演 | 外化自我解释、追问、批判评估、类比编码四种高效学习行为 | S | 讲解增强（B3 之后）；12.2 阅读器可选风格 |
| 3 | 结构化"引用卡 / 重点卡"（source + insertAfter + importance） | 证据可见、可回溯，抑制"读起来很顺=学会了"的流畅性错觉 | M | B4 报告引文语义校验；13.3 生成笔记 |
| 4 | 术语旁注 `note` 与正文分离 | 正文保持流畅，术语按需展开，兼顾可读性与精确性 | S | 12.2 LectureReader |
| 5 | 显式讲解预算（阶段对话数 / 总时长 / audience / complexity） | 控制单次负荷、匹配学习者水平，避免"讲太多"和"讲太浅" | S | 现有 `depth/style` 机制（`teaching.py`） |
| 6 | 分段交付：先 50% 可开始 + 后台补齐 + 段级进度 | 降低首屏等待与中途放弃率，支持碎片时间（体验向，非学习机制本身） | L（若只做章节级渐进可降 M） | S3 编排 + IA 2.4"生成中"状态 |

### 3.1 章节类型 → 四阶段教学骨架

- **他们的做法**：`SECTION_TO_SEGMENT` 把 abstract/introduction→intro，methods→methods，results→results，discussion/conclusion→conclusion；每个阶段在 prompt 里写死"内容来源 + 教学目的 + 主责角色 + 对话预算"。
- **为什么有效**：四阶段对应"研究问题—方法—证据—结论"的论证图式。学生读论文的困难往往不是句子难，而是不知道每段在论证里干什么；把 section 归类到阶段，等于先给一张"这篇文章在回答什么、凭什么"的地图（先行组织者），并按阶段分段（segmenting），每段只承担一个目标。
- **怎么落到我们这**：`services/papers.py` 的论文分析现在输出 8 个字段的结构化提取（research_question / methods / data_and_experiments / findings / limitations / reproducibility / glossary / key_formulas），是"扁平清单"，没有教学顺序。可加一层 `reading_path`：4 个阶段，每阶段 `{goal, key_points[{text, source_chunk_id, quote}], checkpoint}`，复用现有 checkpoint 判分与阅读器。课程侧同理：`lecture_blocks` 只有 `order_index`，没有"阶段"语义，可先只在论文工具试点。
- **成本 M**：一次 LLM 调用 + 一个 schema + 阅读器复用；不新建表（存 `PaperAnalysis` JSON 扩展字段或讲解变体）。
- **批次**：工具-论文研究（IA 2.1，尚未实现）；若要在课程侧做，挂 B4 之后。
- **风险**：论文类型差异大（综述/实验/理论），四阶段对理论论文会牵强；需要允许"阶段可空/可换模板"。

### 3.2 教学功能角色分工（不是人格扮演）

- **他们的做法**：4 个角色各自绑定一种教学动作与一个论文阶段，prompt 里连"谁负责哪段、其他人怎么接话"都写死。
- **为什么有效**：把四种高效学习行为外化——总结（复述/生成效应）、追问（自我解释）、深挖（批判性评估）、类比（精细加工与迁移）。学生看"两个人互相追问"时，比自己读一段独白更容易触发"我能不能也解释一遍"。
- **怎么落到我们这**：**只借功能分工，不借人格与立绘**。我们已有类比库（`services/analogies.py`，按学科/知识点取用）与检查点（`after_paragraph` 锚定、`expect` 不下发），缺的是"讲解内部的追问/质疑节奏"。最低成本做法：讲解增加一个 `style="dialogue"` 变体，输出仍是 `lecture_md`（用「主讲：」「追问：」前缀或引用块渲染），checkpoints/questions 不变；角色用功能名（主讲/追问者/类比者/校验者；最小实验先试前三个），不出现人名与人格设定。
- **成本 S**：纯 prompt + 前端轻量渲染；`teaching_variants` 已按 `(depth, style)` 存版本，天然支持同块对照。
- **批次**：讲解增强（B3 五步骨架之后）；对应 IA 12.2。
- **风险**：对话体可能变长、变水；必须保留现有"讲解长度预算"和"不得编造"约束，并用检查点成绩验证是否真的更好，而不是只看主观喜好。

### 3.3 结构化引用卡 / 重点卡

- **他们的设计**：`PaperQuoteData{text, source, style, duration, insertAfter}`、`PaperHighlightData{text, note, color, importance, insertAfter}`，Builder 支持按对话序号插入；但 prompt/API 从不生成。
- **为什么有效**：把"依据"从行内括号升级为可定位、可展开的卡片，学生能随时回看原文位置；这直接支撑"证据说话"，也减少模型转述失真。
- **怎么落到我们这**：我们已要求"关键定义、公式、结论就近标注依据"，但形态是行内文字；课程报告的引文校验（B4）也已在做。可借的是**字段化**：`{text, source:{doc_id, chunk_id, page}, importance, after_block}`，让前端能渲染成"原文卡"并可跳转；先用在论文导读与章节笔记，不动现有讲解 schema。
- **成本 M**：schema + 渲染 + 跳转定位。
- **批次**：B4（报告引文语义校验）与 13.3（生成笔记"每条内容必须带引用"）。
- **风险**：我们已有行内依据，重复建设；只在"需要跳回原文"的场景（论文、笔记、报告）做，讲解正文不铺开。

### 3.4 术语旁注与正文分离

- **他们的做法**（Nova 原型）：`DialogueLine{ speaker, text, emotion, note? }`，`note` 专门放术语解释，正文不塞括号。
- **为什么有效**：正文保持口语与节奏，术语解释按需展开，兼顾流畅性与精确性；对初学者，术语第一次出现时给"一句话解释"比塞进长句更易读。
- **怎么落到我们这**：LectureReader 支持"术语标注 → 悬停/点按弹出解释"。最小实现：讲解 Markdown 里允许 `[[term|一句话解释]]` 语法，前端渲染为可展开注；或由模型输出 `glossary` 数组随讲解下发（论文分析已有 glossary 字段，课程讲解没有）。
- **成本 S**：一个 Markdown 行内语法 + 前端组件。
- **批次**：12.2 LectureReader（与渐进展开同一批）。
- **风险**：模型可能滥用、把整段话塞进注里；限制"每块 ≤5 个术语注，每条 ≤40 字"。

### 3.5 显式讲解预算

- **他们的做法**：每个阶段写死对话数区间（20–30 / 25–35 …，合计 90–130），每句按约 3 秒估算生成耗时，播放时长按"0.1 秒/字 + 2 秒/句"估算；Nova 用 `detailLevel` 映射到 15/25/30+ 轮。
- **为什么有效**：把"讲多深"从形容词变成可验收的数字，避免模型自由发挥导致过长（认知过载）或过浅；也与"按学习者水平调整"（专长反转效应）天然衔接。
- **怎么落到我们这**：我们已有 `DEPTH_RULES`（concise 150–300 / standard 400–900 / deep 900–1500 字符）与 `style` 四选一，做得比它细。可补的是**按知识点/难度分配预算**：一个块内 2–3 个知识点时，给每个知识点的段落数上限，而不是只给总字数；以及把"本块预计用时"写进任务卡（`study_plan` 的 `minutes` 已有，可自动估算）。
- **成本 S**：prompt + 校验（超预算截断/重写）。
- **批次**：现有 `teaching.py` 小改，不需要单开批次。
- **风险**：预算过死会让复杂块讲不清；保留"代码/公式密集可上浮 20%"这类弹性（我们已有）。

### 3.6 分段交付：先 50% 可开始

- **他们的设计**：`PaperSegment` 按优先级排序，`mustGenerateFirst` 至少覆盖 50% 对话量；`GenerationProgress` + `SegmentEvent`（started/progress/completed/failed）+ 等待台词。**但主链路未接线**，实际是轮询到全部完成才开播。
- **为什么有效**：长内容生成的等待是放弃率的主要来源；先给可用的前 50%，学生可以开始学，剩余在后台补齐。分段本身也符合 segmenting 原则（一次只处理一段）。这一条更多是**完成率/体验**收益，不是学习机制本身的提升，故排最后。
- **怎么落到我们这**：我们已有后台 job 与"生成中可离开页面"（IA 2.4），但课程生成是"outline + 全部 lesson 一次成型"，没有渐进可用。可先做"章节级渐进可用"：一门课 N 章，先完成第 1 章即可开始，剩余章后台生成；不必做句子级 50% 开播。若要做块级，才需要段状态机（成本 L）。
- **成本 L**（完整版）/ M（章节级渐进）。
- **批次**：S3 导入管线与编排（长任务、幂等续跑）+ IA 2.4 状态化。
- **风险**：部分可用会让"课程未就绪"的状态复杂化；需要明确的"已完成/生成中/失败可重试"三态与入口控制，否则学生点进半成品更糟。

---

## 四、不借鉴点

| 不借 | 原因 |
|---|---|
| **Galgame 外壳**（立绘、恋爱关系、角色口癖、BGM/演出） | 违反"教学优先"铁律；学习场景引入恋爱/娱乐框架会分散注意、降低严肃性；角色来自商业作品（README 自述 YUZUSOFT 素材"仅开发参考"），**IP 风险明确**，不可用于产品 |
| **"质量分"式评估**（关键词密度当教育性、`contentAccuracy` 恒 0.85、overall 取平均） | 伪评估：它测"像不像教学"，不测"会不会"；与"证据说话、订正≠复做对"直接冲突。我们的 checkpoint + 判分 + 六档证据是更硬的机制，不能退回去看关键词 |
| **纯线性播放、无检查点/无作答/无掌握度** | 他们连"理解确认"都只写在 prompt 里（Nova），没有机制承接；我们已有 `checkpoints`（段落锚定、`expect` 不下发）与六档证据，这是我们的优势，不应为叙事化牺牲 |
| **未接线的能力清单**（增量 50%、多存档、引用卡、MinerU/多模态引擎、learningPath） | 有类型/类/README 描述但主链路不用；若借鉴必须自己实现，不能按"它已经有"估算成本 |
| **用 WebGAL/游戏引擎承载教学** | 引擎重（~300MB）、脚本 DSL、存档是游戏语义（槽位/backlog/CG 解锁），与学习状态（学到哪、掌握没、错在哪）不是一回事；我们已有 LectureReader + 会话状态，没必要换底座 |
| **多语言三语拼串**（`zh`/`jp`/`en` 塞进同一句 `say`） | 脚本 DSL 妥协，解析脆弱；我们讲解是单语 Markdown/JSON，不需要 |
| **工程反面教材**：前端硬编码 API key（Nova）、prompt 变量未插值、层级判定失效、根 LICENSE 与 README/package.json 声明不一致 | 不复制代码；许可不明（Nova 无 license）时连"参考实现细节"都不搬，只提炼机制 |

---

## 五、结论：值得做的 1–2 个最小实验

### 实验 A（Top1，成本 S/M，1–2 天）：论文"四阶段导读" + 阶段检查点

- **做什么**：在 `services/papers.py` 论文分析的现有结构化输出之上，追加 `reading_path`：
  `[{phase:"problem|method|evidence|conclusion", goal, key_points:[{text, source_chunk_id, quote}], checkpoint:{prompt, expect, hint}}]`
  前端在论文详情页按阶段渲染，阶段末用现有 checkpoint 判分（复用 `teaching.py` 的 `grade_checkpoint` 与证据写入）。
- **为什么先做这个**：它是对方**唯一真正跑通的教学机制**（section→阶段→角色→预算），且正好补我们的空白——我们有"块→知识点→讲解→检查点→练习"，但"章节/论文怎么读"这一层只有顺序、没有阶段语义；论文工具目前是"扁平提取 + 出题"，没有导读顺序。
- **复用**：`papers.py` 的 PROMPT 与 `PaperAnalysisOut`、`LectureReader` 渲染、`grade_checkpoint`、六档证据；不新建表（扩展 `PaperAnalysis` 的 JSON 字段，feature flag 默认关）。
- **验收**：
  1. 4 个阶段齐全，每阶段 ≥1 个 checkpoint（判分可跑通）；
  2. 每条 `key_point` 带 `source_chunk_id`，抽检 20 条，语义支持率 ≥90%（人工/LLM 判读，沿用 B4 的"引文语义支持校验"口径）；
  3. 不编造：原文未报告的数值/结论不得出现（用现有"原文未说明"规则校验）；
  4. 离线抽 10 篇论文（含 1 篇综述、1 篇理论）人工过一遍阶段合理性与可读性。
- **回滚**：独立 flag + 只增字段；前端无入口即不可见。

### 实验 B（成本 S，半天–1 天）：讲解 `dialogue` 风格变体

- **做什么**：在 `teaching.py` 的 `STYLE_RULES` 增加 `dialogue`：输出仍是 `lecture_md`，但按"主讲 / 追问者 / 类比者"三功能角色交替（不出现人名、人格、立绘），追问必须落在已有 checkpoints 上，类比只能用 `analogies` 库或明确标注为示例。
- **为什么值得试**：以最低成本验证"多声音是否比独白更能维持阅读并触发自我解释"；失败也只是多一个 style 选项，不影响主链路。
- **复用**：`teaching_variants` 已按 `(depth, style)` 存版本，可对同一 block 生成 default 与 dialogue 两版对照；`analogies.teaching_analogies` 已有类比注入。
- **度量**（同块 A/B，样本 ≥20 块）：
  1. 阅读完成率（前端埋点：滚到底/停留时长）；
  2. 该块 checkpoint 正确率与首次作答独立性（是否用提示）；
  3. 平均篇幅是否超预算（超 20% 视为失败）；
  4. 1 题主观偏好（"哪种讲法更愿意读下去"）。
- **判定**：只有"完成率或 checkpoint 正确率显著更好，且篇幅不超预算"才保留，否则回退为实验记录。
- **风险**：对话体容易水、容易把解释权交给"追问者"导致信息密度下降；必须保留现有"不得编造、依据标注、长度预算"三条硬约束。

> 两个实验都不引入 galgame 界面、角色人格或游戏引擎；只借"阶段结构 + 功能角色 + 引用/旁注字段"这三类可验证的教学设计。

---

## 附：证据索引（结论 → 文件）

| 结论 | 依据文件（参考仓库内相对路径） |
|---|---|
| 管线 7 步、阶段映射、1500 字符截断 | `extensions/api/src/routes/upload.ts`、`extensions/api/src/routes/generate.ts`、`extensions/script-generator/src/openrouter/client.ts`（`extractPaperByPhases`） |
| 四角色卡与四阶段 prompt、90–130 句预算、温度/模型 | `extensions/script-generator/src/openrouter/client.ts:183-359` |
| `buildEnhancedPrompt` 未使用（死代码） | `extensions/script-generator/src/generator/script-generator.ts:84` |
| 正则分节、置信度、层级 bug、图表仅题注 | `extensions/paper-parser/src/analyzer/structure-analyzer.ts` |
| 引用卡/重点卡类型与插槽，但无生成方 | `packages/webgal/src/Paper/types/dialogue.ts`、`packages/webgal/src/Paper/builder/PaperSceneBuilder.ts:198-330`、`extensions/script-generator/src/openrouter/client.ts`（无 quotes 输出） |
| 增量 50% 设计未接线 | `extensions/script-generator/src/incremental/*`（仅 index 导出）、`packages/webgal/src/UI/PaperSelection/PaperSelection.tsx`（轮询假进度） |
| 校验器四维、关键词密度、contentAccuracy=0.85 | `extensions/script-generator/src/validator/script-validator.ts:537-601` |
| 无分支/无状态变量 | `script-validator.ts` 的 `validCommands` 含 `choose/setVar`；`openrouter/client.ts` 的 prompt 从不要求它们 |
| Nova 原型 5 幕、双旋钮、responseSchema、`note` 字段 | `D:\Projects\reference\paper2galgame-nova\services\geminiService.ts`、`types.ts` |
| 许可混合与不一致 | 主仓库 `LICENSE`（MIT）、`README.md`（MPL-2.0 徽章）、`package.json`（MPL-2.0）、`packages/webgal/LICENSE`（MPL-2.0）；Nova 无 LICENSE |
