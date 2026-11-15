// Domain: 资. Q6 首页职责收敛的独立验收（headless 浏览器 + 生产构建产物 + 全 mock 业务接口）。
//
// 为什么用 headless 浏览器：本次要验的是「删掉了哪块 / 三块的真实先后 / zero-data 时整块是否渲染 /
// 分类树徽章的显隐与百分比 / 390px 与五皮肤」，全部是渲染后的 DOM、布局与计算样式问题；
// hooks stub 看不到卡片区是否消失、区块先后、徽章条件渲染与主题 token，也没有截图证据。
//
// 运行：node tests/frontend_home_verify.cjs <playwright 模块路径> [--out <json>]
//       node tests/frontend_home_verify.cjs --list        # 只打印断言清单，不启动浏览器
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
const frontend = path.join(repoRoot, 'frontend');
const req = createRequire(path.join(frontend, 'package.json'));
const shotsDir = path.join(repoRoot, 'docs/audit');

const args = process.argv.slice(2);
const valueAfter = (flag, fallback) => {
  const index = args.indexOf(flag);
  return index >= 0 && args[index + 1] ? args[index + 1] : fallback;
};
const outPath = path.resolve(valueAfter('--out', path.join(shotsDir, 'home-verify.json')));
const playwrightPath = args.find((arg, index) => !arg.startsWith('--') && args[index - 1] !== '--out') || 'playwright';
const listOnly = args.includes('--list');

const PLAN = [
  { id: 'ENV1', name: 'dist 晚于全部前端源码且含 Q6 组件标记' },
  { id: 'ENV2', name: '临时 preview 端口，不与 8000 同源' },
  { id: 'ENV3', name: '全部业务请求被 mock 拦截，外部请求为 0' },
  { id: 'ENV4', name: '页面脚本错误与控制台错误为 0' },
  { id: 'A1', name: '首页壳与「今日任务」块真实渲染' },
  { id: 'B1', name: '学习装备卡片区（EquipmentGrid）确实不存在' },
  { id: 'B2', name: '三块 DOM 顺序：今日任务 → 继续学习 → 待处理' },
  { id: 'B3', name: '统计/周目标/名言折进「学习总览」details 且默认收起' },
  { id: 'C1', name: '继续学习 ≤2 项，每项只有 1 个动作链接' },
  { id: 'C2', name: '课程项带「下一讲」深链（/courses/<id>/lessons/<lesson>）' },
  { id: 'C3', name: '今日计划项带任务深链且动作唯一' },
  { id: 'D1', name: '待处理有数据时三行齐全（数量与跳转正确）' },
  { id: 'D2', name: '待处理零数据时整块不渲染（其余两块仍在）' },
  { id: 'E1', name: '分类树徽章有数据时显示正确百分比' },
  { id: 'E2', name: '分类树徽章无知识点数据时不显示' },
  { id: 'E3', name: '分类树徽章全「没接触过」时不显示（0% 隐藏）' },
  { id: 'E4', name: '徽章随数据切换（恢复混合数据后重新出现）' },
  { id: 'F1', name: '五皮肤 data-theme 生效且 1280 无横向溢出' },
  { id: 'F2', name: '五皮肤无硬编码色（源码扫描 + 运行时主题色变化）' },
  { id: 'F3', name: '390px 无横向溢出且三块仍可读' },
  { id: 'F4', name: '5 张证据截图落盘' },
];

if (listOnly) {
  console.log(`Q6 首页 — 独立验收断言清单（${PLAN.length} 条）`);
  for (const item of PLAN) console.log(`  [${item.id}] ${item.name}`);
  process.exit(0);
}

