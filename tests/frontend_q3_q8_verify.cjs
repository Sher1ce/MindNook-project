// Domain: 资/知. Q3 详情 + 三层分组 + Q8 视觉的独立验收（headless + 生产构建 + 全 mock）。
//
// 为什么用 headless：详情页净化↔原文、分段折叠、删除确认；资料库课程层与 /scopes 回退；
// Q8 的 60/40 行高、色调、缩进与 sticky——全是渲染/交互事实，需要截图与计算样式证据。
//
// 运行：node tests/frontend_q3_q8_verify.cjs <playwright 路径> [--out <json>] [--frontend <dir>]
//       node tests/frontend_q3_q8_verify.cjs --list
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
const outPath = path.resolve(valueAfter('--out', path.join(shotsDir, 'q3-q8-verify.json')));
const playwrightPath = args.find((arg, i) => !arg.startsWith('--') && args[i - 1] !== '--out' && args[i - 1] !== '--frontend') || 'playwright';
const listOnly = args.includes('--list');

const {
  PLAN, THEMES, SHOTS, hoursAgo, detailDoc, detailContent, libSubjects, libCategories, libDocuments,
  libCourses, scopesGood, archiveSubjects, archiveCategories, archiveCourses, masteryMap, reviewDue,
  knowledgePoints, stats, wordbookStats, todaySummary, plan, quote, sourceFileNames,
} = require('./q3_q8_verify_data.cjs');
const sourceFilesToScan = sourceFileNames.map((file) => path.join(frontend, file));

if (listOnly) {
  console.log(`Q3 详情 + 三层分组 + Q8 视觉 — 独立验收清单（${PLAN.length} 条）`);
  for (const item of PLAN) console.log(`  [${item.id}] ${item.name}`);
  process.exit(0);
}

