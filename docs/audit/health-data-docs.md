# 数据完整性 · 文档一致性 · 测试与门禁 健康审计

| 项 | 值 |
|---|---|
| 审计时间 | 2026-11-13 19:11–19:25（Asia/Shanghai） |
| git HEAD | `a980b50`（工作区另有 27 个已修改 + 13 个未跟踪文件，属 4 路并行任务，未提交） |
| 审计对象 | `data/study.db`（只读 URI `mode=ro` + `PRAGMA query_only=ON`）、README/STATUS/ARCHITECTURE/RELEASE-CRITERIA/QUALITY-EXEMPTIONS、`tests/`、`docs/checkpoints/`、git 索引 |
| 审计方式 | 只读；未改代码/数据、未 commit、未运行全量 pytest（仅 `pytest --collect-only`） |
| 关键前提 | **DB 是活库**：8000 服务（PID 20492）在跑，审计开始瞬间（19:11:49）刚完成一次导入（新增 1 资料 / 24 片段）。下所有 DB 数字均为 **19:17:40 快照**；前后两次取值确有变化（documents 38→39、chunks 883→907、curation_items 25→64），故文中数字以快照为准。 |

**方法局限**：断言强度用静态正则统计（`^\s*assert`），前端用例的断言在 `tests/*.cjs` 里，Python 侧计数会低估；行数按物理行统计，与 `quality_gate.py` 规则一致；未做 `pytest --cov`（会写 `.coverage` 且耗时）。

---

## 一、一页结论

| 维度 | 结论 | 最高级别 |
|---|---|---|
| DB 完整性 | **结构与关联健康**：`integrity_check=ok`、`foreign_key_check` 0 条、孤儿 0、分类无环、知识点无重名；问题集中在索引/双轨遗留 | **P1**（掌握度双轨） |
| 数据漂移 | **STATUS 的「真实数据」表 10 项中 6 项已不符**，另有 2 处元数据自相矛盾 | **P1** |
| README 漂移 | 版本停在 **Beta 1.12**（当前 1.21），测试数、页面数、路线图均过期 | **P1** |
| 测试有效性 | 84 个测试文件 / 2454 收集；"只断 200"仅 **3.0%**，断言强度高于预期；但存在 skip 静默、并发路径被 stub、无覆盖率门槛 | P2 |
| 门禁有效性 | 行数门禁**确实拦得住**（两次 FAIL 证据齐全），但拦不住覆盖率/架构/文档漂移/隐私/测试被跳过 | **P1** |
| 留档完整性 | 开发日志 1.0–1.21 齐全；检查点缺 11-11；11-13 关键检查点未提交；承诺的门禁日志不存在 | P2 |
| 安全与隐私 | 无邮箱/学号/姓名/API key 泄漏；**但有 3 份真实学习 DB 快照（32MB）被 git 跟踪**，且随 1.20.1 发布提交进入历史 | **P0** |

计数：**P0 × 1，P1 × 4，P2 × 9，P3 × 8**。

---

## 二、DB 完整性（只读查询）

### 2.1 规模概览（19:17:40 快照）

| 表 | 行数 | 表 | 行数 |
|---|---:|---|---:|
| documents | 39 | knowledge_points | 295 |
| chunks | 907 | kp_documents | 258 |
| chunk_fts | 936 | kp_questions | 4 |
| subjects | 7 | questions | 34 |
| categories | 12 | knowledge_evidence | 12 |
| courses | 8 | review_items | 4 |
| course_lessons | 32 | review_history | 0 |
| chapters | 15 | mistake_states | 0 |
| lecture_blocks | 29 | curation_items / jobs | 64 / 4 |
| document_versions | 8 | 表总数 | **63** |

`PRAGMA integrity_check → ok`；`PRAGMA foreign_key_check → 0 行`；`study.db` 12.49MB + WAL 4.0MB。

### 2.2 孤儿 / 环 / 悬挂（全部为 0，健康）

| 检查 | SQL 结果 |
|---|---|
| chunks 无 document | **0** |
| documents 无 subject | **0**（7 学科 39 资料全部挂载） |
| kp_questions 指向不存在 kp / question | **0 / 0** |
| kp_documents 指向不存在 kp / document | **0 / 0** |
| documents.chapter_id 悬挂 | **0** |
| chapters.subject_id 悬挂 | **0** |
| categories 自引用 / 父不存在 / 环 | **0 / 0 / 0**（树深 0–1，最大 2 层） |
| course_lessons.quiz_id 悬挂 | **0** |
| 空 chunk 正文 / (document_id,ordinal) 重复 | **0 / 0** |

