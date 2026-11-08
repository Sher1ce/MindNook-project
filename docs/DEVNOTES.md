
## 2026-11-08：T39 今日名言（后端 + 语料库）

### 数据模型与迁移

- 仅改动 `backend/`、`tests/` 与本文件；未改动 `frontend/`，未重启 8000 端口服务，未执行 git commit。
- 新增表 `daily_quotes`：`id`、`text`（长文本）、`author`、`source`、`category`（inspiration/reflection）、`tags`（JSON，可空）、`active`（默认 true）、`created_at`。`text` 建唯一索引，`category` 建普通索引。
- 新增表 `quote_favorites`：`user_id + quote_id` 复合主键、`created_at`，`quote_id` 外键 `ON DELETE CASCADE`。
- 新增表 `quote_preferences`：`user_id` 主键、`quote_categories`（默认 all）、`quote_enabled`（默认 true）、`updated_at`。偏好单独存放，避免改动既有 `profiles` 契约。
- 三张新表由启动时 `Base.metadata.create_all` 幂等建立，`text` 唯一约束防止并发或重复灌入；`db.init_db` 在用户初始化后调用 `seed_quotes`，以单条 `INSERT ... ON CONFLICT(text) DO NOTHING` 批量补齐缺失文本，重复启动不重复插入、不覆盖已有收藏。

### 语料库

- `backend/app/data/quotes_seed.py` 内置 120 条，`inspiration` 65 条、`reflection` 55 条，均为可直接核实的公有领域来源：周易、论语、道德经、庄子、孟子、荀子、礼记、左传、屈原、唐诗宋词、古文观止篇目，以及 1936 年前去世的鲁迅、李大钊、梁启超、谭嗣同、严复、王国维等。
- 全部条目包含原文、作者、来源（书名/篇名，如《论语·学而》）和类别；原文最长 25 字，满足 1–2 句且 ≤40 字；同一原文不跨类别重复。未收录网络流传但出处存疑的句子，运行时不抓取网络。
- 语料 ID 由原文 SHA-256 派生（`dq-` + 20 位十六进制），不同数据库重建后候选顺序与今日结果保持一致；去重仍以 `text` 为准。

### 接口契约

- `GET /api/quotes/today?category=inspiration|reflection|all`：按 `(user_id, 北京时间自然日, 类别)` 的 SHA-256 取模确定性挑选，返回 `{date, quote, favorite}`。同一天同一用户同一类别稳定，跨天换索引；`category` 省略时使用偏好中的 `quote_categories`，显式参数覆盖偏好。偏好关闭时返回 `quote:null`、`favorite:false`，不报错。非法类别 422。
- `GET /api/quotes/{id}`：返回名言详情并附带 `favorite`；不存在或已停用返回 404。
- `POST /api/quotes/{id}/favorite`、`DELETE /api/quotes/{id}/favorite`：幂等收藏/取消，返回 `{quote_id, favorite}`；不存在或已停用 404。
- `GET /api/quotes/favorites`：按收藏时间倒序返回当前用户的有效收藏数组，停用名言自动隐藏。
- `GET/PUT /api/quotes/preferences`：读取不写库，未保存时返回默认 `{quote_categories:"all",quote_enabled:true}`；PUT 支持部分更新（仅 `quote_categories`、`quote_enabled`），未知字段与非法值 422。
- 今日挑选与收藏均按 `default_user_id` 隔离；`all` 类别使用全部有效语料，不先抽类别。

### 验证

- 新增 `tests/test_quotes.py` 共 14 项：语料两类条数与字段合法性、重复 `init_db` 幂等、同日稳定、跨日变化、类别过滤与非法参数、偏好默认/部分更新/关闭、收藏/重复收藏/取消/列表、详情、未知 ID 404、用户隔离（收藏与偏好）、停用名言隐藏、空候选池。
- 从仓库根执行 `.venv/Scripts/python.exe -m pytest tests/test_quotes.py -q --tb=short`，14 passed。
- 从仓库根执行 `.venv/Scripts/python.exe -m pytest -q --tb=short`，**1398 passed**，1 warning（原有 Starlette TestClient AnyIO 弃用别名），274.59 秒，包含原有 1384 项与新增 14 项。`git diff --check` 通过。
- 未验收：真实 8000 端口服务的端到端请求、前端展示与收藏交互（本轮明确不改前端）；语料出处已逐条人工核对常用版本，但未做版本校勘。

## 2026-11-08：T35 单词例句与音标（后端）

### 实现范围

- 仅改动 `backend/`、`tests/` 与本文件；未改动 `frontend/`，未重启 8000 端口服务，未执行 git commit。
- `UserWord`（表 `user_words`）新增 `phonetic_uk`、`phonetic_us`（`String(200)`，默认空串）与 `examples`（JSON，默认空数组）。
- 新增表 `word_example_cache`（复合主键 `user_id + word`，`examples JSON`、`updated_at`），缓存未加入生词本的查词例句，按用户隔离，不因生成自动入本。
- 启动迁移沿用 `db.init_db` 幂等 ALTER：为 `user_words` 补 `phonetic_uk`、`phonetic_us`、`examples`；`word_example_cache` 由 `create_all` 幂等建表，旧记录回填空值，不丢复习数据。

### 接口契约

- `GET /api/words/{id}`：返回 `WordDetailOut`（word/phonetic/phonetic_uk/phonetic_us/pos/translation/definition/levels/in_wordbook/examples），缺失音标为空串、例句为空数组；只读，绝不调用 LLM。
- `POST /api/words/{id}/examples`：请求体仅 `{}` 或 `{"regenerate":true}`（未知字段 422）。无缓存时按 `WORD_EXAMPLES` 提示词生成恰好 2 条原创双语句（校验 JSON/长度/去重），写入缓存并同步生词本快照，返回 `{word, examples, cached:false}`；已存在直接返回 `cached:true`（幂等，不重复调模型）；`regenerate=true` 才重新生成。LLM 不可用/超时/无效输出降级为 200 `{examples:[], cached:false, message:"例句暂不可用，请稍后重试"}`。未知词 404，空白/超长词键 422。
- `GET /api/words/search`、`POST /api/words/lookup`、`GET /api/wordbook`、`GET /api/wordbook/today` 同步返回三个新字段；例句优先级统一为本地词库 → 缓存 → 生词本快照 → 空数组，列表/搜索批量解析缓存避免逐词查库。

### 音标与提示词

- 词条创建（加入生词本或首次复习自动入本）时尽量填充英美音标：本地词库优先，缺失时 LLM 兜底（`WORD_PHONETICS`），失败留空、不阻断；缺失时前端显示「暂无音标」。旧通用 `phonetic` 保持原值输出，不拆分填入新字段。
- `services/prompts.py` 新增 `WORD_EXAMPLES`（原创、CET-4 难度、含中文释义、禁引词典/歌词/台词/网页）与 `WORD_PHONETICS`；`FakeLLM` 增加对应离线分支。

### 验证

- 新增 `tests/test_word_examples.py` 共 11 项：字段存在、LLM 音标填充与本地优先、生成/缓存/幂等、regenerate、未知词 404、未知字段 422、LLM 未配置降级、无效 JSON 降级、重复/短输出降级、用户隔离。
- 从 `backend` 目录执行 `../.venv/Scripts/python -m pytest -q --tb=short`，**1382 passed**，1 warning（原有 Starlette TestClient AnyIO 弃用别名），209.48 秒。`git diff --check` 通过。
- 未验收：真实模型例句原创性抽查、浏览器端 Web Speech 发音与离线实机（属前端/客户端范围，本任务不做）。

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

## OCR 校正合并请求（2026-11-06）

