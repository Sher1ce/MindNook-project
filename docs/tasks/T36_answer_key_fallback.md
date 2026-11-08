# T36 —— 答案对照与判分依据（官方答案键优先，AI 自解兜底）

前置：S2 课程/自测判分已存在。只改 backend/、frontend/src/、tests/。禁止 git commit。

## 背景

用户提供第一章习题答案 PDF（已入库，4 份）。但**不能保证每次作业都有答案**，所以答案来源要分三级：

```
① 官方答案键（检索命中，相关度≥阈值）→ 权威答案，引用 [1]
② 无答案键 → AI 自解生成标准答案（分步推导 + 自我验算，标注 AI 推导）
③ 歧义/高风险 → 明确标注"未经官方答案核对"，允许用户纠正
```

## 一、后端

### 1. `services/answer_key.py`（新增）

- `find_answer_key(db, question, document_ids=None) -> {found, document_id, quote, locator, similarity} | None`
  - 用现有检索（FTS+向量）在用户文档中查与题目最相关的片段
  - 相关度阈值可配（默认 0.55）；命中须含题号/题干关键词（数字题号匹配 + 词面覆盖）
  - 命中返回原文片段与 locator（用于引用 [1]）
- `generate_answer(llm, question, context) -> {answer, steps, confidence, warnings}`
  - prompt：分步推导、给出最终答案、自我验算；输出结构化 JSON
  - `confidence: high|medium|low`；数学题要求验算步骤
- `resolve_answer(db, question, document_ids=None, allow_ai=True)`：按三级降级返回（含 `source: "official"|"ai"|"none"`）

### 2. 判分接入

- `POST /api/quizzes/{id}/submit`：
  - 客观题（单选/多选/判断）仍按内置答案判分
  - 简答/计算题：先 `find_answer_key`，命中则用官方答案做对照判分并记录 `answer_source=official`；未命中则 AI 自解 → 对照判分并标 `answer_source=ai`（评分说明中注明"AI 推导答案，供参考"）
  - 判分结果每道题增加 `reference_answer`、`answer_source`、`reference_citations`
- `GET /api/quizzes/{id}/attempts/{attempt_id}/answers`：返回每题标准答案对照（官方/AI/无）
- `POST /api/quizzes/{id}/questions/{qid}/answer-correction`：用户提交纠正；`{answer, reason?}`，保存为 `answer_corrections` 表（用户确认版），后续同题干优先使用

### 3. 数据

- `answer_corrections(id, user_id, question_hash, question_text, answer, source, created_at)`；question_hash 用题干归一化哈希

## 二、前端

- 交卷后的结果页：每题展开「答案对照」
  - 官方答案（带 `[1]` 可点开原文）
  - 或 AI 推导答案 + 徽章「AI 推导，仅供参考」
  - 我的作答与差异提示
- 「纠正答案」入口：输入正确答案 + 原因，保存后展示"已采用你的纠正"
- 课程上课页的练习结果同样展示

## 三、测试（tests/test_answer_key.py）

1. 官方答案解析：mock 检索命中 → `answer_source=official`、citation 存在
2. 无答案键降级：AI 自解被调用、`answer_source=ai`、标记警告
3. 关闭 AI（`allow_ai=false`）→ `answer_source=none`，不判简答分（提示需人工）
4. 纠正流程：保存后用同题干提交 → 优先使用纠正版
5. 检索阈值：低相关度不误用官方答案
6. 用户隔离：他人答案/纠正不可见
7. 全量 pytest 通过（当前 1185 项左右）

## 四、验收

用第一章答案 PDF 出题：命中答案键 → 官方答案对照；临时创建一道答案键中没有的题 → AI 推导答案且标注；用户纠正后再次判分使用纠正答案。