分类树实际 12 节点：数学(高数/线代/概率论)、计算机(蓝山 Python/红岩 Go/结构化程序设计/计算机网络/数据结构)、英语(英语四级)。7 学科 `category_id` 全非空。

### 2.3 重复资料（P2）

| 发现 | 证据 |
|---|---|
| **6 篇 lesson-05 分节文档与「lesson-05 计算机网络基础（完整讲义）」逐字重复** | 讲义 76 chunks 中 **32 条**与 6 篇分节完全同文（约 42%）：`lesson-05-4 (1_2)` 12/17、`lesson-05-5 net (1_2)` 10/19、`lesson-05-2` 4/6、`lesson-05-3` 4/7、`lesson-05-4 (2_2)` 2/4。归并报告已声明"6 篇待用户确认归档"，属**已知待办**而非事故 |
| **同一份高数习题存在两版** | `高等数学 一单元习题（图片转写）`（22 chunks/11,183 字）与 `（图片转写·纠错版）`（24 chunks/12,453 字），字符相似度 **0.742**，逐字 chunk 重叠 0（重新转写而非增量修改）。纠错版由 19:11 的 `scripts/import_math_ocr_corrected.py` 新导入，**旧版未删除** |
| 重复知识点 | 295 个 KP 按"去标点/空白/大小写"归一后**无同名组**；同科名相似度 ≥0.86 仅 `FIN_WAIT_1状态 / FIN_WAIT_2状态` 1 对（语义不同，正常） |
| 同名文件 / 重复 chunk 文本 | documents.filename 无重名；跨文档完全同文 chunk 仅 10 组（均属上述 lesson-05 现象） |

### 2.4 其他一致性问题

| # | 级别 | 问题 | 证据 |
|---|---|---|---|
| D1 | P2 | **FTS 索引比 chunks 多 29 行孤儿**（5 个已删除文档的片段仍在 `chunk_fts` 中） | `chunk_fts=936` vs `chunks=907`；`SELECT COUNT(*) FROM chunk_fts f WHERE NOT EXISTS(SELECT 1 FROM chunks c WHERE c.rowid=f.rowid)` → **29**，涉及 5 个不存在的 document_id。检索层 `retrieval.py:87` 用 `JOIN chunks`，不会返回幽灵结果，但污染 BM25 语料统计、虚增索引；删除路径 `documents.py:100` 有清理，归并批显然漏了 5 篇 |
| D2 | **P1** | **掌握度双轨**：295/295 个 KP 的 `mastery` 全为 **50.0**（无活动基线值，`models.py:341` 默认 50），但百分比链路仍在生效：`cram.py:19-22` 以 `<60` 判薄弱/`<40` 判危险、`daily_plan.py:439` 按 mastery 排序、`router_today.py:77` 以 `<60` 选薄弱点；而 `RELEASE-CRITERIA.md:12` 声称"旧五级/百分比链路已删除" | 全部 295 行 `mastery=50.0`；6 条六档里 294 个"没接触过"、1 个"能跟做"；`cram` 会把 295 个点全部计入 weak |
| D3 | P2 | **12 个 KP 的旧五级标签与新六档矛盾**，且旧字段仍参与判定 | `legacy_understanding_status`：熟练掌握 3 / 基本掌握 5 / 初步理解 4，同时 `understanding_status=没接触过`；`knowledge_evidence.py:72-75` 用旧标签做 calibrated 的 unsupported 判定 → 这 12 点因此长期"待校准"（`calibrated` 0 的正好 13 个）。数据修复脚本 `applied.json` 有意保留了旧字段（13 条 KP 变更） |
| D4 | P3 | DB 默认值用了非六档词汇 | `sqlite_master` 中 `understanding_status VARCHAR(20) DEFAULT '未接触'`，而六档词表是"没接触过/见过/能跟做/能独立做/熟练稳定/能讲明白"；`daily_plan.py:437` 被迫把 `未接触/初步理解` 加进白名单兼容 |
| D5 | P3 | 证据与计数器两套账 | `knowledge_evidence` 12 条（8 错 4 对）全挂在同一个 KP `296bfc57 第1讲 Go 基础语法` 上，但该点 `wrong_count=0 / review_count=0`（六档流程不回写旧计数器）；`review_history` 0 行 |
| D6 | P3 | 映射覆盖率偏低 | 37/295 KP 无任何 `kp_documents` 关联（12.5%）；30/34 题无 `kp_questions` 关联（仅 4 题挂到同一 KP） |

