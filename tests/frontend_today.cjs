// Browser acceptance check against the production preview. Pass a Playwright module path and URL.
const assert = require('node:assert/strict');
const os = require('node:os');
const path = require('node:path');
const { chromium } = require(process.argv[2] || 'playwright');

(async () => {
  const browser = await chromium.launch({ ...(process.platform === 'win32' ? { channel: 'msedge' } : {}), headless: true });
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    let active = false;
    let completed = false;
    let failLoad = true;
    let failAttempt = false;
    let failKnowledge = true;
    let failComplete = true;
    let missingWord = false;
    let attempts = 0;
    let reviews = [];
    let words = [];
    let points = [];
    const task = (id, title, entry_url) => ({ id, title, entry_url });
    function summary() {
      const category = (items, minutes, entry_url) => ({ count: items.length, estimated_minutes: items.length * minutes, items, entry_url });
      return { date: '2026-11-08', generated_at: '2026-11-08T01:00:00Z',
        total: reviews.length + words.length + points.length,
        estimated_minutes: reviews.length * 3 + words.length + points.length * 5,
        reviews: category(reviews, 3, '/review'), words: category(words, 1, '/english?tab=words'),
        knowledge_points: category(points, 5, '/knowledge'), completed };
    }
    await page.route('**/api/**', async route => {
      const url = new URL(route.request().url());
      const pathname = url.pathname;
      const fail = detail => route.fulfill({ status: 503, json: { detail } });
      if (pathname === '/api/today') {
        if (failLoad) return fail('任务服务暂不可用');
        return route.fulfill({ json: summary() });
      }
      if (pathname === '/api/health') return route.fulfill({ json: { status: 'ok', version: 'test' } });
      if (pathname === '/api/stats') return route.fulfill({ json: { documents: 0, knowledge_points: points.length, review_due: reviews.length } });
      if (pathname === '/api/wordbook/stats') return route.fulfill({ json: { total: words.length, due_today: words.length } });
      if (pathname === '/api/review/stats') return route.fulfill({ json: { total: reviews.length, due_today: reviews.length, mastered: 0 } });
      if (pathname === '/api/review/subjects') return route.fulfill({ json: [] });
      if (pathname === '/api/review/items/r1/check') return route.fulfill({ json: { correct: true } });
      if (pathname === '/api/review/items') {
        assert.equal(url.searchParams.get('item_id'), 'r1');
        return route.fulfill({ json: active && reviews.length ? [{ id: 'r1', question_id: 'q1', stem: '今日错题', type: 'short_answer', options: [], correct_answer: '答案', knowledge_points: [] }] : [] });
      }
      if (pathname === '/api/review/items/r1/attempt') {
        attempts++;
        if (failAttempt) return fail('错题保存失败');
        reviews = [];
        return route.fulfill({ json: { correct: true, status: 'learning', interval_days: 1 } });
      }
      if (pathname === '/api/wordbook') {
        assert.equal(url.searchParams.get('word'), 'ability');
        if (missingWord) words = [];
        return route.fulfill({ json: words.length ? [{ word: 'ability', phonetic: '', translation: ['能力'], status: 'learning' }] : [] });
      }
      if (pathname === '/api/wordbook/ability/review') {
        if (failAttempt) return fail('单词保存失败');
        words = [];
        return route.fulfill({ json: { status: 'learning', next_due_at: '2026-11-09T00:00:00Z' } });
      }
      if (pathname === '/api/knowledge-points/k1') {
        if (failKnowledge) return fail('知识点读取失败');
        return route.fulfill({ json: { id: 'k1', name: '积分定理', summary: '复习积分的条件和计算方法。', detail: '先检查积分条件，再选择计算方法。', importance: 3, mastery: 35, subject_id: null, documents: [], questions: [] } });
      }
      if (pathname === '/api/today/knowledge/k1/complete') {
        if (failComplete) return fail('知识点完成记录保存失败');
        points = []; completed = true;
        return route.fulfill({ json: { ok: true } });
      }
      return route.fulfill({ json: [] });
    });
    const base = process.argv[3] || 'http://127.0.0.1:5189';
    await page.goto(`${base}/library`);
    const card = page.getByRole('region', { name: '今日任务', exact: true });
    await card.getByText(/今日任务加载失败/).waitFor();
    failLoad = false;
    await card.getByRole('button', { name: '重试' }).click();
    await card.getByText('今天没有到期任务').waitFor();
    assert.equal(await card.getByRole('link', { name: '开始闯关', exact: true }).count(), 0);
    active = true;
    reviews = [task('r1', '今日错题', '/review?item=r1')];
    words = [task('ability', 'ability', '/english?tab=words&word=ability')];
    points = [task('k1', '积分定理', '/knowledge?kp=k1')];
    await page.reload();
    await card.getByText(/还剩 3 项小任务/).waitFor();
    for (const width of [1440, 768, 390]) {
      await page.setViewportSize({ width, height: 900 });
      await page.waitForTimeout(700);
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
      await page.screenshot({ path: path.join(os.tmpdir(), `study-today-${width}.png`), fullPage: true });
    }
    await card.getByRole('link', { name: '开始闯关', exact: true }).click();
    await page.getByLabel('你的答案').fill('答案');
    await page.getByRole('button', { name: '提交答案', exact: true }).click();
    failAttempt = true;
    await page.getByRole('button', { name: '会了', exact: true }).click();
    await page.getByText('错题保存失败', { exact: true }).waitFor();
    assert.equal(await page.getByText(/已完成 0 \/ 3 项/).count(), 1);
    failAttempt = false;
    await page.getByRole('button', { name: '会了', exact: true }).click();
    await page.getByRole('heading', { name: 'ability', exact: true }).waitFor();
    assert.equal(attempts, 2);
    // Reload reconstructs the remaining queue from the server, with no lost completion.
    await page.reload();
    await page.getByRole('heading', { name: 'ability', exact: true }).waitFor();
    await page.getByRole('button', { name: '翻面看释义', exact: true }).click();
    await page.getByText('能力', { exact: true }).waitFor();
    failAttempt = true;
    await page.getByRole('button', { name: '认识', exact: true }).click();
    await page.getByText(/单词保存失败，本题尚未完成/).waitFor();
    failAttempt = false;
    await page.getByRole('button', { name: '认识', exact: true }).click();
    await page.getByRole('dialog').getByText('知识点详情加载失败', { exact: true }).waitFor();
    assert.equal(await page.getByRole('button', { name: '学会啦，下一张' }).count(), 0);
    failKnowledge = false;
    await page.getByRole('dialog').getByRole('button', { name: '重试', exact: true }).click();
    await page.getByRole('button', { name: '学会啦，下一张' }).click();
    await page.getByRole('dialog').getByText('知识点完成记录保存失败', { exact: true }).waitFor();
    failComplete = false;
    await page.getByRole('button', { name: '学会啦，下一张' }).click();
    await page.getByText('今日任务已全部完成', { exact: true }).waitFor();
    await page.getByRole('link', { name: '返回资料库', exact: true }).last().click();
    await card.getByText('剩余任务', { exact: true }).waitFor();
    assert.ok(await card.getByText('0', { exact: true }).count() >= 1);
    assert.equal(await card.getByRole('link', { name: '开始闯关', exact: true }).count(), 0);
    // A word removed in another tab after the snapshot must not block the queue.
    completed = false;
    words = [task('ability', 'ability', '/english?tab=words&word=ability')];
    await page.reload();
    await card.getByRole('link', { name: '开始闯关', exact: true }).waitFor();
    missingWord = true;
    await card.getByRole('link', { name: '开始闯关', exact: true }).click();
    await page.getByText('此单词已完成或已移出生词本', { exact: true }).waitFor();
    await page.getByRole('button', { name: '任务已更新，继续', exact: true }).click();
    await page.getByText('今日任务已全部完成', { exact: true }).waitFor();
    assert.deepEqual(errors, []);
    console.log('Today browser checks passed: empty, counts, retry, sequential actions, failed saves, resume, completion, desktop/tablet/mobile.');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
