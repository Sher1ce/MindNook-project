# AI-learner 开发手册（环境 / 启动 / 测试 / 排障 / 提交）

> 读者：要在这台机器上**实际动手**的人。命令全部在本机验证过（2026-11-18），
> 未验证的标 **【待确认】**。
> 与其它文档的分工：架构与分层看 `docs/project-brain/ARCHITECTURE.md`，库表看 `DATABASE.md`，
> 目录归属看 `DIRECTORY_GUIDE.md`，第一次接手看 `AGENT_HANDOFF.md`，质量现状看 `ENGINEERING_QUALITY.md`。
> 本文只写"怎么做、做错怎么修"。
>
> **关于 `AGENTS.md`**：该文件正在迁移为平台无关版本，旧第 1–21 节原文归档于
> `docs/project-brain/_ARCHIVE_dsh-workflow-agents.md`；本文引 `AGENTS.md` §N 均指**旧编号**。

---

## 0. 一分钟速查

| 目的 | 命令（仓库根目录） |
|---|---|
| 一键起服务（Windows） | `start.bat` |
| 手动起后端 | `.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000` |
| 后端全量测试 | `cd backend` 后 `.venv\Scripts\python.exe -m pytest -q`（在 `backend/` 下才收得到 `../tests`） |
| 单文件/单用例 | `... -m pytest tests/test_exam_mode.py -q` / `... -m pytest tests/test_quiz.py -q -k reveal` |
| 前端开发 | `cd frontend` → `npm run dev`（默认 5173，`/api` 代理到 8000） |
| 前端构建 | `cd frontend` → `npm run build`（= `tsc --noEmit && vite build`） |
| 质量门禁（完整） | `.venv\Scripts\python.exe scripts/quality_gate.py` |
| 质量门禁（静态快跑） | `.venv\Scripts\python.exe scripts/quality_gate.py --fast` |
| 架构清点 | `.venv\Scripts\python.exe scripts/check_architecture.py` |
| 备份 | `.venv\Scripts\python.exe scripts/backup_restore.py backup` |
| 只读查库 | `sqlite3.connect('file:data/study.db?mode=ro', uri=True)` + `PRAGMA query_only=ON` |

---

## 1. 环境准备

### 1.1 实测版本

| 组件 | 实测 | 说明 |
|---|---|---|
| Python | **3.12.10**（根 `.venv`） | `start.bat:14` 的提示文案写"3.11+"，与实测环境不一致；**建议统一按 3.12 记录**，见 §8.5 |
| Node / npm | **v26.13.0 / 11.20.0** | `package.json` 未声明 `engines`，`.nvmrc` 也不存在；Vite 6 要求 Node 18+，**最低可接受版本【待确认】** |
| 虚拟环境 | 仓库根 `.venv`（**唯一**） | `scripts/quality_gate.py:174-179` 硬编码找 `.venv/Scripts/python.exe` 或 `.venv/bin/python`，找不到直接报错 |
| 数据库 | `data/study.db`（SQLite，WAL） | 2026-11-18 实测 20.6MB；另有 `data/study.db-wal` |

### 1.2 首次准备（不走 start.bat 的话）

```bat
cd /d D:\Projects\study-agent
python -m venv .venv
.venv\Scripts\python.exe -m pip install -U pip
.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
:: 可选：语义检索（约 50MB 包 + 首次下载 ~100MB 模型到 data/models/）
.venv\Scripts\python.exe -m pip install -r backend\requirements-embeddings.txt
copy .env.example .env
:: 编辑 .env，至少填 DEEPSEEK_API_KEY
```

`backend/requirements.txt` 全部**精确 pin**（fastapi 0.115.6 / sqlalchemy 2.0.36 / openai 1.59.3 /
pdfplumber 0.11.10 / rapidocr_onnxruntime 1.4.4 …）。**没有 lockfile**，换机器按 pin 复现即可。

### 1.3 `.env` 必须知道的键

