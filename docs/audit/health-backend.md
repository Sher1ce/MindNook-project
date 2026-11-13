# 后端点检报告（只读审计）

> **审计时间**：2026-11-13 19:11 +08:00
> **快照**：分支 `master` @ `a980b50`；工作区**脏**（审计开始时 27 个已修改文件 + 11 个未跟踪文件，S3 编排 / S4 页头 / 资料治理 / OCR 重扫 四路并行任务正在改）。
> **以上全部结论以该快照为准。** 审计过程中工作区仍在变（19:18 复查已涨到 30 改 + 14 未跟踪，HEAD 未变），故**行号与计数按 19:11 的快照**。并行任务收口后第 1、2、4 项需复查；`docs/STATUS.md`、`services/curation*.py`、`services/orchestrator*.py`、`router_system.py`、`quiz.py` 当时正被改动。
> **只读声明**：未改代码、未改数据、未 commit、未跑全量 pytest（避免抢 CPU）。只运行了 `check_architecture.py`、`ruff check`，以及只读 AST/正则统计；分析脚本落在 `/tmp/audit/`，不写入仓库。
> **范围**：`backend/app` 全部 Python。**背景里"约 103 py / 18k 行"已过期**：实际 **119 文件 / 24,262 行**（另有 `tests` 98 文件 / 26,151 行、`scripts` 8,462 行）。

## 0. 摘要

| 级别 | 条数 | 内容 |
| --- | ---: | --- |
| **P0** | 1 | 发布门禁红：架构清点 4 个模块未登记（§1） |
| **P1** | 6 | 掌握度四套表示（§4.1）、复习调度四套算法（§4.2）、每日任务/复习入口重复（§2.3）、3 个巨石文件（§3）、日志真空（§6）、架构检查未进门禁（§1.2） |
| **P2** | 9 | 命名空间多主（§2.2）、别名端点（§2.4）、死函数（§5.1）、一次性迁移脚本（§5.2）、curation 无消费方（§5.3）、懒导入 63 处（§5.4）、`ReviewItem.status` 无约束（§4.3）、共享耦合面（§1.5）、依赖双装（§7.2） |
| **P3** | 6 | "五级"文案漂移（`learning_report.py:204`）、函数内重复 import（`quiz.py`）、`DEPTH_RULES` 同名重绑定（`teaching.py:47/55`）、`schemas.py` 尾部 `model_rebuild` 补丁、curation 三套 status 命名、API.md 陈旧 |

**重要前提**：本轮**没有发现静默数据损坏**。证据写入已收敛到唯一写口（`knowledge_evidence.add_evidence`），关键表有 `version_id_col` 乐观锁、`CheckConstraint` 与幂等键。P0 是**治理级**的，不是运行期数据风险。

---

## 1. 领域边界（P0 1 条 + P1 1 条 + P2 1 条）

### 1.1 机器检查：FAILED（P0）

```text
$ python scripts/check_architecture.py
Inventory coverage: 99/103 Python modules
Router files: 34; APIRouter objects: 35; registered objects: 35 from 34 files
Service Python files: 69; non-package modules: 68; regular services: 63; offline migrations: 1; package markers: 1
Domains: 教=21, 知=11, 复=14, 资=26, 入=13, 聊=6, shared=8
ERROR: Unmapped module: backend/app/services/curation_gc.py
ERROR: Unmapped module: backend/app/services/orchestrator.py
ERROR: Unmapped module: backend/app/services/orchestrator_isolation.py
ERROR: Unmapped module: backend/app/services/orchestrator_runtime.py
Architecture check FAILED (4 errors)          # exit=1
```

四个模块都来自 `e52ebe4`（"wip(暂停) 现场留档"），行数 151 / 297 / 138 / 169，**均 <600 行，行数治理不报警**；只是没进 `docs/ARCHITECTURE.md` 的清点表。按 `docs/RELEASE-CRITERIA.md:40`「架构合规 100%」这条是发布硬门。

### 1.2 为什么门禁没拦住（P1）：架构检查不在质量门禁里

```text
$ grep -n "check_architecture" scripts/quality_gate.py
（无输出）
$ grep -n "def check_" scripts/quality_gate.py
check_lines / check_ruff / check_eslint / check_typescript / check_pytest
```

`quality_gate.py` 只跑 ruff + eslint(SKIP) + tsc + 行数 + pytest。**架构清点只能靠人手动跑**，所以 4 个模块溜进仓库且 CI 类检查全绿。这是本次"门禁有效性"问题的答案：门禁管得住"文件多大"，管不住"东西归谁、有没有人用"。

### 1.3 跨域直接依赖数量（三个口径，别混用）

统计方法：AST 解析所有 `backend/app/*.py` 与 `services/*.py` 的相对导入（含 `from .services import X` 这种包级子模块导入），按 `ARCHITECTURE.md` 清点表映射域；未登记的 4 个模块按文档注释归类（orchestrator×3 = shared，curation_gc = 资），models/schemas/db/llm/config 按文档口径归 shared 耦合面。

| 口径 | 结果 |
| --- | --- |
| 应用内导入总量 | **586 条 import 语句 / 559 个文件对 / 1,230 个导入名** |
| 跨域（含 shared 耦合面） | **422 条语句 / 405 个文件对 / 934 个导入名** |
| **业务域→业务域（跨域，剔除 shared）** | **103 条语句 / 103 个文件对 / 158 个导入名** |

