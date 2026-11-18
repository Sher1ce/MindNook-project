# AI-learner 工程质量现状（测试 / 门禁 / 债务 / 风险）

> 读者：要判断"现在能不能交付、哪里会炸"的人。**只写可复核的事实**，每条带证据路径。
> 与 `docs/project-brain/ARCHITECTURE.md`（分层与归属）、`DATABASE.md`（库）、`TECH_DECISIONS.md`（为什么）
> 分工不同：本文件是**度量和风险台账**。
>
> 基线：HEAD `472208d`；实测时间 **2026-11-18**（本机，Docker 无关，单机 Windows）。
> 凡"未测/无记录"一律写明，不用推断补位。
>
> **关于 `AGENTS.md`**：该文件正在迁移为平台无关版本，旧第 1–21 节原文归档于
> `docs/project-brain/_ARCHIVE_dsh-workflow-agents.md`；本文引 `AGENTS.md` §N 均指**旧编号**。

---

## 1. 一页结论

| 维度 | 现状 | 判断 |
|---|---|---|
| 后端测试 | 3004 用例（`pytest --collect-only` 实测 3.66s，2026-11-18） | 量大、覆盖广，但**覆盖率未知** |
| 最近全量门禁 | **PASS**（3004 passed / 291.23s，2026-11-15） | 有据可查的最新完整绿灯 |
| 静态门禁 | Ruff PASS、tsc PASS、行数 PASS、架构 137/137 PASS、**ESLint 恒 SKIP** | 前端 lint 事实上没把关 |
| 行数治理 | 660 个源文件，>600 行 18 个、>900 行 4 个，登记 18 条、违规 0 | 治理有效，但**三条豁免 8 天后到期** |
| 前端自动化 | 37 个 `tests/*.cjs`（含浏览器脚本），**不进 pytest、不进 CI** | 靠人工执行，易漏跑 |
| 隐私/安全 | 本地单用户、无鉴权；密钥不落仓库 | 边界清楚，但有一次密钥进日志的待办 |
| 最大单点风险 | `services/teaching.py` 1035/1080（距上限 45 行） | 任何功能接线都会顶到豁免上限 |

---

## 2. 测试体系

### 2.1 后端 pytest

| 项 | 值 | 取证 |
|---|---|---|
| 测试文件 | **118** 个 `tests/test_*.py`（`tests/` 下 `.py` 共 129，含 `conftest.py` 与辅助脚本） | `ls tests/test_*.py \| wc -l`（2026-11-18） |
| 用例数 | **3004 collected** | `.venv/Scripts/python.exe -m pytest --collect-only -q` → `3004 tests collected in 3.66s` |
| 收集配置 | `backend/pytest.ini`：`testpaths=../tests`、`pythonpath=.` | 所以在 `backend/` 跑 pytest 才收得到 |
| 断言强度 | 只断 `status_code==200` 的占 **3.0%**（166/5595），全仓 `time.sleep` **0 处** | `docs/audit/health-data-docs.md` §5.1（2026-11-13 抽样口径） |
| skip 预算 | 全仓 **1 处** skip（无 node 或缺前端依赖时跳过 2 例），无 xfail | 同上 §5.2；`tests/test_s0_frontend.py` |
| 并发 | xdist 已装；门禁用 `-n max(2, cpu/2)`，可用 `QG_PYTEST_WORKERS` 覆盖 | `scripts/quality_gate.py:231-239` |
| 覆盖率 | **不跑 `--cov`，无阈值**；`pytest-cov` 未安装 | `RELEASE-CRITERIA.md` A5 要求 services ≥70%，无对应机制 |

**测试替身造成的盲区**（`tests/conftest.py`，`docs/audit/health-data-docs.md` §5.3）：

- `DATABASE_URL=sqlite:///:memory:` + `tmp_path` → **迁移/备份/并发写从未在测试中验证**；
- 禁 `httpx` 真实网络、清空两个 API key → 超时/降级/引文校验全靠 stub；
- `lazy_curation` 把 `submit_job` 改成只登记 → 真实线程池、租约、竞态不覆盖，只能靠 8011/8012 手工 E2E。

