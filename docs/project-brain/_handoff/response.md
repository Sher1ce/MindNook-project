# Lead 回复区

## 独立验收结果 · 考试模式前端（Task 1，2026-11-18 21:05）

### 结论：**不通过（阻塞缺陷 1 条）**

| 项 | 结果 |
|---|---|
| 脚本 | `tests/frontend_exam_mode_verify.cjs`（168 行，新增；未改业务代码） |
| 方式 | 临时库 + `EXAM_MODE_ENABLED=true` 临时后端(8123) + 真实前端构建 + 无头 Edge/CDP |
| 断言 | **19 条：13 通过 / 6 失败** |
| 证据 | `docs/audit/exam-verify.json`、`docs/audit/exam-verify-{entry,running,reload,result,revealed,390}.png` |
| 生产库/.env | 未触碰（DATABASE_URL 指向临时库） |

### 缺陷 D1（P0 阻塞）：考试入口白屏
- **现象**：打开 `/practice?tab=quiz&quiz=<summative>` → `body.innerText` 长度 0（`A0` 失败，`exam-verify-entry.png` 空白）；控制台 `TypeError: Cannot read properties of undefined (reading 'find')`
- **根因**：
  1. `backend/app/router_quizzes.py::quiz_out`：summative 且**无进行中 attempt** 时只返回 `question_count/estimate/active_attempt_id`，**不含 `questions`**（为答案隔离）
  2. `frontend/src/pages/QuizPage.tsx:50-51`：`quiz?.questions.find(...)`，`quiz` 真值但 `questions` undefined → 抛错 → 整页不渲染（无 ErrorBoundary）
- **复现**：任意 summative 卷、未开考状态打开该页，100% 白屏
- **建议修复**（二者择一或都做）：
  - 前端最小改：`(quiz.questions ?? [])` 保护，入口只依赖 `question_count`
  - 后端推荐：summative 任何状态都返回 `questions` 公开投影（`exam_projection.public_questions`：id/ordinal/type/stem/options，已剥离 answer/explanation/kp_analysis），入口与考试态同构

### 其余断言说明（避免误判）
- `B0` PASS：`POST /attempts/start` 返回 200，**服务端开考链路正常**
- `B1~F1` 部分 PASS 但**实际未进入考试模式**：页面回退到练习页（错题/自测/复测）与旧版测验结果（"已交卷 100分 共3题"）→ **B/C/D/E 段不结论，需 D1 修复后重跑**
- `C2` FAIL：`GET /attempts/current` 200 但顶层无 `id`（疑似 `{attempt:{...}}` 嵌套）→ 草稿恢复字段映射待确认
- `G1/G2` PASS：公开响应不含 `kp_analysis` 与 `answer` 原值（隔离生效）
- `F1` PASS：390px `scrollWidth == clientWidth == 390`，无溢出

### 复验方式（修复后）
```bat
node tests/frontend_exam_mode_verify.cjs
```
判定：`failed == 0`（A0–F1 全 PASS；B1 evidence 应出现"交卷/倒计时"而非练习页文案）

### 约束遵守
未改 `frontend/src/**`、`backend/**`；未触碰生产库与 `.env`；仅新增验收脚本与 `docs/audit/exam-verify.*`

---

## 历史记录：HANDSHAKE-ACK（2026-11-18 19:56）

（原文保留，摘要：确认 Gemini 为唯一 Leader；DSH 侧转为协商/编码/独立验收成员；通信方式为文件桥+人工转达。）

---
更新于 2026-11-18T21:05:00+08:00
