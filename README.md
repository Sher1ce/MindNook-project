# 📚 AI-learner

**Beta 1.12** · [Beta 1.12 开发日志](docs/AI-learner-Beta1.12-开发日志.md) · [1.11](docs/AI-learner-Beta1.11-开发日志.md) · [1.10](docs/AI-learner-Beta1.10-开发日志.md) · [1.5](docs/AI-learner-Beta1.5-开发日志.md) · [1.4](docs/AI-learner-Beta1.4-开发日志.md) · [1.3](docs/AI-learner-Beta1.3-开发日志.md) · [1.2](docs/AI-learner-Beta1.2-开发日志.md) · [1.1](docs/AI-learner-Beta1.1-开发日志.md) · [1.0](docs/AI-learner-Beta1.0-开发日志.md)

一个装在本机的个人学习 Agent：把课程资料（PDF / Word / Markdown / 网页 / arXiv 论文）按**学科**归档，变成**会教、会练、会记的学科助手**——每个学科有自己的助教人设、讲义与题目、学习记录；跨学科共享一份学习者档案。

> **Beta 1.11 新增**：教师团队 MVP（主讲教练讲+练+批）、助教人设卡片、学习页（讲义/配套题/判分反馈/学习记录）、学习事件流水、页面信息架构重做（6 项侧栏 + 学科工作台 + 知识点下钻）、联网搜索内嵌对话模式、应用图标。

> **不是通用知识库，而是会出题、会批改、会催你复习的学习教练。**
> 单用户 · 本地运行 · 数据不出机器 · API Key 只存本地 `.env`

![学科档案](docs/screenshots/subjects.png)

## 功能

- **学科档案**：按课程建档案（高数、数据结构、软工导论…），图标 / 颜色 / 描述自定义；资料归属到学科，删除学科不删资料。
- **资料库**：上传 PDF / DOCX / MD / TXT，粘贴文本，抓网页正文，导入 arXiv 论文；标签、搜索、重建索引、跨学科移动。
- **带出处问答**：多轮对话，可限定资料范围；回答中的 `[1][2]` 点开就是原文片段与位置（页码 / 段落）。
- **出题自测**：按资料生成单选 / 判断 / 简答，自动判分并给解析与出处，错题立刻进入今日复习。
- **错题本**：SM-2 简化间隔重复（1 / 3 / 7 / 15 / 30 天），答对推进、答错重置。
- **知识卡片**：把资料压成问答卡片，点击翻转。
- **知识点体系**：资料一键生成 AI 摘要 + 5~15 个知识点；错题自动归类并给出「答案解析 + 知识点解析」；`/cram` 考试救急按掌握度缺口推送今日复习，可开浏览器通知。
- **英语学习**：单词本（离线查词/遗忘曲线/闪卡）＋ **写作助手**（四六级作文与翻译批改、AI 出题、15 分制报告、参考范文）。
- **学科归档**：一键把整门课的资料分层总结成一份结构化归档（总览/大纲/知识点/考点/复习优先级），后台执行带进度，可下载 Markdown、可继续问答。
- **自动归类**：识图/录题/上传资料时自动判断学科、章节、知识点；判不准就弹窗问你。
- **知识包**：内置四六级写作/翻译、高数公式、软工导论原创学习包，可预览、选学科安装（幂等）。
- **对话联网**：默认关；开启后本地覆盖不足才联网，网页引用独立标 `[W1]`。
- **课程生成**：一份资料 → 4-8 课时课程，逐课上课/练习/判分/进度。
- **论文对比**：2-5 篇论文六字段对齐 + 综述 + 导出。
- **研究助理**：自动判断联网、抓正文阅读、[W] 独立引用、推荐入库。
- **解题辅导**：tutor 六段结构 + KaTeX 公式。
- **今日任务**：到期错题/单词/薄弱知识点一屏下发。
- **论文分析**：PDF/网页 → 结构化解读 + 读懂检查题。
- **单词本**：CET-4/6 核心词离线查词（中英双向）、生词本、遗忘曲线复习、闪卡/选择题、每日提醒，并接入考试救急。
- **识图**：截图/拖拽/粘贴图片 → 本地 OCR 识别（可编辑）→ 存入资料库或直接用这张图提问；全程不上传第三方。
- **语义检索**：装 `fastembed` 后自动启用「关键词 + 向量」混合检索（BM25 + BGE 中文模型 + RRF 融合），没装则自动退化为关键词检索。
- **联网补充**：Tavily 搜索、arXiv 检索，一键入库（Tavily 需免费 Key，可选）。

![资料库](docs/screenshots/library.png)
![对话](docs/screenshots/chat.png)

## 快速开始

### 方式一：双击启动（推荐）

1. 装 **Python 3.11+**（安装时勾选 *Add Python to PATH*）。
2. 双击 `start.bat`：自动建虚拟环境 → 装依赖（含可选的语义检索依赖）→ 构建前端 → 打开浏览器。
3. 首次会生成 `.env` 并弹出记事本，填入 `DEEPSEEK_API_KEY` 保存，再启动一次。

