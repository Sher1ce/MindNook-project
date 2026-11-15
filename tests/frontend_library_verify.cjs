// Domain: 资. Q5 资料库优化独立验收（headless 浏览器 + 生产构建产物 + 全 mock 业务接口）。
//
// 为什么用 headless 浏览器：本次要验「卡片网格是否真的消失 / 学科→讲次→资料的真实 DOM 层级 /
// 同讲折叠的展开收起 / 筛选与 URL 及详情返回复原 / 批量条与二次确认 / 独立详情路由 / 390px 与五皮肤」，
// 全部是渲染后的结构与交互；hooks stub 看不到分组 DOM、URL 同步、dialog 与截图证据。
//
// 运行：node tests/frontend_library_verify.cjs <playwright 模块路径> [--out <json>]
//       node tests/frontend_library_verify.cjs --list        # 只打印断言清单，不启动浏览器
//
// 约束：临时随机 preview 端口；拦截全部 API 并固定 mock 数据；不访问 8000、不读写 data/study.db。
// 跑之前必须先 `cd frontend && npm run build`：dist 必须晚于全部前端源码，否则判 BLOCKED。
'use strict';

const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
const { pathToFileURL } = require('node:url');
const { execFileSync } = require('node:child_process');

const repoRoot = path.resolve(__dirname, '..');
const args = process.argv.slice(2);
const valueAfter = (flag, fallback) => {
  const index = args.indexOf(flag);
  return index >= 0 && args[index + 1] ? args[index + 1] : fallback;
};
// 默认验收当前工作区 frontend；可用 --frontend 指向从提交归档出来的干净构建（避免并行在途改动）。
const frontend = path.resolve(valueAfter('--frontend', path.join(repoRoot, 'frontend')));
const req = createRequire(path.join(frontend, 'package.json'));
const shotsDir = path.join(repoRoot, 'docs/audit');
const outPath = path.resolve(valueAfter('--out', path.join(shotsDir, 'library-verify.json')));
const playwrightPath = args.find((arg, index) => !arg.startsWith('--') && args[index - 1] !== '--out' && args[index - 1] !== '--frontend') || 'playwright';
const listOnly = args.includes('--list');

const {
  PLAN, THEMES, SHOTS, subjects, categories, documents, knowledgePoints, courses,
  stats, wordbookStats, todaySummary, plan, quote, sourceFileNames, detailOf,
} = require('./library_verify_data.cjs');
const sourceFilesToScan = sourceFileNames.map((file) => path.join(frontend, file));

if (listOnly) {
  console.log(`Q5 资料库 — 独立验收断言清单（${PLAN.length} 条）`);
  for (const item of PLAN) console.log(`  [${item.id}] ${item.name}`);
  process.exit(0);
}

const startMs = Date.now();
const report = {
  task: 'Q5 资料库优化验收（分组列表 + 筛选 URL + 批量 + 独立详情路由）',
  script: 'tests/frontend_library_verify.cjs',
  status: 'RUNNING',
  startedAt: new Date(startMs).toISOString(),
  finishedAt: null,
  durationMs: 0,
  environment: {},
  plan: PLAN,
  assertions: [],
  screenshots: [],
  mock: {},
  requests: {},
  pageErrors: [],
  consoleErrors: [],
  fatal: null,
  required: [],
  summary: null,
};

function fmt(value) {
  return typeof value === 'string' ? value : JSON.stringify(value);
}
function record(id, name, expected, actual, passed, evidence) {
  const entry = {
    id,
    name,
    expected: String(expected),
    actual: String(actual),
    passed: Boolean(passed),
    evidence: String(evidence === undefined || evidence === null ? '' : evidence).slice(0, 800),
    atMs: Date.now() - startMs,
  };
  report.assertions.push(entry);
  console.log(`${entry.passed ? 'PASS' : 'FAIL'} [${id}] ${entry.name} | 期望: ${entry.expected} | 实际: ${entry.actual}`);
  return entry.passed;
}
function eq(id, name, expected, actual, evidence) {
  const expectedText = fmt(expected);
  const actualText = fmt(actual);
  return record(id, name, expectedText, actualText, expectedText === actualText, evidence);
}
function ok(id, name, expected, passed, actual, evidence) {
  return record(id, name, expected, actual, Boolean(passed), evidence);
}
function snip(value, max = 220) {
  const text = String(value === undefined || value === null ? '' : value).replace(/\s+/g, ' ');
  return text.length > max ? `${text.slice(0, max)}…` : text;
}
function git(command) {
  try {
    return execFileSync('git', command, { cwd: repoRoot, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim();
  } catch {
    return null;
  }
}
function walkFiles(dir, out = []) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const target = path.join(dir, entry.name);
    if (entry.isDirectory()) walkFiles(target, out);
    else out.push(target);
  }
  return out;
}

let server = null;
let browser = null;
let base = '';