| 键 | 缺省 | 不填的后果 |
|---|---|---|
| `DEEPSEEK_API_KEY` | 空 | 讲解/出题/判分/笔记全部不可用（抛 `LLMNotConfigured`，接口降级/报错） |
| `DEEPSEEK_BASE_URL` / `DEEPSEEK_MODEL` | `https://api.deepseek.com` / `deepseek-chat` | 一般不用改 |
| `TAVILY_API_KEY` | 空 | 联网搜索禁用（功能自动隐藏，不影响本地检索） |
| `EMBEDDINGS` | `auto` | `auto`=装了 fastembed 就混合检索，否则 FTS5；`off`=强制 FTS5 |
| `DATABASE_URL` | `sqlite:///./data/study.db` | 相对路径以**仓库根**解析（`config.py:50-59`） |
| `DEFAULT_USER_ID` | `local` | 单用户身份；**客户端不能自报** user_id |
| `ORCHESTRATOR_ENABLED` / `EXAM_MODE_ENABLED` / `PAPER_GUIDE_ENABLED` / `R7_PLAN_ENABLED` / `R7_COMPAT_PROJECTION` | 全 `false` | 打开新链路前先读对应设计文档；**默认关是有意的** |
| `TASK_TOKEN_SECRET` | 空（回落内置常量） | 仅多用户部署才必须配 |

前端另有 `frontend/.env`（`VITE_R7_PLAN_ENABLED`、`VITE_API_PROXY_TARGET`），与后端 `.env` 是两套。

---

## 2. 启动

### 2.1 `start.bat` 做了什么（`start.bat:1-88`）

1. `chcp 65001` 切 UTF-8；`cd /d "%~dp0"` 定位仓库根。
2. 检查 `python` 在 PATH；没有 `.venv` 就创建。
3. 探测 `import fastapi` 失败才装依赖（先清华镜像，失败回落默认源）。
4. 可选：探 `import fastembed`，缺则安装。
5. **只有在 `frontend\dist\index.html` 不存在时**才构建前端（先 `npm install`，镜像失败回落）。
6. `.env` 不存在则从 `.env.example` 复制并 `notepad` 打开。
7. 3 秒后自动开浏览器；前台跑 `uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000`；Ctrl+C 停止。

### 2.2 手动启动（推荐给开发）

```bat
cd /d D:\Projects\study-agent
.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

- `--app-dir backend` 不能省：`pytest.ini`、`app` 包、相对导入都按这个根算。
- 启动时会跑 `init_db()`：`create_all` + 幂等 `ALTER TABLE` + FTS5 建表 + 性能索引。**老库升级就在这里发生**。
- 健康检查：`GET http://127.0.0.1:8000/api/health`；接口文档：`/docs`、`/openapi.json`。
- **不要擅自重启 8000**：别的 agent/验收可能正指着它（并行冲突与门禁独占规则，旧 `AGENTS.md` §四、§12）。

### 2.3 前端产物与后端的关系

生产模式下 FastAPI 直接托管 `frontend/dist`。**改前端不 build 就等于没改**。
判断是否过期：`ls frontend/dist/assets` 的 mtime 与源码 mtime 对比，或直接 `npm run build` 重出。

---

## 3. 前端开发与构建

```bat
cd frontend
npm install                    :: 首次；公司网络慢可加 --registry=https://registry.npmmirror.com
npm run dev                    :: Vite dev server
npm run build                  :: tsc --noEmit && vite build → frontend/dist
npm run preview                :: 本地预览 dist（仍需后端在 8000 提供 /api）
```

- **`/api` 代理**：`vite.config.ts:88-90` 把 `/api` 转到 `VITE_API_PROXY_TARGET`，默认
  `http://127.0.0.1:8000`。要指向副本实例（8011/8012 冒烟）就改这个变量，别改代码。
