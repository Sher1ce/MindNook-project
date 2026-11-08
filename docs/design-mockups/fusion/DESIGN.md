# A+B · 安静但有生命力
**AI-learner 融合原型 · 设计实现规范 v1.0**
画布 1440 × 900 ｜ 日期基准 2026-11-05 ｜ 单文件 HTML / 离线可开 / 系统字体

---

## 1. 设计定位

把 **A（Paper Studio）的纸感与阅读秩序**，与 **B（Duolingo）的进度感与正向反馈** 融合：外壳安静、有纸张层次，内容有低饱和的学科颜色、进度环、连续天数、徽章和会轻轻动起来的小插画。

### 1.1 三条融合比例

| 层面 | 来自 | 规则 |
|---|---|---|
| 空间、字体、纸张、边框 | A | 暖纸底、宋体标题、墨色正文、发丝线、充足留白 |
| 情绪、颜色、奖励 | B | 低饱和多色、进度环、连续天数、成就徽章、SVG 小插画 |
| 动效 | B 的逻辑 + A 的分寸 | 只做入场、进度、徽章、悬停；不循环、不弹跳过度、不表演 |

### 1.2 禁止项

- 不用 B 的 2px 以上黑边、粗卡通描边、厚重投影、贴纸式大圆角。
- 不用 emoji 充当图标；所有图形使用内联 SVG。
- 不出现彩虹式随机配色；颜色只从“6 学科 + 3 状态 + 纸/墨/强调”取用。
- 不用玻璃拟态、渐变霓虹、满屏高饱和色块。
- 不用纯灰无温度的方向；纸底、暖墨、少量朱砂必须保留。

### 1.3 一句话气质

**像一张被认真用过的书桌：纸是静的，进度、颜色和徽章让它有呼吸。**

---

## 2. 画布与总栅格

| 项目 | 值 |
|---|---|
| 桌面画布 | 1440 × 900，固定，`overflow:hidden` |
| 侧栏 | 240px |
| 主区宽度 | 1200px |
| 主区内边距 | 28px 44px 20px（上 / 左右 / 下） |
| 可排版内容宽 | 1112px |
| 双栏主布局 | `1fr / 334px`，间距 22px（左栏 756px） |
| 资料三栏 | 1112px，间距 18px，单卡约 358.7px |
| 侧栏内边距 | 30px 22px 20px |
| 细线 | 1px `--line`，必要时 dashed |
| 纸张层级 | 背景纸 > 主纸卡 > 便签 / 胶带 > 前景字 |

基础纵向坐标（用于对稿）：

- 顶栏：y=28，高 24。
- 页标题：y≈50—160。
- 主内容：从 y=192/194 开始。
- 主内容底部尽量落在 y=880 内，画布下沿留 20px。

---

## 3. 色彩 Token

### 3.1 纸、墨、线

| Token | Hex | 用途 |
|---|---|---|
| `--paper` | `#F6F1E6` | 页面暖纸底 |
| `--paper-deep` | `#EEE5D4` | 进度槽、分隔底 |
| `--paper-soft` | `#F1E9DA` | 侧栏纸面、浅底 |
| `--sheet` | `#FCF9F1` | 卡片纸面 |
| `--sheet-raised` | `#FFFDF8` | 卡片顶部高光 / 浮层 |
| `--sheet-sunk` | `#F8F2E6` | 公式、内嵌区域 |
| `--ink` | `#2D2922` | 主标题、正文强调 |
| `--ink-2` | `#5D5548` | 正文、次级信息 |
| `--ink-3` | `#6E6454` | 说明、meta、时间 |
| `--ink-4` | `#9A8F7D` | 仅装饰性编号、不可承载关键信息 |
| `--line` | `#E3D9C7` | 发丝线、卡片边 |
| `--line-strong` | `#CBBBA3` | 输入框、次级按钮边 |

纸面质感来自 `linear-gradient` + 极淡双色 radial + 1px 点状纹理；不要使用噪点图片或外部纹理。

### 3.2 强调色与操作色

| Token | Hex | 用途 |
|---|---|---|
| `--accent` | `#A9563E` | 朱砂强调：选中线、重点、点号、奖章 |
| `--accent-strong` | `#863F2C` | 小字号强调文字、hover |
| `--accent-soft` | `#F2E1D8` | 强调底、提醒底 |
| `--moss` | `#335B4A` | 松墨主操作 / 连续学习 / 已完成 |
| `--moss-strong` | `#274539` | 主按钮 hover |
| `--moss-soft` | `#E5ECE5` | 完成态底 |
| `--gold` | `#806022` | 星光、徽章、提示 |
| `--gold-soft` | `#F2E8CE` | 徽章底、便签底 |

> 朱砂负责**情绪**，松墨负责**行动**。主按钮永远用松墨，不用朱砂；朱砂只做记号、选中与奖励。
> 小字号文字优先 `--accent-strong`；`--accent` 在纸底上约 4.56:1，可用于 ≥14px 或非关键标识。

