# F1 论文四阶段导读（施工单，待排期）

> 来源：Paper2Galgame 拆解分析（`docs/reference/benchmark-paper2galgame.md`）Top1 建议 + 用户需求（"像老师带着读 Attention Is All You Need"）。
> 定位：**重构 R 批次之后**的第一批功能（F1），复用现有论文分析与教学检查点机制，**不新建引擎**。
> 状态：设计稿，待评审后排期。

## 一、目标

把现有的"论文分析报告"升级为**分段教学导读**：

```
问题（它想解决什么）→ 方法（怎么做的）→ 证据（实验凭什么支持）→ 结论（所以怎样）
```

每个阶段：讲解（先思路后公式）+ 生活化类比 + **1 个检查点**；答错指出误解并可退回上阶段重讲。

## 二、复用现有能力（零重写）

| 现有 | 用途 |
|---|---|
| `services/papers.py` 八字段分析（研究问题/方法/数据实验/结论/局限/可复现/术语/公式） | 四阶段内容的原始素材，已有"只依据原文、不编造"约束 |
| `services/teaching.py` 讲解生成（三档深度/多风格/检查点/防剧透） | 每阶段的讲解与检查点生成 |
| `services/session_machine.py` 阶段状态机 + rubric 冻结 | 阶段推进、答错回退、证据写入 |
| `LectureReader` 前端组件（不剧透、逐步展开） | 导读阅读界面 |
| `papers.py` 的 generate_checks | 生成阶段检查题 |

## 三、新增内容

### 3.1 后端
1) `services/paper_guide.py`：
   - `build_guide(db, analysis_id) -> Guide`：把八字段分析映射为 4 个阶段
   - 每阶段：`title / goal / content_blocks(讲解段落) / analogy / checkpoint(question+anchors) / source_refs`
   - 阶段推进：`advance(stage, answer)`：答对进下一阶段；答错返回误解解释 + 建议重讲本阶段
2) 接口（按用户隔离）：
   - `POST /api/papers/{analysis_id}/guide` 生成导读（幂等：同 analysis 复用）
   - `GET /api/papers/{analysis_id}/guide` 读取
   - `POST /api/papers/{analysis_id}/guide/{stage}/answer` 提交检查点答案
3) **开关**：`PAPER_GUIDE_ENABLED`（默认关），关闭时行为与现在完全一致

### 3.2 前端
- 论文分析页新增「四阶段导读」入口（仅开关开启时显示）
- 导读页：阶段进度条 + 当前阶段讲解（复用 LectureReader）+ 检查点（复用 QuestionCard）
- 答错：显示误解解释 + 「重讲这一段」按钮

## 四、验收（可执行）

| 项 | 标准 |
|---|---|
| 真实论文 | 用 *Attention Is All You Need*（arXiv PDF）走完四阶段：每阶段有讲解、1 个检查点、答错能退回重讲 |
| 防剧透 | 未提交答案前不显示检查点答案；阶段内不提前泄露后续结论 |
| 溯源 | 每阶段至少 1 条原文引用（来自 analysis 的 evidence/字段） |
| 开关 | 关闭时所有旧接口/页面行为不变 |
| 测试 | 阶段推进/回退、答错重讲、幂等、用户隔离、开关关闭兼容 |
| 成本 | 生成一份导读 ≤ 2 次 LLM 调用（阶段讲解可复用已有分析文本），超时降级为纯文本导读 |

## 五、不做什么（避免重蹈 Paper2Galgame）

- 不做 galgame 外壳：无立绘、无角色 IP、无恋爱剧情、无存档分支
- 不做"伪评估"：检查点必须真实判分并写证据，不用关键词密度冒充理解
- 不做纯线性：每阶段必须可测、可回退

## 六、工期与风险

| 项 | 估 |
|---|---|
| 后端 `paper_guide.py` + 接口 + 开关 | 0.5–1 天 |
| 前端导读页（复用组件） | 0.5 天 |
| 真实论文验收 + 修问题 | 0.5 天 |
| 风险 | 论文长文本导致 prompt 超限（需分节摘要）；检查点质量依赖 rubric 生成 |