- **build 会先跑类型检查**：`tsc --noEmit` 失败即整个 build 失败，这与门禁第 3 步是同一件事。
- **build 会生成 Service Worker**：`vite.config.ts` 的 `offlineShell` 插件在 `closeBundle` 阶段
  把 dist 下**所有**文件写成预缓存清单。副作用：dist 里资源越多，首次安装 SW 下载越多
  （审计实测 102 文件 / 3.17MB，含 mermaid 与 60 个 KaTeX 字体）。
- 路由是懒加载的（dist 里每页一个 chunk），主包约 900KB（`assets/index-*.js`）。
- **没有前端单测框架**（`package.json` 无 `test` script、无 vitest/jest）；测试写在 `tests/*.cjs`，见 §4.3。

---

## 4. 测试命令

### 4.1 后端 pytest（118 个 `test_*.py` / 3004 用例）

```bat
:: 全量（必须在 backend/ 下跑，pytest.ini 的 testpaths=../tests）
cd /d D:\Projects\study-agent\backend
..\.venv\Scripts\python.exe -m pytest -q

:: 定向：单文件 / 单类 / 关键字
..\.venv\Scripts\python.exe -m pytest tests/test_exam_mode.py -q
..\.venv\Scripts\python.exe -m pytest tests/test_quiz.py -q -k "reveal or answer_key"
..\.venv\Scripts\python.exe -m pytest tests/test_r7_plan.py tests/test_due_service.py -q

:: 并行（xdist 已装）：门禁默认半核，手工可指定
..\.venv\Scripts\python.exe -m pytest -q -n 4
```

注意：
- **全量约 291s**（4 workers）；无 xdist 时 560s+。跑之前确认没有别的重任务（OCR/build/别人在跑测试）。
- 用例自带 `conftest.py`：内存库、禁真实网络、清空 API key、`lazy_curation` 串行化治理队列。
  所以"测试绿"**不代表**迁移/备份/并发写被验证过（见 `ENGINEERING_QUALITY.md` §2.1）。
- 报告口径：写"X passed / Y failed / 耗时 / 命令"；**不要**把定向结果说成全量。

### 4.2 需要真实进程的验收

- 真机链路：`scripts/acceptance_e2e.py`、`tests/mobile_a11y_audit.py`（打 `--base-url`，可指定 8011/8012）。
- 副本实例：复制 `data/study.db` 到临时目录，用 `DATABASE_URL=sqlite:///<tmp>/study.db` +
  `--port 8011` 起第二个进程；**不要拿 8000 上的真实库做破坏性验证**。

### 4.3 前端断言脚本（37 个 `.cjs`）

```bat
:: 纯逻辑/静态断言（不需要浏览器）
node tests/frontend_courses.cjs

:: 浏览器脚本：先 build，再传 playwright 模块路径（本机未内置 playwright）
cd frontend && npm run build && cd ..
node tests/frontend_exam_mode_browser.cjs <playwright模块路径>
```

- 脚本约定（见 `tests/frontend_f2_visualization_browser.cjs:1-3`）：**不碰 8000**，用 mock 的离线 API；
  产物落 `tests/artifacts/<批次>/`，用完即证据。
- 这些脚本**不在 pytest、不在门禁里**，漏跑没人提醒；做前端批次时把对应脚本列进验收清单。
- 缺 playwright 时的正确做法：**标记"未验"**，不要临时联网装包掩盖前置缺口（F2 裁决 §14 同口径）。

---

## 5. 质量门禁用法

```bat
:: 完整（含 pytest）：发版/批次收口唯一有效形态
.venv\Scripts\python.exe scripts\quality_gate.py

:: 静态快跑：Ruff + ESLint(SKIP) + tsc + 行数 + 架构，跳过 pytest
.venv\Scripts\python.exe scripts\quality_gate.py --fast

:: 只跳 pytest，其余同完整（与 --fast 等价的可读别名）
.venv\Scripts\python.exe scripts\quality_gate.py --no-tests

:: 单独跑某一项
.venv\Scripts\python.exe scripts\check_architecture.py
```

