// Domain: 知. Q10 热力图独立验收（headless + 生产构建 + 全 mock）。
// 运行：node tests/frontend_q10_verify.cjs <playwright 路径> [--out <json>] [--frontend <dir>]
//       node tests/frontend_q10_verify.cjs --list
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
const outPath = path.resolve(valueAfter('--out', path.join(shotsDir, 'q10-verify.json')));
const playwrightPath = args.find((arg, i) => !arg.startsWith('--') && args[i - 1] !== '--out' && args[i - 1] !== '--frontend') || 'playwright';
const listOnly = args.includes('--list');

const { PLAN, THEMES, SHOTS, overview, points, weak, weakEmpty, sourceFileNames } = require('./q10_verify_data.cjs');
const sourceFilesToScan = sourceFileNames.map((file) => path.join(frontend, file));

if (listOnly) {
  console.log(`Q10 热力图 — 独立验收清单（${PLAN.length} 条）`);
  for (const item of PLAN) console.log(`  [${item.id}] ${item.name}`);
  process.exit(0);
}

const startMs = Date.now();
const report = {
  task: 'Q10 热力图独立验收', script: 'tests/frontend_q10_verify.cjs', status: 'RUNNING',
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

const state = { weakMode: 'good' };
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
      'src/pages/KnowledgeHeatmapPage.tsx', 'src/components/heatmap/MasteryStackedRows.tsx',
      'src/components/heatmap/MasteryDots.tsx', 'src/components/heatmap/WeakPanel.tsx',
      'src/utils/masteryView.ts', 'src/api/client/knowledge.ts', 'src/api/types/knowledge.ts',
    ].map((file) => path.join(frontend, file));
    const allSourceFiles = [...walkFiles(path.join(frontend, 'src')), path.join(frontend, 'index.html'),
      path.join(frontend, 'vite.config.ts'), path.join(frontend, 'tailwind.config.js'), path.join(frontend, 'postcss.config.js')]
      .filter((file) => fs.existsSync(file));
    const featureNewest = Math.max(...featureSourceFiles.filter((file) => fs.existsSync(file)).map((file) => fs.statSync(file).mtimeMs));
    const distMs = fs.existsSync(distIndex) ? fs.statSync(distIndex).mtimeMs : 0;
    const bundleFiles = fs.existsSync(path.join(frontend, 'dist/assets')) ? walkFiles(path.join(frontend, 'dist/assets')).filter((file) => file.endsWith('.js')) : [];
    const bundleText = bundleFiles.map((file) => fs.readFileSync(file, 'utf8')).join('\n');
    const markers = ['下一步学这 5 个', '未接触', '薄弱项', '掌握热力图'];
    const bundleHas = markers.every((marker) => bundleText.includes(marker));
    report.environment.distBuiltAt = distMs ? new Date(distMs).toISOString() : null;
    report.environment.featureSourceNewestAt = new Date(featureNewest).toISOString();
    ok('ENV1', PLAN[0].name, 'dist 不早于 Q10 源文件且 bundle 含使用串', Boolean(distMs) && distMs >= featureNewest && bundleHas,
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
      requests.push({ method: request.method(), url: `${url.pathname}${url.search}` });
      const reply = (payload) => route.fulfill({ json: payload });
      const endpoint = url.pathname;
      if (endpoint === '/api/mastery/overview') return reply(overview);
      if (endpoint === '/api/mastery/weak') return reply(state.weakMode === 'empty' ? weakEmpty : weak);
      if (endpoint === '/api/knowledge-points') return reply(points);
      if (endpoint === '/api/health') return reply({ status: 'ok', version: 'Beta 1.22', llm_mode: 'fake' });
      return reply([]);
    });

    async function scrollTop() { await page.evaluate(() => window.scrollTo(0, 0)); await page.waitForTimeout(60); }
    async function screenshot(name) { const target = path.join(shotsDir, name); await scrollTop(); await page.screenshot({ path: target, fullPage: true }); report.screenshots.push({ name, path: path.relative(repoRoot, target), bytes: fs.statSync(target).size }); }
    async function gotoHeat(theme = 'paper') {
      await page.goto(`${base}/knowledge/heatmap?theme=${theme}`);
      await page.waitForSelector('section[aria-labelledby="mastery-total-title"]');
      await page.waitForSelector('section[aria-labelledby="mastery-weak-title"]');
      await page.waitForTimeout(400);
    }
    const subjectButton = (name) => page.getByRole('button', { name: new RegExp(`「${name}」的掌握分布`) }).first();
    const subjectRow = (name) => subjectButton(name).locator('xpath=ancestor::li[1]');

    // ================= 初始加载 =================
    await gotoHeat('paper');
    await screenshot('q10-verify-overview.png');

    // S1：四段比例 50/30/10/10
    const stack = await subjectButton('测试甲').evaluate((button) => {
      const bars = [...button.querySelectorAll('span')].filter((span) => span.children.length === 4 && [...span.children].every((child) => child.style.width));
      const bar = bars[0] ?? null;
      return { widths: bar ? [...bar.children].map((child) => child.style.width) : null, text: button.innerText.replace(/\s+/g, ' ').trim() };
    });
    ok('S1', PLAN[4].name, '四段宽度 50% / 30% / 10% / 10%，标签比例与计数一致', JSON.stringify(stack.widths) === JSON.stringify(['50%', '30%', '10%', '10%'])
      && stack.text.includes('已掌握 2') && stack.text.includes('未接触 5（50%）') && stack.text.includes('初步 3（30%）') && stack.text.includes('掌握 1（10%）') && stack.text.includes('熟练 1（10%）'),
      `widths=${JSON.stringify(stack.widths)}，text=${snip(stack.text, 180)}`, 'counts 5/3/1/1, total 10');

    // S2：点阵只应含近 14 天变化（p1/p2）；p3/p4/p5 是 30/40/60 天前学过的点
    await subjectButton('测试甲').click(); await page.waitForTimeout(160);
    const dotList = subjectRow('测试甲').locator('ul[aria-label="近期有变化的知识点"]');
    const dotHrefs = await dotList.locator('a').evaluateAll((anchors) => anchors.map((anchor) => anchor.getAttribute('href')));
    const dotNames = await dotList.locator('a').evaluateAll((anchors) => anchors.map((anchor) => anchor.innerText.trim()));
    const dotCaption = await subjectRow('测试甲').locator('p').first().innerText();
    ok('S2', PLAN[5].name, '近 14 天点阵只含 p1/p2；30/40/60 天前的已学点不得混入', dotHrefs.length === 2
      && dotHrefs.includes('/knowledge?kp=p1') && dotHrefs.includes('/knowledge?kp=p2')
      && !dotHrefs.some((href) => /kp=p3|kp=p4|kp=p5/.test(href)),
      `links=${dotHrefs.length}（${dotNames.join('、')}），caption=${snip(dotCaption, 80)}`, 'changed 列表与 others 折叠区已分离');

    // S4：其他已学独立折叠区（默认收起、独立 aria 标签、灰底、展开 3 条、再收起）
    const othersButton = subjectRow('测试甲').getByRole('button', { name: /其他已学 3 个/ });
    const othersCollapsed = await othersButton.getAttribute('aria-expanded');
    const othersListBefore = await subjectRow('测试甲').locator('ul[aria-label^="其他已学"]').count();
    await othersButton.click(); await page.waitForTimeout(140);
    const othersOpen = await othersButton.getAttribute('aria-expanded');
    const othersHrefs = await subjectRow('测试甲').locator('ul[aria-label^="其他已学"] a').evaluateAll((anchors) => anchors.map((anchor) => anchor.getAttribute('href')));
    const othersBg = await subjectRow('测试甲').locator('ul[aria-label^="其他已学"] a').first().evaluate((el) => getComputedStyle(el).backgroundColor);
    await othersButton.click(); await page.waitForTimeout(120);
    const othersListAfter = await subjectRow('测试甲').locator('ul[aria-label^="其他已学"]').count();
    ok('S4', PLAN[14].name, '其他已学独立折叠区默认收起、独立 aria 标签、灰底；展开正好 p3/p4/p5 三条，再收起消失', othersCollapsed === 'false' && othersListBefore === 0 && othersOpen === 'true' && JSON.stringify(othersHrefs) === JSON.stringify(['/knowledge?kp=p3', '/knowledge?kp=p4', '/knowledge?kp=p5']) && othersBg !== 'rgba(0, 0, 0, 0)' && othersListAfter === 0, `aria=${othersCollapsed}→${othersOpen}，hrefs=${othersHrefs.join(',')}，bg=${othersBg}，收起后=${othersListAfter}`, 'aria-label="其他已学（近 14 天无变化）的知识点"');

    // S3：未接触折叠（5 个）与 70 个 ≤60 标注
    const rowA = subjectRow('测试甲');
    const untouchedButtonA = rowA.getByRole('button', { name: /5 个未接触/ });
    const untouchedVisibleBefore = await rowA.locator('ul[aria-label="未接触的知识点"]').count();
    await untouchedButtonA.click(); await page.waitForTimeout(120);
    const untouchedA = await rowA.locator('ul[aria-label="未接触的知识点"] a').count();
    await screenshot('q10-verify-stacked.png');
    const rowFold = subjectRow('折叠科');
    await subjectButton('折叠科').click(); await page.waitForTimeout(150);
    await rowFold.getByRole('button', { name: /70 个未接触/ }).click(); await page.waitForTimeout(150);
    const foldFirst = await rowFold.locator('ul[aria-label="未接触的知识点"] a').count();
    const foldNote = await rowFold.innerText();
    const moreButton = rowFold.getByRole('button', { name: /再看 10 个/ });
    const moreCount = await moreButton.count();
    await moreButton.click(); await page.waitForTimeout(150);
    const foldSecond = await rowFold.locator('ul[aria-label="未接触的知识点"] a').count();
    ok('S3', PLAN[6].name, '未接触默认折叠；5 个可直接展开；70 个首屏 60 条并标注「还有 10 个」，再看一次后全出', untouchedVisibleBefore === 0 && untouchedA === 5 && foldFirst === 60 && /仅展示前 60 个（还有 10 个）/.test(foldNote) && moreCount === 1 && foldSecond === 70, `before=${untouchedVisibleBefore}，A=${untouchedA}，70首屏=${foldFirst}，再看=${foldSecond}，note=${/仅展示前 60 个（还有 10 个）/.test(foldNote)}`, snip(foldNote, 200));

    // N1：下一步恰好 5 条且每条可点
    const nextItems = page.locator('section[aria-labelledby="mastery-next-title"] ol > li');
    const nextCount = await nextItems.count();
    const nextLinks = await nextItems.locator('a').evaluateAll((anchors) => anchors.map((anchor) => ({ href: anchor.getAttribute('href'), text: anchor.innerText.trim(), height: Math.round(anchor.getBoundingClientRect().height) })));
    const nextText = await page.locator('section[aria-labelledby="mastery-next-title"]').innerText();
    ok('N1', PLAN[7].name, '下一步恰好 5 条；每条 1 个 /knowledge?kp= 动作链接且可点', nextCount === 5 && nextLinks.length === 5 && nextLinks.every((link) => link.href?.startsWith('/knowledge?kp=') && link.text.includes('开始') && link.height >= 30) && nextText.includes('极限-变化点') && nextText.includes('导数-变化点') && nextText.includes('未接触1'), `count=${nextCount}，links=${JSON.stringify(nextLinks.slice(0, 3))}`, snip(nextText, 200));

    // W1：弱项每学科 ≤3，含档位/错题/错因/两个动作
    const weakGroups = page.locator('section[aria-label$="的薄弱项"]');
    const weakGroupCount = await weakGroups.count();
    const firstGroup = page.locator('section[aria-label="测试甲的薄弱项"]');
    const firstItems = await firstGroup.locator('li').count();
    const firstHeader = await firstGroup.locator('header').innerText();
    const firstText = await firstGroup.locator('li').first().innerText();
    const firstActions = await firstGroup.locator('li').first().locator('a').evaluateAll((anchors) => anchors.map((anchor) => anchor.innerText.trim()));
    const secondItems = await page.locator('section[aria-label="薄弱乙的薄弱项"] li').count();
    ok('W1', PLAN[8].name, '两个学科组分别 3/2 条（≤3）；首条含档位「能独立做」、错题 7、错因摘要与「去练/重讲」两动作', weakGroupCount === 2 && firstItems === 3 && secondItems === 2 && /共 5 个薄弱 · 只列前 3 个/.test(firstHeader) && firstText.includes('能独立做') && firstText.includes('错题 7') && firstText.includes('概念混淆') && firstActions.length === 2 && firstActions.includes('去练') && firstActions.includes('重讲'), `groups=${weakGroupCount}，items=${firstItems}/${secondItems}，actions=${firstActions.join('/')}`, snip(firstText, 220));
    await screenshot('q10-verify-weak.png');

    // W2：无真薄弱空态
    state.weakMode = 'empty';
    await page.reload(); await page.waitForSelector('section[aria-labelledby="mastery-weak-title"]'); await page.waitForTimeout(350);
    const weakEmptyInfo = await page.evaluate(() => {
      const section = document.querySelector('section[aria-labelledby="mastery-weak-title"]');
      return { text: section?.innerText ?? '', links: [...(section?.querySelectorAll('a') ?? [])].map((anchor) => ({ href: anchor.getAttribute('href'), text: anchor.innerText.trim() })) };
    });
    ok('W2', PLAN[9].name, '空态标题「暂无薄弱项」、提示 70 个未接触、给「去复习错题」入口', weakEmptyInfo.text.includes('暂无薄弱项') && weakEmptyInfo.text.includes('还有 70 个没接触') && weakEmptyInfo.links.some((link) => link.text.includes('去复习错题') && link.href === '/practice?tab=review'), snip(weakEmptyInfo.text, 200), JSON.stringify(weakEmptyInfo.links));
    await screenshot('q10-verify-empty-weak.png');

    // X1：NaN 绝迹（mastered=null 应显示 0）
    const noNan = await page.evaluate(() => {
      const totals = {};
      document.querySelectorAll('section[aria-labelledby="mastery-total-title"] dt').forEach((dt) => { totals[dt.innerText.trim()] = dt.nextElementSibling?.innerText.trim() ?? ''; });
      return { totals, text: document.querySelector('main')?.innerText ?? '' };
    });
    ok('X1', PLAN[10].name, '页面无 NaN/undefined；mastered=null 显示 0，总计知识点 80/待学 70', !/NaN|undefined/.test(noNan.text) && noNan.totals['已掌握'] === '0' && noNan.totals['知识点'] === '80' && noNan.totals['待学'] === '70', JSON.stringify(noNan.totals), 'summary.mastered=null → Number.isFinite 兜底 0');

    // M1：390
    await page.setViewportSize({ width: 390, height: 844 });
    await gotoHeat('paper');
    const mobileOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    ok('M1', PLAN[11].name, '390px 无横向溢出', mobileOverflow === false, `overflow=${mobileOverflow}`, '390×844');
    await screenshot('q10-verify-390.png');

    // T1：五皮肤 + 无硬编码色
    await page.setViewportSize({ width: 1280, height: 1000 });
    const themeResults = []; const themeColors = {};
    for (const theme of THEMES) {
      await gotoHeat(theme);
      const result = await page.evaluate(() => {
        const section = document.querySelector('section[aria-labelledby="mastery-total-title"]');
        const style = section ? getComputedStyle(section) : null;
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
    ok('T1', PLAN[12].name, '五皮肤 data-theme 生效、1280 无溢出；Q10 源码无硬编码色且计算色 ≥3 种签名', themesOk && colorMatches.length === 0 && signatures.size >= 3, `主题=${themeResults.map((item) => `${item.expected}:${item.overflow ? '溢出' : 'ok'}`).join(' | ')}；源码=${colorMatches.join(' ; ') || '无'}；签名=${signatures.size}`, [...signatures].join(' ; '));

    const shotChecks = SHOTS.map((name) => { const file = path.join(shotsDir, name); return { name, exists: fs.existsSync(file), bytes: fs.existsSync(file) ? fs.statSync(file).size : 0 }; });
    ok('F1', PLAN[13].name, '5 张截图都存在且 >5KB', shotChecks.every((item) => item.exists && item.bytes > 5000), shotChecks.map((item) => `${item.name}:${item.bytes}B`).join(' | '), shotsDir);

    ok('ENV3', PLAN[2].name, '外部请求 0', external.length === 0, `外部=${external.length}`, snip(external.join(' | ') || '无'));
    ok('ENV4', PLAN[3].name, 'pageerror=0 且 console error=0', report.pageErrors.length === 0 && report.consoleErrors.length === 0, `pageerror=${report.pageErrors.length}，console=${report.consoleErrors.length}`, snip([...report.pageErrors, ...report.consoleErrors].join(' | ') || '无'));
    report.requests = { total: requests.length, external: external.length, sample: requests.slice(0, 20) };
    report.mock = { overview, weakGroups: weak.groups.map((group) => ({ subject: group.subject_name, total: group.total_weak, items: group.items.length })), weakEmpty: true, points: points.length };
  } catch (error) {
    report.fatal = { message: String(error?.message ?? error), stack: String(error?.stack ?? '').slice(0, 2000) };
    if (!report.assertions.some((item) => item.id === 'META-FATAL')) record('META-FATAL', '验收全流程执行', '无异常中断', `中断：${report.fatal.message}`.slice(0, 260), false, report.fatal.stack.slice(0, 400));
  } finally {
    if (browser) { try { await browser.close(); } catch { /* ignore */ } }
    if (server?.httpServer) await new Promise((resolve) => server.httpServer.close(resolve));
    const coreItems = [
      { id: 'META-CORE-STACK', label: '堆叠条四段 50/30/10/10', ids: ['S1'] },
      { id: 'META-CORE-DOTS', label: '点阵只含近14天变化、其他已学独立折叠、未接触折叠≤60', ids: ['S2', 'S3', 'S4'] },
      { id: 'META-CORE-WEAK', label: '弱项每学科≤3 与空态', ids: ['W1', 'W2'] },
      { id: 'META-CORE-NEXT', label: '下一步恰好 5 条可点', ids: ['N1'] },
      { id: 'META-CORE-DATA', label: 'NaN 绝迹、390 无溢出、五皮肤无硬编码色', ids: ['X1', 'M1', 'T1'] },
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
