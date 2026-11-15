const assert = require('node:assert/strict');
const { chromium } = require(process.argv[2] || 'playwright');

(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  const page = await browser.newPage({ viewport: { width: 1365, height: 1000 } });
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  let quota = 10;
  let reviewed = 0;
  let deferred = false;
  let lastQuality;
  let failAttempt = false;
  let batch = null;
  const makeItem = (key, subject, name, mastered = false) => ({ id: key, question_id: key, document_id: null,
    subject_id: subject, subject_name: name, stem: subject === 'math' ? '计算极限，并说明使用的方法。' : '说明 TCP 的可靠传输机制。',
    type: 'short_answer', options: [], correct_answer: '答案', explanation: '先检查条件，再选择计算方法。',
    wrong_count: 1, interval_days: mastered ? 14 : 0,
    ease: 2.5, due_at: '2026-11-08T02:00:00Z', status: mastered ? 'mastered' : 'learning',
    consecutive_correct: mastered ? 4 : 0, reviews_today: 0 });
  const all = [makeItem('m1', 'math', '高数'), makeItem('n1', 'net', '网络'), makeItem('m2', 'math', '高数', true)];
  const tabs = () => [{ id: 'math', name: '高数', due_today: deferred ? 0 : 1 }, { id: 'net', name: '网络', due_today: deferred ? 0 : 1 }];
  await page.route('**/api/**', async route => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    const fulfill = json => route.fulfill({ json });
    if (path === '/api/review/stats') return fulfill({ due_today: batch ? batch.length : deferred ? 0 : 2 - reviewed, quota, reviewed_today: reviewed, total: 3, mastered: 1, by_subject: tabs() });
    if (path === '/api/review/subjects') return fulfill(tabs());
    if (path === '/api/review/settings') { quota = route.request().postDataJSON().review_daily_quota; return fulfill({ review_daily_quota: quota }); }
    if (path === '/api/review/items') {
      if (batch) return fulfill(batch);
      let items = url.searchParams.get('due') === 'false' ? all : deferred ? [] : all.slice(reviewed, 2);
      const subject = url.searchParams.get('subject_id');
      if (subject) items = items.filter(item => item.subject_id === subject);
      return fulfill(items);
    }
    if (path.endsWith('/check')) return fulfill({ correct: false });
    if (path.endsWith('/attempt')) {
      if (failAttempt) return route.fulfill({ status: 503, json: { detail: '复习保存失败，请重试' } });
      lastQuality = route.request().postDataJSON().quality;
      reviewed += 1;
      if (batch) batch.shift();
      return fulfill({ correct: false, status: 'learning', next_due_at: '2026-11-08T02:10:00Z', interval_days: 10 / 1440, ease: 2.3 });
    }
    if (path.endsWith('/history')) return fulfill([{ id: 'h1', answer: '旧答案', correct: true, quality: 5, interval_days: 14, status: 'mastered', due_at: '2026-11-22T02:00:00Z', created_at: '2026-11-08T02:00:00Z' }]);
    if (path === '/api/review/defer') { deferred = true; return fulfill({ ok: true }); }
    if (path === '/api/subjects') return fulfill([]);
    if (path === '/api/stats') return fulfill({ subjects: 2, documents: 0, chunks: 0, quizzes: 0, review_due: 2, cards: 0 });
    return fulfill({});
  });
  try {
    await page.goto(process.argv[3] || 'http://127.0.0.1:4174/review');
    await page.getByRole('heading', { name: '今日 2 题 · 预计 6 分钟' }).waitFor();
    await page.getByLabel('每日配额', { exact: true }).selectOption('5');
    await Promise.all([
      page.waitForResponse(response => response.url().includes('/api/review/items?') && response.url().includes('subject_id=math')),
      page.getByRole('button', { name: '高数（1）', exact: true }).click(),
    ]);
    await page.getByRole('heading', { name: '计算极限，并说明使用的方法。' }).waitFor();
    assert.equal(await page.getByRole('heading', { name: '说明 TCP 的可靠传输机制。' }).count(), 0);
    await page.getByRole('timer', { name: '已用时' }).waitFor();
    assert.equal(await page.getByRole('button', { name: '测验进行中，已锁定问答', exact: true }).isDisabled(), true);
    await page.getByLabel('你的答案').fill('错误答案');
    await page.getByRole('button', { name: '提交答案', exact: true }).click();
    await page.getByText('回答错误', { exact: true }).waitFor();
    assert.equal(await page.getByRole('timer', { name: '已用时' }).count(), 0);
    assert.equal(await page.getByRole('button', { name: '打开问 AI 面板', exact: true }).isEnabled(), true);
    assert.equal(await page.getByRole('heading', { name: '正确答案', exact: true }).count(), 1);
    // 内部笔记（kp_analysis）不再下发，复习页只保留答案与解析。
    assert.equal(await page.getByText('知识点与易错点', { exact: true }).count(), 0);
    assert.equal(await page.getByRole('heading', { name: '答案解析', exact: true }).count(), 1);
    await page.screenshot({ path: 'tests/artifacts/review-v2-desktop.png', fullPage: true });
    failAttempt = true;
    await page.getByRole('button', { name: '不会', exact: true }).click();
    await page.getByText('复习保存失败，请重试', { exact: true }).waitFor();
    assert.equal(reviewed, 0);
    failAttempt = false;
    await page.getByRole('button', { name: '不会', exact: true }).click();
    await page.getByText('当前没有待复习的错题', { exact: true }).waitFor();
    assert.equal(lastQuality, 1);
    await page.getByRole('button', { name: '全部错题与历史', exact: true }).click();
    await page.getByRole('button', { name: '查看历史', exact: true }).last().click();
    await page.getByText(/旧答案/).waitFor();
    assert.ok(await page.getByText('已掌握', { exact: true }).count() >= 1);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.screenshot({ path: 'tests/artifacts/review-v2-mobile.png', fullPage: true });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth), false);
    await page.getByRole('button', { name: '全部（2）', exact: true }).click();
    await page.getByRole('button', { name: '先做 5 题', exact: true }).click();
    await page.getByText('本轮再做 1 题', { exact: true }).waitFor();
    await page.getByRole('button', { name: '剩余顺延明天', exact: true }).click();
    await page.getByText('本次复习已结束', { exact: true }).waitFor();
    batch = Array.from({ length: 6 }, (_, index) => makeItem(`batch-${index}`, 'math', '高数'));
    reviewed = 0;
    quota = 10;
    await page.goto('http://127.0.0.1:4174/review');
    await page.getByRole('button', { name: '先做 5 题', exact: true }).click();
    for (let index = 0; index < 5; index++) {
      await page.getByLabel('你的答案').fill('答案');
      await page.getByRole('button', { name: '提交答案', exact: true }).click();
      await page.getByRole('button', { name: '保存并继续', exact: true }).click();
      await page.getByText(new RegExp(`本次完成 ${index + 1} 题`)).waitFor();
    }
    await page.getByText('本次复习已结束', { exact: true }).waitFor();
    assert.equal(batch.length, 1);
    await page.getByRole('button', { name: '继续复习', exact: true }).click();
    await page.getByLabel('你的答案').waitFor();
    assert.equal(errors.length, 0, errors.join('\n'));
    console.log('Review v2 browser acceptance passed at desktop and 390px, including errors, feedback, quota, subjects, history and defer.');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
