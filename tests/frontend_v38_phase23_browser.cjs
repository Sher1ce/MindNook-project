'use strict';
// v3.8 Phase 2 & 3 隔离浏览器验收（390px/1024px/1280px、五主题、reduced-motion、LoopCard、覆盖右栏、资料库、讲义、同 iframe 放大与微积分试点）
const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
const { pathToFileURL } = require('node:url');

const repoRoot = path.resolve(__dirname, '..');
const frontend = path.join(repoRoot, 'frontend');
const req = createRequire(path.join(frontend, 'package.json'));
const playwrightPath = process.argv[2] || 'D:/tmp/mindnook-wave4-qa/node_modules/playwright';
const outDir = path.join(repoRoot, 'tests/artifacts/v38-phase23');
const outJson = path.join(outDir, 'phase23-verify.json');

const results = [];
function assert(id, name, pass, detail = '') {
  results.push({ id, name, passed: Boolean(pass), detail: String(detail).slice(0, 300) });
  console.log(`${pass ? 'PASS' : 'FAIL'} [${id}] ${name}${detail ? ` | ${detail}` : ''}`);
}

const QUICK_ITEMS = [
  {
    id: 'srs:r-1',
    title: '求极限 $\\lim_{x \\to 0} \\frac{\\sin x}{x}$',
    reason: '间隔复习已到期',
    available: true,
    knowledge_point_id: 'kp-1',
    knowledge_point_name: '重要极限',
    independent_count: 1,
  },
  { id: 'memory:m-1', title: '拉格朗日中值定理条件', reason: '记忆库薄弱知识点', available: true },
];

const QUICK_QUESTION = {
  review_id: 'rev-201',
  review_token: 'tok-review-v38',
  stem: '计算极限：$\\lim_{x \\to 0} \\frac{\\sin(2x)}{x} = ?$',
  options: [
    { key: 'A', text: '1' },
    { key: 'B', text: '2' },
    { key: 'C', text: '0' },
  ],
  knowledge_point_id: 'kp-1',
  knowledge_point_name: '重要极限',
  independent_count: 1,
};

const COURSE = {
  id: 'c-calc',
  subject_id: 's-math',
  subject_name: '高等数学',
  title: '微积分核心概念',
  stable_version: 2,
  total_lessons: 2,
  completed_lessons: 0,
  status: 'active',
  source_document_ids: ['doc-1'],
  lessons: [
    {
      id: 'l-1',
      course_id: 'c-calc',
      order_index: 1,
      title: '导数与切线斜率',
      objectives: ['理解切线斜率与导数符号的关系'],
      content_md: '## 切线斜率\n\n当函数在区间单调递增时，切线向右上倾斜，导数 $f\'(x)>0$。\n\n' + '讲解段落用于测试阅读进度条与吸底栏布局。\n\n'.repeat(16),
      status: 'in_progress',
      quiz_id: null,
      estimated_minutes: 15,
      grounding_mode: 'grounded',
    },
    {
      id: 'l-2',
      course_id: 'c-calc',
      order_index: 2,
      title: '定积分与黎曼和',
      objectives: ['理解区间分割近似'],
      content_md: '## 黎曼和\n\n用矩形面积逼近曲边梯形面积。',
      status: 'not_started',
      quiz_id: null,
      estimated_minutes: 20,
      grounding_mode: 'grounded',
    },
  ],
};

const LEGACY_HTML = `<!-- title: 旧产物兼容画板 -->
<section class="card">
  <div class="controls">
    <input class="slider" type="range" min="1" max="10" value="3" aria-label="旧滑块">
    <span class="badge" data-val>v=3</span>
  </div>
  <div class="stage"><svg viewBox="0 0 120 40" width="120" height="40"><circle cx="20" cy="20" r="8" fill="var(--accent)"/></svg></div>
</section>
<script>
const s=document.querySelector('input');const b=document.querySelector('[data-val]');
s.oninput=()=>{b.textContent='v='+s.value;};
</script>`;

