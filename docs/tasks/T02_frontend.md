# T02 —— 前端实现任务单（Codex 执行）

你是执行者，规格已定死。**只写 `frontend/` 下的文件**，不要动 `backend/`、`docs/`（除追加 DEVNOTES_FRONTEND.md）、根目录文件。不要 git commit。
接口字段以 `docs/API.md` 为唯一事实来源；后端此刻可能还没跑起来，**不要依赖后端联调**，按契约写即可。

## 0. 环境

Node 已装（`C:\Program Files\nodejs`，版本 26.x）。若 `node -v` 不可用，用全路径 `"C:\Program Files\nodejs\npm.cmd"`。
```bat
cd D:\Projects\study-agent\frontend
npm install --registry=https://registry.npmmirror.com
npm run build
```
装不上优先换镜像，不要降级到过老的版本。

## 1. 技术栈（版本锁定，不要换）

- Vite 6 + React 18 + TypeScript 5
- `react-router-dom` 6（BrowserRouter）
- `tailwindcss` 3.4 + postcss + autoprefixer
- `lucide-react` 图标、`react-markdown` + `remark-gfm` 渲染回答、`clsx`
- 不引 UI 组件库（不用 antd/MUI/shadcn），全部手写 Tailwind

`package.json` 依赖：
```json
"dependencies": {
  "react": "18.3.1", "react-dom": "18.3.1", "react-router-dom": "6.28.0",
  "lucide-react": "0.468.0", "react-markdown": "9.0.1", "remark-gfm": "4.0.0", "clsx": "2.1.1"
},
"devDependencies": {
  "@types/react": "18.3.17", "@types/react-dom": "18.3.5", "@vitejs/plugin-react": "4.3.4",
  "autoprefixer": "10.4.20", "postcss": "8.4.49", "tailwindcss": "3.4.17",
  "typescript": "5.7.2", "vite": "6.0.5"
}
```

`vite.config.ts`：`server.proxy['/api'] = 'http://127.0.0.1:8000'`，`build.outDir='dist'`，`base='/'`。

## 2. 目录

```
frontend/
  index.html  package.json  tsconfig.json  vite.config.ts  tailwind.config.js  postcss.config.js
  src/
    main.tsx  App.tsx  index.css
    api/client.ts      # fetch 封装 + 全部接口函数 + 类型
    api/types.ts       # 与 API.md 一一对应
    components/  Layout.tsx Sidebar.tsx Button.tsx Card.tsx Badge.tsx Modal.tsx Spinner.tsx
                 EmptyState.tsx Toast.tsx MarkdownAnswer.tsx CitationList.tsx
    pages/  LibraryPage.tsx ChatPage.tsx QuizPage.tsx ReviewPage.tsx CardsPage.tsx SettingsPage.tsx
```

## 3. 视觉规范（照做，不要发挥）

- 中文界面；字体栈 `ui-sans-serif, -apple-system, "Segoe UI", "Microsoft YaHei", sans-serif`
- 主色 `indigo-600`，背景 `slate-50`，卡片白底 `rounded-xl shadow-sm border border-slate-200`
- 左侧固定侧边栏 224px（白底、右边框），顶部 logo：📚 学习助手 + 版本号小字；导航：资料库 / 对话 / 自测 / 错题本 / 卡片 / 设置；底部显示后端健康状态小圆点（绿=ok，红=不可用，灰=检测中）
- 主内容区 `max-w-6xl mx-auto px-8 py-6`
- 所有异步操作要有 loading 态与错误提示（Toast），空列表给 `EmptyState` + 引导按钮
- 响应式最低要求：< 1024px 时侧边栏收成图标条即可，移动端不要求
- 交互细节：按钮 disabled 态、危险操作二次确认、上传拖拽高亮

## 4. 页面要求

