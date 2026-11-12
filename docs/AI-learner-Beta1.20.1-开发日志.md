# AI-learner Beta 1.20.1 开发日志（P0 修复 + B1/B2 + 治理基线）

> 上一版：[AI-learner Beta 1.20 开发日志](AI-learner-Beta1.20-开发日志.md)

## 0. 版本信息

| 项 | 内容 |
|---|---|
| 版本 | **Beta 1.20.1**（修复版） |
| 日期 | 2026-11-12 |
| 主题 | **教学会话 P0 修复、六档掌握度、错题三态、代码治理基线** |

## 1. P0：教学会话创建失败（1.20 遗留）

**现象**：`POST /api/teaching/sessions` 100% 返回 502「题目或评分规则未通过验证」，4/4 复现。

**根因（Codex 诊断，有原始证据）**：
- 会话题库的语义隔离核验把「私有评分字段（answer/explanation/anchors）」混入公开题面一起判断，导致 5/6 次误判 `unsafe`
- 核验同时混入「题型/锚点质量」限制，进一步放大误判
- 原核验只返回布尔值、不给理由，无法定位

**修复**：
1. 核验输入拆为 `public_prompts` / `private_reference`，明确私有字段含答案属合法
2. 只在这些情况判 unsafe：公开题面含完整答案、完整同义结论/解析、交叉泄漏、照抄或纯是非猜测
3. 返回协议改严格 JSON `{safe, reasons[]}`；解析/网络失败归 `llm_error` 并重试同一候选
4. 真正 unsafe → 按 reasons 定向重生成一次；二次仍 unsafe 才降级模板题库
5. 模板题库清洗：去掉 Markdown 表头/分隔行/代码围栏；优先完整句；每题 3 anchors
6. 可观测：记录 model/template 比例与 reasons 类别；连续 3 次有效拒绝输出诊断提示

**验收（真实模型，DB 副本，临时端口 8010）**：
- 修复前：model 0/3（全模板）
- 修复后：**model 3/3**，创建 23–26 秒/个，作答 verdict=independent 并推进到 teach
- 新增 19 项回归测试

## 2. B1：六档掌握度 + 证据门禁（承接插件内核）

- 六档：没接触过 → 见过 → 能跟做 → 能独立做 → 熟练稳定 → 能讲明白
- 证据表 `knowledge_evidence` + 跨表去重（同一次作答只计一次）
- 门禁：能独立做 ≥1 条独立正确；熟练稳定 ≥2 条且跨时；能讲明白 ≥3 条 + 四锚点
- `POST /api/knowledge-points/{id}/explain` 四锚点（方法/理由/边界/新例）
- 历史回溯：0 条可靠证据，12 个知识点标「待校准」（不伪造）
- 修复：讲解缓存命中也校验 checkpoint（含代码围栏定位）

## 3. B2：错题三态 + 每日任务理由链

- 错题三态：待验证 / 已订正 / 已复做对；订正强制 cause+fix；复做对须新作答证据
- 每日任务：每条带 reason / source（资料+片段/页码）/ target_point / minutes
- 预算约束 Σminutes ≤ 每日预算；watch 与 practice 成对；到期复习优先；不越档
- 前端：三态徽章与筛选、订正表单、复做入口、理由链与预算提示

## 4. 移动端 390 横向溢出：未复现（保留证据）

- Edge 157 headless + CDP mobile 390×844 实测 8 个页面 `scrollWidth/innerWidth` 全 390/390
- `tests/mobile_a11y_audit.py --engine cdp` 49 项 0 失败
- 结论：原 QA 报告的「全站溢出」未复现，可能是测量方式差异；保留审计脚本作为回归门禁

## 5. S0：代码治理基线

- `scripts/quality_gate.py`：ruff + tsc + pytest + 单文件行数预算
- `ruff.toml`：最小规则集（只拦新增）
- `docs/ARCHITECTURE.md`：六域归属地图 + 覆盖率校验脚本
- `docs/QUALITY-EXEMPTIONS.md`：存量超标登记（责任人/期限/上限）
- 开工前检查清单 `docs/checkpoints/pre-work-checklist.md`

## 6. 验收

| 项 | 结果 |
|---|---|
| 全量 pytest | 见发布提交（目标 ≥2255 passed） |
| 前端 tsc/build | 通过 |
| quality_gate | 目标 PASS（ruff 已清、行数按登记放行） |
| 教学会话真实链路 | 3/3 model，作答推进 normal |
| 移动端审计 | 49 项 0 失败 |
