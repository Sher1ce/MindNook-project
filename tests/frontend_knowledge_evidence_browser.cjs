const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require(process.argv[2] || 'playwright');

(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  const page = await browser.newPage({ viewport: { width: 1365, height: 1000 } });
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const statuses = ['未接触', '初步理解', '掌握中', '基本掌握', '熟练掌握'];
  const points = statuses.map((status, index) => ({
    id: `point-${index}`, name: ['应力集中', '弹性变形', '胡克定律', '剪切应力', '弯矩计算'][index],
    summary: '根据作答证据跟踪理解进度，复习时先检查适用条件。', detail: '先确定受力条件，再选择公式。',
    importance: 3, mastery: 50 + index * 10, understanding_status: status, subject_id: null,
    subject_name: null, wrong_count: 0, review_count: 0, review_correct: 0, document_ids: [],
    chapter_ids: [], created_at: '2026-11-01T00:00:00Z', last_activity_at: '2026-11-09T00:00:00Z',
  }));
  await page.route('**/api/**', async route => {
    const url = new URL(route.request().url());
    if (!url.pathname.startsWith('/api/')) return route.continue();
    const fulfill = json => route.fulfill({ json });
    if (url.pathname === '/api/knowledge-points') {
      const status = url.searchParams.get('understanding_status');
      return fulfill(status ? points.filter(point => point.understanding_status === status) : points);
    }
    const point = points.find(point => url.pathname === `/api/knowledge-points/${point.id}`);
    if (point) return fulfill({ ...point, documents: [], questions: [] });
    if (url.pathname === '/api/subjects' || url.pathname === '/api/chapters') return fulfill([]);
    return fulfill({});
  });
  try {
    await page.goto(process.argv[3] || 'http://127.0.0.1:4188/knowledge');
    await page.locator('.knowledge-card').nth(4).waitFor();
    assert.equal(await page.locator('.knowledge-card').count(), 5);
    for (let index = 0; index < statuses.length; index++) {
      assert.match(await page.locator('.knowledge-card').nth(index).innerText(), new RegExp(statuses[index]));
    }
    await page.waitForFunction(() => [...document.querySelectorAll('.knowledge-card')]
      .every(card => getComputedStyle(card).opacity === '1'));
    await page.screenshot({ path: path.join(__dirname, 'artifacts/knowledge-evidence-desktop.png'), fullPage: true });
    await page.getByLabel('理解状态筛选', { exact: true }).selectOption('熟练掌握');
    await page.waitForFunction(() => document.querySelectorAll('.knowledge-card').length === 1);
    assert.match(await page.locator('.knowledge-card').innerText(), /熟练掌握/);
    await page.locator('.knowledge-card').click();
    const dialog = page.getByRole('dialog');
    await dialog.getByText('熟练掌握', { exact: true }).waitFor();
    assert.match(await dialog.innerText(), /至少 2 次/);
    assert.match(await dialog.innerText(), /历史掌握度 90.0%/);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.screenshot({ path: path.join(__dirname, 'artifacts/knowledge-evidence-mobile.png'), fullPage: true });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    assert.deepEqual(errors, []);
    console.log('Knowledge status cards, API filtering, detail and 390px viewport passed.');
  } catch (error) {
    console.error('Browser errors:', errors, 'Page:', await page.locator('body').innerText());
    await page.screenshot({ path: path.join(__dirname, 'artifacts/knowledge-evidence-failure.png'), fullPage: true });
    throw error;
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