`docs/audit/health-check-plan.md` 记录的上次值是「133 条」，口径未写明，**不与本次 103 直接比较**；能确定的是下面 1.5 的共享耦合面已经非常大。

业务域矩阵（跨域，剔除 shared，单位=导入名）：

```text
教→资 33   复→知 16   教→知 16   教→复 13   资→入 13
复→资 12   资→知 7    聊→资 7    复→教 3    知→资 3
资→聊 2    聊→知 2    复→入 2    资→教 1    聊→入 1   知→聊 1
```

### 1.4 Top10 跨界点（业务域→业务域，文件→文件，单位=导入名）

| # | 源 → 目标 | 域 | 名数 |
| ---: | --- | --- | ---: |
| 1 | `router_learning.py` → `services/summarizer.py` | 教→知 | 5 |
| 2 | `router_learning.py` → `services/insights.py` | 教→知 | 5 |
| 3 | `router_learning.py` → `services/learning_report.py` | 教→知 | 5 |
| 4 | `services/daily_plan.py` → `services/mistake_states.py` | 教→复 | 5 |
| 5 | `services/variants.py` → `services/knowledge.py` | 教→知 | 5 |
| 6 | `services/mistakes.py` → `services/knowledge.py` | 复→知 | 4 |
| 7 | `router_courses.py` → `services/research.py` | 教→聊 | 3 |
| 8 | `router_review.py` → `services/knowledge.py` | 复→知 | 3 |
| 9 | `services/daily_plan.py` → `services/review_queue.py` | 教→复 | 3 |
| 10 | `services/documents.py` → `services/parsing.py` | 资→入 | 3 |

解读：耦合是**弥散**的（103 对里最大 5 个名），没有单点大爆炸。真正的边界问题是**教域在读知域的报表服务**（#1-3 都在 `router_learning.py`），本质是 `router_learning.py` 自己 23 个端点跨了 3 个命名空间（§2.2）。

### 1.5 共享耦合面（P2）：`models.py` 被 92 个模块导入

| 模块 | 被导入次数（in-degree） | 行数 |
| --- | ---: | ---: |
| `models.py` | **92** / 116 | 834 |
| `config.py` | 62 | — |
| `schemas.py` | 41 | 1,460 |
| `db.py` | 33 | 331 |
| `services/documents.py` | 30 | 245 |
| `services/knowledge.py` | 23 | 363 |
| `llm.py` | 21 | 350 |
| `curation_models.py` | 19 | — |

`models.py` + `schemas.py` 合计 2,294 行、被 133 个模块引用 —— 这两个文件是"拆了收益最大、但谁也躲不开"的公共面，拆法必须走 **re-export facade**（§3、§8）。

---

## 2. Router 重叠（P1 1 条 + P2 2 条）

### 2.1 端点清单总览

- **34 个 router 文件 / 35 个 APIRouter 对象 / 209 个端点**（AST 装饰器计数，非运行时路由表）。
- 端点密度 Top：`router_learning` 23、`router_documents` 16、`router_courses` 14、`router_review` 10、`router_words` 10、`router_categories` 9、`router_chat` 9、`router_knowledge` 9、`router_papers` 9、`router_quizzes` 9、`router_curation` 8、`router_writing` 8。
- 精确重复（同 method + 同 path）：**0 处** —— 没有真撞车，重复都是"语义重复"。

### 2.2 命名空间多主（P2）

| 命名空间 | 端点数 | 拥有者 |
| --- | ---: | --- |
| `/subjects` | 8 | `router_subjects` 4、`router_archive` 2、`router_learning` 2 |
| `/courses` | 15 | `router_courses` 14、`router_learning` 1（`create_blocks`） |

一个 router 发多个命名空间的文件 5 个：

```text
router_learning.py : ['courses', 'learning', 'subjects']   ← 730 行 / 23 端点 / 3 命名空间
router_system.py   : ['health', 'orchestrator', 'stats', 'system']
router_archive.py  : ['archive', 'subjects']
router_quizzes.py  : ['quizzes', 'variants']
router_words.py    : ['wordbook', 'words']
```

`router_learning.py` 是 `ARCHITECTURE.md` 自己承认的"混合协调入口"：23 个端点里混了计划、报表、PDF 导出、助教人设、讲义块、检查点、事件、草稿、日/周洞察 9 类职责。

### 2.3 语义重复入口（P1）：复习/今日任务有 4 套入口

| 入口 | 文件 | 端点 | 实际职责 |
| --- | --- | ---: | --- |
| `/review/*` | `router_review.py` | 10 | 到期队列、配额、延期、作答、SRS 历史 |
| `/retention/*` | `router_retention.py` | 5 | 延迟复测排期/到期/判定（事实存 `learning_events.detail`） |
| `/today` | `router_today.py` | 2 | 旧今日队列（复习+生词+薄弱知识点） |
| `/cram/today` | `router_cram.py` | 1 | 冲刺优先队列 |
| `/learning/plan` | `router_learning.py` | 1（+1 完成） | **新**每日计划（预算+理由链） |

证据：`/today` 与 `/learning/plan` 都在算"今天做什么"，但口径不同 —— `router_today.py:64` 用 `due_queue(db, timestamp=timestamp)`（无配额），`services/daily_plan.py:336` 用 `due_queue(...)` **带配额与理由链**；前端 `frontend/src/api/client.ts` 同时保留两套调用（`today: () => we("/today")` 与 plan 接口）。**同一屏两个"今日"**，配额与排序会不一致。

