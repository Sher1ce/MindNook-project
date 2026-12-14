'use strict';
// Wave4 Step1 首页 QuickReviewCard (LoopCard + LoopFocusDrawer) 浏览器验收（390px、paper/night 双公开主题、开测/提交/失败重试）
const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
const { pathToFileURL } = require('node:url');

const repoRoot = path.resolve(__dirname, '..');
const frontend = path.join(repoRoot, 'frontend');
const req = createRequire(path.join(frontend, 'package.json'));
const args = process.argv.slice(2);
const playwrightPath = args[0] || 'D:/tmp/mindnook-wave4-qa/node_modules/playwright';
const shotsDir = path.join(repoRoot, 'tests/artifacts/wave4-quick-review');
const outPath = path.join(shotsDir, 'quick-review-verify.json');

const results = [];
function assert(id, name, pass, detail = '') {
  results.push({ id, name, passed: Boolean(pass), detail: String(detail) });
  console.log(`${pass ? 'PASS' : 'FAIL'} [${id}] ${name}${detail ? ` | ${detail}` : ''}`);
}

const QUICK_ITEMS = [
  { id: 'srs:r-1', title: '求函数极限 $\\lim_{x \\to 0} \\frac{\\sin x}{x}$ 的值（含较长题干用于验证 390px 截断与换行表现）', reason: '间隔复习已到期', available: true },
  { id: 'memory:m-1', title: '拉格朗日中值定理应用条件', reason: '记忆库薄弱知识点', available: true },
  { id: 'memory:m-2', title: '泰勒展开余项估计（暂无题）', reason: '记忆库薄弱知识点', available: false },
];

const QUESTION = {
  review_id: 'rev-101',
  stem: '计算极限：$\\lim_{x \\to 0} \\frac{\\sin(2x)}{x} = ?$ 请从下方选项中选择答案。',
  options: [
    { key: 'A', text: '1' },
    { key: 'B', text: '2' },
    { key: 'C', text: '0' },
    { key: 'D', text: '不存在' },
  ],
};

