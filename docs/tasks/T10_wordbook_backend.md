# T10 —— 后端单词本（Beta 1.3，Codex 执行）

前置：读 `docs/API.md` 第 10 节。**只改 `backend/` 与 `tests/`**，不改前端，不改已有接口行为（`/cram/today` 只允许**追加**字段/条目），**禁止 git commit**。

## 0. 数据文件

`backend/data/cet_words.json` 已生成（5805 词，字段：`word / phonetic / pos / translation[] / definition[] / levels[]`；**`frq` 词频字段可能缺失**——访问一律用 `entry.get("frq", 0)`，缺失时按 `word` 字典序升序。
打包路径按 `config.ROOT_DIR` 解析；文件缺失时模块级懒加载返回空并提供 `wordlist_available()`，接口给出中文提示而不是崩溃。

## 1. 数据模型（`models.py`）

```python
class Word(Identity, Base):            # 词库词条缓存（可选，用于本地查询；也可直接读 JSON 不建表）
class UserWord(Identity, Owned, Created, Base):
    __tablename__ = "user_words"
    word: Mapped[str] = mapped_column(String(100), index=True)     # 小写
    status: Mapped[str] = mapped_column(String(20), default="new")  # new|learning|mastered
    interval_days: Mapped[float] = mapped_column(Float, default=0)
    ease: Mapped[float] = mapped_column(Float, default=2.5)
    due_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    review_count: Mapped[int] = mapped_column(Integer, default=0)
    correct_count: Mapped[int] = mapped_column(Integer, default=0)
    wrong_count: Mapped[int] = mapped_column(Integer, default=0)
    mastery: Mapped[float] = mapped_column(Float, default=50.0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)
    # 唯一约束：同一 user 下 word 唯一

class WordReview(Identity, Owned, Created, Base):
    __tablename__ = "word_reviews"
    word: Mapped[str] = mapped_column(String(100), index=True)
    result: Mapped[str] = mapped_column(String(20))   # known|fuzzy|forgot
    interval_days: Mapped[float] = mapped_column(Float, default=0)
```
迁移：同 v1.2 风格，`init_db` 里建新表即可（无旧列改动）。

## 2. 服务层 `services/wordbook.py`

- `load_words() -> dict[str, dict]`：懒加载 JSON（小写 key），模块级缓存。
- `search(q, limit)`：英文 → 前缀匹配优先、其次包含、再次模糊（`word.startswith`）；中文 → 在 `translation` 里子串匹配；返回按 `frq` 升序（0/缺失视为无穷大，排后面，再按 `word` 升序）。
- `lookup(word)`：本地词条或 None。
- `add(db, user_id, word)`：upsert `UserWord`（未知词也允许，`translation` 为空时前端提示"本地词库没有该词"）；`due_at=now`。
- `review(db, user_id, word, result)`：按契约更新间隔/ease/状态/掌握度，并写 `WordReview`。
- `today(db, user_id, new_limit, review_limit)`：先取到期 `UserWord`（`due_at<=now` 且 status != mastered，按 due_at 升序），再从词表中按 `frq` 升序（缺失则按 `word` 升序）取未加入生词本的词作为新词；`mode` 分别为 review/new。
- `stats(db, user_id)`：total/due_today/new_today/mastered/cet4_total/cet6_total。
- `cram_items(db, user_id, limit)`：给出到期或错过单词的优先级项（公式见契约），供 `/cram/today` 合并。

## 3. 路由 `router_words.py`

- `GET /api/words/search`、`GET /api/words/{word}`、`POST /api/words/lookup`
- `GET/POST/DELETE /api/wordbook...`、`POST /api/wordbook/{word}/review`、`GET /api/wordbook/stats`、`GET /api/wordbook/today`
- `POST /api/words/lookup`：本地命中直接返回；未命中且配置了 `tavily_api_key` → 调 `services/websearch` 搜索；否则 503。
- 所有写接口校验 `word` 非空、长度 ≤ 100。
- `main.py` 注册路由。

## 4. 救急合并

`router_cram.py`：原有知识点项补 `"type":"knowledge_point"`；追加单词项 `{"type":"word", "word": UserWord, "priority", "mastery", "reason"}`。
排序规则：**单词与知识点混排**，统一按 priority 降序；`reason` 用中文，如 `"abandon 已错 2 次 · 已到期，建议复习"`。
`summary` 增加 `weak_words` 字段（可选）。

## 5. 测试（新增 `tests/test_wordbook.py`，不联网）

1. `GET /words/search?q=aband` 命中 abandon；中文查询（用词库中真实词的中文释义）能反查到
2. `GET /words/{word}` 命中与 404
3. 加入生词本（重复加入幂等）、列表可见、删除
4. review：known 推进 due_at；forgot 让 due_at 回到当天且 wrong_count+1、ease 下降、mastery 下降
5. `GET /wordbook/today` 返回 review 项（到期的）与 new 项（未加入的词，按 frq 升序）
6. `GET /wordbook/stats` 数字正确
7. `/cram/today` 同时含 `type=knowledge_point` 与 `type=word` 项，按 priority 降序
8. `POST /words/lookup` 未配置 Tavily 且本地未命中 → 503；本地命中 → 200 且不联网
9. 词库文件缺失时（monkeypatch 路径）接口返回空列表而不是 500

## 6. 验收

```bat
cd D:\Projects\study-agent\backend
..\.venv\Scripts\python -m pytest -q
```
现有 171 项 + 新增全绿。追记 `docs/DEVNOTES.md`。汇报：接口、SRS 实现、词库加载方式、测试结果。
