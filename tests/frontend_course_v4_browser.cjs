// node tests/frontend_course_v4_browser.cjs <playwright module> [Vite build directory]
const assert = require('node:assert/strict');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { createRequire } = require('node:module');

const root = path.resolve(__dirname, '../frontend');
const req = createRequire(path.join(root, 'package.json'));
const spec = {
  learner_level: '零基础', goal_type: '快速上手实操', teaching_style: '实战带练', pace: 'standard',
  target_lessons: 6, duration_hours: 8, focus_constraints: { tags: [], notes: '', chapter_ids: [] },
};
const source = { id: 'source', title: '示例教材', status: 'ready', chunk_count: 3, source_type: 'text', tags: [] };
const session = { id: 'chat-m2', title: '课程对话', document_ids: [], created_at: '2026-12-13T03:00:00Z' };
const statuses = ['pending', 'researching', 'generating', 'ready', 'failed'];
const LEGACY = { id: 'legacy', title: '旧版目录课', engine_version: 3, status: 'draft', total_lessons: 1,
  source_document_ids: [], grounding_mode: 'outline_only', stable_version: 3,
  lessons: [{ id: 'old-1', course_id: 'legacy', title: '旧版讲次', content_md: '可读取旧版正文', status: 'not_started', order_index: 1 }] };