### 2.2 前端与真实链路

| 类型 | 数量/位置 | 怎么跑 | 是否进门禁 |
|---|---|---|---|
| Node/浏览器脚本 | **37** 个 `tests/*.cjs` | `node tests/frontend_<x>.cjs`；浏览器类需传 playwright 模块路径，如 `node tests/frontend_exam_mode_browser.cjs <playwright路径>`，且**先 `npm run build`** | ❌ 不进 |
| pytest 里的前端入口 | 若干净机缺 node 则 skip 2 例 | 由 pytest 间接调用 cjs | ⚠️ 可能静默跳过 |
| 真机/多端口 E2E | `scripts/acceptance_e2e.py`（1049 行）、`tests/mobile_a11y_audit.py` | 手工，打 8000/8011/8012 | ❌ 不进 |
| 独立验收 | 2026-11-15 单日 **10 批**（Q8 40/40、Q6 27/27、Q5 31/31、Q3+Q8 29/29、Q10 21/21、Q11 23/23、Q9 21/21…） | 由 qa-verify 执行、Lead 复核 | ❌ 不进（人工签字） |

结论：**自动化只覆盖后端**；前端正确性与真实链路靠"人工跑脚本 + 截图 + 断言清单"。
这在小步快跑时够用，但**没有回归保护**——`tests/artifacts/` 里存的是历史证据，不是可重跑的测试套件。

### 2.3 历史基线（用来判断"这次慢不慢"）

| 时间 | 批次 | 结果 | 耗时 |
|---|---|---|---|
| 2026-11-12 | S2 分类树 | 2335 passed | 562.63s（无 xdist） |
| 2026-11-12 | 资料治理 | 2379 passed | 577.28s |
| 2026-11-13 | R1 门禁 | 2493 passed / **1 failed** | 121.44s |
| 2026-11-13 | R4 后（README 记录） | 2454 passed | 139s |
| 2026-11-15 | 考试模式（最新全量） | **3004 passed / 0 failed** | 291.23s（4 workers） |

证据：`docs/design/s2-categories.md`、`docs/audit/curation-final-gates.txt`、`docs/audit/r1-quality-gate.log`、
`README.md:79`、`docs/ARCHITECTURE.md`（考试模式一节）、`backend/exam-quality-gate.log`。

---

## 3. 质量门禁（实测于 2026-11-18，`--fast`）

命令：`.venv/Scripts/python.exe scripts/quality_gate.py --fast` → `OVERALL PASS; exit=0`。

| # | 检查 | 实际做什么 | 本次结果 | 耗时 |
|---|---|---|---|---|
| 1 | Backend Ruff | `.venv` 的 `python -m ruff check backend`（E4/E7/E9/F） | PASS（缺失时自动 `pip install ruff`） | — |
| 2 | Frontend ESLint | 有配置才跑 `npx eslint src`，无配置返回 SKIP | **SKIP**（仓库无任何 ESLint 配置/依赖） | — |
| 3 | Frontend TypeScript | `npx tsc --noEmit`（缺本地 typescript 直接 FAIL） | PASS | — |
| 4 | Line limits | 扫 660 个源文件；>600 告警、>900 阻断；豁免表校验 | PASS：`>600=18, >900=4, registered=18, violations=0` | 2.8s |
| 5 | Architecture map | `scripts/check_architecture.py`（AST，不启应用不连库） | PASS：`137/137`、`0 errors` | 0.6s |
| 6 | Backend pytest | `python -m pytest -q --tb=no` + xdist 半核 | `--fast` 下 **SKIP** | 291s（全量） |

**设计特征**（这些决定了它拦得住什么、拦不住什么）：

- **失败不短路**：每步异常被捕获成 FAIL，继续跑其余项（`quality_gate.py:255-264`）。
- **不自动修**：只报告，不改代码不提交（文件头与 `QUALITY-EXEMPTIONS.md` 均声明）。
- **不隐式下载**：`npm_config_yes=false`，前端工具缺失直接 FAIL 而不是联网装包（`quality_gate.py:157`）。
- **编码**：`PYTHONUTF8=1`，stdout `reconfigure(encoding="utf-8")`。
- **只认退出码**：pytest 只取 returncode；**不看用例数、不看 skipped 数、无 `--maxfail`**。

