// node tests/frontend_v41_browser.cjs <playwright module> <isolated Vite build directory>
const assert = require('node:assert/strict');
const { createRequire } = require('node:module');
const fs = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');

const root = path.resolve(__dirname, '../frontend');
const artifactsDir = path.resolve(__dirname, 'artifacts/v41');
const req = createRequire(path.join(root, 'package.json'));
const courseId = 'v41';
const ragId = 'rag';
const lessonPath = `/api/courses/${courseId}/lessons/${ragId}`;
const courseUrl = `/courses/${courseId}`;
const session = { id: 'v41-chat', title: '测试建课', document_ids: ['book'], created_at: '2026-12-13T03:00:00Z' };
const button = (target, name) => target.getByRole('button', { name, exact: true });
const details = (target, name) => target.locator('summary').filter({ hasText: name });
const noOverflow = (page) => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth
  && [...document.querySelectorAll('dialog[open]')].every(el => el.scrollWidth <= el.clientWidth));
const snap = async (page, file) => page.screenshot({ path: path.join(artifactsDir, file), fullPage: false });

function fixture(base) {
  const calls = [];
  const external = [];
  const discussions = [
    { id: 'saved-rag', lesson_id: 'rag', block_id: 'concept', question: '已保存的块问题', answer: '历史块回答', created_at: '2026-12-13T03:02:00Z' },
    { id: 'saved-rag-lesson', lesson_id: 'rag', block_id: null, question: '已保存的整节问题', answer: '历史整节回答', created_at: '2026-12-13T03:01:00Z' },
    { id: 'saved-other', lesson_id: 'other', block_id: null, question: '另一节的问题', answer: '另一节回答', created_at: '2026-12-13T03:00:00Z' },
  ];
  let version = 1;
  let content = '原始块正文';
  let missRefresh = false;
  let quizId = 'old-quiz';
  const lesson = (id, order_index, title, chapter) => ({
    id, order_index, title, chapter, course_id: courseId, stable_version: 6 + version,
    status: 'not_started', objectives: [], content_md: '', quiz_id: id === ragId ? quizId : null,
    generation: { lesson_id: id, order_index, status: 'ready', attempt: 1 },
  });
  const rag = () => ({
    ...lesson(ragId, 1, 'RAG 检索增强生成', '第一章 检索'),
    content_md: `## 核心概念\n${content}\n\n## 常见误区\n原有误区正文`,
    lecture_blocks: [
      { id: 'concept', title: '核心概念', block_kind: 'concept_explain', order_index: 1, version, content_md: content },
      { id: 'pitfall', title: '常见误区', block_kind: 'pitfall_warning', order_index: 2, version: 1, content_md: '原有误区正文' },
    ],
  });
  const course = () => ({
    id: courseId, title: '前沿技术课', stable_version: 6 + version, engine_version: 4, generation_version: 1,
    total_lessons: 3, status: 'active', source_document_ids: ['book'],
    lessons: [lesson(ragId, 1, 'RAG 检索增强生成', '第一章 检索'),
      lesson('other', 2, '提示工程', '第二章 提示'), lesson('wrap', 3, '复习')],
  });
  const draft = { id: 'preferences', version: 3, status: 'pending', title: '对话建课', document_ids: ['book'],
    course_spec: { pace: 'adaptive', target_lessons: 6 } };

  async function intercept(route) {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== base) {
      external.push(url.href);
      return route.abort();
    }
    const endpoint = url.pathname;
    if (!endpoint.startsWith('/api/')) return route.continue();
    const body = request.postData() ? request.postDataJSON() : null;
    calls.push({ endpoint, body, search: url.search });
    const reply = (json, status = 200) => route.fulfill({ json, status });
    if (endpoint === '/api/auth/status') return reply({ auth_enabled: false, authenticated: true });
    if (endpoint === '/api/courses/page') return reply({ items: [course()], total: 1 });
    if (endpoint === '/api/courses/generate' || endpoint.endsWith('/preferences/confirm')) return reply(course());
    if (endpoint === '/api/documents') return reply([{ id: 'book', title: '测试教材', status: 'ready', chunk_count: 3, tags: [] }]);
    if (endpoint === '/api/chat/sessions') return reply([session]);
    if (endpoint === `/api/chat/sessions/${session.id}`) return reply(session);
    if (endpoint === `/api/chat/sessions/${session.id}/messages`) return reply([{
      id: 'v41-answer', session_id: session.id, role: 'assistant', content: '填写课程偏好',
      created_at: session.created_at,
      agent_actions_json: { message_id: 'v41-answer', items: [{ kind: 'confirm_course_spec', target_id: draft.id }] },
    }]);
    if (endpoint === '/api/courses/spec-drafts/preferences') return reply(draft);
    if (endpoint === `/api${courseUrl}`) return reply(course());
    if (endpoint === lessonPath) {
      if (missRefresh) { missRefresh = false; return reply({ detail: '模拟刷新失败' }, 503); }
      return reply(rag());
    }
    if (endpoint === `/api${courseUrl}/lessons/other`) {
      return reply({ ...lesson('other', 2, '提示工程', '第二章 提示'), content_md: '使用旧式 Markdown 讲义' });
    }
    if (endpoint === '/api/quizzes/old-quiz') {
      return reply({ id: 'old-quiz', questions: [], last_attempt: { score: 81, results: [], correct_count: null, total: 0 } });
    }
    if (endpoint === `${lessonPath}/blocks/concept/regenerate`) {
      if (body.mode === 'rewrite') {
        version += 1;
        content = '另一窗口写入的正文';
        missRefresh = true;
        return reply({ detail: '讲义已变化' }, 409);
      }
      version += 1;
      content = '扩写后正文';
      quizId = null;
      return reply(rag());
    }
    if (endpoint === `/api${courseUrl}/discussions`) {
      const lessonId = url.searchParams.get('lesson_id');
      return reply({ items: discussions.filter(item => !lessonId || item.lesson_id === lessonId) });
    }
    if (endpoint === `/api${courseUrl}/tutor`) {
      if (body.question === '故意失败的问题') return reply({ detail: '模拟助教失败' }, 502);
      if (body.question.startsWith('请围绕') && body.stream !== false) return reply({}, 501);
      const answer = `助教回答 ${body.question}`;
      discussions.unshift({ id: `reply-${discussions.length}`, lesson_id: body.lesson_id, block_id: body.block_id ?? null,
        question: body.question, answer, created_at: new Date().toISOString() });
      if (body.stream === false) return reply({ answer, citations: [] });
      return route.fulfill({ contentType: 'text/event-stream',
        body: `event: delta\ndata: ${JSON.stringify({ text: answer })}\n\nevent: done\ndata: {}\n\n` });
    }
    return reply([]);
  }
  return { intercept, calls, external };
}

