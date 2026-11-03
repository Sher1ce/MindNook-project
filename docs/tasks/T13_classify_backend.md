# T13 —— 后端自动归类与章节（Beta 1.4，Codex 执行）

前置：读 `docs/API.md` 第 12 节。**只改 `backend/` 与 `tests/`**，不改前端，**禁止 git commit**。
注意：本任务在 T12（写作助手）之后执行，不要覆盖 T12 的模型/路由/提示词。

## 1. 数据模型

```python
class Chapter(Identity, Owned, Created, Base):
    __tablename__ = "chapters"
    subject_id: Mapped[str] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    order_index: Mapped[int] = mapped_column(Integer, default=0)
```
- `documents` 增加 `chapter_id`（FK chapters，可空，`ondelete="SET NULL"`）
- `questions` 增加 `chapter_id`（同上）
- 迁移：沿用 `init_db` 的 PRAGMA/ALTER 风格；新表用 `create_all`。

## 2. 服务

### `services/chapters.py`
- CRUD + 计数（`document_count` / `knowledge_point_count` 按 chapter_id 统计，知识点通过 `kp_questions`→questions 或文档归属统计，取能实现的简单口径）
- 同学科同名（去空格）合并；删除章节把文档/题目 chapter_id 置空，不删内容。

### `services/classify.py`
`classify(db, user_id, text, hint) -> dict`：
- 收集候选：所有学科（id/name）、各学科章节（id/name/subject_id）、知识点（id/name/subject_id），组成精简清单；
- 若没有任何学科 → 返回 `{"confidence":0,"needs_confirmation":True,...空候选}`；
- 调 LLM（json_mode，`prompts.CLASSIFY`）返回：
  `{"subject_id","chapter_id","knowledge_point_ids":[],"confidence":0-1,"reason"}`
- **校验**：id 必须存在于候选集，否则丢弃；`confidence` 夹到 0–1；章节与学科不一致时清空章节；
- `needs_confirmation = confidence < 0.75`；
- 返回契约结构（含 `candidates`）。

### `prompts.CLASSIFY`
中文提示：给定文本与现有分类清单，判断属于哪个学科/章节/知识点；不确定时 confidence 给低分；只返回 JSON 对象，不编造不存在的 id。

### 章节自动生成
`services/chapters.py` 增加 `ensure_chapters_from_document(db, document)`：
从文档标题与知识点名称中抽取「第X章/第X节/Unit N/Chapter N」等模式（正则），在同一学科下 upsert 章节。
在 summarize（资料摘要）成功后调用一次。

## 3. 路由

- `router_chapters.py`：`GET/POST/PATCH/DELETE /api/chapters`（契约见 12.1）
- `router_classify.py`：`POST /api/classify`
- `router_documents.py`：Document 响应加 `chapter_id`/`chapter_name`；`PATCH` 支持 `chapter_id`；上传/text/url/ingest 支持 `chapter_id`，并支持 `auto_classify=true`（高置信自动写，响应带 `classification`）
- `router_mistakes.py`：未给 `subject_id`/`chapter_id` 时自动分类；高置信写入并返回 `classification`；低置信返回 `needs_confirmation=true` + `candidates`（题目照常保存）
- 新增 `PATCH /api/questions/{id}`：支持改 `chapter_id`（前端在用户确认归类后调用）
- Question 响应加 `chapter_id`/`chapter_name`
- `main.py` 注册新路由

## 4. FakeLLM 扩展

新增分支：system prompt 含「分类/归类」→ 返回固定 JSON `{"subject_id":"<请求里第一个学科 id>","chapter_id":null,"knowledge_point_ids":[],"confidence":0.9,"reason":"测试模式"}`。
为实现"返回请求里第一个学科 id"，可在 FakeLLM 中从 user message 的 JSON 里解析 `subjects[0].id`；解析不到时返回空 id + confidence 0.1。

## 5. 测试（新增 `tests/test_classify.py`，不联网）

1. 章节 CRUD、同学科同名合并、删除后文档 chapter_id 置空
2. `/classify` 有学科时返回高置信（FakeLLM 0.9）且 `needs_confirmation=false`
3. 无学科时 confidence=0 且 `needs_confirmation=true`
4. `/mistakes` 未给学科 → 自动归类写入，响应带 `classification`
5. `/mistakes` 低置信（monkeypatch classify 返回 0.4）→ `needs_confirmation=true` 且题目仍保存
6. `PATCH /questions/{id}` 改章节生效
7. `PATCH /documents/{id}` 改章节生效；文档响应含 chapter_name
8. summarize 后自动生成章节（标题含「第一章」时章节表出现记录）
9. 分类结果里的非法 id 被丢弃（monkeypatch LLM 返回不存在的 id）

## 6. 验收

```bat
cd D:\Projects\study-agent\backend
..\.venv\Scripts\python -m pytest -q
```
T12 完成后的数量 + 新增全绿。追记 `docs/DEVNOTES.md`。汇报：接口、分类置信策略、测试结果。
