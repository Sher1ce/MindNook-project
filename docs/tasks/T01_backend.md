# T01 —— 后端实现任务单（Codex 执行）

你是执行者，规格已定死。**只写 `backend/` 和 `tests/` 下的文件**，不要动 `frontend/`、`docs/`、`.env`、`start.bat`。
严格遵守 `docs/API.md`（接口契约）与本文档。不要提交 git，不要改 git 历史。

## 0. 环境

```bat
cd D:\Projects\study-agent
python -m venv .venv
.venv\Scripts\python -m pip install -U pip -i https://pypi.tuna.tsinghua.edu.cn/simple
.venv\Scripts\python -m pip install -r backend\requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
```
若依赖版本装不上，允许就近选可用版本，但**必须回写 `backend/requirements.txt`**，并记录原因到 `docs/DEVNOTES.md`（追加，不覆盖）。
`numpy` 未在 requirements 中，请追加 `numpy==2.2.1`（用于余弦相似度）。

## 1. 目录结构（必须一致）

```
backend/
  requirements.txt
  app/
    __init__.py
    main.py            # FastAPI 实例、CORS、静态托管、路由注册、启动建表
    config.py          # pydantic-settings 读 .env
    db.py              # engine/SessionLocal/Base、init_db()、get_db 依赖
    models.py          # SQLAlchemy 2.0 ORM
    schemas.py         # Pydantic 请求/响应模型（与 API.md 字段逐一对齐）
    llm.py             # DeepSeek 客户端 + FakeLLM + get_llm()
    router_documents.py
    router_chat.py
    router_quizzes.py
    router_review.py
    router_cards.py
    router_search.py
    router_system.py   # /health /stats
    services/
      __init__.py
      parsing.py       # pdf/docx/md/txt/html 解析 -> list[ParsedPage(text, locator)]
      chunking.py      # 分块
      retrieval.py     # FTS5 + 向量 + RRF 融合
      embeddings.py    # 可选 fastembed 封装
      prompts.py       # 所有提示词集中在此
      quiz.py          # 出题/判分
      srs.py           # SM-2 简化调度
      websearch.py     # Tavily
      arxiv.py         # arXiv Atom 解析
tests/
  conftest.py
  test_documents.py
  test_chat.py
  test_quizzes.py
  test_review.py
  test_search.py
```

## 2. 配置（config.py）

从仓库根 `.env` 读取（`env_file=".env"`，路径用 `Path(__file__).resolve().parents[2]`）。字段：
`deepseek_api_key: str = ""`、`deepseek_base_url`、`deepseek_model="deepseek-chat"`、`tavily_api_key=""`、
`embeddings="auto"`、`embedding_model`、`host="127.0.0.1"`、`port=8000`、`database_url="sqlite:///./data/study.db"`、`default_user_id="local"`。
数据库 URL 为相对路径时，以**仓库根**为基准解析成绝对路径，并确保目录存在。

## 3. 数据库（models.py，SQLAlchemy 2.0 风格，全部表带 user_id）

- `users`: id(str PK), created_at
- `documents`: id(str PK), user_id, title, filename(nullable), source_type, source_url(nullable), file_path(nullable), tags(JSON), status, char_count(int), error(nullable), created_at, updated_at
- `chunks`: id(str PK), document_id(FK, index), ordinal(int), text, heading(nullable), locator(nullable), embedding(LargeBinary nullable), created_at
- `chunk_fts`: FTS5 虚拟表 `fts5(text, heading, locator, chunk_id UNINDEXED, document_id UNINDEXED, tokenize='trigram')`；随 chunks 同增同删（在代码里维护，不用触发器）
- `chat_sessions`: id, user_id, title, document_ids(JSON), created_at, updated_at
- `chat_messages`: id, session_id(FK index), role, content, citations(JSON), created_at
- `quizzes`: id, user_id, title, document_ids(JSON), created_at
- `questions`: id, quiz_id(FK index), ordinal, type, stem, options(JSON), answer, explanation, source_document_id(nullable), source_quote(nullable)
- `quiz_attempts`: id, quiz_id, user_id, score, submitted_at
- `review_items`: id, user_id, question_id(unique), document_id(nullable), wrong_count, interval_days(float, default 1), ease(float, default 2.5), due_at(datetime), last_reviewed_at(nullable), status, created_at
- `cards`: id, user_id, front, back, tags(JSON), source_document_id(nullable), source_quote(nullable), created_at

`init_db()` 里额外 `CREATE VIRTUAL TABLE IF NOT EXISTS chunk_fts USING fts5(...)`。SQLite 打开 `check_same_thread=False`，并 `PRAGMA journal_mode=WAL`、`PRAGMA foreign_keys=ON`。

## 4. 解析（services/parsing.py）

`parse_file(path: Path, source_type: str) -> list[ParsedPage]`，`ParsedPage(text, locator)`：
- pdf：pypdf 逐页 `extract_text()`，`locator=f"p.{n}"`；空页跳过；总文本 < 50 字 → 抛 `ParseError("可能是扫描版 PDF，未提取到文字")`
- docx：python-docx 段落，每 ~30 段一页，`locator=f"第{n}段起"`
- md/txt：按 `\n\n` 分页，`locator=f"第{n}段"`
- html/url：trafilatura `extract()`，拿不到正文时退 `BeautifulSoup.get_text()`；`locator="正文"`
- 全角空格、连续空行要清洗。