async function testCreation(page, base, model, theme) {
  await page.goto(`${base}/courses`);
  await button(page, '生成课程').first().click();
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('checkbox').check();
  await button(dialog, '下一步').click();
  await button(dialog, '下一步').click();
  const pace = dialog.getByLabel('课程节奏');
  assert.deepEqual(await pace.locator('option').evaluateAll(options => options.map(option => option.value)),
    ['quick', 'standard', 'deep', 'adaptive', 'custom']);
  const count = dialog.getByLabel('目标课时数（3–24）');
    if (theme === 'night') {
      await pace.selectOption('custom');
      for (const invalid of ['2', '25', '3.5']) {
        await count.fill(invalid);
        assert.equal(await count.evaluate(el => el.checkValidity()), false);
      }
      await count.fill('24');
    } else {
      await pace.selectOption('adaptive');
      assert.equal(await count.count(), 0);
    }
    assert.equal(await noOverflow(page), true);
    if (theme === 'paper') await snap(page, 'paper-390-wizard-spec.png');
    await button(dialog, '生成课程').click();
  await page.waitForURL(`${base}${courseUrl}`);
  const request = model.calls.find(call => call.endpoint.endsWith('/generate')).body.course_spec;
  assert.equal(request.pace, theme === 'night' ? 'custom' : 'adaptive');
  if (theme === 'night') assert.equal(request.target_lessons, 24);
  else assert.equal('target_lessons' in request, false);

  await page.goto(`${base}/chat?session=${session.id}`);
  const form = page.getByRole('region', { name: '确认建课需求' });
  await form.getByText(/根据资料规划/).waitFor();
  await button(form, '调整偏好').press('Enter');
  assert.equal(await form.getByLabel('课程节奏').inputValue(), 'adaptive');
  if (theme === 'paper') {
    await form.getByLabel('课程节奏').selectOption('custom');
    const chatCount = form.getByLabel('目标课时数（3–24）');
    for (const invalid of ['2', '25', '3.5']) {
      await chatCount.fill(invalid);
      assert.equal(await chatCount.evaluate(el => el.checkValidity()), false);
    }
    await chatCount.fill('3');
  }
  assert.equal(await noOverflow(page), true);
  if (theme === 'night') await snap(page, 'night-390-chat-confirm.png');
  await button(form, '确认并建课').click();
  await page.getByRole('link', { name: /前往课程学习/ }).waitFor();
  const confirm = model.calls.find(call => call.endpoint.endsWith('/preferences/confirm')).body.course_spec;
  if (theme === 'paper') assert.equal(confirm.target_lessons, 3);
  else assert.equal('target_lessons' in confirm, false);
}

