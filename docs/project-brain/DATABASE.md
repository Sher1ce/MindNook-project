# 数据库说明（DATABASE）

> 事实来源：`_FACTS.md`（列清单）+ 只读对账 `sqlite_master`（表数）+ `backend/app/db.py`（迁移真相）+ `models/domain_*.py`（模型真相）。
> 快照 2026-11-15，库 `data/study.db`（约 19 MB，WAL）。**口径**：`_FACTS.md` 写 64 张表，实测 **65 张**（多出 `knowledge_drafts`，见 §8 R6）；FTS5 内部表不计。

---

## 1. 总览

| 项 | 值 | 依据 |
|---|---|---|
| 引擎 | SQLite 3，**WAL** 日志模式 | `db.make_engine` 每连接 `PRAGMA journal_mode=WAL` |
| 外键 | 开启（`PRAGMA foreign_keys=ON`） | 同上 |
| 主键 | 业务表统一 `id VARCHAR(36)`（UUID 文本） | `models/base.py` 的 `Identity` mixin |
| 所有权 | 几乎所有业务表带 `user_id VARCHAR(100)`，默认 `"local"` | `Identity/Owned` mixin；`config.default_user_id` |
| 时间 | `created_at DATETIME`（`Created` mixin）；`now()` 统一 UTC | `models/base.py` |
| 建表 | `Base.metadata.create_all`（**只建缺失表，不改已有表**） | `db.init_db:174` |
| 迁移 | 无 Alembic；启动期幂等 ALTER / 必要时事务重建 | §7 |
| 全文索引 | 单张 FTS5 虚表 `chunk_fts`，`tokenize='trigram'` | `db.init_db:280-285` |
| 乐观锁 | 5 张表用 `version_id_col`（见 §6） | 模型声明 |
| 忙等 | `database is locked` → HTTP 503 + `Retry-After: 2` | `db.get_db` |

**一个进程一个库**：`lifespan` 先跑完 `db.init_db()` 才接请求，迁移异常会**阻断启动**。

---

## 2. 领域分组（65 张）

分组按**主责域**（不是按模型文件所在位置）；少数表模型在 `domain_shared.py` 但主责属资域，已在备注标明。

### 2.1 系统与基座（8 张）

| 表 | 用途 | 核心字段 |
|---|---|---|
| `users` | 用户（本地单用户，`id` 即 `user_id`） | `id`, `user_id`, `created_at` |
| `profiles` | 学习者档案：目标/水平/偏好/每日分钟 | `user_id`, `goal`, `level`, `preference`, `daily_minutes` |
| `user_settings` | 复习每日配额 + AI 主动提示开关 | `user_id`, `review_daily_quota`, `ai_proactive_hints` |
| `idempotent_requests` | 请求幂等认领与结果缓存（开考/交卷/治理/助手） | `scope`, `key`, `payload_hash`, `status`, `lease_expires_at`, `response` |
| `learning_events` | 跨域学习事件（教域事件、知域学情、**复域延迟复测排期**） | `kind`, `subject_id`, `knowledge_point_id`, `question_id`, `correct`, `detail`, `idempotency_key` |
| `daily_quotes` | 每日名言语料 | `text`, `author`, `source`, `category`, `active` |
| `quote_favorites` | 名言收藏（复合主键 user+quote） | `user_id`, `quote_id`, `created_at` |
| `quote_preferences` | 名言类别与开关 | `user_id`, `quote_categories`, `quote_enabled` |

> `learning_events` 是**唯一的"事件表"**：复域的延迟复测到期时间不在真实列上，而藏在 `detail` JSON 里（风险 R3）。

### 2.2 教学（16 张）