写库前把文件存到 `data/uploads/{document_id}{suffix}`（`file_path` 记录相对路径）。

## 5. 分块（chunking.py）

`chunk_pages(pages) -> list[Chunk(text, heading, locator, ordinal)]`：
目标 **600 字**、上限 900、下限 120；段落边界优先；相邻块重叠 **80 字**；
识别 Markdown/中文标题行（`#`、`第X章`、`一、`）作为 `heading`；`locator` 继承页面的并追加 `#k`。
ordinal 全局递增。中英文标点都算句子边界。

## 6. 检索（retrieval.py + embeddings.py）

- FTS5 查询：把用户问题去掉标点后按空白切词；长度 < 3 的查询退化为 `LIKE '%q%'`。取 top 30，bm25 升序转分数。
- 向量：`embeddings.is_available()` 为真时，对 query 求向量，对候选 chunk 的 `embedding` blob（float32）算余弦，取 top 30。
- 融合：Reciprocal Rank Fusion，`k=60`，返回 top `k=8` 的 chunk（含 document 标题）。
- 嵌入不可用时只用 FTS5，不得报错。
- `embeddings.py`：import fastembed 失败、模型下载失败、`EMBEDDINGS=off` → `is_available()` 返回 False 且**不抛异常**；首次使用失败后写模块级标记，避免反复重试卡住。

## 7. LLM（llm.py）

- `LLMClient`：`openai.OpenAI(base_url=..., api_key=...)`，`chat(messages, json_mode=False, temperature=0.3, max_tokens=2000)`，超时 60s，失败重试 2 次（指数退避 1s/3s），最终失败抛 `LLMError`。
- `FakeLLM`：读 `os.environ["TESTING"]=="1"` 时由 `get_llm()` 返回；返回**可预测**的固定结构（供测试断言），聊天返回"（测试模式）根据资料…[1]"，出题返回 2 道题 JSON，判分返回 JSON。
- 未配置 Key 且非测试模式：`get_llm()` 抛 `LLMNotConfigured`，路由捕获后返回 **503** + 中文提示（"未配置 DEEPSEEK_API_KEY，请在 .env 中填写后重启"）。
- 所有提示词放 `services/prompts.py`，中文，明确要求引用编号与"资料中没有就说没有"。

## 8. 业务要点

- 上传/文本/URL/arXiv 入库：解析 → 分块 → 写入 → 建 FTS → （可用则）算 embedding；`status` 失败也要落库并记录 `error`。
- 对话：先检索（session.document_ids 或请求里的 document_ids 过滤；为空则全库）→ 拼上下文（每块带 `[n] 文档名 位置`）→ 调 LLM → 解析正文中的 `[n]` 生成 citations（只保留真实存在的编号）。
- 出题：要求 LLM 返回严格 JSON 数组；解析失败时重试一次；仍失败抛 502。题目必须带 `source_quote`。
- 判分：选择题/判断题直接比对（`answer` 大小写/空格容错）；简答调 LLM 判"对/半对/错"并给反馈，简答不计入 wrong_answers 的 `correct_answer` 覆盖。
- 错题写入：同一 `question_id` upsert，`wrong_count+1`、`interval_days=1`、`due_at=now+1d`。
- 联网：Tavily `POST https://api.tavily.com/search`，body `{"api_key":..., "query":..., "max_results":..., "search_depth":"basic"}`；超时 20s。
- arXiv：`http://export.arxiv.org/api/query?search_query=all:{q}&start=0&max_results=n`，用 `xml.etree` 解析 Atom。

## 9. main.py

- CORS 允许 `http://localhost:5173` 与 `http://127.0.0.1:5173`。
- 启动时 `init_db()`；若 `frontend/dist` 存在，挂在 `/`（`StaticFiles(html=True)`），并给 SPA fallback 到 `index.html`（排除 `/api` 前缀）。
- `uvicorn app.main:app` 从 `backend` 目录启动；`app` 包内用相对导入。

## 10. 测试（必须全绿，且**不联网**）

`tests/conftest.py`：设 `TESTING=1`、临时 sqlite（`tmp_path`）、`TestClient`。覆盖：
1. 文本入库 → 分块数 > 0 → `/documents` 能查到
2. 上传一个内存生成的 txt/md → status ready
3. 建会话 → 发消息 → assistant 消息含 citations（FakeLLM 保证）
4. 出题 → 返回题目且**不含 answer 字段** → 提交全对 → score=100
5. 提交错题 → 错题本出现该题 → attempt 答对推进 due_at
6. 未配置 Tavily → `/search/web` 返回 503
7. `/health` 结构正确

验收命令（必须自己跑通并把结果贴给我）：
```bat
cd D:\Projects\study-agent\backend
..\.venv\Scripts\python -m pytest -q
```
再加一次冒烟：
```bat
..\.venv\Scripts\python -c "from app.main import app; print('import ok', len(app.routes))"
```

## 11. 交付要求

- 全部中文注释与中文错误提示；代码风格一致，`ruff` 可不跑但不得有明显 pep8 灾难。
- 完成后在 `docs/DEVNOTES.md` 写：已实现清单、未实现/已知限制、测试结果、启动方式。
- 不要写 `README.md`（Lead 负责）。