- **退出码**：0=PASS（允许 SKIP/WARN）、1=FAIL、2=参数错。单步失败不短路，最后汇总 `Failures:` 行。
- **前置**：根 `.venv` 存在；`frontend/node_modules/typescript` 存在（否则 tsc 直接 FAIL，不会自动装）；
  `npx` 在 PATH；Ruff 缺失会被自动 `pip install ruff`。
- **`--fast` 不是验收**：它跳过 pytest 但仍 exit 0。STATUS 里写"gate PASS"时必须注明是全量还是 fast
  （`ENGINEERING_QUALITY.md` §3 G5）。
- **独占窗口**：跑全量前停子代理/Codex/构建/OCR，`git status` 无进行中改动；CPU 不得持续 >85%
  （CPU 与并发纪律，旧 `AGENTS.md` §11-§13）。可用 `QG_PYTEST_WORKERS=2` 降载。
- **留档用 UTF-8**：PowerShell 的 `Tee-Object` 产出 UTF-16LE，`grep`/脚本读不了。用
  `... 2>&1 | Out-File -Encoding utf8 docs/audit/gate.log`，或直接用 bash 重定向。

---

## 6. 数据库操作

### 6.1 只读查询（默认姿势）

```bat
.venv\Scripts\python.exe -c "import sqlite3;c=sqlite3.connect('file:data/study.db?mode=ro',uri=True);c.execute('PRAGMA query_only=ON');print(c.execute('select count(*) from documents').fetchone())"
```

- **服务运行中也能读**（WAL 允许并发读），但**不要**在服务运行时做写操作或 restore。
- 常用对账 SQL 见 `docs/project-brain/DATABASE.md` §9，不要在这里另造一套。
- 看执行计划：`EXPLAIN QUERY PLAN SELECT ...`，确认走没走索引（`_REQUIRED_INDEXES` 在 `db.py:64-76`）。

### 6.2 备份 / 恢复

```bat
.venv\Scripts\python.exe scripts\backup_restore.py backup
.venv\Scripts\python.exe scripts\backup_restore.py list --verify
.venv\Scripts\python.exe scripts\backup_restore.py restore --zip data\backups\backup-20261108-001500.zip
```

- 备份用 **sqlite3 backup API + 只读连接**（含 WAL 一致快照），服务在跑也能备份；产物在 `data/backups/`。
- restore 会先自动备份当前状态，解压后按 manifest 校验大小与 SHA-256，再把旧 `uploads` 移到
  `data/backups/.restore-old-<时间>/`（不销毁）。
- 恢复前**先停后端**（文件占用），恢复后重启并 `GET /api/health`。
- 服务内还有 `/api/data/backups`、`/api/data/export|import`（zip 含 manifest + DB 快照 + uploads + config，
  **排除密钥**）；导入会先自动备份，失败回滚。

### 6.3 迁移惯例（没有 Alembic）

**加一列**：在 `backend/app/db.py:189-245` 的清单里追加 `(表, 列, 定义)`，靠启动期幂等 `ALTER TABLE`
生效；必须可重复执行，不能假设表为空。
**加一张表**：在 `backend/app/models/` 的域文件里定义，由 `create_all` 建；索引在 `init_db` 末尾
`CREATE INDEX IF NOT EXISTS` 补。**新增/删除 router、service 必须同步 `docs/ARCHITECTURE.md`**。
**离线脚本**：放 `backend/scripts/`（如 `migrate_exam_mode.py`、`close_expired_attempts.py`），
**默认 dry-run**，`--apply` 才写；有不可逆风险的要拒绝有损回滚。

**数据改写硬规则**（数据迁移硬规则，旧 `AGENTS.md` §21，源自清洗误删 ε/− 事故）：
1. 默认 dry-run，输出「条数变化 + 字符变化 + 3 条样例前后对比」；
2. 人工比对样例，确认只删该删的；
3. 内容型变换加**语义守恒断言**（数学 token 数、句数、引用可溯源）；
4. 通过后 `--apply`，apply 后抽查 3 份真实数据；
5. 脚本支持 `--reset` 或可重算，避免半坏状态无法回滚。