> 说明：D2/D3 不是"数据坏了"，而是**新旧两套掌握度模型并存**：六档在推进（1 个点到"能跟做"），百分比冻结在 50，同时有 8 处代码仍按百分比做决策。这属于"迁移未收口"，不是本次数据事故。

---

## 三、数据漂移：STATUS §四「真实数据」 vs DB 实际（P1）

`docs/STATUS.md:55-67` 的数字是 **11-12 22:02 发布 1.21 时的快照**，之后发生了两次有据可查的数据变更：

- **11-13 18:40–18:47 红岩 lesson-05 归并**：`docs/design/hongyan-merge-report.md` 记录全库 49→38 资料、813→883 片段；
- **11-13 19:11–19:12（审计开始时）** OCR 纠错版导入：再 +1 资料 / +24 片段；
- **11-12 晚数据修复**（`scripts/data/learning-data-repair/applied.json`，状态 applied、31 处变更）：+1 KP、回填 12 条证据、4 条复习记录补映射、13 点待校准。

| STATUS 项 | 文档值 | DB 实际（19:17） | 差异 | 归因 |
|---|---|---:|---:|---|
| 学科 | 7 | 7 | ✅ | — |
| 分类节点 | 14 | **12** | −2 | 取消「软件工程」中间层（`git 6da5092`），软件工程导论直接挂计算机 |
| 课程 | 8 | 8 | ✅ | — |
| 资料 | 49 | **39** | −10 | 归并 −11，今日导入 +1 |
| 片段 | 813 | **907** | +94 | 归并 −21/+91，今日 +24 |
| 知识点 | 294 | **295** | +1 | 数据修复补 1 点 |
| 章节 | 15 | 15 | ✅ | — |
| 讲义块 | 29 | 29 | ✅ | — |
| 复习错题 | 5（均无映射） | **4（4/4 已映射）** | −1，状态已反转 | 修复报告 11-12 23:50 已确认"实际 4 条"，STATUS 未回填 |
| 材料库 | 126 文件 / 1.03GB | **141 文件 / 1.2GB** | +15 文件 / +0.17GB | 归并与 OCR 新增源文件；1.03GB 恰好是 `材料库.zip` 大小，口径混了 |
| 六档历史证据 | 0 | **12** | +12 | 修复脚本按原始 `created_at` 回填（11-09～11-12） |
| 待校准点 | 12 | **13** | +1 | 见上 |

**另有两处元数据自相矛盾**：

1. `STATUS.md:13` 写"最后更新：2026-11-12 22:02（Beta 1.21 发布）"，但文件 mtime 是 **11-13 19:07**、顶部已新增 11-13 的 S3 小节 → 时间戳与实际编辑不一致。
2. `STATUS.md:72` 引用的行数 `client.ts 1299 / types.ts 1444` 与现值（**1275 / 1411**，已下降）不符；`LearningPage 1360` 也未在已知问题里更新。

> 结论：漂移**不是造假**，是"数据动了、STATUS 没跟上"。但 STATUS 被 `PROJECT-CHARTER` 定义为恢复入口，其中"复习错题 5 条均无映射 → 每日计划为空"这条**已过期的故障描述**会误导下一轮排期（实际 4 条已映射、计划接口返回 6 条任务）。

---

## 四、README 漂移（P1）

