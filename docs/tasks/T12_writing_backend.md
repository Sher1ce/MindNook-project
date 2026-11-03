# T12 —— 后端写作助手（Beta 1.4，Codex 执行）

前置：读 `docs/API.md` 第 11 节。**只改 `backend/` 与 `tests/`**，不改前端，**禁止 git commit**。

## 1. 数据模型（`models.py`）

```python
class WritingTask(Identity, Owned, Created, Base):
    __tablename__ = "writing_tasks"
    type: Mapped[str] = mapped_column(String(20))        # essay|translation|sentence
    level: Mapped[str] = mapped_column(String(10))       # cet4|cet6
    prompt: Mapped[str] = mapped_column(Text)
    direction: Mapped[str] = mapped_column(String(10), default="zh2en")
    tips: Mapped[str] = mapped_column(Text, default="")
    reference: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(10), default="ai")   # ai|user

class WritingSubmission(Identity, Owned, Created, Base):
    __tablename__ = "writing_submissions"
    task_id: Mapped[str | None] = mapped_column(ForeignKey("writing_tasks.id", ondelete="SET NULL"), index=True)
    type: Mapped[str] = mapped_column(String(20))
    level: Mapped[str] = mapped_column(String(10))
    content: Mapped[str] = mapped_column(Text)
    word_count: Mapped[int] = mapped_column(Integer, default=0)
    score: Mapped[float] = mapped_column(Float, default=0)
    band: Mapped[str] = mapped_column(String(40), default="")
    report: Mapped[dict] = mapped_column(JSON, default=dict)   # 完整报告（dimensions/overall/sentence_fixes/upgrades/reference/band_desc）
```

## 2. 提示词（`services/prompts.py`）

`WRITING_TASK`：按请求的 type/level 生成一道四六级风格题目，只返回 JSON 对象：
`{"prompt":"...","tips":"...","direction":"zh2en"}`。
- essay：CET-4 为 120-180 词、CET-6 为 150-200 词；给话题描述与写作要求
- translation：CET-4 段落约 140-160 字中文、CET-6 约 180-200 字中文（中国文化/社会/科技类）
- sentence：一句 20-40 字的中文句子，难度按级别

`WRITING_GRADE`：严格按四六级 15 分制评分。**必须把档位锚点写进提示词**：
- 13-15：切题、结构清晰、语言准确、句式丰富，仅个别小错
- 10-12：切题、结构完整、表达清楚，有少量语言错误
- 7-9：基本切题、结构尚可、错误较多但可读
- 4-6：偏题或凑字数、结构松散、错误多影响理解
- 1-3：不切题、无法成篇或基本无法理解
要求返回 JSON 对象：
`{"score":11,"band":"良好（10-12）","band_desc":"…","dimensions":[{"name":"内容","score":4,"max":5,"comment":"…"},…],
"overall":"…","sentence_fixes":[{"original","issue","suggestion"}],"upgrades":[{"original","better","note"}],"reference":"…"}`
- 作文维度：内容5 / 组织3 / 语言7；段落翻译：内容7 / 语言5 / 衔接3；单句：内容7 / 语言8
- 逐句修改最多 8 条，只挑真实问题；reference 给参考范文（essay）或参考译文（翻译）
- 中文点评，不鼓励式打分，明确点出最大失分点

## 3. 服务 `services/writing.py`

- `generate_task(db, user_id, type, level, topic=None) -> WritingTask`：调 LLM（json_mode），解析容错（对象/数组两种形态），写库。
- `grade_submission(db, user_id, payload) -> WritingSubmission`：
  - 有 `task_id` → 取题；否则用 payload 内联 type/level/prompt（不建 task，`task_id=None`）；
  - 内容 < 20 字符 → 422 `{"detail":"内容太短，至少 20 个字符"}`；> 8000 字符 → 422；
  - `image_document_id` 存在时取该文档 OCR 文本作为 content（文档必须属于当前 user）；
  - 调 LLM 评分，**校验并归一化**：`score` clamp 0-15；`dimensions` 三项且各分 ≤ 满分、总和与 score 相差不超过 0.6（超出则以维度之和为准修正 score）；缺字段给默认值；失败重试 1 次后 502。
- `stats(db, user_id)`：total / avg_score / by_type / trend（最近 10 次，按日期）。

## 4. 路由 `router_writing.py`

按契约实现 `POST /writing/tasks/generate`、`POST /writing/tasks`、`GET /writing/tasks`、`GET /writing/tasks/{id}`、
`POST /writing/submissions`、`GET /writing/submissions`、`GET /writing/submissions/{id}`、`GET /writing/stats`。
`main.py` 注册。

## 5. FakeLLM 扩展（`llm.py`）

现有 FakeLLM 按 system prompt 关键字分支，需新增：
- 含「写作题目/出题」→ 返回 `{"prompt":"（测试模式）Write a short essay about campus life.","tips":"…","direction":"zh2en"}`
- 含「评分/批改」→ 返回固定 15 分制 JSON：score 11、dimensions 分别 4/5、2.5/3、4.5/7、句子修改 1 条、参考范文非空
要求输出**稳定**，供单测断言。

## 6. 测试（新增 `tests/test_writing.py`，不联网）

1. `POST /writing/tasks/generate` 三种 type 均返回 task 且写入库
2. `POST /writing/tasks` 自定义题目；`GET /writing/tasks` 可按 type/level 过滤
3. `POST /writing/submissions`（带 task_id）→ score ≤15、dimensions 三项、和接近 score、reference 非空
4. 内联题目提交（无 task_id）→ 成功且 task_id 为 null
5. 内容过短 → 422；`image_document_id` 指向不存在的文档 → 404
6. `GET /writing/submissions` 列表、`/writing/submissions/{id}` 详情、`/writing/stats` 结构正确
7. 评分归一化：mock LLM 返回维度之和 13 而 score=9 时，最终 score 以 13 为准（monkeypatch `writing.get_llm` 或直接 patch 返回 JSON）

## 7. 验收

```bat
cd D:\Projects\study-agent\backend
..\.venv\Scripts\python -m pytest -q
```
现有 188 项 + 新增全绿。追记 `docs/DEVNOTES.md`。汇报：接口、评分归一化策略、测试结果。