function fixture() {
  const calls = [];
  const generated = [];
  const confirmations = [];
  const polls = new Map();
  let stable = 8;
  let generation = 1;
  let lessonStates = ['pending', 'pending'];
  let secondAttempt = 0;
  let draftStatus = 'pending';
  let draftVersion = 1;
  let failDraftRefresh = false;
  let extraDraftStatus = 'pending';
  let loseCreateResponse = false;
  let generationInaccessible = false;

  function generationFor(index) {
    const status = lessonStates[index];
    return { lesson_id: `l${index + 1}`, order_index: index + 1, status, attempt: index ? secondAttempt : 0,
      notice: status === 'ready' && index === 0 ? '引用提示' : null, retryable: status === 'failed',
      error: status === 'failed' ? { code: 'provider_error', message: '合成课时生成失败', retryable: true } : null };
  }
  function course(id, withLessons = true, withContent = false) {
    return { id, title: id === 'course-draft' ? '对话合成课程' : '合成课程', engine_version: 4, course_spec: spec,
      stable_version: stable, generation_version: generation, source_document_ids: [], status: 'draft', total_lessons: 2,
      completed_lessons: 0, lessons: withLessons ? lessonStates.map((status, index) => ({
        id: `l${index + 1}`, course_id: id, title: `示例第 ${index + 1} 节`, order_index: index + 1,
        stable_version: stable, status: stable === 9 && index === 0 ? 'in_progress' : 'not_started',
        content_md: withContent && status === 'ready' ? `可读讲义 ${index + 1}` : '', objectives: [], generation: generationFor(index),
      })) : undefined };
  }
  function setStates(first, second) { lessonStates = [first, second]; generation += 1; }
  function getDraft(id) {
    const custom = id === 'draft';
    const status = custom ? draftStatus : extraDraftStatus;
    return { id, version: custom ? draftVersion : 1, status,
      title: custom ? '对话合成课程' : '默认建课测试', goal: '理解基本概念', subject_id: null,
      document_ids: [], course_spec: spec, course_id: status === 'created' ? 'course-draft' : null };
  }

  async function intercept(route, base) {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== base) return route.abort();
    const endpoint = url.pathname;
    if (!endpoint.startsWith('/api/')) return route.continue();
    const method = request.method();
    const body = method === 'POST' && request.postData() ? request.postDataJSON() : null;
    calls.push({ endpoint, method, body });
    const fulfill = (json, status = 200) => route.fulfill({ json, status });
    if (endpoint === '/api/auth/status') return fulfill({ auth_enabled: false, authenticated: true, user: null, quota: null });
    if (endpoint === '/api/documents') return fulfill([source]);
    if (endpoint === '/api/courses/page') return fulfill({ items: [course('c4', false), LEGACY], total: 2, next_cursor: null });
    if (endpoint === '/api/courses/generate') {
      generated.push(body);
      if (loseCreateResponse) return route.abort('failed');
      return fulfill(course('c4'));
    }
    if (endpoint.startsWith('/api/courses/generation/')) return fulfill({ detail: '尚未提交' }, 404);
    if (endpoint === '/api/courses/bootstrap') return fulfill(LEGACY);
    if (endpoint === '/api/courses/legacy') return fulfill(LEGACY);
    if (endpoint === '/api/chat/sessions') return fulfill([session]);
    if (endpoint === `/api/chat/sessions/${session.id}`) return fulfill(session);
    if (endpoint === `/api/chat/sessions/${session.id}/messages`) return fulfill(['draft', 'defaults'].map(id => ({
      id: `answer-${id}`, session_id: session.id, role: 'assistant', content: '已准备好一份课程建议。', created_at: session.created_at,
      agent_actions_json: { message_id: `answer-${id}`, items: [{ kind: 'confirm_course_spec', target_id: id, label: '确认建课需求' }] },
    })));
    const draftPath = endpoint.match(/^\/api\/courses\/spec-drafts\/(draft|defaults)(\/confirm)?$/);
    if (draftPath) {
      const [, id, confirm] = draftPath;
      if (!confirm) {
        if (id === 'draft' && failDraftRefresh) {
          failDraftRefresh = false;
          return fulfill({ detail: '草稿暂时无法读取' }, 503);
        }
        return fulfill(getDraft(id));
      }
      confirmations.push(body);
      if (id === 'defaults') { extraDraftStatus = 'created'; return fulfill(course('course-draft')); }
      if (draftVersion === 1) {
        draftVersion += 1;
        failDraftRefresh = true;
        return fulfill({ detail: { code: 'COURSE_SPEC_VERSION_CONFLICT', message: '草稿已更新' } }, 409);
      }
      draftStatus = 'created';
      return route.abort('failed');
    }
    const coursePath = endpoint.match(/^\/api\/courses\/(c4|course-draft)(.*)$/);
    if (coursePath) {
      const [, id, tail] = coursePath;
      if (!tail) return fulfill(course(id));
      if (tail === '/generation') {
        polls.set(id, (polls.get(id) ?? 0) + 1);
        if (generationInaccessible) return fulfill({ detail: '课程已不可访问' }, 404);
        await new Promise(resolve => setTimeout(resolve, 120));
        const counts = Object.fromEntries(statuses.map(status => [status, lessonStates.filter(value => status === value).length]));
        return fulfill({ course_id: id, engine_version: 4, generation_version: generation, counts,
          has_active: lessonStates.some(status => statuses.slice(0, 3).includes(status)), lessons: [generationFor(0), generationFor(1)] });
      }
      if (tail === '/lessons/l2/generation/retry') {
        assert.deepEqual(body, { expected_attempt: 0 });
        secondAttempt += 1;
        setStates('ready', 'pending');
        return fulfill({ generation_version: generation, lesson: generationFor(1) }, 202);
      }
      if (tail === '/lessons/l1/start') {
        assert.deepEqual(body, { expected_version: 8 });
        stable = 9;
        return fulfill({ stable_version: stable, lesson: course(id, true, true).lessons[0] });
      }
      const lesson = tail.match(/^\/lessons\/l([12])$/);
      if (lesson) return fulfill(course(id, true, true).lessons[Number(lesson[1]) - 1]);
    }
    return fulfill([]);
  }

  return { intercept, calls, generated, confirmations, polls, setStates,
    offline: value => { loseCreateResponse = value; },
    setGenerationInaccessible: value => { generationInaccessible = value; } };
}

const heading = (page, name) => page.getByRole('heading', { name, exact: true });
const button = (page, name) => page.getByRole('button', { name, exact: true });
const lessonLink = (page, lesson) => page.getByRole('link', { name: new RegExp(lesson) });
const noOverflow = (page) => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth
  && [...document.querySelectorAll('dialog[open]')].every(element => element.scrollWidth <= element.clientWidth));

async function wizard(page, base) {
  await page.goto(`${base}/courses`);
  await page.getByRole('link', { name: '打开课程：合成课程' }).getByRole('progressbar', { name: '讲义生成进度' }).waitFor();
  await button(page, '生成课程').first().click();
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('checkbox').check();
  await button(dialog, '下一步').click();
  return dialog;
}