| # | README 内容 | 现状 | 级别 |
|---|---|---|---|
| R1 | `README.md:3` **Beta 1.12**，日志链接只到 1.10/1.12 | 当前 **Beta 1.21**，`docs/` 下有 1.13–1.21 + 1.20.1 共 11 份新日志未链接 | P1 |
| R2 | `README.md:124` "当前状态：`77 passed`" | `pytest --collect-only` **2454 collected**；STATUS 基线 2379 passed | P1 |
| R3 | `README.md:91` "frontend/src/ 7 个页面" | 实际 `frontend/src/pages/*.tsx` **26 个** | P1 |
| R4 | `README.md:132-138` 路线图把"语义检索""学习计划与掌握度看板"列为未做 `[ ]` | 两者均已上线（`EMBEDDINGS`/`fastembed`、B1 六档 + `router_mastery` + 今日计划） | P2 |
| R5 | 功能清单停留在 1.12，无分类树、资料治理/curation、S3 编排开关、S4 页头 | 代码已有 34 router（含 `router_categories`、`router_curation`、`router_mastery`、`router_mistakes`） | P2 |
| R6 | `README.md:69-70` 文档了 `OCR_LLM_FIX` / `OCR_LLM_FIX_TIMEOUT` | `.env.example` 里**没有**这两个键；反过来 `.env.example` 的 `HOST/PORT/DATABASE_URL/DEFAULT_USER_ID/DEEPSEEK_MODEL/DEEPSEEK_BASE_URL` README 配置表未列 | P3 |

**与当前代码一致的部分（无需改）**：启动方式两种都有效（`start.bat` 存在且流程一致；`uvicorn app.main:app --app-dir backend` 与 STATUS 一致）；`cd backend && pytest` 有效（`backend/pytest.ini` 的 `testpaths=../tests`）；README 引用的 3 张截图均存在；技术栈、单用户/本地/数据不出机器的定位未变。

> `RELEASE-CRITERIA.md:41` 明确把"README/STATUS/ARCHITECTURE 与代码一致"列为 Beta 退出条件 A6，因此 R1–R3 是**验收项本身不达标**，不是"以后再说"。

---

## 五、测试有效性（P2，含 1 条 P1 门禁缺口）

### 5.1 规模与断言强度

| 指标 | 值 |
|---|---|
| 测试文件 | **84** 个 `tests/test_*.py`（任务书写 74 个，已增长 10 个；另有 11 个 `manual_*/frontend_*.cjs` 辅助脚本不计入） |
| 测试函数 | 1224 个 `def test_`；参数化后 **2454 collected**（`--collect-only`，0 收集错误） |
| assert 总数 | 5595 条 |
| **只断言 `status_code == 200`（无其他内容校验）** | **166 条 = 3.0%** |
| 抽样 20 个文件（按字母序系统抽样，步长 4） | 325 tests / 1424 asserts / **47 条只断 200 = 3.3%** |
| 全部断言都是"只断 200"的文件 | **0** |
| 完全没有 assert 的文件 | **0** |
| `time.sleep` | **0 处**（无固定睡眠型 flaky 源） |

**抽样明细（20 文件）**：

| 文件 | tests | asserts | 只断200 | 占比 |
|---|---:|---:|---:|---:|
| test_analogies | 13 | 55 | 3 | 5% |
| test_audit_backend | 15 | 74 | 2 | 3% |
| test_b2_mistake_states | 28 | 177 | 23 | 13% |
| test_chat | 5 | 21 | 0 | 0% |
| test_chat_web | 32 | 119 | 2 | 2% |
| test_courses_frontend | 1 | 2 | 0 | 0% |
| test_curation_rules | 8 | 29 | 0 | 0% |
| test_knowledge | 32 | 142 | 5 | 4% |
| test_learning_report | 7 | 46 | 2 | 4% |
| test_mastery_map | 9 | 46 | 0 | 0% |
| test_orchestrator | 17 | 65 | 0 | 0% |
| test_paper_compare | 49 | 183 | 4 | 2% |
| test_pdf_quality | 29 | 55 | 0 | 0% |
| test_research_boundaries | 16 | 60 | 2 | 3% |
| test_retention_loop | 5 | 58 | 0 | 0% |
| test_search | 23 | 81 | 2 | 2% |
| test_teaching_adaptive | 7 | 58 | 1 | 2% |
| test_teaching_robust | 6 | 54 | 0 | 0% |
| test_variants_frontend | 1 | 2 | 0 | 0% |
| test_writing | 22 | 97 | 1 | 1% |
| **合计** | **325** | **1424** | **47** | **3.3%** |

**解读**：按"只断 200"这一最窄指标，断言强度**良好**（远低于常见的 20–30% 告警线），无需把"补断言"列为优先项。真正的弱区不是"200 断言"，而是下表的**结构性盲区**。

### 5.2 skip / xfail

