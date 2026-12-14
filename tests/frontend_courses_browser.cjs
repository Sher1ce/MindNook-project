// Optional real-browser acceptance: node tests/frontend_courses_browser.cjs <playwright module>
// Serves the production build on an ephemeral port and intercepts every business request.
const assert = require('node:assert/strict');
const path = require('node:path');
const os = require('node:os');
const { pathToFileURL } = require('node:url');
const { createRequire } = require('node:module');
const root = path.resolve(__dirname, '../frontend');
const req = createRequire(path.join(root, 'package.json'));

(async () => {
  const { preview } = await import(pathToFileURL(req.resolve('vite')).href);
  const server = await preview({ root, configFile: false, preview: { host: '127.0.0.1', port: 0, strictPort: true } });
  const base = `http://127.0.0.1:${server.httpServer.address().port}`;
  const { chromium } = require(process.argv[2] || 'playwright');
  const browser = await chromium.launch({ headless: true, ...(process.platform === 'win32' ? { channel: 'msedge' } : {}) });
  const page = await browser.newPage();
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  page.setDefaultTimeout(10000);
  const makeCourse = id => ({ id, title: `Course ${id}`, stable_version: 1, description: 'Course description',
    goal: 'Goal', source_document_ids: ['doc'], total_lessons: 1, completed_lessons: 0, status: 'active',
    progress: { course_id: id, stable_version: 1, total: 1, completed: 0, percent: 0, status: 'active' },
    lessons: [{ id: `l${id}`, course_id: id, order_index: 1, title: `Lesson ${id}`, content_md: '# Lecture\n\nA useful lecture.',
      objectives: ['Understand the lecture'], status: 'in_progress', quiz_id: null, estimated_minutes: 30 }] });
  const a = makeCourse('A'), b = makeCourse('B');
  let holdA = null, heldRoute, release;
  const generated = [];
  let lostGeneration = true;
  await page.route('**/api/**', async route => {
    const endpoint = new URL(route.request().url()).pathname;
    if (endpoint === '/api/courses/A' && holdA) {
      heldRoute = route;
      await new Promise(resolve => { release = resolve; });
      try { return await route.fulfill({ status: holdA === '404' ? 404 : 200, json: holdA === '404' ? { detail: 'old missing' } : a }); } catch { return; }
    }
    if (endpoint === '/api/courses/A') return route.fulfill({ json: a });
    if (endpoint === '/api/courses/B') return route.fulfill({ json: b });
    if (endpoint === '/api/courses/page') {
      const after = new URL(route.request().url()).searchParams.get('after');
      return route.fulfill({ json: { items: [after ? b : a], total: 204, has_more: !after, next_cursor: after ? null : 'A' } });
    }
    if (endpoint.startsWith('/api/courses/generation/')) return route.fulfill({ status: 404, json: { detail: 'pending' } });
    if (endpoint === '/api/courses/generate') {
      generated.push(route.request().postDataJSON());
      if (lostGeneration) return route.abort('failed');
      return route.fulfill({ json: a });
    }
    if (endpoint === '/api/documents') return route.fulfill({ json: [{ id: 'doc', title: 'Lecture source', source_type: 'text',
      subject_id: null, status: 'ready', chunk_count: 3, tags: [] }] });
    return route.fulfill({ json: [] });
  });
  await page.addInitScript(() => {
    const original = window.fetch.bind(window);
    window.__tutorMode = 'stream'; window.__tutorCalls = []; window.__tutorAborts = 0;
    window.fetch = async (url, init) => {
      if (String(url).endsWith('/courses/A/tutor')) {
        const body = JSON.parse(init.body); window.__tutorCalls.push(body);
        init.signal?.addEventListener('abort', () => window.__tutorAborts++);
        if (window.__tutorMode === 'fallback') {
          if (body.stream !== false) return new Response('{}', { headers: { 'Content-Type': 'application/json' } });
          return new Promise((resolve, reject) => init.signal.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError'))));
        }
        return new Response(new ReadableStream({ start(controller) { window.__tutorController = controller; } }), {
          headers: { 'Content-Type': 'text/event-stream' },
        });
      }
      return original(url, init);
    };
    window.__delta = text => window.__tutorController.enqueue(new TextEncoder().encode(`event: delta\ndata: ${JSON.stringify({ text })}\n\n`));
  });
  try {
    // Route A succeeds/fails late; neither response may replace B or its loading/error state.
    for (const mode of ['200', '404']) {
      holdA = mode; heldRoute = null;
      await page.goto(`${base}/courses/A`);
      await page.waitForFunction(() => document.querySelector('[aria-label="正在加载课程"]'));
      while (!heldRoute) await new Promise(resolve => setTimeout(resolve, 20));
      await page.evaluate(() => { history.pushState({}, '', '/courses/B'); dispatchEvent(new PopStateEvent('popstate')); });
      await page.getByRole('heading', { name: 'Course B', exact: true }).waitFor();
      release(); await page.waitForTimeout(100);
      assert.equal(await page.getByRole('heading', { name: 'Course B', exact: true }).count(), 1);
      assert.equal(await page.getByText('old missing').count(), 0);
    }
    holdA = null;
    await page.goto(`${base}/courses`);
    await page.getByRole('button', { name: '加载更多课程' }).click();
    await page.getByText('Course B', { exact: true }).waitFor();
    // Commit-then-disconnect recovery preserves the request through close and reload.
    await page.getByRole('button', { name: '生成课程', exact: true }).click();
    await page.getByRole('checkbox').check();
    await page.getByRole('button', { name: '下一步' }).click();
    await page.getByRole('textbox', { name: '学习目标', exact: false }).fill('Recoverable goal');
    await page.getByRole('button', { name: '下一步' }).click();
    await page.getByLabel('课程节奏').selectOption('custom');
    const targetLessons = page.getByLabel('目标课时数（3–24）');
    await targetLessons.waitFor();
    assert.equal(await targetLessons.getAttribute('min'), '3');
    assert.equal(await targetLessons.getAttribute('max'), '24');
    await targetLessons.fill('2');
    assert.equal(await targetLessons.evaluate(el => !el.checkValidity() && el.validity.rangeUnderflow), true);
    await targetLessons.fill('25');
    assert.equal(await targetLessons.evaluate(el => !el.checkValidity() && el.validity.rangeOverflow), true);
    await targetLessons.fill('3');
    assert.equal(await targetLessons.evaluate(el => el.checkValidity()), true);
    await targetLessons.fill('24');
    assert.equal(await targetLessons.evaluate(el => el.checkValidity()), true);
    await page.getByRole('button', { name: '生成课程', exact: true }).last().click();
    await page.getByText('生成结果尚未确认', { exact: true }).waitFor();
    await page.getByRole('button', { name: '关闭', exact: true }).click();
    await page.reload();
    await page.getByRole('button', { name: '恢复生成', exact: true }).click();
    lostGeneration = false;
    await page.getByRole('button', { name: '恢复 / 重试原请求' }).click();
    await page.waitForURL(`${base}/courses/A`);
    await page.getByRole('heading', { name: 'Course A', exact: true }).waitFor();
    assert.equal(generated.length, 2); assert.deepEqual(generated[0], generated[1]);
    assert.equal(generated[0].course_spec.target_lessons, 24);
    await page.goto(`${base}/courses/A/lessons/lA`);
    const input = page.getByRole('textbox', { name: '向 AI 提问' });
    await input.fill('First line'); await input.press('Enter');
    assert.equal(await input.inputValue(), 'First line\n');
    assert.equal(await page.evaluate(() => window.__tutorCalls.length), 0);
    await input.press('Control+Enter');
    await page.getByRole('button', { name: '停止', exact: true }).waitFor();
    await page.waitForFunction(() => !!window.__tutorController);
    const list = page.locator('#course-tutor-body [class*="max-h-"]');
    await page.evaluate(() => window.__delta('A long explanation.\n\n'.repeat(100)));
    await page.waitForFunction(() => {
      const node = document.querySelector('#course-tutor-body [class*="max-h-"]');
      return node && node.scrollHeight > node.clientHeight && node.scrollHeight - node.scrollTop - node.clientHeight < 5;
    });
    await list.evaluate(node => { node.scrollTop = 0; node.dispatchEvent(new Event('scroll')); });
    await page.evaluate(() => window.__delta('Additional paragraphs.\n\n'.repeat(20)));
    await page.getByRole('button', { name: '回到最新' }).waitFor();
    assert.equal(await list.evaluate(node => node.scrollTop), 0);
    await page.getByRole('button', { name: '回到最新' }).click();
    assert.ok(await list.evaluate(node => node.scrollHeight - node.scrollTop - node.clientHeight < 5));
    await page.getByRole('button', { name: '停止', exact: true }).click();
    await page.evaluate(() => { window.__tutorMode = 'fallback'; });
    await input.fill('Fallback question'); await page.getByRole('button', { name: '提问', exact: true }).click();
    await page.waitForFunction(() => window.__tutorCalls.some(body => body.stream === false));
    await page.getByRole('button', { name: '停止', exact: true }).click();
    assert.ok(await page.evaluate(() => window.__tutorAborts >= 2));
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 900 });
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
      await page.screenshot({ path: path.join(os.tmpdir(), `study-course-audit-${width}.png`), fullPage: true });
    }
    assert.deepEqual(errors, []);
    console.log('Course browser checks passed: stale route/error, pagination, generation recovery, multiline input, incremental scrolling, fallback cancellation, desktop/mobile layout.');
  } finally { await browser.close(); await new Promise(resolve => server.httpServer.close(resolve)); }
})().catch(error => { console.error(error); process.exitCode = 1; });
