# AI-learner

**Beta 1.22**（2026-11-13） · [开发日志](docs/AI-learner-Beta1.22-开发日志.md) · [当前状态](docs/STATUS.md)

历史版本日志（1.0–1.21）同目录，按 `AI-learner-Beta<版本>-开发日志.md` 命名。

本机运行的单用户学习 Agent：把课程资料导入并按分类树整理，围绕「讲解 → 练习 → 判分 → 错题 → 复习」闭环学习。资料与学习记录保存在本地 `data/`，仅在调用模型时发送所需文本。

## 核心能力

- **资料导入**：PDF / DOCX / Markdown / TXT、网页正文、arXiv 论文；图片 OCR；解析、分块与 SQLite FTS5 索引，可选本地 embedding 混合检索。
- **分类树**：学科 / 分类支持多层（深度上限 12）；课程、资料、知识点、章节随学科归属；支持移动、同级重名检查与删除保护。
- **讲解**：按资料生成知识点讲解与 4–8 课时课程；教学会话按阶段推进。
- **练习**：按资料、章节或知识点生成单选、判断、简答与变式题。
- **判分**：自动判分并给出解析与出处；作答写入统一证据与六档掌握度。
- **错题**：错题本三态（待验证 / 已订正 / 已复做对）、理由链与复做验证。
- **复习**：简化 SM-2 间隔重复（1 / 3 / 7 / 14 / 30 天），每日计划汇总到期错题与薄弱知识点。
- **资料治理**：文档就绪后自动整理标题、OCR 错字、重复与分类；低风险自动应用、高风险待确认；提供版本快照、软删除、回滚与退役 chunk 回收。
- **编排层**：`ORCHESTRATOR_ENABLED` 默认关闭；开启后出题走「生成 → 独立审核 → 修订（≤2 轮）→ 降级」，并输出运行统计。
- **数据导出导入**：`/api/data/export`、`/api/data/import` 导出整库 zip（manifest + `study.db` 快照 + uploads + 非敏感配置）；导入前自动备份，失败回滚。

## 快速开始

要求 Python 3.11+（当前 `.venv` 为 3.12）与 Node.js；以下命令在项目根目录执行。

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r backend\requirements.txt

copy .env.example .env
REM 编辑 .env，填入 DEEPSEEK_API_KEY

cd frontend
npm install
npm run build
cd ..

python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000>。前端已构建时后端直接托管 `frontend/dist`。

Windows 也可双击 `start.bat`：自动创建 `.venv`、安装依赖、构建前端并启动；首次会生成 `.env` 供填写 Key。

## 前端开发

```bash
cd frontend
npm run dev      # Vite 开发服务器，/api 代理到 http://127.0.0.1:8000
npm run build    # tsc --noEmit && vite build，产物在 frontend/dist
```

开发时需同时运行后端（上面的 uvicorn 命令）。

## 配置

| 变量 | 必填 | 说明 |
|---|---|---|
| `DEEPSEEK_API_KEY` | 是 | DeepSeek 开放平台 Key |
| `DEEPSEEK_BASE_URL` | 否 | 默认 `https://api.deepseek.com` |
| `DEEPSEEK_MODEL` | 否 | 默认 `deepseek-chat` |
| `TAVILY_API_KEY` | 否 | 联网搜索；不填则联网功能提示未配置 |
| `EMBEDDINGS` | 否 | `auto`（默认，依赖可用时混合检索）/ `off`（纯关键词） |
| `EMBEDDING_MODEL` | 否 | 默认 `BAAI/bge-small-zh-v1.5` |
| `HF_ENDPOINT` | 否 | 模型下载站，默认空；`.env.example` 预置 `https://hf-mirror.com` |
| `HOST` / `PORT` | 否 | 默认 `127.0.0.1` / `8000`（命令行参数优先） |
| `DATABASE_URL` | 否 | 默认 `sqlite:///./data/study.db` |
| `DEFAULT_USER_ID` | 否 | 默认 `local`，单用户本地模式 |

完整键位以 `.env.example` 与 `backend/app/config.py` 为准。

## 质量门禁

```bash
python scripts/quality_gate.py
```

在项目根目录用 `.venv` 的 Python 执行，约 140 秒（Beta 1.22 实测 139 秒）：Ruff、前端 `tsc`、行数治理、架构检查与全量 **2454 passed** 的 pytest（`-n auto` 并行）。Beta 1.22 门禁结果 PASS，架构检查 **0 errors**；前端 ESLint 尚未配置，门禁中记为 SKIP。

`--fast` 只跑静态检查、显式跳过 pytest（此时不代表全量通过）。

## 工程约定

| 文档 | 作用 |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | 后端领域地图与模块归属；`scripts/check_architecture.py` 校验 |
| [docs/QUALITY-EXEMPTIONS.md](docs/QUALITY-EXEMPTIONS.md) | 文件行数治理与存量豁免（复核期限） |
| [docs/RELEASE-CRITERIA.md](docs/RELEASE-CRITERIA.md) | Beta 退出条件（8 组）与正式版交付形态 |
| [docs/STATUS.md](docs/STATUS.md) | 版本、真实数据、已知问题与下一步 |

## 项目结构

```text
backend/app/          FastAPI 路由、ORM、LLM 客户端及解析/检索/教学/复习服务
frontend/src/         React + TypeScript 页面与组件（Vite 构建）
scripts/              quality_gate.py、check_architecture.py、验收与备份工具
docs/                 架构、状态、质量豁免、发版条件与开发日志
data/                 SQLite、上传文件与材料库（gitignore，不入库）
samples/              可直接导入的样例 PDF
start.bat             Windows 一键准备环境并启动
```

技术栈：Python 3.12 · FastAPI · SQLAlchemy · SQLite（FTS5）；React 18 · TypeScript · Vite · Tailwind CSS。无向量数据库；语义检索依赖可选的本地 `fastembed`。

## 已知限制

- 单用户本地运行；多用户字段已预留，尚未实现登录与权限。
- 前端 ESLint 未配置，前端静态检查目前只靠 `tsc`。
- 编排层默认关闭，需显式设置 `ORCHESTRATOR_ENABLED=true`。
- 手机真机未验证；`start.bat` 仅面向 Windows，其他平台按上文手动步骤执行。
- 服务手动启动，未接入开机自启与自动备份；可用 `python scripts/backup_restore.py backup` 手动备份。
- Beta 阶段接口与数据结构仍可能调整。

## 许可

MIT
