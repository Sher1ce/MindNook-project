
## 2026-11-03 · T02 前端交付

- 已完整读取 `docs/tasks/T02_frontend.md` 与 `docs/API.md`，实现范围为 `frontend/`；本文为追加说明。未修改后端、根目录配置，未执行 git commit。
- 技术栈及依赖版本按任务单锁定：Vite 6、React 18、TypeScript 5、BrowserRouter、Tailwind 3.4、Lucide、react-markdown、remark-gfm、clsx；未引入 UI 组件库。开发代理 `/api` 指向 `http://127.0.0.1:8000`。
- 页面：资料库（多文件拖拽上传、逐文件进度、搜索和标签筛选、文本/URL/arXiv/联网检索导入、预览、重建与删除）、对话（首次自动创建会话、会话管理、标题修改、资料多选、自动增高输入框、Markdown/GFM 与可点击引用）、自测（生成、答题进度、提交评分、逐题解析与历史题目查看）、错题本（统计、作答、答案揭示、记忆自评、下一题及结束本次）、卡片（生成、资料筛选、3D 翻转、删除）、设置（健康状态、模型/检索/Tavily 状态及根目录 .env 配置指引）。
- 公共组件：Layout、Sidebar、Button、Card、Badge、Modal、Spinner、EmptyState、Toast、MarkdownAnswer、CitationList、DocumentSelect、QuestionInput、ImportModal；包含响应式图标侧栏、加载/错误提示、删除确认及上传拖拽高亮。
- API：`src/api/types.ts` 与契约字段对应；`src/api/client.ts` 封装全部契约接口。统一处理非 2xx、网络异常及 ApiError，保留 503 detail；联网搜索缺 Tavily 时展示配置引导和官网链接。

### 验证结果

在 `frontend/` 中使用 `npm install --registry=https://registry.npmmirror.com` 安装成功。最终执行结果：

```text
npx tsc --noEmit
TSC_EXIT_CODE=0（零类型错误）

npm run build
vite v6.0.5
1854 modules transformed
built in 3.75s
BUILD_EXIT_CODE=0
```

已确认生成 `frontend/dist/index.html`。最终磁盘文件大小：HTML 400 字节、CSS 19,300 字节、JS 385,390 字节，合计 405,090 字节（约 395.60 KiB）。Vite 报告 gzip：HTML 0.29 kB、CSS 4.61 kB、JS 121.96 kB。`frontend/.gitignore` 已忽略 `node_modules/` 和 `dist/`，未提交构建产物。按任务单未编写测试，未依赖后端联调。

### 已知限制与契约冲突

- T02 要求“记得 / 模糊 / 忘了”映射 quality 5/3/1，但 API v1 的 `/review/items/{id}/attempt` 仅接受 `{ "answer": "..." }`。前端保留三档自评映射，实际请求严格只提交用户原始答案，不发送契约外字段，不篡改答案模拟遗忘。当前后端按答对/答错计算间隔，自评档位无法影响后端调度；若需完整 quality 语义，需要后续统一接口契约。
- 历史自测可打开题目及查看列表中的 last_score；API 未提供历史提交详情读取接口，因此逐题判分和解析展示来自本次 submit 返回，刷新后不能恢复历史逐题批改。
- 设置页 GitHub 链接按要求使用占位地址；自测计时为可选功能，本次未增加。真实模型、搜索及解析效果需后端服务和密钥可用后再验证。

### 启动与部署

```powershell
cd frontend
npm install --registry=https://registry.npmmirror.com
npm run dev
# 类型检查与生产构建
npx tsc --noEmit
npm run build
# 本地预览生产静态资源
npm run preview
```

若 Node 不在 PATH，将 `C:\Program Files\nodejs` 添加至当前终端 PATH，或调用该目录的 npm.cmd/npx.cmd。开发服务器通过配置好的 Vite 代理访问后端。生产部署将 `dist/` 作为静态站点，配置同源 `/api` 反向代理到后端，并将前端页面路由回退至 `index.html`（BrowserRouter）。`npm run preview` 只用于检查静态构建，实际部署应配置静态服务与 API 代理。

## 2026-11-03 · T03 前端一致性修复