- **全仓只有 1 处 skip**：`tests/test_s0_frontend.py:12-13`——`node` 不存在或 `frontend/node_modules/typescript` 缺失时 `pytest.skip("前端组件测试需要 Node.js…")`，参数化 2 例 → 2 skipped。
  - 原因**合理**（CI 未装前端依赖），但**形式有风险**：这不是 skipif 标记，门禁看到 `PASS` 时无法区分"跑过了"和"静默跳过"（本次机器有 node，实测不跳过）。
- **无 xfail、无 `pytest.mark.skipif`、无 skip 理由注释缺失**。
- 前端 5 个 `*_frontend.py` 的实际断言在 `tests/frontend_*.cjs` 里，Python 侧只有 `returncode==0`；若 cjs 内部退化成空跑，Python 侧**无法察觉**。

### 5.3 被 stub 掉的路径（测试盲区，P2）

| 盲区 | 证据 | 影响 |
|---|---|---|
| 后台治理队列 | `tests/conftest.py:37-51` `lazy_curation` 把 `submit_job` 改成只登记、`drain_tasks` 才执行 | 2379/2454 passed **不覆盖**真实线程池调度、租约、竞态；只能靠 8011/8012 手工 E2E |
| 真实网络/LLM | `conftest.py:23-31` 禁 `httpx` 真实请求、清空两个 API key | 超时/降级/引文校验全靠 stub |
| 真实 DB | `conftest.py:13` `DATABASE_URL=sqlite:///:memory:` + `client` fixture 用 `tmp_path` | 正确（不污染真实库），但也意味着迁移/备份/并发写从未在 test 中验证 |
| 覆盖率 | 门禁不跑 `--cov`，仓库无覆盖率门槛 | `RELEASE-CRITERIA.md:33` 要求 services ≥70%，**当前无人知道实际值** |
| flaky | 门禁只跑一次、不重试 | `RELEASE-CRITERIA.md:32` 要求"连续 3 次一致"，无对应机制 |

### 5.4 门禁拦不住什么（P1）+ 3 条改进建议

**最近两次 FAIL 的实况（门禁有效性的正面证据）**：

| 日志 | 结果 | 内容 |
|---|---|---|
| `docs/audit/s2-final-fast-gate.txt` | **OVERALL FAIL; exit=1** | `[FAIL] Line limits`：scanned=403, >600=22, registered=22, **violations=2** |
| `docs/audit/s2-curation-quality-gate.txt` | **[FAIL] Line limits** | scanned=419, >600=23, registered=22, **violations=1**（新增文件超 600 行未登记） |

两次 FAIL **都成功拦住了"新增 >600 行文件不登记"**，说明行数门禁本身是有效的；且修复后（`s2-quality-gate.txt`：violations=0）转 PASS。**问题在于门禁只覆盖了这 5 项：Ruff / ESLint（永远 SKIP）/ tsc / 行数 / pytest 退出码。**

| # | 拦不住 | 证据 |
|---|---|---|
| G1 | **测试数量/跳过** | 门禁只取 pytest 退出码（`quality_gate.py:228`，`-q --tb=no`）；删掉一半测试、或 skip 全部前端用例仍 PASS；无 collected 数量下限、无 `--maxfail`、无 skipped 统计 |
| G2 | **覆盖率/架构/文档/数据** | `scripts/quality_gate.py` 全文无 `cov`、无 `check_architecture.py` 调用（该脚本 10KB，存在但独立）、无 `scripts/**` 文档漂移检查、无 DB 完整性检查 → A3/A5/A6 的 4 条验收项全部在门禁之外 |
| G3 | **隐私/仓库卫生** | 本次 P0（真实 DB 快照入库）门禁完全不检查；`.gitignore` 也未覆盖 `tests/artifacts/` |
| G4 | **eslint 永久 SKIP** | `quality_gate.py:211` 固定返回 SKIP；`QUALITY-EXEMPTIONS.md:7` 已承认"前端 lint is NOT validated" |
| G5 | **partial PASS 与 full PASS 不可区分** | `--fast` / `--no-tests` 跳过 pytest 仍返回 0（`quality_gate.py:233-234,254-262`），STATUS 里"quality_gate PASS"可能来自 no-tests 运行 |
| G6 | **门禁留档不可机读** | `docs/audit/s2-*.txt` 是 PowerShell `Tee-Object` 默认 **UTF-16LE**，`grep`/CI 读不了（本次需手工转码才看到 FAIL 原因）；且 STATUS 承诺的 `docs/audit/orchestrator-quality-gate.log` **不存在** |

