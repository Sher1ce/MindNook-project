// Domain: 资. 学科档案 Q8 生产浏览器验收：真实构建产物 + mock 业务接口，绝不访问 8000。
// node tests/frontend_q8_subjects_browser.cjs <playwright module path>
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
const { pathToFileURL } = require('node:url');

const frontend = path.resolve(__dirname, '../frontend');
const req = createRequire(path.join(frontend, 'package.json'));
const shots = path.resolve(__dirname, '../docs/audit');
const artifacts = path.join(__dirname, 'artifacts/q8');
const now = Date.now();
const iso = (daysAgo) => new Date(now - daysAgo * 86_400_000).toISOString();
const THEMES = ['paper', 'sunny', 'night', 'mist', 'cartoon'];

const categories = [
  {
    id: 'cat-math', parent_id: null, name: '数学', sort: 0, children: [
      { id: 'cat-calc', parent_id: 'cat-math', name: '高等数学', sort: 0, children: [] },
    ],
  },
  {
    id: 'cat-cs', parent_id: null, name: '计算机', sort: 1, children: [
      { id: 'cat-py', parent_id: 'cat-cs', name: '蓝山（Python）', sort: 0, children: [] },
    ],
  },
  { id: 'cat-en', parent_id: null, name: '英语', sort: 2, children: [] },
];

const subjects = [
  { id: 's-calc', name: '高等数学', description: '', color: '#496989', icon: '📐', document_count: 10, chunk_count: 240, created_at: iso(40), category_id: 'cat-calc' },
  { id: 's-lin', name: '线性代数', description: '矩阵与特征值', color: '#496989', icon: '📐', document_count: 4, chunk_count: 60, created_at: iso(30), category_id: 'cat-math' },
  { id: 's-py', name: '蓝山 · Python 智能体', description: '异步与并发', color: '#496989', icon: '💻', document_count: 4, chunk_count: 35, created_at: iso(20), category_id: 'cat-py' },
  { id: 's-en', name: '英语四级', description: '', color: '#496989', icon: '📖', document_count: 3, chunk_count: 12, created_at: iso(12), category_id: 'cat-en' },
  { id: 's-free', name: '我的研究', description: '临时资料', color: '#496989', icon: '📘', document_count: 2, chunk_count: 8, created_at: iso(3) },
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
  { id: 'course-py-1', title: '蓝山 · Python 智能体实战', subject_id: 's-py', subject_name: '蓝山 · Python 智能体', status: 'active', total_lessons: 4, completed_lessons: 1, percent: 25, source_document_ids: [], created_at: iso(10) },
  { id: 'course-py-2', title: '蓝山 · Python 异步编程', subject_id: 's-py', subject_name: '蓝山 · Python 智能体', status: 'draft', total_lessons: 3, completed_lessons: 0, percent: 0, source_document_ids: [], created_at: iso(9) },
  { id: 'course-orphan', title: '独立课程', subject_id: null, subject_name: null, status: 'active', total_lessons: 2, completed_lessons: 0, percent: 0, source_document_ids: [], created_at: iso(8) },
];

const looseDocument = (index) => ({
  id: `doc-loose-${index}`, title: `未归类资料 ${index}`, subject_id: null, source_type: 'text',
  status: 'ready', chunk_count: 1, char_count: 10, tags: [], created_at: iso(1), warnings: [],
});

