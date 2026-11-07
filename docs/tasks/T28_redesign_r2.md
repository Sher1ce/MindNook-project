# T28 —— 前端重新设计 R2：全部页面改版（Codex 执行）

前置：**必须在 R1 完成后执行**（依赖 R1 的 token、PageHeader、StatTile、新 Sidebar/Layout）。只改 `frontend/src/`，**禁止 git commit**。
设计方向「Editorial greeting」+ app-screens 规则：无顶栏、无静止阴影、白底 + #f9fafb 画布、深青主色、22px 面板圆角、pill 控件、无渐变/玻璃/彩色左边条/kicker、数字 tabular、标题 ≤2 行。

## 通用机械替换（全页面）

1. `indigo-*` / `violet-*` → 新 token（`accent` / `text` / `muted` / `surface`）；**结束后 `grep -r "indigo\|violet" frontend/src` 必须为 0**。
2. 所有卡片容器：`rounded-xl border bg-white shadow-sm` → `rounded-panel border border-line bg-white`（**去掉 shadow**）；
   保留 shadow 的仅限 Modal/Toast/下拉浮层（`shadow-float`）。
3. 所有页面标题区 → 统一 `PageHeader`（title 24/400、description 12 muted、actions 右侧）；
   **删除所有 h1 上方的 kicker/eyebrow/小标签**。
4. 所有 `text-slate-*` → `text-text` / `text-muted`；`bg-slate-50/100` → `bg-canvas/surface`；`border-slate-200` → `border-line`。
5. 数字（分数/条数/百分比/时长/优先级）保留或补 `num` 类；表格数字右对齐。
6. 删除 `hover:shadow-*`、`hover:-translate-y-*`（改用边框色变化）；保留按钮 `active:scale-[0.98]`。
7. 空态统一用 `EmptyState`；错误提示用 `Toast`，不要新造红色块。

## 分页面

### 资料库
- 顶部：`PageHeader` + 4 个 `StatTile`（已在 R1 试改，扩展为：资料数/知识点/今日待复习/生词数）。
- 学科胶囊条：中性 pill（选中 `bg-[#efefed]`，未选中白底 border-control）。
- 上传拖拽区：`bg-canvas border border-dashed border-control rounded-panel`，hover 只改边框色（不缩放）。
- 资料卡片：`Card`（border、无阴影、panel 圆角）；标题 14/500；元信息 12 muted；操作按钮 ghost。
- 知识包 Modal：卡片行列表（无阴影），安装/预览按钮 secondary。

### 学科页
- 学科卡片：panel；左上自绘圆点（`subject.color`，作为数据色，仅小圆点）；名称 16/500 ink；描述 12 muted 两行；底部资料/片段/归档数 tabular；「进入」为文字链接 accent。
- 新建/编辑弹窗沿用 Modal 新样式。

### 知识点页
- 卡片：panel；名称 14/500；summary 12 muted；重要度用 5 个小方块（accent 填充，数据表达，不用星星 emoji）；掌握度条用 token（<40 negative / <70 warning / ≥70 positive，浅底细条 4px）。
- 章节/学科筛选：原生 select 统一控件样式。

### 英语学习（单词 + 写作）
- Tab 栏：中性下划线式（激活 accent 下划线 2px + ink 文字；未激活 muted），无胶囊背景。
- 单词卡/练习卡：panel；闪卡正面单词 28/500；「认识/模糊/忘了」三按钮等宽 secondary/ghost。
- 写作报告：大分数 32/400 tabular + 档位文字；三个维度条形（浅底 + accent 填充）；逐句修改用两栏行（原文 muted / 建议 ink）；参考范文用 `markdown` 区块（serif 不强制）。
- 历史与对比：表格/列表行分隔线 `border-line`，数字右对齐。

### 对话
- 会话列表：左侧 240px，行 hover `bg-surface`，激活 `bg-[#efefed]`（无彩色）。
- 消息：用户消息 `bg-canvas rounded-panel px-4 py-3`；助手消息白底无框；引用区 `border-t border-line` 分隔；网页来源 `[W1]` 用 accent 文字 + muted 域名。
- 输入区：textarea 白底 border-control，发送按钮 pill accent。

### 自测
- 生成表单：panel；选项（单选/多选）用原生控件 + 中性标签；生成按钮 primary。
- 答题：选项行 `border border-line rounded-row px-4 py-3`，选中 `border-accent bg-[#f2f7f6]`；提交后对错用 positive/negative 文字 + 浅底标记，不用整块红绿卡片。

### 识图
- 上传区同资料库；识别结果：文本块普通排版；代码块保留深色 `pre`（真实代码，允许 monospace）+ 复制按钮；「已 AI 校准」用 Badge。

### 错题本 / 考试救急
- 列表行：`border-b border-line` 分隔（不套卡片）；题号/优先级 tabular；掌握度条同知识点页；按钮 ghost。
- 考试救急统计条：3 个 StatTile。

### 卡片 / 设置
- 卡片网格：panel；翻转卡保留 3D 效果但去掉阴影。
- 设置：键值行 `border-b border-line`，值用 muted；版本号在页头 description。

## 动画
- 页面进入：页头 + 首屏内容 180ms fade-up；列表首 6 项 60ms 阶梯。
- 交互：所有可点击行/卡 hover 只改 `bg-surface` 或 `border-control`；按钮 `active:scale-[0.98]`。
- `prefers-reduced-motion` 已由全局处理，组件不得自行覆盖。

## 验收

```bat
cd D:\Projects\study-agent\frontend
npx tsc --noEmit
npm run build
```
以及：
```bat
findstr /S /I /C:"indigo" /C:"violet" frontend\src\*.tsx
```
必须无结果。汇报：逐页改动、残留检查、构建结果、遗留问题。