- 重写 `DocumentSelect` 为自定义多选下拉，保持 `{ documents, value, onChange, disabled? }` 不变，自测页和对话页原调用直接复用。触发器显示全部资料数量或已选数量及 chevron；白底圆角阴影面板绝对定位，最大高度 320px 并可滚动。
- 下拉支持按标题搜索、全选全部资料、清空、复选框及来源类型徽章，选中整行浅靛蓝背景，底部提示“不选 = 全库检索”。支持点击外部、Escape、Tab 离开关闭，Escape 返回触发器焦点；提供 combobox、aria-expanded、面板关联、Tab 聚焦和 Enter/Space 切换复选框。禁用时关闭面板，搜索框 Enter 不会误提交自测表单。
- 自测题量、难度保留原生 select，统一 h-9、rounded-lg 和边框色；公共答题选项改为 indigo-600 边框、indigo-50 背景和左侧实心圆点，添加 hover 过渡。
- 资料库按 created_at 倒序显示，卡片标题单行省略并提供 title；底部操作采用紧凑图标加文字，删除仅 hover 变红；拖拽上传经过时使用 indigo-400 边框和 indigo-50 背景。
- 全局 body 添加 antialiased，WebKit 滚动条宽高 6px、滑块 slate-300；侧栏当前项增加左侧 2px 靛蓝边条、indigo-50 背景和 indigo-700 文字；所有页面标题统一 text-2xl font-semibold tracking-tight，副标题保留 text-sm text-slate-500；按钮统一键盘焦点 ring-2、ring-indigo-500、ring-offset-2。
- 最终验证：在 frontend 目录执行 `npx tsc --noEmit`，退出码 0；执行 `npm run build`，退出码 0，Vite 6.0.5 转换 1854 个模块，构建耗时 3.65s。已更新忽略目录内的 `frontend/dist/index.html`；产物 HTML 0.39 kB、CSS 22.62 kB、JS 387.22 kB。`git diff --check` 通过；未进行浏览器或后端联调。
- 源码修改限于 `frontend/src/`，本文仅追加记录；未修改后端或 API 契约，保留工作区原有 samples 改动，未执行 git commit。

## 2026-12-14 · 全站前端 Plus（双主题收敛 + 课程目录/题干/独立设置 + Neon 交叉评审修复）

- **主题与渲染层**：公开主题正式收敛至 `paper`（纸墨）与 `night`（夜幕）；`index.html`、`src/theme.ts` 与 `useCartoonTheme.ts` 实现旧 `mist` / `sunny` / `cartoon` 在本机无闪烁自动迁移至 `paper`，并统一 `--font-code` 等宽变量、`--accent` 对比度（`#a64625` / `#dd7f60`）、`viz/runtime/style.ts` 夜间暗化规则与 `focus-visible` 2px 焦点轮廓；清除 `CardsPage`、`DocumentSelect`、`WordPractice`、`WritingHistory`、`WritingReport`、`WorkspacePage` 与 `KnowledgeDetails` 的硬编码白底及未定义 `bg-card`/`text-danger`。
- **四大优先改造**：
  1. `CourseLessonDirectory` 展示真实 `objectives`、去重同一时长、突出「当前可读」、弱化章节内排队徽章并保留失败原因与重试。
  2. `MathText`、`LessonQuiz`、`QuizPage`、`ExamSession`、`ExamResultSummary`、`GoodQuestionsPage`、`QuestionInput` 保留题干 heading 语义并切换为 `--font-sans` 与 `max-w-[68ch]`，内联命令强制等宽并保留空格，长选项正文对齐。
  3. `/settings` 迁出 `<Layout>` 为独立工作区，提供「返回工作区」及 `390px` 返目录；`AccountSecurityPanel` 默认折叠改密区；`SkinPicker` 改为双主题且不重复「仅此设备」提示；`LLMConfigPanel` 与 `DataManagementPanel` 补充服务地址更换空密钥拦截、本地/全站范围隔离。
- **Neon 交叉评审回归与收口**：修复 `/quiz` 重定向丢参数、`WorkspacePage` 切文件丢草稿/同名覆盖/编辑态空白打印、`DocumentDetailPage` 删除回跳原筛选/正文错误重试、`AdminInvitesView`/`AdminFeedbackView` 并发响应丢弃与缺二次确认、`FeedbackModal` 粘图冒泡至 `OcrPage`、`OcrPage` 提问缺少续聊跳转、`MemoriesPage` 竞态、`KnowledgeDetails` 来源直达文档、`NotesArchivePage`/`KnowledgeHeatmapPage` 100/500 上限提示、`GoodQuestionsPage` 390px 重复主按钮、`HomePage` 知识点降级错用卡片数、`Sidebar` 写死版本号及无键盘删除触发等缺陷。
- **文档与测试同步**：同步 `DESIGN.md`、`docs/design/DESIGN-SYSTEM.md`、`docs/design/frontend-plus-2026-12-14.md`、`docs/design/frontend-plus-neon-review.md`，更新直接受影响前端测试并新增 `tests/frontend_plus_matrix_browser.cjs`，通过 `verify_gate.py --frontend`（注：`post_codex_gate.py` 已在仓史中更名为 `scripts/verify_gate.py`）。