### 3.3 六个学科色

每个学科有一枚彩色墨色 `base` 与一块纸感底色 `soft`；标签、图标块、进度条使用 base，软底使用 soft。

| 学科 | Token | Base | Soft | 搭配文字色 |
|---|---|---|---|---|
| 高等数学 | `--math` / `--math-soft` | `#506C55` | `#E8EEE4` | base on soft ≈ 4.92:1 |
| CET4 / 英语 | `--english` / `--english-soft` | `#4F627F` | `#E8ECF3` | base on soft ≈ 5.23:1 |
| 大学物理 | `--physics` / `--physics-soft` | `#6B5A7C` | `#EEE9F1` | base on soft ≈ 5.20:1 |
| 思政 / 人文 | `--politics` / `--politics-soft` | `#8F5645` | `#F3E5DF` | base on soft ≈ 4.77:1 |
| 计算机 | `--cs` / `--cs-soft` | `#806022` | `#F2EBD8` | base on soft ≈ 4.88:1 |
| 生物 / 通识 | `--bio` / `--bio-soft` | `#4E6B70` | `#E2EEEA` | base on soft ≈ 4.82:1 |

本稿实际出现：高数、CET4（英语）、错题（人文/朱砂）。剩余三种作为扩展色板，不允许用近似色临时替代。

### 3.4 三个状态色

| 状态 | Token | Hex | Soft |
|---|---|---|---|
| 成功 / 已掌握 | `--success` | `#3E7457` | `#E8F0E7` |
| 进行中 / 待复习 | `--warning` | `#8A6423` | `#F5ECD8` |
| 遗忘 / 错误 | `--danger` | `#AC4B39` | `#F5E4DD` |

状态色只用于状态本身，不用于大面积背景；同色柔和底为 `soft`，文字用对应深色。

### 3.5 可直接复制的根 Token

```css
:root{
  --paper:#F6F1E6; --paper-deep:#EEE5D4; --paper-soft:#F1E9DA;
  --sheet:#FCF9F1; --sheet-raised:#FFFDF8; --sheet-sunk:#F8F2E6;
  --ink:#2D2922; --ink-2:#5D5548; --ink-3:#6E6454; --ink-4:#9A8F7D;
  --line:#E3D9C7; --line-strong:#CBBBA3;

  --accent:#A9563E; --accent-strong:#863F2C; --accent-soft:#F2E1D8;
  --moss:#335B4A; --moss-strong:#274539; --moss-soft:#E5ECE5;
  --gold:#806022; --gold-soft:#F2E8CE;

  --math:#506C55; --math-soft:#E8EEE4;
  --english:#4F627F; --english-soft:#E8ECF3;
  --physics:#6B5A7C; --physics-soft:#EEE9F1;
  --politics:#8F5645; --politics-soft:#F3E5DF;
  --cs:#806022; --cs-soft:#F2EBD8;
  --bio:#4E6B70; --bio-soft:#E2EEEA;

  --success:#3E7457; --success-soft:#E8F0E7;
  --warning:#8A6423; --warning-soft:#F5ECD8;
  --danger:#AC4B39; --danger-soft:#F5E4DD;
}
```

### 3.6 对比度底线

- `--ink` on `--paper`：12.84:1；`--ink-2`：6.52:1；`--ink-3`：5.16:1。
- 主按钮松墨底 + `#FCF7EA` 文字：≥6.8:1。
- 学科 base 色落在对应 soft 底上均 ≥4.77:1。
- 9px 以下只许承载英文 eyebrow、编号、装饰；中文行动信息不得小于 10px，移动端不得小于 11px。

---

## 4. 字体与字号阶梯

### 4.1 三套系统字体栈

```css
--serif: "Noto Serif SC", "Songti SC", "STSong", "SimSun", Georgia, serif;
--sans:  "PingFang SC", "Microsoft YaHei", "Segoe UI", Arial, sans-serif;
--latin: "Iowan Old Style", "Palatino Linotype", Palatino, Georgia, "Times New Roman", serif;
```

- 中文标题与阅读正文：`--serif`。Windows 首选 Noto Serif SC，其次宋体；无网络字体。
- 控件、导航、说明、meta：`--sans`。不要把所有正文都排成宋体，控制台信息需要更利落。
- 英文大词、公式、数字：`--latin`（本机 Georgia/Palatino 质感）。
- 字重只用 400 / 500 / 600 / 700。标题 600；正文 400；控件 500；品牌 700。

### 4.2 字号阶梯