| 表 | 用途 | 核心字段 |
|---|---|---|
| `quizzes` | 测验（含考试/随堂/变式等 `activity_kind`） | `title`, `document_ids`(JSON), `activity_kind`, `user_id` |
| `questions` | 题目（含来源引用与防泄题分析） | `quiz_id`, `ordinal`, `type`, `stem`, `options`, `answer`, `explanation`, `source_document_id`, `kp_analysis`, `difficulty` |
| `question_variants` | 同知识点变式题 | `original_question_id`, `quiz_id`, `submitted` |
| `quiz_attempts` | 作答/考试状态（27 列，状态机最复杂） | `quiz_id`, `score`, `answers`, `mode`, `status`, `deadline_at`, `grading_state`, `version` |
| `answer_corrections` | 人工答案订正缓存（按题面哈希） | `question_hash`, `question_text`, `answer`, `reason`, `source` |
| `courses` | 课程（由资料生成，`request_id` 幂等） | `request_id`, `title`, `subject_id`, `source_document_ids`, `goal`, `total_lessons`, `status`, `stable_version` |
| `course_lessons` | 课时 | `course_id`, `order_index`, `title`, `objectives`, `content_md`, `status`, `quiz_id`, `estimated_minutes` |
| `lecture_blocks` | 讲义块（一课时多块，唯一约束 `lesson_id+order_index`） | `course_id`, `lesson_id`, `order_index`, `title`, `content_md`, `teaching_md`, `questions`, `version`, `status` |
| `block_attempts` | 块内题目作答 | `block_id`, `question_id`, `answer`, `correct`, `used_hint`, `duration_ms` |
| `lesson_points` | 课时 ↔ 知识点映射（唯一 `lesson_id+point_id`） | `lesson_id`, `point_id`, `order_index` |
| `teaching_sessions` | 教学会话（阶段机 + 提示/揭示计数） | `subject_id`, `block_id`, `phase`, `status`, `goal`, `hint_level`, `reveal_used`, `rubric`, `version` |
| `session_turns` | 会话逐轮记录 | `session_id`, `idx`, `role`, `kind`, `payload` |
| `daily_task_completions` | 每日任务完成账（快照式，防补写） | `user_id`, `day`, `task_id`, `minutes`, `task_snapshot`, `completed_at` |
| `writing_tasks` | 四六级写作题 | `type`, `level`, `prompt`, `direction`, `tips`, `reference`, `source` |
| `writing_submissions` | 作文提交与批改报告 | `task_id`, `content`, `word_count`, `score`, `band`, `report` |
| `good_questions` | 好题收藏（指纹 + 版本） | `question_id`, `subject_id`, `knowledge_point_id`, `category`, `score`, `version`, `status`, `verified_knowledge_point_ids` |

### 2.3 知识（8 张）

| 表 | 用途 | 核心字段 |
|---|---|---|
| `knowledge_points` | 知识点（21 列，六档掌握度持久化） | `subject_id`, `name`, `importance`, `mastery`, `wrong_count`, `understanding_status`, `version`, `calibrated`, `explained_at`, `legacy_understanding_status` |
| `knowledge_evidence` | **六档证据唯一写口**（`add_evidence` 的落地表） | `knowledge_point_id`, `question_id`, `correct`, `independent`, `used_hint`, `used_answer`, `difficulty`, `source`, `dedupe_key` |
| `kp_documents` | 知识点 ↔ 资料 | `knowledge_point_id`, `document_id` |
| `kp_questions` | 知识点 ↔ 题目 | `knowledge_point_id`, `question_id` |
| `knowledge_notes` | 归纳出的章节笔记（批次幂等） | `subject_id`, `batch_key`, `note_md`, `draft_count` |
| `knowledge_drafts` | **待确认**的知识点草稿（确认后派生知识点，拒绝后不可确认） | `subject_id`, `name`, `essence`, `pitfall`, `source_block_id`, `status`, `batch_key`, `knowledge_point_id` |
| `analogies` | 类比（概念 → 生活化类比） | `subject_id`, `knowledge_point_id`, `concept`, `analogy`, `source` |
| `today_knowledge_completions` | 今日知识点"已学"标记 | `user_id`, `date`, `knowledge_point_id` |