- `ocr_calibrate.py` 将所有 text 块按原顺序用换行拼接，只调用一次校正接口；code 块不发送，保持原内容与位置。
- 返回的 `corrected` 必须为字符串且总行数与输入一致，随后按各 text 块原行数切片还原，空行和尾部换行也计入。仍逐块执行原有 `_valid` 校验，保留 token 顺序、逐行差异和每块 25% 长度限制；任一失败整次回退并返回 `validation_failed`。
- 默认 `OCR_LLM_FIX_TIMEOUT` 从 6.0 调整为 8.0 秒，配置范围仍为 1–10 秒；保留全流程截止时间和超时回退。
- 增加 monkeypatch 请求计数、多块切片（含空块/空行/尾换行）、总行数增减拒绝、每块长度限制回归测试；同步调整合并请求超时测试和默认配置断言。
- 在 `backend/` 执行 `../.venv/Scripts/python.exe -m pytest -q`：**419 passed，1 warning，44.38 秒**；警告为已有 Starlette/AnyIO 弃用提示。
- 使用现有 `.env` 的真实 Key、真实 OCR 与 DeepSeek，通过临时本地 HTTP 服务调用 `POST /api/ocr/preview`，上传 `D:/tmp/exam_shot.png`（2254 × 1206）。结果 HTTP 200、35 行、4 个 text 块和 2 个 code 块；4 个 text 块仅一次请求，校正耗时 **3.494 秒**，`calibrated=true`、`skip_reason=null`。接口 `elapsed_ms=8596`（**8.596 秒**，含 OCR），客户端墙钟总耗时 **10.371 秒**（含客户端初始化与 HTTP 开销）。
- 本次模型返回的 text 与原文一致；全角右括号 `）` 和右引号 `”` **未修正**，因为它们所在的 `9.把程序第7行修改为...` 行由现有布局逻辑判为 code 块，按要求未发送给校正模型。两个 code 块均保持原样。完整请求文本、模型响应、原块、接口响应与计时保存在 `D:/tmp/exam_shot_ocr_batch_result.json`；临时服务已停止，未改动已有服务或 `.env`，未执行 git commit。


---

<!-- 合并自 backend/DEVNOTES.md -->

# T20d OCR 性能与基准记录（2026-11-06）

本记录放在 `backend/`：本次用户明确只允许修改 `backend/`、`tests/`、`scripts/`，
因此不修改任务文档提到的 `docs/DEVNOTES.md`。保留工作区已有修改，不执行 git commit，不增加依赖。

## 版面重建

- OCR 过滤空白与低置信度项；按局部中位行高、垂直重叠、中心距离和字符宽重建行，短编号先与同一行代码合并。
- 侧栏要求连续空白带、窄列、短行的共同证据；选项、均衡双栏和跨栏题干阻止侧栏重排。未知图片宽度时禁用侧栏后置。
- 代码至少满足两个代码信号，连续代码归块，恢复每级 4 空格、最多 8 级的缩进；中文占比高的说明行保持文本类型。
- `build_layout` 新增 `side_lines` 列表供基准统计，不更改 blocks 的形状。侧栏仍完整保留在阅读顺序末尾。

## 校准快速路径与安全

- 仅检查原始 text 块。ASCII 开括号与全角闭括号错配、同一行同类弯/直引号未配对、全角空格、至少三个连续空格、中英文/数字紧贴才值得请求。
- 使用嵌套括号栈避免正常中英文括号混排误报；完整的两套引号共存不触发；`第7行` 等常见编号不作为漏空格证据。`doubled=12.3` 本身不触发。
- 检测只作决定，不自动插空格。保留既有离线全角空格与错配括号归一化；在归一化前检查原文，避免可疑特征被离线修正掩盖。
- 没有可疑特征立即返回 `skip_reason="nothing_to_fix"`，不创建 HTTP 客户端、事件循环或工作线程；代码缩进与代码标点不触发请求。
- 只发送文本块，所有文本合成一次请求；单条 user 消息包含规则和数据，`max_tokens=max(256, int(原文字符数*1.3))`，无重试。
- 保留受保护 token 的逐行顺序/次数校验、NFKC 等价判断、标点/空格 diff 白名单、行数/行序与每块 25% 长度变化限制。任一块失败整次回退；代码内容与位置保持原样。
- preview 新增整数 `calibration_ms`，并用 `calibration_skipped` 作为 `skip_reason` 的同值原因字段。
  `disabled`、`no_key`、`no_text`、`nothing_to_fix` 为立即跳过，耗时字段为 0。
  `timeout`、`validation_failed`、`request_failed` 为实际尝试后回退，保留真实耗时，避免把等待时间误报为 0。
  成功时 `calibrated=true`，两个原因字段均为 null。立即跳过优先级为关闭、无 key、无文本、无可疑特征。

## 可复用基准

```powershell
.venv/Scripts/python scripts/ocr_benchmark.py --image D:/tmp/exam_shot.png --truth D:/tmp/exam_shot_gt.txt
.venv/Scripts/python scripts/ocr_benchmark.py --image D:/tmp/exam_shot.png --truth D:/tmp/exam_shot_gt.txt --calibrate --output D:/tmp/ocr_benchmark_calibrated_result.json
.venv/Scripts/python scripts/ocr_perf.py --image D:/tmp/exam_shot.png
```

- 基准直接调用 `extract_items` 和 `build_layout`；默认不进入校准，只有 `--calibrate` 才允许 LLM。
- UTF-8/BOM 基准文本去掉空白行和行首尾缩进，保留内部空格、大小写和标点，不做 NFKC 或模糊清洗。
- 行候选以基准行长为分母，Levenshtein 距离不超过 20%；一对一最大匹配，再最小化总编辑数，允许侧栏重排，重复行不能复用同一 OCR 行。
- `char_accuracy=1-匹配行总编辑数/匹配基准行总字符数`，缺失行单独体现在行召回率。无匹配时字符准确率为 0；空基准行召回率为 1。
- 输出完整计数与前 10 条 missing/extra 明细，代码块只数非空行。默认 JSON 为 `D:/tmp/ocr_benchmark_result.json`。

实图 `D:/tmp/exam_shot.png`（2254×1206），使用已有人工基准 `D:/tmp/exam_shot_gt.txt`，未修改基准内容：

| 指标 | 无校准 | 开启校准的对照 |
| --- | ---: | ---: |
| 基准非空行 / OCR 非空行 | 28 / 35 | 28 / 35 |
| 行召回率 | 78.57%（22/28） | 78.57%（22/28） |
| 匹配行字符准确率 | 87.76%（58 编辑 / 474 字符） | 87.97%（57 编辑 / 474 字符） |
| 代码块行 / 侧栏行 | 16 / 7 | 16 / 7 |
| 缺失 / 多余行 | 6 / 13 | 6 / 13 |

缺失项包括第 6、8、10 行代码及“备选项”等底部文字；多余项包括分离的编号与代码片段。
本任务的校准不补写缺失内容，指标如实保留这些识别/布局限制。详情见两份基准 JSON。

## 实测性能

`scripts/ocr_perf.py` 使用真实 OCR 和当前配置的 DeepSeek，不使用 mock。
干净对照是脚本生成的四行英文 PNG（含 `doubled=12.3`）；可疑组使用指定原始截图。
每组先仅 OCR 预热，再测三次；在同一次流水线内分别计 OCR/布局与校准阶段，避免不同 OCR 运行的抖动干扰额外耗时。
两组图片内容与大小不同，此表只用于验证各组的校准开销，不用于比较 OCR 吞吐。

| 组别 | OCR/布局中位数 | 校准墙钟中位数 | 总耗时中位数 | 结果 |
| --- | ---: | ---: | ---: | --- |
| 干净四行文本 | 692.013 ms | 0.048 ms | 692.296 ms | 3/3 nothing_to_fix |
| 可疑原始截图 | 3337.664 ms | 3687.109 ms | 6932.952 ms | 3/3 calibrated=true |

干净组额外校准检查为 0.041–0.283 ms（含首次正则编译），满足检查不超过 10 ms、总额外开销不超过 50 ms。
可疑组校准为 3326.935–3911.597 ms，总耗时为 6664.599–7170.883 ms。
各列独立计算中位数，可能有少量不可相加的取样差异。原始样本保存在 `D:/tmp/ocr_perf_result.json`。