复习侧同理：`/review/items`、`/retention/due`、`/today`、`/cram/today` 四个"到期列表"，前端全都还在用（`/review/items` 1 处、`/retention` 2 处、`/today` 5 处、`/cram/today` 1 处）。

### 2.4 别名端点（P2）

```python
# router_mistakes.py:45-46   —— 旧施工摘要别名，include_in_schema=False（有意保留）
@router.post("/{mistake_id}/correction")
@router.post("/{mistake_id}/correct", include_in_schema=False)
def correct_mistake(...)

# router_mistakes.py:63-64   —— 同上
@router.post("/{mistake_id}/redo-verification")
@router.post("/{mistake_id}/redo", include_in_schema=False)

# router_system.py:29-30     —— 这条没有 include_in_schema=False，两个都在契约里（真重复）
@router.get("/orchestrator/stats")
@router.get("/system/orchestrator/stats")
def orchestrator_stats(): ...
```

`mistakes` 的两组是**有注释的兼容别名**，可留；`router_system` 的 `/orchestrator/stats` 与 `/system/orchestrator/stats` 是 S3 新增时的双挂，**建议删前者**（前端未引用，可直接删）。

### 2.5 近义但不建议合并（有理由）

- `/documents/{id}/reindex` 与 `/reparse`：前者重建索引、后者重跑解析，语义不同。
- `/quizzes/{id}/questions/{qid}/answer-correction` 与 `/knowledge-points/{id}/explain`：前者改答案、后者补解释，目标不同。
- `/mastery/map`（1 端点薄封装）与 `/knowledge-points`（9 端点）：读数聚合 vs 事实 CRUD，可共存，但见 §4.1 的口径冲突。

---

## 3. 巨石文件内部结构（P1）

三份文件都能按域切，且都有**现成的天然切割线**。当前 `docs/QUALITY-EXEMPTIONS.md` 已登记它们（到期 2026-12-12），拆分后即可移除登记。

### 3.1 `schemas.py` — 1,460 行 / 158 类 / 0 函数

通篇只有 1 处分节注释（L1300），但**类的排列本身就是按域分块的**，切割线：

| 行段 | 内容 | 归属 | 行数 |
| --- | --- | --- | ---: |
| 1–24 | `Output`/`OK`/`Timestamp`/`QuestionType`/`Nonempty` | shared | 24 |
| 26–238 | Document / ArchiveJob / Text / URL / Arxiv / Chat 会话上下文 | 资 + 聊 | 213 |
| 236–395 | Question / Quiz / Evidence / GradeResult / Variant | 教 | 160 |
| 401–547 | Course 全套 | 教 | 147 |
| 550–620 | Review / Attempt / Stats / Settings / Defer / History | 复 | 71 |
| 623–710 | Cards / Search / Health / Stats | 教+资+shared | 88 |
| 706–839 | Subject / KnowledgePoint / Evidence / DocumentSummary | 资 + 知 | 134 |
| 842–957 | Mistake / Word / WordReview / Cram | 复 | 116 |
| 960–1297 | Writing / Assistant / LectureBlock / Checkpoint / Event / Draft / Insight | 教 | 338 |
| 1300–1460 | T41 错题三态 + 计划（含文件尾 `model_rebuild`） | 复 | 161 |

**建议切 6 份**：`schemas/common.py`（24 行）、`content.py`（资+聊）、`teaching.py`（教，含 course/writing/block，约 645 行）、`review.py`（复，约 350 行）、`knowledge.py`（知，约 90 行）、`quiz.py`（教·题与测验）。`schemas.py` 保留为 `from .common import *` 式的 re-export 门面，**调用方零改动**（41 个模块依赖它，必须走门面）。

### 3.2 `models.py` — 834 行 / 56 个顶层定义

无分节注释（仅 L576 一处 T40 说明），域归属可从表名与 `ARCHITECTURE.md` 唯一确定：

| 行段 | 内容 | 归属 |
| --- | --- | --- |
| 15–51 | `now`/`new_id`/`Base`/`Identity`/`Owned`/`Created`/`User` | shared 基座 |
| 54–76 | `LearnerProfile`(知) / `Subject`(资) / `Chapter`(资) | 混合，需分开 |
| 79–168 | Document / PaperAnalysis / PaperComparison / Chunk / ArchiveJob | 资 |
| 171–199 | ChatSession / ChatMessage / WebUsage | 聊 |
| 202–267 | Quiz / Question / GoodQuestion / QuestionVariant / QuizAttempt / AnswerCorrection | 教 |
| 270–327 | ReviewItem / UserSettings / ReviewHistory(复) + **Card(教)** | 混合 |
| 330–371 | KnowledgePoint / Analogy | 知 |
| 379–430 | KnowledgeEvidence / TodayKnowledgeCompletion / KP 关联表 | 知 |
| 433–467 | UserWord / WordExampleCache / WordReview | 复 |
| 470–503 | WritingTask / WritingSubmission / IdempotentRequest | 教 + shared |
| 506–573 | Course / CourseLesson(教) + DailyQuote / QuoteFavorite / QuotePreference(资) | 混合 |
| 584–671 | SubjectAssistant / LectureBlock / LearningEvent / BlockAttempt | 教 |
| 674–738 | KnowledgeNote / KnowledgeDraft / LessonPoint | 知 |
| 741–797 | MistakeState / DailyTaskCompletion | 复 |
| 800–834 | TeachingSession / SessionTurn | 教 |