**动手前先备份**（§6.2）。测试用内存库，**迁移与并发在实际启动时才第一次被验证**。

---

## 7. 调试技巧

### 7.1 日志都在哪

| 位置 | 内容 | 备注 |
|---|---|---|
| uvicorn 控制台 | 应用运行日志、异常栈 | `main.py:157-160` 有兜底 handler，未预期异常会 `logger.exception` |
| `logs/` | 历史 Codex 任务日志（`codex_T01.log` 等） | 仅 `*.log` 被 gitignore，`.txt/.json` 会出现在 `git status` |
| `data/pipeline/*.log` | 自动工作流日志（`auto-<task>.log`、`auto2-*.log`） | 配套 `*.done` / **`*.failed`** 标记；`.failed` 存在 = 需人接管（旧 `AGENTS.md` §10） |
| `data/pipeline/auto*-status.json` | 工作流状态机 | 排查"卡在哪一步"先看这里 |
| `tests/artifacts/<批次>/` | 验收证据（截图、JSON 断言、pytest 日志） | 只增不改；行数扫描已排除 |
| `docs/audit/*.txt|.log`、`backend/*.log` | 历史门禁日志 | **多为 UTF-16LE**，见 §8.2 |
| 数据库 `audit` 类表 | `document_versions`、`curation_jobs`、`archive_jobs`、`idempotent_requests` | 复盘"谁改了什么"比日志更可靠 |

- **日志覆盖率很低**：全后端只有 **71 条** `logger.*`、**33/175** 个模块有 logger（2026-11-18 实测），
  306 处 `except` 中仍有大量"吞了不说"。所以排障优先顺序是：**接口响应 → DB 行 → 少量日志**。
- 临时加 `print`/`logger.debug` 可以，但**不要提交**；需要长期可观测就在关键路径补 `logger.warning(exc_info=True)` 并配 caplog 测试（R8 的做法）。

### 7.2 前后端联调

- 前端 `npm run dev` 时走 Vite 代理；后端报错直接看浏览器 Network 面板的响应体
  （错误统一形如 `{"detail": "..."}`，B2 之后也可能是 `{"detail":{"code","message"}}`）。
- **SSE/流式**（聊天、课程 tutor）：断了先看是否 404/501（前端有 `StreamUnsupportedError` 回退），
  再看服务端是否在流开始前抛错。
- `409` 要先分清来源：考试守卫 `EXAM_ACTIVE`、乐观锁冲突、旧结构迁移冲突——看 `detail` 文本，别猜。
- `503` + `Retry-After: 2` 是 SQLite 忙（`db.py:374-378`），不是代码 bug；重试或减少并发写。

### 7.3 只读复现用户的库状态

改 bug 前先确认数据长什么样：

```sql
-- 某知识点为什么是这一档：看证据而不是看状态列
SELECT source, correct, independent, used_hint, used_answer, created_at
FROM knowledge_evidence WHERE knowledge_point_id='<id>' ORDER BY created_at;
```

判定规则在 `services/knowledge_evidence.py:35-56`，可以拿这几行**手工复算**，与库里状态对不上就是 bug。

---

## 8. 常见故障排查

### 8.1 端口 8000 被占用

```bat
netstat -ano | findstr :8000
tasklist /FI "PID eq <PID>"
```

- 先判断是不是**本项目**的 uvicorn（看命令行含 `--app-dir backend`），是就复用，别杀。
- 需要并存：`--port 8011` + 独立 `DATABASE_URL`（副本库）。
- 杀进程前看父子关系与命令行（旧 `AGENTS.md` §11"清理进程守则"），**禁止按 CPU 占用盲杀**。

### 8.2 中文乱码 / 编码

