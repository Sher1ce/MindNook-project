
## 2026-11-03：T01 后端实现交付

### 已实现清单

- 按 `docs/tasks/T01_backend.md` 与 `docs/API.md` 实现全部 32 个 `/api` 接口；请求与响应使用 Pydantic 模型约束字段，测验下发不包含答案或解析，错误统一使用中文 `detail` 字符串，时间采用 UTC ISO8601。
- 完成根目录 `.env` 配置读取、相对数据库路径解析、SQLAlchemy 2.0 模型与用户范围过滤；启动建表并创建 trigram FTS5 虚拟表，开启 SQLite WAL 和外键，维护分块与 FTS 的同步增删及关联数据级联。
- 支持文本、上传 PDF/DOCX/Markdown/TXT/HTML、网页与 arXiv PDF 入库；先保存原文件到 `data/uploads/{uuid}{suffix}` 再写文档记录，保存相对路径，解析或下载失败记录 `failed/error`，支持预览、修改、重建索引和删除。
- 完成文本清洗、逐页与段落定位、标题识别和分块：目标 600 字，上限 900 字，下限 120 字，相邻块重叠 80 字；整篇不足 120 字时保留短块。
- 完成 FTS5/bm25、短查询 LIKE、可选 float32 余弦向量检索与 RRF（常数 60，默认返回 8 块）；中文完整短语未命中时补充三字片段召回。fastembed 导入、初始化或计算失败会缓存失败状态并自动降级，`EMBEDDINGS=off` 强制关键词模式。
- 完成 DeepSeek 客户端（60 秒超时、失败后按 1 秒/3 秒间隔重试两次）、固定测试用 FakeLLM 和集中式中文提示词；缺少模型密钥返回 503。对话支持会话范围、请求范围覆盖、历史消息、真实引用与去除无效编号。
- 完成测验和卡片生成、JSON/题型/原文引用校验与一次格式重试；客观题忽略大小写和空白，简答题支持对/半对/错与反馈，半对按半分计且保留参考答案；漏答按错误处理，拒绝重复或跨测验题号。
- 完成错题 upsert、重复错误计数、到期过滤、复习统计及简化 SM-2：答对按 `max(1, round(interval * ease))` 延长，答错重置一天并降低 ease，超过 30 天标记 mastered。题目随测验删除，来源文档删除时保留题目与卡片并清空来源 ID。
- 完成 Tavily 与 arXiv Atom 搜索、健康检查、统计、开发跨域与可选静态托管；SPA 回退兼容 Windows 路径，排除 `/api` 前缀。
- 创建根目录 `.venv`，通过清华镜像升级 pip 并安装 `backend/requirements.txt`；追加 `numpy==2.2.1`，原指定依赖版本均安装成功，无需替换版本。新增 `backend/pytest.ini`，确保从 backend 运行指定命令时可发现根目录 tests。

### 已知限制与验证范围

- 按任务范围不提供 OCR；扫描 PDF 或总提取文本少于 50 字时记录失败并提示可能是扫描版 PDF。文本类上传按 UTF-8/UTF-8 BOM 解码。
- fastembed 为可选依赖，本次没有安装或下载实际向量模型；默认环境自动使用 FTS5。混合检索已用可预测向量离线验证，关键词检索不具备完整语义理解能力；向量部分当前线性扫描范围内的已存向量，适合本地资料规模。
- 出题与卡片使用最多 8 个检索块作为上下文；真实模型效果和生成数量仍依赖模型返回。测试模式按任务单固定生成两道题（请求 count 更小时截取），不代表真实生成能力。
- DeepSeek、Tavily、arXiv 和网页下载均以 FakeLLM/模拟 HTTP 响应完成离线验证，没有使用真实密钥调用外部服务；实际网络连通性、付费配额和模型下载条件未验证。未修改 `.env`。
- 简化 SM-2 按 Python `round` 执行任务单公式，包含其半数取偶舍入行为。
- 测试有一条第三方弃用警告：Starlette TestClient 使用 AnyIO 的 `BlockingPortal` 旧别名；测试通过，不影响当前功能。

### 验收结果

运行目录：`D:\Projects\study-agent\backend`。

```text
> ..\.venv\Scripts\python -m pytest -q
53 passed, 1 warning in 7.02s

> ..\.venv\Scripts\python -c "from app.main import app; print('import ok', len(app.routes))"
import ok 37

> ..\.venv\Scripts\python -m pip check
No broken requirements found.
```

测试覆盖文档增删改查、六类文件解析、失败落库、URL/arXiv 模拟导入、分块边界与重叠、索引同步、对话引用与范围、测验答案隐藏与评分、JSON 重试、伪造来源拒绝、简答半分、错题复习、卡片、来源删除、FTS/向量融合与降级、搜索契约、缺密钥错误、跨域、用户范围和 Windows SPA/API 隔离。所有业务测试使用临时 SQLite 和临时上传目录；HTTPX 真实网络传输在测试期间被禁止。

### 启动方式

先在仓库根 `.env` 填写 DeepSeek 密钥；联网搜索另需 Tavily 密钥，嵌入可保持 auto 或设为 off。然后执行：

```powershell
cd D:\Projects\study-agent\backend
..\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

访问 `http://127.0.0.1:8000/api/health`；若已有 `frontend/dist` 则同时托管前端页面。此次代码修改仅涉及 backend/ 与 tests/，按用户要求额外追加本文件并创建 .venv；未执行 git commit，未改动其他并行工作的文件。

## 语义检索（2026-11-03 追加）
- `services/embeddings.py` 增加固定缓存目录 `data/models`、`HF_ENDPOINT` 镜像支持。
- 依赖：`backend/requirements-embeddings.txt`（fastembed 0.9.1），`start.bat` 会尝试安装，失败不影响使用。
- 实测：BAAI/bge-small-zh-v1.5（512 维，经 hf-mirror 下载）→ /health 返回 hybrid → 6/6 块带向量 →
  同义改写提问（“退化成一条线”）能命中原文，未涉及主题会明确回答“资料中未找到”。

## Tavily 联网搜索（2026-11-03 实测通过）
- `/api/health` → `search.tavily_configured: true`。
- 真实搜索「二叉搜索树 时间复杂度」返回 3 条（维基百科 / OI Wiki / 百度百科）。
- 网页入库：`/api/documents/ingest-url` 抓取 OI Wiki 二叉搜索树页面 → 3762 字 → 7 个片段，
  自动归入「数据结构」学科，来源类型记为 `url`。
- 对新入库网页提问「AVL 树在什么情况下需要双旋？」→ 正确回答 LR/RL 双旋并带引用 [3]。
- 注意：单测仍用 TESTING=1 且强制清空 key，保证离线可跑（77 passed）。
