// Domain: 资. Q8「学科档案重构」独立验收（headless 浏览器 + 生产构建产物 + 全 mock 业务接口）。
//
// 为什么用 headless 浏览器而不是 esbuild + hooks stub：
//   本次四条验收标准（大类分组 / 学科为行不是卡片 / 课程折叠在学科行下 / 未分类入口按数据显隐）
//   都是「渲染后的 DOM 结构与真实布局」问题。hooks stub 只能看 React 元素树，看不到
//   grid 列宽、行高、圆角/阴影、hidden 面板、折叠后的可见性，也无法验证「课程在学科行内、
//   不在行网格里」这类祖先/兄弟关系；浏览器验收能同时产出截图与计算样式证据。
//
// 运行：node tests/frontend_q8_subjects_verify.cjs <playwright 模块路径> [--out <json>]
//       node tests/frontend_q8_subjects_verify.cjs --list        # 只打印断言清单，不启动浏览器
//
// 约束：临时随机 preview 端口；拦截全部 API 并固定 mock 数据；不访问 8000、不读写 data/study.db。
// 跑之前必须先 `cd frontend && npm run build`：脚本会校验 dist 不早于源码，否则判 BLOCKED，
// 避免拿旧构建产物出假证据。
'use strict';

const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
const { pathToFileURL } = require('node:url');
const { execFileSync } = require('node:child_process');

const repoRoot = path.resolve(__dirname, '..');
const frontend = path.join(repoRoot, 'frontend');
const req = createRequire(path.join(frontend, 'package.json'));
const shotsDir = path.join(repoRoot, 'docs/audit');

const args = process.argv.slice(2);
const valueAfter = (flag, fallback) => {
  const index = args.indexOf(flag);
  return index >= 0 && args[index + 1] ? args[index + 1] : fallback;
};
const outPath = path.resolve(valueAfter('--out', path.join(shotsDir, 'q8-verify.json')));
const playwrightPath = args.find((arg, index) => !arg.startsWith('--') && args[index - 1] !== '--out') || 'playwright';
const listOnly = args.includes('--list');

// 断言清单：执行结束时逐条核对是否真的落地，防止「计划写了但没跑」。
const PLAN = [
  { id: 'ENV1', name: '构建产物不早于源码（避免旧 dist 出假证据）' },
  { id: 'ENV2', name: '临时 preview 端口，不与 8000 同源' },
  { id: 'ENV3', name: '全部业务请求被 mock 拦截，外部请求为 0' },
  { id: 'ENV4', name: '页面脚本错误与控制台错误为 0' },
  { id: 'A1', name: '页面标题唯一「学科档案」' },
  { id: 'A2', name: '学科总览依赖的 6 类接口都真实请求过' },
  { id: 'B1', name: '大类分组存在（数量与分类树一致）' },
  { id: 'B2', name: '分组名称与顺序正确（未分类兜底在最后）' },
  { id: 'B3', name: '组头统计（学科数 / 资料数）由数据算出' },
  { id: 'B4', name: '每个学科归属到正确的大类面板' },
  { id: 'B5', name: '分组可折叠且只影响自己' },
  { id: 'B6', name: '分组随分类数据变化（反静态硬编码）' },
  { id: 'C1', name: '每个学科渲染为一行 li，而不是独立卡片' },
  { id: 'C2', name: '行容器无圆角/无阴影/透明底，外层是唯一面板' },
  { id: 'C3', name: '行与表头共用列网格（7 列 + sticky 表头）' },
  { id: 'C4', name: '行高紧凑且一致（≤64px，差异≤4px）' },
  { id: 'C5', name: '每行有学科详情链接与操作菜单' },
  { id: 'C6', name: '所有学科行共享同一个列表容器' },
  { id: 'D1', name: '课程入口在学科行内部' },
  { id: 'D2', name: '课程默认收起，不渲染课程链接' },
  { id: 'D3', name: '展开后课程链接在学科行内、行网格之外' },
  { id: 'D4', name: '课程不是与学科平级的行' },
  { id: 'D5', name: '课程入口数量与课程数据一致（无课程不显示入口）' },
  { id: 'D6', name: '展开一个学科不影响其他学科' },
  { id: 'D7', name: '再次点击可收起课程' },
  { id: 'D8', name: '无归属课程不出现在本页' },
  { id: 'E1', name: '未分类有数据时入口显示且指向资料库未分类筛选' },
  { id: 'E2', name: '未分类有数据时显示真实数量（2 份）' },
  { id: 'E3', name: '未分类数量随数据变化（1 份）' },
  { id: 'E4', name: '未分类为 0 时入口隐藏' },
  { id: 'E5', name: '隐藏是数据驱动：仍请求未分类资料且未分类学科分组保留' },
  { id: 'E6', name: '未分类入口是页面级入口，不在分组列表内' },
  { id: 'F1', name: '390px 无横向溢出' },
  { id: 'F2', name: '390px 分组/学科行/课程折叠仍可用' },
  { id: 'F3', name: '截图证据落盘（桌面/展开/空态/移动/卡通）' },
];

if (listOnly) {
  console.log(`Q8 学科档案 — 独立验收断言清单（${PLAN.length} 条）`);
  for (const item of PLAN) console.log(`  [${item.id}] ${item.name}`);
  process.exit(0);
}

