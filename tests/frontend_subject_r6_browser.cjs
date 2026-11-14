// Domain: 资. Production-browser acceptance for the R6 subject page extraction.
// node tests/frontend_subject_r6_browser.cjs <path to playwright>
// Uses a temporary preview port and mocked business APIs; never contacts port 8000.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
const { pathToFileURL } = require('node:url');
const root = path.resolve(__dirname, '../frontend');
const req = createRequire(path.join(root, 'package.json'));
const artifacts = path.join(__dirname, 'artifacts/r6');

(async () => {
  fs.mkdirSync(artifacts, { recursive: true });
  const { preview } = await import(pathToFileURL(req.resolve('vite')).href);
  const server = await preview({ root, configFile: false,
    preview: { host: '127.0.0.1', port: 0, strictPort: true } });
  const base = `http://127.0.0.1:${server.httpServer.address().port}`;
  let browser;
  try {
    const { chromium } = require(process.argv[2] || 'playwright');
    browser = await chromium.launch({ headless: true,
      ...(process.platform === 'win32' ? { channel: 'msedge' } : {}) });
    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 },
      serviceWorkers: 'block' });
    const page = await context.newPage();
    page.setDefaultTimeout(12000);
    const errors = [];
    const requests = [];
    const subjects = ['a', 'b'].map(id => ({ id, name: `R6 学科 ${id}`,
      description: '拆分验收', document_count: 1, color: '#6366f1', icon: '📚',
      created_at: '2026-11-14T00:00:00Z' }));
    const document = { id: 'doc-a', title: 'R6 讲义', subject_id: 'a',
      source_type: 'text', status: 'ready', chunk_count: 3, char_count: 120,
      tags: [], created_at: '2026-11-14T00:00:00Z', warnings: [] };
    const course = { id: 'course-a', title: 'R6 课程', subject_id: 'a',
      subject_name: 'R6 学科 a', description: '原课程卡片', goal: '学习拆分',
      source_document_ids: ['doc-a'], total_lessons: 4, completed_lessons: 1,
      status: 'active', created_at: '2026-11-14T00:00:00Z', stable_version: 1 };
    let failKnowledge = false;
    let emptyKnowledge = false;
    let uploaded = false;
    page.on('pageerror', error => errors.push(error.message));
    await context.route('**/*', async route => {
      const url = new URL(route.request().url());
      assert.equal(url.origin, base, 'Acceptance must not make external requests');
      if (!url.pathname.startsWith('/api/')) return route.continue();
      requests.push(url);
      const endpoint = url.pathname;
      const reply = json => route.fulfill({ json });
      if (endpoint === '/api/subjects') return reply(subjects);
      if (endpoint === '/api/health') return reply({ status: 'ok', llm_mode: 'fake' });
      if (endpoint === '/api/documents/upload') {
        const body = route.request().postDataBuffer().toString('utf8');
        assert.match(body, /name="subject_id"\r\n\r\na/);
        assert.match(body, /name="auto_classify"\r\n\r\nfalse/);
        uploaded = true;
        return reply(document);
      }
      if (endpoint === '/api/documents') return reply(url.searchParams.get('subject_id') === 'b' ? [] : [document]);
      if (endpoint === '/api/courses') return reply([course]);
      if (endpoint === '/api/review/subjects') return reply([{ id: 'a', due_today: 2 }]);
      if (endpoint === '/api/knowledge-points') {
        if (failKnowledge) return route.fulfill({ status: 503, json: { detail: 'R6 retry' } });
        return reply(emptyKnowledge ? [] : [{ id: 'kp-a', name: 'R6 知识点', summary: '只显示本学科',
          understanding_status: '能独立做', mastery: 60, subject_id: url.searchParams.get('subject_id') }]);
      }
      if (endpoint === '/api/learning/events') return reply({ items: [], total: 0 });
      if (endpoint.startsWith('/api/learning/insights/')) return reply({ summary: '', suggestion: '',
        days_active: 0, events: 0, learned_blocks: 0, answered: 0, correct: 0 });
      if (endpoint === '/api/subjects/a/archives') return reply([{ id: 'archive-a', status: 'ready',
        doc_count: 1, created_at: '2026-11-14T00:00:00Z' }]);
      return reply([]);
    });

    await page.goto(`${base}/subjects/a?keep=yes`);
    await page.getByRole('heading', { name: 'R6 学科 a', exact: true }).waitFor().catch(async error => {
      console.error({ errors, requests: requests.map(url => url.href), body: await page.locator('body').innerText() });
      await page.screenshot({ path: path.join(artifacts, 'failure.png'), fullPage: true });
      throw error;
    });
    await page.locator('#subject-documents').getByText('R6 讲义', { exact: true }).waitFor();
    const stats = page.locator('dl').first();
    await page.waitForFunction(() => !document.querySelector('dl').textContent.includes('加载中'));
    assert.match(await stats.textContent(), /资料数1.*知识点数1.*课程数1.*到期复习数2/s);
    await page.screenshot({ path: path.join(artifacts, 'documents-desktop.png'), fullPage: true });

    const chooserPromise = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '上传资料', exact: true }).click();
    const chooser = await chooserPromise;
    await chooser.setFiles({ name: 'r6.txt', mimeType: 'text/plain', buffer: Buffer.from('R6 upload') });
    await page.getByText('资料已导入当前学科', { exact: true }).waitFor();
    assert.equal(uploaded, true);

    await page.getByRole('button', { name: 'R6 学科 a的更多操作', exact: true }).click();
    for (const name of ['生成知识点', '生成课程', '生成自测', '导入文本', '学习方式']) {
      await page.getByRole('menuitem', { name, exact: true }).waitFor();
    }
    await page.keyboard.press('Escape');
    await page.getByRole('button', { name: '资料「R6 讲义」的更多操作', exact: true }).click();
    await page.getByRole('menu').waitFor();
    await page.keyboard.press('Escape');

    const tabs = page.getByRole('navigation', { name: '学科内容分区' });
    await tabs.getByRole('button', { name: '知识点', exact: true }).click();
    await page.locator('#subject-knowledge').getByRole('button', { name: 'R6 知识点', exact: true }).waitFor();
    assert.equal(new URL(page.url()).searchParams.get('tab'), 'knowledge');
    assert.equal(new URL(page.url()).searchParams.get('keep'), 'yes');
    assert.ok(requests.some(url => url.pathname === '/api/knowledge-points' && url.searchParams.get('subject_id') === 'a'));
    await page.screenshot({ path: path.join(artifacts, 'knowledge-desktop.png'), fullPage: true });
    await tabs.getByRole('button', { name: '课程', exact: true }).click();
    const card = page.getByRole('link', { name: '打开课程：R6 课程', exact: true });
    await card.waitFor();
    assert.equal(await card.getAttribute('href'), '/courses/course-a');
    assert.match(await card.textContent(), /25%/);
    await page.screenshot({ path: path.join(artifacts, 'courses-desktop.png'), fullPage: true });
    await tabs.getByRole('button', { name: '资料', exact: true }).click();
    await page.locator('#subject-documents').waitFor();
    await page.goBack();
    await page.locator('#subject-courses').waitFor();

    await tabs.getByRole('button', { name: '更多分区', exact: true }).click();
    await page.getByRole('menuitem', { name: '记录', exact: true }).click();
    await page.locator('#subject-records').waitFor();
    const filterResponse = page.waitForResponse(response => {
      const url = new URL(response.url());
      return url.pathname === '/api/learning/events' && url.searchParams.get('q') === 'R6';
    });
    await page.getByLabel('记录关键词', { exact: true }).fill('R6');
    await filterResponse;
    await page.getByLabel('记录时间范围', { exact: true }).selectOption('7');
    await tabs.getByRole('button', { name: '更多：记录', exact: true }).click();
    await page.getByRole('menuitem', { name: '归档', exact: true }).click();
    await page.locator('#subject-archives').getByRole('link', { name: '下载', exact: true }).waitFor();
    await page.getByRole('button', { name: 'R6 学科 a的更多操作', exact: true }).click();
    await page.getByRole('menuitem', { name: '学习方式', exact: true }).click();
    await page.locator('#subject-learning').getByRole('heading', { name: '从一块讲义开始', exact: true }).waitFor();

    // Each extracted resource still presents errors, retries, and empty results.
    failKnowledge = true;
    await page.goto(`${base}/subjects/a?tab=knowledge`);
    await page.locator('#subject-knowledge').getByRole('alert').waitFor();
    failKnowledge = false;
    await page.locator('#subject-knowledge').getByRole('button', { name: '重试', exact: true }).click();
    await page.getByRole('button', { name: 'R6 知识点', exact: true }).waitFor();
    emptyKnowledge = true;
    await page.reload();
    await page.getByRole('heading', { name: '还没有知识点', exact: true }).waitFor();
    emptyKnowledge = false;

    await page.setViewportSize({ width: 390, height: 844 });
    for (const tab of ['documents', 'knowledge', 'courses']) {
      await page.goto(`${base}/subjects/a?tab=${tab}`);
      await page.locator(`#subject-${tab}`).waitFor();
      await page.waitForFunction(() => !document.querySelector('dl').textContent.includes('加载中'));
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
      await page.getByRole('button', { name: '上传资料', exact: true }).waitFor();
      await page.screenshot({ path: path.join(artifacts, `${tab}-mobile.png`), fullPage: true });
    }
    await page.goto(`${base}/subjects/b?tab=courses`);
    await page.getByRole('heading', { name: 'R6 学科 b', exact: true }).waitFor();
    await page.getByRole('heading', { name: '还没有课程', exact: true }).waitFor();
    assert.equal(await page.getByRole('link', { name: '打开课程：R6 课程', exact: true }).count(), 0);
    assert.deepEqual(errors, []);
    console.log('PASS: entry/stats, 3 tabs + URL/back, upload, page/document menus, subject_id knowledge filter, course card, learning/records/archives, record filters, error retry/empty states, 390px; 6 screenshots; zero page errors');
  } finally {
    if (browser) await browser.close();
    await new Promise(resolve => server.httpServer.close(resolve));
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