**已知门禁缺口**（与 `docs/audit/health-data-docs.md` §5.4 一致，多数仍未补）：

| # | 拦不住 | 后果 |
|---|---|---|
| G1 | 测试数量/跳过 | 删掉一半测试或全 skip 前端用例仍 PASS |
| G2 | 覆盖率/文档漂移/DB 完整性 | A5/A6 验收项在门禁之外 |
| G3 | 隐私/仓库卫生 | 真实 DB 快照入库这种事门禁不查（曾发生，见 §7） |
| G4 | 前端 lint | ESLint 永久 SKIP，"降级"被当默认绿灯 |
| G5 | partial PASS | `--fast`/`--no-tests` **仍 exit 0**，STATUS 里一句 "gate PASS" 可能来自 no-tests |
| G6 | 留档可机读 | 门禁日志多为 PowerShell 重定向的 **UTF-16LE**（`docs/audit/r1-quality-gate.log`、`backend/exam-quality-gate.log` 实测 `tail` 呈字符间补零），`grep`/CI 读不了 |

---

## 4. 行数预算与豁免机制

### 4.1 规则（`scripts/quality_gate.py` + `docs/QUALITY-EXEMPTIONS.md`）

- **阈值**：≤600 通过；601–900 WARN；**>900 BLOCK**。
- **扫描范围**：源/配置后缀（`.py .ts .tsx .css .json .toml .bat .sql` …，以脚本 `SOURCE_EXTENSIONS` 为准），
  统计**物理行**（含空行、注释、无末尾换行的最后一行），**包含未跟踪文件与全部测试代码**。
- **排除**：`.venv/node_modules/dist/data/docs/samples/logs/tests/artifacts`、锁文件、`.min.*`、符号链接。
- **登记表格式**：`Path | Baseline | Maximum | Owner | Review | Reason | Plan`，机器读取区在
  `<!-- quality-exemptions:start -->` 之间；任一格式错误即门禁 FAIL。
- **五条硬约束**：① 任何 >600 行新文件**必须登记**，否则 FAIL；② 行数 **> Maximum 即 FAIL**（禁止增长）；
  ③ 上限**不得高于基线**；④ 复核日**当天起失效**（FAIL）；⑤ 已降到 ≤600 行**必须移除登记**，否则算过期记录 FAIL。
- 结论：它是一套"**存量冻结 + 到期复核**"机制，不是"允许大文件"。

### 4.2 当前清单（2026-11-18 实测 18 条）

| 文件 | 当前/上限 | 复核日 | 文件 | 当前/上限 | 复核日 |
|---|---|---|---|---|---|
| `backend/app/services/teaching.py` | 1035/1080 | 12-12 | `tests/test_paper_compare.py` | 1115/1115 | 12-12 |
| `scripts/acceptance_e2e.py` | 1049/1049 | 12-12 | `tests/test_courses.py` | 949/949 | 12-12 |
| `backend/app/services/mistake_states.py` | 848/848 | **11-26** | `tests/test_backend_p1.py` | 757/757 | 12-12 |
| `frontend/src/pages/ChatPage.tsx` | 755/755 | 12-12 | `backend/app/router_learning.py` | 730/730 | 12-12 |
| `tests/frontend_q8_subjects_verify.cjs` | 720/720 | **11-29** | `tests/test_research_stream.py` | 716/716 | 12-12 |
| `tests/frontend_home_verify.cjs` | 705/705 | **11-29** | `backend/app/services/archive.py` | 684/691 | 12-12 |
| `scripts/teaching_eval.py` | 681/681 | 12-12 | `backend/app/services/paper_compare.py` | 673/673 | 12-12 |
| `backend/app/services/daily_plan.py` | 726/750 | **11-26** | `tests/test_archive.py` | 628/628 | 12-12 |
| `tests/test_b2_mistake_states.py` | 621/621 | **11-26** | `scripts/backup_restore.py` | 614/614 | 12-12 |