| 现象 | 原因 | 处理 |
|---|---|---|
| bat 里中文变问号 | 控制台代码页不是 UTF-8 | `start.bat` 首行已 `chcp 65001`；自己写的脚本照抄 |
| Python 输出乱码 | stdout 编码 | 门禁内部已设 `PYTHONUTF8=1` 并 `reconfigure(encoding="utf-8")`；自写脚本照做 |
| `grep` 读不到门禁日志 | PowerShell `Tee-Object` 产出 **UTF-16LE** | 用 `Out-File -Encoding utf8` 重定向；或转码后归档 |
| `.env` 里中文变乱码 | notepad 存成 ANSI/GBK | 用 UTF-8（无 BOM）保存；`pydantic-settings` 按 `env_file_encoding="utf-8"` 读 |
| 前端显示 `□` / 缺字 | 资料原文含未识别字形 | 属数据问题，清洗层会把它转 `⟦?⟧` 并计入 `clean_stats.unknown_glyphs` |

### 8.3 pytest 超时 / 卡住 / 越跑越慢

1. 确认没有别人在跑重任务（`Get-CimInstance Win32_Process -Filter "name='python.exe'"`）。并发写会让
   测试互相污染并 flake。
2. 降并发：`-n 2` 或 `QG_PYTEST_WORKERS=2`；CPU 持续 >85% 就停。
3. 定位慢文件：`-q --durations=10`；只想跑失败：`--lf`（pytest 缓存）。
4. 卡死时先看是不是**网络/LLM**：`conftest.py` 已禁真实 httpx，但仍可能有线程池/队列等待；
   用 `-x -k <可疑用例>` 二分。
5. 超时就杀**整棵进程树**（`taskkill /PID <pid> /T /F`），只杀父进程会留下 worker。

### 8.4 门禁红，但不知道红在哪

| 报错片段 | 含义 | 修法 |
|---|---|---|
| `UNREGISTERED <path>: N lines` | 新文件 >600 行且没登记 | 拆分，或在 `QUALITY-EXEMPTIONS.md` 登记（基线=当前行数、写责任人与复核日） |
| `GROWTH <path>: N > ceiling M` | 已登记文件又长胖了 | 拆分，或先降到 ≤M；**不得抬上限** |
| `EXPIRED <path>: owner=…, review=…` | 豁免到期 | 要么拆，要么按流程复核续期并留理由 |
| `STALE/OUT-OF-SCOPE exemption` / `Remove completed exemption` | 登记的文件没了或已 ≤600 行 | 删掉该行 |
| `Unmapped module:` / `Unregistered APIRouter:` / `Duplicate router registration` | 架构清点漂移 | 改 `docs/ARCHITECTURE.md` 机器读取区，再跑 `check_architecture.py` |
| `Local TypeScript is missing` | 没装前端依赖 | `cd frontend && npm install` |
| `npx is missing from PATH` | Node 没装/没进 PATH | 装 Node LTS 后重开终端 |

### 8.5 其它常见症状

| 症状 | 原因 | 处理 |
|---|---|---|
| 生成类接口全报错/降级 | `.env` 缺 `DEEPSEEK_API_KEY` | 补 key 后**重启进程**（`get_settings` 有 `lru_cache`） |
| 启动即失败，栈里有 `ALTER TABLE` / `subjects` | 结构迁移失败（`subjects.category_id` 是唯一"失败即阻断启动"的特例） | 先备份库，看 `db.py:264-273` 的具体列；不要注释掉迁移绕过 |
| 前端页面 404 / 白屏 | `dist` 过期或未构建 | `cd frontend && npm run build`，硬刷新（SW 可能缓存旧版） |
| 页面卡在旧版本 | Service Worker 预缓存 | DevTools → Application → Service Workers → Unregister，再刷新 |
| `409 EXAM_ACTIVE` 到处出现 | 有未结束的小测验（守卫按用户保守拦截） | 结束/交卷那场考试，或按 §6.3 的 dry-run 脚本处理超时卷 |
| `database is locked` 异常 | 并发写 | 重试；避免同时跑批量导入 + 测试 + 门禁 |
| 测试绿但真机报错 | 测试用内存库 + stub | 用副本库（8011）跑真实链路，别用 8000 真实库做破坏性验证 |

