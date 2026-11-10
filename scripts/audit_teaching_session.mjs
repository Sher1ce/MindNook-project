// Browser contract tests; every /api request is mocked, so the running backend is untouched.
import { Browser } from 'file:///C:/Users/aa159/.agents/skills/design-taste-frontend/scripts/lib/cdp.mjs';
import { writeFileSync, mkdirSync } from 'node:fs';
import assert from 'node:assert/strict';

process.env.CHROME_PATH ||= 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
const origin = process.env.TEACHING_AUDIT_ORIGIN || 'http://127.0.0.1:5173';
const results = [];
function installMock() {
  localStorage.setItem('onboarding_done', 'true');
  window.__calls = [];
  const q = { id: 'diagnose:0', stem: '一段程序在引入标准输入输出头文件后，才能使用 printf。请解释：头文件在这里提供了什么？为什么程序还需要从 main 开始执行？', type: 'short_answer' };
  const seed = { phase: 'diagnose', question: q, hint_level: 0, reveal_used: false, status: 'running', turns: [
    { role: 'teacher', kind: 'diagnose', payload: { question: q, question_id: q.id }, created_at: '2026-11-10T09:00:00+08:00' },
  ] };
  window.__mock = JSON.parse(sessionStorage.getItem('teaching-audit-state') || JSON.stringify(seed));
  window.__save = () => sessionStorage.setItem('teaching-audit-state', JSON.stringify(window.__mock));
  const reply = (data, status = 200) => new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } });
  window.fetch = async (input, init = {}) => {
    const url = new URL(typeof input === 'string' ? input : input.url, location.origin);
    if (!url.pathname.startsWith('/api')) throw new Error('Unexpected network request');
    const path = url.pathname, body = init.body ? JSON.parse(init.body) : undefined;
    window.__calls.push({ path, method: init.method || 'GET', body });
    const s = window.__mock;
    if (path.includes('/teaching/sessions')) {
      if (s.sparse) return reply({});
      if (s.failResume && path.endsWith('/resume')) return reply({ detail: '恢复失败，请稍后重试。' }, 503);
      if (s.failDetail && /sessions\/audit$/.test(path)) return reply({ detail: '时间线同步失败' }, 503);
      if (path.endsWith('/sessions')) {
        if (s.failCreate) return reply({ detail: '创建失败，请重试。' }, 503);
        return reply({ session_id: 'audit', phase: s.phase, question: s.question });
      }
      if (path.endsWith('/resume')) return reply({ phase: s.phase, last_question: s.question, hint_level: s.hint_level, reveal_used: s.reveal_used, status: s.status });
      if (path.endsWith('/answer')) {
        if (s.failAnswer) { s.failAnswer = false; throw new TypeError('offline'); }
        await new Promise(resolve => setTimeout(resolve, 180));
        const verdict = body.answer.includes('独立') ? 'independent' : body.answer.includes('提示') ? 'hint_dependent' : 'wrong';
        const next = verdict === 'independent' ? { id: 'teach:0', prompt: '请用自己的话解释声明、定义与程序入口之间的区别。' } : null;
        s.hint_level = verdict === 'independent' ? s.hint_level : Math.min(3, s.hint_level + 1);
        const feedback = verdict === 'independent' ? {} : { first_error_step: verdict === 'wrong' ? '第一步：把函数声明当成了执行入口。' : null,
          hint_level: s.hint_level, hint: s.hint_level === 1 ? '先分清“让编译器认识一个函数”和“真正开始执行程序”这两件事。' : '回看函数声明中的名称、参数和返回值，再想想 main 承担的作用。' };
        const response = { verdict, feedback, next_phase: next ? 'teach' : verdict === 'wrong' ? 'error_remedy' : s.phase, ...(next ? { next_question: next } : {}) };
        const oldId = s.question.id;
        s.turns.push({ role: 'student', kind: 'answer', payload: { answer: body.answer, question_id: oldId }, created_at: '2026-11-10T09:01:00+08:00' });
        s.turns.push({ role: 'system', kind: 'feedback', payload: { ...response, question_id: oldId }, created_at: '2026-11-10T09:01:01+08:00' });
        s.phase = response.next_phase;
        if (next) { s.question = next; s.hint_level = 0; s.reveal_used = false;
          s.turns.push({ role: 'teacher', kind: 'teach', payload: { question: next }, created_at: '2026-11-10T09:01:02+08:00' }); }
        window.__save();
        return reply(response);
      }
      if (path.endsWith('/reveal')) {
        if (s.failReveal) { s.failReveal = false; return reply({ detail: '解析获取失败，请重试。' }, 503); }
        s.reveal_used = true;
        const data = { explanation: '头文件提供函数声明，帮助编译器检查调用；main 是程序的执行入口。两者分别负责编译期的信息和运行时的控制流程。' };
        s.turns.push({ role: 'system', kind: 'reveal', payload: { ...data, question_id: s.question.id }, created_at: '2026-11-10T09:02:00+08:00' });
        window.__save(); return reply(data);
      }
      if (path.endsWith('/finish')) {
        s.status = 'done'; s.summary = { message: '本次已练习声明与程序入口的区别，下一次请独立说明函数调用的过程。', attempts: 3, independent: 1, hint_dependent: 1, reveal_used: true };
        window.__save(); return reply({ summary: s.summary });
      }
      const session = { subject_id: 'subject-audit', block_id: 'block-audit', title: 'C 与 Go：从声明到程序入口', phase: s.phase, status: s.status, question: s.question, hint_level: s.hint_level, reveal_used: s.reveal_used, summary: s.summary, created_at: '2026-11-10T09:00:00+08:00' };
      return reply(s.flat ? { ...session, turns: s.turns } : { session, turns: s.turns });
    }
    if (path === '/api/health') return reply({ status: 'ok', llm: true, embeddings: true });
    if (path === '/api/subjects') return reply([{ id: 'subject-audit', name: '程序设计', color: 'blue' }]);
    if (path === '/api/learning/start') return reply({ subject: { id: 'subject-audit', name: '程序设计' }, course: { id: 'course-audit', title: 'C 与 Go 入门' }, lesson: { id: 'lesson-audit', title: '程序从哪里开始' }, blocks: [{ id: 'block-audit', title: '声明与程序入口', order_index: 0 }], progress: { done: 0, total: 1 } });
    if (path.endsWith('/teach')) return reply({ block_id: 'block-audit', lecture_md: '## 声明与程序入口\n头文件提供声明，程序从入口开始执行。', questions: [] });
    if (path.endsWith('/assistant')) return reply({ persona: '先听你的思路，再逐步提示。', style: {}, contract: '' });
    if (path === '/api/learning/summarize') return reply({ drafts: [], note_md: '已整理。' });
    if (path === '/api/learning/drafts') return reply([]);
    if (path.includes('/insights/')) return reply({ detail: '暂无学情' }, 404);
    return reply({});
  };
}