默认无校准基准为独立进程冷启动：OCR/布局 5951.157 ms，不应与预热样本直接比较。
另一次 `--calibrate` 独立进程对照的校准为 5237 ms，成功通过内容校验。

直接调用真实 preview 处理函数确认响应字段：干净图 `elapsed_ms=1674`、`calibration_ms=0`、
`calibration_skipped=skip_reason="nothing_to_fix"`；指定截图 `elapsed_ms=9496`、`calibration_ms=4271`、
`calibrated=true`、两个原因字段均为 null。响应原文在 `D:/tmp/ocr_preview_perf_result.json`。
该次调用包含未预热的识别路径和临时文件读写，与上表独立计时。

## 测试

在 `backend/` 执行 `../.venv/Scripts/python -m pytest -q`：458 passed，1 warning，44.29 秒。
原有 419 项与新增 39 项全部通过；警告为已有 Starlette/AnyIO 弃用提示。
覆盖可疑/干净特征、无请求快速路径、原始特征检测、单消息与 token 预算、无重试、preview 实际/跳过/失败耗时、
行匹配最大召回与最少编辑、20% 边界、重复行、字符加权准确率、空输入、明细截断和校准显式开关。


---

<!-- 合并自 backend/T20_OCR_VERIFICATION.md -->

# T20 OCR 实现与验收记录

本次修改限于 `backend/` 和 `tests/`；未修改 `docs/DEVNOTES.md`，以遵守用户指定的修改范围。未执行 git commit。

## 实现

- 保持 `rapidocr_onnxruntime==1.4.4`，保留懒加载单例；新增带坐标、置信度的 `extract_items`，过滤低于 0.5 和空白项。`extract_lines` 经由同一版面重建服务输出。
- 行合并同时检查垂直重叠、局部中位高度下的中心距离、局部中位字符宽下的水平间隙。侧栏后置要求稳定空白带、窄栏、短行，同时排除选项标签、相近双栏和跨栏题干。无法读取图片尺寸时返回 0，并禁用侧栏后置。
- 至少两个代码信号才形成代码行；连续代码行组成代码块，支持中间空行。按块内左边界和中位字符宽恢复缩进，每级 4 空格，上限 8 级。
- 校准只发送文本块。逐行保护 ASCII 标识符、数字、运算符与括号的顺序和重复次数，逐行 diff 限制标点与空格修改，并检查行数与 25% 长度偏差。任一文本块校验失败或超时，整次校准回退原文，代码块保持原样。
- 使用异步 HTTP 请求和整个校准调用共享的截止时间，默认 4.5 秒，可配 1–10 秒；请求不做内部重试。关闭、无 key、无文本、超时、校验失败、服务异常均返回具体跳过原因。
- preview 保留原字段，增加 `blocks`、`calibrated`、`skip_reason`。图片解析直接使用布局 blocks：所有正文合并一页，每个代码块独立建页，缩进不经过正文清洗。

## 自动测试

执行目录：`D:\Projects\study-agent\backend`

```powershell
..\.venv\Scripts\python -m pytest -q
```

结果：**392 passed，1 warning，42.92 秒**，即原有 326 项加新增 66 项全部通过。警告来自 Starlette TestClient 使用 AnyIO 已弃用的别名。

新测试使用构造框、monkeypatch 和 HTTP MockTransport，未调用真实 OCR 或 LLM。覆盖严格合并边界、局部行高、侧栏排除规则、代码分组及缩进上限、受保护 token、行序与正文篡改拒绝、多块回退、共享超时、无 key 立即跳过、配置范围、preview，以及图片入库后代码缩进保留。

## 样例截图实测

截图：`D:\tmp\exam_shot.png`，2254 × 1206。实际调用 1.4.4 OCR 引擎、`POST /api/ocr/preview` 和 `parse_file(..., "image")`。

| 项目 | 原流程 | 本次实测 |
| --- | --- | --- |
| OCR 有效识别框 | 53 | 53 |
| 输出行数 | 53 | 49 |
| 结构 | 按 y 排序的文本行 | 22 个块：12 text、10 code |
| 图片解析页数 | 53 个逐行页 | 11 页：1 个截图正文、10 个截图代码页 |
| 左侧导航 | 穿插在正文中 | 7 行保留并后置 |
| 缩进 | 不恢复 | 多行代码块中恢复了 16 空格的相对缩进 |

本次样例运行明确清空进程内 API key，校准结果为 `calibrated=false, skip_reason="no_key"`；真实 LLM 的校准质量未在该样例上实测，采用、拒绝和超时路径通过离线测试验证。preview 总耗时 6142 ms，包含 OCR 推理，与 LLM 的 4.5 秒截止时间不同。

已检查 preview 和图片解析后的全部非空白字符计数均与 53 个原始识别框完全一致，未丢识别内容。完整响应和解析页保存在 [data/t20_ocr_smoke.json](data/t20_ocr_smoke.json)。

严格阈值的实际限制：部分行号与代码的水平距离超过阈值，保留为分离行，导致代码仍拆为多个块；题干中引用代码的行也满足至少两个代码信号，按规定归入代码块。OCR 原有的 `doubled` 等识别错误保持原文，校准不会改动代码标识符。没有为改善样例外观而放宽这些规则。

## 2026-11-06 四项问题修复复测

以上为初次实现记录；本节为最新结果。未执行 git commit。

- 增加短标签合并：左框非空文本长度 ≤3、垂直重叠比例 ≥0.6、水平间隙 ≤3.5 倍局部中位字宽，保留原有垂直中心距离限制。合并在行分配之前执行，避免不同基线的远处侧栏干扰；支持行号、`5)` 及连续多个短标签。普通长文本仍使用 1.5 倍字宽。
- 保留合并前正文的左边界作为代码缩进信号，避免行号合入后 `using namespace std;`、单独 `}` 等行失去代码属性。超出合并间隙的数字标签若与相邻代码同基线，归入同一代码块，不放宽行合并阈值；纯短正文不会因此被当成数字标签。
- 默认 `OCR_LLM_FIX_TIMEOUT=6.0`，仍限制在 1–10 秒。整个校准在独立守护线程中运行，由调用方按同一单调时钟绝对截止时间等待；异步超时与取消用于停止请求，调用方不等待同步初始化、取消处理及事件循环清理。连接、请求、所有文本块和可能的重试共用预算，超时整次回退原结果并返回 `skip_reason="timeout"`。
- 新增 22 项回归测试，覆盖短标签长度、0.6/3.5 边界、多标签链、侧栏基线干扰、10 行编号代码形成单块、较远标签不打断代码块、客户端初始化/退出阻塞、取消清理阻塞、连接重试和默认配置。

在 `backend/` 执行 `../.venv/Scripts/python.exe -m pytest -q`：**414 passed，1 warning，53.33 秒**。警告仍来自 Starlette 的 AnyIO 弃用别名。

对 `D:/tmp/exam_shot.png` 重新调用真实 OCR 和使用现有配置的真实校准，结果如下：

| 项目 | 初次实现 | 本次复测 |
| --- | --- | --- |
| OCR 有效识别框 | 53 | 53 |
| 输出行数 | 49 | 35 |
| blocks | 22（12 text、10 code） | 6（4 text、2 code） |
| 主体程序 | 多块断开 | 1 个连续 code block |
| 校准 | 未调用，无 key | `calibrated=false, skip_reason="timeout"`，完整回退原结果 |
| 校准额外耗时 | 未实测 | 6.0028 秒，满足 6.0 + 0.5 秒 |
| OCR / 版面耗时 | — | 6.3014 / 0.0028 秒 |
| 流程总耗时 | — | 12.3097 秒（含 OCR） |

主体程序 code block 保留 16 个物理输出行：部分深缩进代码与标签之间的间距仍超过 3.5 倍字宽，因此保留分离片段，原图 `endl;` 的折行也保留；这些片段均在同一个 code block 中。第二个 code block 是题干中的代码引用，沿用原有至少两个代码信号的判定。构造的 10 行编号代码测试确认形成恰好 10 行的单个代码块。