**建议切 6 份**：`models/base.py`（L15–51）、`content.py`（资）、`chat.py`（聊）、`teaching.py`（教）、`review.py`（复）、`knowledge.py`（知），`models/__init__.py` re-export。
**约束与风险**：SQLAlchemy 的字符串外键（`ForeignKey("subjects.id")`）依赖**同一个 `Base` 注册表**；拆包时必须共享 `Base` 且保证 `__init__` 的 import 顺序覆盖所有表，否则 mapper 配置期才会报错（不是导入期）。项目无 Alembic，物理表名不变 → **无迁移风险**，但 `db.py` 的内联 ALTER 逻辑不受影响。

### 3.3 `services/teaching.py` — 1,080 行 / 46 个顶层定义

切割线非常干净（现有函数本身就成组）：

| 行段 | 内容 | 建议文件 |
| --- | --- | --- |
| 31–127 | 常量 + `DEPTH_RULES`/`STYLE_RULES` + `TEACHING_SYSTEM` 大段 prompt | `teaching_prompt.py`（97 行） |
| 128–283 | `_clip`/`teaching_system`/`teaching_out`/`checkpoint_out` 等装配与出参 | `teaching_shaping.py`（156 行） |
| 286–486 | 归一化：`normalize_checkpoints/options/true_false/choice/question`、`parse_teaching` | `teaching_normalize.py`（201 行） |
| 496–590 | 类比与变式：`_analogy_*`、`teaching_variants`、`_save_teaching_variant` | `teaching_variant.py`（95 行） |
| 593–889 | 生成主流程：`generate_block_teaching`、`self_check_questions`、降级与重试 | `teaching_generate.py`（297 行） |
| 904–1080 | 判分：`grade_checkpoint`、`classify_remedy`、`grade_teaching_question`、`teaching_feedback` | `teaching_grade.py`（177 行） |

同文件内的两个小刺：`DEPTH_RULES` 在 L47 定义后于 L55 **同名重绑定**（自变换）；`FORMAT_RETRY_LIMIT` 等重试常量只被 `_generate` 用。

### 3.4 `router_learning.py` — 730 行 / 23 端点（附带建议）

按职责可切成 4 个 router，路径完全不变：`learning/plan.py`（suggest + plan + complete + weekly-report + report + report.pdf，6 端点）、`learning/blocks.py`（blocks/teach/checkpoint/submit/start，5 端点）、`learning/events.py`（events、summarize、drafts、daily|weekly insights，9 端点）、`learning/assistant.py`（`/subjects/{id}/assistant` 2 端点，顺带解掉 `/subjects` 多主）。`POST /courses/{id}/lessons/{id}/blocks` 归还 `router_courses`。

---

## 4. 重复实现（P1 2 条 + P2 1 条）

### 4.1 掌握度：**四套表示 + 三套"薄弱"判据**（P1）

| # | 表示 | 位置 | 谁在用 |
| ---: | --- | --- | --- |
| 1 | **六档字符串（权威）** | `services/knowledge_evidence.py:19` `STATUSES = ("没接触过","见过","能跟做","能独立做","熟练稳定","能讲明白")` | `insights`（别名导入 `STATUS_ORDER`）、`mastery_map`、`learning_report`、`schemas` |
| 2 | 五档 legacy 字符串 | `models.py:344 legacy_understanding_status` + 迁移 `db.py:38-40`（`understanding_status='没接触过'` 后把旧值搬走） | `knowledge.py:330-332` 合并时继承 |
| 3 | 0–100 百分比浮点 | `models.py:341 mastery Float`、`knowledge.py:76 mastery_of()`、**SQLite UDF** `db.py:96 knowledge_mastery` | **13 处读**：`router_today.py:77-78`、`chat_context.py:38`、`cram.py:19`、`daily_plan.py:439`、`learning_report.py:180`、`learning_suggest.py:96`、`profile.py:81` 等 |
| 4 | 六档字面量副本 | `services/daily_plan.py:50` `STATUS_ORDER = (...)` **逐字复制** #1 | 仅 `daily_plan` 自己 |

第 3 套还有**两个写入/派生入口**：`knowledge.py:104` 走 `atomic_update`，`knowledge.py:109` 直接赋值（detached 分支），`knowledge.py:309` 合并时直接算 —— 逻辑自洽，但"存储的派生值"意味着任何漏调用 `touch()` 的路径都会让百分比停在 50.0。

"薄弱"判据有三套，**互相不等价**：

```python
# A. router_today.py:77   旧百分比 + 错次数
weak = [p for p in ... if p.mastery < 60 or p.wrong_count >= 3]

# B. services/learning_report.py:178   六档前两档
weak = sorted((p for p in points if p.understanding_status in insights.STATUS_ORDER[:2]), ...)

# C. services/profile.py:59   mastery_of() 百分比前 3
[kp for kp in ...]  # weak_points(limit=3)
```

→ 同一用户会看到"今日任务的薄弱知识点"和"学习报告的薄弱点"**不是同一批**。

**结论（保留/删）**

