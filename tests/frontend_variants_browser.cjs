// Optional browser acceptance against a production build, with all API calls mocked.
const assert = require('node:assert/strict');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { createRequire } = require('node:module');
const root = path.resolve(__dirname, '../frontend');
const req = createRequire(path.join(root, 'package.json'));

(async () => {
  const { preview } = await import(pathToFileURL(req.resolve('vite')).href);
  const server = await preview({ root, configFile: false,
    build: { outDir: path.resolve(__dirname, 'artifacts/variant-build') },
    preview: { host: '127.0.0.1', port: 0, strictPort: true } });
  const base = `http://127.0.0.1:${server.httpServer.address().port}`;
  const { chromium } = require(process.argv[2] || 'playwright');
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  const page = await browser.newPage({ viewport: { width: 1365, height: 1000 } });
  page.setDefaultTimeout(15000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const options = [{ key: 'A', text: '先检查适用条件，再代入数值' }, { key: 'B', text: '直接使用上一次的结果' }];
  const question = { id: 'q', ordinal: 1, type: 'single_choice', stem: '条件发生变化时，应该如何应用胡克定律？',
    options, source_quote: '弹性范围内，应力与应变成正比。', source_document_id: 'doc' };
  const result = (id, correct) => ({ question_id: id, correct, your_answer: correct ? 'A' : 'B', my_answer: correct ? 'A' : 'B',
    score: correct ? 100 : 0, grading_status: 'graded', correct_answer: 'A', reference_answer: 'A', answer_source: 'builtin',
    explanation: '本题需要先检查弹性范围。直接沿用前题结果会忽略新条件，应按当前条件重新计算。', source_quote: question.source_quote });
  const attempt = { id: 'attempt', quiz_id: 'original', score: 0, correct_count: 0, total: 1, answers: { q: 'B' },
    results: [result('q', false)], snapshot_available: true };
  const quiz = { id: 'original', title: '材料力学自测', created_at: '2026-11-09', questions: [question], last_attempt: attempt };
  let savedAttempt = null, failGeneration = true, correct = true, submitted = 0;
  const variant = () => ({ id: 'v', quiz_id: 'vquiz', original_question_id: 'q',
    question: { ...question, id: 'vq', stem: '将载荷增大后，计算应变前应先检查什么？' }, last_attempt: savedAttempt });
  const course = { id: 'course', title: '材料力学课程', stable_version: 1, description: '理解弹性变形与适用条件。',
    goal: '独立解决弹性变形问题', source_document_ids: ['doc'], total_lessons: 1, completed_lessons: 0, status: 'active',
    progress: { course_id: 'course', stable_version: 1, total: 1, completed: 0, percent: 0, status: 'active' },
    lessons: [{ id: 'lesson', course_id: 'course', order_index: 1, title: '胡克定律的适用条件',
      content_md: '# 弹性范围\n\n先检查材料是否处于弹性范围，再使用胡克定律。', objectives: ['检查适用条件'],
      status: 'in_progress', quiz_id: 'original', estimated_minutes: 30 }] };
  await page.route('**/api/**', async route => {
    const endpoint = new URL(route.request().url()).pathname;
    if (endpoint === '/api/quizzes/original') return route.fulfill({ json: quiz });
    if (endpoint === '/api/quizzes') return route.fulfill({ json: [{ id: quiz.id, title: quiz.title, created_at: quiz.created_at, question_count: 1, last_score: 0 }] });
    if (endpoint === '/api/courses/course') return route.fulfill({ json: course });
    if (endpoint === '/api/quizzes/original/questions/q/variant') {
      if (failGeneration) { failGeneration = false; return route.fulfill({ status: 502, json: { detail: '变式题考点不匹配，未保存，请重试' } }); }
      return route.fulfill({ json: variant() });
    }
    if (endpoint === '/api/quizzes/vquiz/submit') {
      submitted++;
      const payload = route.request().postDataJSON();
      assert.equal(payload.source, 'variant');
      assert.equal(payload.answers[0].question_id, 'vq');
      savedAttempt = { id: 'variant-attempt', attempt_id: 'variant-attempt', quiz_id: 'vquiz',
        score: correct ? 100 : 0, correct_count: +correct, total: 1, answers: { vq: payload.answers[0].answer },
        results: [result('vq', correct)], graded_count: 1, pending_count: 0, snapshot_available: true };
      return route.fulfill({ json: savedAttempt });
    }
    return route.fulfill({ json: [] });
  });
  try {
    for (const location of ['/quiz?quiz=original', '/courses/course/lessons/lesson']) {
      const lesson = location.startsWith('/courses');
      correct = !lesson; savedAttempt = null; failGeneration = true;
      await page.goto(`${base}${location}`);
      await page.getByRole('button', { name: '再练一道变式题', exact: true }).waitFor();
      assert.equal(await page.getByText('错因与解析', { exact: true }).count(), 1);
      await page.getByRole('button', { name: '再练一道变式题', exact: true }).click();
      await page.getByRole('alert').filter({ hasText: '考点不匹配' }).waitFor();
      await page.getByRole('button', { name: '再练一道变式题', exact: true }).click();
      const section = page.getByRole('region', { name: '用变式题检验纠错' });
      await section.getByRole('radio').first().waitFor();
      assert.equal(await section.getByRole('button', { name: '提交变式题' }).isEnabled(), false);
      await section.getByRole('radio').nth(correct ? 0 : 1).check();
      await section.getByRole('button', { name: '提交变式题' }).click();
      await section.getByRole('status').filter({ hasText: correct ? '重算状态' : '安排复习' }).waitFor();
      assert.equal(await section.getByRole('radio').first().isDisabled(), true);
      if (!lesson) await page.screenshot({ path: path.resolve(__dirname, 'artifacts/variant-quiz-desktop.png'), fullPage: true });
      await page.setViewportSize({ width: 390, height: 844 });
      await section.scrollIntoViewIfNeeded();
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
      await page.screenshot({ path: path.resolve(__dirname, `artifacts/variant-${lesson ? 'lesson' : 'quiz'}-mobile.png`), fullPage: true });
      // Restoring the original result reuses the stored variation and its feedback.
      const before = submitted;
      await page.reload();
      await page.getByRole('button', { name: '再练一道变式题', exact: true }).click();
      await page.getByRole('region', { name: '用变式题检验纠错' }).getByRole('status').filter({ hasText: correct ? '重算状态' : '安排复习' }).waitFor();
      assert.equal(submitted, before);
      await page.setViewportSize({ width: 1365, height: 1000 });
    }
    assert.equal(submitted, 2);
    assert.deepEqual(errors, []);
    console.log('Quiz and lesson variant entry, validation failure retry, source=variant, immediate feedback, restore and 390px layout passed.');
  } catch (error) {
    console.error('Browser errors:', errors, 'Page:', await page.locator('body').innerText());
    throw error;
  } finally {
    await browser.close();
    await new Promise(resolve => server.httpServer.close(resolve));
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