(async () => {
  fs.mkdirSync(outDir, { recursive: true });
  let server = null;
  let browser = null;
  const pageErrors = [];
  const attemptBodies = [];
  const transferAttempts = [];
  let submitMode = 'fail'; // 'fail' | 'wrong' | 'conflict' | 'ok'

  try {
    const { preview } = await import(pathToFileURL(req.resolve('vite')).href);
    server = await preview({ root: frontend, configFile: false, preview: { host: '127.0.0.1', port: 0, strictPort: true } });
    const base = `http://127.0.0.1:${server.httpServer.address().port}`;
    assert('ENV-PORT', '隔离预览端口不与 8000 冲突', server.httpServer.address().port !== 8000, base);

    const { chromium } = require(playwrightPath);
    try {
      browser = await chromium.launch({ headless: true, ...(process.platform === 'win32' ? { channel: 'msedge' } : {}) });
    } catch {
      browser = await chromium.launch({ headless: true });
    }

    const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, serviceWorkers: 'block' });
    await context.addInitScript(() => {
      try {
        localStorage.setItem('onboarding_done', 'true');
        localStorage.setItem('ai-learner.sidebar-collapsed.v1', '0');
      } catch {}
    });
    const page = await context.newPage();
    page.setDefaultTimeout(15000);
    page.on('pageerror', (e) => pageErrors.push(e.message));

    const attachRoutes = async (targetCtx) => {
      await targetCtx.route('**/*', async (route) => {
        const url = new URL(route.request().url());
        if (url.origin !== base) return route.abort();
        if (!url.pathname.startsWith('/api/')) return route.continue();
        const p = url.pathname;
        const reply = (payload, status = 200) => route.fulfill({ status, json: payload });
        if (p === '/api/auth/status') return reply({ auth_enabled: false, authenticated: false, user: null, quota: null });
        if (p === '/api/health') return reply({ status: 'ok', version: '3.8', llm_mode: 'fake' });
        if (p === '/api/system/trial-status') return reply({ active: false });
        if (p === '/api/today/quick-review') return reply(QUICK_ITEMS);
        if (p === '/api/today/quick-review/start') return reply(QUICK_QUESTION);
        if (p === '/api/review/items/rev-201/attempt') {
          attemptBodies.push(route.request().postDataJSON());
          if (submitMode === 'fail') return reply({ detail: 'mock fail' }, 500);
          if (submitMode === 'conflict') return reply({ detail: { code: 'IDEMPOTENCY_CONFLICT', message: '同一义务已有提交' } }, 409);
          return reply({
            correct: submitMode === 'ok',
            next_due_at: '2026-12-12T00:00:00Z',
            interval_days: 2,
            ease: 2.5,
            status: 'learning',
            independent_count: submitMode === 'ok' ? 2 : 1,
            evidence_recorded: submitMode === 'ok',
            error_cause: submitMode === 'wrong' ? 'calculation' : null,
            source_document_id: 'doc-1',
            source_locator: '第 12 页',
            attempt_ref: { kind: 'review_history', id: 'rh-1', question_key: 'q-1' },
          });
        }
        if (p === '/api/chat/sessions') {
          const s = { id: 'sess-1', title: '微积分答疑', document_ids: [], created_at: '2026-12-10T00:00:00Z', updated_at: '2026-12-10T00:00:00Z' };
          return reply(route.request().method() === 'POST' ? s : [s]);
        }
        if (p === '/api/chat/sessions/sess-1/messages') return reply([]);
        if (p === '/api/quotes/preferences') return reply({ quote_enabled: true, quote_categories: 'all' });
        if (p === '/api/quotes/today') return reply({ date: '2026-12-10', favorite: false, quote: { id: 'q1', text: '知之者不如好之者', author: '孔子', source: '论语', category: 'inspiration' } });
        if (p === '/api/subjects') return reply([{ id: 's-math', name: '高等数学', document_count: 1, created_at: '2026-12-01T00:00:00Z' }]);
        if (p === '/api/documents') return reply([{ id: 'doc-1', title: '高数上册讲义', subject_id: 's-math', source_type: 'pdf', status: 'ready', chunk_count: 12, char_count: 5000, tags: ['微积分'], created_at: '2026-12-01T00:00:00Z' }]);
        if (p === '/api/categories/tree') return reply({ items: [{ id: 'cat-1', name: '理学', parent_id: null, children: [] }] });
        if (p === '/api/courses') return reply([COURSE]);
        if (p === '/api/courses/c-calc') return reply(COURSE);
        if (p === '/api/courses/c-calc/slope-transfer/start') {
          const body = route.request().postDataJSON();
          const kind = body.kind === 'slope_value' ? 'slope_value' : 'slope_sign';
          return reply({
            transfer_token: `tr-${kind}-1`,
            kind,
            prediction: {
              stem: kind === 'slope_sign' ? '预测 x₀ < 0 时 f(x)=x² 的切线斜率符号' : '预测 x₀ = 1.5 时 f(x)=x² 的切线斜率数值',
              options: kind === 'slope_sign'
                ? [{ key: 'A', text: '正斜率' }, { key: 'B', text: '负斜率' }]
                : [{ key: 'A', text: '1.5' }, { key: 'B', text: '3.0' }],
            },
            board: { id: 'calculus_tangent', function: 'square', initial_x: 1, min_x: -2, max_x: 2, step: 0.05 },
            question: {
              stem: kind === 'slope_sign' ? '换条件：若 g(x)=-x²，在 x₀=-1 处切线斜率符号是？' : '换条件：若 f(x)=x²，在 x₀=-1.5 处切线斜率是？',
              options: kind === 'slope_sign'
                ? [{ key: 'A', text: '正斜率' }, { key: 'B', text: '负斜率' }]
                : [{ key: 'A', text: '-3.0' }, { key: 'B', text: '3.0' }],
            },
            evidence_eligible: kind === 'slope_sign',
          });
        }
        if (p === '/api/courses/c-calc/slope-transfer/attempt') {
          const body = route.request().postDataJSON();
          transferAttempts.push(body);
          return reply({
            correct: true,
            evidence_recorded: body.transfer_token === 'tr-slope_sign-1' && !body.self_reported_guess,
            source_document_id: 'doc-1',
            source_locator: '第 18 页',
            feedback: '符号与条件对应准确。',
          });
        }
        if (p === '/api/workspace/files') return reply({ files: ['交互演示/旧画板.html'] });
        if (p.startsWith('/api/workspace/file')) return reply({ path: '交互演示/旧画板.html', content: '```interactive-html\n' + LEGACY_HTML + '\n```' });
        if (p === '/api/stats') return reply({ documents: 1, chunks: 12, knowledge_points: 2, subjects: 1, review_due: 1, quizzes: 0, cards: 0 });
        if (p === '/api/wordbook/stats') return reply({ total: 5, due_today: 0, new_today: 0, mastered: 2 });
        if (p === '/api/ai/assistant/settings') return reply({ ai_proactive_hints: false });
        if (p === '/api/ai/assistant/hints') return reply({ hints: [] });
        if (p.endsWith('/checkin/summary')) return reply({ current_streak: 2, total_active_days: 2, today_checked_in: true, calendar: [] });
        return reply([]);
      });
    };
    await attachRoutes(context);

    // 1. 首页 LoopCard 三态 + 键盘 radiogroup + guess 标记 + 错因 + 重试幂等 + 409
    await page.goto(`${base}/?theme=paper`);
    await page.getByText('优先复习').waitFor();
    await page.getByRole('button', { name: '1 分钟快测' }).first().click();
    const radioA = page.getByRole('radio', { name: /A\. 1/ });
    await radioA.focus();
    await page.keyboard.press('ArrowDown');
    const radioB = page.getByRole('radio', { name: /B\. 2/ });
    assert('P2-RADIOGROUP-KB', 'ArrowDown 切换 radiogroup 选中与焦点', (await radioB.getAttribute('aria-checked')) === 'true');
    await page.getByLabel('我有点靠猜的').check();

    await page.getByRole('button', { name: '提交快测' }).click();
    await page.waitForSelector('[role="alert"]');
    submitMode = 'wrong';
    await page.getByRole('button', { name: '重试提交' }).click();
    await page.getByText('还需巩固').waitFor();
    const feedbackText = await page.locator('[role="status"]').filter({ hasText: '还需巩固' }).innerText();
    assert('P2-LOOP-FEEDBACK', '重试复用 idempotency_key/token/guess 并展示错因倾向与原文链接',
      attemptBodies.length === 2
      && attemptBodies[0].idempotency_key === attemptBodies[1].idempotency_key
      && attemptBodies[1].review_token === 'tok-review-v38'
      && attemptBodies[1].self_reported_guess === true
      && feedbackText.includes('计算细节')
      && feedbackText.includes('第 12 页'));

    // 2. <1280px 覆盖式右栏不强折左栏
    await page.setViewportSize({ width: 1024, height: 768 });
    await page.waitForTimeout(120);
    const leftWidthBefore = await page.locator('aside[aria-label="应用侧栏"]').evaluate((el) => el.getBoundingClientRect().width);
    await page.getByRole('button', { name: '展开右侧学习栏' }).click();
    await page.getByRole('dialog', { name: '今日学习概览' }).waitFor();
    const leftWidthAfter = await page.locator('aside[aria-label="应用侧栏"]').evaluate((el) => el.getBoundingClientRect().width);
    assert('P2-OVERLAY-RIGHT', '<1280px 覆盖式右栏展开时不折叠左侧栏', leftWidthBefore >= 200 && Math.abs(leftWidthAfter - leftWidthBefore) < 2, `before=${leftWidthBefore}, after=${leftWidthAfter}`);
    await page.getByRole('button', { name: '关闭右侧学习栏' }).click();

    // 3. 390px 手机端 LoopCard 专注底部抽屉
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`${base}/?theme=night`);
    await page.getByRole('button', { name: '1 分钟快测' }).first().click();
    const drawer = page.getByRole('dialog', { name: '今日 3 分钟复习' });
    await drawer.waitFor();
    await page.waitForTimeout(340);
    const mobileOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    assert('P2-390-DRAWER', '390px 开启专注底部抽屉且无横向溢出', (await drawer.isVisible()) && !mobileOverflow);
    await page.screenshot({ path: path.join(outDir, 'p2-390-loop-drawer-night.png') });
    await page.getByRole('button', { name: '收起作答抽屉' }).click();

    // 4. 资料库单行收拢工具栏（1280 & 390 + mist）
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`${base}/library?theme=mist`);
    await page.getByRole('toolbar', { name: '资料库工具栏' }).waitFor();
    const libOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    const aiToggleInToolbar = await page.locator('[role="toolbar"][aria-label="资料库工具栏"] input[aria-label="使用 AI 加强"]').count();
    assert('P2-LIBRARY-TOOLBAR', '资料库工具栏收拢 AI 加强且 390px 无溢出', aiToggleInToolbar === 1 && !libOverflow);

    // 5. 讲义工具下移 + 吸底操作 + 阅读进度 + 试点三步闭环 + 同 iframe 原地放大
    await page.setViewportSize({ width: 1280, height: 900 });
    await page.goto(`${base}/courses/c-calc?theme=paper`);
    await page.getByRole('link', { name: /导数与切线斜率/ }).click();
    await page.waitForSelector('article[aria-label="课时内容"]');

    const lessonLayout = await page.evaluate(() => {
      const article = document.querySelector('article[aria-label="课时内容"]');
      const tools = document.querySelector('[role="group"][aria-label="讲义编辑"]');
      const sticky = document.querySelector('.lesson-sticky-actions');
      const progress = document.querySelector('.lesson-read-progress');
      return {
        toolsBelowLecture: Boolean(article && tools && tools.getBoundingClientRect().top > article.getBoundingClientRect().top),
        stickyPosition: sticky ? getComputedStyle(sticky).position : '',
        hasProgress: Boolean(progress && article?.contains(progress)),
      };
    });
    assert('P2-LESSON-LAYOUT', '讲义工具位于正文下方、操作条吸底、保留阅读进度条',
      lessonLayout.toolsBelowLecture && lessonLayout.stickyPosition === 'sticky' && lessonLayout.hasProgress,
      JSON.stringify(lessonLayout));

    // Phase 3: 微积分两类试点（斜率符号 + 斜率数值）
    await page.getByRole('button', { name: '切线斜率符号' }).click();
    await page.getByRole('radio', { name: /B\. 负斜率/ }).click();
    await page.getByRole('button', { name: /锁定预测/ }).click();
    await page.waitForSelector('iframe[title*="切线斜率探索"]');
    const frameLocator = page.frameLocator('iframe[title*="切线斜率探索"]');
    await frameLocator.locator('button[data-x="-1.2"]').click();
    await page.waitForTimeout(100);

    // 伪造跨源消息，验证绝不被当作交互或证据
    await page.evaluate(() => {
      window.postMessage({ type: 'mindnook:canvas-outcome', id: 'forged', summary: 'FORGED_MSG' }, '*');
    });
    await page.waitForTimeout(80);
    const hasForged = await page.getByText('FORGED_MSG').count();
    assert('P3-MSG-SOURCE-GUARD', '拒绝伪造消息源且操纵阶段未触发服务端提交', hasForged === 0 && transferAttempts.length === 0);

    // 同 iframe 原地放大保留状态
    const frameCountBefore = await page.locator('iframe[title*="切线斜率探索"]').count();
    await page.getByRole('button', { name: '放大查看' }).click();
    await page.waitForTimeout(120);
    const zoomedNote = await frameLocator.locator('[data-note]').innerText();
    const frameCountZoomed = await page.locator('iframe[title*="切线斜率探索"]').count();
    await page.getByRole('button', { name: '退出放大' }).click();
    const noteAfterExit = await frameLocator.locator('[data-note]').innerText();
    assert('P3-SAME-IFRAME-ZOOM', '同 iframe 原地放大与退出后保留 x₀=-1.20 状态',
      frameCountBefore === 1 && frameCountZoomed === 1 && zoomedNote.includes('-1.20') && noteAfterExit.includes('-1.20'),
      zoomedNote);

    await page.getByRole('button', { name: /进入换条件独立验算/ }).click();
    await page.getByRole('radio', { name: /A\. 正斜率/ }).click();
    await page.getByRole('button', { name: '提交独立验算' }).click();
    await page.getByText('验算通过').waitFor();
    assert('P3-SLOPE-SIGN-SUBMIT', '斜率符号换条件独立验算提交服务端并写入证据',
      transferAttempts.length === 1 && transferAttempts[0].transfer_token === 'tr-slope_sign-1' && transferAttempts[0].answer === 'A');

    // 第二类试点：斜率数值 + 390px
    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByRole('button', { name: '切线斜率数值' }).click();
    await page.getByRole('radio', { name: /B\. 3\.0/ }).click();
    await page.getByRole('button', { name: /锁定预测/ }).click();
    await page.getByRole('button', { name: /进入换条件独立验算/ }).click();
    await page.getByRole('radio', { name: /A\. -3\.0/ }).click();
    await page.getByRole('button', { name: '提交独立验算' }).click();
    await page.getByText('验算通过').waitFor();
    const lesson390Check = await page.evaluate(() => {
      const sticky = document.querySelector('.lesson-sticky-actions')?.getBoundingClientRect();
      const fab = document.querySelector('button[aria-controls="quick-ask-panel"]')?.getBoundingClientRect();
      const fabOverlapsSticky = Boolean(sticky && fab && fab.bottom > sticky.top + 2);
      return {
        overflow: document.documentElement.scrollWidth > window.innerWidth,
        fabOverlapsSticky,
      };
    });
    assert('P3-SLOPE-VALUE-390', '斜率数值试点在 390px 完整走通、无横向溢出且悬浮按钮不遮挡吸底栏',
      transferAttempts.length === 2 && !lesson390Check.overflow && !lesson390Check.fabOverlapsSticky,
      JSON.stringify(lesson390Check));
    await page.screenshot({ path: path.join(outDir, 'p3-390-lesson-pilot.png') });

    // 6. 旧产物兼容 + 严格 CSP 校验
    await page.setViewportSize({ width: 1280, height: 900 });
    await page.goto(`${base}/notes/archive?tab=workspace`);
    await page.waitForSelector('iframe[title="旧产物兼容画板"]');
    const legacyInfo = await page.locator('iframe[title="旧产物兼容画板"]').evaluate((el) => ({
      sandbox: el.getAttribute('sandbox'),
      srcdoc: el.getAttribute('srcdoc') || '',
    }));
    const legacyFrame = page.frameLocator('iframe[title="旧产物兼容画板"]');
    await legacyFrame.locator('input.slider').fill('8');
    await legacyFrame.locator('input.slider').dispatchEvent('input');
    await page.getByRole('button', { name: '放大查看' }).click();
    const legacyZoomText = await legacyFrame.locator('[data-val]').innerText();
    assert('P3-LEGACY-CSP-ZOOM', '旧产物兼容渲染、保持严格 CSP 且放大保留滑块状态',
      legacyInfo.sandbox === 'allow-scripts'
      && legacyInfo.srcdoc.includes("default-src 'none'; script-src 'unsafe-inline'")
      && legacyZoomText === 'v=8',
      legacyZoomText);
    await page.getByRole('button', { name: '退出放大' }).click();

    // 7. reduced-motion 偏好检查
    const reducedCtx = await browser.newContext({ viewport: { width: 390, height: 844 }, reducedMotion: 'reduce', serviceWorkers: 'block' });
    await reducedCtx.addInitScript(() => { try { localStorage.setItem('onboarding_done', 'true'); } catch {} });
    await attachRoutes(reducedCtx);
    const reducedPage = await reducedCtx.newPage();
    reducedPage.setDefaultTimeout(15000);
    await reducedPage.goto(`${base}/?theme=cartoon`);
    await reducedPage.getByText('优先复习').waitFor();
    const reducedOverflow = await reducedPage.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    assert('A11Y-REDUCED-MOTION', 'prefers-reduced-motion 与 cartoon 主题正常渲染无溢出', !reducedOverflow);
    await reducedCtx.close();

    assert('NO-PAGE-ERRORS', '全程无未捕获 pageerror', pageErrors.length === 0, JSON.stringify(pageErrors));
  } finally {
    if (browser) await browser.close().catch(() => {});
    if (server?.httpServer) await new Promise((r) => server.httpServer.close(r));
    fs.writeFileSync(outJson, JSON.stringify({ results }, null, 2));
  }

  const failed = results.filter((r) => !r.passed);
  console.log(`\nSUMMARY: ${results.length - failed.length}/${results.length} passed`);
  process.exit(failed.length ? 1 : 0);
})();
