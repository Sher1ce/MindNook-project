# T16 —— 后端学科归档（Beta 1.5，Codex 执行）

前置：读 `docs/API.md` 第 13 节。**只改 `backend/` 与 `tests/`**，不改前端，**禁止 git commit**。

## 1. 数据模型

```python
class ArchiveJob(Identity, Owned, Created, Base):
    __tablename__ = "archive_jobs"
    subject_id: Mapped[str] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued")   # queued|running|ready|failed
    progress: Mapped[int] = mapped_column(Integer, default=0)
    stage: Mapped[str] = mapped_column(String(100), default="排队中")
    max_batches: Mapped[int] = mapped_column(Integer, default=40)
    doc_count: Mapped[int] = mapped_column(Integer, default=0)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))
    result: Mapped[dict | None] = mapped_column(JSON)
    elapsed_ms: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)
```
迁移沿用 `init_db` 风格（新表 create_all）。

## 2. 服务 `services/archive.py`

- `create_job(db, user_id, subject_id, max_batches) -> ArchiveJob`
  - 学科不存在 → 404；同学科已有 `queued|running` → `HTTPException(409, "该学科已有归档任务在进行中")`
  - 该学科没有 `status=ready` 且 `source_type != "archive"` 的文档 → `HTTPException(400, "该学科暂无可用资料")`
  - 统计 `doc_count` / `chunk_count`，插入任务（status=queued）
- `run_job(job_id: str) -> None`（**在新会话中执行**，由 BackgroundTasks 调用）
  - 置 `running`、progress 5、stage "① 准备资料"
  - 收集 chunks：按文档 ordinal 顺序，`source_type` 排除 `archive`，每批 ≤ 8 个 chunk 且累计 ≤ 8000 字符；批次数超过 `max_batches` 截断并记录 `truncated=True`
  - **map**：逐批调 LLM（`prompts.ARCHIVE_BATCH`），进度 10→70，stage `② 分段摘要（{i}/{n}）`；每批失败重试 1 次，仍失败则整任务 failed（保留 error，不写文档）
  - **reduce-doc**：同一文档的多批要点合并（`prompts.ARCHIVE_DOC`），进度 70→85
  - **reduce-subject**：合并所有文档摘要 + 学科知识点统计（名称/重要度/掌握度/章节）+ 文档/题目/错题统计，调 LLM（`prompts.ARCHIVE_SUBJECT`）得到结构化 JSON：
    `{"overview":"…","outline":[{"chapter":"第一章","points":["…"]}],"exam_focus":["…"],"pitfalls":["…"],"priorities":["…"]}`
  - **渲染 Markdown**：严格按契约 13.2 的六节结构；`三、核心知识点` 用知识库现有条目生成表格（无则写"暂无知识点，建议先生成资料摘要"）；末尾追加 `truncated` 说明
  - 写入 `documents`：`source_type="archive"`、`title="{学科名} 学科归档"`、`subject_id`、`tags=["归档"]`、`summary_status="ready"`、正文存为该文档的 chunks（用现有 `services/documents.py` 的建块逻辑或直接按段落建块并写 FTS；至少保证能检索与问答）
  - 任务置 `ready`、progress 100、document_id、elapsed_ms
  - 任何异常 → `failed` + error 文本（截断 500 字）
- `markdown_of(db, job)`、`delete_job(db, job)`（删除时连带删除生成的归档文档及其 chunks/FTS）

## 3. 提示词（`services/prompts.py` 追加）

- `ARCHIVE_BATCH`：把一批资料要点压缩为 5–10 条中文要点；只依据资料，禁编造；返回 JSON `{"points":["…"]}`。
- `ARCHIVE_DOC`：把一份文档的多批要点合并为 `{"summary":"…","points":["…"]}`。
- `ARCHIVE_SUBJECT`：输入所有文档摘要 + 知识点统计，输出上文结构化 JSON；中文、务实、不吹；总览 ≤300 字，outline 按章节组织，exam_focus/pitfalls/priorities 各 3–6 条。

## 4. FakeLLM 扩展（`llm.py`）

新增分支（按 system prompt 关键字，优先级在其它分支之后）：
- 含「归档批次/要点压缩」→ `{"points":["（测试）要点一","（测试）要点二"]}`
- 含「文档归档/合并要点」→ `{"summary":"（测试）文档摘要","points":["要点一"]}`
- 含「学科归档」→ 完整结构化 JSON（overview/outline/exam_focus/pitfalls/priorities 均非空）
要求稳定输出供断言。

## 5. 路由

`router_archive.py`：
- `POST /api/subjects/{id}/archive`（`202` + job，`background_tasks.add_task(run_job, job.id)`）
- `GET /api/archive/jobs/{id}`
- `GET /api/archive/jobs/{id}/markdown` → `PlainTextResponse(media_type="text/markdown; charset=utf-8")`，
  `Content-Disposition` 含 UTF-8 文件名（`filename*=UTF-8''{quote(学科名-学科归档.md)}`）
- `GET /api/subjects/{id}/archives`（倒序，限 20）
- `DELETE /api/archive/jobs/{id}`
`main.py` 注册。

## 6. 测试（新增 `tests/test_archive.py`；TestClient 会在响应后同步执行 BackgroundTasks）

1. 空学科归档 → 400；不存在学科 → 404
2. 正常归档：202 → 任务 `ready`、progress 100、document_id 非空；生成的文档 `source_type=="archive"`、`subject_id` 正确、可被 `/documents/{id}` 查到
3. Markdown 结构包含六个二级标题与学科名
4. 同学科重复提交 → 409（monkeypatch：让第一个任务保持 running 状态后再提交）
5. 归档文档不计入下次归档资料（source_type=archive 被排除）
6. `max_batches=1` 时截断说明出现在 Markdown 里（构造多批资料）
7. 删除任务 → 任务与归档文档同时消失
8. LLM 失败（monkeypatch get_llm 抛错）→ 任务 failed 且 error 非空、不产生文档

## 7. 验收

```bat
cd D:\Projects\study-agent\backend
..\.venv\Scripts\python -m pytest -q
```
现有 283 项 + 新增全绿。追记 `docs/DEVNOTES.md`。汇报：接口、异步/进度实现、测试结果、遗留问题。