> `knowledge_drafts` 只被 `summarizer`/`router_learning`/`router_notes`/`learning_report` 使用，`_FACTS` 的表清单**漏了它**（风险 R6）。

### 2.4 复习（4 张）

| 表 | 用途 | 核心字段 |
|---|---|---|
| `review_items` | SRS 调度对象（间隔 1/3/7/14/30 天） | `question_id`, `document_id`, `wrong_count`, `interval_days`, `ease`, `due_at`, `status`, `consecutive_correct`, `reviews_today`, `note_id`, `version` |
| `review_history` | 每次复习事实 | `review_item_id`, `answer`, `correct`, `quality`, `interval_days`, `due_at`, `status` |
| `mistake_states` | 错题三态（pending/corrected/redo_passed，23 列） | `item_key`, `question_id`, `point_ids`, `status`, `cause`, `fix`, `cycle`, `redo_at`, `redone_at`, `redo_evidence_id`, `version` |
| `cards` | 记忆卡（按片段生成，**不负责 SRS**） | `front`, `back`, `tags`, `source_document_id`, `source_quote` |

### 2.5 资料（14 张）

| 表 | 用途 | 核心字段 |
|---|---|---|
| `documents` | 资料主表（20 列，含清洗层与章归属） | `title`, `filename`, `source_type`, `source_url`, `file_path`, `status`, `char_count`, `subject_id`, `chapter_id`, `summary`, `summary_status`, `content_clean`, `clean_stats`, `warnings` |
| `document_versions` | 文档不可变版本快照（重索引/治理前存证） | `document_id`, `job_id`, `reason`, `content_hash`, `snapshot` |
| `chunks` | 检索片段（正文 + 定位 + 可选向量） | `document_id`, `ordinal`, `text`, `heading`, `locator`, `embedding`, `section_id`, `source` |
| `archive_jobs` | 归档任务（27 列，租约/心跳/增量） | `subject_id`, `status`, `progress`, `stage`, `doc_count`, `chunk_count`, `lease_token`, `lease_expires_at`, `mode`, `incremental`, `changed`, `unchanged`, `removed` |
| `paper_analyses` | 论文八字段分析 | `document_id`, `title`, `source_url`, `result`, `warnings`, `questions`, `quiz_id` |
| `paper_guides` | 四阶段导读（幂等：`user_id+analysis_id` 唯一） | `analysis_id`, `result`, `degraded`, `llm_calls`, `status`, `lease_token`, `version` |
| `paper_comparisons` | 论文对比（可保存为索引笔记） | `title`, `subject_id`, `source_analysis_ids`, `result`, `note_document_id` |
| `curation_jobs` | 资料治理作业（租约 + 幂等键） | `document_id`, `status`, `input_hash`, `auto_key`, `input_snapshot`, `summary`, `lease_token`, `rescan_requested` |
| `curation_items` | 治理建议（接受/拒绝/回滚） | `job_id`, `document_id`, `kind`, `risk`, `status`, `before`, `after`, `evidence`, `reason` |
| `curation_gc_runs` | 退休片段清理运行记录 | `document_id`, `dry_run`, `scanned`, `reclaimable`, `deleted`, `protected`, `details` |
| `curation_retired_chunks` | 退休片段保护名单（**仅 1 列**） | `chunk_id` |
| `subjects` | 学科（模型在 `domain_shared`，主责资域） | `name`, `description`, `color`, `icon`, `category_id` |
| `categories` | 分类树（邻接表 + 深度/节点上限） | `parent_id`, `name`, `sort`, `note` |
| `category_migrations` | 分类迁移快照（可回滚） | `proposal_hash`, `status`, `snapshot` |

### 2.6 入库（1 张）

| 表 | 用途 | 核心字段 |
|---|---|---|
| `chapters` | 章节结构（入域**唯一自有表**） | `subject_id`, `name`, `order_index` |

> **入域是过程域**：下载、解析、OCR、清洗、分块、分类建议都不落自己的表——产物经 `documents.prepare_index → index_document` 写进资域的 `documents`/`chunks`。设计意图是"入 → 资 单向写"，但 `documents` 反过来调 `parsing`/`text_clean`，代码层实为双向依赖。