| 级别 | 字号 / 行高 | 字重 | 字距 | 用途 |
|---|---|---|---|---|
| Display | 40 / 1.24 | 600 | `.015em` | 三屏主标题（宋体） |
| H2 | 32 / 1.35 | 600 | `.025em` | 知识卡标题、重点纸卡 |
| Hero H2 | 28 / 1.40 | 600 | `.025em` | 首页 hero「把昨天，读成今天」 |
| Section | 21 / 1.30 | 600 | `.02em` | 书桌上的资料、卡片模块标题 |
| Card Title | 19 / 1.35 | 600 | `.015em` | 资料卡、词卡主标题 |
| Body L | 14 / 1.90 | 400 | `.015em` | 知识定义、引用、阅读型正文 |
| Body | 14 / 1.60 | 400 | `0` | 普通说明 |
| Body S | 12.5 / 1.65 | 400 | `.015em` | 页副标题、说明 |
| Label | 10.5 / 1.5 | 500 | `.02em` | 按钮、tab、字段名 |
| Caption | 9.5 - 10 / 1.4 | 400 | `.03em` | meta、页脚、进度注释 |
| Micro | 8.5 - 9 / 1.4 | 500 | `.16 - .18em` | 英文 eyebrow、编号、状态小标签 |
| Word | 68 / 1.08 | 400 | `-.04em` | 英文闪卡主词（Georgia） |
| Numeral | 22 - 24 / 1 | 600 | `-.03em` | 进度环数字、连续天数 |

规则：

- 中文标题行高不要小于 1.24；阅读正文行高用 1.9，让字形在纸面上有呼吸。
- 英文 eyebrow 用全大写 + `.16em` 字距；中文不用全大写概念，也不拉宽字距。
- 数字统一 `font-variant-numeric: tabular-nums`，避免进度数字跳动。
- 同一屏最多出现 6 个字号层级；本稿实际控制在 Display / Section / Card / Body / Label / Micro 六档。
- 移动端 Display 28—30，正文 15，Caption 不低于 11；不要直接沿用 9px 的桌面 micro。

---

## 5. 间距、圆角、边框、阴影

### 5.1 间距

以 4px 为基线，允许 1px 光学修正。工程可直接使用的刻度：

`2, 4, 8, 10, 12, 14, 16, 18, 20, 22, 24, 28, 32, 40, 44`

| 场景 | 值 |
|---|---|
| 页面左右留白 | 44 |
| 页面上 / 下 | 28 / 20 |
| 卡片常规内边距 | 15—24 |
| 大纸卡（知识 / 闪卡） | 24—34 |
| 双栏 gap | 22 |
| 资料三栏 gap | 18 |
| 右侧 rail 卡间距 | 12 |
| 顶栏到标题 | 18—20 |
| 标题到正文 | 8—10 |
| 小节标题到卡片 | 12—14 |
| 按钮组间距 | 9 |

### 5.2 圆角

| Token | 值 | 用途 |
|---|---|---|
| `--r-xs` | 2px | 标签、公式、小 chip、内嵌条 |
| `--r-sm` | 4px | 按钮、输入框、小卡 |
| `--r-md` | 6px | 主要纸卡 |
| `--r-lg` | 10px | 仅特殊浮层，本稿基本不用 |
| `--r-pill` | 999px | 进度槽、状态 chip、圆点 |

不要把所有卡片做成 16—24px 大圆角；A 的纸感靠直角边缘与 1px 线，不靠圆角。

### 5.3 边框

- 主边：`1px solid var(--line)`。
- 次级边：`1px solid var(--line-strong)`。
- 虚线分隔：`1px dashed rgba(179,160,132,.30)`。
- 强调线：`2px` 仅用于 blockquote、tip、记忆钩子的左侧；不用于整卡描边。
- 不使用 2px 以上黑色/深色全包围边框。

### 5.4 阴影与层级

```css
--shadow-1: inset 0 1px 0 rgba(255,255,255,.72), 0 1px 2px rgba(62,48,30,.05);
--shadow-2: inset 0 1px 0 rgba(255,255,255,.72), 0 1px 2px rgba(62,48,30,.04), 0 18px 36px -30px rgba(62,48,30,.38);
--shadow-3: inset 0 1px 0 rgba(255,255,255,.8), 0 2px 4px rgba(62,48,30,.05), 0 28px 48px -34px rgba(62,48,30,.40);
```

- 普通纸卡 `shadow-2`；可点击资料卡 hover 到 `shadow-3`；小标签/便签用 `shadow-1`。
- 阴影必须是暖灰、低不透明度，且大而虚；不要 0 4px 12px 这种“卡片模板”阴影。
- 胶带：高 11—17px，`rgba` 纸色，左右 1px 虚线边，旋转 ±1.2°—3°；每屏不超过 3 处。
- 纸张层级：底纸（径向渐变） → 主卡片（sheet 渐变） → 胶带/便签 → 文字/图标。z-index：胶带 3，正文内容 2，装饰 0，toast 60。

---

## 6. 组件样式

### 6.1 侧栏 Sidebar