> 数字取自 2026-11-18 门禁输出；`teaching.py` 已从 1080 降到 1035，但**上限没下调**（规则允许，但不该长期保留）。

**到期倒计时**：今天 2026-11-18 → **11-26 还有 8 天**（3 条：`daily_plan.py`、`mistake_states.py`、
`test_b2_mistake_states.py`），11-29 还有 11 天（2 条前端验收脚本），12-12 还有 24 天（13 条）。
**到期当天门禁直接红**，不是告警（`quality_gate.py:131` 输出 `EXPIRED ...`）。

### 4.3 记录漂移

`QUALITY-EXEMPTIONS.md:23` 的摘要仍写"首次扫描 21 个文件 >600、其中 9 个 >900、含 5 个测试文件"，
而表内现在是 **18 条**、实测 `>900=4`。摘要与表格不一致本身不触发 FAIL，但会误导读者。

---

## 5. 架构检查（`scripts/check_architecture.py`）

**做法**：纯 AST + 文档表格比对，**不 import 应用、不连数据库**，可在任何目录运行（`--root/--doc` 可覆盖）。

**当前状态**：`Inventory coverage: 137/137`，`Router files: 38`、`APIRouter objects: 39`（`router_quizzes`
另导 `variants_router`）、`registered 39/39`、`Service Python files: 99`、
域分布 `教=33 知=15 复=17 资=36 入=14 聊=7 shared=15`、**0 errors**、0.6s。

**它保证的 8 条**（任一不满足即非 0 退出）：清点表与目录**双向一致**（漏登记/幽灵登记都报）、
路径必须 `backend/app/` 开头且无 `..`/反斜杠、域只能是 7 个合法值、kind 只能是
`router/service/migration/package`、责任描述不能空/TODO、router 文件必须标 `router`、
service 必须标 `service/migration`、`migration` 必须带 `__main__` CLI 入口、
**每个 `APIRouter` 必须被 `main.py` 注册且不得重复注册**（含 tuple/list/循环展开的静态解析）。

**它不检查**（别指望）：跨域依赖方向（`health-backend.md` 实测业务域→业务域 103 条 import，
本脚本不管）、`models/`、`schemas/`、`db.py`、`llm.py`、循环依赖、函数级耦合。

**维护成本**：新增/删除任何 router 或 service 都必须同批改 `docs/ARCHITECTURE.md` 的机器读取区，
否则本地门禁立刻红。这是"归属不腐烂"的代价，也是新人最容易踩的坑。

---

## 6. 已知技术债（**已确认问题**，有证据）