- **保留 #1**：六档 + `add_evidence` + `recompute_understanding` 是唯一有证据门控的实现（一次最多晋升一档、跳档压回、幂等键），整套别动。
- **删 #4**：`daily_plan.py:50` 改成 `from .knowledge_evidence import STATUSES as STATUS_ORDER`（1 行，零风险）。
- **降级 #3**：把 `mastery` 明确标为"仅展示用派生值"，由 `mastery_of()` 现算或由 `touch()` 唯一维护；不允许再出现第 4 个读它的判据。
- **统一"薄弱"**：只留 B（六档口径），把 `router_today.py:77` 与 `profile.weak_points` 改成调用它。**这是本轮最值得先修的一处语义分叉**。
- **#2 不动**：legacy 列是迁移期数据，随 `legacy_understanding_status` 自然清零即可删。

### 4.2 复习调度：**四套算法 + 四种到期存储**（P1）

| 实现 | 位置 | 存储 | 算法 |
| --- | --- | --- | --- |
| SRS（ReviewItem） | `services/srs.py:9` `INTERVALS = (1,3,7,14,30)` | `review_items.interval_days/due_at/ease` | 固定间隔阶梯 + ease 微调 |
| 生词本（UserWord） | `services/wordbook.py:323-330` | `user_words.interval_days/due_at/ease` | SM-2 式：`interval * ease`，忘了 `*0.6`，错则 `ease-=0.2` |
| 延迟复测 | `services/retention.py:81 schedule_check()` | **`learning_events.detail` JSON 里的 `due_at`** | 天数偏移（默认 3 天），无 ease |
| 错题复做 | `services/mistake_states.py:824 redo_due()` | `mistake_states.redo_at` | 由三态状态派生 |
| 汇总消费 | `services/daily_plan.py:336,404`、`router_today.py:64`、`router_system.py:43` | — | 把上面几路 merge 成计划 |

**结论**：这四套**不是同一个职责**——SRS 管复习节奏、wordbook 管生词、retention 管理解复测、mistake 管复做，`mistake_states.py:1-6` 已明确写"不改 SRS"。所以**不建议合并算法**，只做两件事：
1. `retention` 的到期时间从 JSON 提到真实列（`learning_events` 上加索引列），否则 `due_retention()` 全表扫 JSON、且无法建索引（P2）；
2. 到期汇总抽一个 `due_service`，让 `/today`、`/learning/plan`、`/stats`、`/review/stats` 用同一份计算，消除 §2.3 的口径差。

### 4.3 状态机：**五套并行，不算重复但缺统一登记**（P2）

| 状态机 | 位置 | 状态集 | 约束 |
| --- | --- | --- | --- |
| 教学阶段 | `services/session_machine.py:21` | `diagnose→teach→checkpoint→practice→variant→summarize→retest` | 代码内元组 |
| 错题三态 | `models.py:741 MistakeState` | `pending/corrected/redo_passed` | **有 DB `CheckConstraint`**（好） |
| 复习 SRS | `models.py:280 ReviewItem` | `status` 字符串自由 | 无约束 |
| 资料治理作业 | `services/curation_queue.py` + `curation_models.py:15` | job `queued/running/...`；item `pending/...` | 两个枚举在同一域 |
| 编排流水线 | `services/orchestrator.py`（新） | generator→reviewer→revision→reviewer | 无持久化（明确"no DB writes"） |

**结论**：状态机本身**没有重复**，值得修的是 `ReviewItem.status` 没有 `CheckConstraint`（对比 `MistakeState` 有，说明后者是新写法、前者是旧写法）。**保留 mistake_states 的三态独立设计**（它有意不并入 SRS，理由是"调度状态不等于作答证据"，见文件头 L1-6）。

### 4.4 证据写入：**已经收敛，别动**（好消息）

- `KnowledgeEvidence` 的**唯一**构造点：`services/knowledge_evidence.py:143`（`add_evidence`）。
- 所有上层都走它：`router_knowledge.py:113`、`knowledge_evidence.py:158/245/288/299/334/352/357/369`、`mistake_states.py:768`。
- 唯一状态推进：`recompute_understanding`（含跳档压回、幂等 key、legacy 校验）。

**但一次错答会写 4 张表 / 走 3 个服务**（`router_quizzes.py:212-250`）：

```python
record_wrongs(db, wrong)                    # → review_items (SRS)       L212
record_quiz_errors(db, wrong, user_id)      # → 题目错误统计              L213
record_question_evidence(...)               # → knowledge_evidence        L228
record_wrong_answer(...)                    # → mistake_states (三态)     L244
```

这是 T41 迁移期的**有意双写**（"SRS 不外改，另起三态"），不改；但它是 §8 里"外来入口要收敛"的根源：任何新入口（复习、讲义块、变式）都必须记得**同时**打这几路，漏一路就产生口径差。

---

## 5. 死代码（P2 4 条）

方法：AST 收集全部函数定义，排除带装饰器的入口（路由/校验器/异常处理器），统计跨 `backend/app` + `tests` + `scripts` + `frontend/src`（163 文件）的引用；模块级再按导入图算入度。

### 5.1 真死函数：3 个

| 位置 | 函数 | 证据 |
| --- | --- | --- |
| `services/orchestrator.py:295` | `arun_question_pipeline()` | 2 行 async 包装，全仓 0 引用（同步版 `run_question_pipeline` 已被 `quiz.py:116` 使用，S3 **已接线**，只是 async 入口没人调） |
| `services/orchestrator.py:80` | `Step.to_dict()` | 0 引用（遥测走 `asdict`，见 `record`） |
| `services/quiz.py:252` | `record_wrong()` | 单条包装，0 引用；调用方都用 `record_wrongs()`（复数）或 `mistake_states.record_wrong_answer()` |