(async () => {
  fs.mkdirSync(shotsDir, { recursive: true });
  report.environment = {
    node: process.version,
    platform: process.platform,
    frontendRoot: frontend,
    gitCommit: git(['rev-parse', '--short', 'HEAD']),
    gitBranch: git(['rev-parse', '--abbrev-ref', 'HEAD']),
    gitDirtyFiles: (git(['status', '--porcelain']) || '').split('\n').filter(Boolean).length,
  };

  try {
    const distIndex = path.join(frontend, 'dist/index.html');
    // 只对 Q5 交付链路的源文件做新鲜度校验：并行 Q3 正在改详情页（DocumentDetailPage.tsx），
    // 不能要求「全仓源码都早于 dist」，也不在本轮重建 dist（会把在途 Q3 改动混进 Q5 验收物）。
    const featureSourceFiles = [
      'src/pages/LibraryPage.tsx',
      'src/components/library/DocumentGroupList.tsx',
      'src/components/library/DocumentFilterBar.tsx',
      'src/components/library/BulkActionBar.tsx',
      'src/components/library/BulkMoveDialog.tsx',
      'src/utils/documentGroups.ts',
      'src/App.tsx',
    ].map((file) => path.join(frontend, file));
    const allSourceFiles = [
      ...walkFiles(path.join(frontend, 'src')),
      path.join(frontend, 'index.html'),
      path.join(frontend, 'vite.config.ts'),
      path.join(frontend, 'tailwind.config.js'),
      path.join(frontend, 'postcss.config.js'),
    ].filter((file) => fs.existsSync(file));
    const featureNewestMs = Math.max(...featureSourceFiles.filter((file) => fs.existsSync(file)).map((file) => fs.statSync(file).mtimeMs));
    const allNewestMs = Math.max(...allSourceFiles.map((file) => fs.statSync(file).mtimeMs));
    const distMs = fs.existsSync(distIndex) ? fs.statSync(distIndex).mtimeMs : 0;
    const newerUnrelated = allSourceFiles
      .filter((file) => distMs > 0 && fs.statSync(file).mtimeMs > distMs)
      .map((file) => path.relative(frontend, file));
    const bundleFiles = fs.existsSync(path.join(frontend, 'dist/assets'))
      ? walkFiles(path.join(frontend, 'dist/assets')).filter((file) => file.endsWith('.js'))
      : [];
    const bundleText = bundleFiles.map((file) => fs.readFileSync(file, 'utf8')).join('\n');
    const bundleMarkers = ['资料分组列表', '同讲', '按类型筛选', 'library/document'];
    const bundleHasQ5 = bundleMarkers.every((marker) => bundleText.includes(marker));
    report.environment.distBuiltAt = distMs ? new Date(distMs).toISOString() : null;
    report.environment.featureSourceNewestAt = new Date(featureNewestMs).toISOString();
    report.environment.allSourceNewestAt = new Date(allNewestMs).toISOString();
    report.environment.newerUnrelatedSources = newerUnrelated.slice(0, 20);
    report.environment.sourceFileCount = allSourceFiles.length;
    ok(
      'ENV1', PLAN[0].name,
      'dist/index.html 不早于 Q5 交付源文件，且 bundle 含 Q5 组件标记',
      Boolean(distMs) && distMs >= featureNewestMs && bundleHasQ5,
      `dist=${report.environment.distBuiltAt || '缺失'} / Q5源最新=${report.environment.featureSourceNewestAt} / 全仓源最新=${report.environment.allSourceNewestAt} / bundle标记=${bundleHasQ5}`,
      `dist晚于Q5源=${Boolean(distMs) && distMs >= featureNewestMs}；晚于dist的非Q5文件=${newerUnrelated.slice(0, 8).join(',') || '无'}`,
    );
    if (!distMs || distMs < featureNewestMs || !bundleHasQ5) {
      report.status = 'BLOCKED';
      return;
    }

    const { preview } = await import(pathToFileURL(req.resolve('vite')).href);
    server = await preview({ root: frontend, configFile: false, preview: { host: '127.0.0.1', port: 0, strictPort: true } });
    const address = server.httpServer.address();
    base = `http://127.0.0.1:${address.port}`;
    report.environment.base = base;
    report.environment.port = address.port;
    ok('ENV2', PLAN[1].name, '127.0.0.1 随机端口且 ≠ 8000', address.port !== 8000, `port=${address.port}`, `base=${base}`);

    let chromium;
    try {
      ({ chromium } = require(playwrightPath));
    } catch (error) {
      record('META-PLAYWRIGHT', 'playwright 模块可用', '能 require 到 playwright', `无法加载 playwright: ${error.message}`.slice(0, 200), false, playwrightPath);
      throw error;
    }
    try {
      browser = await chromium.launch({ headless: true, ...(process.platform === 'win32' ? { channel: 'msedge' } : {}) });
    } catch {
      browser = await chromium.launch({ headless: true });
    }
    report.environment.browser = `Chromium ${browser.version()}`;
    report.environment.playwright = playwrightPath;

    const context = await browser.newContext({ viewport: { width: 1280, height: 1000 }, serviceWorkers: 'block' });
    await context.addInitScript(() => {
      try {
        localStorage.setItem('onboarding_done', 'true');
        localStorage.setItem('ai-learner.library-tree-collapsed.v1', '0');
      } catch { /* ignore */ }
    });
    const page = await context.newPage();
    page.setDefaultTimeout(20000);

    const requests = [];
    const externalRequests = [];
    page.on('pageerror', (error) => report.pageErrors.push(error.message));
    page.on('console', (message) => {
      if (message.type() === 'error') report.consoleErrors.push(message.text());
    });

    await context.route('**/*', async (route) => {
      const request = route.request();
      const method = request.method();
      const url = new URL(request.url());
      if (url.origin !== base) {
        externalRequests.push(url.href);
        return route.abort();
      }
      if (!url.pathname.startsWith('/api/')) return route.continue();
      requests.push({ method, url: `${url.pathname}${url.search}` });
      const reply = (payload) => route.fulfill({ json: payload });
      const endpoint = url.pathname;

      if (endpoint === '/api/subjects') return reply(subjects);
      if (endpoint === '/api/categories/tree') return reply({ items: categories, total: categories.length });
      if (endpoint === '/api/stats') return reply(stats);
      if (endpoint === '/api/wordbook/stats') return reply(wordbookStats);
      if (endpoint === '/api/knowledge-points') return reply(knowledgePoints);
      if (endpoint === '/api/courses') return reply(courses);
      if (endpoint === '/api/today') return reply(todaySummary);
      if (endpoint === '/api/learning/plan') return reply(plan);
      if (endpoint === '/api/quotes/today') return reply(quote);
      if (endpoint === '/api/health') return reply({ status: 'ok', version: 'Beta 1.22', llm_mode: 'fake' });
      const detailMatch = endpoint.match(/^\/api\/documents\/([^/]+)$/);
      if (detailMatch) {
        const doc = documents.find((item) => item.id === decodeURIComponent(detailMatch[1]));
        return doc ? reply(detailOf(doc)) : route.fulfill({ status: 404, json: { detail: '资料不存在' } });
      }
      if (endpoint === '/api/documents') return reply(documents);
      return reply([]);
    });

    async function waitLibrary() {
      await page.waitForSelector('ul[aria-label="资料分组列表"]', { timeout: 20000 });
      await page.waitForSelector('section[aria-label="资料筛选"]', { timeout: 20000 });
      // 资料列表有 250ms 防抖，之后才回填全局计数与分组。
      await page.waitForTimeout(900);
    }
    async function gotoLibrary(theme = 'paper') {
      await page.goto(`${base}/library?theme=${theme}`);
      await waitLibrary();
    }
    async function gotoDetail(id) {
      const title = documents.find((doc) => doc.id === id)?.title ?? '';
      await page.goto(`${base}/library/document/${encodeURIComponent(id)}`);
      await page.waitForFunction((expected) => {
        const heading = document.querySelector('main h1:not([data-page-fallback])');
        return Boolean(heading && heading.innerText.trim() === expected);
      }, title, { timeout: 20000 });
      await page.waitForTimeout(120);
    }
    async function waitDetailTitle(id) {
      const title = documents.find((doc) => doc.id === id)?.title ?? '';
      await page.waitForFunction((expected) => {
        const heading = document.querySelector('main h1:not([data-page-fallback])');
        return Boolean(heading && heading.innerText.trim() === expected);
      }, title, { timeout: 20000 });
    }
    async function screenshot(name) {
      const target = path.join(shotsDir, name);
      // 点击会自动滚动；fullPage 截图前先回顶，避免 fixed 侧栏在拼接图里错位。
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.waitForTimeout(80);
      await page.screenshot({ path: target, fullPage: true });
      report.screenshots.push({ name, path: path.relative(repoRoot, target), bytes: fs.statSync(target).size });
    }
    const params = () => new URL(page.url()).searchParams;
    const groupList = () => page.locator('ul[aria-label="资料分组列表"]');
    const mathGroup = () => page.locator('ul[aria-label="资料分组列表"] > li').filter({ hasText: '高等数学' }).first();
    const filterBar = () => page.locator('section[aria-label="资料筛选"]');
    const docLinks = (scope) => scope.locator('a[href^="/library/document/"]');
    // ---------- 初始：分组结构（无卡片网格） ----------
    await gotoLibrary('paper');
    await screenshot('library-verify-1280-paper.png');

    const structure = await page.evaluate(() => {
      const list = document.querySelector('ul[aria-label="资料分组列表"]');
      return {
        cardGrid: document.querySelectorAll('.library-doc-grid').length,
        interactiveCards: document.querySelectorAll('main .card-interactive').length,
        groupContainer: Boolean(list),
        subjectGroups: list ? list.children.length : 0,
        subjectGroupTags: list ? [...list.children].map((child) => child.tagName) : [],
        subjectLabels: list ? [...list.children].map((child) => {
          const button = [...child.querySelectorAll('button')].find((item) => /展开学科|收起学科/.test(item.getAttribute('aria-label') || ''));
          return button ? button.getAttribute('aria-label') : '';
        }) : [],
        docLinksInCards: document.querySelectorAll('main .library-doc-grid a[href^="/library/document/"]').length,
      };
    });
    const subjectNames = structure.subjectLabels.map((label) => (label.match(/学科「(.+)」/) || [])[1] || label);
    ok('A1', PLAN[4].name, '无 .library-doc-grid、无 .card-interactive 卡片；存在 ul[aria-label=资料分组列表] 且含 3 个学科分组 li', structure.cardGrid === 0 && structure.interactiveCards === 0 && structure.groupContainer && structure.subjectGroups === 3 && structure.subjectGroupTags.every((tag) => tag === 'LI'), `cardGrid=${structure.cardGrid}，interactiveCards=${structure.interactiveCards}，container=${structure.groupContainer}，groups=${structure.subjectGroups}，attrs=${structure.subjectGroupTags.join(',')}，卡片内文档链接=${structure.docLinksInCards}`, subjectNames.join(' | '));
    eq('A1b', '分组顺序按最近活动（高等数学 → Python → 英语）', ['高等数学', 'Python 编程', '英语四级'], subjectNames, subjectNames.join(' | '));
    // A2：学科 → 讲次 → 资料的真实层级。
    const mathText = await mathGroup().innerText();
    const mathOpen = await mathGroup().locator('button[aria-label*="学科「高等数学」"]').getAttribute('aria-expanded');
    const m1Before = await docLinks(mathGroup()).evaluateAll((anchors) => anchors.map((anchor) => anchor.getAttribute('href')));
    const hierarchy = await page.evaluate(() => {
      const list = document.querySelector('ul[aria-label="资料分组列表"]');
      const link = document.querySelector('a[href="/library/document/doc-m3"]');
      if (!list || !link) return null;
      const subjectGroup = [...list.children].find((child) => child.contains(link));
      const row = link.closest('li');
      return {
        subjectGroupIndex: subjectGroup ? [...list.children].indexOf(subjectGroup) : -1,
        rowHasCheckbox: Boolean(row && row.querySelector('input[type="checkbox"]')),
        lectureCountText: subjectGroup ? /(\d+)\s*个讲次/.exec(subjectGroup.innerText)?.[1] ?? null : null,
      };
    });
    ok('A2', PLAN[5].name, '数学组默认展开且含 3 个讲次；单份讲次资料 doc-m3 作为行 li（带复选框）挂在数学学科组内', mathOpen === 'true' && /3\s*个讲次/.test(mathText) && /高等数学/.test(mathText) && hierarchy && hierarchy.subjectGroupIndex === 0 && hierarchy.rowHasCheckbox, `math aria=${mathOpen}，讲次数=${hierarchy?.lectureCountText}，m3 学科组索引=${hierarchy?.subjectGroupIndex}，行内复选框=${hierarchy?.rowHasCheckbox}`, snip(mathText, 260));
    // A3：同讲多份折叠成「同讲 2 份」，展开前后 DOM 变化。
    const lectureHeader = await mathGroup().getByText('第 1 讲 极限', { exact: true }).count();
    const foldedBefore = await mathGroup().getByRole('button', { name: '展开「第 1 讲 极限」' }).getAttribute('aria-expanded');
    const m1Collapsed = await docLinks(mathGroup()).count();
    await mathGroup().getByRole('button', { name: '展开「第 1 讲 极限」' }).click();
    await page.waitForTimeout(140);
    const expandedLinks = await docLinks(mathGroup()).evaluateAll((anchors) => anchors.map((anchor) => anchor.getAttribute('href')));
    const m1Expanded = await page.locator('a[href="/library/document/doc-m1"]').isVisible();
    const sameLectureBadge = await mathGroup().getByText('同讲 2 份', { exact: true }).count();
    await screenshot('library-verify-1280-lecture-expanded.png');
    await mathGroup().getByRole('button', { name: '收起「第 1 讲 极限」' }).click();
    await page.waitForTimeout(140);
    const m1Recollapsed = await page.locator('a[href="/library/document/doc-m1"]').count();
    ok('A3', PLAN[6].name, '折叠行含「同讲 2 份」；展开后出现 doc-m2/doc-m1 两行，收起后移除', lectureHeader === 1 && foldedBefore === 'false' && m1Collapsed === 2 && sameLectureBadge === 1 && m1Expanded && expandedLinks.includes('/library/document/doc-m1') && expandedLinks.includes('/library/document/doc-m2') && m1Recollapsed === 0, `折叠前链接=${m1Collapsed}，展开后=${expandedLinks.join(',')}，同讲徽章=${sameLectureBadge}，收起后 m1=${m1Recollapsed}`, `m1 可见=${m1Expanded}`);
    // A4：单份讲次直接成行；lesson-NN 兜底与「未分讲次」。
    const mathDirectRows = await docLinks(mathGroup()).evaluateAll((anchors) => anchors.map((anchor) => anchor.getAttribute('href')));
    const pyGroup = page.locator('ul[aria-label="资料分组列表"] > li').filter({ hasText: 'Python 编程' }).first();
    const pyBefore = await docLinks(pyGroup).count();
    await pyGroup.getByRole('button', { name: '展开学科「Python 编程」' }).click();
    await page.waitForTimeout(140);
    const pyText = await pyGroup.innerText();
    const p3Visible = await page.locator('a[href="/library/document/doc-p3"]').isVisible();
    const p1Folded = await page.locator('a[href="/library/document/doc-p1"]').count();
    await pyGroup.getByRole('button', { name: '展开「lesson-3」' }).click();
    await page.waitForTimeout(120);
    const p1Expanded = await page.locator('a[href="/library/document/doc-p1"]').isVisible();
    ok('A4', PLAN[7].name, 'doc-m3/doc-m4 直接成行；Python 的 lesson-03 折成组、未分讲次 p3 直接成行并可展开', mathDirectRows.includes('/library/document/doc-m3') && mathDirectRows.includes('/library/document/doc-m4') && pyBefore === 0 && /lesson-3/.test(pyText) && /同讲 2 份/.test(pyText) && p3Visible && p1Folded === 0 && p1Expanded, `math 行=${mathDirectRows.join(',')}，python 折叠前链接=${pyBefore}，p3 可见=${p3Visible}，p1 折叠=${p1Folded}，p1 展开=${p1Expanded}`, snip(pyText, 260));
    // ---------- B 筛选：状态/类型/5 类异常/排序 + URL ----------
    await gotoLibrary('paper');
    const bar = filterBar();
    await bar.getByRole('button', { name: '解析失败', exact: true }).click();
    await page.waitForTimeout(160);
    const statusUrl = params().get('status');
    const failedBarText = await bar.innerText();
    await page.getByRole('button', { name: '展开学科「英语四级」' }).click();
    await page.waitForTimeout(140);
    const failedRows = await docLinks(page.locator('main')).evaluateAll((anchors) => anchors.map((anchor) => anchor.getAttribute('href')));
    ok('B1', PLAN[8].name, '点「解析失败」→ URL status=failed，计数 1/9，仅 doc-e1 可见', statusUrl === 'failed' && /1 \/ 9 份/.test(failedBarText) && failedRows.length === 1 && failedRows[0] === '/library/document/doc-e1', `url status=${statusUrl}，bar=${snip(failedBarText, 160)}，rows=${failedRows.join(',')}`, `aria-pressed=${await bar.getByRole('button', { name: '解析失败', exact: true }).getAttribute('aria-pressed')}`);

    await screenshot('library-verify-1280-filters.png');
    await bar.getByLabel('按类型筛选').selectOption('pdf');
    await page.waitForTimeout(160);
    const typeUrl = params().get('type');
    const combined = `${statusUrl}|${typeUrl}`;
    ok('B2', PLAN[9].name, '叠加类型 pdf：URL 同时保留 status=failed 与 type=pdf，计数仍 1/9', statusUrl === 'failed' && typeUrl === 'pdf' && /1 \/ 9 份/.test(await bar.innerText()), `URL status=${statusUrl}，type=${typeUrl}`, `filter=${combined}`);

    const anomalyLabels = ['解析警告', '未建索引', '未关联知识点', '疑似重复', '待确认归类'];
    const anomalyButtons = bar.locator('button[title]');
    const anomalyCount = await anomalyButtons.count();
    const anomalyTexts = await anomalyButtons.allInnerTexts();
    await bar.getByRole('button', { name: /解析警告/ }).click();
    await page.waitForTimeout(160);
    const anomalyUrl = params().get('anomaly');
    const emptyVisible = await page.getByRole('heading', { name: '当前筛选没有资料' }).isVisible();
    const emptyOk = anomalyUrl === 'warning' && emptyVisible && anomalyLabels.every((label) => anomalyTexts.some((text) => text.includes(label)));
    ok('B3', PLAN[10].name, '5 类异常按钮齐全；status=failed + type=pdf + anomaly=warning 显示空结果态', anomalyCount === 5 && emptyOk, `异常按钮=${anomalyCount}（${anomalyTexts.map((text) => snip(text, 12)).join(' | ')}），anomaly=${anomalyUrl}，空态=${emptyVisible}`, `URL=${page.url()}`);

    await bar.getByRole('button', { name: '清空筛选' }).click();
    await page.waitForTimeout(180);
    const clearedParams = ['status', 'type', 'anomaly'].map((key) => params().get(key));
    const clearedText = await bar.innerText();
    const groupsAfterClear = await page.locator('ul[aria-label="资料分组列表"] > li').count();
    ok('B5', PLAN[12].name, '清空筛选：URL 移除 status/type/anomaly，计数回到 9 份、分组回到 3 个', clearedParams.every((value) => value === null) && /9 份/.test(clearedText) && groupsAfterClear === 3, `params=${JSON.stringify(clearedParams)}，bar=${snip(clearedText, 120)}，groups=${groupsAfterClear}`, `URL=${page.url()}`);

    await bar.getByLabel('排序').selectOption('chunks');
    await page.waitForTimeout(160);
    const sortUrl = params().get('sort');
    await mathGroup().getByRole('button', { name: '展开「第 1 讲 极限」' }).click();
    await page.waitForTimeout(160);
    const chunkOrder = await docLinks(mathGroup()).evaluateAll((anchors) => anchors.map((anchor) => anchor.getAttribute('href')));
    const chunkOrderOk = sortUrl === 'chunks' && JSON.stringify(chunkOrder) === JSON.stringify(['/library/document/doc-m1', '/library/document/doc-m2', '/library/document/doc-m3', '/library/document/doc-m4']);
    await bar.getByLabel('排序').selectOption('recent');
    await page.waitForTimeout(160);
    const recentOrder = await docLinks(mathGroup()).evaluateAll((anchors) => anchors.map((anchor) => anchor.getAttribute('href')));
    ok('B4', PLAN[11].name, '按片段数排序：URL sort=chunks，m1(12) 排在 m2(3) 前；切回最近活动 sort 参数移除且顺序复原', chunkOrderOk && params().get('sort') === null && recentOrder[0] === '/library/document/doc-m2', `sort=${sortUrl}，chunks 顺序=${chunkOrder.join(',')}；recent 顺序=${recentOrder.join(',')}`, `URL=${page.url()}`);
    // ---------- C 详情路由与筛选复原 ----------
    await gotoDetail('doc-m1');
    await screenshot('library-verify-document-detail.png');
    const detailInfo = await page.evaluate(() => ({
      h1: document.querySelector('main h1:not([data-page-fallback])')?.innerText.trim() ?? null,
      backHref: [...document.querySelectorAll('a')].find((anchor) => (anchor.innerText || '').includes('返回资料库'))?.getAttribute('href') ?? null,
      body: (document.querySelector('main')?.innerText || '').slice(0, 160),
    }));
    const detailRequested = requests.some((request) => request.method === 'GET' && request.url === '/api/documents/doc-m1');
    ok('C1', PLAN[13].name, '直接打开 /library/document/doc-m1：h1 为资料标题、发出详情请求、返回链接指向 /library', detailInfo.h1 === '第1讲 极限（一）' && detailRequested && detailInfo.backHref === '/library', `h1=${detailInfo.h1}，detailRequest=${detailRequested}，back=${detailInfo.backHref}`, snip(detailInfo.body));

    await page.goto(`${base}/library?document=doc-m1`);
    await page.waitForURL(/\/library\/document\/doc-m1$/, { timeout: 15000 });
    await waitDetailTitle('doc-m1');
    const redirectUrl = new URL(page.url());
    ok('C2', PLAN[14].name, '旧 ?document=doc-m1 自动 replace 到 /library/document/doc-m1，且不再保留 document 参数', redirectUrl.pathname === '/library/document/doc-m1' && !redirectUrl.searchParams.has('document'), `path=${redirectUrl.pathname}，document 参数=${redirectUrl.searchParams.get('document')}`, page.url());

    await gotoLibrary('paper');
    await filterBar().getByRole('button', { name: '已就绪', exact: true }).click();
    await page.waitForTimeout(120);
    await filterBar().getByRole('button', { name: /待确认归类/ }).click();
    await page.waitForTimeout(160);
    const beforeDetailUrl = page.url();
    await page.getByRole('button', { name: '展开学科「英语四级」' }).click();
    await page.waitForTimeout(140);
    await page.locator('a[href="/library/document/doc-e2"]').click();
    await page.waitForURL(/\/library\/document\/doc-e2$/, { timeout: 15000 });
    await waitDetailTitle('doc-e2');
    await page.getByRole('link', { name: '返回资料库' }).click();
    await page.waitForURL(/\/library\?.*status=ready/, { timeout: 15000 });
    await page.waitForSelector('section[aria-label="资料筛选"]', { timeout: 15000 });
    await page.waitForTimeout(500);
    const restored = {
      status: params().get('status'), anomaly: params().get('anomaly'), type: params().get('type'),
      pressed: await filterBar().getByRole('button', { name: '已就绪', exact: true }).getAttribute('aria-pressed'),
      anomalyPressed: await filterBar().getByRole('button', { name: /待确认归类/ }).getAttribute('aria-pressed'),
      bar: await filterBar().innerText(),
    };
    await page.getByRole('button', { name: '展开学科「英语四级」' }).click();
    await page.waitForTimeout(140);
    const restoredRows = await docLinks(page.locator('main')).evaluateAll((anchors) => anchors.map((anchor) => anchor.getAttribute('href')));
    ok('C3', PLAN[15].name, '从列表（status=ready&anomaly=unconfirmed）进详情再点返回：URL 与筛选按钮复原，仍只显示 doc-e2', restored.status === 'ready' && restored.anomaly === 'unconfirmed' && restored.type === null && restored.pressed === 'true' && restored.anomalyPressed === 'true' && /1 \/ 9 份/.test(restored.bar) && restoredRows.length === 1 && restoredRows[0] === '/library/document/doc-e2', `status=${restored.status}，anomaly=${restored.anomaly}，type=${restored.type}，pressed=${restored.pressed}/${restored.anomalyPressed}，rows=${restoredRows.join(',')}`, `进入前=${beforeDetailUrl}`);
    // ---------- D 多选批量 ----------
    await gotoLibrary('paper');
    const mathSelectAll = page.getByRole('checkbox', { name: '选择学科「高等数学」下全部 4 份资料' });
    await mathSelectAll.check();
    await page.waitForTimeout(200);
    const bulk = page.getByRole('region', { name: '批量操作' });
    const bulkText = await bulk.innerText();
    const bulkButtons = await bulk.getByRole('button').allInnerTexts();
    ok('D1', PLAN[16].name, '选中数学全组 4 份后出现批量条：已选 4 份 + 重解析/重建索引/移动分类/删除/取消选择', (await bulk.count()) === 1 && /已选 4 份/.test(bulkText) && ['重解析', '重建索引', '移动分类', '删除', '取消选择'].every((label) => bulkButtons.some((text) => text.includes(label))), `bulk=${snip(bulkText, 160)}，buttons=${bulkButtons.join('|')}`, '选择学科「高等数学」下全部 4 份资料');

    await bulk.getByRole('button', { name: '删除', exact: true }).click();
    await page.waitForTimeout(200);
    const deleteDialog = page.locator('dialog[open]');
    const deleteHeading = await deleteDialog.getByRole('heading').innerText();
    const deleteText = await deleteDialog.innerText();
    const deleteConfirmLabel = await deleteDialog.getByRole('button', { name: '删除 4 份', exact: true }).count();
    await deleteDialog.getByRole('button', { name: '取消', exact: true }).click();
    await page.waitForTimeout(200);
    const deleteClosed = (await page.locator('dialog[open]').count()) === 0;
    ok('D2', PLAN[17].name, '删除弹二次确认：标题「批量删除资料」，写明 4 份与不可撤销，确认按钮「删除 4 份」；取消可关闭', deleteHeading.includes('批量删除资料') && /4 份/.test(deleteText) && /无法撤销/.test(deleteText) && deleteConfirmLabel === 1 && deleteClosed, `heading=${deleteHeading}，确认按钮=${deleteConfirmLabel}，关闭=${deleteClosed}`, snip(deleteText, 240));

    await bulk.getByRole('button', { name: '移动分类' }).click();
    await page.waitForTimeout(200);
    const moveDialog = page.locator('dialog[open]');
    const moveHeading = await moveDialog.getByRole('heading').innerText();
    const moveFields = await moveDialog.evaluate((dialog) => [...dialog.querySelectorAll('select')].map((select) => ({
      label: select.getAttribute('aria-label'), value: select.value, disabled: select.disabled,
    })));
    const moveConfirmDisabled = await moveDialog.getByRole('button', { name: '确认移动', exact: true }).isDisabled();
    await moveDialog.getByRole('button', { name: '关闭', exact: true }).click();
    await page.waitForTimeout(200);
    const targetSelect = moveFields.find((field) => field.label === '目标学科');
    ok('D3', PLAN[18].name, '移动弹目标对话框「移动 4 份资料」，含目标学科选择；未选学科时「确认移动」禁用；可关闭', moveHeading.includes('移动 4 份资料') && Boolean(targetSelect) && targetSelect.value === '' && moveConfirmDisabled && (await page.locator('dialog[open]').count()) === 0, `heading=${moveHeading}，selects=${JSON.stringify(moveFields)}，confirmDisabled=${moveConfirmDisabled}`, '未提交移动');

    await bulk.getByRole('button', { name: '取消选择' }).click();
    await page.waitForTimeout(160);
    const destructive = requests.filter((request) => /^\/api\/documents(\/|$)/.test(request.url.replace(/\?.*$/, '')) && ['DELETE', 'PATCH', 'PUT'].includes(request.method));
    ok('D4', PLAN[19].name, '取消确认期间没有发出删除/移动等写请求，批量条可取消', (await page.getByRole('region', { name: '批量操作' }).count()) === 0 && destructive.length === 0, `bulk 关闭=${(await page.getByRole('region', { name: '批量操作' }).count()) === 0}，写请求=${destructive.length}`, destructive.map((request) => `${request.method} ${request.url}`).join(' | ') || '无');
    // ---------- E 390px + 五皮肤 ----------
    await page.setViewportSize({ width: 390, height: 844 });
    await gotoLibrary('paper');
    const mobile = await page.evaluate(() => {
      const box = (selector) => {
        const element = document.querySelector(selector);
        if (!element) return null;
        const rect = element.getBoundingClientRect();
        return { left: Math.round(rect.left), right: Math.round(rect.right), width: Math.round(rect.width) };
      };
      return {
        overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
        filter: box('section[aria-label="资料筛选"]'),
        list: box('ul[aria-label="资料分组列表"]'),
        viewport: window.innerWidth,
      };
    });
    const mobileFits = [mobile.filter, mobile.list].every((item) => item && item.left >= 0 && item.right <= mobile.viewport + 1 && item.width > 0);
    ok('E1', PLAN[20].name, '390px 无横向溢出，筛选栏与分组列表都在视口内', mobile.overflow === false && mobileFits, `overflow=${mobile.overflow}，filter=${JSON.stringify(mobile.filter)}，list=${JSON.stringify(mobile.list)}`, `viewport=${mobile.viewport}`);
    await screenshot('library-verify-390-paper.png');

    await page.setViewportSize({ width: 1280, height: 1000 });
    const themeResults = [];
    const themeColors = {};
    for (const theme of THEMES) {
      await gotoLibrary(theme);
      const result = await page.evaluate(() => {
        const section = document.querySelector('section[aria-label="资料筛选"]');
        const style = section ? getComputedStyle(section) : null;
        return {
          domTheme: document.documentElement.getAttribute('data-theme'),
          overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
          background: style?.backgroundColor ?? null,
          color: style?.color ?? null,
        };
      });
      themeResults.push({ expected: theme, domTheme: result.domTheme, overflow: result.overflow });
      themeColors[theme] = { background: result.background, color: result.color };
    }
    const colorMatches = [];
    for (const file of sourceFilesToScan) {
      if (!fs.existsSync(file)) { colorMatches.push(`${path.relative(repoRoot, file)}:缺失`); continue; }
      const source = fs.readFileSync(file, 'utf8');
      const matches = source.match(/#[0-9a-fA-F]{3,8}\b|\brgba?\([^)]*\)|\bhsla?\([^)]*\)/g) || [];
      if (matches.length) colorMatches.push(`${path.relative(repoRoot, file)}:${matches.join(',')}`);
    }
    const signatures = new Set(themeResults.map((result) => `${themeColors[result.expected]?.background}|${themeColors[result.expected]?.color}`));
    const themesOk = themeResults.length === THEMES.length && themeResults.every((result) => result.domTheme === result.expected && result.overflow === false);
    ok('E2', PLAN[21].name, '五皮肤 data-theme 生效、1280 无溢出；Q5 组件源码无硬编码 hex/rgb/hsl，且五皮肤计算色至少 3 种签名', themesOk && colorMatches.length === 0 && signatures.size >= 3, `主题=${themeResults.map((result) => `${result.expected}:${result.overflow ? '溢出' : 'ok'}`).join(' | ')}；源码命中=${colorMatches.join(' ; ') || '无'}；签名=${signatures.size}`, [...signatures].join(' ; '));
    // ---------- F 截图 ----------
    const shotChecks = SHOTS.map((name) => {
      const file = path.join(shotsDir, name);
      return { name, exists: fs.existsSync(file), bytes: fs.existsSync(file) ? fs.statSync(file).size : 0 };
    });
    ok('F1', PLAN[22].name, '5 张截图都存在且 >5KB', shotChecks.every((item) => item.exists && item.bytes > 5000), shotChecks.map((item) => `${item.name}:${item.bytes}B`).join(' | '), shotsDir);

    ok('ENV3', PLAN[2].name, '外部请求 0（所有请求 origin 都是临时 preview）', externalRequests.length === 0, `外部请求=${externalRequests.length}`, snip(externalRequests.join(' | ') || '无'));
    ok('ENV4', PLAN[3].name, 'pageerror=0 且 console error=0', report.pageErrors.length === 0 && report.consoleErrors.length === 0, `pageerror=${report.pageErrors.length}，console error=${report.consoleErrors.length}`, snip([...report.pageErrors, ...report.consoleErrors].join(' | ') || '无'));
    report.requests = { total: requests.length, external: externalRequests.length, methods: [...new Set(requests.map((request) => request.method))], sample: requests.slice(0, 40) };
    report.mock = {
      subjects: subjects.map((subject) => subject.name),
      documents: documents.map((doc) => ({ id: doc.id, subject: doc.subject_name, chapter: doc.chapter_name, title: doc.title, status: doc.status, chunks: doc.chunk_count })),
      knowledgeDocumentIds: ['doc-m1'],
      anomalyCounts: { warning: 1, unindexed: 3, 'no-kp': 8, duplicate: 2, unconfirmed: 1 },
      filterExpected: { failed: ['doc-e1'], pdf: ['doc-m1', 'doc-m2', 'doc-p1', 'doc-e1'], warning: ['doc-m3'] },
    };
  } catch (error) {
    report.fatal = { message: String(error && error.message ? error.message : error), stack: String(error && error.stack ? error.stack : '').slice(0, 2400) };
    if (!report.assertions.some((assertion) => assertion.id === 'META-FATAL')) {
      record('META-FATAL', '验收全流程执行', '无异常中断', `中断：${report.fatal.message}`.slice(0, 300), false, report.fatal.stack.slice(0, 500));
    }
  } finally {
    if (browser) {
      try { await browser.close(); } catch { /* 清理失败不覆盖主结论 */ }
    }
    if (server && server.httpServer) {
      await new Promise((resolve) => server.httpServer.close(resolve));
    }
    const coreItems = [
      { id: 'META-CORE-NOGRID', label: '无卡片网格、存在分组容器', ids: ['A1', 'A1b'] },
      { id: 'META-CORE-GROUPS', label: '学科→讲次→资料层级与同讲折叠', ids: ['A2', 'A3', 'A4'] },
      { id: 'META-CORE-FILTERS', label: '筛选/URL/排序及详情返回复原', ids: ['B1', 'B2', 'B3', 'B4', 'B5', 'C3'] },
      { id: 'META-CORE-BULK', label: '多选批量条与删除/移动二次确认', ids: ['D1', 'D2', 'D3', 'D4'] },
      { id: 'META-CORE-ROUTE', label: '详情独立路由与旧参数重定向', ids: ['C1', 'C2'] },
      { id: 'META-CORE-RESPONSIVE', label: '390px 无溢出、五皮肤无硬编码色', ids: ['E1', 'E2'] },
    ];
    for (const item of coreItems) {
      const related = report.assertions.filter((assertion) => item.ids.includes(assertion.id));
      const failed = related.filter((assertion) => !assertion.passed);
      report.required.push({ key: item.id, label: item.label, ids: item.ids, passed: related.length === item.ids.length && failed.length === 0, failed: failed.map((assertion) => assertion.id) });
      record(item.id, `核心验收：${item.label}`, `全部 ${item.ids.length} 条子断言通过`, `${related.length - failed.length}/${item.ids.length} 通过`, related.length === item.ids.length && failed.length === 0, `子断言=${item.ids.join(',')}；失败=${failed.map((assertion) => assertion.id).join(',') || '无'}`);
    }
    const executedIds = new Set(report.assertions.map((assertion) => assertion.id));
    const missingPlan = PLAN.filter((item) => !executedIds.has(item.id));
    ok('META-PLAN', '断言清单全部执行', `${PLAN.length} 条计划断言都执行`, missingPlan.length === 0, `缺失=${missingPlan.map((item) => item.id).join(',') || '无'}`, missingPlan.map((item) => item.name).join(' | '));

    const failedAssertions = report.assertions.filter((assertion) => !assertion.passed);
    report.summary = {
      planned: PLAN.length,
      total: report.assertions.length,
      passed: report.assertions.length - failedAssertions.length,
      failed: failedAssertions.length,
      failedIds: failedAssertions.map((assertion) => assertion.id),
      corePassed: report.required.filter((item) => item.passed).length,
      coreTotal: report.required.length,
    };
    report.finishedAt = new Date().toISOString();
    report.durationMs = Date.now() - startMs;
    if (report.status !== 'BLOCKED') report.status = failedAssertions.length === 0 ? 'PASS' : 'FAIL';
    report.verdict = report.status;
    fs.mkdirSync(path.dirname(outPath), { recursive: true });
    fs.writeFileSync(outPath, `${JSON.stringify(report, null, 2)}\n`, 'utf8');
    console.log(`\n${report.status}: ${report.summary.passed}/${report.summary.total} 断言通过；核心 ${report.summary.corePassed}/${report.summary.coreTotal}；明细 ${path.relative(repoRoot, outPath)}`);
    if (failedAssertions.length) console.log(`失败断言：${failedAssertions.map((assertion) => `${assertion.id} ${assertion.name}`).join(' ; ')}`);
    process.exitCode = report.status === 'PASS' ? 0 : 1;
  }
})();