| # | 问题 | 证据 | 影响 | 现状 |
|---|---|---|---|---|
| D1 | **ESLint 未配置**，2 个 `tailwind.config.js` 并存 | `scripts/quality_gate.py:199-215`；`frontend/package.json` 无 eslint 依赖；`docs/STATUS.md` §五.1 | 未使用变量、hooks 依赖、a11y 规则全部无自动检查 | 未修，门禁明确 SKIP |
| D2 | **4 个文件 >900 行**（`test_paper_compare.py` 1115、`acceptance_e2e.py` 1049、`teaching.py` 1035、`test_courses.py` 949） | 2026-11-18 门禁输出 | 阅读/冲突/测试脆弱；任何新增都顶上限 | 已登记，靠豁免放行 |
| D3 | **18 条豁免，`teaching.py` 距上限仅 45 行** | 同上 | 下一个教学功能可能被门禁拦住 | 需先拆分再接线 |
| D4 | **日志仍非全覆盖**：R8 只补了关键路径（12 service / 42 条 / 43 个 except / 7 个 caplog 测试） | `docs/checkpoints/2026-11-13-2355-stop.md`；现状实测 `logger.*` 调用 **71 条**、含 logger 的模块 **33/175**、`except` **306 处** | 索引/归档/模型降级在日志里仍可能不可见 | 部分修；无 R8 收口记录【待确认】 |
| D5 | **文档数字漂移**：README 写 `2454 passed`、`Beta 1.22`；实测 3004 collected | `README.md:3/79`；`pytest --collect-only` | 新人按错基线判断"是否回归" | 未修（`QUALITY-EXEMPTIONS` 摘要同样过期） |
| D6 | **STATUS 内两份门禁结论相反**：F2 段写"2692 passed / 7 failed，阻断发布"，最新 `backend/exam-quality-gate.log` 是 `3004 passed / PASS` | `docs/STATUS.md:63-80` vs `backend/exam-quality-gate.log` | 无法凭 STATUS 判断当前是否可发版 | 需以最新日志为准并回填 |
| D7 | **门禁日志 UTF-16LE**：`r1-quality-gate.log`、`exam-quality-gate.log` 用 PowerShell 重定向产生 | 两文件 `tail` 呈字符间补零 | `grep`/CI/后续脚本读不了，追溯链断 | 未统一为 UTF-8 |
| D8 | **无覆盖率、无 skip 预算、无隐私扫描、无包体积检查** | `docs/audit/health-check-summary.md` §五（6 条改进项，仅第 1 条"架构检查接入"完成） | A3/A5/A6 验收项仍靠人工体检 | 5/6 未做 |
| D9 | **FTS 影子表靠手写同步**，曾产生 29 行孤儿（936 vs 907） | `docs/audit/health-data-docs.md` D1；`documents.py:121`、`curation_changes.py:52/80/108/191` | BM25 统计被污染；检索靠 `JOIN chunks` 兜底 | 代码有清理路径，但无一致性自检脚本 |
| D10 | **前端无单测框架**，37 个 cjs 不在门禁内 | `frontend/package.json` 无 test script；`tests/*.cjs` | 重构 `client.ts`/页面时无回归网 | 依赖人工验收 |
| D11 | **旧百分比掌握度仍被读**：`chat_context.py:38`、`knowledge.py:110/310`、`profile.py:73` | 代码实读 | 展示口径可能与六档不一致 | 标 deprecated，未删 |
| D12 | **五个能力开关默认关**（`orchestrator/exam_mode/paper_guide/r7_plan/r7_compat_projection`） | `backend/app/config.py:19-48` | "已实现"≠"生产中在跑"，发版说明需逐项写清 | 设计如此，但文档常漏 |

---

## 7. 安全风险

### 7.1 已确认边界（不是漏洞，但必须知道）

| 项 | 现状 | 证据 |
|---|---|---|
| 无鉴权 | 单用户本地；任何能访问 `127.0.0.1:8000` 的进程都可读写全部学习数据 | `backend/app/config.py:30-34`；`PROJECT-CHARTER.md` §八 |
| 监听面 | 默认只绑 `127.0.0.1`；改成 `0.0.0.0` 会直接把无鉴权 API 暴露到局域网 | `config.py:30`、`start.bat:86` |
| 考试守卫≠监考 | 守卫只防"应用内提前看答案"；不阻止读 SQLite/控制台/外部资料 | `docs/design/quiz-exam-mode-ruling.md` §6.2 |
| 无 CSRF/CORS 配置 | 本地单源（前端由后端托管），无边界面；跨源风险低但未显式设策略 | `backend/app/main.py` 未配 CORS 中间件 |

### 7.2 已实现防护（可引用）

