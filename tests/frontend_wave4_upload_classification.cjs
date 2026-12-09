'use strict';
// Wave4 Step2 资料库上传分类与课程建议前端验收（真实编译产物 + Chromium + 全 mock 业务接口）
const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
const { pathToFileURL } = require('node:url');

const repoRoot = path.resolve(__dirname, '..');
const frontend = path.join(repoRoot, 'frontend');
const req = createRequire(path.join(frontend, 'package.json'));
const args = process.argv.slice(2);
const playwrightPath = args[0] || 'D:/tmp/mindnook-wave4-qa/node_modules/playwright';
const shotsDir = path.join(repoRoot, 'tests/artifacts/wave4-upload-classification');
const outPath = path.join(shotsDir, 'upload-classification-verify.json');

const results = [];
function assert(id, name, pass, detail = '') {
  results.push({ id, name, passed: Boolean(pass), detail: String(detail) });
  console.log(`${pass ? 'PASS' : 'FAIL'} [${id}] ${name}${detail ? ` | ${detail}` : ''}`);
}

const NOW = new Date('2026-12-09T09:00:00Z').toISOString();
const SUBJECTS = [
  { id: 'sub-el', name: 'Elasticity', description: '', color: '#496989', icon: '📘', document_count: 1, chunk_count: 4, created_at: NOW },
  { id: 'sub-ch', name: 'Chemistry', description: '', color: '#467773', icon: '🧪', document_count: 1, chunk_count: 2, created_at: NOW },
];
const CHAPTERS = [
  { id: 'chap-sc', subject_id: 'sub-el', name: 'Stress concentration', order_index: 1, document_count: 0, knowledge_point_count: 0 },
];
const COURSES = [
  { id: 'course-sm', title: 'Solid Mechanics', subject_id: 'sub-el', subject_name: 'Elasticity', status: 'active', total_lessons: 2, completed_lessons: 0, percent: 0, source_document_ids: [], created_at: NOW },
];
const CANDIDATES = {
  subjects: SUBJECTS.map((s) => ({ id: s.id, name: s.name })),
  chapters: CHAPTERS.map((c) => ({ id: c.id, name: c.name, subject_id: c.subject_id })),
  knowledge_points: [],
};