**3 条改进建议（按性价比）**：

1. **给 pytest 加"完整性断言"而非只看退出码**：门禁里加 `--collect-only` 数量下限（如 ≥2400）+ 解析 `skipped` 数（>0 时打印文件名），并把 `--tb=no` 改为 `--tb=short -rf`；同时输出固定路径 `docs/audit/quality-gate-last.log`（UTF-8），让"通过"可复核。
2. **把已存在但未接入的 4 个检查接进门禁**：`scripts/check_architecture.py`（A6 要 100%）、`pytest --cov=app.services --cov-fail-under=70`（A5）、新增轻量 `scripts/check_db_integrity.py`（本次 D1/孤儿/FTS 一键查）、新增 `scripts/check_docs_drift.py`（STATUS 数字 vs DB、README 版本 vs `VERSION`/最新日志）。四项都能在 10 秒内跑完，成本低于继续靠人工体检。
3. **把"partial"变成红灯**：`--fast`/`--no-tests` 退出码改为非 0（如 3）或打印 `PASS(PARTIAL)`，并让 STATUS/发布清单只接受 `PASS(FULL)`；顺便把 ESLint 的 SKIP 改成"配置缺失即 FAIL"（或正式补配置），避免"永久跳过"成为默认绿灯。

---

## 六、留档完整性（P2）

| 资产 | 覆盖 | 缺口 |
|---|---|---|
| 开发日志 | **1.0–1.21 + 1.20.1 共 23 份齐全**，每版一份 | 1.13 日志仅 **350 字节**（1.14 1943B、1.15 1160B），信息量明显低于 1.0/1.20；**1.21 之后的工作（红岩归并、S3 接线、curation 治理收尾、S4 页头）没有开发日志**（1.22 未发，可暂由检查点承担） |
| 检查点 `docs/checkpoints/` | 已提交 7 份：11-09、11-10、11-12(×3)、11-13(×1)、pre-work-checklist | **缺 2026-11-11（Beta 1.20 发布日）**；唯一一份 11-13 S3 检查点 `2026-11-13-s3-wiring-validation-pending.md` **未提交（untracked）**；19:07 之后（当前这批 4 路并行）无检查点 |
| 门禁/验收证据 | `docs/audit/` 328 个已跟踪文件，含两次 FAIL 日志、curation E2E、s2 树检查 JSON | **STATUS 指向的 `docs/audit/orchestrator-quality-gate.log` 不存在**；两次 FAIL 日志是 UTF-16，且无"修复后复跑"的同名留档（PASS 证据在另一份文件里，追溯链断裂） |
| 数据变更留档 | 红岩归并报告 + 前后清单 + DB 快照（`data/backups/redrock-merge-...`）；数据修复 `applied.json` + before.db（`scripts/data/` 已 gitignore） | 归并报告**未回写 STATUS**（正是第三章漂移的主因）；今日 19:11 的 OCR 纠错导入**没有任何报告/检查点**（脚本 `scripts/import_math_ocr_corrected.py` 仍是 untracked） |

---

## 七、安全与隐私（P0 × 1，P3 × 2）

### 7.1 P0：真实学习数据被 git 跟踪

```
$ git ls-files | grep -E 'study.snapshot.db$'
tests/artifacts/bank-quality/{before,after,lead-after}-20261112/study.snapshot.db
（另有同名 .db-wal / .db-shm 共 6 个文件一并跟踪）

$ ls -la .../study.snapshot.db
10,752,000 字节 × 3；tests/artifacts 合计 66MB / 240 个已跟踪文件

$ git log --diff-filter=A -- .../before-20261112/study.snapshot.db
50c21b5 release(Beta 1.20.1): …  ← 随 1.20.1 发布提交进入历史
```

- 快照内容为**真实学习数据**：49 资料 / 813 chunks / 294 知识点 / 55 学习事件 / 聊天消息与作答记录 / 学习者档案（"大一·计算机基础初学"）。虽无邮箱、学号、真实姓名，但**学习内容与对话原文属于个人数据**。
- 与 `RELEASE-CRITERIA.md` D1「打包产物不得包含用户数据」、D3「白名单只复制代码与前端产物」直接冲突——打包白名单做得再干净，**git 仓库本身已经带着数据**；一旦仓库传到 GitHub/发给第三方，数据即泄漏（且 `git rm` 也删不掉历史，需 filter-repo）。
- `.gitignore` 有 `data/*.db`、`data/backups/`、`scripts/data/`，**没有** `tests/artifacts/`（`QUALITY-EXEMPTIONS.md:14` 把它排除在行数扫描外，但 git 忽略规则没跟上）。

