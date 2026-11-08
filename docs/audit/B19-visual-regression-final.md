# B19 视觉回归验收

日期：2026-11-08。目标：`http://127.0.0.1:8000`，后端静态托管本轮 `frontend/dist` 生产构建。使用 Edge headless。未执行 git commit，未修改 backend/。

## 检查器

每个路由均执行：

```powershell
node "C:/Users/aa159/.agents/skills/design-taste-frontend/scripts/inspect.mjs" http://127.0.0.1:8000/ROUTE --app --out .taste-skill/inspect-final/ROUTE
```

默认宽度 1440 / 768 / 390；分别输出，避免 report.json 和截图相互覆盖。所有进程退出码为 0，未传入规则豁免。

| 路由 | 1440 FAIL/WARN | 768 FAIL/WARN | 390 FAIL/WARN |
| --- | --- | --- | --- |
| /library | 0 / 2 | 0 / 0 | 0 / 0 |
| /courses | 0 / 1 | 0 / 0 | 0 / 0 |
| /knowledge | 0 / 0 | 0 / 0 | 0 / 0 |

原始 JSON、终端日志和检查器截图：`.taste-skill/inspect-final/{library,courses,knowledge}/` 与同级 `*.log`。

## 截图

`docs/audit/screens-b19/` 共 26 张 PNG：12 页 × 1440/390 = 24 张，另含论文对比选择弹窗 2 张。主页面使用 fullPage，弹窗使用视口截图。

12 页：/library、/courses、/papers、/papers/compare、/subjects、/knowledge、/english?tab=words、/english?tab=writing、/cram、/chat、/quiz、/settings。

包含课程入口、论文对比入口及实际打开的选择弹窗。未触发生成课程、论文对比、测验提交或删除数据。截图清单、尺寸和 SHA-256 见 `screens-b19-manifest.json`。本轮为人工截图复核及 DOM 测量，没有执行像素差异阈值测试。

## 修复

1. `frontend/src/pages/QuizPage.tsx`：历史自测的标题容器允许收缩；“查看”按钮禁止收缩及换行。修复 390px 下长标题挤压按钮，导致“查看”两字纵向换行的问题。最终两种宽度下按钮均为 64px，`flex-shrink: 0`、`white-space: nowrap`，已重新截图。
2. `frontend/src/pages/LibraryPage.tsx`：资料卡片同排等高，底部操作栏用 `mt-auto` 对齐。修复 768px 同排卡片高度相差 40px 的 `ragged-row`。复跑该 WARN 消失；等高后部分桌面卡片保留 48px 底部操作栏前留白，见下方保留项。

## 视觉与状态复核

- 已查看最终检查器全部 18 张图，以及 26 张页面/弹窗截图的审阅拼图。中性色背景、文字、按钮和学科色点跨页面一致；间距、边距及移动端换行没有发现新的阻断问题。
- 12 页在两种宽度下 `documentElement.scrollWidth === innerWidth`。资料库学科筛选在自身容器内横向滚动；设置页代码块在自身容器内滚动；KaTeX 隐藏的 MathML 节点不计作可见溢出。这些节点被初始几何扫描记录，未造成页面横向滚动。
- 对正文中直接含文字的可见元素按实际计算颜色进行 WCAG 对比度抽查，普通文字阈值 4.5:1，大字 3:1，未发现不足。该抽查排除禁用控件、透明动画过程、代码和 KaTeX，不等同于完整无障碍审计。最终关闭扩展的复核浏览器未记录页面 JavaScript 异常。
- 知识点无匹配搜索在 1440/390 显示空态及资料库链接；课程列表为空使用浏览器内临时 fetch 响应验证，两种宽度均显示“还没有课程”和“生成第一门课程”。没有改动服务端数据。补充空态截图与 `verification.json` 存于 `.taste-skill/inspect-final/`。
- 论文分析未选择论文、论文对比未选择论文、写作尚未生成题目等现有空态已从截图复核。论文对比结果生成、长结果表格、网络失败等状态不在本次入口截图验收覆盖范围内。
- 验收期间真实资料数由 8 变为 9，因此首轮与最终检查器发现项有差别；最终结果以本文件表格与最终 report.json 为准。

## 验证

- 在 frontend/ 执行 `npx.cmd tsc --noEmit`：退出码 0。
- 在 frontend/ 执行 `npm.cmd run build`：退出码 0（含第二次 TypeScript 检查）。PowerShell 执行策略阻止 npm.ps1/npx.ps1，因此使用同一安装提供的 .cmd 入口。
- 最终构建：1935 modules；主 JS 900.48 kB，gzip 277.30 kB。所有最终截图与检查器复跑均在此构建后执行。

## 遗留与保留项

1. `/library` `below-fold` @1440：11 个块中 5 个起点位于首屏。资料卡片列表自然延续到下方；保留完整列表，不为消除提示而压缩可读性。
2. `/library` `panel-void` @1440：3 张卡片内操作栏前有 48px 空白。为同排等高、底部真实操作对齐而保留，移动端单列按内容高度显示；属于检查器 WARN，未豁免隐藏。
3. `/courses` `hero-void` @1440：首屏 55% 留白，当前只有 1 张真实课程卡片；保留真实数量及稳定卡片宽度，不填充虚构课程。
4. Vite 提示主 bundle 超过 500 kB。构建成功；代码拆分属于后续性能优化范围，本轮未扩展处理。

## 最终截图评审

ROUND 3

Seen in one second: 资料库的今日任务与学习统计；课程列表；按掌握度排序的知识点。

Idea (one sentence): 用资料、课程和知识掌握度呈现学习路径，复用统一中性色界面与学科标记。

Live thing: 搜索知识点并查看无匹配状态；打开论文对比选择弹窗。

Layout words by section: library=任务/统计/筛选/卡片列表；courses=标题操作/卡片列表；knowledge=筛选/卡片网格。

Scores: design 7.0 · usability 8.0 · creativity 6.0 · content 8.0 → overall 7.2

Caps applied: 现有应用的常规列表与卡片结构，创造性评分限于 6；使用应用屏幕规则，不使用营销页图片数量或动画数量要求。

Top three problems (most visible first), each with the screenshot it shows in and the fix:

1. `courses/desktop-fold.jpg`：单张课程后的空场；保留真实数据数量，未来有更多课程时自然填充。
2. `library/desktop-page-01.jpg`：列表较长且部分等高卡片存在底部留白；底部操作已对齐，保留完整资料可见性。
3. `screens-b19/knowledge-390.png`：长列表需要较多滚动；本轮未做信息架构或列表密度重设计。

收尾进程清理结果见 `.taste-skill/inspect-final/cleanup.log`。