const startMs = Date.now();
const report = {
  task: 'Q6 首页重构验收（职责收敛三块 + 装备区删除 + 分类树掌握度徽章）',
  script: 'tests/frontend_home_verify.cjs',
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

// ---- mock 数据（期望值全部由这里独立反推） ----
const NOW = Date.now();
const iso = (daysAgo) => new Date(NOW - daysAgo * 86_400_000).toISOString();
const THEMES = ['paper', 'sunny', 'night', 'mist', 'cartoon'];
const STATES = ['mixed', 'none', 'untouched'];

const categories = [
  {
    id: 'cat-math', parent_id: null, name: '数学', sort: 0, subject_count: 2, document_count: 9,
    children: [{ id: 'cat-calc', parent_id: 'cat-math', name: '高等数学', sort: 0, subject_count: 1, document_count: 6, children: [] }],
  },
  {
    id: 'cat-cs', parent_id: null, name: '计算机', sort: 1, subject_count: 1, document_count: 2,
    children: [{ id: 'cat-py', parent_id: 'cat-cs', name: 'Python', sort: 0, subject_count: 1, document_count: 2, children: [] }],
  },
  { id: 'cat-en', parent_id: null, name: '英语', sort: 2, subject_count: 1, document_count: 1, children: [] },
];

const subjects = [
  { id: 's-calc', name: '高等数学', category_id: 'cat-calc', document_count: 6, chunk_count: 80, description: '极限与微积分', color: '#496989', icon: '📐', created_at: iso(30) },
  { id: 's-lin', name: '线性代数', category_id: 'cat-math', document_count: 3, chunk_count: 30, description: '', color: '#496989', icon: '📐', created_at: iso(25) },
  { id: 's-py', name: 'Python 编程', category_id: 'cat-py', document_count: 2, chunk_count: 18, description: '语法与并发', color: '#496989', icon: '💻', created_at: iso(20) },
  { id: 's-en', name: '英语四级', category_id: 'cat-en', document_count: 1, chunk_count: 8, description: '', color: '#496989', icon: '📖', created_at: iso(15) },
  { id: 's-free', name: '我的研究', category_id: null, document_count: 1, chunk_count: 4, description: '临时资料', color: '#496989', icon: '📘', created_at: iso(4) },
];

const pointSets = {
  mixed: [
    { id: 'kp-1', name: '极限的定义', subject_id: 's-calc', understanding_status: '能独立做', mastery: 60 },
    { id: 'kp-2', name: '导数计算', subject_id: 's-calc', understanding_status: '熟练稳定', mastery: 80 },
    { id: 'kp-3', name: '列表推导', subject_id: 's-py', understanding_status: '没接触过', mastery: 0 },
  ],
  untouched: [
    { id: 'kp-1', name: '极限的定义', subject_id: 's-calc', understanding_status: '没接触过', mastery: 0 },
    { id: 'kp-2', name: '导数计算', subject_id: 's-calc', understanding_status: '没接触过', mastery: 0 },
    { id: 'kp-3', name: '列表推导', subject_id: 's-py', understanding_status: '没接触过', mastery: 0 },
  ],
  none: [],
};

const documentsFull = [
  { id: 'doc-1', title: '待确认讲义', subject_id: 's-calc', source_type: 'text', status: 'ready', chunk_count: 5, char_count: 120, tags: [], created_at: iso(1), warnings: [], needs_confirmation: true },
  { id: 'doc-2', title: '解析失败资料', subject_id: 's-py', source_type: 'pdf', status: 'failed', chunk_count: 0, char_count: 0, tags: [], created_at: iso(2), warnings: [] },
];

const courses = [
  // 有进度且带「下一讲」：继续学习课程项的深链来源。
  { id: 'course-1', title: '数据结构与算法', subject_id: 's-calc', subject_name: '高等数学', status: 'active', total_lessons: 8, completed_lessons: 3, next_lesson_id: 'lesson-4', percent: 38, updated_at: iso(1), created_at: iso(12), source_document_ids: [],
    progress: { total: 8, completed: 3, percent: 38, next_lesson_id: 'lesson-4', next_lesson_title: '第 4 讲 图', next_lesson: { id: 'lesson-4', title: '第 4 讲 图', order_index: 4, status: 'in_progress' } } },
  // 未开始：不进入「最近在学」。
  { id: 'course-2', title: '操作系统', subject_id: 's-py', subject_name: 'Python 编程', status: 'draft', total_lessons: 5, completed_lessons: 0, next_lesson_id: 'lesson-2', percent: 0, updated_at: iso(0.5), created_at: iso(9), source_document_ids: [] },
];

const plan = {
  day: '2026-11-15', mode: 'normal', total_minutes: 60, completed_minutes: 0, remaining_minutes: 60,
  tasks: [
    { id: 'task-0', kind: 'review', status: 'completed', target_point_name: '已完成的任务', minutes: 10 },
    { id: 'task-1', kind: 'watch', status: 'pending', target_point_name: '文件系统', minutes: 30, course_id: 'course-2', lesson_id: 'lesson-2', source: { label: '教材 第5章' } },
    { id: 'task-2', kind: 'practice', status: 'pending', target_point_name: '图遍历', minutes: 20, course_id: 'course-1', lesson_id: 'lesson-4', source: { label: '题库 第2章' } },
  ],
};

const state = { points: 'mixed', documents: 'full', reviewDue: 4 };

const pointsNow = () => pointSets[state.points] ?? [];
const documentsNow = () => (state.documents === 'full' ? documentsFull : []);
const statsNow = () => ({
  documents: state.documents === 'full' ? 2 : 0, chunks: state.documents === 'full' ? 14 : 0,
  knowledge_points: pointsNow().length, subjects: subjects.length, review_due: state.reviewDue,
  quizzes: 0, cards: 0,
});
const todayNow = () => ({
  date: '2026-11-15', generated_at: iso(0), total: 2, estimated_minutes: 50, completed: false,
  reviews: { count: 1, estimated_minutes: 10, items: [] },
  words: { count: 1, estimated_minutes: 10, items: [] },
  knowledge_points: { count: 0, estimated_minutes: 0, items: [] },
});
const quoteNow = () => ({
  date: '2026-11-15', favorite: false,
  quote: { id: 'q-1', text: '温故而知新，可以为师矣。', author: '孔子', source: '论语', category: 'inspiration' },
});

/** 六档掌握度 → 0–1 权重（产品口径），由 mock 状态独立算期望百分比，不读实现源码。 */
const STAGE_WEIGHT = { 没接触过: 0, 见过: 0.2, 能跟做: 0.4, 能独立做: 0.6, 熟练稳定: 0.8, 能讲明白: 1 };
function percentOf(points) {
  if (!points.length) return null;
  return Math.round((points.reduce((sum, point) => sum + (STAGE_WEIGHT[point.understanding_status] ?? 0), 0) / points.length) * 100);
}
function expectedBadges() {
  const points = pointsNow();
  const bySubject = new Map();
  for (const point of points) {
    if (!point.subject_id) continue;
    bySubject.set(point.subject_id, [...(bySubject.get(point.subject_id) ?? []), point]);
  }
  const scoped = (ids) => ids.flatMap((id) => bySubject.get(id) ?? []);
  const map = {};
  const put = (name, value) => { if (value !== null && value > 0) map[name] = `掌握度 ${value}%`; };
  put('全部资料', percentOf(points));
  put('数学', percentOf(scoped(['s-calc', 's-lin'])));
  put('高等数学', percentOf(scoped(['s-calc'])));
  put('计算机', percentOf(scoped(['s-py'])));
  put('Python', percentOf(scoped(['s-py'])));
  put('英语', percentOf(scoped(['s-en'])));
  return map;
}

const sourceFilesToScan = [
  'src/components/home/ContinueLearningStrip.tsx',
  'src/components/home/PendingPanel.tsx',
  'src/utils/mastery.ts',
  'src/pages/LibraryPage.tsx',
  'src/components/category/CategoryTreePanel.tsx',
  'src/components/category/LibraryCategoryLayout.tsx',
].map((file) => path.join(frontend, file));

const SCREENSHOTS = [
  'home-verify-1280-paper.png',
  'home-verify-1280-night.png',
  'home-verify-1280-cartoon.png',
  'home-verify-390-paper.png',
  'home-verify-1280-pending-empty.png',
];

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
    const distIndex = path.join(frontend, 'dist/index.html');
    const allSourceFiles = [
      ...walkFiles(path.join(frontend, 'src')),
      path.join(frontend, 'index.html'),
      path.join(frontend, 'vite.config.ts'),
      path.join(frontend, 'tailwind.config.js'),
      path.join(frontend, 'postcss.config.js'),
    ].filter((file) => fs.existsSync(file));
    const newestSourceMs = Math.max(...allSourceFiles.map((file) => fs.statSync(file).mtimeMs));
    const distMs = fs.existsSync(distIndex) ? fs.statSync(distIndex).mtimeMs : 0;
    const bundleFiles = fs.existsSync(path.join(frontend, 'dist/assets'))
      ? walkFiles(path.join(frontend, 'dist/assets')).filter((file) => file.endsWith('.js'))
      : [];
    const bundleText = bundleFiles.map((file) => fs.readFileSync(file, 'utf8')).join('\n');
    const bundleMarkers = ['继续学习', '待处理', '学习总览', '掌握度'];
    const bundleHasQ6 = bundleMarkers.every((marker) => bundleText.includes(marker));
    report.environment.distBuiltAt = distMs ? new Date(distMs).toISOString() : null;
    report.environment.sourceNewestAt = new Date(newestSourceMs).toISOString();
    report.environment.sourceFileCount = allSourceFiles.length;
    report.environment.bundleMarkers = bundleMarkers;
    ok(
      'ENV1', PLAN[0].name,
      'dist/index.html 不早于全部前端源码，且 bundle 含 Q6 组件标记',
      Boolean(distMs) && distMs >= newestSourceMs && bundleHasQ6,
      `dist=${report.environment.distBuiltAt || '缺失'} / 源码最新=${report.environment.sourceNewestAt} / bundle标记=${bundleHasQ6}`,
      distMs ? `命中标记=${bundleMarkers.join(',')}` : 'frontend/dist 不存在，请先 npm run build',
    );
    if (!distMs || distMs < newestSourceMs || !bundleHasQ6) {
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
    // 新手引导与本验收无关：固定为已完成，避免零资料场景多出一块遮挡三块结构的卡片。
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
      const url = new URL(route.request().url());
      if (url.origin !== base) {
        externalRequests.push(url.href);
        return route.abort();
      }
      if (!url.pathname.startsWith('/api/')) return route.continue();
      requests.push(`${url.pathname}${url.search}`);
      const reply = (payload) => route.fulfill({ json: payload });
      const endpoint = url.pathname;
      if (endpoint === '/api/categories/tree') return reply({ items: categories, total: categories.length });
      if (endpoint === '/api/subjects') return reply(subjects);
      if (endpoint === '/api/stats') return reply(statsNow());
      if (endpoint === '/api/wordbook/stats') return reply({ total: 20, due_today: 2, new_today: 0, mastered: 5, cet4_total: 0, cet6_total: 0 });
      if (endpoint === '/api/knowledge-points') return reply(pointsNow());
      if (endpoint === '/api/courses') return reply(courses);
      if (endpoint === '/api/documents') return reply(documentsNow());
      if (endpoint === '/api/today') return reply(todayNow());
      if (endpoint === '/api/learning/plan') return reply(plan);
      if (endpoint === '/api/quotes/today') return reply(quoteNow());
      if (endpoint === '/api/health') return reply({ status: 'ok', version: 'Beta 1.22', llm_mode: 'fake' });
      return reply([]);
    });

    async function waitHome() {
      await page.waitForSelector('main section[aria-labelledby="today-tasks-title"]', { timeout: 20000 });
      await page.waitForSelector('main section[aria-labelledby="continue-learning-title"]', { timeout: 20000 });
      await page.waitForFunction(() => document.body.innerText.includes('全部资料'));
      // 资料列表有 250ms 防抖，之后才回填全局「待确认 / 解析失败」计数。
      await page.waitForTimeout(900);
    }
    async function gotoHome(theme = 'paper') {
      await page.goto(`${base}/?theme=${theme}`);
      await waitHome();
    }
    async function screenshot(name) {
      const target = path.join(shotsDir, name);
      await page.screenshot({ path: target, fullPage: true });
      report.screenshots.push({ name, path: path.relative(repoRoot, target), bytes: fs.statSync(target).size });
    }
    // ---------- 初始：完整数据 ----------
    await gotoHome('paper');
    await screenshot('home-verify-1280-paper.png');

    const shell = await page.evaluate(() => {
      const h1 = [...document.querySelectorAll('main h1:not([data-page-fallback])')];
      const today = document.querySelector('main section[aria-labelledby="today-tasks-title"]');
      return {
        h1Count: h1.length,
        h1Text: h1[0] ? h1[0].innerText.trim() : '',
        todayText: today ? today.innerText.replace(/\s+/g, ' ').trim().slice(0, 160) : null,
      };
    });
    ok('A1', PLAN[4].name, '真实 h1 唯一且「今日任务」区块存在', shell.h1Count === 1 && shell.h1Text === '首页' && Boolean(shell.todayText), `h1=${shell.h1Text}，today=${snip(shell.todayText)}`, '今日任务：section[aria-labelledby=today-tasks-title]');

    // B1：装备卡片区必须连 DOM、源码、入口文案一起消失。
    const equipment = await page.evaluate(() => ({
      title: document.querySelector('#equipment-title') ? 1 : 0,
      section: document.querySelector('section[aria-labelledby="equipment-title"]') ? 1 : 0,
      text: (document.querySelector('main')?.innerText || '').includes('学习装备'),
      enterLinks: [...document.querySelectorAll('main a')].filter((anchor) => (anchor.getAttribute('aria-label') || '').startsWith('进入：')).length,
    }));
    const equipmentSourceGone = !fs.existsSync(path.join(frontend, 'src/components/EquipmentGrid.tsx'));
    const librarySource = fs.readFileSync(path.join(frontend, 'src/pages/LibraryPage.tsx'), 'utf8');
    const noEquipmentImport = !librarySource.includes('EquipmentGrid');
    ok('B1', PLAN[5].name, '无 #equipment-title / 无「学习装备」文案 / 无「进入：」卡片 / 源文件已删除且页面不再导入', equipment.title === 0 && equipment.section === 0 && !equipment.text && equipment.enterLinks === 0 && equipmentSourceGone && noEquipmentImport, `title=${equipment.title}，section=${equipment.section}，text=${equipment.text}，enterLinks=${equipment.enterLinks}，sourceGone=${equipmentSourceGone}，importGone=${noEquipmentImport}`, 'EquipmentGrid.tsx 已在 87dd3d1 删除');

    // B2：三块的真实 DOM 顺序（用文档位置而不是文案列表）。
    const orderInfo = await page.evaluate(() => {
      const blocks = {
        today: document.querySelector('main section[aria-labelledby="today-tasks-title"]'),
        continue: document.querySelector('main section[aria-labelledby="continue-learning-title"]'),
        pending: document.querySelector('main section[aria-labelledby="pending-title"]'),
      };
      const overview = [...document.querySelectorAll('main details')].find((details) => (details.innerText || '').includes('学习总览'));
      const position = (element) => {
        if (!element) return null;
        const box = element.getBoundingClientRect();
        return Math.round(box.top + window.scrollY);
      };
      return {
        today: position(blocks.today), continue: position(blocks.continue), pending: position(blocks.pending), overview: position(overview),
        headings: {
          today: blocks.today?.querySelector('h2')?.innerText ?? null,
          continue: blocks.continue?.querySelector('h2')?.innerText ?? null,
          pending: blocks.pending?.querySelector('h2')?.innerText ?? null,
        },
      };
    });
    const orderOk = orderInfo.today !== null && orderInfo.continue !== null && orderInfo.pending !== null
      && orderInfo.today < orderInfo.continue && orderInfo.continue < orderInfo.pending && orderInfo.pending < orderInfo.overview;
    ok('B2', PLAN[6].name, 'Y 坐标严格递增：今日任务 < 继续学习 < 待处理 < 学习总览', orderOk, `today=${orderInfo.today}，continue=${orderInfo.continue}，pending=${orderInfo.pending}，overview=${orderInfo.overview}`, `标题=${orderInfo.headings.today} / ${orderInfo.headings.continue} / ${orderInfo.headings.pending}`);

    // B3：总览 details 默认收起，展开后统计可见。
    const overviewBefore = await page.evaluate(() => {
      const visible = (element) => Boolean(element && (element.checkVisibility ? element.checkVisibility() : element.getBoundingClientRect().width > 0));
      const details = [...document.querySelectorAll('main details')].find((item) => (item.innerText || '').includes('学习总览'));
      return details ? { exists: true, open: details.open, summary: (details.querySelector('summary')?.innerText || '').replace(/\s+/g, ' ').trim(), statsVisible: Boolean([...details.querySelectorAll('section[aria-label="学习统计"]')].find(visible)) } : { exists: false };
    });
    let overviewAfter = { open: null, statsVisible: null };
    if (overviewBefore.exists) {
      await page.locator('main details').filter({ hasText: '学习总览' }).locator('summary').first().click();
      await page.waitForTimeout(120);
      overviewAfter = await page.evaluate(() => {
        const visible = (element) => Boolean(element && (element.checkVisibility ? element.checkVisibility() : element.getBoundingClientRect().width > 0));
        const details = [...document.querySelectorAll('main details')].find((item) => (item.innerText || '').includes('学习总览'));
        return { open: details?.open ?? null, statsVisible: Boolean(details && [...details.querySelectorAll('section[aria-label="学习统计"]')].find(visible)) };
      });
    }
    ok('B3', PLAN[7].name, '「学习总览」details 存在、默认收起；展开后「学习统计」可见', overviewBefore.exists && overviewBefore.open === false && overviewBefore.statsVisible === false && overviewAfter.open === true && overviewAfter.statsVisible === true, `exists=${overviewBefore.exists}，默认open=${overviewBefore.open}，展开后open=${overviewAfter.open}，统计可见=${overviewAfter.statsVisible}`, snip(overviewBefore.summary));

    // C1/C2/C3：继续学习 ≤2 项、每项 1 动作、课程项下一讲深链、计划项深链。
    const continueInfo = await page.evaluate(() => {
      const section = document.querySelector('main section[aria-labelledby="continue-learning-title"]');
      if (!section) return null;
      return {
        heading: section.querySelector('h2')?.innerText.trim() ?? null,
        hint: section.innerText.includes('接着上次'),
        items: [...section.querySelectorAll('li')].map((item) => ({
          text: (item.innerText || '').replace(/\s+/g, ' ').trim(),
          links: [...item.querySelectorAll('a')].map((anchor) => ({ href: anchor.getAttribute('href'), text: (anchor.innerText || '').trim() })),
        })),
      };
    });
    const itemAnchors = continueInfo.items.reduce((total, item) => total + item.links.length, 0);
    ok('C1', PLAN[8].name, '继续学习恰好 2 项（数据里 2 门课 + 3 条任务也只取 2），每项恰好 1 个动作链接', continueInfo.items.length === 2 && itemAnchors === 2 && continueInfo.items.every((item) => item.links.length === 1) && continueInfo.heading === '继续学习' && continueInfo.hint, `items=${continueInfo.items.length}，anchors=${itemAnchors}，heading=${continueInfo.heading}`, snip(continueInfo.items.map((item) => item.text).join(' || '), 320));

    const courseItem = continueInfo.items.find((item) => item.text.includes('数据结构与算法'));
    const courseLink = courseItem?.links[0];
    const courseOk = Boolean(courseItem) && courseItem.links.length === 1
      && courseLink?.href === '/courses/course-1/lessons/lesson-4'
      && courseLink?.text === '继续'
      && courseItem.text.includes('下一讲 第 4 讲 图')
      && courseItem.text.includes('3/8 课时')
      && courseItem.text.includes('38%');
    ok('C2', PLAN[9].name, '课程项 href=/courses/course-1/lessons/lesson-4（next_lesson），动作「继续」，meta 含下一讲/3-8 课时/38%', courseOk, `href=${courseLink?.href}，action=${courseLink?.text}，text=${snip(courseItem?.text)}`, snip(courseItem?.text));

    const planItem = continueInfo.items.find((item) => item.text.includes('看课：文件系统'));
    const planLink = planItem?.links[0];
    const planOk = Boolean(planItem) && planItem.links.length === 1
      && planLink?.href === '/courses/course-2/lessons/lesson-2'
      && planLink?.text === '去学习'
      && planItem.text.includes('教材 第5章')
      && planItem.text.includes('30 分钟');
    ok('C3', PLAN[10].name, '计划项标题「看课：文件系统」，href=/courses/course-2/lessons/lesson-2，动作「去学习」，meta 含来源与 30 分钟', planOk, `href=${planLink?.href}，action=${planLink?.text}，text=${snip(planItem?.text)}`, snip(planItem?.text));

    // D1：待处理有数据时三行齐全。
    const pendingInfo = await page.evaluate(() => {
      const section = document.querySelector('main section[aria-labelledby="pending-title"]');
      if (!section) return null;
      return {
        heading: section.querySelector('h2')?.innerText.trim() ?? null,
        badge: section.innerText.includes('3 类'),
        rows: [...section.querySelectorAll('li')].map((row) => ({
          text: (row.innerText || '').replace(/\s+/g, ' ').trim(),
          link: [...row.querySelectorAll('a')].map((anchor) => ({ href: anchor.getAttribute('href'), text: (anchor.innerText || '').trim(), label: anchor.getAttribute('aria-label') })),
        })),
      };
    });
    const pendingLabels = pendingInfo?.rows.map((row) => row.text.split(' ')[0]) ?? [];
    const pendingLinks = pendingInfo?.rows.map((row) => row.link[0]) ?? [];
    const pendingOk = Boolean(pendingInfo) && pendingInfo.rows.length === 3 && pendingInfo.badge
      && pendingLabels.join('|') === '到期复习|待确认归类|解析失败'
      && pendingInfo.rows[0].text.includes('4 项') && pendingInfo.rows[1].text.includes('1 份') && pendingInfo.rows[2].text.includes('1 份')
      && pendingLinks[0]?.href === '/practice?tab=review' && pendingLinks[0]?.text === '去复习'
      && pendingLinks[1]?.href === '/library' && pendingLinks[2]?.href === '/library'
      && (pendingLinks[0]?.label || '').includes('4 项');
    ok('D1', PLAN[11].name, '待处理 3 行：到期复习 4 项→/practice?tab=review；待确认归类 1 份→/library；解析失败 1 份→/library', pendingOk, `rows=${pendingInfo?.rows.length}，badge=${pendingInfo?.badge}，labels=${pendingLabels.join('|')}，links=${pendingLinks.map((link) => link.href).join(',')}`, snip(pendingInfo?.rows.map((row) => row.text).join(' || '), 320));

    // E1：分类树徽章（有数据）——百分比由 mock 状态独立算。
    const badgeInfo = () => page.evaluate(() => {
      const aside = document.querySelector('aside[aria-label="分类导航"]');
      if (!aside) return null;
      return [...aside.querySelectorAll('span[aria-label^="掌握度 "]')].map((chip) => {
        const button = chip.closest('button');
        return { name: button?.querySelector('span')?.textContent?.trim() ?? null, value: chip.getAttribute('aria-label') };
      });
    });
    const badgesMixed = await badgeInfo();
    const badgeMap = Object.fromEntries((badgesMixed ?? []).map((badge) => [badge.name, badge.value]));
    const expectedMixed = expectedBadges();
    const badgesMixedOk = Boolean(badgesMixed) && badgesMixed.length === 3
      && JSON.stringify(badgeMap) === JSON.stringify(expectedMixed)
      && badgeMap['数学'] === '掌握度 70%' && badgeMap['高等数学'] === '掌握度 70%' && badgeMap['全部资料'] === '掌握度 47%';
    ok('E1', PLAN[13].name, '数学 70%、高等数学 70%、全部资料 47%，计算机/英语无徽章，共 3 枚', badgesMixedOk, `实际=${JSON.stringify(badgeMap)}，期望=${JSON.stringify(expectedMixed)}`, '百分比由 mock 六档状态独立计算：s-calc=(0.6+0.8)/2；root=(1.4+0)/3');

    // F1/F2：五皮肤（1280）——主题生效、无横向溢出、运行时颜色随主题变化。
    const themeResults = [];
    const themeColors = {};
    for (const theme of THEMES) {
      await page.setViewportSize({ width: 1280, height: 1000 });
      await gotoHome(theme);
      const result = await page.evaluate(() => {
        const section = document.querySelector('main section[aria-labelledby="continue-learning-title"]');
        const style = section ? getComputedStyle(section) : null;
        return {
          theme: document.documentElement.getAttribute('data-theme'),
          overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
          background: style?.backgroundColor ?? null,
          color: style?.color ?? null,
          pending: Boolean(document.querySelector('main section[aria-labelledby="pending-title"]')),
        };
      });
      themeResults.push({ expected: theme, domTheme: result.theme, overflow: result.overflow, pending: result.pending });
      themeColors[theme] = { background: result.background, color: result.color };
      if (theme === 'night') await screenshot('home-verify-1280-night.png');
      if (theme === 'cartoon') await screenshot('home-verify-1280-cartoon.png');
    }
    const themesOk = themeResults.length === THEMES.length
      && themeResults.every((result) => result.domTheme === result.expected && result.overflow === false && result.pending === true);
    ok('F1', PLAN[17].name, '五个皮肤 data-theme 全部生效、1280 均无横向溢出、三块完整（含待处理）', themesOk, `主题=${themeResults.map((result) => `${result.expected}:${result.overflow ? '溢出' : 'ok'}`).join(' | ')}`, themeResults.map((result) => `${result.expected}→dom=${result.domTheme}`).join(' ; '));

    const colorMatches = [];
    for (const file of sourceFilesToScan) {
      if (!fs.existsSync(file)) { colorMatches.push(`${path.relative(repoRoot, file)}:缺失`); continue; }
      const source = fs.readFileSync(file, 'utf8');
      const matches = source.match(/#[0-9a-fA-F]{3,8}\b|\brgba?\([^)]*\)|\bhsla?\([^)]*\)/g) || [];
      if (matches.length) colorMatches.push(`${path.relative(repoRoot, file)}:${matches.join(',')}`);
    }
    // 注意：夜幕是「浅灰画布 + 深色侧栏」，内容底色本来就是白色，不能拿 paper/night 的背景色是否相同当判据。
    // 正确判据：新组件源码无硬编码色 + 五皮肤实际计算色随 token 变化（至少 3 种签名）。
    const colorSignatures = new Set(themeResults.map((result) => `${themeColors[result.expected]?.background}|${themeColors[result.expected]?.color}`));
    const runtimeThemed = colorSignatures.size >= 3 && themeColors.paper?.color !== themeColors.night?.color;
    ok('F2', PLAN[18].name, 'Q6 组件源码无硬编码 hex/rgb/hsl；五皮肤区块计算色至少 3 种签名且纸墨/夜幕文字色不同（走主题 token）', colorMatches.length === 0 && runtimeThemed, `源码命中=${colorMatches.join(' ; ') || '无'}；计算色签名=${colorSignatures.size} 种`, `${[...colorSignatures].join(' ; ')}；theme.ts 仅作元数据（未扫描）`);

    // D2：零数据时待处理整块不渲染。
    state.documents = 'zero';
    state.reviewDue = 0;
    await page.setViewportSize({ width: 1280, height: 1000 });
    await gotoHome('paper');
    const zeroPending = await page.evaluate(() => {
      const section = document.querySelector('main section[aria-labelledby="pending-title"]');
      const mainText = document.querySelector('main')?.innerText || '';
      const overview = [...document.querySelectorAll('main details')].find((details) => (details.innerText || '').includes('学习总览'));
      const position = (element) => { if (!element) return null; const box = element.getBoundingClientRect(); return Math.round(box.top + window.scrollY); };
      return {
        pending: Boolean(section),
        text: mainText.includes('待处理'),
        today: position(document.querySelector('main section[aria-labelledby="today-tasks-title"]')),
        continueLearning: position(document.querySelector('main section[aria-labelledby="continue-learning-title"]')),
        overview: position(overview),
        badges: document.querySelectorAll('aside[aria-label="分类导航"] span[aria-label^="掌握度 "]').length,
      };
    });
    const zeroPendingOk = zeroPending.pending === false && zeroPending.text === false
      && zeroPending.today !== null && zeroPending.continueLearning !== null && zeroPending.overview !== null
      && zeroPending.today < zeroPending.continueLearning && zeroPending.continueLearning < zeroPending.overview;
    ok('D2', PLAN[12].name, '待处理 section 与「待处理」文案都不存在；今日任务、继续学习、学习总览仍在且顺序正确；混合知识点下徽章仍 3 枚', zeroPendingOk && zeroPending.badges === 3, `pending=${zeroPending.pending}，text=${zeroPending.text}，Y=${zeroPending.today}/${zeroPending.continueLearning}/${zeroPending.overview}，badges=${zeroPending.badges}`, 'mock: review_due=0 且无待确认/解析失败资料');
    await screenshot('home-verify-1280-pending-empty.png');

    // E2：无知识点数据 → 无徽章。
    state.points = 'none';
    state.documents = 'full';
    state.reviewDue = 4;
    await gotoHome('paper');
    const badgesNone = await badgeInfo();
    const categoryStillThere = await page.evaluate(() => Boolean([...document.querySelectorAll('aside[aria-label="分类导航"] button')].find((button) => (button.innerText || '').includes('数学'))));
    ok('E2', PLAN[14].name, '知识点为空时徽章 0 枚，但分类节点（数学）仍在渲染', (badgesNone?.length ?? -1) === 0 && categoryStillThere, `badges=${badgesNone?.length}，数学节点=${categoryStillThere}`, 'mock: /api/knowledge-points → []');

    // E3：全「没接触过」→ 0% 不显示。
    state.points = 'untouched';
    await gotoHome('paper');
    const badgesUntouched = await badgeInfo();
    ok('E3', PLAN[15].name, '所有知识点都是「没接触过」（0%）时徽章 0 枚', (badgesUntouched?.length ?? -1) === 0, `badges=${badgesUntouched?.length}`, 'mock: 3 个知识点 understanding_status=没接触过，权重 0 → categoryMasteryPercents 不入表');

    // E4：恢复混合数据 → 徽章重新出现（反静态渲染）。
    state.points = 'mixed';
    await gotoHome('paper');
    const badgesRestored = await badgeInfo();
    const restoredMap = Object.fromEntries((badgesRestored ?? []).map((badge) => [badge.name, badge.value]));
    ok('E4', PLAN[16].name, '切回混合数据后徽章重新出现，数值与首次一致（数学 70%）', (badgesRestored?.length ?? -1) === 3 && restoredMap['数学'] === '掌握度 70%', `badges=${badgesRestored?.length}，数学=${restoredMap['数学']}`, JSON.stringify(restoredMap));

    // F3：390px。
    await page.setViewportSize({ width: 390, height: 844 });
    await gotoHome('paper');
    const mobile = await page.evaluate(() => {
      const overflow = document.documentElement.scrollWidth > window.innerWidth + 1;
      const box = (selector) => {
        const element = document.querySelector(selector);
        if (!element) return null;
        const rect = element.getBoundingClientRect();
        return { left: Math.round(rect.left), right: Math.round(rect.right), width: Math.round(rect.width) };
      };
      return {
        overflow,
        today: box('main section[aria-labelledby="today-tasks-title"]'),
        continueLearning: box('main section[aria-labelledby="continue-learning-title"]'),
        pending: box('main section[aria-labelledby="pending-title"]'),
        continueItems: document.querySelectorAll('main section[aria-labelledby="continue-learning-title"] li').length,
        viewport: window.innerWidth,
      };
    });
    const mobileFits = [mobile.today, mobile.continueLearning, mobile.pending].every((item) => item && item.right <= mobile.viewport + 1 && item.width > 0);
    ok('F3', PLAN[19].name, '390px scrollWidth 不超宽，三块都在视口内且继续学习 2 项可读', mobile.overflow === false && mobileFits && mobile.continueItems === 2, `overflow=${mobile.overflow}，today=${JSON.stringify(mobile.today)}，continue=${JSON.stringify(mobile.continueLearning)}，pending=${JSON.stringify(mobile.pending)}`, `viewport=${mobile.viewport}`);
    await screenshot('home-verify-390-paper.png');

    // F4：5 张截图落盘。
    const screenshotChecks = SCREENSHOTS.map((name) => {
      const file = path.join(shotsDir, name);
      return { name, exists: fs.existsSync(file), bytes: fs.existsSync(file) ? fs.statSync(file).size : 0 };
    });
    ok('F4', PLAN[20].name, '5 张截图都存在且 >5KB', screenshotChecks.every((item) => item.exists && item.bytes > 5000), screenshotChecks.map((item) => `${item.name}:${item.bytes}B`).join(' | '), shotsDir);

    // 环境与隔离。
    ok('ENV3', PLAN[2].name, '外部请求 0（所有请求 origin 都是临时 preview）', externalRequests.length === 0, `外部请求=${externalRequests.length}`, snip(externalRequests.join(' | ') || '无'));
    ok('ENV4', PLAN[3].name, 'pageerror=0 且 console error=0', report.pageErrors.length === 0 && report.consoleErrors.length === 0, `pageerror=${report.pageErrors.length}，console error=${report.consoleErrors.length}`, snip([...report.pageErrors, ...report.consoleErrors].join(' | ') || '无'));
    report.requests = { total: requests.length, external: externalRequests.length, sample: requests.slice(0, 40) };
    report.mock = {
      categories: categories.map((node) => node.name),
      subjects: subjects.map((subject) => ({ id: subject.id, category_id: subject.category_id })),
      pointScenarios: Object.fromEntries(STATES.map((key) => [key, pointSets[key].map((point) => point.understanding_status)])),
      courses: courses.map((course) => ({ id: course.id, percent: course.percent, next_lesson_id: course.next_lesson_id })),
      pendingScenario: { full: { reviewDue: 4, pendingConfirm: 1, failed: 1 }, zero: { reviewDue: 0, pendingConfirm: 0, failed: 0 } },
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
      { id: 'META-CORE-EQUIPMENT', label: '装备卡片区确实不存在', ids: ['B1'] },
      { id: 'META-CORE-ORDER', label: '三块顺序：今日任务→继续学习→待处理', ids: ['B2'] },
      { id: 'META-CORE-PENDING-HIDDEN', label: '待处理零数据时整块隐藏', ids: ['D2'] },
      { id: 'META-CORE-BADGES', label: '分类树徽章按数据显隐并显示百分比', ids: ['E1', 'E2', 'E3', 'E4'] },
      { id: 'META-CORE-MOBILE-THEME', label: '390px 无溢出、五皮肤无硬编码色', ids: ['F1', 'F2', 'F3'] },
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