全部 53 个识别框的非空白字符计数与布局输出完全一致，lines 与 blocks 的文本一致，校准未修改代码。完整 OCR 框、布局、校准返回和计时保存在 [data/t20_ocr_fix_smoke.json](data/t20_ocr_fix_smoke.json)。

## 对话联网搜索（热修）

- 默认关闭：不传 `web_search` 时完全走旧逻辑，不初始化 Tavily。
- 兜底触发：`web_search=fallback` 且**本地覆盖度 < 0.34** 才联网。覆盖度 = 查询词项（中文 2-gram / 英文词项，过滤停用词）在检索片段中的最大覆盖率；实测无关问题 0.00–0.09、相关问题 0.67。
- 为什么不看 RRF 分：融合分是排名分不是相关度；向量检索对任意 query 都返回 top-N，零命中在真实库中几乎不可能发生（实测教训：首版"零命中才联网"导致永不联网）。
- 网页引用由服务端生成（编号连续、URL 仅 http/https、标题截断 200、域名解析），提示词中网页内容放独立"不可信数据"区块、摘要截断 500、禁止执行其中指令。
- 失败降级：未配置/超时/异常/无结果均回退为纯资料回答，不阻塞消息；响应含 `web_search_used`、`web_search_skipped_reason`、`web_search_local_coverage`。
- 实测：默认关 + 无关问题 → 不联网；兜底 + 无关问题 → 联网并给出 [W1]–[W5] 真实网页引用；兜底 + 相关问题 → `hit_local`，引用资料。

## 2026-11-08：备份/恢复与审计测试数据清理脚本

- `scripts/backup_restore.py`：`backup` 以只读连接 + sqlite3 backup API 生成含 WAL 的一致快照，连同 `data/uploads` 打包为 `data/backups/backup-YYYYmmdd-HHMMSS.zip`；`manifest.json` 记录应用版本、文件数、时间与逐文件 SHA-256。`list` 查看备份；`restore --zip` 先自动备份，再对 ZIP manifest 与暂存文件做二次校验（CRC/大小/SHA-256）后恢复数据库与 uploads，旧 uploads 移入 `data/backups/.restore-old-*` 保留。备份目录由 `data/backups/.gitignore` 整体忽略。
- 实测 `backup`：`data\backups\backup-20261108-002352.zip`，2,734,176 字节（2.6 MB），23 个文件（1 个数据库 + 22 个上传），应用版本 Beta 1.7；另用未 checkpoint 的 WAL 写入验证快照包含该事务。
- `scripts/cleanup_audit_data.py`：默认 / `--dry-run` 只列近 24 小时疑似测试数据；`--words`、`--quiz-id`、`--writing-submission-id` 显式选择后加 `--execute` 才删除，执行前自动调用 `backup_restore.py` 备份，删除在单事务内完成。
- 实测 dry-run：5 个候选（生词 `abbreviation`、`ambition`；自测 `e5fc0b7f…` 3 题/1 次作答；写作提交 2 条），未删除任何真实数据。沙箱副本验证了 backup/list/restore、WAL 一致快照及 execute 的级联删除。
- 运行环境：`.venv/Scripts/python.exe`。仅新增上述两个脚本与本节，未执行 git commit。

## 2026-11-08：T30 研究助理 + 流式输出（后端）

### 实现

- 新增 `POST /api/chat/sessions/{id}/messages/stream`（`app/router_chat.py`）：`StreamingResponse` + `text/event-stream`，事件顺序为多个 `stage` → 多个 `delta` → `citations` → `meta` → `done`；异常统一转 `error`（中文 detail）。消息在流结束后与用户消息一起入库，`done.message_id` 即 assistant 消息 ID；失败时不写入半截消息，已输出增量由前端保留。
- 新增 `services/research.py`：`run()` 以生成器在每步阻塞前先发 `stage`（local_search/query_rewrite/web_search/fetch/generate），保证过程可见；`stream_answer()` 用 `CitationFilter` 跨增量暂存并过滤伪造的 `[n]`/`[Wn]`，最终正文与 `delta` 拼接完全一致。
- 覆盖度复用 `services/coverage.py` 与 `CHAT_WEB_COVERAGE_THRESHOLD`：本地命中且覆盖度 ≥ 阈值 → `hit_local` 不联网；`web_search=off` → 永久 `off`，任何情况下不初始化 Tavily。
- 联网编排：LLM 仅 1 次改写 1–2 个检索词（失败/非法 JSON 回退原问题）；Tavily 最多 2 次、每次 5 条、总等待 8s；仅抓取前 3 条 http/https 结果；每页按查询词项覆盖率取最多 4 段、每页 ≤2400 字、累计 ≤6000 字进入低信任网页区块。搜索失败 → `timeout`/`error`，全部页面抓取失败 → `fetch_failed`，仍用本地资料回答并在 stage detail 中说明。
- `services/websearch.py` 新增 `fetch_page()`：httpx + trafilatura，8s 超时，仅 http/https，拒绝 IP 直连（含公网 IP 字面量）、回环/私网/链路本地地址（DNS 全部答案校验），每一跳重定向重新解析并固定连接 IP（复用 `downloads.resolve_target(..., allow_literal=False)`），限制 2MB 正文与 5 次重定向。
- 额度：新表 `web_usage(id,user_id,date,count)`，唯一约束 `(user_id,date)`；`WEB_USAGE_DAILY_LIMIT` 默认 50（`web_usage_daily_limit`）。**每个用户消息最多计 1 次**，即使本轮搜索 2 次；超限 `skip_reason="budget_exceeded"`，不发起改写/搜索。
- 引用：`[n]` 只允许本轮本地检索编号，`[Wn]` 只允许已抓取网页编号；网页标题/域名/抓取时间由服务端生成，正文以 JSON 字符串放入独立不可信数据消息，不进入 system 提示。
- 新增 `POST /api/research/ingest`（`app/router_research.py`）：同 URL（去首尾空白后精确匹配 `source_url`）直接返回已有文档并 `already_exists=true`，不重复下载/入库；未给 `subject_id` 时复用 `services/documents.ingestion_out(auto_classify=True)`，高置信直接写入，低置信在 `classification` 内并同时在顶层返回 `needs_confirmation` 与 `candidates`；下载/解析失败按现有文档入库契约返回 `status=failed`。
- 非流式接口未改：`MessageIn` 仍默认 `off`，旧前端 `off/fallback` 行为不变，790 项旧测试全绿。流式请求 `web_search` 默认 `auto`，兼容 `fallback`（按 auto 处理）；`mode` 只做契约校验，不改变联网策略（留给 S1-B 双模式）。
- `services/llm.py` 增加真实增量 `chat_stream()`（不重试已输出内容）与 FakeLLM 小段流式/检索词改写分支；新 `web_usage` 表由 `Base.metadata.create_all` 自动创建，无需手工迁移。

### 测试

新增 `tests/test_research_stream.py`（49 项，离线，mock Tavily/抓取/LLM）：完整事件序列与 delta 拼接、入库持久化、`off` 不联网、覆盖度足够不联网、单页搜索+抓取+`[W1]` 连续编号、伪造引用过滤、2 次搜索仍只计 1 次额度、额度用尽/边界、搜索与抓取失败降级、部分页面失败、SSRF（私网/回环/IP 直连/重定向逐跳/DNS 私网答案）、网页正文解析、检索词改写回退、ingest 幂等/自动归类/低置信候选/不安全 URL/下载失败、LLM 不可用 error 事件、`mode` 契约校验、非流式默认行为不变。

从仓库根执行 `.venv/Scripts/python.exe -m pytest -q`：**839 passed，1 warning，107.60 秒**（原有 790 + 新增 49）。警告仍为 Starlette TestClient 的 AnyIO 弃用别名。

### 范围与限制