| 项 | 规格 |
|---|---|
| 宽 | 240px，固定 |
| 内边距 | 30 / 22 / 20 |
| 背景 | 暖纸渐变 + 极淡径向光；右边 1px 发丝线 |
| 细节 | 左侧 5px 淡朱砂“书脊”光；右内 7px 再一条淡线 |
| 品牌 | 38 × 42 的纸徽章，旋转 -2.5°，1px 线 + 内高光；字标 22px 宋体 700 |
| 工作区 | 11.5px，底部 1px 线，右侧下箭头 |
| 导航 | 44px 高，5px 间距；未选中透明，选中白纸渐变 + 1px 边 + 左侧 3px 朱砂标记 |
| 导航计数 | 17px 高胶囊，金底金边，Latin 9px |
| 分册 | 33px 行高，7 × 7 学科色块 + 右侧数量 |
| 引文 | 宋体 17px，松墨；下方 10.5px 说明，1px 分隔 |
| 连续卡 | 35px 奖章 + 12.5px 宋体标题 + 9 颗日签圆点 |
| 用户 | 30px 圆形头像 + 11px 姓名 + 9px 年级 + 设置按钮 |

### 6.2 顶栏 Topline

- 高 24px；左侧日期/面包屑 10.5px；右对齐 chip。
- 日期分隔用 1px × 10px 的线，不用竖线字符。
- 面包屑 `a / a / strong`：当前项 500 字重、`--ink-2`；分隔为淡线。
- chip：27px 高，`0 9px`，1px line，pill；图标 13px，数字 11.5px Latin 600。连续 chip 的火焰用朱砂；星光用金色。

### 6.3 标题区 Page Head

- 结构：eyebrow（10px，全大写 / 中文也可，前缀 14px 朱砂短线）→ h1（40 / 1.24 / 600 宋体）→ 副标题（12.5 / 1.65）。
- 右侧可放：ghost 按钮、返回链接、或小进度环。
- 标题中的句号可以单独用 `--accent`（本稿的 `。`），仅做一次。
- 副标题不换行过多；可在 32 个汉字内。

### 6.4 按钮体系

| 类型 | 高 | 水平 padding | 圆角 | 字号 | 视觉 |
|---|---|---|---|---|---|
| Primary | 38 | 15 | 4 | 11.5 | 松墨渐变、纸白字、底部 2px 硬影子 |
| Ghost | 38 | 15 | 4 | 11.5 | 纸面透明、line-strong 边 |
| Text | 自然 | 0 | 0 | 10 | 墨 2、下划只在 hover |
| Flip bar | 40 | 16 | 3 | 11.5 | 全宽纸面、line-strong 边 |
| Quiz option | 34 | 9 | 3 | 10.5 | 纸面 + 1px 边，hover 左移 1px |
| Rating | 56 | 10 | 4 | 10.5 / 9 | 四档低饱和状态底 |
| Icon | 28 | — | 50% | — | 仅图标，设置等辅助 |

- hover：`translateY(-1px)` + 暖阴影；不要放大超过 1.02。
- 按下：回到 0，不缩小超过 0.99。
- 键盘 focus：2px `--accent` outline，offset 3px。
- 移动端所有可点区域至少 44 × 44；桌面 38 高按钮在移动端统一升为 44—48。

### 6.5 纸卡 Paper Card

```css
background: linear-gradient(180deg, var(--sheet-raised), var(--sheet));
border: 1px solid var(--line);
border-radius: 6px;
box-shadow: var(--shadow-2);
```

- 知识/闪卡属于“大纸卡”，内边距 24—34；资料卡 15—16；rail 小卡 15—18。
- 可点击卡 hover：`translateY(-3px)` / 200ms，阴影到 `shadow-3`。
- 胶带不会盖住关键文字；最多 1 条/卡。
- 纸张纹理不叠加噪点图片；近看有细线、远看是色温。

### 6.6 标签与徽章

- **Subject tag**：20px 高，`0 7px`，2px 圆角，subject-soft 底 + subject 字；前置 4px 圆点。9px / .06em。
- **Meta 文本**：9—10px，`--ink-3`，不写进学科色。
- **连续 chip**：见顶栏。
- **Medal**：35px（侧栏）/ 30px（右卡）；金色径向渐变 + 1px 金边 + 3px 内亮环；中央星形，底部丝带。进入时 680ms 弹性缩放。
- **Week beads**：19px 圆，完成用 subject/moss-soft + check SVG；当天用朱砂 1px 外框；不要用 emoji 或汉字填充太多。
- **周条**：7 格，30px 高，gap 4；完成 = moss-soft 底 + moss 字；未来 = 透明纸底 + ink-3；当天可加朱砂边。必须同时有数字/文字，不能只靠颜色。

### 6.7 进度环 Progress Ring

| 位置 | 直径 | 线宽 | 颜色 | 数值 |
|---|---|---|---|---|
| 首页周目标 | 92 | 6 | moss | 4 / 5 |
| 首页标题右侧 / 知识头 | 56 | 4 | math | 3 / 12 |
| 词汇今日目标 | 62 | 5 | english | 7 / 20 |

