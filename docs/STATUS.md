# AI-learner 当前状态看板

> 更新规则：**每批完成 / 每次暂停 / 每次发版**必须更新本文件。压缩上下文后先读 `PROJECT-CHARTER.md` 再读这里。
> 最后更新：2026-11-12 20:24（S2后端全量通过；随后并行前端改动导致当前行数门禁FAIL，未提交、未发布）

## S2 未发布工作（2026-11-12）

| 任务 | 状态 | 验收证据 |
|---|---|---|
| 分类树后端 | 已实现邻接表、CRUD、分页/懒加载、递归计数、学科归类、防环/越权/深度与节点预算 | `tests/test_categories.py`：49 passed；并发移动、同名竞争、跨用户404均覆盖 |
| 迁移与回滚 | preview 只读规则建议；apply 同事务保存分类、归属与快照，proposal 幂等；rollback 精确反向操作，后续结构编辑冲突409 | 应用→回滚→新预览→再应用、失败原子性、旧ID/外键保留回归通过 |
| S2冻结快照完整门禁 | **PASS**；全量 **2335 passed**（基线2286+新增49），1条依赖弃用警告，562.63秒 | `docs/audit/s2-quality-gate.txt`；Ruff、TypeScript、行数PASS；ESLint缺配置SKIP |
| 随后当前工作区快速门禁 | **FAIL**（并行前端改动）；后端未变，未重复pytest | `docs/audit/s2-final-fast-gate.txt`；client.ts 1299>1275、types.ts 1444>1411，行数豁免零增长失败；Ruff/TypeScript仍PASS |
| 架构与独立评审 | **94/94 PASS**；独立静态复审无阻塞项 | `python scripts/check_architecture.py`；协议 `docs/design/s2-categories.md` |

未提交、本批执行者未修改前端、未重启8000、未应用真实数据迁移；运行服务仍为 Beta 1.20.1。`backend/app/models.py` 仅新增可空 Subject.category_id，保持834行原预算；共享 schemas.py 未改，旧响应兼容增加 category_id。完整门禁结束后，另一个写入方新增了 frontend/src/api/types.ts 和 client.ts 的变更；已原样保留，未修正或抬高预算，也未将旧快照PASS宣称为当前工作区PASS。

**限制/待决策**：分类写入仅支持SQLite；旧 subjects/chapters 字段保留并标 legacy/deprecated，分类/迁移入口永久不改旧字段，旧业务写API仍保留，是否全局封禁已向用户澄清但未获答复。回滚遇后续相关编辑返回409，不覆盖新数据。preview为本地规则建议，置信度不是校准概率。

另有来源未确认的并行文档 `docs/design/category-migration-proposal.md`，已保留、未修改，未将其作为本批实现或验收证据。

## 一、版本与提交

| 项 | 值 |
|---|---|
| 线上版本 | **Beta 1.20.1**（2026-11-12 发布），服务运行中 `http://127.0.0.1:8000` |
| 主题 | 教学会话 P0 修复（3/3 model 题库）、B1 六档掌握度、B2 错题三态+理由链、S0 代码治理基线 |
| 开发日志 | `docs/AI-learner-Beta1.20.1-开发日志.md` |

## 二、本批完成内容（已验证）

### P0 教学会话（1.20 遗留，已彻底修复）
- 根因：语义隔离核验把私有字段（answer/explanation/anchors）当公开题面判泄漏 → 5/6 误判 unsafe
- 修复：拆分 `public_prompts` / `private_reference`；严格 JSON `{safe, reasons}`；同候选重试；定向重生成；最后才降级模板；模板清洗 Markdown 表格/围栏
- 验收：修复前 model 0/3 → **修复后 model 3/3**（23–26 秒/个），作答 verdict=independent 推进 teach；新增 19 项回归

### B1 六档掌握度 + 证据门禁
- 六档：没接触过→见过→能跟做→能独立做→熟练稳定→能讲明白
- `knowledge_evidence` 跨表去重；门禁 1/2/3 条独立正确；跨时复测；四锚点 explain
- 历史回溯 0 条可靠证据，12 点标「待校准」；讲解缓存命中也校验 checkpoint

### B2 错题三态 + 每日任务理由链
- 三态：待验证/已订正/已复做对；订正强制 cause+fix；复做对须新作答证据（复用 B1 证据键）
- 任务理由链：reason / source(doc+chunk/页码) / target_point / minutes；预算硬约束；watch+practice 成对；不越档
- 前端：三态徽章筛选、订正表单、复做入口、理由链与预算提示