const browser = await Browser.launch({ extraArgs: ['--disable-extensions'] });
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
async function open(path, width = 1440, height = 1000) {
  const page = await browser.newPage({ width, height, mobile: width === 390 });
  await page.send('Page.addScriptToEvaluateOnNewDocument', { source: `(${installMock.toString()})()` });
  await page.goto(`${origin}${path}`, { settleMs: 600 });
  await page.eval(() => document.fonts.ready);
  return page;
}
async function check(page, name, fn) {
  let passed = false;
  for (let attempt = 0; attempt < 20; attempt++) {
    passed = await page.eval(fn);
    if (passed) break;
    await pause(100);
  }
  if (!passed) console.log(JSON.stringify({ name, errors: page.consoleErrors, body: await page.eval(() => document.body.innerText), calls: await page.eval(() => window.__calls) }, null, 2));
  assert.ok(passed, name); results.push({ test: name, passed: true });
}
async function click(page, label) {
  assert.ok(await page.eval(label => { const b = [...document.querySelectorAll('button')].find(b => b.textContent.trim() === label); if (!b || b.disabled) return false; b.click(); return true; }, label), `button ${label}`);
  await pause(350);
}
async function answer(page, value) {
  for (let attempt = 0; attempt < 50; attempt++) {
    if (await page.eval(() => !!document.querySelector('#teaching-answer') && !document.querySelector('#teaching-answer').disabled)) break;
    await pause(100);
  }
  await page.eval(value => {
    const textarea = document.querySelector('#teaching-answer');
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(textarea, value);
    textarea.dispatchEvent(new Event('input', { bubbles: true }));
  }, value);
  await click(page, '提交作答');
}

