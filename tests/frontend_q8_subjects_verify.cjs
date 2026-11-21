// Domain: 资. Q8「学科档案重构」独立验收（headless 浏览器 + 生产构建产物 + 全 mock 业务接口）。
//
// 浏览器验收大类分组、响应式学科卡片、卡片内课程和未分类资料入口。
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

const assertionNames = {
  ENV1: '构建产物不早于 Q8 源文件且包含卡片版标记',
  ENV2: '临时 preview 端口，不与 8000 同源',
  ENV3: '业务请求由 mock 拦截，外部请求为 0',
  ENV4: '页面脚本与控制台无错误',
  A1: '页面标题唯一「学科档案」',
  A2: '学科总览的 6 类接口均收到请求',
  B1: '大类分组数量与分类树一致',
  B2: '分组名称与顺序正确，未分类学科位于最后',
  B3: '组头显示学科数量',
  B4: '每个学科归属到正确的大类面板',
  B5: '键盘折叠分组只影响本组，重新展开恢复可见',
  B6: '分类数据变化后卡片与组头数量同步更新',
  C1: '每个学科对应分组内的一个卡片列表项',
  C2: '卡片使用皮肤的面板底色、边框与圆角',
  C3: '分组网格在手机、平板和桌面使用 1/2/3 列',
  C4: '卡片显示资料、知识点、掌握度、复习及活动数据',
  C5: '卡片标题、详情入口与操作菜单均有可访问名称',
  C6: '组头关联本组的唯一列表面板',
  D1: '更多课程按钮关联本卡片的课程列表',
  D2: '默认显示前两门课程',
  D3: '展开后在当前卡片内显示全部课程',
  D4: '展开课程后学科网格内的卡片不变',
  D5: '仅超过两门课程的学科显示展开入口',
  D6: '展开一个学科的课程不影响其他学科的课程',
  D7: '再次点击收起并恢复两门课程预览',
  D8: '无归属课程不出现在学科页',
  D9: '点击课程入口后可打开对应课程详情',
  E1: '未分类入口指向资料库的未分类筛选',
  E2: '未分类入口显示真实数量（2 份）',
  E3: '未分类数量随数据变化（1 份）',
  E4: '未分类为 0 时入口隐藏',
  E5: '仍请求未分类资料且保留未分类学科分组',
  E6: '未分类入口位于分组外',
  F1: '390/768/1024/1440px 无横向溢出',
  F2: '390px 下学科卡片可见、更多课程可展开',
  F3: '桌面、展开、未分类入口隐藏、移动、卡通皮肤截图落盘',
  F4: '五套皮肤下卡片应用各自的面板样式',
};
const PLAN = Object.entries(assertionNames).map(([id, name]) => ({ id, name }));

if (listOnly) {
  console.log(`Q8 学科档案 — 独立验收断言清单（${PLAN.length} 条）`);
  for (const item of PLAN) console.log(`  [${item.id}] ${item.name}`);
  process.exit(0);
}