---

## 9. 提交规范

### 9.1 顺序（不可颠倒）

1. **实现 + 自测**（定向测试、必要的前端脚本、真实链路）。
2. **门禁**：`scripts/quality_gate.py` 全量；记录命令、结果、耗时、用例数。
3. **独立审查**：实现者不自签；Lead 按五项清单审（需求符合 / 架构边界 / 异常覆盖 / 测试是否真验证 /
   是否引入技术债），最终验收签字权归 PO（独立审查与验收分离，旧 `AGENTS.md` §17-§18）。
4. **台账**：批次收口时往 `docs/ops/task-ledger.jsonl` 追加一行，字段见现有行：
   `date / task / level / owner / hours / rework / tests / gate / codex_exec / note`。
5. **留档**：更新 `docs/STATUS.md`；跨日暂停写 `docs/checkpoints/YYYY-MM-DD-*.md`（含"已停止的任务 /
   工作区状态 / 恢复步骤"）；发版写开发日志。

### 9.2 提交信息与分支

- 仓库当前**只有 `master` 一个分支、无 tag**（`git branch -a`、`git tag` 实测为空）。
- 提交信息格式（历史 25 条一致）：`type(scope): 中文摘要；关键事实`
  `type` ∈ `feat|fix|docs|test|chore|refactor`；`scope` 用批次号或模块（`Q1`、`Q9`、`P1`、`reindex`）。
  正文常带**测试数**与**已知限制**，便于以后追溯。示例：
  `feat(Q1后端): 单词目标计划——5表…；134 测试`。
- 历史上出现过 **WIP 混合提交**（`e52ebe4` 含四路半成品、未过门禁），恢复时必须"先跑全量再决定"
  （`docs/checkpoints/2026-11-12-2350-pause.md`）。**不要重复这种提交**。

### 9.3 禁止事项（每条都有代价先例）

| 禁止 | 原因 |
|---|---|
| 未经授权 `git commit` | 大多数批次明确"不提交"；提交权在 Lead/PO |
| 擅自重启 8000 | 会打断别人的验收/长任务（旧 `AGENTS.md` §四） |
| 为过门禁**抬高行数上限**或删空行糊弄 | `QUALITY-EXEMPTIONS.md` 明令禁止；会掩盖真实复杂度 |
| 全库格式化 / 顺手重排 | S0 治理只约束新增改动（旧 `AGENTS.md` §9） |
| 直接改生产库、跳过 dry-run | 清洗事故的教训（数据迁移硬规则，旧 `AGENTS.md` §21） |
| 把"已实现"写成"已上线" | 五个功能开关默认 false，见 §1.3 |
| 用测试数冒充覆盖率 | 无 `--cov`，覆盖率未知（`ENGINEERING_QUALITY.md` §2.1） |

### 9.4 发版前最低检查

对照 `docs/RELEASE-CRITERIA.md` 勾选；至少确认：全量门禁 PASS（非 fast）、架构 0 errors、
豁免表无到期/无增长、STATUS 与 README 的数字与实测一致（**当前 README 仍写 2454 passed，实测 3004**）、
默认关闭的开关在发版说明里逐项写明。

---

## 10. 需要澄清的历史口径（避免照抄旧文档）

1. `start.bat` 提示"Python 3.11+"，实测 venv 为 **3.12.10**——按 3.12 记录。
2. `README.md` 的"全量 2454 passed / 140 秒"是 Beta 1.22 基线；现在 **3004 用例 / 约 291 秒**。
3. `QUALITY-EXEMPTIONS.md` 开头只列 5 项门禁，**未提架构检查**（已接入，见 §5）。
4. `main.py` 里 `version="Beta 1.22"`，而 `docs/AI-learner-Beta1.23-开发日志.md` 标"进行中，未发版"——
   两者不矛盾，但别把 1.23 当已发布；另「任意层级分类」实际有 `CATEGORY_MAX_DEPTH=12` 上限（`config.py:34`）。