async function fillSpec(region) {
  await region.getByRole('combobox', { name: '已有基础', exact: true }).selectOption('__custom__');
  await region.getByLabel('自定义已有基础').fill('学过二次函数');
  await region.getByRole('combobox', { name: '学习目标类型', exact: true }).selectOption('系统吃透原理');
  await region.getByRole('combobox', { name: '讲授风格', exact: true }).selectOption('__custom__');
  await region.getByLabel('自定义讲授风格').fill('示例后讲定义');
  await region.getByLabel('课程节奏').selectOption('custom');
  const lessonCount = region.getByLabel('目标课时数（3–24）');
  await lessonCount.fill('2');
  assert.equal(await lessonCount.evaluate(el => !el.checkValidity() && el.validity.rangeUnderflow), true);
  await lessonCount.fill('25');
  assert.equal(await lessonCount.evaluate(el => !el.checkValidity() && el.validity.rangeOverflow), true);
  await lessonCount.fill('3');
  assert.equal(await lessonCount.evaluate(el => el.checkValidity()), true);
  await lessonCount.fill('24');
  assert.equal(await lessonCount.evaluate(el => el.checkValidity()), true);
  await lessonCount.fill('5');
  await region.getByLabel('预计总学时（1–40）').fill('3');
  await region.getByLabel(/重点标签/).fill('符号、应用');
  await region.getByLabel('其他偏好').fill('练习从具体例子开始');
}