### 7.2 已确认干净的部分

| 检查 | 结果 |
|---|---|
| 邮箱 | 已跟踪文本文件中 **0 个**（仅 3 个二进制 DB 快照命中，已计入 P0） |
| 学号 / 身份证 / 手机号模式 | **0** |
| API key（`sk-` / `tvly-` / `AIza` / `ghp_`）| 已跟踪文件 **0 处**；`.env` 未被跟踪，且 `git log --all -- .env` 无历史 |
| `.env` 处置 | 存在本地（含真实 key），`.gitignore` 第 2 行覆盖；`start.bat` 仅生成/打开 `.env`，不写死密钥 |
| `data/`、`backups/`、`材料库/`、`uploads/`、`cache/`、`models/` | 均已被忽略；`data/材料库.zip` 亦忽略 |
| 跟踪的 `data/` 残留 | 45 个：`data/import_manifest.json`（hash→doc 映射）+ `data/pipeline/*` 运行产物。无密钥，但属于"运行数据入库"，P3 |

### 7.3 P3 隐私/卫生残留

- **11 个已跟踪文本文件含本机用户名 `aa159`**（如 `docs/STATUS.md`、`docs/audit/beta120-qa.md`、`scripts/audit_s2_tree.mjs`、`data/pipeline/*.json`），暴露本地账户名与目录结构；风险低，但发布前建议脱敏。
- `logs/` 目录本身不在 `.gitignore`（仅 `*.log` 被忽略），若出现 `.txt/.json` 日志会被 untracked 暴露出现在 `git status`，有误提交风险。
- `docs/screenshots/` 23 张已跟踪截图含真实学习内容（题面、对话），与 P0 同类性质但程度轻。

---

## 八、修复清单（按性价比排序）

| 顺位 | 动作 | 级别 | 成本 | 产出 |
|---:|---|---|---|---|
| 1 | `git rm --cached tests/artifacts/bank-quality/*/study.snapshot.db*`（保留本地），`.gitignore` 增 `tests/artifacts/`；若仓库将外发，用 `git filter-repo` 清历史 | **P0** | 10 分钟（历史清理另计） | 消除真实数据随仓库外泄的唯一通道，同时减 66MB |
| 2 | 更新 `docs/STATUS.md` §四 数字 + `最后更新` 时间 + §五第 3 条（复习 4 条已映射）+ §三基线与 collected 数；补一条 19:11 OCR 导入记录 | **P1** | 20 分钟 | 恢复"恢复入口"可信度；本次第六章 10 项差异全部闭环 |
| 3 | 更新 `README.md`：Beta 1.21、测试数、页面数、功能清单、路线图勾选、日志链接到 1.21 | **P1** | 30 分钟 | 满足 A6；避免新接手者按 1.12 认知操作 |
| 4 | 门禁加 3 项低成本检查（覆盖率阈值、`check_architecture.py`、新增 DB 完整性+文档漂移脚本），partial PASS 改非 0 | **P1** | 2–4 小时 | 把本次审计的 D1/漂移/覆盖率从"人工体检"变成"每次自动拦"；A3/A5/A6 才有证据 |
| 5 | 掌握度收口：`cram.py`/`daily_plan.py`/`router_today.py` 改读六档（或明确标注百分比为只读兼容层），并同步 `RELEASE-CRITERIA.md:12` 口径 | **P1** | 半天（含回归） | 消除"295 点全 50 分、295 点全算薄弱"的排序失真；文档不再自相矛盾 |
| 6 | 清理 FTS 孤儿：`DELETE FROM chunk_fts WHERE chunk_id NOT IN (SELECT id FROM chunks)`（或下次 reindex 重建），并把该清理加进 `documents.py` 删除路径的回归 | P2 | 15 分钟 | `chunk_fts` 936→907，BM25 统计恢复准确 |
| 7 | 处理双份高数习题：确认保留"纠错版"后删除旧版（走 `DELETE /api/documents/{id}`，保留备份） | P2 | 10 分钟 | 检索不再双份命中 |
| 8 | 更新 `docs/API.md`（补 categories/curation/orchestrator/mistakes/mastery 端点）或明确其"截至 1.12" | P2 | 1 小时 | README 的"接口契约"承诺兑现 |
| 9 | 门禁日志统一 UTF-8 落 `docs/audit/` 固定文件名；补跑并落盘 `orchestrator-quality-gate.log` | P2 | 20 分钟 | FAIL/PASS 可追溯、可被 CI/grep 读取 |
| 10 | 提交 11-13 S3 检查点 + OCR 导入脚本/报告；补 11-11 检查点（可后补摘要） | P2 | 20 分钟 | 留档链不断档 |
| 11 | `.env.example` 补 `OCR_LLM_FIX*`，README 配置表补 `HOST/PORT/DATABASE_URL/DEFAULT_USER_ID/DEEPSEEK_MODEL/BASE_URL` | P3 | 5 分钟 | 配置文档自洽 |
| 12 | `QUALITY-EXEMPTIONS.md` 摘要数字对齐表格（21→22 文件、5→6 测试文件）；`ARCHITECTURE.md` 65→69 services | P3 | 10 分钟 | 两份"机器可读"文档不再自相矛盾 |
| 13 | 把 `understanding_status` 默认值改成六档词（`没接触过`），或删默认值 | P3 | 一次迁移 | 去掉 `daily_plan.py:437` 的白名单补丁 |
| 14 | `data/pipeline/` + `data/import_manifest.json` 移出跟踪（`git rm --cached` + gitignore） | P3 | 5 分钟 | 仓库不再混运行产物 |
| 15 | 提交信息/文档中的 `aa159` 路径脱敏（可选） | P3 | 15 分钟 | 降低指纹信息 |