- 未启动/重启 8000 端口服务，未改动 `frontend/`、`data/study.db`，未执行 git commit；测试全部使用临时 SQLite 与临时上传目录。
- 真实 Tavily/DeepSeek/网页抓取未在本轮联网实测，只用 mock 与构造 HTTP 响应验证；真实模型的两条检索词质量、网页正文抽取效果与超时表现需 Lead 联调确认。
- `web_usage` 以服务器本地自然日统计；2 次搜索计 1 次为本轮取舍，如产品希望按实际搜索次数计，只需调整 `research.reserve_usage()` 的 delta 与 `usage_today` 展示。




## 内存纪律（2026-11-08）

- 任何截图/无头浏览器操作（Edge headless 等）结束后**必须**执行 `scripts/cleanup-browsers.bat`（或 taskkill msedge/chrome），避免残留进程累积占内存。
- 子代理/Codex 任务的提示词里要显式带上这条纪律。
- 长任务（OCR 校准、归档、批量索引）结束确认无残留 python 子进程。

## 2026-11-08：T31 对话双模式（后端）

### 实现

- `POST /api/chat/sessions/{id}/messages` 与 `/messages/stream` 请求体新增 `mode: auto|material|tutor`，默认 `auto`。`services/research.resolve_mode()`：`auto` + 生效资料范围（显式 `document_ids`；省略时继承会话范围）非空 → `material`，否则 `tutor`；显式 `material`/`tutor` 不被覆盖。
- `services/prompts.py` 拆为 `MATERIAL_SYSTEM`（原有资料答疑语义：只依据资料、[1][2] 引用、没有就写“资料中未找到”、补充知识标 [通用知识]）与 `TUTOR_SYSTEM`（老师式六段：审题/思路/分步解答/答案/易错点/涉及知识点；资料句标 [1][2]，通用知识标 [通用]，可引网页 [W1]）。二者共用 `CITATION_RULES` 与 `SAFETY_RULES`；`CHAT` 保留为 `MATERIAL_SYSTEM` 别名。新增 `TUTOR_WEB`：tutor 联网时仍要求 [W1] 且不得改变解题结构与 [通用] 标注；`TUTOR_NO_CONTEXT`：无本地命中时用中性占位，避免“资料中未找到”诱导拒答。
- `research.build_messages()` 按 `plan.mode` 选择 system 与网页附加规则；`research.meta()` 返回 `mode_used`；`run()` 入口兜底解析模式。流式 tutor 仍完整走研究助理编排（本地覆盖度不足 → 改写 → Tavily ≤2 → 抓正文 ≤3 → [W] 引用），回答结构由 `TUTOR_SYSTEM` 约束。
- 非流式 `send_message()` 同样解析模式并选择提示词；`ChatOut` 新增顶层 `mode_used`。非流式仍沿用原 `web_search=off|fallback` 联网路径（不做抓正文编排），tutor 联网时使用 `TUTOR_WEB`。
- material 的正文 `[n]`/`[Wn]` 服务端校验逻辑未改：伪造编号仍被移除，引用列表仍按实际编号生成。
- `FakeLLM` 增加 tutor 分支（六段示例 + `$...$` + [通用]），测试模式与离线联调可直接看到 tutor 结构。

### 模式边界

- 无 `mode` 字段的旧请求仍被接受并按 `auto` 解析：带资料（显式非空或继承会话范围）时与旧提示词语义一致（`prompts.CHAT` 别名保持不变）；未带资料时按设计走 tutor，这是双模式的预期变化。
- 显式 `document_ids: []` 表示全库检索，但按“资料范围为空”判定为 tutor；需要资料答疑时显式传 `mode="material"`（前端 `effectiveChatMode` 与后端判定一致：有选中资料才 material）。

### 测试

新增 `tests/test_chat_modes.py`（18 项）：`resolve_mode` 七种组合、流式 auto 有/无 document_ids、显式模式覆盖 auto、会话范围继承、tutor 六段标题与 [通用]/[W1]、tutor 覆盖度不足仍联网并返回 [W1]、非流式两种 auto 判定、无 mode 字段旧请求（带资料）提示词与引用不变、非法 mode 422、material 提示词不含 tutor 结构且保留“资料中未找到”。

因默认模式改为 auto，同步调整 3 项既有测试：无资料范围的旧用例显式传 `mode="material"`（`test_chat.py::test_scope_inheritance...` 的显式空数组、`test_chat_web.py` 的本地命中与 material 提示词用例），不改变其原验证目标。

在 `backend/` 执行 `../.venv/Scripts/python.exe -m pytest -q`：**857 passed，1 warning，101.86 秒**（原有 839 + 新增 18）。警告仍为 Starlette TestClient 的 AnyIO 弃用别名。

### 范围

仅改 `backend/`、`tests/` 并追加本节；未改 `frontend/`、`data/study.db`，未执行 git commit，未启动/重启 8000 端口服务；测试均为临时 SQLite/临时上传目录，未真实联网。

## 2026-11-08：T32 S2 课程生成（后端 MVP）

### 实现

- 新增 `models.Course`（courses）与 `models.CourseLesson`（course_lessons），字段与任务单一致：课程 `title/description/subject_id/source_document_ids(JSON)/goal/total_lessons/status(draft|active|completed)/created_at/updated_at`；课时 `course_id/order_index/title/objectives(JSON 字符串数组)/content_md/status(not_started|in_progress|completed|needs_review)/quiz_id/estimated_minutes/created_at`。`course_lessons.course_id` 外键 `ON DELETE CASCADE`，`quiz_id` `ON DELETE SET NULL`；删除课程时服务层先显式删课时再删课程，quiz、知识点、资料保留。新表由现有 `Base.metadata.create_all` 启动建表，`init_db` 追加两条 `CREATE INDEX IF NOT EXISTS`（沿用现有 ALTER/CREATE 幂等风格，不引入 Alembic，重复启动安全）。
- 新增 `services/courses.py`：`generate_course()` 复用 `services/retrieval.retrieve` 取资料片段（先按 goal，再退回资料前 24 段），复用 `services/prompts` 两次 LLM：`COURSE_OUTLINE` 大纲 → `COURSE_CONTENT` 逐课 objectives/content_md；模型统一走 `services/llm.get_llm()`（测试态 FakeLLM，失败态抛 LLMError）。大纲 4-8 课；格式/JSON 非法重试 1 次后中文 502；课时数量与大纲不一致、目标或正文为空时中文 422/502。所有数据库写入集中在最后一次性事务（`flush` 后失败即 `rollback`），模型调用前先 `commit` 释放只读事务，LLM 失败/内容不足都不会留下课程或课时。
- 学时映射：4/8/12 小时分别生成 4/6/8 课（其余学时收敛到 4-8）；每课 `estimated_minutes = 学时×60/课数`（≥15）。
- 练习：`POST /courses/{id}/lessons/{lesson_id}/exercise` 复用 `services/quiz.generate_questions`（4 题：single_choice/true_false，命中来自课程来源资料检索），Quiz/Question 落库后回写 `lesson.quiz_id`；返回 `{lesson_id, quiz_id, quiz}`（含隐藏答案的题目，答题沿用现有 `POST /api/quizzes/{id}/submit` 判分）。重复生成会更新 quiz_id，旧 quiz 保留。
- 进度：`completed` 只统计 `status=completed`，`percent=completed/total`；`next_lesson` 优先 `in_progress` → `needs_review` → `not_started`；课程 status 由课时推导（全部完成 completed、有任一非未开始 active、否则 draft），开始/完成时同步写回。`complete` 接受可选 `score`：<60 标记 `needs_review` 且不计入完成数，再次达标完成才转 `completed`。
- tutor：`POST /api/courses/{id}/tutor` 复用 `services/research` 的 Plan/run/stream_answer 与 SSE 事件（stage → delta → citations → meta → done，异常 error），`mode=tutor`、`web_search=off`；新增 `Plan.extra_context` 与 `prompts.course_tutor_context()`，把课程标题/目标/课时目标/讲义注入 system（讲义是待讲解资料而非指令），不创建/写入 chat_sessions、chat_messages。课程/课时校验在返回 StreamingResponse 之前完成，越权/不存在以普通 JSON 404 返回。兼容 `stream=false`：同一编排一次性返回 `{lesson_id, answer, citations, web_citations, mode_used}`，供不支持流式的客户端回退。
- 隔离：全部查询按 `settings.default_user_id` 过滤；`owned(Course)` 后再用 `lesson_for(course, lesson_id)` 校验课时同时属于该课程与用户，跨课程/跨用户课时 ID 一律 404。
- `FakeLLM` 增加课程大纲/课时内容两个离线分支（按 payload.lesson_count 生成课时，正文含 Markdown 与 `$...$`），tutor 结构沿用 T31 六段示例。