try {
  const page = await open('/learning/subject-audit?theme=paper');
  await check(page, 'learning entry renders', () => !![...document.querySelectorAll('button')].find(b => b.textContent.includes('开始学习')));
  await page.eval(() => { window.__mock.failCreate = true; });
  await click(page, '开始学习');
  await check(page, 'create error remains on learning page', () => location.pathname.startsWith('/learning/') && document.body.textContent.includes('创建失败'));
  await page.eval(() => { window.__mock.failCreate = false; });
  await click(page, '开始学习');
  await check(page, 'create sends subject and block then navigates', () => location.pathname === '/teaching/audit' && window.__calls.some(c => c.path.endsWith('/sessions') && c.body.subject_id === 'subject-audit' && c.body.block_id === 'block-audit'));
  await check(page, 'resume called on entry', () => window.__calls.some(c => c.path.endsWith('/resume')));
  await page.eval(() => { window.__mock.failAnswer = true; });
  await answer(page, '失败后应保留的作答');
  await check(page, 'network failure preserves answer and permits retry', () => document.querySelector('#teaching-answer').value === '失败后应保留的作答' && document.body.textContent.includes('无法连接后端'));
  await click(page, '提交作答');
  await check(page, 'wrong shows first error and level one without blocking retry', () => document.body.textContent.includes('首个错误步骤') && document.body.textContent.includes('第 1 级提示') && !document.querySelector('#teaching-answer').disabled && document.body.textContent.includes('当前阶段 · 纠错'));
  await answer(page, '我根据提示再想想');
  await check(page, 'dependent verdict and progressively disclosed second hint', () => document.body.textContent.includes('提示依赖 · 再想想') && document.body.textContent.includes('第 2 级提示'));
  await page.eval(() => location.reload()); await pause(650);
  await check(page, 'refresh restores question hint level and feedback', () => document.body.textContent.includes('已用提示：2 / 3') && document.body.textContent.includes('第 2 级提示') && document.body.textContent.includes('提示依赖 · 再想想'));
  await check(page, 'correction does not mark unvisited phases completed', () => ![...document.querySelectorAll('[aria-label="诊断到复测"] li')].some(e => /讲解|检查|练习/.test(e.textContent) && e.querySelector('.text-positive')));
  await click(page, '查看解析');
  await check(page, 'reveal requires explicit second confirmation', () => document.querySelector('dialog[open]')?.textContent.includes('看过后本题不算独立掌握') && !window.__calls.some(c => c.path.endsWith('/reveal')));
  await click(page, '继续思考');
  await page.eval(() => { window.__mock.failReveal = true; });
  await click(page, '查看解析'); await click(page, '确认查看解析');
  await check(page, 'reveal failure stays in confirmation for retry', () => !!document.querySelector('dialog[open]') && document.querySelector('dialog').textContent.includes('解析获取失败'));
  await click(page, '确认查看解析');
  await check(page, 'reveal displays explanation after confirmation', () => !!document.querySelector('[aria-label="题目解析"]') && !document.querySelector('dialog[open]'));
  await answer(page, '独立作答（此前已看解析）');
  await check(page, 'revealed answer cannot be labeled independent', () => document.querySelector('[aria-labelledby="teaching-task-title"] [role="status"]')?.textContent.includes('提示依赖') && !document.querySelector('[aria-labelledby="teaching-task-title"] [role="status"]')?.textContent.includes('独立正确'));
  await click(page, '进入讲解阶段');
  await check(page, 'next question clears prior hints and accepts prompt alias', () => document.body.textContent.includes('声明、定义与程序入口') && document.body.textContent.includes('已用提示：0 / 3') && !document.querySelector('[aria-label="题目解析"]'));
  await answer(page, '独立说明结论、依据与条件');
  await check(page, 'independent verdict appears green with stage action', () => [...document.querySelectorAll('[role="status"]')].some(e => e.classList.contains('text-positive') && e.textContent.includes('独立正确')));
  await click(page, '结束学习'); await click(page, '结束并查看小结');
  await check(page, 'finish displays server summary and summarizer entry', () => document.body.textContent.includes('本次已练习声明与程序入口') && document.body.textContent.includes('让归纳师整理'));
  await click(page, '让归纳师整理');
  await check(page, 'summarizer opens using subject metadata', () => !!document.querySelector('dialog[open]') && window.__calls.some(c => c.path === '/api/learning/summarize' && c.body.subject_id === 'subject-audit'));
  await click(page, '稍后处理');
  await page.eval(() => location.reload()); await pause(650);
  await check(page, 'finished session remains summary after refresh', () => document.body.textContent.includes('本次学习小结') && !document.querySelector('#teaching-answer'));
  assert.deepEqual(page.consoleErrors, []);
  await page.close();

  for (const theme of ['paper', 'sunny', 'night', 'mist', 'cartoon']) {
    for (const width of [1440, 390]) {
      const p = await open(`/teaching/audit?theme=${theme}`, width, width === 390 ? 844 : 1000);
      await p.eval(() => { sessionStorage.removeItem('teaching-audit-state'); location.reload(); }); await pause(600);
      await answer(p, '我认为头文件是执行入口。');
      await check(p, `${theme} ${width}px: no overflow, current task and enabled composer`, () => document.documentElement.scrollWidth <= innerWidth && !!document.querySelector('#teaching-answer') && !document.querySelector('#teaching-answer').disabled);
      await p.eval(() => scrollTo(0, 0));
      mkdirSync('docs/audit/teaching-session', { recursive: true });
      await p.screenshot({ path: theme === 'paper' && width === 1440 ? 'docs/audit/teaching-session.png' : `docs/audit/teaching-session/${theme}-${width}.png`, format: 'png', fullPage: true });
      assert.deepEqual(p.consoleErrors, [], `${theme} console errors`);
      await p.close();
    }
  }
  const sparse = await open('/teaching/audit?theme=paper', 390, 844);
  await sparse.eval(() => { window.__mock.sparse = true; window.__save(); location.reload(); }); await pause(600);
  await check(sparse, 'missing fields render recoverable empty task', () => document.body.textContent.includes('当前阶段暂未返回题目') && document.documentElement.scrollWidth <= innerWidth);
  assert.deepEqual(sparse.consoleErrors, []); await sparse.close();
  const flat = await open('/teaching/audit?theme=night');
  await flat.eval(() => { sessionStorage.removeItem('teaching-audit-state'); location.reload(); }); await pause(600);
  await flat.eval(() => { window.__mock.flat = true; window.__save(); location.reload(); }); await pause(600);
  await check(flat, 'flat detail response recovers context', () => document.body.textContent.includes('C 与 Go：从声明到程序入口') && !!document.querySelector('#teaching-answer'));
  await flat.eval(() => { window.__mock.failDetail = true; window.__save(); location.reload(); }); await pause(600);
  await check(flat, 'detail failure preserves resumed task with timeline warning', () => document.body.textContent.includes('时间线暂未同步') && !!document.querySelector('#teaching-answer'));
  await flat.close();
  const choice = await open('/teaching/audit?theme=sunny', 390, 844);
  await choice.eval(() => {
    window.__mock.question = { id: 'choice:0', stem: '程序从哪个函数开始执行？', type: 'single_choice', options: { A: 'main', B: 'printf' } };
    window.__save(); location.reload();
  }); await pause(600);
  await check(choice, 'object options render labeled radio controls', () => document.querySelectorAll('input[type="radio"]').length === 2);
  await choice.eval(() => document.querySelector('input[type="radio"]').click());
  await click(choice, '提交作答');
  await check(choice, 'choice selection submits the option key', () => window.__calls.some(c => c.path.endsWith('/answer') && c.body.answer === 'A'));
  await choice.close();
  const retry = await open('/teaching/audit?theme=mist');
  await retry.eval(() => {
    const el = document.querySelector('#teaching-answer');
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(el, '同步时保留草稿');
    el.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await click(retry, '同步会话');
  await check(retry, 'synchronizing same question preserves draft', () => document.querySelector('#teaching-answer').value === '同步时保留草稿');
  await retry.eval(() => {
    const form = document.querySelector('form[aria-label="提交作答"]');
    form.requestSubmit(); form.requestSubmit();
  }); await pause(400);
  await check(retry, 'rapid double submit sends one answer request', () => window.__calls.filter(c => c.path.endsWith('/answer')).length === 1);
  await retry.close();
  writeFileSync('docs/audit/teaching-session-checks.json', JSON.stringify({ mocked: true, backendMutations: 0, results }, null, 2));
  console.log(JSON.stringify({ passed: results.length, results }, null, 2));
} finally { await browser.close(); }