const startMs = Date.now();
const report = {
  task: 'Q3 详情 + 资料库三层分组 + Q8 视觉独立验收', script: 'tests/frontend_q3_q8_verify.cjs',
  status: 'RUNNING', startedAt: new Date(startMs).toISOString(), finishedAt: null, durationMs: 0,
  environment: {}, plan: PLAN, assertions: [], screenshots: [], mock: {},
  requests: {}, pageErrors: [], consoleErrors: [], fatal: null, required: [], summary: null,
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

const state = { fixture: 'detail', scopeMode: 'good' };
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
      'src/pages/DocumentDetailPage.tsx', 'src/pages/LibraryPage.tsx', 'src/pages/SubjectsPage.tsx',
      'src/components/library/DocumentGroupList.tsx', 'src/components/library/DocumentHealth.tsx',
      'src/components/library/DocumentContent.tsx', 'src/components/subject/SubjectArchiveList.tsx',
      'src/utils/documentGroups.ts', 'src/utils/documentHealth.ts', 'src/hooks/useDocumentGrouping.ts',
      'src/api/client/documents.ts', 'src/api/types/document.ts',
    ].map((file) => path.join(frontend, file));
    const allSourceFiles = [...walkFiles(path.join(frontend, 'src')), path.join(frontend, 'index.html'),
      path.join(frontend, 'vite.config.ts'), path.join(frontend, 'tailwind.config.js'), path.join(frontend, 'postcss.config.js')]
      .filter((file) => fs.existsSync(file));
    const featureNewest = Math.max(...featureSourceFiles.filter((file) => fs.existsSync(file)).map((file) => fs.statSync(file).mtimeMs));
    const allNewest = Math.max(...allSourceFiles.map((file) => fs.statSync(file).mtimeMs));
    const distMs = fs.existsSync(distIndex) ? fs.statSync(distIndex).mtimeMs : 0;
    const bundleFiles = fs.existsSync(path.join(frontend, 'dist/assets')) ? walkFiles(path.join(frontend, 'dist/assets')).filter((f) => f.endsWith('.js')) : [];
    const bundleText = bundleFiles.map((file) => fs.readFileSync(file, 'utf8')).join('\n');
    const markers = ['净化后', '⟦?⟧', '清洗统计', '学科分组列表'];
    const bundleHas = markers.every((marker) => bundleText.includes(marker));
    report.environment.distBuiltAt = distMs ? new Date(distMs).toISOString() : null;
    report.environment.featureSourceNewestAt = new Date(featureNewest).toISOString();
    report.environment.allSourceNewestAt = new Date(allNewest).toISOString();
    ok('ENV1', PLAN[0].name, 'dist 不早于 Q3/Q8 交付源文件且 bundle 含组件标记', Boolean(distMs) && distMs >= featureNewest && bundleHas,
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
    await context.addInitScript(() => { try { localStorage.setItem('onboarding_done', 'true'); localStorage.setItem('ai-learner.library-tree-collapsed.v1', '0'); } catch { /* ignore */ } });
    const page = await context.newPage();
    page.setDefaultTimeout(20000);
    const requests = []; const external = [];
    page.on('pageerror', (error) => report.pageErrors.push(error.message));
    page.on('console', (message) => { if (message.type() === 'error') report.consoleErrors.push(message.text()); });

    await context.route('**/*', async (route) => {
      const request = route.request(); const method = request.method(); const url = new URL(request.url());
      if (url.origin !== base) { external.push(url.href); return route.abort(); }
      if (!url.pathname.startsWith('/api/')) return route.continue();
      requests.push({ method, url: `${url.pathname}${url.search}` });
      const endpoint = url.pathname; const reply = (payload) => route.fulfill({ json: payload });
      const archive = state.fixture === 'archive';
      if (endpoint === '/api/documents/scopes') {
        if (state.scopeMode === '400') return route.fulfill({ status: 400, json: { detail: 'scopes unavailable' } });
        return reply(state.scopeMode === 'empty' ? [] : scopesGood);
      }
      const contentMatch = endpoint.match(/^\/api\/documents\/([^/]+)\/content$/);
      if (contentMatch) return reply(detailContent);
      const detailMatch = endpoint.match(/^\/api\/documents\/([^/]+)$/);
      if (detailMatch) {
        const id = decodeURIComponent(detailMatch[1]);
        if (id === 'doc-1') return reply(detailDoc);
        const doc = libDocuments.find((item) => item.id === id);
        return doc ? reply({ ...doc, preview: '', clean_stats: null, has_clean: false }) : route.fulfill({ status: 404, json: { detail: '资料不存在' } });
      }
      if (endpoint === '/api/subjects') return reply(archive ? archiveSubjects : libSubjects);
      if (endpoint === '/api/categories/tree') return reply({ items: archive ? archiveCategories : libCategories });
      if (endpoint === '/api/courses') return reply(archive ? archiveCourses : libCourses);
      if (endpoint === '/api/mastery/map') return reply(archive ? masteryMap : { subjects: [], points: [], weak: [], summary: { total: 0, mastered: 0, learning: 0, untouched: 0, accuracy_7d: null } });
      if (endpoint === '/api/review/subjects') return reply(archive ? reviewDue : []);
      if (endpoint === '/api/knowledge-points') return reply(knowledgePoints);
      if (endpoint === '/api/documents') return reply(archive || url.searchParams.get('subject_id') === 'none' ? [] : libDocuments);
      if (endpoint === '/api/stats') return reply(stats);
      if (endpoint === '/api/wordbook/stats') return reply(wordbookStats);
      if (endpoint === '/api/today') return reply(todaySummary);
      if (endpoint === '/api/learning/plan') return reply(plan);
      if (endpoint === '/api/quotes/today') return reply(quote);
      if (endpoint === '/api/health') return reply({ status: 'ok', version: 'Beta 1.22', llm_mode: 'fake' });
      return reply([]);
    });

    async function scrollTop() { await page.evaluate(() => window.scrollTo(0, 0)); await page.waitForTimeout(60); }
    async function screenshot(name) { const target = path.join(shotsDir, name); await scrollTop(); await page.screenshot({ path: target, fullPage: true }); report.screenshots.push({ name, path: path.relative(repoRoot, target), bytes: fs.statSync(target).size }); }
    async function gotoDetail() {
      state.fixture = 'detail';
      await page.goto(`${base}/library/document/doc-1`);
      await page.waitForFunction(() => (document.querySelector('main h1')?.innerText || '').includes('第1讲 极限（一）'));
      await page.waitForSelector('section[aria-labelledby="health-base-title"]');
      await page.waitForSelector('section[aria-labelledby="content-title"]');
      await page.waitForTimeout(300);
    }
    async function gotoLibrary(theme = 'paper') {
      state.fixture = 'library';
      await page.goto(`${base}/library?theme=${theme}`);
      await page.waitForSelector('ul[aria-label="资料分组列表"]');
      await page.waitForSelector('section[aria-label="资料筛选"]');
      await page.waitForTimeout(850);
    }
    async function gotoArchive(theme = 'paper') {
      state.fixture = 'archive';
      await page.goto(`${base}/subjects?theme=${theme}`);
      await page.waitForSelector('button[data-group-toggle]');
      await page.waitForSelector('li[data-subject="s-calc"]');
      await page.waitForTimeout(500);
    }
    const main = () => page.locator('main');
    const detailSections = () => page.locator('main section[aria-labelledby]');
    const courseHeaderButtons = () => page.locator('button[aria-label*="课程「"]');

    // ================= A. Q3 详情 =================
    await gotoDetail();
    const headerInfo = await page.evaluate(() => {
      const header = document.querySelector('main header');
      const primary = document.querySelectorAll('[data-page-primary]');
      return {
        h1: document.querySelector('main h1')?.innerText.trim() ?? null,
        text: header?.innerText.replace(/\s+/g, ' ').trim() ?? '',
        primaryCount: primary.length,
        primaryText: primary[0]?.innerText.replace(/\s+/g, ' ').trim() ?? '',
      };
    });
    ok('A1', PLAN[4].name, 'h1=资料标题；页头含职责句；唯一主行动「重新解析」', headerInfo.h1 === '第1讲 极限（一）' && headerInfo.text.includes('确认这份资料能不能用、怎么修') && headerInfo.primaryCount === 1 && headerInfo.primaryText.includes('重新解析'), `h1=${headerInfo.h1}，primary=${headerInfo.primaryCount}/${snip(headerInfo.primaryText)}，header=${snip(headerInfo.text, 160)}`, 'PageHeader data-page-primary');

    const health = await page.evaluate(() => [...document.querySelectorAll('main section[aria-labelledby]')].map((section) => ({
      id: section.getAttribute('aria-labelledby'), title: section.querySelector('h2')?.innerText.trim() ?? '',
    })));
    const healthTitles = Object.fromEntries(health.map((item) => [item.id, item.title]));
    ok('A2', PLAN[5].name, '体检三块：基础 / 清洗统计 / 异常提示', healthTitles['health-base-title'] === '基础' && healthTitles['health-clean-title'] === '清洗统计' && healthTitles['health-issues-title'] === '异常提示', JSON.stringify(healthTitles), health.map((item) => item.id).join(' | '));

    const cleanInfo = await page.evaluate(() => {
      const section = document.querySelector('section[aria-labelledby="health-clean-title"]');
      const metrics = {};
      section?.querySelectorAll('dt').forEach((dt) => { metrics[dt.innerText.trim()] = dt.nextElementSibling?.innerText.trim() ?? ''; });
      return { metrics, text: section?.innerText.replace(/\s+/g, ' ') ?? '', issues: document.querySelector('section[aria-labelledby="health-issues-title"]')?.innerText ?? '' };
    });
    const expectedMetrics = { '删除 emoji': '3', '删除装饰/颜文字': '2', '去页眉页脚': '1', '未识别字形': '25' };
    ok('A3', PLAN[6].name, '清洗统计 3/2/1/25、共删 6 处、500→470；异常含 OCR 不确定较多', JSON.stringify(cleanInfo.metrics) === JSON.stringify(expectedMetrics) && cleanInfo.text.includes('共删除 6 处装饰') && cleanInfo.text.includes('500 → 470') && cleanInfo.issues.includes('OCR 不确定较多') && cleanInfo.issues.includes('25 处未识别字形'), JSON.stringify(cleanInfo.metrics), snip(cleanInfo.issues, 220));
    const posButton = page.getByRole('button', { name: /查看 2 处未识别字形位置/ });
    await posButton.click(); await page.waitForTimeout(100);
    const posItems = await page.locator('section[aria-labelledby="health-clean-title"] li').count();
    ok('A3b', '未识别字形位置可展开（2 处）', '2 条位置明细', posItems === 2 && (await page.locator('section[aria-labelledby="health-clean-title"] li').first().innerText()).includes('第 1 页'), `li=${posItems}`, '点击位置按钮');

    const contentSection = page.locator('section[aria-labelledby="content-title"]');
    const tabClean = page.getByRole('tab', { name: '净化后' });
    const cleanCount = async () => (await contentSection.innerText()).split('净化第').length - 1;
    const initialBlocks = await cleanCount();
    const moreButton = contentSection.getByRole('button', { name: /展开更多/ });
    const hasMore = await moreButton.count();
    await moreButton.click(); await page.waitForTimeout(100);
    const afterExpand = await cleanCount();
    const collapseVisible = await contentSection.getByRole('button', { name: '收起' }).count();
    await contentSection.getByRole('button', { name: '收起' }).click(); await page.waitForTimeout(100);
    const afterCollapse = await cleanCount();
    ok('A4', PLAN[7].name, '净化正文默认 8 段，剩余 1 段可展开；再收起回到 8 段', (await tabClean.getAttribute('aria-selected')) === 'true' && initialBlocks === 8 && hasMore === 1 && afterExpand === 9 && collapseVisible === 1 && afterCollapse === 8, `初始=${initialBlocks}，展开=${afterExpand}，收起=${afterCollapse}，more=${hasMore}`, 'DEFAULT_VISIBLE_BLOCKS=8');

    await page.getByRole('tab', { name: '原文' }).click(); await page.waitForTimeout(120);
    const rawInfo = await page.evaluate(() => ({
      tab: document.querySelector('[role="tab"][aria-selected="true"]')?.textContent?.trim(),
      marks: [...document.querySelectorAll('mark[title*="未识别字形"]')].length,
      text: document.querySelector('section[aria-labelledby="content-title"]')?.innerText ?? '',
      hint: document.querySelector('section[aria-labelledby="content-title"]')?.innerText ?? '',
    }));
    ok('A5', PLAN[8].name, '切到原文：⟦?⟧ 渲染为 2 处高亮 mark，提示未识别字形数', rawInfo.tab === '原文' && rawInfo.marks === 2 && rawInfo.text.includes('原文第 1 段') && rawInfo.text.includes('⟦?⟧') && /2 处 ⟦\?⟧/.test(rawInfo.hint), `tab=${rawInfo.tab}，marks=${rawInfo.marks}`, snip(rawInfo.text, 220));
    await screenshot('q3-q8-detail-original.png');
    await tabClean.click(); await page.waitForTimeout(80);
    await screenshot('q3-q8-detail-health.png');

    await page.locator('main details summary').filter({ hasText: '修复与整理' }).click(); await page.waitForTimeout(100);
    await page.locator('main details').getByRole('button', { name: '删除资料' }).click(); await page.waitForTimeout(150);
    const deleteDialog = page.locator('dialog[open]');
    const deleteHeading = await deleteDialog.getByRole('heading').innerText();
    const deleteText = await deleteDialog.innerText();
    const confirmCount = await deleteDialog.getByRole('button', { name: '确认删除', exact: true }).count();
    await deleteDialog.getByRole('button', { name: '取消', exact: true }).click(); await page.waitForTimeout(150);
    const destructive = requests.filter((r) => r.method === 'DELETE');
    ok('A6', PLAN[9].name, '删除二次确认：标题「删除资料」、含标题与不可撤销、确认按钮存在；取消后不写库', deleteHeading.includes('删除资料') && deleteText.includes('第1讲 极限（一）') && deleteText.includes('无法撤销') && confirmCount === 1 && (await page.locator('dialog[open]').count()) === 0 && destructive.length === 0, `heading=${deleteHeading}，confirm=${confirmCount}，关闭=${(await page.locator('dialog[open]').count()) === 0}，DELETE=${destructive.length}`, snip(deleteText, 200));

    // ================= B. 三层分组 + /scopes 回退 =================
    await gotoLibrary('paper');
    const courseLayer = await page.evaluate(() => [...document.querySelectorAll('button[aria-label*="课程「"]')].map((button) => button.getAttribute('aria-label')));
    const mathText = await page.locator('ul[aria-label="资料分组列表"] > li').filter({ hasText: '高等数学' }).innerText();
    const scopeRequests = requests.filter((r) => r.url.startsWith('/api/documents/scopes'));
    ok('B1', PLAN[10].name, '有可信 scopes 时显示 2 个课程组头；数学组「2 门课程 · 3 个讲次」', courseLayer.length === 2 && courseLayer.some((label) => label.includes('极限基础课')) && courseLayer.some((label) => label.includes('导数进阶课')) && /2 门课程 · 3 个讲次/.test(mathText) && scopeRequests.length > 0, `headers=${courseLayer.join(' | ')}，math=${snip(mathText, 160)}`, `scopes 请求=${scopeRequests.length}`);

    const beforeExpand = await page.evaluate(() => ({
      doc1: document.querySelectorAll('a[href="/library/document/doc-1"]').length,
      doc4Visible: Boolean(document.querySelector('a[href="/library/document/doc-4"]')?.getClientRects().length),
      mathCourses: 2,
    }));
    ok('B2', PLAN[11].name, '低置信 doc-4 不进可信课程层：课程未展开时 doc-1 不在 DOM，doc-4 直接显示', beforeExpand.doc1 === 0 && beforeExpand.doc4Visible, `doc1=${beforeExpand.doc1}，doc4 可见=${beforeExpand.doc4Visible}`, 'doc-4 scope confidence=0.3/ambiguous');

    await page.getByRole('button', { name: '展开课程「极限基础课」' }).click(); await page.waitForTimeout(150);
    await page.getByRole('button', { name: '展开「第 1 讲 极限」' }).click(); await page.waitForTimeout(150);
    const courseBox = await page.evaluate(() => {
      const header = document.querySelector('button[aria-label*="课程「极限基础课」"]');
      const box = header?.parentElement?.parentElement ?? null;
      const one = document.querySelector('a[href="/library/document/doc-1"]');
      const four = document.querySelector('a[href="/library/document/doc-4"]');
      return { inside1: Boolean(box && one && box.contains(one)), inside4: Boolean(box && four && box.contains(four)), doc2: Boolean(document.querySelector('a[href="/library/document/doc-2"]')) };
    });
    ok('B3', PLAN[12].name, '展开课程 → 讲次（同讲 2 份）→ doc-1/doc-2 在课程容器内；doc-4 仍在容器外', courseBox.inside1 && courseBox.doc2 && !courseBox.inside4, `inside1=${courseBox.inside1}，doc2=${courseBox.doc2}，inside4=${courseBox.inside4}`, '课程 → 讲次 → 资料');
    await screenshot('q3-q8-grouping-courses.png');

    state.scopeMode = '400'; await page.reload(); await page.waitForSelector('section[aria-label="资料筛选"]'); await page.waitForTimeout(850);
    const fallback400 = await page.evaluate(() => ({
      headers: document.querySelectorAll('button[aria-label*="课程「"]').length,
      courseText: (document.querySelector('ul[aria-label="资料分组列表"]')?.innerText || '').includes('门课程 ·'),
      lecture: Boolean(document.querySelector('button[aria-label="展开「第 1 讲 极限」"]')),
    }));
    ok('B4', PLAN[13].name, '/scopes 400 → 无课程组头、无「N 门课程」、讲次直接挂在学科下（两层）', fallback400.headers === 0 && fallback400.courseText === false && fallback400.lecture, `headers=${fallback400.headers}，courseText=${fallback400.courseText}，lecture=${fallback400.lecture}`, 'route 400 → setScopes(new Map())');
    await screenshot('q3-q8-grouping-fallback.png');

    state.scopeMode = 'empty'; await page.reload(); await page.waitForSelector('section[aria-label="资料筛选"]'); await page.waitForTimeout(850);
    const fallbackEmpty = await page.evaluate(() => ({ headers: document.querySelectorAll('button[aria-label*="课程「"]').length, courseText: (document.querySelector('ul[aria-label="资料分组列表"]')?.innerText || '').includes('门课程 ·') }));
    ok('B5', PLAN[14].name, '/scopes 空数组 → 同样回退两层', fallbackEmpty.headers === 0 && fallbackEmpty.courseText === false, `headers=${fallbackEmpty.headers}，courseText=${fallbackEmpty.courseText}`, 'route [] → 空 Map');

    state.scopeMode = 'good'; await page.reload(); await page.waitForSelector('section[aria-label="资料筛选"]'); await page.waitForTimeout(850);
    const restoredHeaders = await courseHeaderButtons().count();
    ok('B6', PLAN[15].name, 'scopes 恢复后课程层重新出现（2 个组头）', restoredHeaders === 2, `headers=${restoredHeaders}`, '恢复 scopesGood');

    // ================= C. Q8 视觉 =================
    await page.setViewportSize({ width: 1280, height: 1000 });
    await gotoArchive('paper');
    const visual = await page.evaluate(() => {
      const groupButton = document.querySelector('button[data-group-toggle]');
      const groupRect = groupButton?.getBoundingClientRect();
      const groupStyle = groupButton ? getComputedStyle(groupButton) : null;
      const groupName = groupButton ? [...groupButton.querySelectorAll('span')].find((span) => span.textContent.trim() === '数学') : null;
      const groupNameStyle = groupName ? getComputedStyle(groupName) : null;
      const row = document.querySelector('li[data-subject="s-calc"]')?.firstElementChild;
      const rowRect = row?.getBoundingClientRect();
      const nameLink = document.querySelector('li[data-subject="s-calc"] a[href="/subjects/s-calc"]');
      const nameStyle = nameLink ? getComputedStyle(nameLink) : null;
      const bar = row ? [...row.querySelectorAll('span')].find((span) => Math.round(span.getBoundingClientRect().width) === 4 && getComputedStyle(span).position !== 'absolute') : null;
      const barStyle = bar ? getComputedStyle(bar) : null;
      const progress = row?.querySelector('[role="progressbar"]');
      const progressRect = progress?.getBoundingClientRect();
      const fill = progress?.firstElementChild;
      const fillRect = fill?.getBoundingClientRect();
      return {
        group: groupStyle ? { height: Math.round(groupRect.height), position: groupStyle.position, background: groupStyle.backgroundColor, nameFontSize: groupNameStyle?.fontSize ?? null, nameWeight: groupNameStyle?.fontWeight ?? null } : null,
        rowHeight: Math.round(rowRect?.height ?? 0),
        name: nameStyle ? { fontSize: nameStyle.fontSize, weight: nameStyle.fontWeight } : null,
        bar: barStyle ? { width: barStyle.width, background: barStyle.backgroundColor } : null,
        progress: progress ? { value: progress.getAttribute('aria-valuenow'), width: Math.round(progressRect.width), height: Math.round(progressRect.height), fill: Math.round(fillRect?.width ?? 0) } : null,
      };
    });
    const groupChannels = (visual.group?.background.match(/\d+/g) ?? []).map(Number);
    const groupBgLight = groupChannels.length >= 3 && groupChannels[0] >= 235 && groupChannels[1] >= 235 && groupChannels[2] >= 235;
    const groupOk = visual.group && visual.group.height >= 36 && visual.group.height <= 44 && visual.group.nameFontSize === '13px'
      && Number(visual.group.nameWeight) >= 600 && visual.group.position === 'sticky' && groupBgLight;
    ok('C1', PLAN[16].name, '大类头高 36–44（40 设计值）、名称 13px/≥600、sticky、极淡底色', groupOk, `group=${JSON.stringify(visual.group)}`, 'min-h-10 + text-[13px] font-semibold + bg-canvas + sticky');
    const rowOk = visual.rowHeight >= 60 && visual.rowHeight <= 68 && visual.name?.fontSize === '17px' && Number(visual.name?.weight) >= 700
      && visual.bar?.width === '4px' && visual.progress?.value === '50' && visual.progress.width >= 46 && visual.progress.width <= 50
      && visual.progress.height >= 5 && visual.progress.height <= 7 && visual.progress.fill >= 22 && visual.progress.fill <= 26;
    ok('C2', PLAN[17].name, '学科行高 60–68、名称 17px/700、4px 色条、迷你进度条 50%（48×6，填充 24）', rowOk, `rowH=${visual.rowHeight}，name=${JSON.stringify(visual.name)}，bar=${JSON.stringify(visual.bar)}，progress=${JSON.stringify(visual.progress)}`, 'min-h-[60px] + text-[17px] font-bold');
    const subjectNameX = await page.locator('li[data-subject="s-calc"] a[href="/subjects/s-calc"]').first().evaluate((el) => Math.round(el.getBoundingClientRect().left));
    await page.getByRole('button', { name: '2 门课程' }).first().click(); await page.waitForTimeout(150);
    const courseInfo = await page.locator('li[data-subject="s-calc"] a[href="/courses/course-1"]').first().evaluate((el) => {
      const span = el.querySelector('span');
      return { x: Math.round(span.getBoundingClientRect().left), height: Math.round(el.getBoundingClientRect().height), nested: Boolean(el.closest('li[data-subject]')) };
    });
    const courseIndent = courseInfo.x - subjectNameX;
    ok('C3', PLAN[18].name, 'L1 学科不缩进、L2 课程行缩进约 24px 且行高 48；课程 DOM 挂在学科 li 内', courseInfo.nested && courseIndent >= 18 && courseIndent <= 40 && courseInfo.height >= 46 && courseInfo.height <= 52, `subjectX=${subjectNameX}，courseX=${courseInfo.x}，indent=${courseIndent}，height=${courseInfo.height}，nested=${courseInfo.nested}`, 'DESIGN-SYSTEM §8：L2 课程行 48/缩进 24px');
    await screenshot('q3-q8-subjects-visual.png');

    await page.setViewportSize({ width: 390, height: 844 });
    await gotoArchive('paper');
    const mobileOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    ok('C4', PLAN[19].name, '390px 学科档案无横向溢出', mobileOverflow === false, `overflow=${mobileOverflow}`, 'viewport 390');
    await screenshot('q3-q8-390.png');

    const overflowChecks = [];
    state.fixture = 'detail';
    await page.goto(`${base}/library/document/doc-1`); await page.waitForSelector('section[aria-labelledby="health-base-title"]');
    overflowChecks.push(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1));
    await gotoLibrary('paper');
    overflowChecks.push(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1));
    ok('C5', PLAN[20].name, '390px 资料详情与资料库均无横向溢出', overflowChecks.every((value) => value === false), `详情=${overflowChecks[0]}，资料库=${overflowChecks[1]}`, '390×844');

    await page.setViewportSize({ width: 1280, height: 1000 });
    const themeResults = []; const themeColors = {};
    for (const theme of THEMES) {
      await gotoArchive(theme);
      const result = await page.evaluate(() => {
        const row = document.querySelector('li[data-subject="s-calc"]')?.firstElementChild;
        const style = row ? getComputedStyle(row) : null;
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
    ok('C6', PLAN[21].name, '五皮肤 data-theme 生效、1280 无溢出；Q3/Q8 源码无硬编码色且计算色 ≥3 种签名', themesOk && colorMatches.length === 0 && signatures.size >= 3, `主题=${themeResults.map((item) => `${item.expected}:${item.overflow ? '溢出' : 'ok'}`).join(' | ')}；源码=${colorMatches.join(' ; ') || '无'}；签名=${signatures.size}`, [...signatures].join(' ; '));

    const shotChecks = SHOTS.map((name) => { const file = path.join(shotsDir, name); return { name, exists: fs.existsSync(file), bytes: fs.existsSync(file) ? fs.statSync(file).size : 0 }; });
    ok('C7', PLAN[22].name, '6 张截图都存在且 >5KB', shotChecks.every((item) => item.exists && item.bytes > 5000), shotChecks.map((item) => `${item.name}:${item.bytes}B`).join(' | '), shotsDir);

    ok('ENV3', PLAN[2].name, '外部请求 0', external.length === 0, `外部=${external.length}`, snip(external.join(' | ') || '无'));
    const unexpectedConsole = report.consoleErrors.filter((text) => !/Failed to load resource.*status of 400/i.test(text));
    ok('ENV4', PLAN[3].name, 'pageerror=0，且除「刻意 mock 的 /scopes 400」外 console error=0', report.pageErrors.length === 0 && unexpectedConsole.length === 0, `pageerror=${report.pageErrors.length}，console=${report.consoleErrors.length}，其中预期 400=${report.consoleErrors.length - unexpectedConsole.length}`, snip([...report.pageErrors, ...unexpectedConsole].join(' | ') || '仅 /scopes 400 预期日志'));
    report.requests = { total: requests.length, external: external.length, sample: requests.slice(0, 30) };
    report.mock = { detail: { clean_stats: detailDoc.clean_stats, blocks: 9, unknownMarks: 2 }, scopes: { good: scopesGood, fallback: ['400', 'empty'] }, archive: { subjectRow: 's-calc', mastery: 50 } };
  } catch (error) {
    report.fatal = { message: String(error?.message ?? error), stack: String(error?.stack ?? '').slice(0, 2000) };
    if (!report.assertions.some((item) => item.id === 'META-FATAL')) record('META-FATAL', '验收全流程执行', '无异常中断', `中断：${report.fatal.message}`.slice(0, 260), false, report.fatal.stack.slice(0, 400));
  } finally {
    if (browser) { try { await browser.close(); } catch { /* ignore */ } }
    if (server?.httpServer) await new Promise((resolve) => server.httpServer.close(resolve));
    const coreItems = [
      { id: 'META-CORE-Q3', label: 'Q3 详情：页头/体检/净化切换/分段/删除确认', ids: ['A1', 'A2', 'A3', 'A3b', 'A4', 'A5', 'A6'] },
      { id: 'META-CORE-GROUPING', label: '三层分组与 /scopes 回退', ids: ['B1', 'B2', 'B3', 'B4', 'B5', 'B6'] },
      { id: 'META-CORE-Q8V', label: 'Q8 视觉：行高/字号/色条/进度条/缩进', ids: ['C1', 'C2', 'C3'] },
      { id: 'META-CORE-RESPONSIVE', label: '390 无溢出与五皮肤无硬编码色', ids: ['C4', 'C5', 'C6'] },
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
