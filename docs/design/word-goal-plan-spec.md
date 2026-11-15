# 单词学习：目标驱动计划 + 两阶段会话（设计稿）

## 目标
把"随机刷词"改成"按目标推进"：CET-4 每周 100 词 → 工作日每天 20 词（10 词/组 × 2 组）→ 每组两阶段 → 每周阶段小测。

## 数据模型（不改现有表语义，新增最小字段）
- `word_goals`: id/user_id/book(CET-4)/target_per_week/deadline/created_at/status
- 每日配额派生（工作日 20/天），完成记录沿用 `user_words.mastered` + 新增 `word_task_completions`（date, count, goal_id）
- 阶段小测：`stages`（goal_id, week_start, quiz_id, status）

## 会话状态机（每组 10 词）
```
组开始 → 闪卡自检(词/音标/例句; 认识|模糊|不认识)
      → 选择题(题干=单词; 4 选 1 释义; 认识的抽 1-2 个; 其余全测)
      → 组结算(正确率, 错词进复习, 进度 +10)
```
- 闪卡自评不写证据；选择题答对/错写 `knowledge_evidence`（word 类，独立/未提示）
- 组结算可"再练错词"或"下一组"

## API（沿用现有 words 路由风格）
- `GET /api/words/plan?date=` → 今日词表（分组、进度、是否含阶段小测）
- `POST /api/words/goals` 创建目标（每周词数/工作日起算）
- `POST /api/words/sessions` 开始一组 → 返回词表与阶段
- `POST /api/words/sessions/{id}/answer` 提交选择（幂等、写证据）
- `POST /api/words/stages/{id}/quiz` 阶段小测生成（每周自动、可手动补）

## 前端
- 英语页：目标卡（本周进度/今日 20 词）+ 组卡片（10 词）+ 两阶段面板 + 组结算
- 修 Bug：选择题显示题干单词
- 阶段小测入口与结果页（复用随堂测 UI，不锁问答）

## 验收
1) 建目标 CET-4 每周 100 → 工作日每日 20，周末不排
2) 一组 10 词：闪卡→选择题→结算，认识的跳过但抽验 1-2
3) 选择题写证据、闪卡不写
4) 每周自动阶段小测可生成并作答
5) 选择题题干显示单词（Bug 修复）
6) 全量门禁 PASS