### 5.2 零导入模块：1 个（不算真死）

- `services/mistake_migration.py`（289 行）：零导入，但 `ARCHITECTURE.md` 明确登记为"离线迁移，显式 CLI 入口"，`if __name__ == "__main__"` 存在。**属于一次性迁移脚本**，建议留在 `scripts/` 或加 `# one-off` 标注，而不是删。

### 5.3 无消费方的接口：1 个

- `router_curation.py`：**8 个端点、前端 0 处引用**（`grep -rl "curation" frontend/src` → 0 文件；`tests` 也无 HTTP 调用）。S2 资料治理 UI 尚未落地，这是并行任务在飞的部分，**以快照为准是"已上线 API、无调用方"**。

### 5.4 不是死代码（避免误杀）

- 34 个 router 文件全部被 `main.py` 注册，35 个 APIRouter 对象全部注册、无重复注册（检查器已证）。
- 206 个"只被外部调用、不在本模块调用"的函数是**正常的服务公共 API**（如 `get_db` 199 次、`get_llm` 130 次、`init_db` 48 次）。
- 63 处**函数体内懒导入**不是死代码，但记一条（P2）：`router_research.py:23` 在函数里 `from .router_documents import download`（router→router 的循环依赖规避）、`router_quizzes.py:236` / `router_review.py:112` 在函数里导入 `mistake_states`。这些是"循环依赖已经存在"的信号。

---

## 6. 异常与日志（P1 1 条 + P2 1 条 + P3 1 条）

### 6.1 异常处理：干净（P3）

| 指标 | 数量 | 评价 |
| --- | ---: | --- |
| 裸 `except:` | **0** | 好 |
| `except Exception` 后 `pass` | **3** | 全部合理，见下 |
| 无 `noqa`/`type: ignore` 滥用 | `noqa` 3 / `type: ignore` 0 | 好 |
| `TODO/FIXME/HACK` | **0** | 好 |
| `ruff check backend` | **All checks passed**（E4/E7/E9/F 全绿） | 好 |

3 处静默 `pass` 我逐个看过，**都该留**：

| 位置 | 上下文 | 判断 |
| --- | --- | --- |
| `main.py:78` | `except asyncio.CancelledError: pass`（lifespan 关闭清理 `curation_recovery`） | 标准写法 |
| `services/downloads.py:54` | `except OSError: pass`（`socket.inet_aton` 探测是否 IP 直连） | 控制流，非吞错 |
| `services/ocr_calibrate.py:212` | `except RuntimeError: pass  # The worker finished and closed the loop at the deadline.` | 有注释说明 |

错误响应也集中：`main.py` 的 7 个 `@app.exception_handler`（`http_error`/`validation_error`/`stale_record`/`resource_limit`/`no_search`/`unexpected_error`/…）统一出口，好设计。

### 6.2 日志：近乎真空（P1）

| 指标 | 数量 |
| --- | ---: |
| 全后端 `logger.*` 调用 | **11 条**（`warning` 4 / `info` 4 / `exception` 3） |
| 116 个模块中**完全没有 logger** | **102 个（88%）** |
| 捕获异常但**一条日志都不打** | **185 处** |
| `print()` | 1 处（`mistake_migration.py:284`，CLI 报告，合理） |

样例（185 处中的代表，全部是"吞了但不说"）：

```text
backend/app/db.py:329            except Exception:
backend/app/llm.py:84            except Exception:          # 模型失败
backend/app/llm.py:57            except Exception:
backend/app/router_documents.py:289  except Exception:      # 上传/入库
backend/app/services/adaptive.py:175 except Exception:      # 难度决策
backend/app/services/adaptive.py:215 except Exception:
backend/app/services/archive.py:348  except (KeyError, TypeError, ValueError, AttributeError)
```

全部 24,262 行里只有 11 条日志，意味着：**索引失败、归档失败、模型降级、OCR 超时在日志里几乎不可见**。其中 `except IntegrityError` 有 11 处是"并发唯一键竞争→读胜出结果"的**正常路径**，不该打 error，但应当至少 `debug`。

**建议**（P1，1h）：先给三条链路补结构化日志 —— `services/archive.py`（作业失败）、`services/retrieval.py`+`services/chat.py`（检索降级）、`services/quiz.py`+`orchestrator`（编排降级）。不必全量补。

### 6.3 Curation 语义重复的一处细节（P2）

`curation_queue.py` 与 `curation_models.py` 各自有 `status` 枚举（job 的 `queued/running` vs item 的 `pending`），命名不一致但职责不同；`curation_gc.py:151` 又引入第三种运行记录 `CurationGcRun`。属资域内部状态偏多，建议统一前缀（P3）。

---

## 7. 依赖健康（P2）

### 7.1 声明与安装现状

`backend/requirements.txt`（13 条）+ `backend/requirements-embeddings.txt`（2 条）；**无 lockfile、无 hash、无 pip-audit 入 gate**。

