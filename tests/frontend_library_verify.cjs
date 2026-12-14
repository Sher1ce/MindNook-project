// Domain: 资. 资料库扁平列表 + 分类树独立验收（headless 浏览器 + 生产构建产物 + 全 mock 业务接口）。
//
// 运行：node tests/frontend_library_verify.cjs <playwright 模块路径> [--out <json>]
//       node tests/frontend_library_verify.cjs --list        # 只打印断言清单，不启动浏览器
//
// 约束：临时随机 preview 端口；拦截全部 API 并固定 mock 数据；不访问 8000、不读写 data/study.db。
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
const frontend = path.resolve(valueAfter('--frontend', path.join(repoRoot, 'frontend')));
const req = createRequire(path.join(frontend, 'package.json'));
const shotsDir = path.join(repoRoot, 'docs/audit');
const outPath = path.resolve(valueAfter('--out', path.join(shotsDir, 'library-verify.json')));
const playwrightPath = args.find((arg, index) => !arg.startsWith('--') && args[index - 1] !== '--out' && args[index - 1] !== '--frontend') || 'playwright';
const listOnly = args.includes('--list');

const {
  PLAN, THEMES, SHOTS, documents, sourceFileNames, handleMockApi, checkBuildFreshness,
} = require('./library_verify_data.cjs');
const sourceFilesToScan = sourceFileNames.map((file) => path.join(frontend, file));

if (listOnly) {
  console.log(`资料库 — 独立验收断言清单（${PLAN.length} 条）`);
  for (const item of PLAN) console.log(`  [${item.id}] ${item.name}`);
  process.exit(0);
}

const startMs = Date.now();
const report = {
  task: '资料库验收（扁平列表 + 分类树 + 预览抽屉 + 筛选 URL + 批量 + 独立详情路由）',
  script: 'tests/frontend_library_verify.cjs',
  status: 'RUNNING', startedAt: new Date(startMs).toISOString(), finishedAt: null, durationMs: 0,
  environment: {}, plan: PLAN, assertions: [], screenshots: [], mock: {}, requests: {},
  pageErrors: [], consoleErrors: [], fatal: null, required: [], summary: null,
};