(async () => {
  const { preview } = await import(pathToFileURL(req.resolve('vite')).href);
  const server = await preview({ root, configFile: false, build: { outDir: process.argv[3] ?? 'dist' },
    preview: { host: '127.0.0.1', port: 0, strictPort: true } });
  const base = `http://127.0.0.1:${server.httpServer.address().port}`;
  const { chromium } = require(process.argv[2] || 'playwright');
  let browser;
  try {
    browser = await chromium.launch({ headless: true, ...(process.platform === 'win32' ? { channel: 'msedge' } : {}) });
    for (const theme of ['paper', 'night']) {
      const model = fixture();
      const context = await browser.newContext({ viewport: { width: 390, height: 844 }, reducedMotion: 'reduce', serviceWorkers: 'block' });
      await context.route('**/*', route => model.intercept(route, base));
      await context.addInitScript(themeName => {
        localStorage.setItem('ui_theme', themeName);
        Object.defineProperty(document, 'hidden', { configurable: true, get: () => Boolean(window.__m2Hidden) });
        let active = 0;
        window.__m2MaxPolls = 0;
        const fetch = window.fetch.bind(window);
        window.fetch = async (url, init) => {
          if (!/^\/api\/courses\/[^/]+\/generation$/.test(String(url))) return fetch(url, init);
          let tracking = true;
          active += 1;
          window.__m2MaxPolls = Math.max(window.__m2MaxPolls, active);
          const release = () => { if (tracking) { tracking = false; active -= 1; } };
          init?.signal?.addEventListener('abort', release, { once: true });
          try { return await fetch(url, init); }
          finally { release(); init?.signal?.removeEventListener('abort', release); }
        };
      }, theme);
      const page = await context.newPage();
      const errors = [];
      page.on('pageerror', error => errors.push(error.message));
      page.setDefaultTimeout(10000);

      const dialog = await wizard(page, base);
      assert.equal(await page.locator('html').getAttribute('data-theme') ?? 'paper', theme);
      assert.ok(await page.evaluate(() => matchMedia('(prefers-reduced-motion: reduce)').matches));
      await dialog.getByLabel(/学习目标/).fill('学会验证推导');
      await button(dialog, '下一步').press('Enter');
      await fillSpec(dialog).catch(async error => { console.error(await dialog.ariaSnapshot()); throw error; });
      assert.equal(await noOverflow(page), true);

      if (theme === 'paper') {
        model.offline(true);
        await button(dialog, '生成课程').press('Enter');
        await page.getByText('生成结果尚未确认', { exact: true }).waitFor();
        await dialog.press('Escape');
        await page.reload();
        await button(page, '恢复生成').click();
        model.offline(false);
        await button(page, '恢复 / 重试原请求').click();
        await page.waitForURL(`${base}/courses/c4`);
        await heading(page, '合成课程').waitFor();
        assert.equal(model.generated.length, 2);
        assert.deepEqual(model.generated[0], model.generated[1]);
        const created = model.generated[0];
        assert.equal(created.engine_version, 4);
        assert.ok(created.request_id);
        assert.deepEqual(created.course_spec, {
          learner_level: '学过二次函数', goal_type: '系统吃透原理', teaching_style: '示例后讲定义',
          pace: 'custom', target_lessons: 5, duration_hours: 3,
          focus_constraints: { tags: ['符号', '应用'], notes: '练习从具体例子开始', chapter_ids: [] },
        });
        console.log('v4 custom create and request replay passed');

        await page.getByText('讲义已就绪 0 / 2 节', { exact: true }).waitFor();
        await lessonLink(page, '示例第 2 节').click();
        await heading(page, '示例第 2 节').waitFor();
        assert.ok(!model.calls.some(call => /\/lessons\/l[12]$/.test(call.endpoint)));
        assert.equal(await button(page, '开始本节课').count(), 0);
        assert.equal(await button(page, '生成练习').count(), 0);
        assert.equal(await page.getByRole('complementary', { name: '本节 AI 助教' }).count(), 0);

        await page.goto(`${base}/courses/c4`);
        await heading(page, '合成课程').waitFor();
        model.setStates('researching', 'generating');
        await page.getByText('备课中 1', { exact: true }).waitFor();
        await page.getByText('生成中 1', { exact: true }).waitFor();
        await page.evaluate(() => { window.__m2Hidden = true; document.dispatchEvent(new Event('visibilitychange')); });
        const beforeHidden = model.polls.get('c4');
        await page.waitForTimeout(2800);
        assert.equal(model.polls.get('c4'), beforeHidden);
        model.setStates('ready', 'generating');
        await page.evaluate(() => { window.__m2Hidden = false; document.dispatchEvent(new Event('visibilitychange')); });
        await page.getByText('讲义已就绪 1 / 2 节', { exact: true }).waitFor();
        await button(page, '阅读本节').press('Enter');
        await page.getByText('可读讲义 1', { exact: true }).waitFor();
        await page.getByText('引用提示', { exact: true }).waitFor();
        assert.ok(!model.calls.some(call => /\/lessons\/.*\/(start|exercise|complete)$/.test(call.endpoint)));
        const beforeReady = model.polls.get('c4');
        await page.waitForTimeout(2800);
        assert.equal(model.polls.get('c4'), beforeReady);
        await button(page, '开始本节课').press('Enter');
        await page.getByText('已开始本节课', { exact: true }).waitFor();

        model.setStates('ready', 'failed');
        await page.goto(`${base}/courses/c4`);
        await page.getByText('生成失败 1', { exact: true }).waitFor();
        const beforeFailed = model.polls.get('c4');
        await page.waitForTimeout(2800);
        assert.equal(model.polls.get('c4'), beforeFailed);
        await button(page, '重试本节生成').click();
        await page.getByText('待生成 1', { exact: true }).waitFor();
        model.setStates('ready', 'ready');
        await page.getByText('讲义已就绪 2 / 2 节', { exact: true }).waitFor();
        const beforeTerminal = model.polls.get('c4');
        await page.waitForTimeout(2800);
        assert.equal(model.polls.get('c4'), beforeTerminal);
        assert.equal(await page.evaluate(() => window.__m2MaxPolls), 1);
        console.log('v4 readiness, visibility, stable version, and retry passed');

        model.setStates('ready', 'generating');
        model.setGenerationInaccessible(true);
        await page.goto(`${base}/courses/c4`);
        await page.getByText('课程已不可访问', { exact: true }).waitFor();
        const beforeInaccessible = model.polls.get('c4');
        await page.waitForTimeout(6300);
        assert.equal(model.polls.get('c4'), beforeInaccessible);
        model.setGenerationInaccessible(false);
        model.setStates('ready', 'ready');

        const quick = await wizard(page, base);
        await button(quick, '按默认设置快建').click();
        await page.waitForURL(`${base}/courses/c4`);
        await heading(page, '合成课程').waitFor();
        assert.equal(model.generated.at(-1).engine_version, 4);
        assert.equal('course_spec' in model.generated.at(-1), false);

        model.setStates('ready', 'generating');
        await button(page, '查询生成状态').click();
        await page.getByText('生成中 1', { exact: true }).waitFor();
        await page.evaluate(() => { history.pushState({}, '', '/chat'); dispatchEvent(new PopStateEvent('popstate')); });
        await page.waitForURL(`${base}/chat`);
        const beforeLeave = model.polls.get('c4');
        await page.waitForTimeout(2800);
        assert.equal(model.polls.get('c4'), beforeLeave);

        await page.goto(`${base}/courses`);
        await page.getByRole('link', { name: '打开课程：旧版目录课' }).click();
        await lessonLink(page, '旧版讲次').click();
        await page.getByText('可读取旧版正文', { exact: true }).waitFor();
        assert.ok(!model.calls.some(call => /^\/api\/courses\/legacy\/(generation|lessons\/old-1)$/.test(call.endpoint)));
        await page.goto(`${base}/courses`);
        await button(page, '生成课程').first().click();
        await button(page, '按教材目录或真题建课').click();
        const outline = page.getByRole('dialog', { name: '极简建课' });
        await outline.getByLabel(/课程名称/).fill('目录样本');
        await button(outline, '生成课程骨架').click();
        await page.waitForURL(`${base}/courses/legacy`);
        await heading(page, '旧版目录课').waitFor();
        const bootstrap = model.calls.find(call => call.endpoint === '/api/courses/bootstrap');
        assert.equal(bootstrap.body.mode, 'outline_only');
        assert.equal('engine_version' in bootstrap.body, false);
      } else {
        await dialog.press('Escape');
        await page.getByRole('link', { name: '打开课程：合成课程' }).click();
        await page.getByText('讲义已就绪 0 / 2 节', { exact: true }).waitFor();
        assert.equal(await noOverflow(page), true);
        await lessonLink(page, '示例第 2 节').click();
        await heading(page, '示例第 2 节').waitFor();
        assert.equal(await noOverflow(page), true);
        model.setStates('ready', 'ready');
        await button(page, '查询生成状态').click();
        await page.getByText('可读讲义 2', { exact: true }).waitFor();
        assert.equal(await noOverflow(page), true);
      }

      await page.goto(`${base}/chat?session=${session.id}`);
      const card = page.locator('#chat-message-answer-draft').locator('..').getByRole('region', { name: '确认建课需求' });
      await button(card, '调整偏好').press('Enter');
      await fillSpec(card);
      assert.equal(await noOverflow(page), true);
      if (theme === 'paper') {
        await button(card, '确认并建课').click();
        await card.getByRole('alert').filter({ hasText: '草稿暂时无法读取' }).waitFor();
        assert.equal(await card.getByLabel('自定义已有基础').inputValue(), '学过二次函数');
        assert.equal(await button(card, '确认并建课').isDisabled(), true);
        await button(card, '刷新草稿').click();
        await button(card, '确认并建课').click();
        await page.getByRole('link', { name: /前往课程学习.*对话合成课程/ }).waitFor();
        assert.equal(model.confirmations[0].expected_version, 1);
        assert.equal(model.confirmations[1].expected_version, 2);
        assert.deepEqual(model.confirmations[0].course_spec, model.confirmations[1].course_spec);
        await page.reload();
        await page.getByRole('link', { name: /前往课程学习.*对话合成课程/ }).waitFor();
        const quickCard = page.locator('#chat-message-answer-defaults').locator('..').getByRole('region', { name: '确认建课需求' });
        await button(quickCard, '采用建议并建课').click();
        await page.getByRole('link', { name: /前往课程学习.*对话合成课程/ }).last().waitFor();
        assert.deepEqual(model.confirmations[2], { mode: 'defaults', expected_version: 1 });
        const writes = model.calls.filter(call => call.method !== 'GET');
        assert.ok(writes.every(call => /\/courses\/(generate|bootstrap|spec-drafts\/[^/]+\/confirm|c4\/lessons\/(l1\/start|l2\/generation\/retry))$/.test(call.endpoint)));
        assert.equal(writes.filter(call => call.endpoint.endsWith('/start')).length, 1);
        assert.equal(writes.filter(call => call.endpoint.endsWith('/generation/retry')).length, 1);
      }
      assert.deepEqual(errors, []);
      assert.equal(await noOverflow(page), true);
      await page.route(`${base}/api/auth/status`, route => route.fulfill({ json: { auth_enabled: true, authenticated: false, user: null, quota: null } }));
      await page.goto(base);
      const icp = page.getByRole('link', { name: '渝ICP备2026031528号' });
      await icp.waitFor();
      assert.equal(await icp.getAttribute('href'), 'https://beian.miit.gov.cn/');
      await context.close();
      console.log(`${theme}: 390px, keyboard, reduced motion and ICP link passed${theme === 'paper' ? ' with creation, replay, generation, legacy and chat recovery' : ''}`);
    }
  } finally {
    await browser?.close();
    await server.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
