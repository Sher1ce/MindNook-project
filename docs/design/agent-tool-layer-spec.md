# 产品内 AI 工具层规格（Agent Tool Layer v1，排队中）

> 2026-11-15 用户确认排入队列。目标：让应用内 AI 具备**可控主动性**（L1 建议 + L2 连续只读调用），不引入开发期 Harness 内核。

## 一、为什么需要工具层
AI 之所以能"针对你讲"，不是模型更强，而是**能读到你的学习状态**（掌握度/错题/资料片段）。无上下文的聊天只能泛泛而谈（现状首页 AI 的问题）。

## 二、分层与边界
| 级别 | 能力 | 写操作 | 状态 |
|---|---|---|---|
| L0 | 只读问答（现有课程内问答） | 无 | 已有 |
| L1 | AI 输出**建议动作卡片**，用户一键执行 | 用户确认后执行 | 本批做 |
| L2 | AI 可**连续调用只读工具**（检索→诊断→生成草稿），写操作仍确认 | 确认后 | 本批做 |
| L3 | 后台自主任务（定时巡检/自动整理） | 自动 | 暂不做 |

## 三、工具清单（v1，12 个）
### 检索（读）
1. `search_knowledge_points(query, subject_id?)` → [{id,name,subject,course,lesson,stage}]
2. `get_knowledge_point(id)` → 知识点详情（含所属课程/讲次/关联资料）
3. `search_chunks(query, subject_id?, knowledge_point_id?, limit≤8)` → [{chunk_id,text,locator,doc_id,title}]
4. `get_lecture_blocks(lesson_id)` → [{block_id,title,order_index,has_checkpoints}]
5. `get_curriculum(subject_id)` → 课程→讲次→块的结构

### 诊断（读）
6. `get_mastery(point_id)` → {stage, evidence_count, last_activity, weak_reasons[]}
7. `get_mistakes(point_id | subject_id, limit≤10)` → [{question, wrong_count, error_cause, last_at}]
8. `get_review_due(subject_id?)` → 到期复习清单

### 生成（草稿，不落库）
9. `generate_lecture(point_id, sources[], depth, style)` → 结构化讲解（见 DESIGN-SYSTEM §5）
10. `generate_chapter_notes(chapter_id, sources[], weak_points[])` → 结构化笔记
11. `create_practice_draft(point_ids[], count, difficulty)` → 练习集草稿
12. `propose_plan(goal, minutes_per_day, horizon_days)` → 计划草稿

### 落库（写，需用户确认）
- `save_note(draft_id)` / `save_lecture_draft(draft_id)` / `create_practice(draft_id)` / `apply_plan(draft_id)`
- 写操作必须：显示差异预览 → 用户点确认 → 审计日志（谁/何时/改了什么/可回滚）

## 四、运行时约束
- **调用预算**：单次会话 ≤8 次工具调用；单次生成 ≤2 次 LLM 请求（沿用 F1 的预算思路）
- **参数校验**：白名单 + schema 校验；禁止工具参数拼接任意查询
- **审计**：每次调用记 {tool, args_hash, duration_ms, result_size, user_id}
- **可回滚**：所有写操作留快照或反向操作
- **失败降级**：工具失败 → 明确告知"取不到资料"，不编造

## 五、示例链路（二项式定理讲解）
```
search_knowledge_points("二项式定理")            → point_id
get_curriculum(subject) + get_lecture_blocks     → 讲次与块
search_chunks("二项式 系数", point_id, limit=5)   → 原文片段（带页码）
get_mastery(point_id) + get_mistakes(point_id)   → 档位=见过；错因=符号错误 2 次
generate_lecture(point_id, sources, depth=standard, style=structured)
  → 结构化讲解（结论/为什么/怎么做/易错/例题/自测）+ citations
返回建议动作：开始练习 3 题 / 生成章节笔记 / 加入复习
（可选）save_lecture_draft → 用户确认后落库
```

## 六、验收
1) AI 讲解某知识点时，能引用至少 1 条资料片段（可点开定位）
2) 能说出"你在这错过 N 次"（来自 get_mistakes）
3) 生成内容严格遵守 DESIGN-SYSTEM §5 结构（无大段文字直出）
4) 写操作 100% 需要确认，且有审计记录
5) 单次会话工具调用 ≤8，LLM 请求 ≤2（超限降级）
6) 工具失败时不编造，明确提示

## 七、不做
- 不内置 Harness/Shell/文件系统工具
- 不允许 AI 直接改数据库
- 不做 L3 自主后台任务（等 L1/L2 稳定后再评估）
- 不在前端执行任意 AI 生成代码