### 接口返回约定（新增）

- `CourseOut`：`id/title/description/subject_id/subject_name/source_document_ids/goal/total_lessons/completed_lessons/percent/status/created_at/updated_at`；`CourseDetail` 追加 `lessons`（全量 `CourseLessonOut`）。
- `CourseProgress`：`course_id/total/completed/in_progress/not_started/needs_review/percent/next_lesson{id,order_index,title,status}|null/status`。
- start/complete 返回 `{lesson, progress}`；exercise 返回 `{lesson_id, quiz_id, quiz}`；DELETE 返回 `{ok:true}`。

### 测试

新增 `tests/test_courses.py`（17 项）：4/8/12 学时课时数、学科关联、生成失败（大纲 JSON 非法 / 课时内容为空 / 课时数不一致）不落库且各自重试路径、CRUD 与课时编辑、start/complete/低分需复习与进度百分比/下一课建议/结课状态、练习 4 题生成+保存 quiz_id+复用判分 100 分、重复练习保留旧 quiz、删除课程级联删课时但保留 quiz、用户隔离与跨课程课时 ID 404、tutor 事件序列/课程+课时上下文注入 system/问题作为最后 user 消息/不写聊天会话/非流式回退/LLM 失败 error 事件。

从仓库根执行 `.venv/Scripts/python.exe -m pytest -q`：**975 passed，1 warning，149.93 秒**（原有 958 + 新增 17）。警告仍为 Starlette TestClient 的 AnyIO 弃用别名。

### 范围与限制

仅改 `backend/`、`tests/` 并追加本节；未改 `frontend/`、`data/study.db`，未执行 git commit，未启动/重启 8000 端口服务；测试均使用临时 SQLite/临时上传目录，未真实联网/未调用真实 DeepSeek。真实模型的大纲质量、课时长度与两次调用耗时未实测；生成接口未接幂等键，重复提交会创建多门课（前端需自行防抖/禁用按钮）；tutor 流式不落聊天历史，刷新页面后仅保留当次回答。

## 2026-11-08 T32 S2 后端加固与独立审查

本轮核对了 T32 任务单、已提交的 `476f3bd` 后端实现，以及本地协商请求 `48924165-fada-4d16-950f-55be77ca61c3` 中 Codex 的此前评审。此前评审关注资源归属、生成短事务、练习复用和状态机。本节替代上一节关于重复生成与客户端成绩的旧约定。

### 接口与状态约定

- `POST /api/courses/generate` 接受可选 `request_id`，长度为 1–200 字符。同用户同键返回当前课程及最新进度，已存在时跳过资料复核和模型调用。相同键传入不同内容也返回已有课程。省略时允许创建多门课，删除课程后可再次使用原键。
- `courses` 增加 `request_id` 与 `stable_version`，通过 `(user_id, request_id)` 唯一索引保护并发与多进程写入。SQLite 的 NULL 键允许多条记录。已有数据库启动时补列、补索引，旧课程修订号为 1，重复启动安全。
- `POST /api/courses/{course_id}/lessons/{lesson_id}/exercise` 的 body 可省略。默认复用课时当前 quiz，并检查 quiz 用户归属。显式 `{ "regenerate": true }` 才重新生成并替换关联，旧 quiz 和判分记录保留。当前 quiz 被删除后按空关联重新生成。
- 生成与替换使用单个短事务写入 Quiz、Question、lesson.quiz_id 和课程修订号。两个默认生成请求并发时复用先落库的 quiz。两个显式重建请求并发时，一个成功，另一个返回 409，避免较晚完成的旧请求覆盖关联。
- complete 优先读取当前课时 quiz 的最近一次同用户 `QuizAttempt`，排序采用 `submitted_at DESC, id DESC`。存在记录时采用服务端成绩，客户端成绩不参与状态判断。无记录且当前不处于需复习状态时，允许自主完成，客户端可选 score 仍受 0–100 校验。
- 低于 60 分进入 `needs_review`。已处于该状态时，重新 complete 必须有服务端成绩且至少 60 分才恢复 completed，省略成绩或提高客户端分数均保持需复习。start 同样保持需复习状态。
- 新增 `POST /api/courses/{course_id}/lessons/{lesson_id}/master`，显式标记掌握，转为 completed。该入口同样验证课程、课时和用户归属。
- 进度只统计 completed。重复完成按课时状态计算，不累加完成数。课程和课时的编辑、状态及练习关联更新都会推进课程修订号。并发修改触发已有全局 `StaleDataError` 处理，返回 409，课时及 quiz 的同事务写入一起回滚。
- 本轮将 `stable_version` 定义为从 1 开始的课程递增修订号。课程列表、详情、PATCH、课时 PATCH、exercise、start、complete、master 返回该字段及 progress。独立 progress 响应自身带修订号。课时输出也带相同快照。tutor 非流式响应和 SSE meta/done 返回请求开始时的课程修订号和进度。删除接口继续返回 `{ "ok": true }`。

### 审查发现与处理

1. P1，课程 generate 缺少幂等性，并发重试可创建多门课程。增加用户级唯一索引，并在最终写事务复查已有课程，同时处理唯一约束冲突。
2. P1，默认 exercise 会持续重建 quiz，并发生成可能覆盖关联。增加默认复用、显式重建、写入前的课程修订号复核与并发胜出结果复用。
3. P1，complete 完全信任客户端成绩，低分后可以通过改分或省略分数直接完成。改用最新服务端判分，并明确需复习退出和 master 路径。
4. P1，模型调用前 commit 会使默认 SQLAlchemy 会话中的 ORM 属性过期。后续提示词读取片段、练习读取课程或课时属性时可能隐式重新开启事务。生成前固定标量、分离检索片段并结束只读事务，模型调用期间释放连接。用默认 `expire_on_commit=True` 会话验证课程与练习两条路径。
5. P1，模型调用期间资料可能被归档重建或删除，课程也可能被删除或编辑。落库前使用 SQLite `BEGIN IMMEDIATE` 建立短写事务，复核来源用户、ready 状态及实际引用片段的 ID、正文、标题层级和位置。练习还重新查询课程与课时归属，并比较修订号，失败返回中文 404/409，整体回滚。
6. P1，课程级并发修改缺少冲突检测，课时状态与课程汇总可能被旧请求覆盖。增加 ORM 修订号乐观锁，覆盖同课时和不同课时的并发完成与重试。冻结系统时钟测试发现仅更新 updated_at 不能保证实际 UPDATE，现显式递增修订号。
7. P2，tutor 在回答生成期间持有读取会话的事务。生成消息后分离引用片段并提交只读事务，回答和引用输出期间无需数据库读取。保留异常脱敏及取消屏蔽清理，显式关闭嵌套生成器。
8. P2，复用 quiz 生成服务只能保证非空，可能返回少于三道练习题。课时入口补上 3–5 题数量校验，内容不足返回 502 且不落库。
9. 归属复核通过。既有路由已检查跨课程课时，新增 master 和生成后的复核沿用同一约束。补验跨用户课时、外部 quiz 关联、外部判分记录及旧 quiz 的判分，均不会进入当前课时的有效结果。
10. 删除边界复核通过。课程外键仅级联课时，quiz、文档和知识点没有课程级联路径。测试验证删除后 quiz 与文档仍可访问，生成中删除课程不会留下孤立 quiz。