### 2.7 对话（3 张）

| 表 | 用途 | 核心字段 |
|---|---|---|
| `chat_sessions` | 聊天会话（可挂多个资料范围） | `title`, `document_ids`, `updated_at` |
| `chat_messages` | 消息（含引用与联网元数据） | `session_id`, `role`, `content`, `citations`, `web_citations`, `web_search_used`, `web_search_query`, `web_search_skipped_reason` |
| `web_usage` | 联网搜索日额度计数 | `date`, `count`, `user_id` |

### 2.8 单词（8 张）

| 表 | 用途 | 核心字段 |
|---|---|---|
| `user_words` | 生词本 + 独立 SRS（17 列，不借用六档） | `word`, `status`, `interval_days`, `ease`, `due_at`, `review_count`, `mastery`, `version`, `phonetic_uk`, `phonetic_us`, `examples` |
| `word_example_cache` | 例句缓存（按词） | `word`, `examples`, `updated_at` |
| `word_reviews` | 单词复习流水 | `word`, `result`, `interval_days` |
| `word_goals` | 单词目标（书/周配额/期限） | `book`, `target_per_week`, `start_date`, `deadline`, `status` |
| `word_plan_days` | 稳定日分组快照 | `goal_id`, `date`, `words` |
| `word_learning_sessions` | 两阶段学习会话 + 每周抽测 | `goal_id`, `date`, `group_index`, `kind`, `stage`, `words`, `self_checks`, `questions`, `answers`, `summary` |
| `word_stage_quizzes` | 周抽测关联 | `goal_id`, `week_start`, `quiz_id`, `status` |
| `word_task_completions` | 单词任务完成账 | `goal_id`, `date`, `words_done`, `groups_done` |

### 2.9 AI 助手（3 张）

| 表 | 用途 | 核心字段 |
|---|---|---|
| `ai_hint_ledger` | 主动提示限频（每日 ≤3 次，复合主键 user+date） | `user_id`, `date`, `count`, `last_kind` |
| `ai_notes` | Q11 章节笔记（18 列，带生成租约与版本） | `subject_id`, `course_id`, `lesson_id`, `title`, `content_json`, `citations_json`, `status`, `degraded`, `version`, `generation_token`, `llm_calls` |
| `subject_assistants` | 学科助教人设（`user_id+subject_id` 唯一） | `subject_id`, `persona`, `style`, `contract`, `version` |

> `ai_notes` 模型在知域（`domain_knowledge.py`），但功能属 Q11 笔记生成；复习材料通过 `review_items.note_id` 只关联**已定稿**笔记（`ON DELETE SET NULL`）。

---

## 3. 核心 ER 图（20 张）

只画主干：学习路径（科目→课程→课时→讲义块→题）、资料与检索（文档→片段→知识点关联）、证据与复习、会话与单词。

