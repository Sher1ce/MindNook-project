// Domain: 知. Q11 笔记库独立验收（headless + 生产构建 + 全 mock）。
// 运行：node tests/frontend_notes_verify.cjs <playwright 路径> [--out <json>] [--frontend <dir>]
//       node tests/frontend_notes_verify.cjs --list
// 约束：临时 preview 端口 + 全 mock；不访问 8000、不读写 data/study.db。
'use strict';

const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
const { pathToFileURL } = require('node:url');
const { execFileSync } = require('node:child_process');

const repoRoot = path.resolve(__dirname, '..');
const args = process.argv.slice(2);
const valueAfter = (flag, fallback) => { const i = args.indexOf(flag); return i >= 0 && args[i + 1] ? args[i + 1] : fallback; };
const frontend = path.resolve(valueAfter('--frontend', path.join(repoRoot, 'frontend')));
const req = createRequire(path.join(frontend, 'package.json'));
const shotsDir = path.join(repoRoot, 'docs/audit');
const outPath = path.resolve(valueAfter('--out', path.join(shotsDir, 'notes-verify.json')));
const playwrightPath = args.find((arg, i) => !arg.startsWith('--') && args[i - 1] !== '--out' && args[i - 1] !== '--frontend') || 'playwright';
const listOnly = args.includes('--list');

const { PLAN, THEMES, SHOTS, subjects, courses, notes, noteDraft, hoursAgo, sourceFileNames } = require('./notes_verify_data.cjs');
const sourceFilesToScan = sourceFileNames.map((file) => path.join(frontend, file));

if (listOnly) {
  console.log(`Q11 笔记库 — 独立验收清单（${PLAN.length} 条）`);
  for (const item of PLAN) console.log(`  [${item.id}] ${item.name}`);
  process.exit(0);
}

const startMs = Date.now();
const report = {
  task: 'Q11 笔记库独立验收', script: 'tests/frontend_notes_verify.cjs', status: 'RUNNING',
  startedAt: new Date(startMs).toISOString(), finishedAt: null, durationMs: 0,
  environment: {}, plan: PLAN, assertions: [], screenshots: [], mock: {}, requests: {},
  pageErrors: [], consoleErrors: [], fatal: null, required: [], summary: null,
};
const fmt = (value) => (typeof value === 'string' ? value : JSON.stringify(value));
function record(id, name, expected, actual, passed, evidence) {
  const entry = { id, name, expected: String(expected), actual: String(actual), passed: Boolean(passed), evidence: String(evidence ?? '').slice(0, 800), atMs: Date.now() - startMs };
  report.assertions.push(entry);
  console.log(`${entry.passed ? 'PASS' : 'FAIL'} [${id}] ${name} | 期望: ${entry.expected} | 实际: ${entry.actual}`);
  return entry.passed;
}
const eq = (id, name, expected, actual, evidence) => { const e = fmt(expected); const a = fmt(actual); return record(id, name, e, a, e === a, evidence); };
const ok = (id, name, expected, passed, actual, evidence) => record(id, name, expected, actual, Boolean(passed), evidence);
const snip = (value, max = 200) => { const text = String(value ?? '').replace(/\s+/g, ' '); return text.length > max ? `${text.slice(0, max)}…` : text; };
function git(command) { try { return execFileSync('git', command, { cwd: repoRoot, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim(); } catch { return null; } }
function walkFiles(dir, out = []) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const target = path.join(dir, entry.name);
    if (entry.isDirectory()) walkFiles(target, out); else out.push(target);
  }
  return out;
}

const state = { notes: notes.map((note) => ({ ...note })), note: { ...noteDraft } };
let server = null; let browser = null; let base = '';