const startMs = Date.now();
const report = {
  task: 'Q8 学科档案验收（分组卡片网格、课程预览与折叠、未分类资料）',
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
function eq(id, expected, actual, evidence) {
  const expectedText = fmt(expected);
  const actualText = fmt(actual);
  return record(id, assertionNames[id], expectedText, actualText, expectedText === actualText, evidence);
}
function ok(id, expected, passed, actual, evidence) {
  return record(id, assertionNames[id], expected, actual, passed, evidence);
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
  { id: 'course-py-3', title: 'Python 调试', subject_id: 's-py', status: 'active', created_at: iso(8) },
  { id: 'course-calc-1', title: '数列极限', subject_id: 's-calc', status: 'active', created_at: iso(10) },
  { id: 'course-calc-2', title: '函数极限', subject_id: 's-calc', status: 'active', created_at: iso(9) },
  { id: 'course-calc-3', title: '函数连续性', subject_id: 's-calc', status: 'active', created_at: iso(8) },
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
      });
    }
    const bucket = buckets.get(key);
    bucket.subjectIds.push(subject.id);
  }
  return [...buckets.values()].sort((left, right) => left.order - right.order);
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
    const bundleMarkers = ['学科分组列表', 'data-subject', '收起更多课程', '未分类资料'];
    const bundleHasQ8 = bundleMarkers.every((marker) => bundleText.includes(marker));
    report.environment.distBuiltAt = distMs ? new Date(distMs).toISOString() : null;
    report.environment.featureSourceNewestAt = new Date(featureNewestMs).toISOString();
    report.environment.allSourceNewestAt = new Date(allNewestMs).toISOString();
    report.environment.sourceFileCount = allSourceFiles.length;
    report.environment.newerUnrelatedSources = newerUnrelated.slice(0, 20);
    ok(
      'ENV1',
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
    ok('ENV2', '127.0.0.1 随机端口且 ≠ 8000', address.port !== 8000, `port=${address.port}`, `base=${base}`);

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
      if (endpoint.startsWith('/api/courses/')) {
        const course = courses.find(({ id }) => endpoint === '/api/courses/' + id);
        if (course) return reply(course);
      }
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
      await page.locator('main section[aria-label="学科分组列表"] li[data-subject]').first().waitFor();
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
    ok('A1', 'main 内真实 h1 恰好 1 个且文本为「学科档案」', headingCount === 1 && headingText.trim() === '学科档案', `h1 数量=${headingCount}，文本=${snip(headingText)}`, '排除 Layout 的 sr-only 兜底 h1');

    const requiredEndpoints = [
      { id: '/api/subjects', hit: (request) => request === '/api/subjects' },
      { id: '/api/categories/tree', hit: (request) => request.startsWith('/api/categories/tree') },
      { id: '/api/mastery/map', hit: (request) => request.startsWith('/api/mastery/map') },
      { id: '/api/review/subjects', hit: (request) => request === '/api/review/subjects' },
      { id: '/api/courses', hit: (request) => request === '/api/courses' },
      { id: '/api/documents?subject_id=none', hit: (request) => request === '/api/documents?subject_id=none' },
    ];
    const missingEndpoints = requiredEndpoints.filter((item) => !requests.some(item.hit)).map((item) => item.id);
    ok('A2', '6 类数据接口各至少请求 1 次', missingEndpoints.length === 0, `缺失=${missingEndpoints.join(' | ') || '无'}`, snip(requests.join(' ; '), 320));

    // ---------- B 大类分组 ----------
    const groupSnapshot = () => page.evaluate(() => [...document.querySelectorAll('main section[aria-label="学科分组列表"] h2 > button')].map((button) => {
      const controls = button.getAttribute('aria-controls');
      const panel = controls ? document.getElementById(controls) : null;
      const text = button.innerText.replace(/\s+/g, ' ').trim();
      const stats = text.match(/^(.*?)\s*(\d+) 个学科$/);
      const style = panel ? getComputedStyle(panel) : null;
      return {
        name: stats?.[1] ?? text, count: stats ? Number(stats[2]) : null,
        controls, expanded: button.getAttribute('aria-expanded'), panelHidden: panel?.hidden,
        linked: panel?.tagName === 'UL' && panel.parentElement === button.parentElement.parentElement,
        subjects: panel ? [...panel.children].map((child) => child.matches('li[data-subject]') ? child.dataset.subject : null) : [],
        columns: style?.display === 'grid' ? style.gridTemplateColumns.trim().split(/\s+/).filter((track) => Number.parseFloat(track) > 0).length : 0,
      };
    }));
    const card = (id) => page.locator('main li[data-subject="' + id + '"]');
    const groups = await groupSnapshot();
    const groupsExpected = expectedGroups();
    eq('B1', groupsExpected.length, groups.length);
    eq('B2', groupsExpected.map((group) => group.name), groups.map((group) => group.name));
    eq('B3', groupsExpected.map((group) => group.subjectIds.length), groups.map((group) => group.count));
    eq('B4', groupsExpected.map((group) => group.subjectIds), groups.map((group) => group.subjects));

    const mathButton = page.getByRole('button', { name: /^数学\s*\d+ 个学科$/ });
    await mathButton.press('Space');
    await card('s-calc').waitFor({ state: 'hidden' });
    const mathCollapsed = (await groupSnapshot()).find((group) => group.name === '数学');
    const otherCardVisible = await card('s-py').isVisible();
    await mathButton.press('Enter');
    await card('s-calc').waitFor({ state: 'visible' });
    ok('B5', 'aria-expanded 与 hidden 同步，其他组仍可见，本组可恢复', mathCollapsed?.expanded === 'false'
      && mathCollapsed.panelHidden && otherCardVisible && await mathButton.getAttribute('aria-expanded') === 'true',
    fmt({ mathCollapsed, otherCardVisible }));

    state.calcCategory = 'cat-py';
    await reloadSubjects();
    const groupedStats = (items) => items.map(({ name, subjectIds }) => ({ name, subjects: subjectIds, count: subjectIds.length }));
    const regrouped = await groupSnapshot();
    eq('B6', groupedStats(expectedGroups()), regrouped.map(({ name, subjects, count }) => ({ name, subjects, count })));
    state.calcCategory = 'cat-calc';
    await reloadSubjects();

    // ---------- C 语义化卡片与卡片内容 ----------
    const cardSnapshot = () => page.locator('main [data-subject]').evaluateAll((cards) => cards.map((element) => {
      const style = getComputedStyle(element);
      const palette = document.createElement('span').style;
      palette.backgroundColor = style.getPropertyValue('--ground').trim();
      palette.borderColor = style.getPropertyValue('--border').trim();
      const widths = [style.borderTopWidth, style.borderRightWidth, style.borderBottomWidth, style.borderLeftWidth];
      return {
        id: element.dataset.subject,
        level: element.tagName, panel: element.parentElement.id,
        documents: element.querySelector('[data-metric="documents"]')?.textContent.trim(),
        background: style.backgroundColor, border: style.borderColor, radius: style.borderTopLeftRadius,
        themed: style.backgroundColor === palette.backgroundColor && style.borderColor === palette.borderColor
          && widths.every((width) => width === widths[0] && Number.parseFloat(width) > 0)
          && style.borderTopLeftRadius === style.getPropertyValue('--radius-panel').trim() && Number.parseFloat(style.borderTopLeftRadius) > 0,
      };
    }));
    const cards = await cardSnapshot();
    eq('C1', groupsExpected.flatMap((group) => group.subjectIds.map((id) => ({ id, level: 'LI', panel: 'subject-group-' + group.id }))),
      cards.map(({ id, level, panel }) => ({ id, level, panel })));
    ok('C2', '每张卡片使用面板底色、均匀边框及面板圆角', cards.length > 0 && cards.every((item) => item.themed), snip(fmt(cards)));
    const calcMetrics = await card('s-calc').evaluate((element) => {
      const progress = element.querySelector('[role="progressbar"]');
      return {
        knowledge: element.querySelector('[data-metric="knowledge"]')?.textContent.trim(),
        progress: ['aria-label', 'aria-valuemin', 'aria-valuemax', 'aria-valuenow'].map((attr) => progress?.getAttribute(attr)),
        due: element.querySelector('[data-metric="due"]')?.textContent.trim(),
        activity: element.querySelector('time[data-metric="activity"]')?.dateTime,
      };
    });
    const documents = Object.fromEntries(baseSubjects.map((subject) => [subject.id, subject.document_count + ' 份资料']));
    eq('C4', { documents, knowledge: '40 个知识点', progress: ['掌握度 50%', '0', '100', '50'], due: '3 项复习到期', activity: mastery.points[0].last_activity_at },
      { documents: Object.fromEntries(cards.map((item) => [item.id, item.documents])), ...calcMetrics });

    const linkChecks = await Promise.all(baseSubjects.map(async ({ id, name }) => {
      const item = card(id);
      const href = '/subjects/' + encodeURIComponent(id);
      const titleLink = item.getByRole('heading', { level: 3, name, exact: true }).getByRole('link', { name, exact: true });
      const entryLink = item.getByRole('link', { name: '进入学科：' + name, exact: true });
      const menu = item.getByRole('button', { name: name + '的操作', exact: true });
      return await titleLink.count() === 1 && await titleLink.getAttribute('href') === href
        && await entryLink.count() === 1 && await entryLink.getAttribute('href') === href
        && await menu.count() === 1 && await menu.getAttribute('aria-haspopup') === 'menu';
    }));
    ok('C5', '每张卡片有同名标题链接、具名详情入口与操作菜单按钮', linkChecks.every(Boolean), fmt(linkChecks));
    ok('C6', '每个组头 aria-controls 指向本组的唯一列表面板，默认展开',
      groups.length === groupsExpected.length && groups.every((group) => group.linked && group.expanded === 'true' && group.panelHidden === false)
      && new Set(groups.map((group) => group.controls)).size === groups.length, snip(fmt(groups), 420));

    // ---------- D 卡片内课程预览、折叠和跳转 ----------
    const courseSnapshot = (subjectId) => card(subjectId).evaluate((element) => {
      const toggle = element.querySelector('[data-course-toggle]');
      const list = element.querySelector('ul[aria-label]');
      return {
        text: toggle?.innerText.trim(), expanded: toggle?.getAttribute('aria-expanded'),
        controls: toggle?.getAttribute('aria-controls'), listId: list?.id, label: list?.getAttribute('aria-label'),
        links: [...element.querySelectorAll('a[href^="/courses/"]')].filter((link) => link.getClientRects().length > 0).map((link) => ({
          href: link.getAttribute('href'), nested: link.closest('li')?.parentElement === list,
        })),
      };
    });
    const courseHrefs = (subjectId) => courses.filter((course) => course.subject_id === subjectId).map((course) => '/courses/' + course.id);
    const visibleHrefs = ({ links }) => links.map((link) => link.href);
    const pyCourses = courseHrefs('s-py');
    const pyPreview = pyCourses.slice(0, 2);
    const pyBefore = await courseSnapshot('s-py');
    const calcBefore = await courseSnapshot('s-calc');
    ok('D1', '展开按钮有课程数量和 aria-expanded=false，aria-controls 指向本卡片具名列表',
      pyBefore.text === '另有 ' + (pyCourses.length - pyPreview.length) + ' 门课程'
      && pyBefore.expanded === 'false' && Boolean(pyBefore.controls) && pyBefore.controls === pyBefore.listId
      && pyBefore.label === baseSubjects.find((subject) => subject.id === 's-py').name + '的课程', fmt(pyBefore));
    eq('D2', pyPreview, visibleHrefs(pyBefore));

    const pyToggle = card('s-py').locator('button[data-course-toggle]');
    const extraCourse = card('s-py').locator('a[href="' + pyCourses.at(-1) + '"]');
    await pyToggle.press('Enter');
    await extraCourse.waitFor({ state: 'visible' });
    const pyExpanded = await courseSnapshot('s-py');
    eq('D3', { expanded: 'true', links: pyCourses.map((href) => ({ href, nested: true })) },
      { expanded: pyExpanded.expanded, links: pyExpanded.links }, pyExpanded.text);
    eq('D4', groupsExpected.map((group) => group.subjectIds), (await groupSnapshot()).map((group) => group.subjects));
    const english = await courseSnapshot('s-en');
    const linear = await courseSnapshot('s-lin');
    eq('D5', [{ links: courseHrefs('s-en'), hasToggle: false }, { links: [], hasToggle: false }],
      [english, linear].map((item) => ({ links: visibleHrefs(item), hasToggle: Boolean(item.expanded) })));
    eq('D6', calcBefore, await courseSnapshot('s-calc'));
    await screenshot('q8-verify-courses-expanded.png');

    await pyToggle.click();
    await extraCourse.waitFor({ state: 'hidden' });
    const pyCollapsed = await courseSnapshot('s-py');
    eq('D7', { expanded: 'false', links: pyPreview }, { expanded: pyCollapsed.expanded, links: visibleHrefs(pyCollapsed) });
    eq('D8', 0, await page.locator('main a[href="/courses/course-orphan"]').count());
    const linkedCourse = courses.find((course) => course.id === 'course-py-1');
    const targetCourse = '/courses/' + linkedCourse.id;
    await card('s-py').getByRole('link', { name: new RegExp(linkedCourse.title) }).click();
    await page.waitForURL(base + targetCourse);
    await page.getByRole('heading', { level: 1, name: linkedCourse.title, exact: true }).waitFor();
    ok('D9', targetCourse + ' 渲染对应课程标题', requests.includes('/api' + targetCourse), page.url(), linkedCourse.title);
    await gotoSubjects();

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
    const looseTwo = await unclassifiedSnapshot();
    ok('E1', '恰好 1 个链接、可见、href=/library?subject=none', looseTwo.count === 1 && looseTwo.visible && looseTwo.href === '/library?subject=none', `count=${looseTwo.count}，visible=${looseTwo.visible}，href=${looseTwo.href}`, snip(looseTwo.html));
    ok('E2', '链接写出「未分类资料」与真实数量 2 份（mock 返回 2 条）', looseTwo.number === 2 && (looseTwo.text || '').includes('未分类资料') && (looseTwo.text || '').includes('2 份'), `text=${snip(looseTwo.text)}，解析数量=${looseTwo.number}`, snip(looseTwo.html));
    ok('E6', '未分类入口不在分组列表 section 内（页面级入口）', looseTwo.inGroupSection === false, `在分组 section 内=${looseTwo.inGroupSection}`, snip(looseTwo.html));

    state.unclassifiedCount = 1;
    await reloadSubjects();
    const looseOne = await unclassifiedSnapshot();
    ok('E3', '数量改为 1 后链接显示 1 份（不是固定文案）', looseOne.number === 1 && (looseOne.text || '').includes('1 份'), `text=${snip(looseOne.text)}，解析数量=${looseOne.number}`, snip(looseOne.html));

    state.unclassifiedCount = 0;
    const docRequestsBeforeZero = documentRequests.length;
    await reloadSubjects();
    const looseZero = await unclassifiedSnapshot();
    const mainText = await page.locator('main').innerText();
    const zeroGroups = await groupSnapshot();
    ok('E4', '未分类为 0 时链接消失且页面无「未分类资料」文案', looseZero.count === 0 && !mainText.includes('未分类资料'), `links=${looseZero.count}，文案出现=${mainText.includes('未分类资料')}`, snip(looseZero.html || '无链接'));
    const zeroRequested = documentRequests.length > docRequestsBeforeZero;
    const unassignedGroupKept = zeroGroups.some((group) => group.name === '未分类学科' && group.subjects.includes('s-free')) && await card('s-free').isVisible();
    ok('E5', '重新请求未分类资料接口，未分类学科组和卡片继续显示', zeroRequested && unassignedGroupKept,
      fmt({ zeroRequested, unassignedGroupKept, groups: zeroGroups.map((group) => group.name) }));
    await screenshot('q8-verify-unclassified-empty.png');
    state.unclassifiedCount = 2;
    await reloadSubjects();

    // ---------- F 响应式、皮肤与截图 ----------
    const layouts = [];
    for (const [width, columns] of [[1440, 3], [1024, 2], [768, 2], [390, 1]]) {
      await page.setViewportSize({ width, height: width === 390 ? 844 : 1000 });
      const groupColumns = (await groupSnapshot()).map((group) => group.columns);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
      layouts.push({ width, columns, groupColumns, overflow });
    }
    ok('C3', '各组按视口宽度切换为 3/2/2/1 列网格', layouts.every(({ columns, groupColumns }) =>
      groupColumns.length === groupsExpected.length && groupColumns.every((actual) => actual === columns)), fmt(layouts));
    ok('F1', '各宽度的页面 scrollWidth ≤ innerWidth', layouts.every((layout) => !layout.overflow), fmt(layouts));

    const mobileCardVisible = await card('s-calc').isVisible();
    await pyToggle.click();
    await extraCourse.waitFor({ state: 'visible' });
    const mobileCourses = await courseSnapshot('s-py');
    ok('F2', '390px 下学科卡片可见，展开后显示全部课程', mobileCardVisible && mobileCourses.expanded === 'true'
      && visibleHrefs(mobileCourses).join(',') === pyCourses.join(','), fmt({ mobileCardVisible, mobileCourses }));
    await screenshot('q8-verify-mobile-390.png');

    await page.setViewportSize({ width: 1440, height: 1000 });
    const themes = [];
    for (const theme of ['paper', 'sunny', 'night', 'mist', 'cartoon']) {
      await gotoSubjects(theme);
      const current = await page.locator('html').getAttribute('data-theme');
      const themeCards = await cardSnapshot();
      themes.push({ theme, current, cards: themeCards.length, mismatched: themeCards.filter((item) => !item.themed).map((item) => item.id) });
    }
    ok('F4', '每套皮肤生效且所有卡片遵循该皮肤的面板样式', themes.every((theme) => theme.current === theme.theme
      && theme.cards === baseSubjects.length && theme.mismatched.length === 0), fmt(themes));
    await screenshot('q8-verify-cartoon.png');
    ok('F3', '本次生成 5 张截图且均 >5KB', report.screenshots.length === 5 && report.screenshots.every((shot) => shot.bytes > 5000), fmt(report.screenshots), shotsDir);

    // ---------- 环境与隔离 ----------
    ok('ENV3', '外部请求 0（所有请求 origin 都是临时 preview）', externalRequests.length === 0, `外部请求=${externalRequests.length}`, snip(externalRequests.join(' | ') || '无'));
    ok('ENV4', 'pageerror=0 且 console error=0', report.pageErrors.length === 0 && report.consoleErrors.length === 0, `pageerror=${report.pageErrors.length}，console error=${report.consoleErrors.length}`, snip([...report.pageErrors, ...report.consoleErrors].join(' | ') || '无'));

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
      { id: 'META-CORE-GROUPS', label: '大类分组与折叠', ids: ['B1', 'B2', 'B3', 'B4', 'B5', 'B6'] },
      { id: 'META-CORE-CARDS', label: '学科卡片网格', ids: ['C1', 'C2', 'C3', 'C4', 'C5', 'C6'] },
      { id: 'META-CORE-COURSES', label: '卡片内课程预览、折叠与跳转', ids: ['D1', 'D2', 'D3', 'D4', 'D5', 'D6', 'D7', 'D8', 'D9'] },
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
    record('META-PLAN', '断言清单全部执行', `${PLAN.length} 条计划断言都执行`, `缺失=${missingPlan.map((item) => item.id).join(',') || '无'}`, missingPlan.length === 0, missingPlan.map((item) => item.name).join(' | '));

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
