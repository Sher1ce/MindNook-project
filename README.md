# 📚 学习助手 Study Agent

一个装在本机的个人学习 Agent：把你的课程资料（PDF / Word / Markdown / 网页）变成可问答的知识库，能带出处回答、按资料出题、记录错题并按遗忘曲线安排复习。

> 单用户、本地运行、数据不出机器。API Key 只存本地 `.env`，不会进 git。

## 功能

- **资料库**：上传 PDF / DOCX / MD / TXT，粘贴文本，抓网页正文，从 arXiv 导入论文；支持标签、搜索、重建索引、删除。文本解析自动分块并建立全文索引，装了本地嵌入模型时自动升级为「关键词 + 语义」混合检索。
- **带出处问答**：多轮对话，可限定在某几份资料里回答；回答中的 `[1][2]` 可点开查看原文片段与位置（页码 / 段落）。
- **出题自测**：按资料生成单选 / 判断 / 简答题，自动判分并给出解析与出处。
- **错题本**：答错的题自动进入复习队列，按 SM-2 简化间隔（1 / 3 / 7 / 15 / 30 天）安排复习。
- **知识卡片**：把资料或回答压缩成问答卡片，点击翻转记忆。
- **联网补充**：Tavily 搜索找资料、arXiv 检索论文，一键入库。

## 快速开始

### 方式一：双击启动（推荐）

1. 确认装了 **Python 3.11+**（安装时勾选 *Add Python to PATH*）。
2. 双击 `start.bat`。首次运行会自动：建虚拟环境 → 装 Python 依赖 → 构建前端 → 打开浏览器。
3. 首次启动会提示填写 `.env`，把 `DEEPSEEK_API_KEY` 填进去，再启动一次。

### 方式二：手动

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r backend/requirements.txt
copy .env.example .env      # 然后编辑 .env 填入 Key

cd frontend && npm install && npm run build && cd ..
.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000>。

## 配置

复制 `.env.example` 为 `.env`：

| 变量 | 必填 | 说明 |
|---|---|---|
| `DEEPSEEK_API_KEY` | ✅ | <https://platform.deepseek.com/api_keys> |
| `TAVILY_API_KEY` | 选填 | 联网搜索；不填则联网功能灰掉 |
| `EMBEDDINGS` | 选填 | `auto`（默认，可用则混合检索）/ `off`（纯关键词） |
| `EMBEDDING_MODEL` | 选填 | 默认 `BAAI/bge-small-zh-v1.5`，首次使用会下载约 100MB |
| `HF_ENDPOINT` | 选填 | 国内下载模型不通时填 `https://hf-mirror.com` |

## 技术栈

```
backend/   Python · FastAPI · SQLite（FTS5 全文索引 + 可选向量）· OpenAI 兼容客户端
frontend/  React 18 · TypeScript · Vite · Tailwind CSS
```

无需向量数据库、无需 GPU；数据全部落在 `data/`。

## 项目结构

```
backend/app/       路由、ORM、LLM 客户端、解析/分块/检索/出题/复习服务
frontend/src/      页面与组件
docs/API.md        前后端接口契约
docs/tasks/        分工任务单
data/              运行时数据（已 gitignore）
start.bat          Windows 一键启动
```

## 路线图

- [ ] 扫描版 PDF 的 OCR
- [ ] 图片 / 截图搜题（多模态）
- [ ] 学习计划与掌握度看板
- [ ] 多用户与登录（数据模型已预留 `user_id`）
- [ ] Docker 与云端部署

## 许可

MIT
