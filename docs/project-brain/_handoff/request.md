TASK: 考试模式前端复验（Task 1 · 修复 D1 与 UI 美化后）
MODE: execute
FILES: 仅允许更新验收脚本 `tests/frontend_exam_mode_verify.cjs`（<=600 行）及 `docs/audit/exam-verify.*`；勿修改 `frontend/src/**` 与 `backend/**`，勿触碰 `data/study.db` 与 `.env`。
ACCEPTANCE:
1. 已提交修复 `fix(exam-frontend)`（`normalizeQuiz` 归一化缺失的 `questions` + `QuizPage` 安全保护 + 4 项 UI 美化），且 `frontend/dist` 已重新构建、`quality_gate.py --fast` PASS。
2. 请重新运行 `node tests/frontend_exam_mode_verify.cjs`（临时库 + `EXAM_MODE_ENABLED=true` 临时后端）：
   - 验证 `A0`（summative 未开考入口）不再白屏
   - 完整跑通 `B0~F1`（开考/粘性倒计时/保存状态徽章/刷新恢复/部分交卷/pending 与 unanswered 不显示为错误或 0 分/显式 `/answers` 解析/390px 无横向溢出）
   - 若脚本中 `C2` 此前按 `id` 校验，请确认真实后端顶层字段是 `attempt_id`（非 `id`）并按实际契约断言。
3. 将 `failed == 0` 实测结果与摘要写入 `_handoff/response.md`。

时间戳：2026-11-18T21:08:30+08:00