(async () => {
  fs.mkdirSync(shotsDir, { recursive: true });
  let server = null;
  let browser = null;
  const pageErrors = [];
  const consoleErrors = [];
  const attemptRequests = [];

  const mock = {
    listMode: 'items', // 'items' | 'empty' | 'fail'
    startMode: 'ok',   // 'ok' | 'fail'
    submitMode: 'ok',  // 'ok' | 'fail' | 'wrong'
  };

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

    const context = await browser.newContext({ viewport: { width: 390, height: 844 }, serviceWorkers: 'block' });
    await context.addInitScript(() => {
      try { localStorage.setItem('onboarding_done', 'true'); } catch {}
    });
    const page = await context.newPage();
    page.setDefaultTimeout(15000);
    page.on('pageerror', (e) => pageErrors.push(e.message));
    page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()); });

    await context.route('**/*', async (route) => {
      const url = new URL(route.request().url());
      if (url.origin !== base) return route.abort();
      if (!url.pathname.startsWith('/api/')) return route.continue();
      const p = url.pathname;
      const reply = (payload, status = 200) => route.fulfill({
        status,
        contentType: 'application/json',
        body: JSON.stringify(payload),
      });
      if (p === '/api/auth/status') return reply({ auth_enabled: false, authenticated: false, user: null, quota: null });
      if (p === '/api/health') return reply({ status: 'ok', version: '4.1', llm_mode: 'fake' });
      if (p === '/api/system/trial-status') return reply({ active: false });
      if (p === '/api/today/quick-review') {
        if (mock.listMode === 'fail') return reply({ detail: 'mock list fail' }, 500);
        if (mock.listMode === 'empty') return reply([]);
        return reply(QUICK_ITEMS);
      }
      if (p === '/api/today/quick-review/start') {
        if (mock.startMode === 'fail') return reply({ detail: '该复习项已更新或正在考试中' }, 404);
        return reply(QUESTION);
      }
      if (p === '/api/review/items/rev-101/attempt') {
        const body = route.request().postDataJSON();
        attemptRequests.push(body);
        if (mock.submitMode === 'fail') return reply({ detail: 'mock submit fail' }, 500);
        const ok = mock.submitMode !== 'wrong';
        return reply({
          id: 'att-1', review_id: 'rev-101', correct: ok,
          quality: ok ? 5 : 1, interval_days: ok ? 3 : 1, status: ok ? 'learning' : 'relearning',
        });
      }
      if (p === '/api/chat/sessions') {
        const s = { id: 'sess-1', title: '新对话', document_ids: [], created_at: '2026-12-09T00:00:00Z', updated_at: '2026-12-09T00:00:00Z' };
        return reply(route.request().method() === 'POST' ? s : [s]);
      }
      if (p === '/api/chat/sessions/sess-1/messages') return reply([]);
      if (p === '/api/wisdom/diagnoses/active') return reply(null);
      if (p === '/api/quotes/preferences') return reply({ quote_enabled: true, quote_categories: 'all' });
      if (p === '/api/quotes/today') return reply({ date: '2026-12-09', favorite: false, quote: { id: 'q-1', text: '温故而知新', author: '孔子', source: '论语', category: 'inspiration' } });
      if (p === '/api/chat/usage' || p === '/api/research/web-usage') return reply({ usage_today: 0, usage_limit: null });
      if (p === '/api/chat/active-runs') return reply([]);
      if (p === '/api/wisdom/list' || p === '/api/wisdom') return reply([]);
      if (p === '/api/stats') return reply({ documents: 2, chunks: 10, knowledge_points: 3, subjects: 1, review_due: 2, quizzes: 0, cards: 0 });
      if (p === '/api/wordbook/stats') return reply({ total: 10, due_today: 1, new_today: 0, mastered: 2, cet4_total: 0, cet6_total: 0 });
      if (p === '/api/ai/assistant/settings') return reply({ ai_proactive_hints: false });
      if (p === '/api/ai/assistant/hints') return reply({ hints: [] });
      if (p.endsWith('/checkin/summary')) return reply({ current_streak: 1, total_active_days: 1, today_checked_in: false, calendar: [] });
      return reply([]);
    });

    const reviewSection = page.locator('section[aria-label="今日复习"]');
    const drawer = page.locator('section[role="dialog"][aria-label="今日 3 分钟复习"]');

    // 1. 390px + 双公开主题验收（先点复习入口展开列表态）
    const themeSnapshots = {};
    for (const theme of ['paper', 'night']) {
      await page.setViewportSize({ width: 390, height: 844 });
      await page.goto(`${base}/?theme=${theme}`);
      await reviewSection.waitFor();
      const entryBtn = reviewSection.locator('button:has-text("今日复习 ·")');
      await entryBtn.waitFor();
      await reviewSection.locator('button[aria-label="1 分钟快测"]').waitFor();
      await entryBtn.click();
      await reviewSection.locator('text=每题约 1 分钟').waitFor();
      await page.waitForTimeout(200);

      const listLayout = await page.evaluate(() => {
        const card = document.querySelector('section[aria-label="今日复习"] div[id]:not([hidden]) > div');
        const composer = document.querySelector('textarea[placeholder*="问"], textarea[aria-label*="输入"], form textarea');
        const cs = card ? getComputedStyle(card) : null;
        const bodyCs = getComputedStyle(document.body);
        const cardRect = card?.getBoundingClientRect();
        const compRect = composer?.getBoundingClientRect();
        return {
          theme: document.documentElement.dataset.theme,
          overflowX: document.documentElement.scrollWidth > window.innerWidth,
          scrollWidth: document.documentElement.scrollWidth,
          innerWidth: window.innerWidth,
          cardBg: cs?.backgroundColor,
          cardBorder: cs?.borderColor,
          bodyBg: bodyCs.backgroundColor,
          textColor: cs?.color,
          cardHeight: cardRect ? Math.round(cardRect.height) : 0,
          cardClipped: card ? card.scrollWidth > card.clientWidth + 1 : false,
          composerVisible: compRect ? (compRect.height > 0 && compRect.bottom <= window.innerHeight + 2) : false,
        };
      });
      themeSnapshots[theme] = listLayout;
      await page.screenshot({ path: path.join(shotsDir, `qr-390-${theme}-list.png`) });
      assert(`390-${theme}-THEME`, `${theme} 主题 390px 展开列表无横向溢出且主题生效`,
        listLayout.theme === theme && !listLayout.overflowX && !listLayout.cardClipped && listLayout.composerVisible,
        JSON.stringify(listLayout));
    }

    const distinctBgs = new Set(Object.values(themeSnapshots).map((s) => s.cardBg));
    assert('2-THEMES-DISTINCT', 'paper / night 双主题背景色互不相同', distinctBgs.size === 2,
      Object.entries(themeSnapshots).map(([k, v]) => `${k}=${v.cardBg}`).join(', '));

    // 2. 390px 点击入口开测 -> 进入底部抽屉 -> 点选选项 -> 提交失败 -> 重试提交（验证幂等键不变）-> 成功
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`${base}/?theme=paper`);
    await reviewSection.locator('button[aria-label="1 分钟快测"]').click();
    await drawer.locator('h2:has-text("今日 3 分钟复习")').waitFor();
    await drawer.locator('button:has-text("提交快测")').waitFor();
    await page.waitForTimeout(300);
    await page.screenshot({ path: path.join(shotsDir, 'qr-390-paper-question.png') });

    const qLayout390 = await page.evaluate(() => {
      const card = document.querySelector('section[role="dialog"][aria-label="今日 3 分钟复习"]');
      const submitBtn = card ? [...card.querySelectorAll('button')].find((b) => b.innerText.includes('提交快测')) : null;
      const cardRect = card?.getBoundingClientRect();
      const submitRect = submitBtn?.getBoundingClientRect();
      return {
        overflowX: document.documentElement.scrollWidth > window.innerWidth,
        cardHeight: cardRect ? Math.round(cardRect.height) : 0,
        submitVisibleInCard: Boolean(cardRect && submitRect && submitRect.bottom <= cardRect.bottom + 2),
        submitDisabledInitially: submitBtn?.disabled ?? false,
      };
    });
    assert('390-QUESTION-LAYOUT', '390px 开测抽屉无横向溢出、初始空答案禁用提交、提交按钮抽屉内可见',
      !qLayout390.overflowX && qLayout390.submitDisabledInitially && qLayout390.submitVisibleInCard,
      JSON.stringify(qLayout390));

    // 2b. 点选选项 B（radio 选中并启用提交），模拟提交失败，检查告警与重试按钮可见
    const optionB = drawer.locator('button[role="radio"]:has-text("B. 2")');
    await optionB.click();
    const submitBtn = drawer.locator('button:has-text("提交快测")');
    assert('OPTION-CLICK-SYNC', '点选选项后 radio 选中且启用提交按钮',
      (await optionB.getAttribute('aria-checked')) === 'true' && !(await submitBtn.isDisabled()));

    mock.submitMode = 'fail';
    await submitBtn.click();
    await drawer.locator('[role="alert"]').waitFor();
    const failCheck = await page.evaluate(() => {
      const card = document.querySelector('section[role="dialog"][aria-label="今日 3 分钟复习"]');
      const alert = card?.querySelector('[role="alert"]');
      const cardRect = card?.getBoundingClientRect();
      const alertRect = alert?.getBoundingClientRect();
      return {
        text: alert?.innerText ?? '',
        alertVisibleInCard: Boolean(cardRect && alertRect && alertRect.bottom <= cardRect.bottom + 2),
      };
    });
    await page.screenshot({ path: path.join(shotsDir, 'qr-390-submit-fail.png') });
    assert('SUBMIT-FAIL-ALERT', '提交失败在抽屉可视区内展示告警与「重试提交」且保留选项',
      failCheck.text.includes('提交失败') && failCheck.text.includes('重试提交') && failCheck.alertVisibleInCard
      && (await optionB.getAttribute('aria-checked')) === 'true',
      JSON.stringify(failCheck));

    mock.submitMode = 'ok';
    await drawer.locator('[role="alert"] button:has-text("重试提交")').click();
    await drawer.locator('[role="status"]:has-text("回答正确")').waitFor();
    await page.screenshot({ path: path.join(shotsDir, 'qr-390-submit-ok.png') });
    const sameIdemKey = attemptRequests.length === 2
      && Boolean(attemptRequests[0].idempotency_key)
      && attemptRequests[0].idempotency_key === attemptRequests[1].idempotency_key;
    assert('SUBMIT-RETRY-IDEM', '点击「重试提交」成功且复用同一 idempotency_key', sameIdemKey,
      JSON.stringify(attemptRequests));

    // 2c. 返回复习列表 -> 展开列表与其他项 -> 开测第二题答错 -> 显示「还需巩固」
    await drawer.locator('button:has-text("返回复习列表")').click();
    await drawer.waitFor({ state: 'hidden' });
    await reviewSection.locator('button:has-text("今日复习 ·")').click();
    await reviewSection.locator('button:has-text("另外 2 项待复习")').click();
    mock.submitMode = 'wrong';
    await reviewSection.locator('li button:has-text("1 分钟快测")').first().click();
    await drawer.locator('button:has-text("提交快测")').waitFor();
    await drawer.locator('button[role="radio"]:has-text("A. 1")').click();
    await drawer.locator('button:has-text("提交快测")').click();
    await drawer.locator('[role="status"]:has-text("还需巩固")').waitFor();
    assert('SUBMIT-WRONG-FEEDBACK', '答错时展示「还需巩固」反馈并记录作答', true);

    // 3. 开测失败 -> 刷新列表恢复
    await drawer.locator('button:has-text("返回复习列表")').click();
    await drawer.waitFor({ state: 'hidden' });
    mock.startMode = 'fail';
    await reviewSection.locator('button:has-text("1 分钟快测")').first().click();
    await reviewSection.locator('[role="alert"]').waitFor();
    const startFailText = await reviewSection.locator('[role="alert"]').innerText();
    assert('START-FAIL-ALERT', '开测失败展示错误提示与刷新列表入口',
      startFailText.includes('暂时无法开测') && startFailText.includes('刷新列表'), startFailText);

    mock.startMode = 'ok';
    await reviewSection.locator('[role="alert"] button:has-text("刷新列表")').click();
    await page.waitForTimeout(200);
    assert('START-FAIL-RECOVER', '点击刷新列表后恢复列表且清除告警', (await reviewSection.locator('[role="alert"]').count()) === 0);

    // 4. 列表加载失败 -> 刷新列表恢复；空列表提示
    mock.listMode = 'fail';
    await page.goto(`${base}/?theme=paper`);
    await reviewSection.locator('[role="alert"]').waitFor();
    const listFailText = await reviewSection.locator('[role="alert"]').innerText();
    mock.listMode = 'empty';
    await reviewSection.locator('[role="alert"] button:has-text("刷新列表")').click();
    await reviewSection.locator('button:has-text("今日复习 · 暂无到期")').waitFor();
    await reviewSection.locator('button:has-text("今日复习 · 暂无到期")').click();
    await reviewSection.locator('text=今天暂无到期题目或薄弱知识点').waitFor();
    assert('LIST-FAIL-AND-EMPTY', '列表加载失败可刷新恢复，空列表展开提示正确',
      listFailText.includes('复习列表加载失败'), listFailText);

    // 5. 1280px desktop night & paper check with question open
    mock.listMode = 'items';
    for (const theme of ['night', 'paper']) {
      await page.setViewportSize({ width: 1280, height: 900 });
      await page.goto(`${base}/?theme=${theme}`);
      await reviewSection.locator('button[aria-label="1 分钟快测"]').click();
      await reviewSection.locator('h2:has-text("今日 3 分钟复习")').waitFor();
      await reviewSection.locator('button:has-text("提交快测")').waitFor();
      await page.screenshot({ path: path.join(shotsDir, `qr-1280-${theme}-question.png`) });
      const desktopOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
      assert(`1280-${theme.toUpperCase()}`, `1280px ${theme} 主题题面态无横向溢出`, !desktopOverflow);
    }

    assert('NO-PAGE-ERRORS', '无未捕获 pageerror', pageErrors.length === 0, JSON.stringify(pageErrors));
    const unexpectedConsoleErrors = consoleErrors.filter((t) => !t.includes('status of 500') && !t.includes('status of 404'));
    assert('NO-CONSOLE-ERRORS', '除预期 mock 404/500 外无 console.error', unexpectedConsoleErrors.length === 0, JSON.stringify(unexpectedConsoleErrors));
  } finally {
    if (browser) await browser.close().catch(() => {});
    if (server?.httpServer) await new Promise((r) => server.httpServer.close(r));
    fs.writeFileSync(outPath, JSON.stringify({ results }, null, 2));
  }

  const failed = results.filter((r) => !r.passed);
  console.log(`\nSUMMARY: ${results.length - failed.length}/${results.length} passed`);
  process.exit(failed.length ? 1 : 0);
})();