- track：`rgba(112,92,62,.14)`；进度线：学科色或 moss，圆头。
- SVG 轨道与进度共用圆心；容器略大于圆，label 绝对居中。
- 数字用 Latin 600，字距 -0.04em；分子与分母基线差 2px。
- 动画：`stroke-dashoffset: var(--circ) → var(--offset)`，1.15s，delay 260ms，ease-out；同屏不叠加多个环动画。
- 语义：`role="img"` + `aria-label="本周目标完成 4 / 5 天"`；若做成可交互，改成 `role="progressbar"` + `aria-valuenow/min/max`。

### 6.8 首页专属组件

**Daily Hero（756 × 310）**

- 内边距 22 / 24；三列：268 / 154 / 1fr，gap 16。
- 左：英文星标 kicker、28px 宋体两行标题、11.5px 说明、Primary CTA、9.5px 旁注。
- 中：154 × 214 火箭插画；细线、低饱和填充；不画表情、不描粗边。
- 右：`border-left:1px solid var(--line)`，今日清单；每行 57px 高，check 22px，任务文字 10.5px，XP 9px 金色。

**Rhythm Card（334 × 310）**

- 上：Weekly rhythm / 「慢慢来，但一直来。」/ WEEK 45 标签。
- 中：92px 环 + 22px 数字 + 9.5px 说明。
- 下：7 日条 + 1px 分隔 + 30px 徽章 + 连续天数；内部有胶带一条。

**Material Card（约 359 × 238）**

- 内边距 15 / 16 / 13；顶部 47px 图标纸块（subject-soft 底、1px 线）+ 右上 subject tag。
- 19px 宋体标题；10.5px 副标题；9.5px dashed 分隔 note；底部 meta + 3px 进度条 + 页脚。
- hover 上移 3px；不用 hover 才显示关键信息。

### 6.9 知识卡专属组件

- **Notebook（756 × 630）**：padding 24 / 34 / 18；左侧 1px 朱砂淡线；顶部 9px 英文 meta；32px 宋体问题；14 / 1.9 定义；94px 公式块；下方 1px 线。
- **公式块**：`--sheet-sunk` + 1px 学科线；Latin 23px；分式分子下 1px 线；lim 16px + 9.5px 条件；不横向滚动（桌面）。
- **例题区**：2 栏 `minmax(0,1fr) 326px`，gap 22；左文案 11.5px，数学文本 13.5px；右 306 × 188 SVG 曲线；关键点 (1,1) 朱砂。
- **一句话 + 提醒**：2 栏小卡，左 insight 学科浅底；右 tip 金色浅底；两个卡都有 8—10px label 和 10.5px 正文。
- **来源行**：8.5px `--ink-3`，左下、右下版次。
- **Learning path（334 × 264）**：4 行状态，每行 39px；完成 = moss 圆 + check；当前 = math 底 + 3px 外环；未来 = 虚线圆。
- **Quick check（334 × 248）**：题目 11.5px；3 个 34px 选项；正确/错误只改变背景、边框、反馈文字。
- **Margin note（334 × 94）**：暖金便签，顶部胶带；宋体 11px 一句理解。

### 6.10 单词页专属组件

- **Flashcard（756 × 512）**：padding 24 / 34 / 17；左上蓝胶带；大词 68px Georgia；音标 15px；释义 20px 宋体；例句块 2px 蓝左线；右下 5% `Aa` 水印。
- **用法带**：3 栏（近义 / 反义 / 语体），上方和下方 1px 线；label 8px、内容 10.5px。
- **记忆钩子**：底部左侧 2px 蓝线，kicker 8px、内容 12px 宋体；右侧 112px 书本/星小插画。
- **操作区**：flipbar 40px 全宽 + 4 档 rating，gap 9，单块 56px；间隔 1 分钟 / 10 分钟 / 1 天 / 4 天；颜色分别 danger-soft / warning-soft / success-soft / english-soft。底部 keyhint 9px，kbd 8.5px。
- **Right Rail（334 × 647）**：
  - Goal 148px：蓝灰纸底、62px 进度环、剩余词数、+20 星光；
  - Memory 259px：2 条搭配 + 词族 + 一句记忆引文；
  - Practice 144px：一句填空题 + 下一位词；
  - Unit 60px：Unit 01 / 126 / 600 / 21% / 周节奏。

### 6.11 Toast

- 底部居中，距底 24px；`rgba(45,41,34,.94)` 底；10.5px 文字；3px 圆角；出现 220ms，3s 后自动消失。
- 文案用中文说明动作已记录，不要使用感叹号或 emoji。

---

## 7. 动效清单

本稿只做单向、短时、可降级的动效。**所有循环动画为 0**，避免在阅读型界面里制造躁动。