### 资料库 LibraryPage（/）
- 顶部：拖拽/点击上传区（接受 .pdf/.docx/.md/.txt，多选），上传中显示进度条/百分比（用 XHR 或 fetch + 逐文件）。
- 工具条：搜索框（`?q=`）、标签筛选下拉、`+ 粘贴文本`、`+ 网页链接`、`+ arXiv 检索` 三个按钮开 Modal。
- 列表：卡片网格（每行 2-3 个），显示标题、来源类型 Badge、状态（processing 转圈 / failed 红标 + 错误信息）、chunk 数、标签、创建时间；操作：查看（Modal 显示 preview）、重建索引、删除。
- `+ 网页链接`：输入 URL → 调 `/documents/ingest-url`。
- `+ arXiv 检索`：关键词 → `/search/arxiv` 列表（标题/作者/摘要）→ 每条「导入」按钮调 `/documents/ingest-arxiv`。
- 顶部还要有「联网搜索」入口：关键词 → `/search/web` 结果列表（标题/摘要/域名）→「导入」入库。Tavily 未配置时（503）显示引导文案与官网链接，不报红错。

### 对话 ChatPage（/chat）
- 左栏（260px）会话列表 + 新建会话；右栏消息区。
- 顶部工具条：资料范围选择（多选下拉，来自 `/documents`，空=全库）、当前会话标题可编辑。
- 消息气泡：用户右浅色、助手左白底；助手内容用 `MarkdownAnswer` 渲染（react-markdown + GFM，代码块带底色）。
- 引用：正文里的 `[1]` 变成可点击角标，点击展开该条 `quote` + 文档名 + 位置（`CitationList` 折叠区）。
- 输入框：textarea 自动增高，Enter 发送 / Shift+Enter 换行，发送中禁用并显示"思考中…"。
- 首次进入没有会话时，自动创建一个标题为"新对话"的会话。

### 自测 QuizPage（/quiz）
- 生成表单：题目数量（5/10/15）、题型（多选：单选/判断/简答）、难度（易/中/难）、资料范围（多选，空=全库）→ 调 `/quizzes/generate`。
- 答题区：一题一卡片，单选/判断用按钮组，简答用 textarea；顶部进度（第 x/10 题）+ 计时可选。
- 底部「提交」→ `/quizzes/{id}/submit` → 结果页：分数环形/大字、逐题对错、正确答案、解析、来源片段；错题标红。
- 历史列表（`/quizzes`）可点开查看。

### 错题本 ReviewPage（/review）
- 顶部统计：今日待复习 / 总数 / 已掌握（`/review/stats`）。
- 待复习卡片流：正面题干 + 选项，作答后点「查看答案」，再选「记得 / 模糊 / 忘了」→ 分别映射 quality 5/3/1 → `/review/items/{id}/attempt`，随后自动切下一题。
- 支持「今天不复习了」结束本次；空态提示"太棒了，今天没有待复习的错题"。

### 卡片 CardsPage（/cards）
- 顶部：选择资料 + 数量 → `/cards/generate` 生成。
- 网格卡片，点击翻转（CSS 3D flip）看背面；悬停显示删除。
- 空态引导去生成。

### 设置 SettingsPage（/settings）
- 显示 `/health` 结果：模型是否配置、模型名、检索模式（hybrid/fts）、Tavily 是否配置。
- 显示 `.env` 配置指引（只读代码块，说明改完重启）。
- 显示版本与项目 GitHub 占位链接。

## 5. 代码质量要求

- `api/client.ts`：统一 `request<T>(path, init)`，处理非 2xx → 抛 `ApiError(detail)`，503 时保留 detail 供 UI 展示。
- 类型完整，无 `any` 滥用（允许 `unknown` + 收窄）。
- 组件拆分清晰，单文件不超过 ~300 行。
- 不写测试（后端负责），但要 `npx tsc --noEmit` 零错误。

## 6. 验收命令（必须自己跑通并把结果贴给我）

```bat
cd D:\Projects\study-agent\frontend
npx tsc --noEmit
npm run build
```
`dist/index.html` 必须生成。构建产物不要提交 git。

## 7. 交付

完成后追加写 `docs/DEVNOTES_FRONTEND.md`：实现了哪些页面/组件、已知未做项、构建产物大小、启动方式（`npm run dev` 与生产构建）。
汇报格式：做了什么 / tsc 与 build 结果 / 遗留问题。
