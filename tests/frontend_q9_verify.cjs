// Domain: 聊/知. Q9 首页 AI（学习总管）独立验收（headless + 生产构建 + 全 mock）。
// 运行：node tests/frontend_q9_verify.cjs <playwright 路径> [--out <json>] [--frontend <dir>]
//       node tests/frontend_q9_verify.cjs --list
// 约束：临时 preview 端口 + 全 mock；真实 /ask 有 409 守卫，本脚本按任务要求注入响应；不访问 8000。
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
const outPath = path.resolve(valueAfter('--out', path.join(shotsDir, 'q9-verify.json')));
const playwrightPath = args.find((arg, i) => !arg.startsWith('--') && args[i - 1] !== '--out' && args[i - 1] !== '--frontend') || 'playwright';
const listOnly = args.includes('--list');

const {
  PLAN, THEMES, SHOTS, hints, answer, degradedAnswer, subjects, categories, courses,
  stats, wordbookStats, points, documents, today, plan, quote, masteryMap, profile,
  quotePreferences, exportInfo, backups, health, sourceFileNames,
} = require('./q9_verify_data.cjs');
const sourceFilesToScan = sourceFileNames.map((file) => path.join(frontend, file));

if (listOnly) {
  console.log(`Q9 首页 AI — 独立验收清单（${PLAN.length} 条）`);
  for (const item of PLAN) console.log(`  [${item.id}] ${item.name}`);
  process.exit(0);
}

