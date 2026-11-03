# T04 —— 后端新增「学科档案」（Codex 执行）

前置：先读 `docs/API.md` 第 7 节（学科档案）与现有 `backend/app` 代码风格。**只改 `backend/` 与 `tests/`**，不要动前端、不要改已有接口的行为、不要 git commit。

## 1. 数据模型

`models.py` 新增：
```python
class Subject(Identity, Owned, Created, Base):
    __tablename__ = "subjects"
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    color: Mapped[str] = mapped_column(String(20), default="#6366f1")
    icon: Mapped[str] = mapped_column(String(8), default="📘")
```
`Document` 增加 `subject_id: Mapped[str | None] = mapped_column(ForeignKey("subjects.id", ondelete="SET NULL"), index=True)`。
**注意**：已有 `data/study.db` 是旧库，`init_db()` 需要做轻量迁移——启动时检查 `documents` 表是否缺 `subject_id` 列，缺就 `ALTER TABLE documents ADD COLUMN subject_id VARCHAR(36)`；`subjects` 表用 `create_all` 建。迁移逻辑放 `db.py`，失败要打印警告但不能阻止启动。

## 2. 接口

完全按 `docs/API.md` 第 7 节实现：
- `GET/POST/PATCH/DELETE /api/subjects`，列表返回要带 `document_count` 与 `chunk_count`（子查询或 group by 都行）。
- 学科名重复（同 user）返回 400 `{"detail":"学科名已存在"}`；名字去首尾空格，空名 400。
- 删除学科：资料保留，`subject_id` 置 NULL。
- `GET /api/documents` 增加 `subject_id` 查询参数（`none` 表示未分类）；返回里补 `subject_id`、`subject_name`。
- 上传/文本/URL/arXiv 入库支持 `subject_id`（不存在返回 400）。
- `PATCH /api/documents/{id}` 支持 `subject_id`（显式传 null 表示移出）。
- `GET /api/stats` 增加 `subjects`。

## 3. 测试（追加到 tests/）

新增 `tests/test_subjects.py`：
1. 创建学科 → 列表含 document_count=0
2. 重名 → 400
3. 上传文档时带 subject_id → 文档返回 subject_name 正确
4. `GET /documents?subject_id={id}` 只返回该学科
5. `PATCH /documents/{id}` 改 subject_id → 生效；传 null → subject_id 为 null
6. 删除学科 → 文档仍在且 subject_id 为 null
7. 迁移：手工建一个没有 subject_id 列的旧 documents 表，调用 init_db 后列存在（可用 sqlite3 直接建表断言）

## 4. 验收

```bat
cd D:\Projects\study-agent\backend
..\.venv\Scripts\python -m pytest -q
```
必须全绿（原有 53 个 + 新增）。追加记录到 `docs/DEVNOTES.md`。汇报：新增接口、迁移方式、测试结果。