```mermaid
erDiagram
    users ||--o{ subjects : "拥有"
    subjects ||--o{ courses : "开设"
    subjects ||--o{ documents : "归属"
    subjects ||--o{ knowledge_points : "包含"
    courses ||--o{ course_lessons : "编排"
    course_lessons ||--o{ lecture_blocks : "切块"
    course_lessons ||--o{ lesson_points : "映射"
    knowledge_points ||--o{ lesson_points : "被映射"
    lecture_blocks ||--o{ teaching_sessions : "开展"
    teaching_sessions ||--o{ session_turns : "逐轮记录"
    quizzes ||--o{ questions : "出题"
    quizzes ||--o{ quiz_attempts : "作答"
    questions ||--o{ quiz_attempts : "被答"
    documents ||--o{ chunks : "切分"
    documents ||--o{ kp_documents : "关联"
    knowledge_points ||--o{ kp_documents : "关联"
    knowledge_points ||--o{ knowledge_evidence : "证据"
    questions ||--o{ knowledge_evidence : "来源"
    questions ||--o{ review_items : "进入复习"
    knowledge_points ||--o{ review_items : "被复习"
    word_goals ||--o{ word_plan_days : "排日"
    word_goals ||--o{ word_learning_sessions : "开课"
    word_goals ||--o{ word_stage_quizzes : "周测"

    users {
        varchar id PK
        varchar user_id
    }
    subjects {
        varchar id PK
        varchar user_id FK
    }
    courses {
        varchar id PK
        varchar subject_id FK
    }
    course_lessons {
        varchar id PK
        varchar course_id FK
    }
    lecture_blocks {
        varchar id PK
        varchar lesson_id FK
    }
    teaching_sessions {
        varchar id PK
        varchar block_id FK
    }
    session_turns {
        varchar id PK
        varchar session_id FK
    }
    quizzes {
        varchar id PK
        varchar activity_kind
    }
    questions {
        varchar id PK
        varchar quiz_id FK
    }
    quiz_attempts {
        varchar id PK
        varchar quiz_id FK
    }
    documents {
        varchar id PK
        varchar subject_id FK
    }
    chunks {
        varchar id PK
        varchar document_id FK
    }
    kp_documents {
        varchar id PK
        varchar knowledge_point_id FK
    }
    knowledge_points {
        varchar id PK
        varchar subject_id FK
    }
    knowledge_evidence {
        varchar id PK
        varchar knowledge_point_id FK
    }
    review_items {
        varchar id PK
        varchar question_id FK
    }
    word_goals {
        varchar id PK
        varchar user_id FK
    }
    user_words {
        varchar id PK
        varchar word
    }
    word_learning_sessions {
        varchar id PK
        varchar goal_id FK
    }
    word_stage_quizzes {
        varchar id PK
        varchar goal_id FK
    }
```

**没画进图的关系**：`courses.source_document_ids`/`quizzes.document_ids`/`chat_sessions.document_ids` 是 JSON 不是外键（删资料不会级联删课程/测验）；`mistake_states.point_ids` 也是 JSON，与 `kp_questions` 口径不同；`subject_assistants`/`ai_notes`/`paper_guides` 靠 `user_id + 业务键` 唯一索引做幂等。

---

## 4. 关联表与"伪关联"对照

| 表面看是关联 | 实际存法 | 影响 |
|---|---|---|
| 课程 ↔ 资料 | `courses.source_document_ids` JSON | 无 FK，资料删除后残留 ID |
| 测验 ↔ 资料 | `quizzes.document_ids` JSON | 同上 |
| 聊天 ↔ 资料 | `chat_sessions.document_ids` JSON | 同上 |
| 知识点 ↔ 资料 | **真关联表** `kp_documents` | 可 JOIN |
| 知识点 ↔ 题目 | **真关联表** `kp_questions` | 可 JOIN |
| 课时 ↔ 知识点 | **真关联表** `lesson_points`（唯一约束） | 可 JOIN，有 order |
| 错题 ↔ 知识点 | `mistake_states.point_ids` JSON | 与 `knowledge_evidence` 的 `knowledge_point_id` 单值口径不同 |
| 好题 ↔ 知识点 | `good_questions.verified_knowledge_point_ids` JSON | 未验证前为 NULL |

**结论**：写查询前先确认字段是真列还是 JSON，否则 `JOIN` 会静默返回空。

---

## 5. 全文检索表

```sql
CREATE VIRTUAL TABLE IF NOT EXISTS chunk_fts USING fts5(
  text, heading, locator,
  chunk_id UNINDEXED, document_id UNINDEXED,
  tokenize='trigram');
```