---

## 九、不修也行（有理由的放行）

1. **37 个 KP 无 `kp_documents` 映射**：课程生成点、手工点天然没有来源文档，补映射反而会造假；只在 UI 上区分"有来源/无来源"即可。
2. **30/34 题无 `kp_questions` 映射**：旧题库（1.9 之前）未回填，不影响新流程；等下次重扫统一回填。
3. **`legacy_understanding_status` 字段与 12 条矛盾值**：该字段是回滚用的只读遗留，删除的迁移风险大于收益；本次 P2 建议只是"让它别参与新判定"。
4. **FTS 29 条孤儿**：检索层 `JOIN chunks` 已过滤，用户不可见；可等下次全量 reindex 自然清掉（但建议顺手执行修复清单 #6）。
5. **6 篇 lesson-05 分节文档**：归并报告已声明"等用户确认归档"，属于**产品决策**而非缺陷，别在重构批里顺手删。
6. **`docs/audit/` 328 个历史截图/证据**：占空间但不影响构建，删了反而丢验收证据；`docs/` 不参与打包白名单。
7. **`scripts/data/` 32MB 修复产物**：已被 gitignore，留在本机用于回滚演练，无需提交也无需删。
8. **1.13/1.14/1.15 开发日志偏短**：已发布版本可通过 git log + STATUS 补齐关键信息，不建议为"格式统一"重写历史日志。

---

## 十、复现附录

```bat
:: DB（只读）
.venv\Scripts\python.exe -c "import sqlite3;c=sqlite3.connect('file:data/study.db?mode=ro',uri=True);c.execute('PRAGMA query_only=ON');print(c.execute('PRAGMA integrity_check').fetchone())"

:: 孤儿 FTS
SELECT COUNT(*) FROM chunk_fts f WHERE NOT EXISTS(SELECT 1 FROM chunks c WHERE c.rowid=f.rowid);   -- 29

:: 分类环/深度（Python 递归）→ 0 环，最大深度 1
:: 重复知识点（归一化后同名）→ 0 组

:: 测试
.venv\Scripts\python.exe -m pytest --collect-only -q      :: 2454 collected
:: 断言强度（静态）
python - <<'PY'  :: 见审计脚本：^\s*assert 与 status_code\s*==\s*200 计数
PY

:: 已跟踪的真实数据
git ls-files | findstr study.snapshot.db
git log --diff-filter=A -- tests/artifacts/bank-quality/before-20261112/study.snapshot.db
```

*报告完。全程只读：未修改任何源码、未写入 DB、未 commit。*