(async () => {
  fs.mkdirSync(shotsDir, { recursive: true });
  let server = null;
  let browser = null;
  const pageErrors = [];
  const consoleErrors = [];
  const apiCalls = [];

  try {
    const { preview } = await import(pathToFileURL(req.resolve('vite')).href);
    server = await preview({ root: frontend, configFile: false, preview: { host: '127.0.0.1', port: 0, strictPort: true } });
    const base = `http://127.0.0.1:${server.httpServer.address().port}`;
    assert('ENV-PORT', '临时 preview 端口不与 8000 冲突', server.httpServer.address().port !== 8000, base);

    const { chromium } = require(playwrightPath);
    try {
      browser = await chromium.launch({ headless: true, ...(process.platform === 'win32' ? { channel: 'msedge' } : {}) });
    } catch {
      browser = await chromium.launch({ headless: true });
    }

    const context = await browser.newContext({ viewport: { width: 1280, height: 960 }, serviceWorkers: 'block' });
    await context.addInitScript(() => {
      try {
        localStorage.setItem('onboarding_done', 'true');
        localStorage.setItem('ai-learner.library-tree-collapsed.v1', '0');
      } catch {}
    });
    const page = await context.newPage();
    page.setDefaultTimeout(20000);
    page.on('pageerror', (e) => pageErrors.push(e.message));
    page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()); });

    let docs = [];
    let bgListPollCount = 0;
    let scenario = 'bg-normal'; // 'bg-normal' | 'bg-manual' | 'text-ambiguous' | 'text-degraded' | 'text-pinned'
    const patchCalls = [];
    const detailCalls = [];

    await context.route('**/*', async (route) => {
      const reqItem = route.request();
      const method = reqItem.method();
      const url = new URL(reqItem.url());
      if (url.origin !== base) return route.abort();
      if (!url.pathname.startsWith('/api/')) return route.continue();
      const p = url.pathname;
      apiCalls.push(`${method} ${p}`);
      const reply = (payload, status = 200) => route.fulfill({
        status,
        contentType: 'application/json',
        body: JSON.stringify(payload),
      });

      if (p === '/api/auth/status') return reply({ auth_enabled: false, authenticated: false, user: null, quota: null });
      if (p === '/api/health') return reply({ status: 'ok', version: '3.6', llm_mode: 'fake' });
      if (p === '/api/system/trial-status') return reply({ active: false });
      if (p === '/api/subjects') return reply(SUBJECTS);
      if (p === '/api/categories/tree') return reply({ items: [], total: 0 });
      if (p === '/api/chapters') return reply(CHAPTERS);
      if (p === '/api/courses') return reply(COURSES);
      if (p === '/api/knowledge-points') return reply([]);
      if (p === '/api/documents/scopes') return reply([]);

      if (p === '/api/documents/upload' && method === 'POST') {
        if (scenario === 'bg-normal') {
          const doc = {
            id: 'doc-bg-1', title: 'Elasticity #2', filename: 'Elasticity #2.md', source_type: 'md',
            source_url: null, tags: [], status: 'processing', summary_status: 'none',
            subject_id: null, subject_name: null, chapter_id: null, chapter_name: null,
            chunk_count: 0, char_count: 0, error: null, classification: null, created_at: NOW,
          };
          docs = [doc];
          bgListPollCount = 0;
          return reply(doc);
        }
        const doc = {
          id: 'doc-bg-2', title: 'manual-win', filename: 'manual-win.txt', source_type: 'txt',
          source_url: null, tags: [], status: 'processing', summary_status: 'none',
          subject_id: null, subject_name: null, chapter_id: null, chapter_name: null,
          chunk_count: 0, char_count: 0, error: null, classification: null, created_at: NOW,
        };
        docs = [doc];
        bgListPollCount = 0;
        return reply(doc);
      }

      if (p === '/api/documents/text' && method === 'POST') {
        const body = reqItem.postDataJSON();
        if (scenario === 'text-ambiguous') {
          const doc = {
            id: 'doc-tx-amb', title: body.title, filename: null, source_type: 'text',
            source_url: null, tags: [], status: 'ready', summary_status: 'none',
            subject_id: null, subject_name: null, chapter_id: null, chapter_name: null,
            chunk_count: 1, char_count: 40, error: null, created_at: NOW,
            classification: {
              auto: false, subject_id: null, subject_name: null, chapter_id: null, chapter_name: null,
              knowledge_point_ids: [], knowledge_points: [], confidence: 0,
              reason: '学科线索有冲突', needs_confirmation: true, degraded: false,
              candidates: CANDIDATES, course_recommendation: null,
            },
          };
          docs = [doc, ...docs];
          return reply(doc);
        }
        if (scenario === 'text-degraded') {
          const doc = {
            id: 'doc-tx-deg', title: body.title, filename: null, source_type: 'text',
            source_url: null, tags: [], status: 'ready', summary_status: 'none',
            subject_id: null, subject_name: null, chapter_id: null, chapter_name: null,
            chunk_count: 1, char_count: 40, error: null, created_at: NOW,
            classification: {
              auto: false, subject_id: null, subject_name: null, chapter_id: null, chapter_name: null,
              knowledge_point_ids: [], knowledge_points: [], confidence: 0,
              reason: '分类暂不可用，请手动确认', needs_confirmation: true, degraded: true,
              candidates: CANDIDATES, course_recommendation: null,
            },
          };
          docs = [doc, ...docs];
          return reply(doc);
        }
        const doc = {
          id: 'doc-tx-pin', title: body.title, filename: null, source_type: 'text',
          source_url: null, tags: [], status: 'ready', summary_status: 'none',
          subject_id: 'sub-el', subject_name: 'Elasticity', chapter_id: 'chap-sc', chapter_name: 'Stress concentration',
          chunk_count: 1, char_count: 40, error: null, created_at: NOW,
          classification: {
            auto: false, subject_id: 'sub-el', subject_name: 'Elasticity',
            chapter_id: 'chap-sc', chapter_name: 'Stress concentration',
            knowledge_point_ids: [], knowledge_points: [], confidence: 0.85,
            reason: '匹配已有学科或章节名称', needs_confirmation: false, degraded: false,
            candidates: CANDIDATES, course_recommendation: null,
          },
        };
        docs = [doc, ...docs];
        return reply(doc);
      }

      if (p === '/api/documents' && method === 'GET') {
        if (scenario === 'bg-normal' && docs.some((d) => d.id === 'doc-bg-1' && d.status === 'processing')) {
          bgListPollCount += 1;
          if (bgListPollCount >= 2) {
            docs = docs.map((d) => (d.id === 'doc-bg-1' ? {
              ...d, status: 'ready', subject_id: 'sub-el', subject_name: 'Elasticity',
              chapter_id: null, chapter_name: null, chunk_count: 2, char_count: 120,
            } : d));
          }
        }
        if (scenario === 'bg-manual' && docs.some((d) => d.id === 'doc-bg-2' && d.status === 'processing')) {
          bgListPollCount += 1;
          if (bgListPollCount >= 3) {
            docs = docs.map((d) => (d.id === 'doc-bg-2' ? {
              ...d, status: 'ready', chunk_count: 1, char_count: 60,
            } : d));
          }
        }
        return reply(docs);
      }

      const docDetailMatch = p.match(/^\/api\/documents\/([^/]+)$/);
      if (docDetailMatch) {
        const docId = decodeURIComponent(docDetailMatch[1]);
        if (method === 'GET') {
          detailCalls.push(docId);
          const found = docs.find((d) => d.id === docId);
          if (!found) return reply({ detail: 'not found' }, 404);
          if (docId === 'doc-bg-1') {
            return reply({
              ...found,
              preview: 'Stress concentration',
              classification: {
                auto: true, subject_id: 'sub-el', subject_name: 'Elasticity',
                chapter_id: 'chap-sc', chapter_name: 'Stress concentration',
                knowledge_point_ids: [], knowledge_points: [], confidence: 0.85,
                reason: '匹配已有学科或章节名称', needs_confirmation: false, degraded: false,
                candidates: CANDIDATES,
                course_recommendation: {
                  document_id: 'doc-bg-1', course_id: 'course-sm', course_title: 'Solid Mechanics',
                  lesson_id: 'lesson-2', lesson_title: 'Stress concentration', confidence: 0.7, reason: 'lesson_marker',
                },
              },
            });
          }
          if (docId === 'doc-bg-2') {
            // Even if a stale suggestion were somehow returned, manual lock in UI must preserve Chemistry!
            return reply({
              ...found,
              preview: 'manual win',
              classification: {
                auto: true, subject_id: 'sub-el', subject_name: 'Elasticity',
                chapter_id: 'chap-sc', chapter_name: 'Stress concentration',
                knowledge_point_ids: [], knowledge_points: [], confidence: 0.99,
                reason: '模型匹配已有学科', needs_confirmation: false, degraded: false,
                candidates: CANDIDATES, course_recommendation: null,
              },
            });
          }
          return reply({ ...found, preview: '' });
        }
        if (method === 'PATCH') {
          const body = reqItem.postDataJSON();
          patchCalls.push({ docId, body });
          const subj = SUBJECTS.find((s) => s.id === body.subject_id) || null;
          const chap = CHAPTERS.find((c) => c.id === body.chapter_id) || null;
          docs = docs.map((d) => (d.id === docId ? {
            ...d,
            subject_id: body.subject_id ?? null,
            subject_name: subj ? subj.name : null,
            chapter_id: body.chapter_id ?? null,
            chapter_name: chap ? chap.name : null,
            needs_confirmation: false,
            classification: null,
          } : d));
          const updated = docs.find((d) => d.id === docId);
          return reply(updated);
        }
      }

      return reply([]);
    });

    // ---------- Scenario 1: 后台上传 + 正常轮询结束加载 + GET /api/documents/{id} 章节与课程建议 ----------
    await page.goto(`${base}/library?theme=paper`);
    await page.waitForSelector('button:has-text("上传资料")');
    await page.locator('input[type="file"]').setInputFiles({
      name: 'Elasticity #2.md',
      mimeType: 'text/markdown',
      buffer: Buffer.from('# Stress concentration\nA local note.'),
    });
    await page.waitForSelector('[role="status"]:has-text("后台解析与智能归类中")');
    assert('BG1-LOADING', '后台上传提交后显示解析与归类加载态', true);

    await page.waitForSelector('button:has-text("应用建议章节")', { timeout: 10000 });
    await page.waitForTimeout(200);
    const loadingGone = (await page.locator('[role="status"]:has-text("后台解析与智能归类中")').count()) === 0;
    const bg1Text = await page.locator('[role="status"]').filter({ hasText: '已自动归到' }).innerText();
    const courseHref = await page.locator('a:has-text("查看课时")').getAttribute('href');
    assert('BG1-POLL-RESOLVED', '随正常轮询结束加载并拉取 GET /api/documents/{id}',
      loadingGone && detailCalls.includes('doc-bg-1'), `detailCalls=${JSON.stringify(detailCalls)}`);
    assert('BG1-CHAPTER-COURSE', '正确展示自动学科、建议章节和课程/课时推荐链接',
      bg1Text.includes('Elasticity') && bg1Text.includes('Stress concentration')
      && bg1Text.includes('Solid Mechanics') && courseHref === '/courses/course-sm/lessons/lesson-2',
      `${bg1Text} | href=${courseHref}`);

    // 390px overflow check with suggestion card visible
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(150);
    const mobile1 = await page.evaluate(() => ({
      overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
      sw: document.documentElement.scrollWidth,
      iw: window.innerWidth,
    }));
    await page.screenshot({ path: path.join(shotsDir, 'wave4-uc-390-paper-suggestion.png') });
    assert('390-SUGGESTION', '390px 展示章节与课程建议卡片无横向溢出', !mobile1.overflow, JSON.stringify(mobile1));

    await page.setViewportSize({ width: 1280, height: 960 });
    await page.locator('button:has-text("应用建议章节")').click();
    await page.waitForSelector('[role="status"]:has-text("已归到 Elasticity · Stress concentration")');
    assert('BG1-APPLY-CHAPTER', '点击应用建议章节正确 PATCH chapter_id 且保留推荐课程',
      patchCalls.some((c) => c.docId === 'doc-bg-1' && c.body.chapter_id === 'chap-sc' && c.body.subject_id === 'sub-el')
      && (await page.locator('a:has-text("查看课时")').count()) === 1,
      JSON.stringify(patchCalls));

    // ---------- Scenario 2: 后台处理中手动移动学科，结束后不覆盖用户手选 ----------
    scenario = 'bg-manual';
    await page.goto(`${base}/library?theme=paper`);
    await page.waitForSelector('button:has-text("上传资料")');
    await page.locator('input[type="file"]').setInputFiles({
      name: 'manual-win.txt',
      mimeType: 'text/plain',
      buffer: Buffer.from('Unassigned note'),
    });
    await page.waitForSelector('[role="status"]:has-text("后台解析与智能归类中")');
    await page.locator('button[aria-label="「manual-win」操作"]').click();
    await page.locator('button:has-text("移动到学科")').click();
    await page.waitForSelector('select[aria-label="目标学科"]');
    await page.locator('select[aria-label="目标学科"]').selectOption('sub-ch');
    await page.locator('button:has-text("下一步")').click();
    await page.locator('button:has-text("确认移动")').click();
    await page.waitForSelector('[role="status"]:has-text("已归到 Chemistry")');
    // Wait for background polling to finish and verify manual selection stays Chemistry
    await page.waitForFunction(() => !document.body.innerText.includes('后台解析与智能归类中'), { timeout: 10000 });
    await page.waitForTimeout(200);
    const manualBanner = await page.locator('[role="status"]').filter({ hasText: '已归到' }).innerText();
    const modalCount = await page.locator('dialog[open], [role="dialog"]').count();
    assert('MANUAL-WINS', '后台处理期间用户手选学科不被后续轮询/分类结果覆盖',
      manualBanner.includes('Chemistry') && !manualBanner.includes('Elasticity') && modalCount === 0,
      manualBanner);

    // ---------- Scenario 3: 同步导入 — 不确定/冲突、降级无匹配、预选保留 ----------
    scenario = 'text-ambiguous';
    await page.goto(`${base}/library?theme=night`);
    await page.waitForSelector('button[aria-label="资料库的更多操作"]');
    await page.locator('button[aria-label="资料库的更多操作"]').click();
    await page.locator('button:has-text("导入文本")').click();
    await page.locator('label:has-text("标题") input').fill('课堂随记');
    await page.locator('label:has-text("正文") textarea').fill('Chemistry and Elasticity');
    await page.locator('button:has-text("导入资料")').click();
    await page.waitForSelector('dialog[open] h2:has-text("你想分类到哪？")');
    const modalText = await page.locator('dialog[open]').innerText();
    await page.locator('dialog[open] button:has-text("取消")').click();
    await page.waitForSelector('[role="status"]:has-text("内容已保存，分类待确认")');
    const uncertainBanner = await page.locator('[role="status"]').filter({ hasText: '内容已保存，分类待确认' }).innerText();
    assert('SYNC-UNCERTAIN-NOMATCH', '同步导入冲突态展示待确认理由与暂无课程建议',
      modalText.includes('学科线索有冲突') && modalText.includes('暂无匹配的课程或课时')
      && uncertainBanner.includes('学科线索有冲突') && uncertainBanner.includes('暂无匹配的课程或课时'),
      uncertainBanner);

    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(150);
    const mobileNight = await page.evaluate(() => ({
      theme: document.documentElement.dataset.theme,
      overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
    }));
    await page.screenshot({ path: path.join(shotsDir, 'wave4-uc-390-night-uncertain.png') });
    assert('390-NIGHT-UNCERTAIN', 'night 主题 390px 待确认卡片无横向溢出',
      mobileNight.theme === 'night' && !mobileNight.overflow, JSON.stringify(mobileNight));

    // Confirm manually in ClassifyConfirm for ambiguous note
    await page.locator('button:has-text("选择分类")').click();
    await page.waitForSelector('dialog[open] h2:has-text("你想分类到哪？")');
    await page.locator('dialog[open] label:has-text("学科") select').selectOption('sub-el');
    await page.locator('dialog[open] label:has-text("章节") select').selectOption('chap-sc');
    await page.locator('dialog[open] button:has-text("确认")').click();
    await page.waitForSelector('[role="status"]:has-text("已归到 Elasticity · Stress concentration")');
    assert('SYNC-UNCERTAIN-CONFIRM', '待确认资料手动选择学科和章节并保存成功',
      patchCalls.some((c) => c.docId === 'doc-tx-amb' && c.body.subject_id === 'sub-el' && c.body.chapter_id === 'chap-sc'));

    scenario = 'text-degraded';
    await page.setViewportSize({ width: 1280, height: 960 });
    await page.goto(`${base}/library?theme=mist`);
    await page.waitForSelector('button[aria-label="资料库的更多操作"]');
    await page.locator('button[aria-label="资料库的更多操作"]').click();
    await page.locator('button:has-text("导入文本")').click();
    await page.locator('label:has-text("标题") input').fill('课堂摘录');
    await page.locator('label:has-text("正文") textarea').fill('等待整理的课程内容');
    await page.locator('button:has-text("导入资料")').click();
    await page.waitForSelector('dialog[open] button:has-text("取消")');
    await page.locator('dialog[open] button:has-text("取消")').click();
    await page.waitForSelector('[role="status"]:has-text("分类暂不可用，请手动确认")');
    assert('SYNC-DEGRADED', '模型不可用降级态正确展示手动确认提示', true);

    scenario = 'text-pinned';
    await page.goto(`${base}/library?subject=sub-el&chapter=chap-sc&theme=mist`);
    await page.waitForSelector('button[aria-label="资料库的更多操作"]');
    await page.locator('button[aria-label="资料库的更多操作"]').click();
    await page.locator('button:has-text("导入文本")').click();
    await page.locator('label:has-text("标题") input').fill('Chemistry');
    await page.locator('label:has-text("正文") textarea').fill('Chemistry');
    await page.locator('button:has-text("导入资料")').click();
    await page.waitForSelector('[role="status"]:has-text("已归到 Elasticity · Stress concentration")');
    const pinnedText = await page.locator('[role="status"]').filter({ hasText: '已归到 Elasticity' }).innerText();
    assert('SYNC-PINNED-PRESERVED', '用户预选学科章节(auto=false)正常展示且不被覆盖，无课程匹配时提示清晰',
      pinnedText.includes('已归到 Elasticity · Stress concentration') && pinnedText.includes('暂无匹配的课程或课时'),
      pinnedText);

    assert('NO-PAGE-ERRORS', '无未捕获 pageerror', pageErrors.length === 0, JSON.stringify(pageErrors));
    assert('NO-CONSOLE-ERRORS', '无 console.error', consoleErrors.length === 0, JSON.stringify(consoleErrors));
  } finally {
    if (browser) await browser.close().catch(() => {});
    if (server?.httpServer) await new Promise((r) => server.httpServer.close(r));
    fs.writeFileSync(outPath, JSON.stringify({ results }, null, 2));
  }

  const failed = results.filter((r) => !r.passed);
  console.log(`\nSUMMARY: ${results.length - failed.length}/${results.length} passed`);
  process.exit(failed.length ? 1 : 0);
})();