- 只有**一张** FTS 表；`trigram` 分词是按 3 字符滑窗，所以**中文子串能命中**，但也意味着查询 <3 字时退化（`content_search.py` 明确：查询 <3 字走 LIKE 降级并标 `engine="like"`）。
- 写入只发生在 `documents.index_document` 同事务里；`replace=True` 会先删该文档旧片段与 FTS 行。
- `curation_retired_chunks`（1 列）是"退休片段保护名单"，GC 时跳过这些 chunk_id。
- FTS 与 `chunks` 不是外键关系，**可能出现孤儿行**；`dedupe_chunks.py` 负责对账清理（默认 dry-run）。
- **无物理软删除**：删除走真 DELETE；`documents.chapter_id`、`questions.chapter_id`、`review_items.note_id` 都是 `ON DELETE SET NULL`（删资料/笔记不清学习事实）。
- **越权即 404**：`owned(db, Model, id)` 统一校验 `user_id`，别人的 ID 与不存在的 ID 返回同样 404（防 ID 探测）。
- **多用户预留**：`user_id` 默认 `"local"`；`quote_favorites`、`ai_hint_ledger`、`profiles` 已是 (user, 业务键) 复合主键。

---

## 6. 约束、唯一索引与乐观锁

| 类别 | 实例 | 说明 |
|---|---|---|
| `version_id_col` 乐观锁 | `knowledge_points`、`review_items`、`user_words`、`quiz_attempts`、`paper_guides` | 并发更新 → `StaleDataError` → `main.py` 统一 409"记录已被另一请求更新" |
| 唯一索引（显式） | `uq_courses_user_request`、`uq_lecture_blocks_lesson_order`、`uq_mistake_states_user_item`、`uq_lesson_points_lesson_point` | 都在 `init_db` 里 `CREATE UNIQUE INDEX IF NOT EXISTS` |
| 部分唯一索引 | `uq_exam_active_user ON quiz_attempts(user_id) WHERE status='in_progress' AND contract_version=1`；`uq_exam_start_key` | 保证"同用户最多一场进行中考试"；SQLite 支持 partial index |
| CHECK 约束 | `mistake_states.status ∈ {pending, corrected, redo_passed}`、`knowledge_drafts.status ∈ {draft, confirmed, rejected}`、`ai_hint_ledger` 限频 | **`review_items.status` 没有 CHECK**（风险 R4） |
| 性能索引（10 条必需） | `chunks(document_id)`、`chunks(document_id,ordinal)`、`knowledge_points(subject_id,understanding_status)`、`questions(quiz_id)`、`learning_events(subject_id,created_at)`、`review_items(due_at)` 等 | `db._REQUIRED_INDEXES`；`ensure_performance_indexes()` 先查表/列/现有索引再建 |
| SQLite UDF | `casefold(x)`、`knowledge_mastery(wrong,reviews,correct,activity)` | 后者是 **deprecated** 兼容函数（`db._sqlite_mastery` 注释原文："never business decisions"） |

---

## 7. 迁移机制：没有 Alembic，全靠 `init_db`

`backend/app/db.py:173-364` 的 `init_db()` 是**唯一** schema 演进入口，顺序固定：

```text
1. Base.metadata.create_all(engine)          只建缺失表；不 ALTER、不删列
2. exam_migration.migrate_exam_schema()      quiz_attempts 补 19 列 + 3 索引；
                                             必要时按 sqlite_master 的 DDL 重建表改 score/submitted_at 可空性
3. ensure_assistant_schema()                 CREATE ai_hint_ledger；补 user_settings.ai_proactive_hints
4. documents.subject_id 特例                 try/except 只告警（不阻断），并建 ix_documents_subject_id
5. 64 行 (table, column, definition) 循环     每列独立事务 + 独立 try：
                                             · PRAGMA table_info 判存在 → ALTER TABLE ADD COLUMN
                                             · 按需回填（consecutive_correct → status='learning'；
                                               web_search_used 由 web_citations 反推；
                                               web_search_skipped_reason 置 NULL）
                                             · 按需建索引（chapter_id / subjects.category_id / chunks.section_id）
                                             · 唯一硬失败：subjects.category_id（S2 不能半升级运行 → raise）
6. migrate_b1_schema()                       补 knowledge_points 5 列 + 搬旧五级状态；
                                             knowledge_evidence 缺 3 列时整表重建（保留 ID/值/时间，
                                             independent=NULL、dedupe_key='legacy:'||id）
7. ensure_performance_indexes()              10 条必需索引
8. CREATE VIRTUAL TABLE chunk_fts（FTS5）     trigram
9. 三组 try 块                                课程/学习闭环/B2 错题的唯一索引与索引
10. 种子                                      default_user 行 + seed_quotes（按 text 去重）
```