async function testLesson(page, base, model, theme) {
  await page.goto(`${base}${courseUrl}`);
  for (const chapter of ['第一章 检索', '第二章 提示', '未分章']) await page.getByRole('heading', { name: chapter }).waitFor();
  await details(page, '全课讨论记录').press('Enter');
  await page.getByText('另一节的问题', { exact: true }).waitFor();
  assert.equal(await noOverflow(page), true);
  if (theme === 'paper') await snap(page, 'paper-390-course-chapters.png');
  await page.getByRole('region', { name: '课时目录' }).getByRole('link', { name: /RAG 检索增强生成/ }).click();
  await page.getByRole('heading', { name: '核心概念' }).waitFor();
  await page.getByText(/第一章 检索 · 第 1 课 \/ 共 3 课/).waitFor();
  await details(page, '本节讨论记录').press('Enter');
  await page.getByText('讲义块 · 核心概念', { exact: true }).waitFor();
  assert.equal(await page.getByText('另一节的问题', { exact: true }).count(), 0);
  await details(page, '已保存的块问题').click();
  await page.getByText('历史块回答', { exact: true }).waitFor();
  if (theme === 'mist') await snap(page, 'mist-390-lesson-discussion.png');

  await details(page, 'RAG 切片与召回实验').press('Enter');
  const chunks = page.getByRole('list', { name: '切片预览' });
  const recalled = page.getByRole('list', { name: '关键词召回' });
  const count = await chunks.getByRole('listitem').count();
  const requestsBeforeLab = model.calls.length;
  await page.getByLabel('切片长度').press('End');
  assert.ok(await chunks.getByRole('listitem').count() < count);
  await page.getByLabel('重叠字数').press('End');
  assert.equal(await page.getByLabel('重叠字数').inputValue(), '40');
  await page.getByLabel('Top-K', { exact: true }).press('Home');
  assert.equal(await recalled.getByRole('listitem').count(), 1);
  await page.getByLabel('检索关键词').fill('不可能命中');
  await page.getByText('没有切片命中这些关键词。').waitFor();
  assert.equal(model.calls.length, requestsBeforeLab);
  assert.deepEqual(model.external, []);
  assert.equal(await noOverflow(page), true);

  const block = page.getByRole('region', { name: '核心概念' });
  await details(block, '讲义块操作').click();
  if (theme === 'paper') {
    await page.getByRole('heading', { name: '随堂练习', exact: true }).waitFor();
    await page.evaluate(() => sessionStorage.setItem('study-agent:exercise:v41:rag', 'old-quiz'));
    await button(block, '重写本块').click();
    await page.getByRole('alert').getByText('模拟刷新失败').waitFor();
    assert.equal(await button(block, '扩写本块').isDisabled(), true);
    await button(page, '刷新讲义').click();
    await page.getByText('另一窗口写入的正文', { exact: true }).waitFor();
    await button(block, '扩写本块').click();
    await page.getByText('扩写后正文', { exact: true }).waitFor();
    await page.getByText('原有误区正文', { exact: true }).waitFor();
    assert.deepEqual(model.calls.filter(call => call.endpoint.endsWith('/regenerate')).map(call => call.body), [
      { mode: 'rewrite', expected_version: 1 }, { mode: 'expand', expected_version: 2 },
    ]);
    assert.equal(await page.getByText('含练习', { exact: true }).count(), 0);
    await page.getByRole('heading', { name: '随堂练习', exact: true }).waitFor({ state: 'hidden' });
    assert.equal(await page.evaluate(() => sessionStorage.getItem('study-agent:exercise:v41:rag')), null);
    await snap(page, 'paper-390-lesson-rag-blocks.png');
  }
  const tutor = page.getByRole('complementary', { name: '本节 AI 助教' });
  const question = tutor.getByRole('textbox', { name: '向 AI 提问' });
  await button(block, '针对本块追问').click();
  await question.fill('这块可以怎么核对？');
  await button(tutor, '提问').click();
  await tutor.getByText('助教回答 这块可以怎么核对？', { exact: true }).waitFor();
  assert.equal(await noOverflow(page), true);
  await button(tutor, '关闭本节提问').click();
  await details(page, '这块可以怎么核对？').waitFor();
  const askCalls = () => model.calls.filter(call => call.endpoint.endsWith('/tutor')).map(call => call.body);
  assert.equal(askCalls()[0].block_id, 'concept');
  if (theme === 'paper') {
    await button(block, '换个比方').click();
    await page.waitForFunction(() => document.getElementById('course-tutor-question')?.value.includes('比方'));
    await button(tutor, '关闭本节提问').click();
    await button(block, '变式练习').click();
    await page.waitForFunction(() => document.getElementById('course-tutor-question')?.value.includes('只给题目'));
    await button(tutor, '提问').click();
    await tutor.getByText(/^助教回答 请围绕/).waitFor();
    assert.deepEqual(askCalls().slice(1).map(call => [call.block_id, call.stream]), [['concept', undefined], ['concept', false]]);
    await button(tutor, '改问整节').click();
    await question.fill('故意失败的问题');
    await button(tutor, '提问').click();
    await tutor.getByText('模拟助教失败', { exact: true }).waitFor();
    assert.equal('block_id' in askCalls().at(-1), false);
    await button(tutor, '关闭本节提问').click();
    await page.reload();
    await details(page, '本节讨论记录').click();
    await details(page, '这块可以怎么核对？').waitFor();
    assert.equal(await details(page, '故意失败的问题').count(), 0);
  }
  await page.goto(`${base}${courseUrl}/lessons/other`);
  await page.getByText('使用旧式 Markdown 讲义', { exact: true }).waitFor();
  assert.equal(await details(page, 'RAG 切片与召回实验').count(), 0);
  await details(page, '本节讨论记录').press('Enter');
  await details(page, '另一节的问题').click();
  await page.getByText('另一节回答', { exact: true }).waitFor();
  assert.equal(await page.getByText('已保存的块问题', { exact: true }).count(), 0);
  assert.equal(await page.getByText('这块可以怎么核对？', { exact: true }).count(), 0);
  assert.equal(await noOverflow(page), true);
  assert.ok(model.calls.some(call => call.endpoint.endsWith('/discussions') && call.search === '?lesson_id=rag'));
  assert.ok(model.calls.some(call => call.endpoint.endsWith('/discussions') && call.search === '?lesson_id=other'));
  assert.ok(model.calls.some(call => call.endpoint.endsWith('/discussions') && call.search === ''));
  assert.ok(!model.calls.some(call => /\/lessons\/[^/]+\/(start|complete)$/.test(call.endpoint)));
}