| 触发 | 元素 | 动画 | 时长 / 延迟 | 缓动 | 备注 |
|---|---|---|---|---|---|
| 首屏加载 | 页标题 | opacity 0→1 + translateY(10→0) | 580ms / 40ms | `cubic-bezier(.22,.61,.36,1)` | 只一次 |
| 首屏加载 | 首页 hero | 同上 | 580ms / 130ms | 同上 | 与右侧卡错开 |
| 首屏加载 | 周节奏卡 | 同上 | 580ms / 210ms | 同上 | 环内嵌填充 |
| 首屏加载 | 资料卡 1/2/3 | 同上 | 580ms / 300/380/460ms | 同上 | 交错 80ms |
| 首屏加载 | 知识 notebook / rail | 同上 | 580ms / 160—380ms | 同上 | rail 内部再交错 |
| 首屏加载 | 单词卡 / rail 卡 | 同上 | 580ms / 170—390ms | 同上 | 不遮挡正文 |
| 数据出现 | 进度环 | `stroke-dashoffset` 从整圈到目标 | 1150ms / 260ms | `cubic-bezier(.22,.61,.36,1)` | 只填充一次 |
| 数据出现 | 进度条 | `transform: scaleX(0→1)`，origin left | 950ms / 450—600ms | 同上 | 动画结束后的宽度由状态控制 |
| 首屏加载 | 成就徽章 | opacity 0→1 + scale .65→1.06→1 + rotate -8°→0 | 680ms / 520ms | `cubic-bezier(.34,1.56,.64,1)` | 只侧栏/周卡各一次 |
| 悬停 | 按钮 | translateY(-1px) + 阴影 | 160ms | ease-out | 无位移超过 2px |
| 悬停 | 资料卡 | translateY(-3px) + shadow-3 | 200ms | ease-out | 不改变布局尺寸 |
| 悬停 | quiz option | translateX(1px) + 边框加深 | 160ms | ease | |
| 展开/收起 | 释义 | 可见性切换 + 按钮文案 / `aria-expanded` | 160ms | linear | 不做高度塌陷动画 |
| 记录反馈 | toast | 入场 220ms | 220ms | ease | 3s 自动消失 |

性能规则：只动画 `transform`、`opacity`、`stroke-dashoffset`；不要动画 `height`、`width`、`top`、`box-shadow` 的每帧值。进度条视觉增长用 `scaleX`，实际宽度在状态上设置。

### prefers-reduced-motion 降级

```css
@media (prefers-reduced-motion: reduce){
  *,*::before,*::after{
    animation-duration:.001ms !important;
    animation-delay:0ms !important;
    animation-iteration-count:1 !important;
    transition-duration:.001ms !important;
    scroll-behavior:auto !important;
  }
  .ring .arc{stroke-dashoffset:var(--offset)}
}
```

- 所有内容在动画关闭后必须立即可见，不允许依赖动画结束才显示。
- 进度环直接落到目标 offset；徽章直接显示；卡片无位移。
- 动效减少后保留状态变化（颜色、下划线、aria），不丢失信息。

---

## 8. 三个页面的布局结构

### 8.1 资料库 `fusion-library.html`

```
240 sidebar │ 28 top padding
            │ topline (date · week · streak · XP)
            │ page head (40px title + ghost import)
            │ ┌ hero 756 × 310 ─────────┐ ┌ rhythm 334 × 310 ┐
            │ │ copy 268 │ art 154 │ tasks│ │ week ring / days  │
            │ └─────────────────────────┘ └──────────────────┘
            │ section head 21px + tabs
            │ ┌ material 359×238 ┐×3 gap 18
            │ footer 32px
```

实测坐标：hero 与 rhythm 起点 y=194，高 310；section head y=526；cards y=566，高 238；footer y=848，高 32。主区内容右界 1396，右边距 44。

- Hero 左中右列：268 / 154 / 1fr；内部 gap 16。右侧托住今日清单，避免和 B 一样把任务做成粗描边列表。
- 右侧卡只承担“本周节奏 + 徽章”，不与 hero 争主 CTA。
- 资料卡三栏：图标纸块、subject tag、标题、副标题、note、meta、进度条、页脚。鼠标悬停抬升 3px。

### 8.2 知识卡 `fusion-knowledge.html`

```
sidebar │ topline (breadcrumb / streak / XP)
        │ page head (title + 56px progress ring)
        │ ┌ notebook 756 × 630 ─────────────┐ ┌ rail 334 × 630 ─────┐
        │ │ meta / question / definition     │ │ route 264           │
        │ │ formula 94                       │ │ quiz 248            │
        │ │ example: copy + graph            │ │ note 94             │
        │ │ insight + tip / source           │ │                     │
        │ └──────────────────────────────────┘ └─────────────────────┘
        │ footer (soft note + 再看一遍 / 下一张)
```

实测：内容起点 y=192；notebook 与 rail 高 630；rail 三块 264 + 248 + 94，gap 12；footer y=836，高 44。

- 阅读顺序：定义 → 公式 → 例题 → 图形 → 一句话 / 易错提醒 → 来源。右侧 rail 不打断这个顺序。
- 右侧使用 B 的“路径感”，但节点改成 21px 细线圆、当前项用 math-soft 底，不做粗黑路线。
- 自测卡的反馈在选项下方，保留 `aria-live="polite"`；答错不红屏，只用 danger 系淡色。
- 底部主操作按钮固定在内容下方，避免 B 的底部按钮溢出问题。

