// Run after the frontend build. Uses an ephemeral preview port and mocked API responses.
const assert = require('node:assert/strict');
const path = require('node:path');
const os = require('node:os');
const { createRequire } = require('node:module');
const { pathToFileURL } = require('node:url');
const root = path.resolve(__dirname, '../frontend');
const req = createRequire(path.join(root, 'package.json'));

(async () => {
  const { preview } = await import(pathToFileURL(req.resolve('vite')).href);
  const server = await preview({ root, configFile: false, preview: { host: '127.0.0.1', port: 0, strictPort: true } });
  const base = `http://127.0.0.1:${server.httpServer.address().port}`;
  const { chromium } = require(process.argv[2] || 'playwright');
  const browser = await chromium.launch({ headless: true, ...(process.platform === 'win32' ? { channel: 'msedge' } : {}) });
  const page = await browser.newPage({ viewport: { width: 1280, height: 1000 } });
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const questions = ['official', 'ai', 'none'].map((source, index) => ({ id: source, ordinal: index + 1,
    type: 'calculation', stem: source === 'official' ? '习题 1.1 第 1 题，求集合的并集与交集' : '求函数 $f(x)=x^2$ 的导数',
    options: [], source_document_id: 'doc', source_quote: '题干原文' }));
  const results = questions.map(question => ({ question_id: question.id, correct: question.id !== 'none',
    your_answer: '我的计算结果', my_answer: '我的计算结果', score: question.id === 'none' ? null : 100,
    grading_status: question.id === 'none' ? 'pending' : 'graded', correct_answer: '参考答案',
    explanation: '对照关键条件和求解步骤。', source_quote: '原题', answer_source: question.id,
    reference_answer: question.id === 'none' ? '' : question.id === 'official' ? '$A\\cap B=[-9,-6)$' : "$f'(x)=2x$",
    reference_citations: question.id === 'official' ? [{ index: 1, document_id: 'doc', document_title: '第一章习题答案', locator: 'p.2#1', quote: '第一题的官方原文片段' }] : [],
    reference_steps: question.id === 'ai' ? ['利用幂函数公式求导。', '自我验算，在 $x=1$ 处导数为 2。'] : [],
    reference_warnings: question.id === 'none' ? ['暂无可靠参考答案，需人工判分'] : [] }));
  const attempt = { id: 'attempt', quiz_id: 'quiz', score: 100, correct_count: 2, total: 3,
    submitted_at: '2026-11-08T00:00:00Z', answers: Object.fromEntries(questions.map(q => [q.id, '我的计算结果'])),
    results, snapshot_available: true };
  const quiz = { id: 'quiz', title: '答案对照测试', created_at: '2026-11-08T00:00:00Z', questions, last_attempt: attempt };
  const progress = { course_id: 'course', stable_version: 1, total: 1, completed: 0, percent: 0, status: 'active' };
  const course = { id: 'course', title: '高等数学', stable_version: 1, source_document_ids: ['doc'], progress,
    total_lessons: 1, completed_lessons: 0, status: 'active', lessons: [{ id: 'lesson', course_id: 'course',
      order_index: 1, title: '函数与极限', content_md: '# 复习函数与极限', objectives: [],
      status: 'in_progress', quiz_id: 'quiz', estimated_minutes: 30 }] };
  let rejectCorrection = true;
  const corrections = [];
  await page.route('**/api/**', async route => {
    const endpoint = new URL(route.request().url()).pathname;
    if (endpoint === '/api/quizzes/quiz') return route.fulfill({ json: quiz });
    if (endpoint === '/api/quizzes/pending') return route.fulfill({ json: { ...quiz, id: 'pending', questions: [questions[2]],
      last_attempt: { ...attempt, quiz_id: 'pending', score: 0, correct_count: 0, total: 1, results: [results[2]] } } });
    if (endpoint === '/api/courses/course') return route.fulfill({ json: course });
    if (endpoint.endsWith('/answer-correction')) {
      corrections.push(route.request().postDataJSON());
      if (rejectCorrection) return route.fulfill({ status: 503, json: { detail: '保存失败，请重试' } });
      return route.fulfill({ json: { answer_source: 'user', reference_answer: corrections.at(-1).answer,
        reference_steps: [], reference_citations: [], reference_warnings: ['已采用你的纠正'] } });
    }
    return route.fulfill({ json: [] });
  });
  try {
    await page.goto(`${base}/quiz?quiz=quiz`);
    await page.getByText('AI 推导，仅供参考', { exact: true }).waitFor();
    assert.equal(await page.getByText('答案对照', { exact: true }).count(), 3);
    await page.getByRole('button', { name: /^\[1\]/ }).click();
    await page.getByText('第一题的官方原文片段', { exact: true }).waitFor();
    assert.match(await page.getByRole('link', { name: /打开 \[1\] 原文/ }).getAttribute('href'), /\/doc\/raw#page=2$/);
    await page.getByText('推导与自我验算', { exact: true }).click();
    await page.getByText(/自我验算，在/).waitFor();
    const official = page.locator('details').filter({ has: page.getByText('官方答案', { exact: true }) });
    await official.getByRole('button', { name: '纠正答案', exact: true }).click();
    await official.getByLabel('正确答案', { exact: true }).fill('用户确认的正确答案');
    await official.getByLabel('纠正原因（可选）').fill('重新核算后确认');
    await official.getByRole('button', { name: '保存纠正' }).click();
    await official.getByRole('alert').waitFor();
    assert.equal(await official.getByLabel('正确答案', { exact: true }).inputValue(), '用户确认的正确答案');
    rejectCorrection = false;
    await official.getByRole('button', { name: '保存纠正' }).click();
    await page.getByText('纠正已保存，后续同题干判分会采用此答案。本次得分保留提交时的记录。').waitFor();
    assert.equal(corrections.at(-1).reason, '重新核算后确认');
    await page.waitForTimeout(600);
    await page.screenshot({ path: path.join(os.tmpdir(), 't36-answers-desktop.png'), fullPage: true });
    for (const route of ['/quiz?quiz=quiz', '/courses/course/lessons/lesson']) {
      await page.setViewportSize({ width: 390, height: 844 });
      await page.goto(`${base}${route}`);
      await page.getByText('AI 推导，仅供参考', { exact: true }).waitFor();
      assert.equal(await page.getByText('答案对照', { exact: true }).count(), 3);
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
      await page.waitForTimeout(600);
      await page.screenshot({ path: path.join(os.tmpdir(), route.startsWith('/quiz') ? 't36-answers-mobile.png' : 't36-lesson-mobile.png'), fullPage: true });
    }
    await page.goto(`${base}/quiz?quiz=pending`);
    await page.getByText('待人工判分', { exact: true }).first().waitFor();
    assert.equal(await page.getByText('0', { exact: true }).count(), 0);
    assert.deepEqual(errors, []);
    console.log('T36 browser checks passed for citations, AI verification, corrections, manual review, and both result pages at 390px.');
  } finally {
    await browser.close();
    await new Promise(resolve => server.httpServer.close(resolve));
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
