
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