### 8.3 单词闪卡 `fusion-vocabulary.html`

```
sidebar │ topline
        │ page head (title + 返回资料库)
        │ session strip (streak / 4px segmented progress / 7/20 / note)
        │ ┌ flashcard 756 × 512 ─────────────┐ ┌ rail 334 × 647 ─────┐
        │ │ tag / index                      │ │ goal 148            │
        │ │ word 68 / phonetic / meaning     │ │ memory 259          │
        │ │ example / usage 3 cols           │ │ practice 144        │
        │ │ memory hook + doodle / foot      │ │ unit 60             │
        │ └──────────────────────────────────┘ │                     │
        │ flipbar 40 + ratings 4 × 56 + hint  │ └─────────────────────┘
```

实测：grid 起点 y=233；flashcard 512；controls 125；rail 647（goal 148 / memory 259 / practice 144 / unit 60，gap 12）；左右底边均落在 y=880 附近。

- 先看词形与读音，再看释义和例句；近义 / 反义 / 语体作为第三层。
- 四档 rating 用 B 的“颜色编码”但降低饱和，仍保证文字对比度。
- 记忆钩子和做题入口做成卡片底部的小动作，不抢主词。
- 点击 rating 后：当前词推进、`WORD 008`、进度数字 + 1、环和条同步更新、toast 说明“X 后再见”。点击 flipbar：隐藏释义、禁用 rating，按钮变“展开释义 · 先自己想一想”。

---

## 9. 移动端 390px 适配

移动端不是把 1440 缩小，而是把“书桌”折成一张竖着的卡片。

### 9.1 断点与容器

- 目标画布：390 × 844；兼顾 360 × 800。
- 页面左右 padding：16px；卡片之间 12—16px。
- 固定画布只用于桌面评审；移动端改为 `min-height:100svh`，允许纵向滚动，禁止横向滚动。
- `padding-bottom` 加上底部导航 + `env(safe-area-inset-bottom)`。

### 9.2 导航折叠

- 侧栏改为：顶部 56px 应用条（logo + 当前页名 + 连续天数小 chip + 头像）+ 底部 64px 三项导航（资料库 / 知识卡 / 单词）。
- 隐藏侧栏的引文、分册列表、周卡；把连续 7 天 / 徽章压缩成顶部单行徽章带。
- 底部导航图标 20px，标签 10.5px；每项 64×56 可点。
- 面包屑缩短为返回按钮 + 当前页；顶栏只保留一个状态 chip。

### 9.3 字号与触控

| 桌面 | 移动 |
|---|---|
| Display 40 | 28—30 / 1.25 |
| Hero H2 28 | 24 / 1.35 |
| 正文 14 | 15 / 1.75 |
| Label 10.5 | 12 |
| Micro 9 | 10.5（仅英文 eyebrow） |
| Rating 高 56 | 高 52—56，宽 ≥ 48 |
| 按钮高 38 | 44—48 |

- 可点击区域最小 44 × 44；rating 2 × 2 排列，每个 56 高，间距 8。
- 不允许 hover 是唯一反馈；`:active` 或选中态必须有颜色/边框变化。

### 9.4 页面重排

**资料库**

1. 页标题（28px）。
2. 当日复习卡：文案 → Primary 全宽 CTA → 3 条任务；火箭插画 120px 放右侧或标题下，不挤压任务。
3. 周目标压缩成一行：`4/5 天` + 细进度条 + 徽章；7 日格改为 7 个 20px 小点。
4. 资料卡改为单列，卡高约 180—200px；tabs 横向可滚动，不换行。
5. 页脚只保留“上次读到”一行，隐藏长引文。

**知识卡**

1. 标题 + 返回；头部进度环缩为 44px，或改成 `3 / 12` 小胶囊。
2. Notebook 全宽；padding 20；公式字号 17，必要时允许公式区域水平滚动而不是压缩到不可读；曲线图放到例题下方，宽度 100%。
3. 右侧 rail 移到正文之后，顺序：路径（可折叠）→ 自测 → 一句理解。
4. 底部主操作做成 sticky 底栏（高 56 + safe area），左右两个按钮；主按钮占 2/3。
5. 长定义保持 15px / 1.8，不要为了塞进一屏继续缩小字号。

**单词闪卡**

1. 标题 + 返回；session strip 移入卡片顶部，进度条保留分段刻度。
2. 目标卡压缩到顶部一条（`7/20` + 环 36px + 剩余词数）；完整右侧 rail 放闪卡之后。
3. 大词 44—48px；音标 14；释义 18；例句 16。
4. 用法 3 栏改为 2 栏或横向滚动；记忆钩子放在底部，插画 80px。
5. flipbar 全宽 48；rating 2 × 2；键盘快捷键提示在触屏隐藏。
6. 词族、练习卡、Unit 卡依次堆叠；次要引文可折叠。

### 9.5 移动端视觉收束