(async () => {
  fs.mkdirSync(artifacts, { recursive: true });
  fs.mkdirSync(shots, { recursive: true });
  const { preview } = await import(pathToFileURL(req.resolve('vite')).href);
  const server = await preview({ root: frontend, configFile: false, preview: { host: '127.0.0.1', port: 0, strictPort: true } });
  const base = `http://127.0.0.1:${server.httpServer.address().port}`;
  let browser;
  let checks = 0;
  const ok = (value, message) => { checks++; assert.ok(value, message); };
  const docs = [];
  try {
    const { chromium } = require(process.argv[2] || 'playwright');
    browser = await chromium.launch({ headless: true, ...(process.platform === 'win32' ? { channel: 'msedge' } : {}) });
    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, serviceWorkers: 'block' });
    const page = await context.newPage();
    page.setDefaultTimeout(12000);
    const errors = [];
    let unclassifiedCount = 2;
    page.on('pageerror', (error) => errors.push(error.message));
    await context.route('**/*', async (route) => {
      const request = route.request();
      const url = new URL(request.url());
      assert.equal(url.origin, base, '验收不允许外部请求');
      if (!url.pathname.startsWith('/api/')) return route.continue();
      const reply = (json) => route.fulfill({ json });
      const endpoint = url.pathname;
      if (endpoint === '/api/subjects') return reply(subjects);
      if (endpoint === '/api/categories/tree') return reply({ items: categories, total: categories.length });
      if (endpoint === '/api/mastery/map') return reply(mastery);
      if (endpoint === '/api/review/subjects') return reply(due);
      if (endpoint === '/api/courses') return reply(courses);
      if (endpoint === '/api/documents') {
        return reply(url.searchParams.get('subject_id') === 'none'
          ? Array.from({ length: unclassifiedCount }, (_, index) => looseDocument(index)) : []);
      }
      if (endpoint === '/api/health') return reply({ status: 'ok', llm_mode: 'fake' });
      if (endpoint === '/api/stats') return reply({ subjects: 5, documents: 40, chunks: 300, quizzes: 0, review_due: 0, cards: 0, knowledge_points: 80 });
      if (endpoint === '/api/wordbook/stats') return reply({ total: 0 });
      if (endpoint === '/api/knowledge-points' || endpoint === '/api/subjects/s-calc/archives') return reply([]);
      if (endpoint === '/api/today') {
        const empty = { count: 0, estimated_minutes: 0, entry_url: '/practice', items: [] };
        return reply({ date: '2026-11-15', generated_at: iso(0), total: 0, estimated_minutes: 0, reviews: empty, words: empty, knowledge_points: empty, completed: false });
      }
      if (endpoint === '/api/learning/plan') return reply({ day: '2026-11-15', tasks: [], total_minutes: 0, mode: 'normal' });
      if (endpoint === '/api/learning/suggest') return reply({ suggestion: null });
      if (endpoint.startsWith('/api/learning/insights/')) {
        return reply({ summary: '', suggestion: '', days_active: 0, events: 0, learned_blocks: 0, answered: 0, correct: 0 });
      }
      if (endpoint === '/api/quotes/today') return reply({});
      return reply([]);
    });

    const gotoSubjects = async (query = '') => {
      await page.goto(`${base}/subjects${query}`);
      await page.locator('[data-group-toggle]').first().waitFor();
    };
    const metric = (subjectId, name) => page.locator(`li[data-subject="${subjectId}"] [data-metric="${name}"]`);
    const rowHeight = (subjectId) => page.locator(`li[data-subject="${subjectId}"] > div`).first()
      .evaluate((node) => Math.round(node.getBoundingClientRect().height));

    // 1. 页面模板：标题 + 一句话职责 + 唯一主行动。
    await gotoSubjects('?theme=paper');
    ok(await page.getByRole('heading', { name: '学科档案', level: 1 }).count() === 1, '页面标题必须唯一');
    ok((await page.locator('main header').first().innerText()).includes('选一个学科，看进度和资料'), '必须有职责句');
    ok(await page.locator('[data-page-primary]').count() === 1, '一屏只允许一个主行动');
    ok((await page.locator('[data-page-primary]').innerText()).includes('新建学科'), '主行动是新建学科');
    ok(await page.getByRole('button', { name: '学科档案的更多操作' }).count() === 1, '次要操作收进 ⋯');

    // 2. 按大类分组，组可折叠。
    const groupNames = await page.locator('[data-group-toggle]').allInnerTexts();
    ok(groupNames.length === 4, `应有 4 个大类分组，实际 ${groupNames.length}`);
    ok(['数学', '计算机', '英语', '未分类学科'].every((name, index) => groupNames[index].includes(name)), '大类顺序与未分类兜底');
    ok(groupNames[0].includes('2 个学科') && groupNames[0].includes('14 份资料'), '组头给学科数与资料数');
    ok(await page.locator('[data-group-toggle="cat-math"]').getAttribute('aria-expanded') === 'true', '默认展开');
    ok(await page.locator('li[data-subject]').count() === 5, '学科为行');
    const mathToggle = page.locator('[data-group-toggle="cat-math"]');
    await mathToggle.click();
    ok(await mathToggle.getAttribute('aria-expanded') === 'false', '收起后 aria-expanded=false');
    ok(await page.locator('#subject-group-cat-math').isHidden(), '收起后学科面板隐藏');
    ok(await page.locator('li[data-subject="s-py"]').isVisible(), '只收起当前大类');
    await mathToggle.click();
    ok(await page.locator('li[data-subject="s-calc"]').isVisible(), '可再次展开');

    // 3. 学科行：名称 | 资料/片段 | 知识点 | 掌握度 | 到期复习 | 最近活动 | ⋯。
    ok(await page.locator('li[data-subject="s-calc"] a[href="/subjects/s-calc"]').count() === 1, '学科名进详情');
    ok((await page.locator('li[data-subject="s-calc"] p').first().innerText()).trim() === '—', '空描述统一显示「—」');
    ok((await page.locator('li[data-subject="s-lin"] p').first().innerText()).trim() === '矩阵与特征值', '有描述时照原样显示');
    ok((await metric('s-calc', 'documents').innerText()).includes('10 / 240'), '资料/片段同口径');
    ok((await metric('s-calc', 'knowledge').innerText()).includes('40'), '知识点数与掌握图一致');
    ok((await metric('s-calc', 'mastery').innerText()).includes('50%'), '掌握度=能独立做及以上占比');
    ok((await metric('s-calc', 'due').innerText()).includes('3'), '到期复习数');
    ok((await metric('s-calc', 'activity').innerText()).includes('2 天前'), '最近活动取作答证据时间');
    ok((await metric('s-lin', 'mastery').innerText()).includes('—'), '无知识点时掌握度显示「—」');
    ok((await metric('s-lin', 'knowledge').innerText()).includes('0'), '没有知识点时知识数为 0');
    ok((await metric('s-en', 'activity').innerText()).includes('—'), '没有作答证据时最近活动显示「—」');
    ok(await page.getByRole('button', { name: '高等数学的操作' }).count() === 1, '每行有 ⋯ 菜单');
    const heights = await Promise.all(subjects.map((subject) => rowHeight(subject.id)));
    ok(heights.every((height) => height >= 44 && height <= 56), `桌面行高 44–56，实际 ${heights.join('/')}`);
    ok(await page.locator('[data-list-header]').evaluate((node) => getComputedStyle(node).position) === 'sticky', '表头常驻');
    ok(await page.locator('[data-list-header] > span').count() === 7, '表头 6 列 + 操作列');
    const tiny = await page.evaluate(() => [...document.querySelectorAll('li[data-subject] *, [data-group-toggle] *')]
      .filter((node) => !node.children.length && node.textContent.trim())
      .map((node) => parseFloat(getComputedStyle(node).fontSize)).filter((size) => size < 13));
    ok(tiny.length === 0, `正文不得小于 13px：${tiny.join(',')}`);

    // 4. 课程折叠在学科行下，不再与学科平级。
    const pyToggle = page.locator('[data-course-toggle="s-py"]');
    ok((await pyToggle.innerText()).includes('2 门课程'), '学科行下有课程入口');
    ok(await pyToggle.getAttribute('aria-expanded') === 'false', '课程默认收起');
    ok(await page.getByText('蓝山 · Python 智能体实战').count() === 0, '收起时不渲染课程');
    await pyToggle.click();
    const courseLink = page.locator('a[href="/courses/course-py-1"]');
    await courseLink.waitFor();
    ok(await courseLink.evaluate((node) => node.closest('li[data-subject]')?.dataset.subject) === 's-py', '课程收在学科行下');
    ok(await page.locator('#subject-group-cat-cs > li[data-subject]').count() === 1, '课程不是与学科平级的行');
    ok(await page.getByText('独立课程').count() === 0, '无归属课程不上本页');
    ok(await page.locator('[data-course-toggle="s-lin"]').count() === 0, '没有课程时不显示空入口');

    // 5. 去重：不再重复「进入 →」「N 份归档」。
    const bodyText = await page.locator('main').innerText();
    ok(!bodyText.includes('进入'), '去除重复的「进入 →」');
    ok(!bodyText.includes('份归档'), '去除重复的「N 份归档」');

    // 6. Q7 未分类入口：有数据时带数量并跳资料库。
    const looseLink = page.getByRole('link', { name: /未分类资料/ });
    ok(await looseLink.count() === 1, '有未分类资料时显示入口');
    ok(await looseLink.getAttribute('href') === '/library?subject=none', '未分类入口指向资料库');
    ok((await looseLink.innerText()).includes('2 份'), '未分类入口显示数量');

    // 7. 截图（1440，纸张 / 卡通）。
    await page.screenshot({ path: path.join(shots, 'q8-subjects-paper.png'), fullPage: true });
    docs.push('q8-subjects-paper.png');
    for (const theme of THEMES) {
      await gotoSubjects(`?theme=${theme}`);
      ok(await page.locator('html').getAttribute('data-theme') === theme, `${theme} 皮肤生效`);
      const expanded = page.locator('[data-course-toggle="s-py"]');
      await expanded.click();
      ok(await page.locator('a[href="/courses/course-py-2"]').isVisible(), `${theme} 课程展开可见`);
      ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${theme} 1440 无横向溢出`);
      const themedHeights = await Promise.all(subjects.map((subject) => rowHeight(subject.id)));
      ok(themedHeights.every((height) => height >= 44 && height <= 56), `${theme} 行高合规`);
      if (theme === 'cartoon') {
        await page.screenshot({ path: path.join(shots, 'q8-subjects-cartoon.png'), fullPage: true });
        docs.push('q8-subjects-cartoon.png');
      }
    }

    // 8. 390px：无横向溢出、正文仍 ≥13px。
    await page.setViewportSize({ width: 390, height: 844 });
    await gotoSubjects('?theme=paper');
    ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), '390 无横向溢出');
    ok(await page.evaluate(() => {
      const list = document.querySelector('section[aria-label="学科分组列表"]');
      return Boolean(list) && list.getBoundingClientRect().right <= innerWidth + 1;
    }), '390 列表不越界');
    ok(await page.locator('[data-group-toggle="cat-math"]').isVisible(), '390 分组可见');
    const mobileTiny = await page.evaluate(() => [...document.querySelectorAll('li[data-subject] *, [data-group-toggle] *')]
      .filter((node) => !node.children.length && node.textContent.trim())
      .map((node) => parseFloat(getComputedStyle(node).fontSize)).filter((size) => size < 13));
    ok(mobileTiny.length === 0, '390 正文不得小于 13px');
    await page.locator('[data-course-toggle="s-py"]').click();
    await page.screenshot({ path: path.join(shots, 'q8-subjects-390.png'), fullPage: true });
    docs.push('q8-subjects-390.png');

    // 9. Q7 空态：未分类为 0 时入口隐藏，资料库说明「已全部归类」。
    unclassifiedCount = 0;
    await page.setViewportSize({ width: 1440, height: 1000 });
    await gotoSubjects('?theme=paper');
    ok(await page.getByRole('link', { name: /未分类资料/ }).count() === 0, '未分类为 0 时入口隐藏');
    await page.goto(`${base}/library?subject=none&theme=paper`);
    await page.getByRole('heading', { name: '未分类资料已全部归类' }).waitFor();
    ok((await page.locator('main').innerText()).includes('已全部归类'), '资料库空态说明已全部归类');

    // 10. 源码不许硬编码颜色（皮肤变量除外）。
    for (const file of ['src/pages/SubjectsPage.tsx', 'src/components/subject/SubjectArchiveList.tsx', 'src/components/subject/useSubjectsOverview.ts']) {
      const source = fs.readFileSync(path.join(frontend, file), 'utf8');
      ok(!/#[0-9a-fA-F]{3,8}\b/.test(source), `${file} 不得硬编码十六进制颜色`);
      ok(!/\b(?:rgba?|hsla?)\(/.test(source), `${file} 不得硬编码 rgb/hsl 颜色`);
    }

    assert.deepEqual(errors, [], `页面脚本错误：${errors.join(' | ')}`);
    console.log(`PASS: ${checks} 项断言 · 分组折叠/学科行/课程收在学科下/未分类显隐/空态/${THEMES.length} 皮肤/390px · 截图 ${docs.join(' ')} · 零脚本错误`);
  } finally {
    if (browser) await browser.close();
    await new Promise((resolve) => server.httpServer.close(resolve));
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