(async () => {
  fs.mkdirSync(artifactsDir, { recursive: true });
  const { preview } = await import(pathToFileURL(req.resolve('vite')).href);
  const { chromium } = req(process.argv[2] || 'playwright');
  const server = await preview({ root, configFile: false, build: { outDir: process.argv[3] || 'dist' },
    preview: { host: '127.0.0.1', port: 0, strictPort: true } });
  const base = `http://127.0.0.1:${server.httpServer.address().port}`;
  let browser;
  try {
    browser = await chromium.launch({ headless: true, ...(process.platform === 'win32' ? { channel: 'msedge' } : {}) });
    for (const theme of ['paper', 'night', 'mist']) {
      const model = fixture(base);
      const context = await browser.newContext({ viewport: { width: 390, height: 844 }, reducedMotion: 'reduce', serviceWorkers: 'block' });
      await context.addInitScript(value => localStorage.setItem('ui_theme', value), theme);
      await context.route('**/*', model.intercept);
      const page = await context.newPage();
      const errors = [];
      page.on('pageerror', error => errors.push(error.message));
      page.setDefaultTimeout(10000);
      await testCreation(page, base, model, theme);
      await testLesson(page, base, model, theme);
      assert.equal(await page.locator('html').getAttribute('data-theme') ?? 'paper', theme);
      assert.ok(await page.evaluate(() => matchMedia('(prefers-reduced-motion: reduce)').matches));
      assert.deepEqual(errors, []);
      await page.route(`${base}/api/auth/status`, route => route.fulfill({ json: { auth_enabled: true, authenticated: false, user: null, quota: null } }));
      await page.goto(base);
      const icp = page.getByRole('link', { name: '渝ICP备2026031528号' });
      await icp.waitFor();
      assert.equal(await icp.getAttribute('href'), 'https://beian.miit.gov.cn/');
      assert.equal(await noOverflow(page), true);
      await context.close();
      console.log(`${theme}: v4.1 creation, chapter directory, lecture actions, discussion history, local RAG lab, and ICP link passed at 390px`);
    }
  } finally {
    await browser?.close();
    await server.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
