const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const os = require('node:os');
const { chromium } = require(process.argv[2] || 'playwright');
const base = process.argv[3] || 'http://127.0.0.1:8015';
const output = process.argv[4] || 'docs/audit';

(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  const errors = [];
  try {
    await fs.mkdir(output, { recursive: true });
    for (const theme of ['paper', 'sunny', 'night', 'mist', 'cartoon']) {
      const context = await browser.newContext({ viewport: { width: 1440, height: 1080 } });
      await context.addInitScript(value => localStorage.setItem('ui_theme', value), theme);
      const page = await context.newPage();
      page.on('pageerror', error => errors.push(error.message));
      const response = await page.request.get(`${base}/api/learning/suggest`);
      assert.equal(response.status(), 200);
      const { suggestion } = await response.json();
      assert.ok(suggestion);
      assert.ok(['continue', 'weak_point'].includes(suggestion.kind));
      for (const route of ['library', 'practice?tab=today']) {
        await page.goto(`${base}/${route}`);
        const card = page.getByRole('region', { name: '今天先学这个', exact: true });
        await card.getByText(suggestion.reason, { exact: true }).waitFor();
        await card.getByText(`${suggestion.subject_name} · ${suggestion.lesson_title}`, { exact: true }).waitFor();
        const link = card.getByRole('link', { name: '继续学习', exact: true });
        assert.equal(await link.getAttribute('href'), `/learning/${suggestion.subject_id}`);
        for (const width of [1440, 390]) {
          await page.setViewportSize({ width, height: 1080 });
          await page.waitForTimeout(400);
          assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true,
            `${theme} ${route} ${width} overflows`);
          const bounds = await link.boundingBox();
          assert.ok(bounds.width >= 44 && bounds.height >= 44);
          assert.ok(bounds.x >= 0 && bounds.x + bounds.width <= width);
          if (width === 1440 && theme === 'paper') {
            const name = route === 'library' ? 'home' : 'practice';
            await page.screenshot({ path: path.join(output, `suggest-${name}.png`) });
          }
          if (width === 390 && theme === 'paper') {
            const name = route === 'library' ? 'home' : 'practice';
            await page.screenshot({ path: path.join(os.tmpdir(), `suggest-${name}-mobile.png`) });
          }
        }
        // Check the recommendation carries its target to the ordinary learning entry point.
        const startRequest = page.waitForRequest(request => request.url().includes('/api/learning/start?'));
        await link.click();
        const start = new URL((await startRequest).url());
        assert.equal(start.searchParams.get('subject_id'), suggestion.subject_id);
        assert.equal(start.searchParams.get('course_id'), suggestion.course_id);
        assert.equal(start.searchParams.get('lesson_id'), suggestion.lesson_id);
      }
      console.log(`PASS real data, navigation, 1440/390: ${theme}`);
      await context.close();
    }

    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    page.on('pageerror', error => errors.push(error.message));
    let mode = 'empty';
    await page.route('**/api/learning/suggest', route => {
      if (mode === 'error') return route.fulfill({ status: 503, json: { detail: '建议服务暂不可用' } });
      if (mode === 'long') return route.fulfill({ json: { suggestion: {
        subject_id: 'subject', subject_name: '学科'.repeat(100), course_id: 'course', lesson_id: 'lesson',
        lesson_title: 'LongLessonTitle'.repeat(100), block_id: null, reason: '薄弱知识点'.repeat(100), kind: 'weak_point',
      } } });
      return route.fulfill({ json: { suggestion: null } });
    });
    for (const route of ['library', 'practice?tab=today']) {
      mode = 'empty';
      await page.goto(`${base}/${route}`);
      const card = page.getByRole('region', { name: '今天先学这个', exact: true });
      const choose = card.getByRole('link', { name: '先选一个学科', exact: true });
      await choose.waitFor();
      assert.equal(await choose.getAttribute('href'), '/subjects');
      await choose.click();
      await page.waitForURL('**/subjects');
      mode = 'error';
      await page.goto(`${base}/${route}`);
      await card.getByRole('alert').waitFor();
      mode = 'empty';
      await card.getByRole('button', { name: '重试', exact: true }).click();
      await choose.waitFor();
      mode = 'long';
      await page.reload();
      await card.getByRole('link', { name: '继续学习', exact: true }).waitFor();
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    }
    assert.deepEqual(errors, []);
    console.log('PASS empty, retry, long text, no browser errors');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