### 7.1 加一列的步骤

1. 在 `models/domain_*.py` 给模型加字段（新库靠 `create_all` 建对）。
2. 在 `db.py` 第 5 步的大元组里加 `("table", "column", "TYPES ... DEFAULT ...")`；若需要索引，在第 5 步的 `if column == ...` 分支或第 9 步补。
3. 若要回填旧行，**在同一分支里**写幂等 UPDATE（参考 `consecutive_correct` 分支）。
4. 老库验证：起一次服务（或直接调 `db.init_db()`），再 `PRAGMA table_info(table)` 核对。

**注意**：SQLite 的 `ALTER TABLE ADD COLUMN` 只支持常量默认值；带 `NOT NULL` 必须给 `DEFAULT`（现有写法全部遵守）。改列类型/删列**不能** ALTER，必须走"重建表"（参考 `migrate_b1_schema` 或 `exam_migration._rebuild_nullable`），并且**重建前要先记录索引/触发器的 DDL**（`exam_migration` 已经这么做了，否则唯一索引会丢）。

### 7.2 加一张表的步骤

1. 在 `models/domain_<域>.py` 定义 `class Xxx(Base)` + `__tablename__` + `__table_args__`（索引/约束），并在 `models/__init__.py` re-export。
2. 新库：`create_all` 自动建。老库：同样自动建（`create_all` 会建缺失表）。
3. 唯一索引若需要显式名字，加到 `init_db` 的第 9 步 try 块（参考 `uq_mistake_states_user_item`）。
4. 补 `docs/ARCHITECTURE.md` 台账（若代码在 `router_*`/`services/*`）+ 本文 §2 分组表。

### 7.3 迁移的三条纪律

- **不要在迁移里做有损转换**：`exam_migration` 明确"旧 ID/分数/JSON/时间逐字保留，不推断旧卷活动类型"；`migrate_b1_schema` 把未知旧状态重置为"没接触过"但**先搬进 `legacy_understanding_status`**。
- **不要让迁移失败静默**：除 `documents.subject_id` 与性能索引外，其余都是 raise 或 warning + 继续；`subjects.category_id` 是唯一有意 raise 的（半升级会让学科接口读不到列）。
- **备份先于迁移**：`data/backups/` 已有手工库（`study-pre-dedupe-152441.db` 等）；正式库迁移应走"一致备份 + 独占窗口"（`docs/ARCHITECTURE.md` 考试模式一节的要求）。

---

## 8. 已知一致性风险

按"会不会真的弄坏数据"排序。

