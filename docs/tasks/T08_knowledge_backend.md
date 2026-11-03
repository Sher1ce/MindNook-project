# T08 —— 后端知识点体系 + 考试救急（Codex 执行）

前置：读 `docs/API.md` 第 9 节。**只改 `backend/` 与 `tests/`**，不改前端，不改已有接口行为（仅按契约增加字段），**禁止 git commit**。

## 1. 数据模型（`models.py`）

新增：
```python
class KnowledgePoint(Identity, Owned, Created, Base):
    __tablename__ = "knowledge_points"
    subject_id: Mapped[str | None] = mapped_column(ForeignKey("subjects.id", ondelete="SET NULL"), index=True)
    name: Mapped[str] = mapped_column(String(200), index=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    detail: Mapped[str] = mapped_column(Text, default="")
    importance: Mapped[int] = mapped_column(Integer, default=3)
    mastery: Mapped[float] = mapped_column(Float, default=50.0)
    wrong_count: Mapped[int] = mapped_column(Integer, default=0)
    review_count: Mapped[int] = mapped_column(Integer, default=0)
    review_correct: Mapped[int] = mapped_column(Integer, default=0)
    last_activity_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)

class KnowledgePointDocument(Identity, Base):
    __tablename__ = "kp_documents"
    knowledge_point_id: Mapped[str] = mapped_column(ForeignKey("knowledge_points.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)

class KnowledgePointQuestion(Identity, Base):
    __tablename__ = "kp_questions"
    knowledge_point_id: Mapped[str] = mapped_column(ForeignKey("knowledge_points.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[str] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), index=True)
```
已有表加列：`documents.summary`(Text, default "")、`documents.summary_status`(String(20), default "none")、`questions.kp_analysis`(Text, default "")。

**迁移**（`db.py`）：沿用现有 `init_db` 的 ALTER 风格，检查 `PRAGMA table_info`，缺列则 `ALTER TABLE ... ADD COLUMN`，失败只告警不阻断启动。

## 2. 服务层（新增文件）

### `services/knowledge.py`
- `mastery_of(kp) -> float`：基准 50；`-15*wrong_count`（封顶 −60）、`+10*review_correct`（封顶 +50）、`-10*(review_count-review_correct)`（封顶 −50）；`last_activity_at` 超过 7 天按每 7 天 ×0.9（最低 ×0.7）；clamp 0–100，保留 1 位小数。
- `touch(kp, *, wrong: bool)`：更新 `wrong_count` / `review_count` / `review_correct` / `last_activity_at`，重算 `mastery`。
- `upsert_points(db, user_id, subject_id, document_id, items) -> list[KnowledgePoint]`：items 为 `[{name, summary, detail, importance}]`；同 user 同 subject 下**按名称归并**（先去首尾空格、去标点后比较）；已存在则更新 summary/detail（取更长）与 importance（取较大），不删除旧知识点；返回本次涉及的知识点。
- `link_document(kp, document_id)` / `link_question(kp, question_id)`：去重插入关联表。

### `services/summarize.py`
- `summarize_document(db, document) -> (summary, [kp])`：取该文档前 8 个 chunk（按 ordinal），调用 LLM（json_mode）用 `prompts.SUMMARY` 生成：
  `{"summary": "200 字以内中文摘要", "knowledge_points": [{"name","summary","detail","importance"}]}`
- 解析复用 `services/quiz.py` 里现成的容错解析思路（对象/数组两种形态），写出独立小函数，失败重试 1 次，仍失败抛 502。
- 写入 `documents.summary`、`summary_status="ready"`；同文档重复调用只更新不删除知识点。
- 失败时 `summary_status="failed"` 并抛错。

### `services/mistakes.py`
- `create_mistake(db, payload) -> dict`：创建 `quizzes(title="手动录入")` + `questions(type="short_answer", stem=题干, answer=正确答案或空)`；
  调 LLM（`prompts.MISTAKE`）返回 `{"answer","explanation","kp_analysis","knowledge_points":[{"name","summary","detail","importance"}]}`；
  写回 question.answer / explanation / kp_analysis；upsert 知识点并 `link_question`；写入 `review_items`（interval 0，`due_at=now-1min`，document_id 取入参）。
- 若传了 `image_document_id`，把该图片文档的 OCR 文本拼进题干上下文。

### `services/cram.py`
- `today(db, limit)`：查所有知识点，按契约公式算 priority，过滤 `mastery < 85 or wrong_count > 0`，降序取 limit；生成中文 `reason`（"错 3 次 · 重要度 5 · 掌握度 42，建议优先复习"）；summary 里 `total/weak(mastery<60)/critical(mastery<40)` 统计。

## 3. 提示词（`services/prompts.py` 追加）

- `SUMMARY`：要求中文、只依据资料、禁编造；知识点 5~15 个，`name` ≤ 20 字、`summary` ≤ 60 字、`detail` 用 Markdown（含"定义/要点/易错点"）、`importance` 1-5（考试高频=5）；只返回 JSON 对象 `{"summary":"","knowledge_points":[]}`。
- `MISTAKE`：给题干/我的答案/正确答案（可能为空）+ 相关资料片段，返回 `{"answer","explanation","kp_analysis","knowledge_points"}`；`explanation` 讲清解题步骤，`kp_analysis` 讲考点与易错点，标 `[n]` 引用资料编号。

## 4. 路由

- 新增 `router_knowledge.py`：`GET/POST/PATCH/DELETE /api/knowledge-points`，列表支持 `subject_id`/`q`/`sort`；详情带 documents/questions（含 `wrong_count`，由 review_items 统计）。
- 新增 `router_mistakes.py`：`POST /api/mistakes`。
- 新增 `router_cram.py`：`GET /api/cram/today`。
- `router_documents.py`：加 `POST /{id}/summarize`、`GET /{id}/summary`；Document 响应加 `summary_status`。
- `router_quizzes.py` 判分副作用：对每道错题，找到关联知识点并 `touch(wrong=True)`。
- `router_review.py` 复习提交：对题目的关联知识点 `touch(correct=...)`。
- **Question 响应**加 `kp_analysis`、`knowledge_points`；**ReviewItem 响应**加 `kp_analysis`、`knowledge_points`。
- `main.py` 注册三个新路由。

## 5. 测试（新增 `tests/test_knowledge.py`，用 FakeLLM，不得联网）

1. FakeLLM 下 `POST /documents/{id}/summarize` 返回摘要与 ≥2 个知识点；`GET /documents/{id}/summary` 状态 ready
2. 重复 summarize 不产生重复知识点（同名合并）
3. `POST /mistakes` 生成题目 + 解析 + 知识点 + review_item，且 `GET /review/items` 能看到
4. 判分答错 → 关联知识点 `wrong_count` 增加、mastery 下降
5. 复习答对 → review_count/review_correct 增加、mastery 上升
6. `GET /cram/today` 按 priority 降序且只含弱项；reason 非空
7. 知识点 CRUD 与详情关联（documents/questions）
8. 迁移：旧库（无 summary/kp 表）调用 init_db 后列与表都存在

## 6. 验收

```bat
cd D:\Projects\study-agent\backend
..\.venv\Scripts\python -m pytest -q
```
109 项 + 新增全绿。追记 `docs/DEVNOTES.md`。汇报：新增接口、掌握度实现、测试结果、遗留问题。