| 包 | 声明版本 | 实际安装 | 备注 |
| --- | --- | --- | --- |
| fastapi | 0.115.6 | 0.115.6 | 2024-12 版本 |
| sqlalchemy | 2.0.36 | 2.0.36 | 2024-11 版本 |
| pydantic | 2.10.4 | 2.10.4 | 2024-11 |
| openai | 1.59.3 | 1.59.3 | 2025-01 |
| numpy | 2.2.1 | 2.2.1 | 2024-12 |
| pdfplumber | 0.11.10 | 0.11.10 | 2025-01 |
| rapidocr_onnxruntime | 1.4.4 | 1.4.4 | 2024 年停更分支 |
| trafilatura | 2.0.0 | 2.0.0 | 2024-12 |
| pytest | 8.3.4 | 8.3.4 | 2024-12 |

**停滞判断**：全部主依赖钉在 2024-12 ~ 2025-01，距审计时点约 **22 个月**无升级；Python 3.12.10（与依赖兼容）。这不是"必须立刻升"，但**没有锁文件 + 没有漏洞扫描入 gate** 意味着"想升的时候不敢升"。

### 7.2 重复/多余安装（P2，可直接收口）

| 现象 | 证据 | 建议 |
| --- | --- | --- |
| **两套 OCR 栈并存** | `rapidocr==3.10.0`（`Required-by:` 空）与 `rapidocr-onnxruntime==1.4.4`（声明依赖）；代码只 `import rapidocr_onnxruntime`（1 文件） | 卸 `rapidocr`（v3），保留 onnxruntime 版；否则未来误用会漂移 |
| **opencv 双装** | `opencv-python==5.0.0.93`（rapidocr-onnxruntime 拉）与 `opencv-python-headless==5.0.0.93`（rapidocr 拉） | 同上，卸 v3 后自动少一个 |
| **4 个 PDF 库** | `pdfplumber`(+`pdfminer.six`)、`pypdfium2`、`pypdf` | 前两个是 pdfplumber 依赖链，合理；`pypdf` 见下 |
| **`pypdf` 未声明但被测用** | `tests/test_documents.py:6`、`tests/test_backend_p1.py:13` 用 `PdfWriter`；`pypdf==5.1.0` 不在任何 requirements（`Required-by:` 空） | 加进 dev 依赖（`requirements-dev.txt`），否则换机器跑测试会缺包 |
| `loguru` / `requests` 装了但代码不用 | `loguru` 由 fastembed 拉；`requests` 由 fastembed+rapidocr 拉；`backend/app` 内 0 直连 import | 不用动（传递依赖），但别误以为项目有 requests 可用 |
| `ruff` 不在 requirements | 门禁里缺了会现场 `pip install` | 可接受，但建议显式进 dev 依赖 |

### 7.3 未使用依赖：0 个

声明的 13 个包**全部有真实 import**（`numpy` 6 文件、`trafilatura` 2、`rapidocr_onnxruntime` 1、`docx` 2、`bs4` 7、`openai` 1、`httpx` 29、`pdfplumber` 3、`fastembed` 1、`PIL` 7）。`ruff` 的 F401 也是绿的，没有僵尸 import。

---

## 8. 拆分 / 收敛建议清单（按性价比排序）

> 排序依据：收益 ÷（工时 × 冲突风险）。**冲突风险**按当前工作区脏文件计算（并行任务正在改 `config.py`、`router_system.py`、`services/curation*.py`、`orchestrator_*.py`、`quiz.py`、`frontend/*`）。

| # | 动作 | 级别 | 工时 | 文件冲突风险 | 说明 |
| ---: | --- | --- | ---: | --- | --- |
| 1 | **补登记 4 个模块 + 把 `check_architecture.py` 接进 `quality_gate.py`** | P0→关 | 1h | **低**（只碰 `docs/ARCHITECTURE.md`、`scripts/quality_gate.py`，并行任务没动） | 关掉唯一 P0；从此"漏登记"能被门禁挡住。注意 `orchestrator_*.py` 收口时若改名要再跟一次 |
| 2 | **删 3 个死函数**（`orchestrator.py:295,80`；`quiz.py:252`） | P2 | 0.5h | **中**（`quiz.py` 正在被改，建议等 S3 收口） | 可先只删 orchestrator 两个 |
| 3 | **统一"薄弱"判据到六档**（`router_today.py:77`、`profile.weak_points`） | P1 | 1h | **低**（`router_today.py` 不脏） | 消除用户可见的语义分叉；顺手删 `daily_plan.py:50` 的字面量副本（改 import） |
| 4 | **`schemas.py` 拆 6 模块 + 门面 re-export** | P1 | 2–3h | **低** | 41 个导入方零改动；拆完移除 QUALITY-EXEMPTIONS 登记（1460 行，到期 2026-12-12） |
| 5 | **`services/teaching.py` 拆 5 模块 + 门面** | P1 | 2–3h | **低**（teaching.py 不脏） | 切割线已列在 §3.3；`teaching.py` 保留 re-export，调用方零改动 |
| 6 | **`router_learning.py` 拆 4 个 router** | P1 | 3–4h | **低**（不脏） | 路径不变、前端零改动；同时解掉 `/subjects` 与 `/courses` 多主（§2.2） |
| 7 | **日志补三条链路** | P1 | 1–2h | **低** | archive / retrieval+chat / quiz+orchestrator；先 `logger.info/exception` 各 10 处，不做全量 |
| 8 | **`models.py` 拆 6 模块 + 门面** | P1 | 3–4h | **中**（models 被 92 模块导入；拆错会在 mapper 配置期炸） | 必须共享 `Base`、保证 import 顺序；建议**单独一批**做，做完立刻跑 `pytest -q` 冒烟（本审计未跑） |
| 9 | **依赖收口**（卸 `rapidocr`、补 dev 依赖 `pypdf`、加 `pip-audit` 到 gate） | P2 | 2h | **低**（改 venv，不改代码） | 卸包前先 `pip check`；建议先在副本环境验证 OCR 仍工作 |
| 10 | **复习/今日入口收敛**（`/today` → `/learning/plan`；抽 `due_service`） | P1 | 4–6h | **高**（`frontend/src/api/client.ts`、页面、`router_learning.py`、`daily_plan.py` 都可能被并行任务碰） | 需要前端协同；建议 S4 收口后做。先把 `/today` 标 deprecated 保接口 |
| 11 | `retention` 到期时间从 JSON 提到真实列 | P2 | 2h | **中**（`retention.py` 不脏，但涉及 `learning_events` 数据回填） | 顺手加索引；需写一次性回填 + 幂等 |
| 12 | `ReviewItem.status` 加 `CheckConstraint` | P2 | 0.5h | **低** | 对齐 `MistakeState` 的写法；SQLite 需重建表，注意 `db.py` 内联迁移 |
| 13 | 删 `/orchestrator/stats` 双路径 | P3 | 10min | **中**（`router_system.py` 正在改） | 保留 `/system/orchestrator/stats` |
| 14 | **`router_curation` 无消费方** → 等 UI 落地再评 | P2 | — | — | 并行任务在飞，不动 |