| 面 | 措施 | 证据 |
|---|---|---|
| **路径穿越** | 导入/导出按 POSIX 分段校验，拒绝 `..`、空段、`\`、`/`、`\x00`；ZIP 逐条手工解压并重算 SHA-256；上传落盘校验 `is_relative_to(STORAGE_ROOT)` | `services/data_guard.py:82`、`services/data_import.py:298`、`router_documents.py:308-312` |
| **ZIP 炸弹/超大** | `MAX_ZIP_BYTES / MAX_UNCOMPRESSED_BYTES / MAX_ZIP_ENTRIES / MAX_CONFIG_BYTES` 等上限 | `services/data_common.py`（常量）、`data_guard.py` 文件头 |
| **答案隔离** | DTO 白名单 + 显式揭示 + 考试独立输出模型；`kp_analysis` 不下发 | `docs/design/quiz-exam-mode-ruling.md` §6.1；`TECH_DECISIONS.md` §6 |
| **密钥不落盘** | `.env` gitignore；导出 `config.json` 排除密钥字段（`_SECRET_FIELD_RE`）；日志不写原始正文 | `services/data_guard.py:39-41`；`docs/audit/health-data-docs.md` §7.2 |
| **SQL** | 全 ORM/参数化；未见字符串拼接 SQL（FTS `MATCH` 也走绑定参数） | `services/retrieval.py:95-98` |
| **限频** | 联网搜索 `web_usage_daily_limit=50`；AI 提醒 `ai_hint_ledger` 每日 ≤3；助手工具 ≤8/回合 ≤5 | `config.py:26`、`models/domain_shared.py`、`services/assistant_context.py` |

### 7.3 未闭合的安全事项

1. **真实数据曾入库**（P0，已止血但历史重写完成度需核对）：`docs/audit/health-data-docs.md` §7.1、
   `docs/AI-learner-Beta1.22-开发日志.md` §7 记"git 历史重写，`.git` 67M→41M"。
   **【待确认】**：当前 `.git` 大小与 `git log --all -- tests/artifacts` 是否干净。
2. **密钥进日志**：`docs/STATUS.md` F2 段记"查询脚本异常打印含密钥配置……相关 API 密钥需要轮换"。
   **【待确认】**是否已轮换、日志文件是否已清理。
3. **`task_token_secret` 为空回落内置常量**：本地单用户可接受，多用户部署前必须配置（`config.py:38-40` 注释已写明）。
4. **无依赖漏洞扫描**：无 lockfile、无 `pip-audit`，主依赖停更约 22 个月（`health-backend.md` §7.1）。

---

## 8. 性能瓶颈

| 位置 | 现象 | 量级 | 证据 |
|---|---|---|---|
| **全量 pytest** | 291s（3004 用例，4 workers）；无 xdist 时 562–577s | 门禁期间不能并行做别的（旧 `AGENTS.md` §12 独占规则） | `docs/ARCHITECTURE.md` 考试段、`s2-categories.md`、`curation-final-gates.txt` |
| **pytest 收集** | 3.66s | 可接受 | 2026-11-18 实测 |
| **SQLite 全表/JSON 扫描** | `retention` 的 `due_at` 存在 `learning_events.detail` JSON 里，到期判断要遍历解析、**无法建索引**；`daily_plan` 的合并到期也要扫 | 数据量到万级会明显变慢 | `docs/audit/health-backend.md` §4.2 |
| **向量检索退化为扫描** | `Chunk.embedding` 逐行读进 Python 算相似度，无 ANN 索引 | 片段数千级后可感 | `services/retrieval.py:113-120` |
| **前端首包** | 路由懒加载后主包 **900KB**（raw，`dist/assets/index-C6VSoo9e.js`）；此前 1.30MB → R4 后 854KB，之后又涨回 | 首访 JS 近 1MB | `ls -S frontend/dist/assets`（2026-11-18） |
| **SW 全量预缓存** | `offlineShell` 把 dist 下**所有**文件写进 `FILES` 并 `cache.addAll` | 审计实测预缓存 102 文件 / 3.17MB（含 mermaid、60 个 KaTeX 字体） | `frontend/vite.config.ts:38-52`；`docs/audit/health-frontend.md` §6.2 |
| **dist 体积** | 3.5MB（含 1.2MB KaTeX 字体） | 打包/传输成本 | `du -sh frontend/dist` |
| **DB 体积** | `data/study.db` 20.6MB（2026-11-18） | 备份/恢复可接受 | `ls -la data/*.db` |
| **LLM 延迟** | 请求超时 60s；助手总期限 40s、单次 ≤25s；讲解/课程生成是长尾 | 用户等待与超时降级是常态 | `llm.py:25`、`q9-assistant-design.md` §3 |
| **OCR** | rapidocr onnxruntime 纯 CPU，长 PDF 慢 | 批量导入是"重任务"，需排队 | `requirements.txt`、旧 `AGENTS.md` §11 |

> 性能目前**没有基准测试**；上表是现象与上限，不是 SLO。`RELEASE-CRITERIA.md` A4（首屏 ≤2s、
> 搜索 ≤500ms）**未测**。

---

## 9. 值得关注的风险（**未确认/未来会咬人**）

| # | 风险 | 触发条件 | 建议观察点 |
|---|---|---|---|
| R1 | **豁免到期门禁转红** | 2026-11-26（3 条）/11-29（2 条）/12-12（13 条） | `daily_plan.py`、`mistake_states.py`、`test_b2_mistake_states.py` 先到期，8 天内要么拆要么续期并留理由 |
| R2 | **`teaching.py` 顶上限** | 任何教学功能接线 | 当前 1035/1080；F2 已因此被迫"最小抽取" |
| R3 | **flaky 无机制** | 连续跑两次结果不同 | A5 要求"连续 3 次一致"，门禁只跑一次、不重试；历史 fail 多为环境/并发（如 R1 那次 1 failed） |
| R4 | **覆盖率黑箱** | 拆大文件（`client.ts`/`models`）时 | 无 `--cov` 基线，无法证明重构没砍覆盖 |
| R5 | **文档与代码双向漂移** | 每次发版 | D5/D6 已发生；建议发版前跑"数字重生成"（体检建议的 `check_docs_drift.py` 未做） |
| R6 | **门禁日志不可机读** | 需要追溯"上次为什么红" | D7；建议统一 UTF-8 落固定文件名 |
| R7 | **真实链路靠人肉** | 前端改造批次 | 37 个 cjs 需自备 playwright、需先 build；漏跑无人发现 |
| R8 | **测试替身与生产差异** | 迁移/备份/并发/租约 | 测试永远用内存库，迁移只在真机启动时验证；**升级前必须手备份** |
| R9 | **FTS 漂移累积** | 频繁删除/重索引资料 | 29 行孤儿是历史证据；建议加只读一致性检查入运维脚本 |
| R10 | **开关默认关导致"发版即未启用"** | 对外宣称功能上线 | 发版说明必须逐项列开关与默认值（`config.py:19-48`） |
| R11 | **多用户假设残留** | 若将来加鉴权 | 所有查询已带 `user_id`，但无越权测试矩阵（测试只覆盖单用户） |
| R12 | **手机真机未验证** | 移动端承诺 | A7 未达成；`tests/mobile_a11y_audit.py` 存在但需手工跑 |

---

## 10. 交付前最小复核清单（建议照做）

1. `git status --short` 为空、无其他 agent 在写（旧 `AGENTS.md` §12 独占前提）。
2. `.venv/Scripts/python.exe scripts/quality_gate.py`（**全量**，不加 `--fast`），保留 UTF-8 日志。
3. `git log -1` 记下提交号；把 `pytest` 用例数写进 STATUS（当前应为 3004，若变化需说明原因）。
4. 核对 `docs/QUALITY-EXEMPTIONS.md`：无到期项、无增长项、摘要数字与表格一致。
5. 若有数据/迁移改动：确认走了 dry-run + 人工比对 + 语义守恒（数据迁移硬规则，旧 `AGENTS.md` §21），并有备份路径。
6. 更新 STATUS 的"已知问题"与本文件 §6/§9 的条目（去掉已修的，补新的）。
7. 确认发版说明逐项写了"五个默认关的开关"当前取值，不把"已实现"写成"已启用"。

---

## 附：门禁与测试口径（Lead 复核，2026-11-18）

- 门禁实际 **6 步**：Ruff → Frontend ESLint（**SKIP**，未配置）→ TypeScript → 行数预算 → 架构归属 → 全量 pytest（并行 `-n` 半核）
- 最近一次全量：**PASS，约 3004 passed，耗时 ~188s**
- 前端另有 Node/headless 验收脚本（`tests/*.cjs`），其中 3 个已登记行数豁免
- 已知盲区：ESLint 缺失（前端只有 tsc）、无覆盖率统计、无真机移动端测试