- 阴影降低：`0 8px 20px -18px rgba(62,48,30,.28)`，不保留桌面大阴影。
- 胶带仍可出现，但不超过 1 处/屏，尺寸 60×12。
- 侧栏纸色不消失：移动顶栏和底栏继续用 `--paper-soft`，让“纸”的品牌感保留。
- SVG 不裁切，保持 `viewBox`，`width:100%; height:auto`。
- 照片、纹理、图标均不使用外部资源。

---

## 10. 可访问性与交互状态

- **对比度**：正文和关键控制最小 4.5:1；本稿墨色正文 12.8:1，次级 6.5:1，微 meta 5.16:1。
- **焦点**：所有链接、按钮、tab 显示 2px 朱砂 outline，offset 3；不用 `outline:none`。
- **键盘**：桌面 `Alt+1/2/3` 切换三屏；单词页 `Space` 翻面、`1—4` 记录掌握程度。焦点顺序与视觉顺序一致。
- **语义**：进度环 `role="img"` + 中文 aria-label；能操作的进度使用 `role="progressbar"`；quiz feedback / toast `aria-live`；flipbar 使用 `aria-expanded`；tabs 使用 `aria-pressed`。
- **状态不只靠颜色**：完成 node 有 check 图标；rating 有文字与间隔；周条有日期字；正确/错误有反馈文字。
- **图标**：全部内联 SVG，装饰性 `aria-hidden="true"`，控件有 `aria-label`。
- **减少动态**：见第 7 节；即使动画被关闭，所有数字、标签、内容也必须立即出现。
- **离线**：无外部字体、CDN、图片；`file:///` 直接打开；如果 Noto Serif SC 不可用，回退宋体/Georgia 仍保持氛围。

---

## 11. 工程落地约束

- 三个页面各自单文件：HTML + 内联 CSS + 内联 SVG + 少量原生 JS。
- 不使用构建器、外部 CSS、字体链接、图片请求或第三方库。
- 字体只用系统栈；若打包桌面壳，可把 Noto Serif SC 作为可选本地字体，但 fallback 必须成立。
- 视觉 token 统一放在 `:root`；颜色不在组件内写裸 hex（本稿只有胶带/阴影等半透明层例外）。
- 组件边界建议按类名拆分：`.sidebar`、`.topline`、`.page-head`、`.paper-card`、`.ring`、`.medal`、`.material`、`.notebook`、`.flashcard`、`.rating`、`.toast`。不要用位置选择器耦合业务。
- 数据状态：词汇复习、quiz 选择、资料过滤、toast 留在前端内存，不持久化、不发请求。真实产品需分别接学习记录接口和间隔重复算法。
- 交互入口均可键盘访问；打开后默认显示完整信息（单词默认展示释义），不做“必须点击才可见”的关键内容。

### 11.1 结构检查表

- [x] 1440 × 900 画布无裁切、无横向滚动。
- [x] 三屏共享同一套 token 与组件尺度。
- [x] 每个页面至少一个进度指示 / 连续证据 / 徽章或星星反馈。
- [x] 无 emoji、无粗黑描边、无外部资源。
- [x] 系统字体可离线打开（Edge 157 验证 Noto Serif SC 命中）。
- [x] `prefers-reduced-motion` 下所有内容可见。
- [x] 主体内容对比度 ≥ 4.5:1。
- [x] 资料库 / 知识页 / 单词页互链，键盘 `Alt+1/2/3` 可切换。
- [x] 桌面截图尺寸 1440 × 900；移动端规范仅作落地指引，不含在本次固定画布中。

---

## 12. 交付文件与复现

```
docs/design-mockups/fusion/
├── fusion-library.html      资料库
├── fusion-knowledge.html    知识卡
├── fusion-vocabulary.html   单词闪卡
├── fusion-library.png       1440×900 截图
├── fusion-knowledge.png     1440×900 截图
├── fusion-vocabulary.png    1440×900 截图
└── DESIGN.md                本规范
```

截图命令（Windows / Edge headless）：

```powershell
& "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" `
  --headless=new --disable-gpu --hide-scrollbars `
  --window-size=1440,900 --virtual-time-budget=4000 `
  --screenshot="D:\Projects\study-agent\docs\design-mockups\fusion\fusion-library.png" `
  "file:///D:/Projects/study-agent/docs/design-mockups/fusion/fusion-library.html"
```

三屏依次截图后执行 `taskkill /F /IM msedge.exe` 释放进程。本地验证使用 Edge 157，系统字体命中 `Noto Serif SC`，无网络请求。

### 12.1 样张

| 资料库 | 知识卡 | 单词闪卡 |
|---|---|---|
| ![资料库](./fusion-library.png) | ![知识卡](./fusion-knowledge.png) | ![单词闪卡](./fusion-vocabulary.png) |

---

**范围说明**：本目录为离线设计原型与规范，不修改应用代码、不连接 API、不写持久化数据、不创建 Git 提交。所有内容与数据为设计评审样例；正式实现时保留组件、token 与动效规则，替换业务数据即可。