### 验证

- `tests/test_courses.py` 共 54 项，相比原 17 项新增 37 项，并更新两项受新契约影响的旧测试。
- 覆盖幂等重放、不同用户同键、无键多课程、失败重试、真实多连接并发 generate/exercise/regenerate/complete、服务端判分优先与 60 分边界、需复习保持和掌握出口、旧库重复迁移、同事务回滚、资料重建与删除、课程删除与编辑竞争、修订号及进度快照、冻结时钟更新。
- tutor 覆盖模型中途异常、空回答、未知异常脱敏、准备阶段异常、断连、取消、显式关闭、非流式引用输出和模型生成器及数据库会话释放。
- 定向执行 `.venv/Scripts/python.exe -m pytest tests/test_courses.py -q`，54 passed，1 warning，10.48 秒。
- 从仓库根执行 `.venv/Scripts/python.exe -m pytest -q`，1012 passed，1 warning，161.90 秒。原有 975 项加新增 37 项全部通过。警告仍为 Starlette TestClient 的 AnyIO 弃用别名。

### 验证边界与改动范围

本轮改动限定于 `backend/app/models.py`、`db.py`、`schemas.py`、`services/courses.py`、`router_courses.py`、`tests/test_courses.py` 和本文件。验证使用临时 SQLite 和 FakeLLM，真实模型内容质量及调用耗时仍待联调。并发同键请求可能各自完成模型调用，但唯一索引保证只保存一门课程。修订冲突通过 409 暴露给调用方，重试可取得或推进当前结果。本轮工作区保留源码改动，git commit 未执行。

## 2026-11-08 T34 归档增量更新

### 持久化与接口

- `archive_jobs` 新增 `incremental/mode/base_job_id/archive_version_id/changed/unchanged/removed/fallback_reason/input_snapshot`。沿用启动时逐列补齐的幂等迁移，`incremental` 默认为 true，旧任务的模式、版本和统计保留 null。基线 ID 和归档版本 ID 为普通字符串，来源 ID 存在 JSON 中，删除前序任务或来源资料不会级联破坏后续快照。
- 成功结果包含版本为 1 的 `snapshot_schema_version`、`archive-input-v1` 哈希版本、`archive-summary-v1` 摘要版本、完整来源清单、文档摘要、批次摘要与上下文哈希。额外保存提示词/schema/模型配置/分批参数的摘要签名及结果校验和，防止格式仍有效的缓存内容损坏被误复用。每份结果均可独立下载和继续增量归档。
- 内容哈希采用 UTF-8 规范 JSON 与 SHA-256，键排序、紧凑分隔符、保留非 ASCII。哈希输入包含标题和按 ordinal/id 排序后的 ordinal/text，文本只统一 CRLF/CR 到 LF。数据库片段 ID、时间戳和 embedding 不进入哈希。送模型使用相同的规范标题和文本，空白变化会触发重算。
- `POST /api/subjects/{id}/archive` 的 body 可省略，默认启用增量。例如 `{"incremental":true,"max_batches":40}`。显式 false 强制全量并保存可复用快照。普通任务返回 202，无变更返回 200、ready/noop、progress=100，保留本次审计任务，document_id 为 null，继承原 archive_version_id。
- 新增 `GET /api/archive/jobs?subject_id=s1&limit=20&offset=0`，返回 `{"items":[],"total":0}` 形状，支持用户隔离、学科归属校验、limit 1–100、offset ≥0。顺序为 created_at DESC、id DESC。详情及原学科历史列表同时返回新增字段，原列表仍为数组。

### 执行、回退与统计

- POST 在 SQLite 短事务中冻结来源文本、学科名、章节/知识点/掌握度/题量/错题上下文及最近 ready 基线，批量读取 Chunk。冻结输入带校验和并持久化，排队恢复使用同一输入。模型调用前提交检查点释放事务，成功或失败终结时清除暂存原文。
- 仅为新增或哈希变化的文档执行批次摘要与文档归纳，原样复制未变更文档的两级摘要。合并按当前来源顺序进行，每文档恰好一份，从新快照排除已删除、移出学科或离开 ready 集合的来源，再独立生成学科结论。上下文变化会重做学科归纳并产生新版本。
- 无文档或上下文变化时，POST 内返回 noop，零模型初始化、零模型调用、零后台归档调度、零新增归档 Document。所有来源删除后生成确定性的“暂无可用资料”版本，三项统计为 `changed=0/unchanged=0/removed=基线数`，不调用模型。随后可继续 noop，首次空学科仍返回 400。
- 首次无基线使用 full/no_baseline。旧结果缺哈希、损坏、不完整、截断或摘要版本不兼容时使用 full/cache_invalid，并尽可能保留可验证历史来源集合用于 removed 统计。增量摘要、合并或学科归纳失败时，同任务至多回退 full 一次，原因为 incremental_failed。当次已完整完成的变更文档复用当次结果，失败单元重新计算，全量路径覆盖当前全部来源。
- 三项统计表示冻结集合的比较结果，changed+unchanged=doc_count，回退和模型失败均不改写。缓存无效时当前文档全部计 changed。强制全量仍保留可用基线的实际比较统计。未知历史统计保持 null。
- 批次上限约束本次增量计算量，全量路径约束全部批次。超限直接 failed 并提示提高上限或减少资料，不发布截断成功结果。归档 Document、Chunk、FTS、完整结果及 ready 状态在一个事务中发布，失败保留历史版本。
- 沿用活动任务唯一索引、原子认领、心跳和租约所有权。重复 worker 无法二次执行，活动任务冲突返回 409。租约失效、任务或学科删除、输入快照损坏直接终止。删除 noop 任务不会删除基线归档 Document。

### 验证范围与限制

- 新增 `tests/test_archive_incremental.py` 共 53 项，更新两项被 T34 新契约替代的原归档测试。覆盖增删改、摘要合并、连续 noop、删空、哈希规范、上下文变化、强制全量、十类缓存失效、各阶段回退、成功单元复用、双路径失败、批次限制、排队期间修改/删除、损坏输入、租约及删除取消、默认 SQLAlchemy 会话、独立历史下载、分页隔离、参数与迁移幂等。
- 调用计数验收以 A/B/C 基线为起点，修改 A、新增 D、删除 C 得到 2/1/1，仅 A/D 各进入一次成功文档归纳。仅删除 C 时为 0/2/1，仅调用一次学科模型。删空时为 0/0/3，连续 noop 各阶段模型调用均为零。
- 从仓库根执行 `.venv/Scripts/python.exe -m pytest -q -s --tb=short`，全量 **1065 passed，1 warning，177.94 秒**，包括原有 1012 项与新增 53 项。警告为原有 Starlette TestClient 的 AnyIO 弃用别名。首次全量运行发现新增夹具的来源时间戳可能并列，现已明确夹具来源顺序并完整重跑通过。
- 本地性能环境为 Windows、Python 3.12.10、临时文件 SQLite、FakeLLM。100 份文档各 8 KiB，经两次增量建立完整基线以满足每任务 120 批的限制。预热后 20 次无变更 POST 的 P95 为 0.0794 秒，最大 0.0795 秒，断言零模型调用与零后台调度，满足 P95 ≤1 秒。
- 真实 DeepSeek 的内容质量与端到端调用耗时尚未联调。完整历史快照会随归档次数增长，noop 比较仍需扫描当前来源文本。升级前排队任务若没有冻结输入，会按缺失输入快照安全失败，需要重新发起。
- 本轮执行的文件写入限定于 `backend/`、`tests/` 和本文件。工作期间外部操作推进 HEAD 到 `a009023`，该提交收录了当时部分 T34 实现，当前代理未执行 git commit，也未调整提交历史。

## 2026-11-08 T33 多篇论文对比后端