(async () => {
  fs.mkdirSync(shotsDir, { recursive: true });
  report.environment = {
    node: process.version, platform: process.platform, frontendRoot: frontend,
    gitCommit: git(['rev-parse', '--short', 'HEAD']), gitDirtyFiles: (git(['status', '--porcelain']) || '').split('\n').filter(Boolean).length,
  };
  try {
    const distIndex = path.join(frontend, 'dist/index.html');
    const featureSourceFiles = [
      'src/pages/NotesArchivePage.tsx', 'src/pages/NoteDetailPage.tsx', 'src/components/notes/NoteStructured.tsx',
      'src/utils/notesView.ts', 'src/api/client/notes.ts', 'src/api/types/notes.ts', 'src/App.tsx',
    ].map((file) => path.join(frontend, file));
    const allSourceFiles = [...walkFiles(path.join(frontend, 'src')), path.join(frontend, 'index.html'),
      path.join(frontend, 'vite.config.ts'), path.join(frontend, 'tailwind.config.js'), path.join(frontend, 'postcss.config.js')]
      .filter((file) => fs.existsSync(file));
    const featureNewest = Math.max(...featureSourceFiles.filter((file) => fs.existsSync(file)).map((file) => fs.statSync(file).mtimeMs));
    const distMs = fs.existsSync(distIndex) ? fs.statSync(distIndex).mtimeMs : 0;
    const bundleFiles = fs.existsSync(path.join(frontend, 'dist/assets')) ? walkFiles(path.join(frontend, 'dist/assets')).filter((file) => file.endsWith('.js')) : [];
    const bundleText = bundleFiles.map((file) => fs.readFileSync(file, 'utf8')).join('\n');
    const markers = ['生成笔记', '确认定稿', '引用来源', '笔记分组列表'];
    const bundleHas = markers.every((marker) => bundleText.includes(marker));
    report.environment.distBuiltAt = distMs ? new Date(distMs).toISOString() : null;
    report.environment.featureSourceNewestAt = new Date(featureNewest).toISOString();
    ok('ENV1', PLAN[0].name, 'dist 不早于笔记前端源文件且 bundle 含使用串', Boolean(distMs) && distMs >= featureNewest && bundleHas,
      `dist=${report.environment.distBuiltAt || '缺失'} / 源最新=${report.environment.featureSourceNewestAt} / 标记=${bundleHas}`, markers.join(','));
    if (!distMs || distMs < featureNewest || !bundleHas) { report.status = 'BLOCKED'; return; }

    const { preview } = await import(pathToFileURL(req.resolve('vite')).href);
    server = await preview({ root: frontend, configFile: false, preview: { host: '127.0.0.1', port: 0, strictPort: true } });
    const address = server.httpServer.address();
    base = `http://127.0.0.1:${address.port}`;
    report.environment.base = base; report.environment.port = address.port;
    ok('ENV2', PLAN[1].name, '随机端口且 ≠ 8000', address.port !== 8000, `port=${address.port}`, base);

    let chromium;
    try { ({ chromium } = require(playwrightPath)); } catch (error) { record('META-PLAYWRIGHT', 'playwright 可用', 'require 成功', `失败：${error.message}`, false, playwrightPath); throw error; }
    try { browser = await chromium.launch({ headless: true, ...(process.platform === 'win32' ? { channel: 'msedge' } : {}) }); }
    catch { browser = await chromium.launch({ headless: true }); }
    report.environment.browser = `Chromium ${browser.version()}`;

    const context = await browser.newContext({ viewport: { width: 1280, height: 1000 }, serviceWorkers: 'block' });
    await context.addInitScript(() => { try { localStorage.setItem('onboarding_done', 'true'); } catch { /* ignore */ } });
    const page = await context.newPage();
    page.setDefaultTimeout(20000);
    const requests = []; const external = [];
    page.on('pageerror', (error) => report.pageErrors.push(error.message));
    page.on('console', (message) => { if (message.type() === 'error') report.consoleErrors.push(message.text()); });

    await context.route('**/*', async (route) => {
      const request = route.request(); const url = new URL(request.url());
      if (url.origin !== base) { external.push(url.href); return route.abort(); }
      if (!url.pathname.startsWith('/api/')) return route.continue();
      const endpoint = url.pathname;
      requests.push({ method: request.method(), url: `${endpoint}${url.search}` });
      const reply = (payload) => route.fulfill({ json: payload });
      if (endpoint === '/api/notes' && request.method() === 'GET') {
        return reply({ items: state.notes, total: state.notes.length, limit: 100, offset: 0 });
      }
      if (endpoint === '/api/notes/generate') return reply(state.note);
      const noteMatch = endpoint.match(/^\/api\/notes\/([^/]+)$/);
      if (noteMatch) {
        if (request.method() === 'GET') return reply(state.note);
        if (request.method() === 'PATCH') {
          const body = JSON.parse(request.postData() || '{}');
          if (Number(body.version) !== Number(state.note.version)) {
            return route.fulfill({ status: 409, json: { detail: '笔记已被更新，请刷新后再改' } });
          }
          state.note = { ...state.note, ...body, version: state.note.version + 1, updated_at: hoursAgo(0) };
          return reply(state.note);
        }
        if (request.method() === 'DELETE') return reply({ deleted: true });
      }
      const confirmMatch = endpoint.match(/^\/api\/notes\/([^/]+)\/confirm$/);
      if (confirmMatch && request.method() === 'POST') {
        state.note = { ...state.note, status: 'confirmed', version: state.note.version + 1, updated_at: hoursAgo(0) };
        return reply(state.note);
      }
      if (endpoint === '/api/subjects') return reply(subjects);
      if (endpoint === '/api/courses') return reply(courses);
      if (endpoint === '/api/courses/c-1') return reply(courses[0]);
      if (endpoint === '/api/health') return reply({ status: 'ok', version: 'Beta 1.22', llm_mode: 'fake' });
      return reply([]);
    });

    async function scrollTop() { await page.evaluate(() => window.scrollTo(0, 0)); await page.waitForTimeout(60); }
    async function screenshot(name) { const target = path.join(shotsDir, name); await scrollTop(); await page.screenshot({ path: target, fullPage: true }); report.screenshots.push({ name, path: path.relative(repoRoot, target), bytes: fs.statSync(target).size }); }
    async function gotoArchive(theme = 'paper') {
      await page.goto(`${base}/notes/archive?theme=${theme}`);
      await page.waitForSelector('main h1');
      await page.waitForTimeout(450);
    }
    async function gotoDetail() {
      await page.goto(`${base}/notes/note-1`);
      await page.waitForSelector('main h1');
      await page.waitForTimeout(350);
    }
    const noteLinks = () => page.locator('main a[href^="/notes/"]');

    // ================= 列表：分层 / 状态 / 搜索 / 生成入口 =================
    await gotoArchive('paper');
    await screenshot('notes-verify-list.png');
    const listInfo = await page.evaluate(() => {
      const list = document.querySelector('ul[aria-label="笔记分组列表"]');
      const subjects = list ? [...list.children].map((item) => item.innerText.replace(/\s+/g, ' ').trim()) : [];
      return {
        hasList: Boolean(list), subjectCount: subjects.length, subjects,
        noteLinks: [...document.querySelectorAll('main a[href^="/notes/"]')].map((anchor) => ({ href: anchor.getAttribute('href'), text: anchor.innerText.replace(/\s+/g, ' ').trim() })),
      };
    });
    const subjectText = listInfo.subjects.join(' || ');
    ok('L1', PLAN[4].name, '笔记分组列表存在；学科头（高等数学/Python 编程）→ 课程名（极限基础课/未归课程）→ 讲次笔记行', listInfo.hasList && listInfo.subjectCount === 2 && /高等数学/.test(subjectText) && /极限基础课/.test(subjectText) && /Python 编程/.test(subjectText) && /未归课程/.test(subjectText) && listInfo.noteLinks.length === 3 && ['/notes/note-1', '/notes/note-2', '/notes/note-3'].every((href) => listInfo.noteLinks.some((link) => link.href === href)) && listInfo.noteLinks.some((link) => link.text.includes('第1讲 极限')) && listInfo.noteLinks.some((link) => link.text.includes('第2讲 导数')), `subjects=${listInfo.subjectCount}，links=${listInfo.noteLinks.map((link) => link.href).join(',')}`, snip(subjectText, 300));

    const statusButton = (label) => page.getByRole('button', { name: label, exact: true });
    await statusButton('草稿').click(); await page.waitForTimeout(180);
    const draftCount = await noteLinks().count();
    const draftPressed = await statusButton('草稿').getAttribute('aria-pressed');
    await statusButton('定稿').click(); await page.waitForTimeout(180);
    const confirmedCount = await noteLinks().count();
    await statusButton('全部').click(); await page.waitForTimeout(180);
    const allCount = await noteLinks().count();
    ok('L2', PLAN[5].name, '全部 3 份；草稿 2 份；定稿 1 份；按钮 aria-pressed 正确', allCount === 3 && draftCount === 2 && confirmedCount === 1 && draftPressed === 'true', `all=${allCount}，draft=${draftCount}，confirmed=${confirmedCount}，pressed=${draftPressed}`, '状态筛选 全部/草稿/定稿');

    await page.getByLabel('搜索笔记').fill('极限'); await page.waitForTimeout(200);
    const searchCount = await noteLinks().count();
    await page.getByLabel('搜索笔记').fill(''); await page.waitForTimeout(150);
    await page.getByRole('button', { name: '生成笔记', exact: true }).click(); await page.waitForTimeout(150);
    const generateDialog = page.locator('dialog[open]');
    const generateHeading = await generateDialog.getByRole('heading').innerText();
    const courseSelect = await generateDialog.getByLabel('选择课程').count();
    const lessonSelect = await generateDialog.getByLabel('选择讲次').count();
    await generateDialog.getByRole('button', { name: '关闭' }).click(); await page.waitForTimeout(120);
    ok('L3', PLAN[6].name, '搜索「极限」只剩 1 份；生成入口打开对话框且含课程/讲次选择', searchCount === 1 && generateHeading.includes('生成笔记') && courseSelect === 1 && lessonSelect === 1, `search=${searchCount}，heading=${generateHeading}，selects=${courseSelect}/${lessonSelect}`, '前端搜索标题/摘要/要点');

    // ================= 详情：8 段 / citations / 错过次数 =================
    await gotoDetail();
    await screenshot('notes-verify-detail.png');
    const sections = await page.evaluate(() => [...document.querySelectorAll('section[aria-labelledby^="note-"]')].map((section) => ({
      id: section.getAttribute('aria-labelledby'), title: section.querySelector('h2')?.innerText.trim() ?? '',
    })));
    const expectedSections = [
      ['note-summary', '一句话结论'], ['note-points', '要点'], ['note-why', '为什么重要'], ['note-how', '怎么用'],
      ['note-pitfalls', '易错点'], ['note-example', '典型例题'], ['note-self-check', '自测（3 题）'], ['note-citations', '引用来源'],
    ];
    const detailInfo = await page.evaluate(() => ({
      h1: document.querySelector('main h1')?.innerText.trim() ?? null,
      badge: document.querySelector('main .badge, main [class*="badge"]')?.innerText?.trim() ?? '',
      points: document.querySelectorAll('section[aria-labelledby="note-points"] li').length,
      checks: document.querySelectorAll('section[aria-labelledby="note-self-check"] li').length,
      pitfalls: document.querySelector('section[aria-labelledby="note-pitfalls"]')?.innerText ?? '',
      back: [...document.querySelectorAll('main a')].find((anchor) => anchor.getAttribute('aria-label') === '返回上一页')?.getAttribute('href') ?? null,
    }));
    ok('D1', PLAN[7].name, '8 段顺序严格为 summary→points→why→how→pitfalls→example→self-check→citations，标题对应', JSON.stringify(sections.map((item) => [item.id, item.title])) === JSON.stringify(expectedSections) && detailInfo.h1.includes('第1讲 极限') && detailInfo.points === 3 && detailInfo.checks === 3, `sections=${sections.map((item) => item.id).join('>')}，points=${detailInfo.points}，checks=${detailInfo.checks}`, snip(sections.map((item) => item.title).join(' / ')));
    const citationInfo = await page.evaluate(() => [...document.querySelectorAll('section[aria-labelledby="note-citations"] a')].map((anchor) => ({
      href: anchor.getAttribute('href'), text: anchor.innerText.replace(/\s+/g, ' ').trim(), visible: Boolean(anchor.getClientRects().length),
    })));
    const expectedCitations = ['/library/document/doc-1', '/practice?tab=review', '/courses/c-1/lessons/lesson-1', '/courses/c-1/lessons/lesson-1'];
    ok('D2', PLAN[8].name, '引用 4 条全部可定位（资料/错题/讲次/片段 href 正确）；易错点显示「你在这错过 2 次」', JSON.stringify(citationInfo.map((item) => item.href)) === JSON.stringify(expectedCitations) && citationInfo.every((item) => item.visible && item.text) && detailInfo.pitfalls.includes('你在这错过 2 次'), `citations=${citationInfo.map((item) => item.href).join(' , ')}`, snip(citationInfo.map((item) => item.text).join(' | ')));

    // ================= 编辑 409：后提交被拒、不覆盖 =================
    await page.getByRole('button', { name: '编辑', exact: true }).first().click(); await page.waitForTimeout(150);
    const editDialog = page.locator('dialog[open]');
    await editDialog.locator('input').first().fill('本地被拒标题');
    // 模拟另一位作者先提交：服务端版本变为 4，而本次对话框仍持 version=3。
    state.note = { ...state.note, version: 4, title: '他人更新后的标题', updated_at: hoursAgo(0) };
    await editDialog.getByRole('button', { name: '保存', exact: true }).click(); await page.waitForTimeout(350);
    const conflict = await page.evaluate(() => {
      const alert = [...document.querySelectorAll('[role="alert"]')].find((item) => item.innerText.includes('没有覆盖'));
      return { text: alert?.innerText ?? '', h1: document.querySelector('main h1')?.innerText.trim() ?? null, dialogOpen: Boolean(document.querySelector('dialog[open]')) };
    });
    ok('E1', PLAN[9].name, '过期 version 提交返回 409：提示「修改没有覆盖」，页面仍是旧内容（不覆盖）', conflict.text.includes('没有覆盖') && conflict.text.includes('请刷新') && conflict.h1.includes('第1讲 极限') && !conflict.dialogOpen && state.note.title === '他人更新后的标题', `alert=${snip(conflict.text, 120)}，h1=${conflict.h1}，server=${state.note.title}`, 'PATCH version=3 vs server version=4');
    await screenshot('notes-verify-conflict.png');
    await page.getByRole('button', { name: '刷新', exact: true }).click(); await page.waitForTimeout(400);
    const refreshedH1 = await page.locator('main h1').innerText();
    ok('E1b', '刷新后载入他人版本（版本 4）', '刷新后显示他人标题', refreshedH1.includes('他人更新后的标题') && state.note.version === 4, `h1=${refreshedH1}，version=${state.note.version}`, 'GET /notes/note-1');

    // ================= 确认定稿 / 删除确认 =================
    await page.getByRole('button', { name: '确认定稿', exact: true }).click(); await page.waitForTimeout(300);
    const confirmed = await page.evaluate(() => ({
      text: document.querySelector('main')?.innerText ?? '',
      badge: document.querySelector('main')?.innerText.includes('已定稿'),
      primary: [...document.querySelectorAll('[data-page-primary] button')].filter((button) => (button.innerText || '').includes('确认定稿')).length,
    }));
    ok('E2', PLAN[10].name, '确认定稿后出现「已定稿」徽章，主行动「确认定稿」消失', confirmed.badge && confirmed.primary === 0 && state.note.status === 'confirmed', `badge=${confirmed.badge}，primary=${confirmed.primary}，status=${state.note.status}`, 'POST /notes/note-1/confirm');

    await page.locator('main').getByRole('button', { name: /的更多操作/ }).click(); await page.waitForTimeout(120);
    await page.getByRole('menuitem', { name: '删除', exact: true }).click(); await page.waitForTimeout(150);
    const deleteDialog = page.locator('dialog[open]');
    const deleteText = await deleteDialog.innerText();
    const deleteConfirm = await deleteDialog.getByRole('button', { name: '确认删除', exact: true }).count();
    await deleteDialog.getByRole('button', { name: '取消', exact: true }).click(); await page.waitForTimeout(120);
    const deletedRequests = requests.filter((request) => request.method === 'DELETE');
    ok('E3', PLAN[11].name, '删除弹「删除笔记」二次确认（不可恢复 + 确认删除）；取消后不发 DELETE', deleteText.includes('删除笔记') && deleteText.includes('不能恢复') && deleteConfirm === 1 && deletedRequests.length === 0 && (await page.locator('dialog[open]').count()) === 0, `confirm=${deleteConfirm}，DELETE=${deletedRequests.length}`, snip(deleteText, 180));

    // ================= 空态 =================
    state.notes = [];
    await gotoArchive('paper');
    await page.waitForSelector('main h1');
    const emptyInfo = await page.evaluate(() => ({ text: document.querySelector('main')?.innerText ?? '', button: [...document.querySelectorAll('main button')].find((button) => (button.innerText || '').includes('去讲次生成第一份'))?.innerText ?? null }));
    ok('E4', PLAN[12].name, '空态标题「还没有笔记」、说明 AI 笔记用途、给「去讲次生成第一份」引导', emptyInfo.text.includes('还没有笔记') && emptyInfo.text.includes('AI 按你这一章的课程内容') && emptyInfo.button === '去讲次生成第一份', snip(emptyInfo.text, 220), emptyInfo.button);
    await screenshot('notes-verify-empty.png');

    // ================= 390 与五皮肤 =================
    state.notes = notes.map((note) => ({ ...note }));
    await page.setViewportSize({ width: 390, height: 844 });
    await gotoArchive('paper');
    const mobileArchive = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    await screenshot('notes-verify-390.png');
    await gotoDetail();
    const mobileDetail = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    ok('R1', PLAN[13].name, '390px 笔记列表与详情均无横向溢出', mobileArchive === false && mobileDetail === false, `列表=${mobileArchive}，详情=${mobileDetail}`, '390×844');

    await page.setViewportSize({ width: 1280, height: 1000 });
    const themeResults = []; const themeColors = {};
    for (const theme of THEMES) {
      await gotoArchive(theme);
      const result = await page.evaluate(() => {
        const button = document.querySelector('ul[aria-label="笔记分组列表"] button');
        const style = button ? getComputedStyle(button) : null;
        return { domTheme: document.documentElement.getAttribute('data-theme'), overflow: document.documentElement.scrollWidth > window.innerWidth + 1, background: style?.backgroundColor ?? null, color: style?.color ?? null };
      });
      themeResults.push({ expected: theme, ...result });
      themeColors[theme] = { background: result.background, color: result.color };
    }
    const colorMatches = [];
    for (const file of sourceFilesToScan) {
      if (!fs.existsSync(file)) { colorMatches.push(`${path.relative(repoRoot, file)}:缺失`); continue; }
      const matches = fs.readFileSync(file, 'utf8').match(/#[0-9a-fA-F]{3,8}\b|\brgba?\([^)]*\)|\bhsla?\([^)]*\)/g) || [];
      if (matches.length) colorMatches.push(`${path.relative(repoRoot, file)}:${matches.join(',')}`);
    }
    const signatures = new Set(themeResults.map((item) => `${themeColors[item.expected]?.background}|${themeColors[item.expected]?.color}`));
    const themesOk = themeResults.length === THEMES.length && themeResults.every((item) => item.domTheme === item.expected && item.overflow === false);
    ok('T1', PLAN[14].name, '五皮肤 data-theme 生效、1280 无溢出；Q11 源码无硬编码色且计算色 ≥3 种签名', themesOk && colorMatches.length === 0 && signatures.size >= 3, `主题=${themeResults.map((item) => `${item.expected}:${item.overflow ? '溢出' : 'ok'}`).join(' | ')}；源码=${colorMatches.join(' ; ') || '无'}；签名=${signatures.size}`, [...signatures].join(' ; '));

    const shotChecks = SHOTS.map((name) => { const file = path.join(shotsDir, name); return { name, exists: fs.existsSync(file), bytes: fs.existsSync(file) ? fs.statSync(file).size : 0 }; });
    ok('F1', PLAN[15].name, '5 张截图都存在且 >5KB', shotChecks.every((item) => item.exists && item.bytes > 5000), shotChecks.map((item) => `${item.name}:${item.bytes}B`).join(' | '), shotsDir);

    const unexpectedConsole = report.consoleErrors.filter((text) => !/status of 409/i.test(text));
    ok('ENV3', PLAN[2].name, '外部请求 0', external.length === 0, `外部=${external.length}`, snip(external.join(' | ') || '无'));
    ok('ENV4', PLAN[3].name, 'pageerror=0，且除刻意 409 外 console error=0', report.pageErrors.length === 0 && unexpectedConsole.length === 0, `pageerror=${report.pageErrors.length}，console=${report.consoleErrors.length}，其中预期 409=${report.consoleErrors.length - unexpectedConsole.length}`, snip([...report.pageErrors, ...unexpectedConsole].join(' | ') || '仅 409 预期日志'));
    report.requests = { total: requests.length, external: external.length, sample: requests.slice(0, 30) };
    report.mock = { notes: notes.length, sections: expectedSections.length, citations: expectedCitations.length, conflict: { clientVersion: 3, serverVersion: 4 } };
  } catch (error) {
    report.fatal = { message: String(error?.message ?? error), stack: String(error?.stack ?? '').slice(0, 2000) };
    if (!report.assertions.some((item) => item.id === 'META-FATAL')) record('META-FATAL', '验收全流程执行', '无异常中断', `中断：${report.fatal.message}`.slice(0, 260), false, report.fatal.stack.slice(0, 400));
  } finally {
    if (browser) { try { await browser.close(); } catch { /* ignore */ } }
    if (server?.httpServer) await new Promise((resolve) => server.httpServer.close(resolve));
    const coreItems = [
      { id: 'META-CORE-LIST', label: '分层列表 + 状态筛选', ids: ['L1', 'L2', 'L3'] },
      { id: 'META-CORE-DETAIL', label: '详情 8 段 + citations/错题标注', ids: ['D1', 'D2'] },
      { id: 'META-CORE-ACTIONS', label: '编辑 409 / 确认定稿 / 删除确认', ids: ['E1', 'E1b', 'E2', 'E3'] },
      { id: 'META-CORE-EMPTY', label: '空态引导', ids: ['E4'] },
      { id: 'META-CORE-RESPONSIVE', label: '390 无溢出 + 五皮肤无硬编码色', ids: ['R1', 'T1'] },
    ];
    for (const item of coreItems) {
      const related = report.assertions.filter((item2) => item.ids.includes(item2.id));
      const failed = related.filter((item2) => !item2.passed);
      report.required.push({ key: item.id, label: item.label, ids: item.ids, passed: related.length === item.ids.length && failed.length === 0, failed: failed.map((item2) => item2.id) });
      record(item.id, `核心验收：${item.label}`, `全部 ${item.ids.length} 条子断言通过`, `${related.length - failed.length}/${item.ids.length}`, related.length === item.ids.length && failed.length === 0, `子断言=${item.ids.join(',')}；失败=${failed.map((item2) => item2.id).join(',') || '无'}`);
    }
    const executed = new Set(report.assertions.map((item) => item.id));
    const missing = PLAN.filter((item) => !executed.has(item.id));
    ok('META-PLAN', '断言清单全部执行', `${PLAN.length} 条计划断言都执行`, missing.length === 0, `缺失=${missing.map((item) => item.id).join(',') || '无'}`, '');
    const failed = report.assertions.filter((item) => !item.passed);
    report.summary = { planned: PLAN.length, total: report.assertions.length, passed: report.assertions.length - failed.length, failed: failed.length, failedIds: failed.map((item) => item.id), corePassed: report.required.filter((item) => item.passed).length, coreTotal: report.required.length };
    report.finishedAt = new Date().toISOString(); report.durationMs = Date.now() - startMs;
    if (report.status !== 'BLOCKED') report.status = failed.length === 0 ? 'PASS' : 'FAIL';
    report.verdict = report.status;
    fs.mkdirSync(path.dirname(outPath), { recursive: true });
    fs.writeFileSync(outPath, `${JSON.stringify(report, null, 2)}\n`, 'utf8');
    console.log(`\n${report.status}: ${report.summary.passed}/${report.summary.total} 断言通过；核心 ${report.summary.corePassed}/${report.summary.coreTotal}；明细 ${path.relative(repoRoot, outPath)}`);
    if (failed.length) console.log(`失败：${failed.map((item) => `${item.id} ${item.name}`).join(' ; ')}`);
    process.exitCode = report.status === 'PASS' ? 0 : 1;
  }
})();