### 方式二：手动

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r backend/requirements.txt
copy .env.example .env      # 编辑，填入 DEEPSEEK_API_KEY

cd frontend && npm install && npm run build && cd ..
.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000>。

## 配置

| 变量 | 必填 | 说明 |
|---|---|---|
| `DEEPSEEK_API_KEY` | ✅ | <https://platform.deepseek.com/api_keys> |
| `OCR_LLM_FIX` | 选填 | 默认 `true`；预览时将所有 text 块按换行合并，一次请求校正标点与空格，code 块不参与；设为 `false` 关闭 |
| `OCR_LLM_FIX_TIMEOUT` | 选填 | 默认 `8.0` 秒，可配范围 `1–10` 秒；整个校正流程共享超时预算，超时回退原文 |
| `TAVILY_API_KEY` | 选填 | 联网搜索；不填则该功能提示未配置 |
| `EMBEDDINGS` | 选填 | `auto`（默认，可用则混合检索）/ `off`（纯关键词） |
| `EMBEDDING_MODEL` | 选填 | 默认 `BAAI/bge-small-zh-v1.5` |
| `HF_ENDPOINT` | 选填 | 模型下载站，默认 `https://hf-mirror.com`（国内可用） |

OCR 校正返回后，先检查总行数，再按各 text 块的原行数切片还原，逐块执行原有校验（受保护内容、逐行差异与 25% 长度限制）。行数不一致或任一块校验失败时，整次回退原文，返回 `calibrated=false`、`skip_reason="validation_failed"`。启用校正且已配置 Key 时，text 内容会发送给 DeepSeek。

## 技术栈

```
backend/   Python · FastAPI · SQLAlchemy · SQLite（FTS5 全文索引）
frontend/  React 18 · TypeScript · Vite · Tailwind CSS
```

无向量数据库、无 GPU 依赖；数据全部在 `data/`（已 gitignore）。

## 项目结构

```
backend/app/       路由 · ORM · LLM 客户端 · 解析/分块/检索/出题/复习服务
frontend/src/      7 个页面（学科/资料库/对话/自测/错题本/卡片/设置）
docs/API.md        前后端接口契约
docs/AI-learner-Beta1.0-开发日志.md   Beta 1.0 开发日志
docs/AI-learner-Beta1.1-开发日志.md   Beta 1.1 开发日志（识图功能）
docs/AI-learner-Beta1.2-开发日志.md   Beta 1.2 开发日志（知识点与考试救急）
docs/AI-learner-Beta1.3-开发日志.md   Beta 1.3 开发日志（单词本）
docs/AI-learner-Beta1.4-开发日志.md   Beta 1.4 开发日志（英语学习与自动归类）
docs/AI-learner-Beta1.5-开发日志.md   Beta 1.5 开发日志（学科归档）
docs/AI-learner-Beta1.6-开发日志.md   Beta 1.6 开发日志（视觉系统与动效）
docs/AI-learner-Beta1.7-开发日志.md   Beta 1.7 开发日志（前端重新设计 + 识图/联网/知识包）
docs/AI-learner-Beta1.8-开发日志.md   Beta 1.8 开发日志（流式/研究助理/双模式/多色彩/档案/今日任务/论文分析）
docs/AI-learner-Beta1.9-开发日志.md   Beta 1.9 开发日志（课程生成/归档增量/论文对比/视觉收尾）
docs/AI-learner-Beta1.10-开发日志.md  Beta 1.10 开发日志（B布局+五套皮肤/作业帮式讲解/答案对照/数学PDF质量）
docs/tasks/        多智能体分工任务单（Codex 执行用）
scripts/e2e_check.py  端到端验收脚本
samples/           可直接导入的样例 PDF
data/              运行时数据（sqlite、上传文件）
start.bat          Windows 一键启动
```

## 验收与测试

```bash
# 后端单测（不联网、不花钱）
cd backend && ..\.venv\Scripts\python -m pytest -q

# 端到端（会真实调用模型，导入 samples/ 下 3 份 PDF）
.venv\Scripts\python scripts\e2e_check.py --serve

# 只想验证管道、不花钱
.venv\Scripts\python scripts\e2e_check.py --serve --mock
```

当前状态：`77 passed`；真实链路 3 PDF → 10 题 → 判分 → 错题入本 → 复习调度全通。

## 已知限制

- 扫描版 PDF 暂不支持 OCR（会提示"未提取到文字"）。
- 语义检索需要本地 embedding（首次约 100MB 模型下载，默认走 hf-mirror 镜像）；没装时自动退化为 FTS5 关键词检索。
- 单用户；数据表已预留 `user_id`，为后续多用户/上云留位。

## 路线图

- [ ] 扫描版 PDF 的 OCR
- [ ] 图片 / 截图搜题（多模态）
- [ ] 语义检索（本地 embedding 一键启用）
- [ ] 学习计划与掌握度看板
- [ ] 多用户登录 · Docker 部署

## 许可

MIT