const startMs = Date.now();
const report = {
  task: 'Q8 学科档案重构验收（分组列表 + 课程折叠 + 未分类入口显隐）',
  script: 'tests/frontend_q8_subjects_verify.cjs',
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
  console.log(`${entry.passed ? 'PASS' : 'FAIL'} [${id}] ${name} | 期望: ${entry.expected} | 实际: ${entry.actual}`);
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

async function writeReport() {
  fs.mkdirSync(path.dirname(outPath), { recursive: true });
  fs.writeFileSync(outPath, `${JSON.stringify(report, null, 2)}\n`, 'utf8');
}

// ---- mock 数据：期望值全部由这里反推，不抄实现里的文案 ----
const NOW = Date.now();
const iso = (daysAgo) => new Date(NOW - daysAgo * 86_400_000).toISOString();

const categories = [
  {
    id: 'cat-math', parent_id: null, name: '数学', sort: 0,
    children: [{ id: 'cat-calc', parent_id: 'cat-math', name: '高等数学', sort: 0, children: [] }],
  },
  {
    id: 'cat-cs', parent_id: null, name: '计算机', sort: 1,
    children: [{ id: 'cat-py', parent_id: 'cat-cs', name: '蓝山（Python）', sort: 0, children: [] }],
  },
  { id: 'cat-en', parent_id: null, name: '英语', sort: 2, children: [] },
];

const baseSubjects = [
  { id: 's-calc', name: '高等数学', description: '', category_id: 'cat-calc', document_count: 10, chunk_count: 240, created_at: iso(40) },
  { id: 's-lin', name: '线性代数', description: '矩阵与特征值', category_id: 'cat-math', document_count: 4, chunk_count: 60, created_at: iso(30) },
  { id: 's-py', name: '蓝山 · Python 智能体', description: '异步与并发', category_id: 'cat-py', document_count: 4, chunk_count: 35, created_at: iso(20) },
  { id: 's-en', name: '英语四级', description: '', category_id: 'cat-en', document_count: 3, chunk_count: 12, created_at: iso(12) },
  { id: 's-free', name: '我的研究', description: '临时资料', category_id: null, document_count: 2, chunk_count: 8, created_at: iso(3) },
];

const mastery = {
  subjects: [
    { id: 's-calc', name: '高等数学', total: 40, levels: { 没接触过: 10, 见过: 5, 能跟做: 5, 能独立做: 10, 熟练稳定: 8, 能讲明白: 2 } },
    { id: 's-lin', name: '线性代数', total: 0, levels: {} },
    { id: 's-py', name: '蓝山 · Python 智能体', total: 20, levels: { 没接触过: 15, 能独立做: 5 } },
    { id: 's-en', name: '英语四级', total: 12, levels: { 没接触过: 12 } },
    { id: 's-free', name: '我的研究', total: 0, levels: {} },
  ],
  points: [
    { id: 'kp-calc-1', name: '极限的定义', subject_id: 's-calc', subject_name: '高等数学', status: '能独立做', evidence_count: 3, wrong_count: 0, last_activity_at: iso(2), heat: 3 },
    { id: 'kp-en-1', name: '虚拟语气', subject_id: 's-en', subject_name: '英语四级', status: '没接触过', evidence_count: 0, wrong_count: 0, last_activity_at: iso(1), heat: 0 },
  ],
  weak: [],
  summary: { total: 72, mastered: 25, learning: 10, untouched: 37, accuracy_7d: null },
};

const due = [
  { id: 's-calc', name: '高等数学', due_today: 3 },
  { id: 's-en', name: '英语四级', due_today: 0 },
];

const courses = [
  { id: 'course-py-1', title: '蓝山 · Python 智能体实战', subject_id: 's-py', status: 'active', total_lessons: 4, completed_lessons: 1, percent: 25, source_document_ids: [], created_at: iso(10) },
  { id: 'course-py-2', title: '蓝山 · Python 异步编程', subject_id: 's-py', status: 'draft', total_lessons: 3, completed_lessons: 0, percent: 0, source_document_ids: [], created_at: iso(9) },
  { id: 'course-en-1', title: '英语四级冲刺', subject_id: 's-en', status: 'active', total_lessons: 6, completed_lessons: 2, percent: 33, source_document_ids: [], created_at: iso(7) },
  { id: 'course-orphan', title: '独立课程', subject_id: null, status: 'active', total_lessons: 2, completed_lessons: 0, percent: 0, source_document_ids: [], created_at: iso(8) },
];

const state = {
  unclassifiedCount: 2,
  calcCategory: 'cat-calc', // B6 时临时改成 cat-py，验证分组来自数据而不是写死
};

const subjectsNow = () => baseSubjects.map((subject) => ({
  ...subject,
  category_id: subject.id === 's-calc' ? state.calcCategory : subject.category_id,
  color: '#496989', icon: '📐',
}));

const looseDocument = (index) => ({
  id: `doc-loose-${index}`, title: `未归类资料 ${index}`, subject_id: null, source_type: 'text',
  status: 'ready', chunk_count: 1, char_count: 10, tags: [], created_at: iso(1), warnings: [],
});

/** 从 mock 分类树 + mock 学科独立重算「应该有哪些分组、每组有哪些学科」，用于反推期望值。 */
function expectedGroups() {
  const flat = new Map();
  const rootOrder = new Map();
  const visit = (node, parentId) => {
    flat.set(node.id, { ...node, parent_id: parentId });
    if (parentId === null) rootOrder.set(node.id, rootOrder.size);
    (node.children || []).forEach((child) => visit(child, node.id));
  };
  categories.forEach((root) => visit(root, null));
  const buckets = new Map();
  for (const subject of subjectsNow()) {
    let node = subject.category_id ? flat.get(subject.category_id) : null;
    while (node && node.parent_id) node = flat.get(node.parent_id);
    const key = node ? node.id : '__unassigned';
    if (!buckets.has(key)) {
      buckets.set(key, {
        id: key,
        name: node ? node.name : '未分类学科',
        order: node ? rootOrder.get(node.id) : Number.MAX_SAFE_INTEGER,
        subjectIds: [],
        documents: 0,
      });
    }
    const bucket = buckets.get(key);
    bucket.subjectIds.push(subject.id);
    bucket.documents += subject.document_count;
  }
  return [...buckets.values()].sort((left, right) => left.order - right.order);
}

function groupNameFrom(text) {
  const match = String(text || '').match(/^(.*?)\s+\d+ 个学科 · \d+ 份资料$/);
  return match ? match[1] : String(text || '').trim();
}

let server = null;
let browser = null;
let base = '';

(async () => {
  fs.mkdirSync(shotsDir, { recursive: true });
  report.environment = {
    node: process.version,
    platform: process.platform,
    gitCommit: git(['rev-parse', '--short', 'HEAD']),
    gitBranch: git(['rev-parse', '--abbrev-ref', 'HEAD']),
    gitDirtyFiles: (git(['status', '--porcelain']) || '').split('\n').filter(Boolean).length,
  };

  try {
    // ENV1：校验 preview 用的 dist 确实是 Q8 交付代码构建的。
    // 工作区还有其他人未提交的前端改动（首页重构等），所以不能要求「全仓源码都早于 dist」，
    // 也不能在此刻重新构建（会把不属于 Q8 的在途改动混进验收物）。
    // 做法：只要求 Q8 四个交付源文件都早于 dist，并确认 bundle 里含 Q8 组件标记；
    // 全仓最新修改时间与晚于 dist 的非 Q8 文件照实写进 environment，供 Lead 复核。
    const distIndex = path.join(frontend, 'dist/index.html');
    const featureSourceFiles = [
      'src/pages/SubjectsPage.tsx',
      'src/components/subject/SubjectArchiveList.tsx',
      'src/components/subject/useSubjectsOverview.ts',
      'src/components/library/LibraryEmptyState.tsx',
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
    const bundleMarkers = ['学科分组列表', '门课程', '未分类资料'];
    const bundleHasQ8 = bundleMarkers.every((marker) => bundleText.includes(marker));
    report.environment.distBuiltAt = distMs ? new Date(distMs).toISOString() : null;
    report.environment.featureSourceNewestAt = new Date(featureNewestMs).toISOString();
    report.environment.allSourceNewestAt = new Date(allNewestMs).toISOString();
    report.environment.sourceFileCount = allSourceFiles.length;
    report.environment.newerUnrelatedSources = newerUnrelated.slice(0, 20);
    ok(
      'ENV1', PLAN[0].name,
      'dist 不早于 Q8 四个交付源文件，且 dist bundle 含 Q8 组件标记',
      Boolean(distMs) && distMs >= featureNewestMs && bundleHasQ8,
      `dist=${report.environment.distBuiltAt || '缺失'} / Q8源最新=${report.environment.featureSourceNewestAt} / 全仓源最新=${report.environment.allSourceNewestAt} / bundle标记=${bundleHasQ8}`,
      `dist晚于Q8源=${Boolean(distMs) && distMs >= featureNewestMs}；命中标记=${bundleMarkers.join(',')}；晚于dist的非Q8文件=${newerUnrelated.slice(0, 8).join(',') || '无'}`,
    );
    if (!distMs || distMs < featureNewestMs || !bundleHasQ8) {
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

    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, serviceWorkers: 'block' });
    const page = await context.newPage();
    page.setDefaultTimeout(20000);

    const requests = [];
    const externalRequests = [];
    const documentRequests = [];
    page.on('pageerror', (error) => report.pageErrors.push(error.message));
    page.on('console', (message) => {
      if (message.type() === 'error') report.consoleErrors.push(message.text());
    });

    await context.route('**/*', async (route) => {
      const url = new URL(route.request().url());
      if (url.origin !== base) {
        externalRequests.push(url.href);
        return route.abort();
      }
      if (!url.pathname.startsWith('/api/')) return route.continue();
      const endpoint = url.pathname;
      const search = url.search;
      requests.push(`${endpoint}${search}`);
      const reply = (payload) => route.fulfill({ json: payload });

      if (endpoint === '/api/subjects') return reply(subjectsNow());
      if (endpoint === '/api/categories/tree') return reply({ items: categories, total: categories.length });
      if (endpoint === '/api/mastery/map') return reply(mastery);
      if (endpoint === '/api/review/subjects') return reply(due);
      if (endpoint === '/api/courses') return reply(courses);
      if (endpoint === '/api/documents') {
        if (url.searchParams.get('subject_id') === 'none') {
          documentRequests.push(`${endpoint}${search}`);
          return reply(Array.from({ length: state.unclassifiedCount }, (_, index) => looseDocument(index)));
        }
        return reply([]);
      }
      if (endpoint === '/api/health') return reply({ status: 'ok', llm_mode: 'fake' });
      if (endpoint === '/api/stats') return reply({ subjects: 5, documents: 40, chunks: 300, quizzes: 0, review_due: 0, cards: 0, knowledge_points: 80 });
      if (endpoint === '/api/today') {
        const empty = { count: 0, estimated_minutes: 0, entry_url: '/practice', items: [] };
        return reply({ date: '2026-11-15', generated_at: iso(0), total: 0, estimated_minutes: 0, reviews: empty, words: empty, knowledge_points: empty, completed: false });
      }
      if (endpoint === '/api/learning/plan') return reply({ day: '2026-11-15', tasks: [], total_minutes: 0, mode: 'normal' });
      if (endpoint === '/api/learning/suggest') return reply({ suggestion: null });
      if (endpoint.startsWith('/api/learning/insights/')) return reply({ summary: '', suggestion: '', days_active: 0, events: 0, learned_blocks: 0, answered: 0, correct: 0 });
      if (endpoint === '/api/quotes/today') return reply({});
      return reply([]);
    });

    async function waitReady() {
      await page.waitForFunction(() => document.querySelectorAll('main h2 > button[aria-controls]').length > 0, null, { timeout: 20000 });
      await page.waitForSelector('main a[href^="/subjects/"]', { timeout: 20000 });
      await page.waitForFunction(() => !(document.querySelector('main')?.innerText || '').includes('加载学科中'));
      await page.waitForTimeout(80);
    }
    async function gotoSubjects(theme = 'paper') {
      await page.goto(`${base}/subjects?theme=${theme}`);
      await waitReady();
    }
    async function reloadSubjects() {
      await page.reload();
      await waitReady();
    }
    async function screenshot(name) {
      const target = path.join(shotsDir, name);
      await page.screenshot({ path: target, fullPage: true });
      report.screenshots.push({ name, path: path.relative(repoRoot, target), bytes: fs.statSync(target).size });
    }

    // ---------- 初始加载 ----------
    await gotoSubjects('paper');
    await screenshot('q8-verify-desktop.png');

    const headingCount = await page.locator('main h1:not([data-page-fallback])').count();
    const headingText = headingCount ? await page.locator('main h1:not([data-page-fallback])').first().innerText() : '';
    ok('A1', PLAN[4].name, 'main 内真实 h1 恰好 1 个且文本为「学科档案」', headingCount === 1 && headingText.trim() === '学科档案', `h1 数量=${headingCount}，文本=${snip(headingText)}`, '排除 Layout 的 sr-only 兜底 h1');

    const requiredEndpoints = [
      { id: '/api/subjects', hit: (request) => request === '/api/subjects' },
      { id: '/api/categories/tree', hit: (request) => request.startsWith('/api/categories/tree') },
      { id: '/api/mastery/map', hit: (request) => request.startsWith('/api/mastery/map') },
      { id: '/api/review/subjects', hit: (request) => request === '/api/review/subjects' },
      { id: '/api/courses', hit: (request) => request === '/api/courses' },
      { id: '/api/documents?subject_id=none', hit: (request) => request === '/api/documents?subject_id=none' },
    ];
    const missingEndpoints = requiredEndpoints.filter((item) => !requests.some(item.hit)).map((item) => item.id);
    ok('A2', PLAN[5].name, '6 类数据接口各至少请求 1 次', missingEndpoints.length === 0, `缺失=${missingEndpoints.join(' | ') || '无'}`, snip(requests.join(' ; '), 320));

    // ---------- B 大类分组 ----------
    const groupSnapshot = () => page.evaluate(() => [...document.querySelectorAll('main h2 > button[aria-controls]')].map((button) => {
      const panelId = button.getAttribute('aria-controls');
      const panel = panelId ? document.getElementById(panelId) : null;
      return {
        text: (button.innerText || '').replace(/\s+/g, ' ').trim(),
        expanded: button.getAttribute('aria-expanded'),
        controls: panelId,
        panelHidden: panel ? panel.hasAttribute('hidden') : null,
        panelChildTags: panel ? [...panel.children].map((child) => child.tagName) : null,
        subjects: panel ? [...panel.querySelectorAll('a[href^="/subjects/"]')].map((anchor) => anchor.getAttribute('href')) : [],
        html: button.outerHTML.slice(0, 200),
      };
    }));

    let groups = await groupSnapshot();
    const groupsExpected = expectedGroups();
    eq('B1', PLAN[6].name, groupsExpected.length, groups.length, snip(groups.map((group) => group.text).join(' | ')));
    eq('B2', PLAN[7].name, groupsExpected.map((group) => group.name), groups.map((group) => groupNameFrom(group.text)), snip(groups.map((group) => group.text).join(' | ')));

    const headerStats = groups.map((group) => {
      const match = group.text.match(/(\d+) 个学科 · (\d+) 份资料/);
      return match ? { subjects: Number(match[1]), documents: Number(match[2]) } : null;
    });
    const expectedStats = groupsExpected.map((group) => ({ subjects: group.subjectIds.length, documents: group.documents }));
    eq('B3', PLAN[8].name, expectedStats, headerStats, snip(groups.map((group) => group.text).join(' | ')));

    const panelSubjects = groups.map((group) => group.subjects.map((href) => decodeURIComponent(href.split('/').pop())));
    eq('B4', PLAN[9].name, groupsExpected.map((group) => group.subjectIds), panelSubjects, snip(groups.map((group) => `${groupNameFrom(group.text)}=${group.subjects.join(',')}`).join(' ; ')));

    // B5：收起「数学」分组——面板必须真的隐藏，其他分组学科仍可见，再展开恢复。
    const mathButton = page.locator('main h2 > button[aria-controls]').first();
    await mathButton.click();
    await page.waitForFunction(() => document.querySelector('main h2 > button[aria-controls]')?.getAttribute('aria-expanded') === 'false');
    await page.waitForTimeout(100);
    const collapsedGroups = await groupSnapshot();
    const mathCollapsedOk = collapsedGroups[0].expanded === 'false' && collapsedGroups[0].panelHidden === true;
    const mathRowHidden = !(await page.locator('main a[href="/subjects/s-calc"]').isVisible());
    const otherRowVisible = await page.locator('main a[href="/subjects/s-py"]').isVisible();
    await page.locator('main h2 > button[aria-controls]').first().click();
    await page.waitForFunction(() => document.querySelector('main h2 > button[aria-controls]')?.getAttribute('aria-expanded') === 'true');
    await page.waitForTimeout(100);
    const mathRowBack = await page.locator('main a[href="/subjects/s-calc"]').isVisible();
    ok('B5', PLAN[10].name, '收起后 aria-expanded=false + 面板 hidden + 本组学科不可见；其他组仍可见；再展开恢复', mathCollapsedOk && mathRowHidden && otherRowVisible && mathRowBack, `aria=${collapsedGroups[0].expanded}，panelHidden=${collapsedGroups[0].panelHidden}，本组隐藏=${mathRowHidden}，其他组可见=${otherRowVisible}，恢复=${mathRowBack}`, collapsedGroups[0].html);

    // B6：把「高等数学」临时改挂到计算机分类，刷新后应整组移动——证明分组来自分类接口而非写死。
    state.calcCategory = 'cat-py';
    await reloadSubjects();
    const regrouped = await groupSnapshot();
    const regroupExpected = expectedGroups();
    const regroupNames = regrouped.map((group) => groupNameFrom(group.text));
    const regroupPanels = regrouped.map((group) => group.subjects.map((href) => decodeURIComponent(href.split('/').pop())));
    const mathGroupIndex = regroupExpected.findIndex((group) => group.name === '数学');
    const csGroupIndex = regroupExpected.findIndex((group) => group.name === '计算机');
    const movementOk = regroupNames.join('|') === regroupExpected.map((group) => group.name).join('|')
      && regroupPanels[mathGroupIndex].join(',') === 's-lin'
      && regroupPanels[csGroupIndex].join(',') === 's-calc,s-py';
    const regroupStats = regrouped.map((group) => group.text);
    const regroupHeadersOk = groupNameFrom(regrouped[mathGroupIndex].text) === '数学' && /1 个学科 · 4 份资料/.test(regrouped[mathGroupIndex].text);
    ok('B6', PLAN[11].name, '高等数学从数学组移到计算机组，数学组变为 1 个学科 / 4 份资料', movementOk && regroupHeadersOk, `分组=${regroupNames.join(' | ')}；数学=${regroupStats[mathGroupIndex]}；计算机=${regroupStats[csGroupIndex]}`, snip(regroupStats.join(' ; ')));
    state.calcCategory = 'cat-calc';
    await reloadSubjects();

    // ---------- C 学科行（非卡片） ----------
    const rowSnapshot = () => page.evaluate(() => {
      const groupSection = [...document.querySelectorAll('main section')].find((section) => section.querySelector('h2 button[aria-controls]'));
      const sectionStyle = groupSection ? getComputedStyle(groupSection) : null;
      return [...document.querySelectorAll('main a[href^="/subjects/"]')].map((anchor) => {
        const row = anchor.closest('li');
        const grid = row ? row.firstElementChild : null;
        const style = grid ? getComputedStyle(grid) : null;
        const rect = grid ? grid.getBoundingClientRect() : null;
        const menu = row ? row.querySelector('button[aria-haspopup="menu"]') : null;
        return {
          href: anchor.getAttribute('href'),
          label: (anchor.innerText || '').trim(),
          rowTag: row ? row.tagName : null,
          parentTag: row && row.parentElement ? row.parentElement.tagName : null,
          inGroupSection: Boolean(groupSection && row && groupSection.contains(row)),
          radius: style ? style.borderTopLeftRadius : null,
          shadow: style ? style.boxShadow : null,
          background: style ? style.backgroundColor : null,
          display: style ? style.display : null,
          columns: style ? style.gridTemplateColumns : null,
          height: rect ? Math.round(rect.height) : 0,
          width: rect ? Math.round(rect.width) : 0,
          menuLabel: menu ? menu.getAttribute('aria-label') : null,
          sectionTag: groupSection ? groupSection.tagName : null,
          listRadius: sectionStyle ? sectionStyle.borderTopLeftRadius : null,
          listBorder: sectionStyle ? sectionStyle.borderTopWidth : null,
        };
      });
    });

    const rows = await rowSnapshot();
    const rowsExpected = expectedGroups().reduce((total, group) => total + group.subjectIds.length, 0);
    const rowsAreListItems = rows.every((row) => row.rowTag === 'LI' && row.parentTag === 'UL' && row.inGroupSection);
    ok('C1', PLAN[12].name, `${rowsExpected} 行；每行都是分组面板 ul 下的 li，且全部在同一列表 section 内`, rows.length === rowsExpected && rowsAreListItems, `行数=${rows.length}，结构=${rows.map((row) => `${row.rowTag}/${row.parentTag}/${row.inGroupSection}`).join(',')}`, snip(rows.map((row) => row.href).join(' | ')));

    const transparent = (value) => value === 'rgba(0, 0, 0, 0)' || value === 'transparent';
    const cardless = rows.every((row) => row.radius === '0px' && row.shadow === 'none' && transparent(row.background));
    const panelLike = rows.every((row) => Number.parseFloat(row.listRadius) >= 8 && Number.parseFloat(row.listBorder) >= 1);
    ok('C2', PLAN[13].name, '行圆角 0px、无阴影、透明底；唯一外层容器有圆角与边框', cardless && panelLike, `行 radius=${[...new Set(rows.map((row) => row.radius))].join('/')}，shadow=${[...new Set(rows.map((row) => row.shadow))].join('/')}，bg=${[...new Set(rows.map((row) => row.background))].join('/')}，列表 radius=${rows[0]?.listRadius}，border=${rows[0]?.listBorder}`, snip(rows[0]?.label));

    const headerSnapshot = await page.evaluate(() => {
      const main = document.querySelector('main');
      const header = main.querySelector('[data-list-header]')
        || [...main.querySelectorAll('div[aria-hidden="true"]')].find((element) => element.children.length === 7 && element.textContent.includes('资料'));
      if (!header) return null;
      const style = getComputedStyle(header);
      return {
        cells: header.children.length,
        position: style.position,
        columns: style.gridTemplateColumns,
        text: (header.innerText || '').replace(/\s+/g, ' ').trim(),
        html: header.outerHTML.slice(0, 220),
      };
    });
    const columnsOf = (value) => String(value || '').trim().split(/\s+/).filter(Boolean).map((part) => Math.round(Number.parseFloat(part)));
    const headerColumns = columnsOf(headerSnapshot?.columns);
    const rowColumns = columnsOf(rows[0]?.columns);
    const columnsAligned = Boolean(headerSnapshot) && headerSnapshot.cells === 7 && headerColumns.length === 7 && rowColumns.length === 7
      && headerColumns.every((width, index) => Math.abs(width - rowColumns[index]) <= 1);
    const allRowsSameColumns = rows.every((row) => columnsOf(row.columns).length === 7);
    ok('C3', PLAN[14].name, '表头 7 列 sticky；行网格 7 列且与表头列宽一致（±1px）', Boolean(headerSnapshot) && headerSnapshot.position === 'sticky' && columnsAligned && allRowsSameColumns, `表头 cells=${headerSnapshot?.cells}，position=${headerSnapshot?.position}，表头列=${headerColumns.join(',')}，行列=${rowColumns.join(',')}`, snip(headerSnapshot?.text, 160));

    const heights = rows.map((row) => row.height);
    const minHeight = Math.min(...heights);
    const maxHeight = Math.max(...heights);
    ok('C4', PLAN[15].name, '每行 44–64px 且最大差 ≤4px', heights.every((height) => height >= 44 && height <= 64) && maxHeight - minHeight <= 4, `行高=${heights.join('/')}（min=${minHeight}, max=${maxHeight}）`, snip(rows.map((row) => row.label).join(' | ')));

    const menuOk = rows.every((row) => Boolean(row.menuLabel) && (row.menuLabel.includes(row.label) || row.label.includes(row.menuLabel.replace('的操作', ''))));
    ok('C5', PLAN[16].name, '每行有 /subjects/<id> 链接，且操作菜单 aria-label 与学科名对应', rows.every((row) => row.href && row.href.startsWith('/subjects/')) && menuOk, `菜单=${rows.map((row) => row.menuLabel).join(' | ')}`, snip(rows.map((row) => `${row.label}→${row.href}`).join(' ; ')));

    ok('C6', PLAN[17].name, '5 行全部落在同一个列表 section 内，不各自成卡片', rows.every((row) => row.inGroupSection) && new Set(rows.map((row) => row.sectionTag)).size === 1, `section=${[...new Set(rows.map((row) => row.sectionTag))].join('/')}，在列表内=${rows.every((row) => row.inGroupSection)}`, '表格型列表：表头 + 共享容器');

    // ---------- D 课程折叠在学科行下 ----------
    const courseSnapshot = (subjectId) => page.evaluate((id) => {
      const anchor = document.querySelector(`a[href="/subjects/${id}"]`);
      const row = anchor ? anchor.closest('li') : null;
      const grid = row ? row.firstElementChild : null;
      const panel = row ? row.parentElement : null;
      const toggles = row ? [...row.querySelectorAll('button[aria-expanded]')].filter((button) => (button.innerText || '').includes('门课程')) : [];
      const toggle = toggles[0] || null;
      const links = row ? [...row.querySelectorAll('a[href^="/courses/"]')] : [];
      return {
        rowTag: row ? row.tagName : null,
        toggleCount: toggles.length,
        toggle: toggle ? { text: (toggle.innerText || '').replace(/\s+/g, ' ').trim(), expanded: toggle.getAttribute('aria-expanded'), html: toggle.outerHTML.slice(0, 200) } : null,
        links: links.map((link) => {
          const courseLi = link.closest('li');
          return {
            href: link.getAttribute('href'),
            text: (link.innerText || '').replace(/\s+/g, ' ').trim(),
            visible: Boolean(link.offsetWidth || link.offsetHeight || link.getClientRects().length),
            nestedInSubject: courseLi !== row && Boolean(row && row.contains(link)),
            insideRowGrid: Boolean(grid && grid.contains(link)),
            parentTag: courseLi && courseLi.parentElement ? courseLi.parentElement.tagName : null,
          };
        }),
        directLiCount: panel ? [...panel.children].filter((child) => child.tagName === 'LI').length : null,
      };
    }, subjectId);

    const pyBefore = await courseSnapshot('s-py');
    ok('D1', PLAN[18].name, 's-py 学科行内存在「2 门课程」按钮，默认 aria-expanded=false', pyBefore.rowTag === 'LI' && pyBefore.toggleCount === 1 && pyBefore.toggle?.text.includes('2 门课程') && pyBefore.toggle?.expanded === 'false', `row=${pyBefore.rowTag}，toggle=${pyBefore.toggle?.text}，aria=${pyBefore.toggle?.expanded}`, snip(pyBefore.toggle?.html));
    ok('D2', PLAN[19].name, '收起状态不渲染可见课程链接', pyBefore.links.filter((link) => link.visible).length === 0, `可见课程链接=${pyBefore.links.filter((link) => link.visible).length}，DOM 课程链接=${pyBefore.links.length}`, snip(pyBefore.links.map((link) => link.href).join(' | ') || '无'));

    const pyToggle = page.locator('a[href="/subjects/s-py"]').locator('xpath=ancestor::li[1]').getByRole('button', { name: /门课程/ });
    await pyToggle.click();
    await page.waitForFunction(() => {
      const anchor = document.querySelector('a[href="/courses/course-py-1"]');
      return Boolean(anchor && anchor.getClientRects().length > 0);
    });
    const pyExpanded = await courseSnapshot('s-py');
    const pyLinksVisible = pyExpanded.links.filter((link) => link.visible);
    const pyHrefs = pyLinksVisible.map((link) => link.href).sort();
    const pyNested = pyExpanded.links.every((link) => link.nestedInSubject && !link.insideRowGrid && link.parentTag === 'UL');
    ok('D3', PLAN[20].name, '展开后 2 门课程可见，均在学科 li 内、行网格之外（课程列表 ul 里）', pyHrefs.join(',') === '/courses/course-py-1,/courses/course-py-2' && pyNested, `可见=${pyHrefs.join(',')}；nested=${pyExpanded.links.map((link) => link.nestedInSubject).join(',')}；insideRowGrid=${pyExpanded.links.map((link) => link.insideRowGrid).join(',')}`, snip(pyLinksVisible.map((link) => link.text).join(' | ')));

    const subjectHrefsAfterExpand = await page.locator('main a[href^="/subjects/"]').count();
    ok('D4', PLAN[21].name, '课程显示后学科行数不变（仍 5），计算机组直接子 li 仍为 1（课程不是平级行）', subjectHrefsAfterExpand === 5 && pyExpanded.directLiCount === 1, `学科链接=${subjectHrefsAfterExpand}，计算机组直接 li=${pyExpanded.directLiCount}`, snip(pyExpanded.links.map((link) => link.href).join(' | ')));

    const enBefore = await courseSnapshot('s-en');
    const linBefore = await courseSnapshot('s-lin');
    ok('D5', PLAN[22].name, 's-en 显示「1 门课程」，无课程的 s-lin 不显示课程入口', enBefore.toggle?.text.includes('1 门课程') && linBefore.toggleCount === 0, `s-en=${enBefore.toggle?.text || '无'}，s-lin toggle=${linBefore.toggleCount}`, snip(linBefore.toggle?.html || 's-lin 无课程入口'));

    ok('D6', PLAN[23].name, '展开 s-py 后 s-en 课程仍收起、无可见课程链接', enBefore.toggle?.expanded === 'false' && enBefore.links.filter((link) => link.visible).length === 0, `s-en aria=${enBefore.toggle?.expanded}，可见链接=${enBefore.links.filter((link) => link.visible).length}`, snip(enBefore.toggle?.html));

    await screenshot('q8-verify-courses-expanded.png');
    await pyToggle.click();
    await page.waitForFunction(() => !document.querySelector('a[href="/courses/course-py-1"]'));
    const pyCollapsed = await courseSnapshot('s-py');
    ok('D7', PLAN[24].name, '再次点击收起：aria-expanded=false，课程链接移除/不可见', pyCollapsed.toggle?.expanded === 'false' && pyCollapsed.links.filter((link) => link.visible).length === 0, `aria=${pyCollapsed.toggle?.expanded}，可见=${pyCollapsed.links.filter((link) => link.visible).length}`, snip(pyCollapsed.toggle?.html));
    eq('D8', PLAN[25].name, 0, await page.locator('main a[href="/courses/course-orphan"]').count(), '无归属课程（subject_id=null）不进入学科页');

    // ---------- E 未分类入口（数据显隐 + 真实数量） ----------
    const unclassifiedSnapshot = () => page.evaluate(() => {
      const links = [...document.querySelectorAll('main a[href="/library?subject=none"]')];
      const link = links[0] || null;
      const groupSection = [...document.querySelectorAll('main section')].find((section) => section.querySelector('h2 button[aria-controls]'));
      const text = link ? (link.innerText || '').replace(/\s+/g, ' ').trim() : null;
      const match = text ? text.match(/(\d+)\s*份/) : null;
      return {
        count: links.length,
        visible: link ? Boolean(link.offsetWidth || link.offsetHeight || link.getClientRects().length) : false,
        text,
        number: match ? Number(match[1]) : null,
        href: link ? link.getAttribute('href') : null,
        inGroupSection: Boolean(groupSection && link && groupSection.contains(link)),
        html: link ? link.outerHTML.slice(0, 260) : null,
      };
    });
    const groupNames = await page.evaluate(() => [...document.querySelectorAll('main h2 > button[aria-controls]')].map((button) => (button.innerText || '').replace(/\s+/g, ' ').trim()));

    const looseTwo = await unclassifiedSnapshot();
    ok('E1', PLAN[26].name, '恰好 1 个链接、可见、href=/library?subject=none', looseTwo.count === 1 && looseTwo.visible && looseTwo.href === '/library?subject=none', `count=${looseTwo.count}，visible=${looseTwo.visible}，href=${looseTwo.href}`, snip(looseTwo.html));
    ok('E2', PLAN[27].name, '链接写出「未分类资料」与真实数量 2 份（mock 返回 2 条）', looseTwo.number === 2 && (looseTwo.text || '').includes('未分类资料') && (looseTwo.text || '').includes('2 份'), `text=${snip(looseTwo.text)}，解析数量=${looseTwo.number}`, snip(looseTwo.html));
    ok('E6', PLAN[31].name, '未分类入口不在分组列表 section 内（页面级入口）', looseTwo.inGroupSection === false, `在分组 section 内=${looseTwo.inGroupSection}`, snip(looseTwo.html));

    state.unclassifiedCount = 1;
    await reloadSubjects();
    const looseOne = await unclassifiedSnapshot();
    ok('E3', PLAN[28].name, '数量改为 1 后链接显示 1 份（不是固定文案）', looseOne.number === 1 && (looseOne.text || '').includes('1 份'), `text=${snip(looseOne.text)}，解析数量=${looseOne.number}`, snip(looseOne.html));

    state.unclassifiedCount = 0;
    const docRequestsBeforeZero = documentRequests.length;
    await reloadSubjects();
    const looseZero = await unclassifiedSnapshot();
    const mainText = await page.locator('main').innerText();
    const zeroGroups = await groupSnapshot();
    ok('E4', PLAN[29].name, '未分类为 0 时链接消失且页面无「未分类资料」文案', looseZero.count === 0 && !mainText.includes('未分类资料'), `links=${looseZero.count}，文案出现=${mainText.includes('未分类资料')}`, snip(looseZero.html || '无链接'));
    const zeroRequested = documentRequests.length > docRequestsBeforeZero;
    const unassignedGroupKept = zeroGroups.some((group) => groupNameFrom(group.text) === '未分类学科') && await page.locator('main a[href="/subjects/s-free"]').isVisible();
    ok('E5', PLAN[30].name, '仍请求 /api/documents?subject_id=none 判断数据；未分类学科分组与学科行仍在', zeroRequested && unassignedGroupKept, `重新请求=${zeroRequested}，未分类学科组=${unassignedGroupKept}，分组=${zeroGroups.map((group) => groupNameFrom(group.text)).join('|')}`, snip(groupNames.join(' | ')));
    await screenshot('q8-verify-unclassified-empty.png');
    state.unclassifiedCount = 2;
    await reloadSubjects();

    // ---------- F 响应式与截图 ----------
    await page.setViewportSize({ width: 390, height: 844 });
    await gotoSubjects('paper');
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    ok('F1', PLAN[32].name, '390px 页面 scrollWidth ≤ innerWidth', overflow === false, `overflow=${overflow}`, 'documentElement.scrollWidth 对比 innerWidth');

    const mobileGroups = await page.locator('main h2 > button[aria-controls]').count();
    const mobileRowVisible = await page.locator('main a[href="/subjects/s-calc"]').isVisible();
    const mobileToggle = page.locator('a[href="/subjects/s-py"]').locator('xpath=ancestor::li[1]').getByRole('button', { name: /门课程/ });
    await mobileToggle.click();
    await page.waitForFunction(() => {
      const anchor = document.querySelector('a[href="/courses/course-py-1"]');
      return Boolean(anchor && anchor.getClientRects().length > 0);
    });
    const mobileCourseVisible = await page.locator('main a[href="/courses/course-py-1"]').isVisible();
    ok('F2', PLAN[33].name, '390px 分组可见、学科行可见、课程可展开且链接可见', mobileGroups >= 4 && mobileRowVisible && mobileCourseVisible, `分组=${mobileGroups}，学科行=${mobileRowVisible}，课程=${mobileCourseVisible}`, '移动端 390×844');
    await screenshot('q8-verify-mobile-390.png');

    await page.setViewportSize({ width: 1440, height: 1000 });
    await gotoSubjects('cartoon');
    await page.locator('main h2 > button[aria-controls]').first().waitFor();
    await screenshot('q8-verify-cartoon.png');
    const screenshotNames = await Promise.all(['q8-verify-desktop.png', 'q8-verify-courses-expanded.png', 'q8-verify-unclassified-empty.png', 'q8-verify-mobile-390.png', 'q8-verify-cartoon.png']
      .map(async (name) => ({ name, exists: fs.existsSync(path.join(shotsDir, name)), bytes: fs.existsSync(path.join(shotsDir, name)) ? fs.statSync(path.join(shotsDir, name)).size : 0 })));
    ok('F3', PLAN[34].name, '5 张截图都存在且 >5KB', screenshotNames.every((shot) => shot.exists && shot.bytes > 5000), screenshotNames.map((shot) => `${shot.name}:${shot.bytes}B`).join(' | '), shotsDir);

    // ---------- 环境与隔离 ----------
    ok('ENV3', PLAN[2].name, '外部请求 0（所有请求 origin 都是临时 preview）', externalRequests.length === 0, `外部请求=${externalRequests.length}`, snip(externalRequests.join(' | ') || '无'));
    ok('ENV4', PLAN[3].name, 'pageerror=0 且 console error=0', report.pageErrors.length === 0 && report.consoleErrors.length === 0, `pageerror=${report.pageErrors.length}，console error=${report.consoleErrors.length}`, snip([...report.pageErrors, ...report.consoleErrors].join(' | ') || '无'));

    report.requests = { total: requests.length, api: requests.length, external: externalRequests.length, unclassifiedChecks: documentRequests.length, sample: requests.slice(0, 40) };
    report.mock = {
      categoryNames: expectedGroups().map((group) => group.name),
      subjects: subjectsNow().map((subject) => ({ id: subject.id, category_id: subject.category_id, documents: subject.document_count })),
      courses: courses.map((course) => ({ id: course.id, subject_id: course.subject_id })),
      unclassifiedScenario: [2, 1, 0],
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
    // 四条核心标准各自汇总；每条必须所有相关断言都通过。
    const coreItems = [
      { id: 'META-CORE-GROUPS', label: '大类分组存在', ids: ['B1', 'B2', 'B3', 'B4'] },
      { id: 'META-CORE-ROWS', label: '学科行为行（非卡片）', ids: ['C1', 'C2', 'C3', 'C4', 'C5', 'C6'] },
      { id: 'META-CORE-COURSES', label: '课程折叠在学科行下', ids: ['D1', 'D2', 'D3', 'D4', 'D5', 'D6', 'D7', 'D8'] },
      { id: 'META-CORE-UNCLASSIFIED', label: '未分类入口按数据显隐并显示数量', ids: ['E1', 'E2', 'E3', 'E4', 'E5', 'E6'] },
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
    await writeReport();
    console.log(`\n${report.status}: ${report.summary.passed}/${report.summary.total} 断言通过；核心 ${report.summary.corePassed}/${report.summary.coreTotal}；明细 ${path.relative(repoRoot, outPath)}`);
    if (failedAssertions.length) console.log(`失败断言：${failedAssertions.map((assertion) => `${assertion.id} ${assertion.name}`).join(' ; ')}`);
    process.exitCode = report.status === 'PASS' ? 0 : 1;
  }
})();
