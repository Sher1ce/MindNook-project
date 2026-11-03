# T11 —— 前端单词本（Beta 1.3，Codex 执行）

前置：读 `docs/API.md` 第 10 节。**只改 `frontend/src/`**，不改后端，**禁止 git commit**。

## 1. API 层

`api/types.ts` 新增：`WordEntry`、`UserWord`、`WordbookStats`、`TodayWord`、`WordLookupResult`、`WordReviewResult`。
`api/client.ts` 新增：`searchWords(q, limit?)`、`getWord(word)`、`lookupWord(word)`、`listWordbook(params?)`、`addWordbook(word)`、`removeWordbook(word)`、`reviewWord(word, result)`、`wordbookStats()`、`wordbookToday(newLimit?, reviewLimit?)`。

## 2. 侧边栏

「知识点」之后插入「单词本」（`BookMarked` 或 `Languages` 图标，路由 `/words`）。

## 3. 新页面 `pages/WordsPage.tsx`

顶部标题「单词本」+ 副标题「CET-4 / CET-6 核心词，本地词库离线可查」。

**① 搜索区**
- 搜索框（placeholder「输入英文单词或中文释义，回车搜索」），输入 300ms 防抖自动搜；
- 结果列表：单词（粗体）+ 音标 + 词性 + 中文释义（多行截断）+ 级别徽章（CET4 蓝 / CET6 紫）+ 右侧「＋ 加入生词本」按钮（已在生词本则显示「已在」且禁用）；
- 点击结果行 → 展开词条详情卡：完整释义、英英释义、「联网查更多」按钮 → `lookupWord`，展示联网结果（标题/摘要/域名链接，`target=_blank`）；联网不可用（503）时显示引导文案而非报错。

**② 今日任务（默认 Tab）**
- 调 `wordbookToday(10, 20)` 拿 `mode=new|review` 混合队列；
- 两种模式切换（Tab）：**闪卡** / **选择题**
  - 闪卡：卡片正面单词 + 音标（释义默认隐藏），点「翻面」显示释义；下方三个按钮「认识 / 模糊 / 忘了」→ `reviewWord` 后自动下一张；顶部显示进度 `3 / 20`；
  - 选择题：每题给单词，四个中文释义选项（1 个正确 + 3 个干扰，干扰从当前队列其他词取；不足时从搜索接口取随机词兜底）；选完立即判定并显示正确解释，正确自动按 `known` 提交、错误按 `forgot` 提交，1.2 秒后下一题；
- 队列清空显示完成卡：「今日完成！新词 X · 复习 Y」，按钮「再来一轮」重新拉取。

**③ 生词本 Tab**
- 统计条：总词数 / 今日到期 / 已掌握 / CET4·CET6 词库总量；
- 列表：单词、释义、掌握度进度条、状态徽章（new/learning/mastered）、到期时间；操作「删除」；
- 支持按状态筛选（全部/学习中/已掌握）；
- 空态引导去搜索。

**④ 每日提醒**
- 右上「开启每日提醒」按钮：`Notification.requestPermission()` 后 `localStorage.setItem("words_notify","1")`；
- 每天首次进入 `/words` 且 `localStorage` 今日未提醒过、且有到期词 → 发一条浏览器通知「今天有 N 个单词到期」；
- 与 `/cram` 的通知互不冲突（各自 key）。

## 4. 考试救急页兼容

`/cram` 页现在会收到两种 item（`type: "knowledge_point"` 与 `type: "word"`）：
- 单词卡片显示「单词」标签、单词名、释义摘要、优先级与原因，点击跳 `/words`；
- 知识点卡片保持原样，不要因为新字段报错。

## 5. 验收

```bat
cd D:\Projects\study-agent\frontend
npx tsc --noEmit
npm run build
```
全绿、`dist/index.html` 更新。追记 `docs/DEVNOTES_FRONTEND.md`。汇报：页面/组件、构建结果、遗留问题。