### 时间点提醒（会自己引爆）

`docs/QUALITY-EXEMPTIONS.md` 里两条登记的复核日是 **2026-11-26**（距今 13 天），且文件仍高于 600 行：

| 文件 | 当前 | 上限 | 到期 |
| --- | ---: | ---: | --- |
| `services/daily_plan.py` | 750 | 750 | **2026-11-26** |
| `services/mistake_states.py` | 848 | 848 | **2026-11-26** |

到期后 `quality_gate.py` 会判 `UNREGISTERED ... governance review required` → **门禁由绿转红**（`scripts/quality_gate.py:137`）。要么在 11-26 前拆（建议 #3 顺手拆 `daily_plan` 的"预算/选择"两块，正好与 §4.1 的判据统一同批做），要么续期。

---

## 9. 明确"不修也行"的项

这些我逐条看过，**不建议本轮动**，写下来避免别人重复劳动：

1. **3 处 `except ...: pass`**（`main.py:78`、`downloads.py:54`、`ocr_calibrate.py:212`）——标准写法或有注释，改了反而更差。
2. **`services/mistake_migration.py`（289 行）零导入** —— 显式一次性迁移 CLI，不是死代码；最多加个 `# one-off, do not import` 标注。
3. **`router_mistakes.py:45/63` 的别名端点**（`/correct`、`/redo`）—— 已 `include_in_schema=False` + 注释说明是旧摘要兼容，删了可能打回旧客户端。
4. **`legacy_understanding_status` 列与其读取** —— 迁移期数据，等自然清零再删，现在动它风险大于收益。
5. **`KnowledgePoint.mastery` 百分比列** —— 13 处在读，包含 `daily_plan.py:439` 的排序键；**不要试图删列**，只需按 §4.1 把"判据"收口，把它降级为纯展示值。
6. **四套复习算法** —— 它们服务四种不同事实（复习/生词/理解复测/复做），`mistake_states.py` 文件头已经解释了为什么不合并；统一它们会破坏 T41 的设计前提。
7. **`curation` 相关三套 status 枚举** —— 都在资域内部，跨文件一致性尚可，等 S2 收口再定名。
8. **`schemas.py` / `models.py` 不拆也能跑** —— 只是 2026-12-12 到期后门禁会红；如果月底排期紧，可以先只拆 `schemas.py`（收益/风险比最好），`models.py` 往后放。
9. **`docs/API.md` 陈旧**（66 条路由描述 vs 实际 209 端点，最后修改 11-07）—— 属文档债，不在本次后端结构范围；但它是"契约单一事实来源"的自称，值得单独一条任务。

---

## 附录 A：复现命令（全部只读）

```bash
# 快照
git rev-parse --short HEAD && git status --porcelain

# 领域边界（P0 证据）
python scripts/check_architecture.py          # exit=1，4 errors

# 静态质量
.venv/Scripts/python.exe -m ruff check backend    # All checks passed

# 端点清单 / 命名空间多主 / 跨域依赖 / 死码 / 日志
#   AST 脚本见 /tmp/audit/{ep,ns,full,dead2,logs,hubs,blocks}.py（未写入仓库）
#   关键口径：
#     - 端点 = router_*.py 里的 @router.<method>(path) 装饰器
#     - 跨域 = 相对导入解析后按 ARCHITECTURE.md 清点表比对域
#     - 死码 = 无装饰器函数 + 跨 backend/tests/scripts/frontend 零引用
```

## 附录 B：本轮未覆盖（留给下一轮）

- 未跑 pytest / 覆盖率（按要求避免抢 CPU）；`services` 层实际覆盖率未知。
- 未做函数圈复杂度 Top20（体检方案 A 项的一部分）。
- 未做数据层体检（索引缺失、外键完整性、`db.py` 内联迁移幂等性）—— **`db.py` 331 行里全是启动期 ALTER，这是下一个最值得单独审的面**。
- 未审前端（`client.ts` 1275 / `types.ts` 1411 / `LearningPage` 1382 同样超限）。