### 接口契约

- `POST /api/papers/compare` 同步返回 201 和完整 `CompareOut`。推荐请求为 `{"sources":[{"paper_analysis_id":"a1"},{"document_id":"d2"}],"subject_id":"s1","title":"方法对比"}`。每个来源严格三选一，接受 `analysis_id`（别名 `paper_analysis_id`）、`document_id` 或 HTTP(S) `url`。解析后必须是 2–5 篇不同论文，重复分析 ID、同文档不同分析、URL 与 ID 指向同文档均返回 422。
- 也接受 `{"paper_analysis_ids":["a1","a2"]}` 或 `{"document_ids":["d1","d2"]}`。`analysis_ids` 为 `paper_analysis_ids` 的别名。两个 ID 数组可同时提供，顺序为分析数组在前、文档数组在后，总长仍为 2–5。ID 数组与 `sources` 互斥。混选且需要自定义顺序时使用 `sources`。
- `subject_id` 可省略或为 null，存在时校验归属。`title` 可省略，显式传入时去首尾空白后长 1–200 字符。默认标题为“n 篇论文对比与综述”。
- 本次用户要求生成并保存学科笔记，因此 `save_as_note` 默认 true，与 T33 原设计中的独立确认保存流程有区别。生成成功时，对比、文本笔记、Chunk 与 FTS 在一个事务发布，返回 `note_document_id`。省略学科时笔记暂不归入具体学科。调用方可显式传 `save_as_note:false` 仅生成，随后使用独立保存接口完成确认。
- `GET /api/papers/comparisons?subject_id=s1&limit=20&offset=0` 返回 `{items: CompareOut[], total: int}`，按 `created_at DESC, id DESC` 排序。学科筛选可省略，limit 为 1–100，offset ≥0，total 为筛选后的总数。`GET /api/papers/comparisons/{id}` 返回单份完整快照。
- `POST /api/papers/comparisons/{id}/note` 接受 `{"subject_id":"s1","title":"可选笔记标题"}`，返回 `{comparison_id,note_document_id,subject_id}`。同一对比重复或并发保存复用一份笔记，已保存时改学科或标题返回 409。原笔记删除后可以重新保存。重放成功请求跳过模型与索引准备。独立保存使用请求中的目标学科，对比自身的学科筛选字段保留生成时的目标。
- `GET /api/papers?document_ids=d1&document_ids=d2&limit=100&offset=0` 返回 `{items: PaperAnalysisOut[], total: int}`，支持当前用户候选分析分页及文档筛选。静态候选、对比、详情、保存与导出路由均注册在旧 `/{analysis_id}` 之前。
- `GET /api/papers/comparisons/{id}/export?format=md|csv` 提供 UTF-8 附件。Markdown 包含六字段表、综述、来源、原文定位与警告。CSV 包含六字段、来源、分析 ID、来源可用状态与警告，采用标准 CSV 转义并防公式注入。附件文件名由服务端比较 ID 生成。

### 抽取、引用与失败处理

- 已有单篇分析直接复用。文档或 URL 尚无分析时，复用现有 `papers.analyze` 补生成。URL 沿用安全下载、大小限制、解析和超时机制，规范化主机名并去掉片段以复用与去重。准备阶段成功生成的原文与单篇分析保留供失败重试。
- 每篇分别抽取研究问题、方法、数据、指标、结论、局限，再生成差异、共识和适用场景。已有分析仅作线索，模型返回的 quote 必须确实出现在该用户对应 Chunk 的输入正文中，locator 包含原文位置和 Chunk ID。每份结果保留完整 `analysis_snapshot`、来源标题、URL 和证据摘录。
- 缺失字段固定为 `text="原文未说明",status="missing",evidence=[]`，其余字段继续生成，并提供补充资料提示。全部字段缺乏有效证据返回 422。reported/inferred 字段必须有原文证据，非数值字段默认 unknown 并说明理由。
- 指标的 `metric_context` 包含 metric、dataset、split、task、unit、direction、setting，所有值须能在对应证据中定位。完整上下文相同才标记 comparable，已知上下文不同标记 not_comparable，缺少上下文标记 unknown。综述校验拒绝在指标可比性不足时跨论文直接排名或判优。
- Claim 引用必须非空、唯一、指向已选论文，且证据覆盖全部所引论文。差异与共识每条至少引用两篇，适用场景必须为 inferred。没有证据的综述节保留空数组，并渲染“证据不足”。引用目录、`[P1][P2]` 编号和 Markdown 均由服务端派生，模型编排引用编号、伪造 quote 或使用未知引用会触发校验失败。
- 分篇输入最多 12000 字符，合成输入最多 24000 字符，每次预留 6000 输出 tokens。长文按全文位置抽样，涵盖末尾片段。压缩综述输入时保留全部六字段，完整表格与证据仍在结果中，并明确给出覆盖范围或压缩警告。
- 对比分篇抽取、综述与至多一次共享格式修复共用 120 秒 deadline。整次请求上限为 600 秒，补生成单篇分析沿用每篇 90 秒上限并受剩余总时限约束。外部模型和索引准备使用现有有界线程池，超时 worker 只处理内存快照，不能持有 DB 会话或迟到写库。
- 错误形状统一为 `{detail: 中文说明}`。参数、重复来源、正文不足为 422，不存在或越权为 404，保存冲突或生成期间正文变化为 409，模型、格式、引用、文件或索引失败为 502，模型未配置或服务繁忙为 503，超时为 504。错误响应脱敏，补生成分析失败时提示先补充单篇分析。

### 持久化与隔离

- 新表 `paper_comparisons` 由现有启动 `Base.metadata.create_all` 幂等创建，含 user_id、title、subject_id、source_analysis_ids 有序数组、result JSON、note_document_id 和 created_at。笔记和学科外键采用 ON DELETE SET NULL，原分析 ID 作为快照数据保留，删除论文或分析后仍可读取和导出历史结果。
- 比较、分析、文档、目标学科和关联笔记均校验用户归属。详情和导出实时计算 `source_available`，要求同用户原分析、ready 文档及 Chunk 仍存在。历史表格、综述与分析快照保持可读，导出标记来源不可用。
- 模型调用前固定普通 Python 快照并结束读取事务。发布前开启 SQLite 短写事务，刷新 ORM 缓存，重新核对分析内容、来源归属、ready 状态和完整 Chunk 快照，防止生成期间删除或重建原文后发布旧结果。独立存笔记在事务内再次认领比较记录并复查关联，处理并发重放。
- 笔记复用 `Document(source_type=text,tags=["论文综述"])` 和现有文本文件、Chunk、FTS 索引能力。索引在事务外准备，文件及索引发布失败回滚文档和关联并清理文件。保存后的笔记可以按学科查询，也可通过现有检索服务命中。

### 验证与边界

- 新增 `tests/test_paper_compare.py` 共 95 项。覆盖 2–5 篇、输入别名和混选、重复来源、补生成、字段缺失、原文证据与引用校验、指标可比性、保存及检索、并发重放、文件与索引回滚、用户隔离、分页与详情、URL 复用及阶段失败、历史删除、导出、模型异常、超时与迟到 worker、会话释放、长文预算和启动建表。
- 从仓库根执行 `.venv/Scripts/python.exe -m pytest tests/test_paper_compare.py tests/test_papers.py -q --tb=short`，127 passed，1 warning，16.87 秒。
- 从仓库根执行 `.venv/Scripts/python.exe -m pytest -q --tb=short`，1160 passed，1 warning，167.32 秒，包含原有 1065 项与新增 95 项。警告为原有 Starlette TestClient 的 AnyIO 弃用别名。`git diff --check` 通过。
- 真实模型内容质量、3 篇真实论文的人工证据核查与浏览器全链路尚未验收。现有验证使用临时 SQLite、FakeLLM 与下载桩。指标上下文采取保守判断，原文命名不同可能需要人工复核。模型结论与摘录之间的语义支持程度仍需人工核查。
