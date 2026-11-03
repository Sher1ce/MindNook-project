# T14 —— 前端英语学习（Beta 1.4，Codex 执行）

前置：读 `docs/API.md` 第 11 节（写作助手）。**只改 `frontend/src/`**，不改后端，**禁止 git commit**。

## 1. 结构改造：单词本 → 英语学习

- 新建 `pages/EnglishPage.tsx`：「英语学习」标题 + 两个 Tab：**单词** / **写作**；Tab 状态进 URL（`/english?tab=words|writing`），默认 `words`。
- 把现有 `WordsPage.tsx` 的整页内容抽成组件 `components/WordsTab.tsx`（保持原有全部功能：搜索、词条详情+联网查更多、今日任务闪卡/选择题、生词本、每日提醒），放进「单词」Tab。
- 路由：`/words` 重定向到 `/english?tab=words`；撤销从 App 路由表中移除旧 `/words` 的独立登记（保留重定向）。
- 侧边栏：「单词本」改名为「英语学习」，路由 `/english`，图标沿用。

## 2. API 层

`api/types.ts` 新增：`WritingTask`、`WritingDimension`、`WritingReport`（含 sentence_fixes/upgrades/reference）、`WritingSubmission`、`WritingStats`。
`api/client.ts` 新增：`generateWritingTask({type,level,topic?})`、`createWritingTask(payload)`、`listWritingTasks(params)`、`submitWriting(payload)`、`listWritingSubmissions(limit?)`、`getWritingSubmission(id)`、`writingStats()`。

## 3. 写作 Tab（`components/WritingTab.tsx`）

三段式：

**① 选题**
- 类型切换：作文 / 段落翻译 / 单句翻译；级别切换：CET-4 / CET-6
- 「AI 出题」按钮（loading 文案「正在出题…」约 10 秒）→ 显示题面、字数要求与提示
- 「自己出题」：输入题面（或待翻译原文）后保存为题目
- 「换一题」重新生成；题目展示区支持复制

**② 作答**
- textarea（等宽字体可选），右下角实时**字数统计**（英文按空格分词）
- 「上传截图识别」按钮：选图 → `ocrPreview` → 识别文本填入 textarea（可编辑），提示「手写体识别率有限，请核对后提交」
- 「提交批改」：loading 文案「正在按四六级标准批改…」（约 15–30 秒）

**③ 批改报告**
- 顶部大分数 `11 / 15` + 档位徽章（优秀/良好/及格/较差/差，颜色区分）+ 档位描述
- 三个维度小分：名称、分数/满分、进度条、点评文字
- 「总评」段落
- 「逐句修改」表格：原文 / 问题 / 建议（无则显示"未发现明显句子问题"）
- 「词句升级」列表：原词 → 升级词 + 说明
- 「参考范文 / 参考译文」：`MarkdownAnswer` 渲染，可折叠（默认展开作文类、折叠翻译类）
- 底部按钮：「再写一篇」（留在本 Tab 重新选题）、「查看历史」

**④ 历史与统计（写作 Tab 底部）**
- 统计条：总次数 / 平均分 / 各题型次数
- 历史列表：类型 · 级别 · 分数 · 档位 · 时间，点击展开完整报告
- 简单趋势：最近 10 次分数用横向条形图（纯 div，不引图表库）

## 4. 与考试救急的兼容

`/cram` 目前已有 `type: knowledge_point | word` 两种；本版不新增类型，保持不变。

## 5. 空态与错误

- 还没生成题目：引导「先点 AI 出题，或自己粘贴题目」
- 批改失败/超时：Toast 展示后端 detail，保留作答内容不清空
- 字数过短（<20 字符）：提交前本地拦截并提示

## 6. 验收

```bat
cd D:\Projects\study-agent\frontend
npx tsc --noEmit
npm run build
```
全绿、`dist/index.html` 更新。追记 `docs/DEVNOTES_FRONTEND.md`。汇报：改造点、新增组件、构建结果、遗留问题。