### S0 代码治理基线
- `scripts/quality_gate.py`（ruff+tsc+pytest+行数预算）、`ruff.toml`、`docs/ARCHITECTURE.md`（六域地图，91/91 模块归属）、`docs/QUALITY-EXEMPTIONS.md`、AGENTS 治理规则、开工前检查清单

### 移动端 390 溢出：未复现
- CDP mobile 390×844 实测 8 页 scrollWidth/innerWidth 全 390/390；`mobile_a11y_audit.py --engine cdp` 49 项 0 失败；保留为回归门禁

## 三、测试与门禁基线

| 项 | 结果 |
|---|---|
| 全量 pytest | 未发布S2工作区 **2335 passed**，0失败（2026-11-12 20:21）；发布基线2286 passed |
| quality_gate（ruff/tsc/行数） | **PASS**（ESLint 未配置，降级 SKIP） |
| 前端 tsc/build | 通过，产物输出 frontend/dist |
| 教学会话真实链路（8010 副本） | 3/3 model，作答推进 normal |
| 教学会话手动复验（8000 正式库） | 200，`quality=model model_ratio=1.000` |

## 四、真实数据

| 项 | 数量 |
|---|---|
| 学科 | 7 |
| 资料 | 48 份 / 809 片段（含「高等数学 一单元习题（图片转写）」22 片段） |
| 知识点 | 146（六档已上线；历史证据 0，12 点待校准） |
| 课程 | 7 门 × 4 课时 |
| 讲义块 | 29 |
| 错题复习 | 5 条（5 条均暂无知识点映射 → 计划为空属数据问题） |
| 材料库 | 126 个学习文件 / 1.03GB（`data/材料库/`，已 gitignore） |

## 五、已知问题

1. **ESLint 未配置**：前端 lint 仅靠 tsc（S0 遗留，降级覆盖）
2. **行长技术债**：`daily_plan.py` 750 / `mistake_states.py` 848 / 多个存量文件 >600（已登记豁免，S2 内拆分）
3. 知识点粒度不齐；旧五级/百分比链路仍存在（标 deprecated，待 S2 清理）
4. 5 条复习记录无知识点映射 → 每日计划为空（需数据修复）
5. 手机端真机未验证
6. 服务手动启动；无开机自启/备份自动化（按用户要求延后到 Exe 阶段）
7. S0 遗留：ruff 已清、行数已登记；豁免 2026-11-26/12-12 到期需复核

## 六、下一步（按规格 S2 起）

| # | 任务 | 说明 |
|---|---|---|
| 1 | **S2 分类树** | 后端已验收、未发布；前端接入与真实数据预览确认尚未执行，旧业务写API是否封禁待用户确认；详见顶部未发布工作 |
| 2 | 资料治理 | 导入后自动整理流水线（低风险自动/高风险确认）；识别校验（内容+结构）；重复仅关联 |
| 3 | S3 导入管线 + orchestrator | 复用 archive 租约；先编排出题；角色白名单、限轮次/超时 |
| 4 | S4 IA/视觉 | PageHeader 单主操作、右侧上下文面板、Tab 收敛、章末习题、知识地图多视图、生成笔记 |
| 5 | 教学体验补充 | 独立练习协议、讲解阅读器、QuestionCard、学科自适应强度、专注模式 |
| 6 | 数据修复 | 5 条复习记录补知识点映射；12 点待校准重算 |

## 七、环境事实（恢复时用）

- 项目：`D:\Projects\study-agent`（Python 3.12 `.venv`，前端 Vite+React）
- 启动：`.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000`
- DB：`data/study.db`；备份：`scripts/backup_restore.py backup`
- 门禁：`.venv\Scripts\python.exe scripts/quality_gate.py [--fast]`
- 开工检查：`docs/checkpoints/pre-work-checklist.md`
- 规格：`docs/design/ia-and-automation-spec.md`；决策：`docs/design/decisions-2026-11-12.md`
- 插件协商结论：`docs/audit/plugin-adoption-plan.md`
- Codex：`C:\Users\aa159\AppData\Local\OpenAI\Codex\bin\<hash>\codex.exe`；协商桥接超时 600s
- Shell 需 `C:\Program Files\Git\bin` 在用户 PATH（已配置）