const startMs = Date.now();
const report = {
  task: 'Q9 首页 AI（学习总管）独立验收', script: 'tests/frontend_q9_verify.cjs', status: 'RUNNING',
  startedAt: new Date(startMs).toISOString(), finishedAt: null, durationMs: 0,
  environment: {}, plan: PLAN, assertions: [], screenshots: [], mock: {}, requests: {}, pageErrors: [], consoleErrors: [], fatal: null, required: [], summary: null,
};
const fmt = (value) => (typeof value === 'string' ? value : JSON.stringify(value));
function record(id, name, expected, actual, passed, evidence) {
  const entry = { id, name, expected: String(expected), actual: String(actual), passed: Boolean(passed), evidence: String(evidence ?? '').slice(0, 800), atMs: Date.now() - startMs };
  report.assertions.push(entry);
  console.log(`${entry.passed ? 'PASS' : 'FAIL'} [${id}] ${entry.name} | 期望: ${entry.expected} | 实际: ${entry.actual}`);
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

const state = { hintsEnabled: true, hintsMode: 'four', askMode: 'normal' };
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
      'src/components/assistant/AssistantAskPanel.tsx', 'src/components/assistant/AssistantHints.tsx',
      'src/utils/assistantView.ts', 'src/pages/SettingsPage.tsx', 'src/pages/LibraryPage.tsx',
      'src/components/quickAsk/QuickAskPanel.tsx', 'src/api/client/assistant.ts', 'src/api/types/assistant.ts',
    ].map((file) => path.join(frontend, file));
    const featureNewest = Math.max(...featureSourceFiles.filter((file) => fs.existsSync(file)).map((file) => fs.statSync(file).mtimeMs));
    const allSourceFiles = [...walkFiles(path.join(frontend, 'src')), path.join(frontend, 'index.html'),
      path.join(frontend, 'vite.config.ts'), path.join(frontend, 'tailwind.config.js'), path.join(frontend, 'postcss.config.js')]
      .filter((file) => fs.existsSync(file));
    const distMs = fs.existsSync(distIndex) ? fs.statSync(distIndex).mtimeMs : 0;
    const bundleFiles = fs.existsSync(path.join(frontend, 'dist/assets')) ? walkFiles(path.join(frontend, 'dist/assets')).filter((file) => file.endsWith('.js')) : [];
    const bundleText = bundleFiles.map((file) => fs.readFileSync(file, 'utf8')).join('\n');
    const markers = ['学习总管', '仅文字回答', '现在处理', 'AI 提醒'];
    const bundleHas = markers.every((marker) => bundleText.includes(marker));
    report.environment.distBuiltAt = distMs ? new Date(distMs).toISOString() : null;
    report.environment.featureSourceNewestAt = new Date(featureNewest).toISOString();
    ok('ENV1', PLAN[0].name, 'dist 不早于 Q9 源文件且 bundle 含使用串', Boolean(distMs) && distMs >= featureNewest && bundleHas,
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
      const bodyText = ['POST', 'PUT', 'PATCH'].includes(request.method()) ? request.postData() : null;
      let body = null; try { body = bodyText ? JSON.parse(bodyText) : null; } catch { body = null; }
      requests.push({ method: request.method(), url: `${endpoint}${url.search}`, body });
      const reply = (payload) => route.fulfill({ json: payload });
      if (endpoint === '/api/ai/assistant/settings') {
        if (request.method() === 'PUT') {
          state.hintsEnabled = Boolean(body?.ai_proactive_hints);
          return reply({ ai_proactive_hints: state.hintsEnabled });
        }
        return reply({ ai_proactive_hints: state.hintsEnabled });
      }
      if (endpoint === '/api/ai/assistant/hints') {
        return reply({ hints: state.hintsMode === 'none' ? [] : hints, ledger: { used: 1, limit: 3 } });
      }
      if (endpoint === '/api/ai/assistant/ask') {
        return reply(state.askMode === 'degraded' ? degradedAnswer : answer);
      }
      if (endpoint === '/api/notes') return reply({ items: [], total: 0, limit: 100, offset: 0 });
      if (endpoint === '/api/subjects') return reply(subjects);
      if (endpoint === '/api/categories/tree') return reply({ items: categories });
      if (endpoint === '/api/stats') return reply(stats);
      if (endpoint === '/api/wordbook/stats') return reply(wordbookStats);
      if (endpoint === '/api/knowledge-points') return reply(points);
      if (endpoint === '/api/courses') return reply(courses);
      if (endpoint === '/api/documents') return reply(documents);
      if (endpoint === '/api/today') return reply(today);
      if (endpoint === '/api/learning/plan') return reply(plan);
      if (endpoint === '/api/quotes/today') return reply(quote);
      if (endpoint === '/api/mastery/map') return reply(masteryMap);
      if (endpoint === '/api/review/subjects') return reply([]);
      if (endpoint === '/api/profile') return reply(profile);
      if (endpoint === '/api/quotes/preferences') return reply(quotePreferences);
      if (endpoint === '/api/data/export/info') return reply(exportInfo);
      if (endpoint === '/api/data/backups') return reply(backups);
      if (endpoint === '/api/health') return reply(health);
      return reply([]);
    });

    async function scrollTop() { await page.evaluate(() => window.scrollTo(0, 0)); await page.waitForTimeout(60); }
    async function screenshot(name) { const target = path.join(shotsDir, name); await scrollTop(); await page.screenshot({ path: target, fullPage: true }); report.screenshots.push({ name, path: path.relative(repoRoot, target), bytes: fs.statSync(target).size }); }
    async function gotoHome(theme = 'paper', askOpen = false) {
      await page.goto(`${base}/?theme=${theme}${askOpen ? '&ask=open' : ''}`);
      await page.waitForSelector('section[aria-labelledby="today-tasks-title"]');
      await page.waitForTimeout(500);
    }
    async function openAsk(theme = 'paper') {
      await gotoHome(theme, true);
      await page.waitForSelector('section[aria-label="问 AI"]', { timeout: 15000 });
      await page.waitForTimeout(250);
    }
    async function ask(question) {
      await page.getByLabel('向学习总管提问').fill(question);
      await page.getByRole('button', { name: '发送问题' }).click();
      await page.waitForFunction(() => !document.querySelector('[role="log"]')?.innerText.includes('正在整理你的学习事实'), null, { timeout: 15000 }).catch(() => {});
      await page.waitForTimeout(400);
    }
    const assistant = () => page.locator('section[aria-label="问 AI"]');

    // ================= A. ask 渲染 =================
    await openAsk('paper');
    await ask('今天该学什么');
    const askRequest = requests.filter((request) => request.url === '/api/ai/assistant/ask').pop();
    const katexCount = await assistant().locator('.katex').count();
    const assistantText = await assistant().innerText();
    ok('A1', PLAN[4].name, 'ask 以 surface=home + anchors={} 发出；回答渲染 Markdown（标题/加粗）与 KaTeX 公式', askRequest?.method === 'POST' && askRequest.body?.surface === 'home' && JSON.stringify(askRequest.body?.anchors ?? {}) === '{}' && katexCount >= 1 && assistantText.includes('先复习') && assistantText.includes('结论'), `surface=${askRequest?.body?.surface}，anchors=${JSON.stringify(askRequest?.body?.anchors)}，katex=${katexCount}`, snip(assistantText, 180));
    const citationInfo = await assistant().evaluate((section) => {
      const label = [...section.querySelectorAll('p')].find((item) => item.innerText.trim() === '依据');
      const list = label?.nextElementSibling;
      return [...(list?.querySelectorAll('a') ?? [])].map((anchor) => ({ href: anchor.getAttribute('href'), text: anchor.innerText.replace(/\s+/g, ' ').trim(), visible: Boolean(anchor.getClientRects().length) }));
    });
    const expectedCitations = ['/library/document/doc-1', '/practice?tab=review'];
    ok('A2', PLAN[5].name, 'citations 2 条都可点：资料→/library/document/doc-1、错题→/practice?tab=review', JSON.stringify(citationInfo.map((item) => item.href)) === JSON.stringify(expectedCitations) && citationInfo.every((item) => item.visible && item.text), citationInfo.map((item) => item.text).join(' | ') || '无', `hrefs=${citationInfo.map((item) => item.href).join(',')}`);
    await screenshot('q9-verify-answer.png');

    const actionLinks = await assistant().locator('a').evaluateAll((anchors) => anchors.map((anchor) => ({ href: anchor.getAttribute('href'), text: anchor.innerText.trim() })));
    const expectedActionPairs = [['去练极限', '/practice?tab=review'], ['重讲极限', '/knowledge?kp=p1'], ['生成笔记', '/notes/archive']];
    const actionCards = expectedActionPairs.map(([label]) => actionLinks.filter((link) => link.text === label));
    const actionCardsOk = actionCards.every((matches, index) => matches.length === 1 && matches[0].href === expectedActionPairs[index][1]);
    const actionMark = requests.length;
    await assistant().getByRole('link', { name: '生成笔记', exact: true }).click();
    await page.waitForURL(/\/notes\/archive/, { timeout: 15000 });
    await page.waitForTimeout(350);
    const afterClickWrites = requests.slice(actionMark).filter((request) => ['POST', 'PUT', 'PATCH', 'DELETE'].includes(request.method));
    ok('A3', PLAN[6].name, '恰好 3 张建议动作卡（去练/重讲/生成笔记）href 正确；点「生成笔记」只跳 /notes/archive，点击后 0 写请求', actionCardsOk && page.url().includes('/notes/archive') && afterClickWrites.length === 0, `actions=${actionCards.map((matches) => `${matches[0]?.text}→${matches[0]?.href}`).join(' ; ')}，url=${page.url()}，writes=${afterClickWrites.length}`, '点击只做站内跳转，写操作由目标页确认');

    // ================= D. degraded =================
    state.askMode = 'degraded';
    await openAsk('paper');
    await ask('今天该学什么');
    const degradedInfo = await assistant().evaluate((section) => {
      const status = [...section.querySelectorAll('[role="status"]')].find((item) => item.innerText.includes('仅文字回答'));
      const normal = section.querySelector('article p') ?? section;
      return status ? { text: status.innerText.replace(/\s+/g, ' ').trim(), className: status.className, color: getComputedStyle(status).color, normalColor: getComputedStyle(normal).color } : null;
    });
    ok('D1', PLAN[7].name, 'degraded 回答显示「仅文字回答」警示条，样式为 warning 色且非普通正文色；无引用/动作', degradedInfo?.text.includes('仅文字回答') && degradedInfo.className.includes('text-warning') && degradedInfo.color !== degradedInfo.normalColor && (await assistant().locator('a').count()) === 0, degradedInfo ? `text=${snip(degradedInfo.text, 100)}，color=${degradedInfo.color}，normal=${degradedInfo.normalColor}` : '未找到警示条', degradedInfo?.className ?? '');
    await screenshot('q9-verify-degraded.png');
    state.askMode = 'normal';

    // ================= H. hints =================
    await gotoHome('paper');
    const hintsSection = page.locator('section[aria-labelledby="assistant-hints-title"]');
    await hintsSection.waitFor({ timeout: 15000 });
    const hintRows = await hintsSection.locator('li').count();
    const hintText = await hintsSection.innerText();
    const todayTop = await page.locator('section[aria-labelledby="today-tasks-title"]').evaluate((el) => Math.round(el.getBoundingClientRect().top + window.scrollY));
    const hintsTop = await hintsSection.evaluate((el) => Math.round(el.getBoundingClientRect().top + window.scrollY));
    const hintActionLinks = await hintsSection.getByRole('link', { name: /现在处理/ }).count();
    const hintDismissButtons = await hintsSection.getByRole('button', { name: /稍后/ }).count();
    await screenshot('q9-verify-hints.png');
    const hintsRequestBefore = requests.filter((request) => request.url === '/api/ai/assistant/hints').length;
    await hintsSection.getByRole('button', { name: /稍后/ }).first().click(); await page.waitForTimeout(150);
    const hintRowsAfter = await hintsSection.locator('li').count();
    const hintTextAfter = await hintsSection.innerText();
    const hintsRequestAfter = requests.filter((request) => request.url === '/api/ai/assistant/hints').length;
    ok('H1', PLAN[8].name, '服务端 4 条被截为 3 条；标题「AI 提醒」、3 条各含现在处理+稍后；点稍后变 2 条且不再请求', hintRows === 3 && /3 条/.test(hintText) && hintActionLinks === 3 && hintDismissButtons === 3 && !hintText.includes('第 4 条不应出现') && hintsTop > todayTop && hintRowsAfter === 2 && /2 条/.test(hintTextAfter) && hintsRequestAfter === hintsRequestBefore, `rows=${hintRows}→${hintRowsAfter}，actions=${hintActionLinks}，dismiss=${hintDismissButtons}，Y=${todayTop}<${hintsTop}，hints 请求=${hintsRequestBefore}→${hintsRequestAfter}`, snip(hintText, 220));

    state.hintsMode = 'none';
    await gotoHome('paper');
    await page.waitForTimeout(350);
    const noHints = await page.evaluate(() => ({ sections: document.querySelectorAll('section[aria-labelledby="assistant-hints-title"]').length, text: document.querySelector('main')?.innerText.includes('AI 提醒') ?? false }));
    ok('H2', PLAN[9].name, 'hints 为空时整块不渲染、无「AI 提醒」占位', noHints.sections === 0 && noHints.text === false, `sections=${noHints.sections}，text=${noHints.text}`, 'hints 返回 []');
    state.hintsMode = 'four';

    // ================= S. 设置开关 =================
    state.hintsEnabled = true;
    await page.goto(`${base}/settings?theme=paper`);
    await page.waitForSelector('main h1');
    await page.waitForTimeout(500);
    const settingsCard = page.getByRole('heading', { name: 'AI 助手' }).locator('xpath=ancestor::div[contains(@class,"rounded-panel")][1]');
    const hintCheckbox = settingsCard.locator('input[type="checkbox"]');
    await page.waitForFunction(() => {
      const heading = [...document.querySelectorAll('h2')].find((item) => item.innerText.trim() === 'AI 助手');
      const card = heading?.closest('div[class*="rounded-panel"]');
      const checkbox = card?.querySelector('input[type="checkbox"]');
      return Boolean(checkbox && !checkbox.disabled);
    }, null, { timeout: 15000 });
    const checkedBefore = await hintCheckbox.isChecked();
    await hintCheckbox.click();
    await page.waitForTimeout(450);
    const putSettings = requests.filter((request) => request.url === '/api/ai/assistant/settings' && request.method === 'PUT').pop();
    const checkedAfter = await hintCheckbox.isChecked();
    await screenshot('q9-verify-settings.png');
    ok('S1', PLAN[10].name, '设置开关初始开启；关闭触发 PUT {ai_proactive_hints:false} 并持久化为未选', checkedBefore === true && putSettings?.body?.ai_proactive_hints === false && state.hintsEnabled === false && checkedAfter === false, `before=${checkedBefore}，PUT=${JSON.stringify(putSettings?.body)}，state=${state.hintsEnabled}，after=${checkedAfter}`, 'PUT /api/ai/assistant/settings');

    const disabledHomeMark = requests.length;
    await page.goto(`${base}/?theme=paper`);
    await page.waitForSelector('section[aria-labelledby="today-tasks-title"]');
    await page.waitForTimeout(650);
    const disabledHomeRequests = requests.slice(disabledHomeMark);
    const afterHome = disabledHomeRequests.filter((request) => request.url === '/api/ai/assistant/hints').length;
    const settingsRequested = disabledHomeRequests.some((request) => request.url === '/api/ai/assistant/settings');
    const disabledHints = await page.evaluate(() => ({ sections: document.querySelectorAll('section[aria-labelledby="assistant-hints-title"]').length, text: document.querySelector('main')?.innerText.includes('AI 提醒') ?? false }));
    ok('S2', PLAN[11].name, '关闭后回首页：仍读设置但没有 /hints 请求，提醒区不展示', state.hintsEnabled === false && settingsRequested && afterHome === 0 && disabledHints.sections === 0 && disabledHints.text === false, `hints请求=${afterHome}，settings读取=${settingsRequested}，sections=${disabledHints.sections}`, '关闭后零 /hints');

    // ================= R/T. 390 与五皮肤 =================
    state.hintsEnabled = true; state.hintsMode = 'four';
    await page.setViewportSize({ width: 390, height: 844 });
    await gotoHome('paper');
    const mobileHomeOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    await screenshot('q9-verify-390.png');
    await gotoHome('paper', true);
    await page.waitForSelector('section[aria-label="问 AI"]');
    const mobileAskOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    ok('R1', PLAN[12].name, '390px 首页与打开的问 AI 面板都无横向溢出', mobileHomeOverflow === false && mobileAskOverflow === false, `首页=${mobileHomeOverflow}，面板=${mobileAskOverflow}`, '390×844');

    await page.setViewportSize({ width: 1280, height: 1000 });
    const themeResults = []; const themeColors = {};
    for (const theme of THEMES) {
      await gotoHome(theme);
      const result = await page.evaluate(() => {
        const hints = document.querySelector('section[aria-labelledby="assistant-hints-title"]');
        const style = hints ? getComputedStyle(hints.querySelector('li')) : null;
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
    ok('T1', PLAN[13].name, '五皮肤 data-theme 生效、1280 无溢出；Q9 源码无硬编码色且计算色 ≥3 种签名', themesOk && colorMatches.length === 0 && signatures.size >= 3, `主题=${themeResults.map((item) => `${item.expected}:${item.overflow ? '溢出' : 'ok'}`).join(' | ')}；源码=${colorMatches.join(' ; ') || '无'}；签名=${signatures.size}`, [...signatures].join(' ; '));

    const shotChecks = SHOTS.map((name) => { const file = path.join(shotsDir, name); return { name, exists: fs.existsSync(file), bytes: fs.existsSync(file) ? fs.statSync(file).size : 0 }; });
    ok('F1', PLAN[14].name, '5 张截图都存在且 >5KB', shotChecks.every((item) => item.exists && item.bytes > 5000), shotChecks.map((item) => `${item.name}:${item.bytes}B`).join(' | '), shotsDir);

    ok('ENV3', PLAN[2].name, '外部请求 0', external.length === 0, `外部=${external.length}`, snip(external.join(' | ') || '无'));
    ok('ENV4', PLAN[3].name, 'pageerror=0 且 console error=0', report.pageErrors.length === 0 && report.consoleErrors.length === 0, `pageerror=${report.pageErrors.length}，console=${report.consoleErrors.length}`, snip([...report.pageErrors, ...report.consoleErrors].join(' | ') || '无'));
    report.requests = { total: requests.length, external: external.length, sample: requests.slice(0, 30) };
    report.mock = { hints: hints.length, capped: 3, answer: { citations: answer.citations.length, actions: answer.suggested_actions.length }, degraded: degradedAnswer.degraded, settingsToggle: { from: true, to: false } };
  } catch (error) {
    report.fatal = { message: String(error?.message ?? error), stack: String(error?.stack ?? '').slice(0, 2000) };
    if (!report.assertions.some((item) => item.id === 'META-FATAL')) record('META-FATAL', '验收全流程执行', '无异常中断', `中断：${report.fatal.message}`.slice(0, 260), false, report.fatal.stack.slice(0, 400));
  } finally {
    if (browser) { try { await browser.close(); } catch { /* ignore */ } }
    if (server?.httpServer) await new Promise((resolve) => server.httpServer.close(resolve));
    const coreItems = [
      { id: 'META-CORE-ASK', label: 'ask 渲染 Markdown/公式 + citations + 动作只跳转', ids: ['A1', 'A2', 'A3'] },
      { id: 'META-CORE-DEGRADED', label: 'degraded 文案与警示样式', ids: ['D1'] },
      { id: 'META-CORE-HINTS', label: '首页 ≤3 提醒：现在处理/稍后、无 hints 不占位', ids: ['H1', 'H2'] },
      { id: 'META-CORE-SETTINGS', label: '设置 PUT 持久化 + 关闭零 /hints', ids: ['S1', 'S2'] },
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
