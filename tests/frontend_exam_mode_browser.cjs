// Domain: shared. 真实页面验收：自测答题进入考试模式（计时/锁问答），提交后解锁；讲解页可视化不受影响。
// 需先 npm run build。用法：node tests/frontend_exam_mode_browser.cjs <playwright 模块路径>
// 使用临时 preview 端口与 mock API，不连接 8000。
const assert = require('node:assert/strict');
const path = require('node:path');
const { createRequire } = require('node:module');
const { pathToFileURL } = require('node:url');
const root = path.resolve(__dirname, '../frontend');
const req = createRequire(path.join(root, 'package.json'));
const spec = require('./fixtures/f2_v1_cases.json')[0].spec;
const ref = 'sha256:' + 'a'.repeat(64);

(async () => {
  const { preview } = await import(pathToFileURL(req.resolve('vite')).href);
  const server = await preview({ root, configFile: false, preview: { host: '127.0.0.1', port: 0, strictPort: true } });
  const base = `http://127.0.0.1:${server.httpServer.address().port}`;
  const { chromium } = require(process.argv[2] || 'playwright');
  const browser = await chromium.launch({ headless: true, ...(process.platform === 'win32' ? { channel: 'msedge' } : {}) });
  const page = await browser.newPage({ viewport: { width: 1365, height: 1000 } });
  page.setDefaultTimeout(15000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  let checks = 0;
  const ok = (value, message) => { checks++; assert.ok(value, message); };
  const question = { id: 'q1', ordinal: 1, type: 'short_answer', stem: '说明二项式系数的组合意义。',
    options: [], source_document_id: 'doc', source_quote: '题干原文' };
  const quiz = { id: 'quiz1', title: '考试模式验收', created_at: '2026-11-15T00:00:00Z',
    questions: [question], last_attempt: null };
  const summary = { id: 'quiz1', title: '考试模式验收', created_at: '2026-11-15T00:00:00Z',
    question_count: 1, last_score: null };
  const submission = { quiz_id: 'quiz1', score: 100, correct_count: 1, total: 1,
    attempt_id: 'attempt1', results: [{ question_id: 'q1', correct: true, your_answer: '每个位置二选一',
      my_answer: '每个位置二选一', score: 100, grading_status: 'graded', correct_answer: '组合计数',
      explanation: '每个位置二选一，共 2^n 种。', source_quote: '题干原文', answer_source: 'builtin',
      reference_answer: '组合计数', reference_citations: [], reference_steps: [], reference_confidence: 'high',
      reference_warnings: [] }] };
  const subject = { id: 's', name: 'F2 数学', document_count: 0, created_at: '2026-11-14T00:00:00Z' };
  const course = { id: 'c', subject_id: 's', title: 'F2 课程', total_lessons: 1,
    status: 'active', source_document_ids: [], created_at: '2026-11-14T00:00:00Z' };
  const lecture = '## 二项式方法\n\n从每个括号选择一个字母，观察组合数的来源。\n\n计数与带符号项值需要分别理解。';
  const lesson = { id: 'l', course_id: 'c', title: '二项式方法', content_md: lecture, order_index: 1, status: 'in_progress' };
  await page.route('**/api/**', async route => {
    const url = new URL(route.request().url());
    const reply = json => route.fulfill({ json });
    if (url.pathname === '/api/auth/status') return reply({ auth_enabled: false, authenticated: false, user: null, quota: null });
    if (url.pathname === '/api/system/trial-status') return reply({ active: false });
    if (url.pathname === '/api/quizzes/attempts/active') return reply(null);
    if (/^\/api\/quizzes\/[^/]+\/estimate$/.test(url.pathname)) {
      return route.fulfill({ status: 404, json: { detail: 'exam mode disabled in client-only browser test' } });
    }
    if (url.pathname === '/api/quizzes') return reply([summary]);
    if (url.pathname === '/api/quizzes/quiz1' && route.request().method() === 'GET') return reply(quiz);
    if (url.pathname === '/api/quizzes/quiz1/submit') return reply(submission);
    if (url.pathname === '/api/documents') return reply([]);
    if (url.pathname === '/api/learning/start') return reply({ subject, course, lesson,
      assistant: { subject_id: 's', persona: '', style: {}, contract: '', version: 1 },
      blocks: [{ id: 'b1', title: '二项式方法', order_index: 0, has_teaching: true }],
      progress: { done: 0, total: 1 } });
    if (/\/blocks\/b1\/teach$/.test(url.pathname)) return reply({ block_id: 'b1', lecture_md: lecture,
      questions: [], checkpoints: [], depth: 'standard', style: 'default', cached: true,
      visualizations: [spec], visualization_notices: [], teaching_ref: ref });
    if (url.pathname === '/api/subjects') return reply([subject]);
    if (/\/subjects\/s$/.test(url.pathname)) return reply(subject);
    if (url.pathname === '/api/learning/insights/daily') return reply({ date: '2026-11-15', weak_points: [],
      learned_blocks: 0, answered: 0, correct: 0, duration_minutes: 0, summary: '', suggestion: '' });
    if (url.pathname.includes('/assistant')) return reply({ subject_id: 's', persona: '', style: {}, contract: '', version: 1 });
    return reply([]);
  });
  try {
    // 1) 生成入口：预告考试模式，但尚未计时。
    await page.goto(`${base}/practice?tab=quiz`);
    await page.getByText('生成后进入考试模式', { exact: false }).waitFor();
    ok(await page.locator('[data-exam-timer]').count() === 0, '进入生成入口时不启动计时');
    const fab = page.getByRole('button', { name: '打开问 AI 面板', exact: true });
    ok(await fab.isEnabled(), '未答题时问 AI 可用');

    // 2) 打开一份未提交的自测 → 考试模式：计时、锁定问答。
    await page.getByRole('button', { name: '查看', exact: true }).click();
    await page.getByRole('heading', { name: /说明二项式系数的组合意义/ }).waitFor();
    await page.locator('[data-exam-timer]').waitFor();
    ok(await page.getByRole('timer', { name: '已用时' }).isVisible(), '答题界面显示计时器');
    ok(await page.getByText('测验进行中，已锁定问答', { exact: false }).first().isVisible(), '答题界面显示问答锁定');
    const lockedFab = page.getByRole('button', { name: '测验进行中，已锁定问答', exact: true });
    ok(await lockedFab.isDisabled(), '考试模式禁用问 AI 按钮');
    await page.keyboard.press('Control+j');
    ok(await page.locator('#quick-ask-panel').count() === 0 || !(await page.locator('#quick-ask-panel').evaluate(
      element => element.hasAttribute('open'))), '考试模式下快捷键打不开问答面板');

    // 3) 提交后解锁：计时消失、问答恢复。
    await page.locator('[id^="question-"] textarea').first().fill('每个位置二选一，共 2^n 种');
    await page.getByRole('button', { name: '提交答案', exact: true }).click();
    await page.getByText('本次自测得分', { exact: false }).waitFor();
    ok(await page.locator('[data-exam-timer]').count() === 0, '提交后计时停止并移除');
    ok(await page.getByText('测验进行中，已锁定问答', { exact: false }).count() === 0, '提交后解除问答锁定');
    const freeFab = page.getByRole('button', { name: '打开问 AI 面板', exact: true });
    ok(await freeFab.isEnabled(), '提交后问 AI 恢复可用');

    // 4) 讲解页保持原样：可视化可展开，问答可用。
    await page.goto(`${base}/learning/s`);
    const expand = page.getByRole('button', { name: '展开操作示例', exact: true });
    await expand.waitFor();
    ok(await page.getByRole('button', { name: '打开问 AI 面板', exact: true }).isEnabled(),
      '讲解页问答保持可用');
    await expand.click();
    await page.getByRole('region', { name: '二项式定理交互' }).waitFor();
    ok(await page.getByRole('region', { name: '二项式定理交互' }).isVisible(), '讲解页可视化仍可交互');

    assert.deepEqual(errors, []);
    console.log(`frontend_exam_mode_browser: ${checks} checks passed`);
  } finally {
    await browser.close();
    await new Promise(resolve => server.httpServer.close(resolve));
  }
})().catch(error => { console.error(error); process.exit(1); });