function record(id, name, expected, actual, passed, evidence) {
  const entry = {
    id, name, expected: String(expected), actual: String(actual), passed: Boolean(passed),
    evidence: String(evidence === undefined || evidence === null ? '' : evidence).slice(0, 800),
    atMs: Date.now() - startMs,
  };
  report.assertions.push(entry);
  console.log(`${entry.passed ? 'PASS' : 'FAIL'} [${id}] ${entry.name} | 期望: ${entry.expected} | 实际: ${entry.actual}`);
  return entry.passed;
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
    const build = checkBuildFreshness(frontend);
    report.environment.distBuiltAt = build.distMs ? new Date(build.distMs).toISOString() : null;
    report.environment.featureSourceNewestAt = new Date(build.featureNewestMs).toISOString();
    report.environment.allSourceNewestAt = new Date(build.allNewestMs).toISOString();
    report.environment.sourceFileCount = build.sourceFileCount;
    ok(
      'ENV1', PLAN[0].name,
      'dist/index.html 不早于资料库源文件，且 bundle 含现行组件标记',
      build.ok,
      `dist=${report.environment.distBuiltAt || '缺失'} / 源最新=${report.environment.featureSourceNewestAt} / bundle标记=${build.bundleHasMarkers}`,
      `markers=${build.bundleMarkers.join(',')}`,
    );
    if (!build.ok) {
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

    await context.route('**/*', (route) => handleMockApi(route, base, requests, externalRequests));

    const toolbar = () => page.locator('div[role="toolbar"][aria-label="资料库工具栏"]');
    const filterBar = () => page.locator('section[aria-label="资料筛选"]');
    const docList = () => page.locator('.library-main ul').first();
    const docRows = () => page.locator('.library-main ul > li').filter({ has: page.locator('input[type="checkbox"][aria-label^="选择「"]') });
    const rowTitles = async () => docRows().evaluateAll((items) => items.map((li) => {
      const cb = li.querySelector('input[type="checkbox"][aria-label^="选择「"]');
      const label = cb?.getAttribute('aria-label') || '';
      const m = label.match(/^选择「(.+)」$/);
      return m ? m[1] : label;
    }));
    const params = () => new URL(page.url()).searchParams;

    async function waitLibrary() {
      await page.waitForSelector('div[role="toolbar"][aria-label="资料库工具栏"]', { timeout: 20000 });
      await page.waitForSelector('.library-main input[type="checkbox"][aria-label^="选择「"]', { timeout: 20000 });
      await page.waitForTimeout(400);
    }
    async function openFilterBar() {
      if ((await filterBar().count()) === 0) {
        await toolbar().getByRole('button', { name: /筛选/ }).click();
        await page.waitForSelector('section[aria-label="资料筛选"]', { timeout: 10000 });
      }
    }
    async function gotoLibrary(theme = 'paper') {
      await page.goto(`${base}/library?theme=${theme}`);
      await waitLibrary();
    }
    async function gotoDetail(id) {
      const title = documents.find((doc) => doc.id === id)?.title ?? '';
      await page.goto(`${base}/library/document/${encodeURIComponent(id)}`);
      await waitDetailTitle(id);
      await page.waitForTimeout(120);
      return title;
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
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.waitForTimeout(80);
      await page.screenshot({ path: target, fullPage: true });
      report.screenshots.push({ name, path: path.relative(repoRoot, target), bytes: fs.statSync(target).size });
    }

    // ---------- A 扁平列表 + 分类树 + 预览抽屉 ----------
    await gotoLibrary('paper');
    await screenshot('library-verify-1280-paper.png');

    const structure = await page.evaluate(() => {
      const aside = document.querySelector('aside[aria-label="分类导航"]');
      const rows = [...document.querySelectorAll('.library-main ul > li')].filter((li) => li.querySelector('input[aria-label^="选择「"]'));
      return {
        cardGrid: document.querySelectorAll('.library-doc-grid').length,
        interactiveCards: document.querySelectorAll('main .card-interactive').length,
        hasCategoryAside: Boolean(aside),
        asideText: aside ? aside.innerText : '',
        rowCount: rows.length,
        allHaveCheckbox: rows.every((li) => Boolean(li.querySelector('input[type="checkbox"]'))),
      };
    });
    const catsVisible = ['数学', '计算机', '英语'].every((name) => structure.asideText.includes(name));
    ok(
      'A1', PLAN[4].name,
      '无 .library-doc-grid/.card-interactive；扁平列表含 9 行且左侧分类导航展示 3 个分类',
      structure.cardGrid === 0 && structure.interactiveCards === 0 && structure.hasCategoryAside && catsVisible && structure.rowCount === 9 && structure.allHaveCheckbox,
      `cardGrid=${structure.cardGrid}，interactiveCards=${structure.interactiveCards}，分类树=${structure.hasCategoryAside}(${catsVisible})，行数=${structure.rowCount}`,
      snip(structure.asideText, 160),
    );

    // A2：点击左侧分类「数学」筛选，再点「返回全部」恢复
    const aside = page.locator('aside[aria-label="分类导航"]');
    await aside.getByRole('button', { name: /数学/ }).first().click();
    await page.waitForFunction(() => new URL(location.href).searchParams.get('category') === 'cat-math', { timeout: 10000 });
    await page.waitForTimeout(450);
    const mathTitles = await rowTitles();
    await page.getByRole('button', { name: '返回全部', exact: true }).click();
    await page.waitForFunction(() => !new URL(location.href).searchParams.has('category'), { timeout: 10000 });
    await page.waitForTimeout(450);
    const allTitlesAfter = await rowTitles();
    ok(
      'A2', PLAN[5].name,
      '点击分类「数学」写入 category=cat-math 并仅展示 4 份数学资料；点击「返回全部」恢复 9 份',
      mathTitles.length === 4 && mathTitles.includes('第1讲 极限（一）') && allTitlesAfter.length === 9,
      `数学分类行数=${mathTitles.length}，返回全部行数=${allTitlesAfter.length}`,
      mathTitles.join(' | '),
    );

    // A3：点击资料行打开预览抽屉，验证正文与详情入口，关闭抽屉
    await docList().getByRole('button', { name: /第1讲 极限（一）/ }).first().click();
    const drawer = page.getByRole('dialog', { name: '预览：第1讲 极限（一）' });
    await drawer.waitFor({ state: 'visible', timeout: 10000 });
    await page.waitForFunction(() => document.body.innerText.includes('正文预览：第1讲 极限（一）'), { timeout: 10000 });
    const drawerDetailHref = await drawer.locator('a[title="打开完整详情页"]').getAttribute('href');
    await screenshot('library-verify-1280-preview-drawer.png');
    await drawer.getByRole('button', { name: '关闭预览', exact: true }).click();
    await drawer.waitFor({ state: 'hidden', timeout: 10000 });
    ok(
      'A3', PLAN[6].name,
      '点击资料行打开预览抽屉，展示正文且详情链接指向 /library/document/doc-m1，可关闭',
      drawerDetailHref === '/library/document/doc-m1' && (await drawer.count()) === 0,
      `detailHref=${drawerDetailHref}，已关闭=${(await drawer.count()) === 0}`,
      '预览：第1讲 极限（一）',
    );

    // A4：扁平列表元数据与异常徽章
    const listText = await docList().innerText();
    const hasMeta = listText.includes('高等数学') && listText.includes('PDF') && listText.includes('12 段');
    const hasBadges = listText.includes('解析失败') && listText.includes('解析警告') && listText.includes('可合并');
    ok(
      'A4', PLAN[7].name,
      '扁平列表展示学科/类型/分块元数据及 解析失败/解析警告/可合并 徽章',
      hasMeta && hasBadges,
      `meta=${hasMeta}，badges=${hasBadges}`,
      snip(listText, 240),
    );

    // ---------- B 筛选：状态/类型/5 类异常/排序 + URL ----------
    await gotoLibrary('paper');
    await openFilterBar();
    const bar = filterBar();
    await bar.getByRole('button', { name: '解析失败', exact: true }).click();
    await page.waitForTimeout(180);
    const statusUrl = params().get('status');
    const failedBarText = await bar.innerText();
    const failedTitles = await rowTitles();
    ok(
      'B1', PLAN[8].name,
      '点「解析失败」→ URL status=failed，计数 1/9，仅「第1讲 阅读 真题」可见',
      statusUrl === 'failed' && /1 \/ 9 份/.test(failedBarText) && failedTitles.length === 1 && failedTitles[0] === '第1讲 阅读 真题',
      `url status=${statusUrl}，bar=${snip(failedBarText, 140)}，rows=${failedTitles.join(',')}`,
      `aria-pressed=${await bar.getByRole('button', { name: '解析失败', exact: true }).getAttribute('aria-pressed')}`,
    );

    await screenshot('library-verify-1280-filters.png');
    await bar.getByLabel('按类型筛选').selectOption('pdf');
    await page.waitForTimeout(180);
    const typeUrl = params().get('type');
    ok(
      'B2', PLAN[9].name,
      '叠加类型 pdf：URL 同时保留 status=failed 与 type=pdf，计数仍 1/9',
      statusUrl === 'failed' && typeUrl === 'pdf' && /1 \/ 9 份/.test(await bar.innerText()),
      `URL status=${statusUrl}，type=${typeUrl}`,
      `URL=${page.url()}`,
    );

    await bar.getByRole('button', { name: /质量体检/ }).click();
    await page.waitForTimeout(160);
    const anomalyLabels = ['解析警告', '未建索引', '未关联知识点', '疑似重复', '待确认归类'];
    const anomalyButtons = bar.locator('button[title]');
    const anomalyCount = await anomalyButtons.count();
    const anomalyTexts = await anomalyButtons.allInnerTexts();
    await bar.getByRole('button', { name: /解析警告/ }).click();
    await page.waitForTimeout(180);
    const anomalyUrl = params().get('anomaly');
    const emptyVisible = await page.getByRole('heading', { name: '当前筛选没有资料' }).isVisible();
    const emptyOk = anomalyUrl === 'warning' && emptyVisible && anomalyLabels.every((label) => anomalyTexts.some((text) => text.includes(label)));
    ok(
      'B3', PLAN[10].name,
      '5 类异常按钮齐全；status=failed + type=pdf + anomaly=warning 显示空结果态',
      anomalyCount === 5 && emptyOk,
      `异常按钮=${anomalyCount}，anomaly=${anomalyUrl}，空态=${emptyVisible}`,
      `URL=${page.url()}`,
    );

    await bar.getByRole('button', { name: '清空筛选' }).click();
    await page.waitForTimeout(200);
    const clearedParams = ['status', 'type', 'anomaly'].map((key) => params().get(key));
    const clearedRows = await rowTitles();
    ok(
      'B5', PLAN[12].name,
      '清空筛选：URL 移除 status/type/anomaly，列表回到 9 份',
      clearedParams.every((value) => value === null) && clearedRows.length === 9,
      `params=${JSON.stringify(clearedParams)}，rows=${clearedRows.length}`,
      `URL=${page.url()}`,
    );

    await openFilterBar();
    await bar.getByLabel('排序').selectOption('chunks');
    await page.waitForTimeout(180);
    const sortUrl = params().get('sort');
    const chunkTitles = await rowTitles();
    const chunkOrderOk = sortUrl === 'chunks' && chunkTitles.indexOf('第1讲 极限（一）') < chunkTitles.indexOf('第1讲 极限（二）');
    await bar.getByLabel('排序').selectOption('recent');
    await page.waitForTimeout(180);
    const recentTitles = await rowTitles();
    ok(
      'B4', PLAN[11].name,
      '按片段数排序：URL sort=chunks，极限（一）(12段) 排在 极限（二）(3段) 前；切回最近活动移除 sort 且复原',
      chunkOrderOk && params().get('sort') === null && recentTitles.indexOf('第1讲 极限（二）') < recentTitles.indexOf('第1讲 极限（一）'),
      `sort=${sortUrl}，chunks前二=${chunkTitles.slice(0, 2).join(',')}；recent前二=${recentTitles.slice(0, 2).join(',')}`,
      `URL=${page.url()}`,
    );

    // ---------- C 详情路由与筛选复原 ----------
    await gotoDetail('doc-m1');
    await screenshot('library-verify-document-detail.png');
    const detailInfo = await page.evaluate(() => ({
      h1: document.querySelector('main h1:not([data-page-fallback])')?.innerText.trim() ?? null,
      backHref: [...document.querySelectorAll('a')].find((anchor) => (anchor.innerText || '').includes('返回资料库'))?.getAttribute('href') ?? null,
      body: (document.querySelector('main')?.innerText || '').slice(0, 160),
    }));
    const detailRequested = requests.some((request) => request.method === 'GET' && request.url === '/api/documents/doc-m1');
    ok(
      'C1', PLAN[13].name,
      '直接打开 /library/document/doc-m1：h1 为资料标题、发出详情请求、返回链接指向 /library',
      detailInfo.h1 === '第1讲 极限（一）' && detailRequested && detailInfo.backHref === '/library',
      `h1=${detailInfo.h1}，detailRequest=${detailRequested}，back=${detailInfo.backHref}`,
      snip(detailInfo.body),
    );

    await page.goto(`${base}/library?document=doc-m1`);
    await page.waitForURL(/\/library\/document\/doc-m1$/, { timeout: 15000 });
    await waitDetailTitle('doc-m1');
    const redirectUrl = new URL(page.url());
    ok(
      'C2', PLAN[14].name,
      '旧 ?document=doc-m1 自动 replace 到 /library/document/doc-m1，且不再保留 document 参数',
      redirectUrl.pathname === '/library/document/doc-m1' && !redirectUrl.searchParams.has('document'),
      `path=${redirectUrl.pathname}，document 参数=${redirectUrl.searchParams.get('document')}`,
      page.url(),
    );

    await gotoLibrary('paper');
    await openFilterBar();
    await filterBar().getByRole('button', { name: '已就绪', exact: true }).click();
    await page.waitForTimeout(120);
    await filterBar().getByRole('button', { name: /质量体检/ }).click();
    await page.waitForTimeout(120);
    await filterBar().getByRole('button', { name: /待确认归类/ }).click();
    await page.waitForTimeout(180);
    const beforeDetailUrl = page.url();
    await docList().getByRole('button', { name: /待确认资料/ }).first().click();
    const e2Drawer = page.getByRole('dialog', { name: '预览：待确认资料' });
    await e2Drawer.waitFor({ state: 'visible', timeout: 10000 });
    await e2Drawer.locator('a[title="打开完整详情页"]').click();
    await page.waitForURL(/\/library\/document\/doc-e2$/, { timeout: 15000 });
    await waitDetailTitle('doc-e2');
    await page.getByRole('link', { name: '返回资料库' }).click();
    await page.waitForURL(/\/library\?.*status=ready/, { timeout: 15000 });
    await page.waitForSelector('section[aria-label="资料筛选"]', { timeout: 15000 });
    await page.waitForTimeout(450);
    const restored = {
      status: params().get('status'),
      anomaly: params().get('anomaly'),
      type: params().get('type'),
      pressed: await filterBar().getByRole('button', { name: '已就绪', exact: true }).getAttribute('aria-pressed'),
      anomalyPressed: await filterBar().getByRole('button', { name: /待确认归类/ }).getAttribute('aria-pressed'),
      bar: await filterBar().innerText(),
      rows: await rowTitles(),
    };
    ok(
      'C3', PLAN[15].name,
      '从列表（status=ready&anomaly=unconfirmed）经预览抽屉进详情再返回：URL 与筛选复原，仍只显示待确认资料',
      restored.status === 'ready' && restored.anomaly === 'unconfirmed' && restored.type === null
        && restored.pressed === 'true' && restored.anomalyPressed === 'true'
        && /1 \/ 9 份/.test(restored.bar) && restored.rows.length === 1 && restored.rows[0] === '待确认资料',
      `status=${restored.status}，anomaly=${restored.anomaly}，pressed=${restored.pressed}/${restored.anomalyPressed}，rows=${restored.rows.join(',')}`,
      `进入前=${beforeDetailUrl}`,
    );

    // ---------- D 多选批量 ----------
    await gotoLibrary('paper');
    for (const title of ['第1讲 极限（一）', '第1讲 极限（二）', '第2讲 导数', '第2讲 导数 讲义']) {
      await page.getByRole('checkbox', { name: `选择「${title}」` }).check({ force: true });
    }
    await page.waitForTimeout(200);
    const bulk = page.getByRole('region', { name: '批量操作' });
    const bulkText = await bulk.innerText();
    const bulkButtons = await bulk.getByRole('button').allInnerTexts();
    ok(
      'D1', PLAN[16].name,
      '勾选 4 份资料后出现批量条：已选 4 份 + 重解析/重建索引/移动分类/删除/取消选择',
      (await bulk.count()) === 1 && /已选 4 份/.test(bulkText) && ['重解析', '重建索引', '移动分类', '删除', '取消选择'].every((label) => bulkButtons.some((text) => text.includes(label))),
      `bulk=${snip(bulkText, 160)}，buttons=${bulkButtons.join('|')}`,
      '勾选 4 份高等数学资料',
    );

    await bulk.getByRole('button', { name: '删除', exact: true }).click();
    await page.waitForTimeout(200);
    const deleteDialog = page.locator('dialog[open]');
    const deleteHeading = await deleteDialog.getByRole('heading').innerText();
    const deleteText = await deleteDialog.innerText();
    const deleteConfirmLabel = await deleteDialog.getByRole('button', { name: '删除 4 份', exact: true }).count();
    await deleteDialog.getByRole('button', { name: '取消', exact: true }).click();
    await page.waitForTimeout(200);
    const deleteClosed = (await page.locator('dialog[open]').count()) === 0;
    ok(
      'D2', PLAN[17].name,
      '删除弹二次确认：标题「批量删除资料」，写明 4 份与不可撤销，确认按钮「删除 4 份」；取消可关闭',
      deleteHeading.includes('批量删除资料') && /4 份/.test(deleteText) && /无法撤销/.test(deleteText) && deleteConfirmLabel === 1 && deleteClosed,
      `heading=${deleteHeading}，确认按钮=${deleteConfirmLabel}，关闭=${deleteClosed}`,
      snip(deleteText, 220),
    );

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
    ok(
      'D3', PLAN[18].name,
      '移动弹目标对话框「移动 4 份资料」，含目标学科选择；未选学科时「确认移动」禁用；可关闭',
      moveHeading.includes('移动 4 份资料') && Boolean(targetSelect) && targetSelect.value === '' && moveConfirmDisabled && (await page.locator('dialog[open]').count()) === 0,
      `heading=${moveHeading}，selects=${JSON.stringify(moveFields)}，confirmDisabled=${moveConfirmDisabled}`,
      '未提交移动',
    );

    await bulk.getByRole('button', { name: '取消选择' }).click();
    await page.waitForTimeout(160);
    const destructive = requests.filter((request) => /^\/api\/documents(\/|$)/.test(request.url.replace(/\?.*$/, '')) && ['DELETE', 'PATCH', 'PUT'].includes(request.method));
    ok(
      'D4', PLAN[19].name,
      '取消确认期间没有发出删除/移动等写请求，批量条可取消',
      (await page.getByRole('region', { name: '批量操作' }).count()) === 0 && destructive.length === 0,
      `bulk 关闭=${(await page.getByRole('region', { name: '批量操作' }).count()) === 0}，写请求=${destructive.length}`,
      destructive.map((request) => `${request.method} ${request.url}`).join(' | ') || '无',
    );

    // ---------- E 390px + 双公开主题 ----------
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
        toolbar: box('div[role="toolbar"][aria-label="资料库工具栏"]'),
        list: box('.library-main ul'),
        viewport: window.innerWidth,
      };
    });
    const mobileFits = [mobile.toolbar, mobile.list].every((item) => item && item.left >= 0 && item.right <= mobile.viewport + 1 && item.width > 0);
    ok(
      'E1', PLAN[20].name,
      '390px 无横向溢出，工具栏与资料列表都在视口内',
      mobile.overflow === false && mobileFits,
      `overflow=${mobile.overflow}，toolbar=${JSON.stringify(mobile.toolbar)}，list=${JSON.stringify(mobile.list)}`,
      `viewport=${mobile.viewport}`,
    );
    await screenshot('library-verify-390-paper.png');

    await page.setViewportSize({ width: 1280, height: 1000 });
    const themeResults = [];
    const themeColors = {};
    for (const theme of THEMES) {
      await gotoLibrary(theme);
      const result = await page.evaluate(() => {
        const barEl = document.querySelector('div[role="toolbar"][aria-label="资料库工具栏"]');
        const style = barEl ? getComputedStyle(barEl) : null;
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
    ok(
      'E2', PLAN[21].name,
      '双公开主题 data-theme 生效、1280 无溢出；资料库组件源码无硬编码 hex/rgb/hsl，且双主题计算色互不相同',
      themesOk && colorMatches.length === 0 && signatures.size >= 2,
      `主题=${themeResults.map((result) => `${result.expected}:${result.overflow ? '溢出' : 'ok'}`).join(' | ')}；源码命中=${colorMatches.join(' ; ') || '无'}；签名=${signatures.size}`,
      [...signatures].join(' ; '),
    );

    // ---------- F 截图与环境 ----------
    const shotChecks = SHOTS.map((name) => {
      const file = path.join(shotsDir, name);
      return { name, exists: fs.existsSync(file), bytes: fs.existsSync(file) ? fs.statSync(file).size : 0 };
    });
    ok('F1', PLAN[22].name, '5 张截图都存在且 >5KB', shotChecks.every((item) => item.exists && item.bytes > 5000), shotChecks.map((item) => `${item.name}:${item.bytes}B`).join(' | '), shotsDir);
    ok('ENV3', PLAN[2].name, '外部请求 0（所有请求 origin 都是临时 preview）', externalRequests.length === 0, `外部请求=${externalRequests.length}`, snip(externalRequests.join(' | ') || '无'));
    ok('ENV4', PLAN[3].name, 'pageerror=0 且 console error=0', report.pageErrors.length === 0 && report.consoleErrors.length === 0, `pageerror=${report.pageErrors.length}，console error=${report.consoleErrors.length}`, snip([...report.pageErrors, ...report.consoleErrors].join(' | ') || '无'));
    report.requests = { total: requests.length, external: externalRequests.length, methods: [...new Set(requests.map((request) => request.method))], sample: requests.slice(0, 40) };
  } catch (error) {
    report.fatal = { message: String(error && error.message ? error.message : error), stack: String(error && error.stack ? error.stack : '').slice(0, 2400) };
    if (!report.assertions.some((assertion) => assertion.id === 'META-FATAL')) {
      record('META-FATAL', '验收全流程执行', '无异常中断', `中断：${report.fatal.message}`.slice(0, 300), false, report.fatal.stack.slice(0, 500));
    }
  } finally {
    if (browser) { try { await browser.close(); } catch { /* ignore */ } }
    if (server && server.httpServer) await new Promise((resolve) => server.httpServer.close(resolve));
    const coreItems = [
      { id: 'META-CORE-NOGRID', label: '无卡片网格、扁平列表与分类树', ids: ['A1', 'A2'] },
      { id: 'META-CORE-PREVIEW', label: '预览抽屉与扁平元数据/异常徽章', ids: ['A3', 'A4'] },
      { id: 'META-CORE-FILTERS', label: '筛选/URL/排序及详情返回复原', ids: ['B1', 'B2', 'B3', 'B4', 'B5', 'C3'] },
      { id: 'META-CORE-BULK', label: '多选批量条与删除/移动二次确认', ids: ['D1', 'D2', 'D3', 'D4'] },
      { id: 'META-CORE-ROUTE', label: '详情独立路由与旧参数重定向', ids: ['C1', 'C2'] },
      { id: 'META-CORE-RESPONSIVE', label: '390px 无溢出、双主题无硬编码色', ids: ['E1', 'E2'] },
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