| # | 风险 | 现象/证据 | 处置 |
|---|---|---|---|
| **R1** | **chunk 重复历史** | `index_document` 旧 retire 语义保留旧片段行，同 `(document_id, ordinal)` 与新片段并存 → 生产曾出现 **1453 行 / distinct 932** | 已加 `replace=True`（先删旧片段+历史退休行，写 `DocumentVersion` 快照）；`scripts/dedupe_chunks.py` 清理历史（默认 dry-run，按 `created_at` 保最新）。**生产库是否已 --apply 需确认【待确认】** |
| **R2** | **locator 语义变化** | 重索引后 locator 变成「清洗层#N」，**不再保留原页码** | 旧引用/深链的"第 N 页"会漂移；Q11 重索引脚本与 P0 清洗层重算有执行顺序要求（先 `--reset` 重算清洗层，再 reindex） |
| **R3** | **到期时间藏在 JSON** | 延迟复测的 `due_at` 存在 `learning_events.detail`，无列无索引 → `due_retention()` 全表扫 JSON | 建议提真实列 + 索引（`health-backend.md` §4.2，未实施）；在此之前别在大库上做"到期全量统计" |
| **R4** | **`review_items.status` 无约束** | 自由字符串；对比 `mistake_states` 有 CHECK | 加 CHECK 需重建表；先确保写入方只写 `learning/mastered` 两个值 |
| **R5** | **掌握度四套表示** | ①六档（权威）②`legacy_understanding_status` 五级 ③`knowledge_points.mastery` 0–100 浮点（13 处读）④`daily_plan.py` 里的字面量副本 | 判据统一走 `mastery_policy.py`；`mastery` 只做展示；别再加第五套 |
| **R6** | **表清单漂移** | `_FACTS.md` 写 64 表，实际 65（`knowledge_drafts` 未登记） | 以本文 §2 的 65 张为准；修 `_FACTS` 生成脚本 |
| **R7** | **WAL 三件套** | `study.db` + `-wal` + `-shm` 必须一起备份；直接 copy `.db` 可能丢已提交事务 | 导出走 `data_export` 的 SQLite 快照 API；手工备份用 `backup_restore.py` |
| **R8** | **表重建类迁移风险** | `exam_migration._rebuild_nullable`（改 `score/submitted_at` 可空性）、`migrate_b1_schema`（重建 `knowledge_evidence`）都用"建新表→INSERT SELECT→DROP→RENAME" | 重建前必须保存索引/触发器 DDL 并重建；失败会阻断启动；正式库需独占窗口 |
| **R9** | **FTS 与 chunks 可能不同步** | FTS 行由应用维护，无 FK；GC/去重脚本要同时处理 FTS 与 `curation_retired_chunks` | 任何删 chunk 的脚本都必须同步删 FTS 行（`dedupe_chunks.py` 已这么做） |
| **R10** | **部分唯一索引丢失** | 重建 `quiz_attempts` 表会丢 `uq_exam_active_user` 等 3 条索引 | `exam_migration` 从 `sqlite_master` 读回 index DDL 后重建；改这段代码要专门测 |
| **R11** | **`curation_retired_chunks` 只有 1 列** | 无 user_id / document_id / 时间 → 无法按用户清理、无法审计 | 属已知简化；GC 走 `curation_gc_runs.details` 记账 |

---

## 9. 常用只读对账命令

```bash
# 表清单 + 列数（只读打开，不启服务、不写库）
.venv/Scripts/python.exe -c "import sqlite3; c=sqlite3.connect('file:data/study.db?mode=ro',uri=True); [print(t, len([r[1] for r in c.execute(f'pragma table_info({t})')])) for (t,) in c.execute(\"select name from sqlite_master where type='table' and name not like 'sqlite_%' and name not like 'chunk_fts%' order by 1\")]"

# chunk 重复体检（总数 vs distinct 定位；只读）
.venv/Scripts/python.exe -c "import sqlite3; c=sqlite3.connect('file:data/study.db?mode=ro',uri=True); print(c.execute('select count(*) from chunks').fetchone(), c.execute('select count(*) from (select distinct document_id,ordinal from chunks)').fetchone())"
```

**不要在生产库上做的事**：`VACUUM`（长时间持锁）、手工 `DELETE FROM chunks`（漏 FTS）、`DROP` 任何表（无 Alembic 可回滚）。

---

## 附：模型定义与库内实表（Lead 复核，2026-11-18）

- `Base.metadata` 定义 **65** 张表；实际库 `data/study.db` 有 **64** 张（不含 FTS 内部表）
- 差集：`knowledge_drafts` **已定义但库中不存在**（历史遗留：该表曾用于知识点草稿流程，当前无写入路径）
- 影响：`create_all` 会在新库创建它；旧库缺失不影响运行，但**任何依赖该表的代码都会失败**——改动前先 grep `knowledge_drafts`
- 复查方式：
  ```python
  from app.db import Base  # 65
  # 对照 sqlite_master 的 64
  ```
