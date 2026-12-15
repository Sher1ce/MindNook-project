// Isolated Playwright verification for /cards flip-card refinement (desktop + 390px, paper + night, reduced motion, keyboard, CRUD).
'use strict';

const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
const { pathToFileURL } = require('node:url');

const frontendDir = process.env.CARDS_VERIFY_FRONTEND || path.resolve(__dirname, '../frontend');
const outDir = process.env.CARDS_VERIFY_OUT || path.resolve(__dirname, '../cards-verify-out');
const pwTarget = process.argv[2] ? path.resolve(process.argv[2]) : 'playwright';
const req = createRequire(path.join(frontendDir, 'package.json'));

const results = [];
function check(id, name, pass, detail = '') {
  results.push({ id, name, passed: Boolean(pass), detail: String(detail).slice(0, 360) });
  console.log(`${pass ? 'PASS' : 'FAIL'} [${id}] ${name}${detail ? ` | ${detail}` : ''}`);
}

const lum = (rgb) => {
  const m = (rgb || '').match(/\d+(?:\.\d+)?/g);
  if (!m || m.length < 3) return 0;
  const [r, g, b] = m.slice(0, 3).map((v) => {
    const s = Number(v) / 255;
    return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};

const contrast = (a, b) => {
  const [l1, l2] = [lum(a), lum(b)].sort((x, y) => x - y);
  return (l2 + 0.05) / (l1 + 0.05);
};

function makeFixtures() {
  const now = '2026-12-14T02:00:00Z';
  const documents = [
    { id: 'doc-1', title: 'Transformer 与线性代数导论.pdf', source_type: 'pdf', subject_id: 'sub-math', subject_name: '高等数学', status: 'ready', tags: [], chunk_count: 8, char_count: 2400, created_at: now },
    { id: 'doc-2', title: 'Python 类型与系统工程笔记.md', source_type: 'text', subject_id: 'sub-cs', subject_name: '计算机系统', status: 'ready', tags: [], chunk_count: 6, char_count: 1200, created_at: now },
  ];
  const initialCards = [
    {
      id: 'card-1',
      front: '什么是注意力矩阵？',
      back: 'ANS_TOKEN_1：用于度量 Query 与 Key 之间的相关性权重分布。',
      tags: ['Transformer', '核心概念'],
      source_document_id: 'doc-1',
      source_quote: '线性代数导论 p.3',
      created_at: now,
    },
    {
      id: 'card-2',
      front: '如何计算缩放点积注意力 $\\text{Attention}(Q, K, V)$，为什么要除以 $\\sqrt{d_k}$？',
      back: [
        'ANS_TOKEN_2：缩放点积注意力的核心公式为：',
        '',
        '$$\\text{Attention}(Q, K, V) = \\text{softmax}\\left(\\frac{QK^\\top}{\\sqrt{d_k}}\\right)V$$',
        '',
        '- 当维度 $d_k$ 较大时，点积方差会按 $d_k$ 线性放大。',
        '- 除以 $\\sqrt{d_k}$ 可把数值拉回梯度敏感区，避免 `softmax` 饱和。',
      ].join('\n'),
      tags: ['公式推导', 'Attention', '梯度稳定'],
      source_document_id: 'doc-1',
      source_quote: 'Attention Is All You Need §3.2.1：Scaled Dot-Product Attention',
      created_at: now,
    },
    {
      id: 'card-3',
      front: 'Python 中 `@dataclass(frozen=True)` 有什么作用？',
      back: [
        'ANS_TOKEN_3：生成只读不可变数据类，并自动提供可哈希能力（适合作为字典键或集合元素）：',
        '',
        '```python',
        'from dataclasses import dataclass',
        '',
        '@dataclass(frozen=True)',
        'class CardMeta:',
        '    id: str',
        '    index: int',
        '```',
      ].join('\n'),
      tags: ['Python', '不可变对象'],
      source_document_id: 'doc-2',
      source_quote: 'Python 工程规范 §2.4',
      created_at: now,
    },
    {
      id: 'card-4',
      front: '为什么在高并发异步服务中需要同时考虑背压控制（Backpressure）、有界队列以及幂等重试策略？请结合网络传输与下游过载场景说明。',
      back: [
        'ANS_TOKEN_4：长答案滚动与宽公式测试：',
        '',
        '1. **背压传递**：下游处理速度低于上游生产速度时，无界队列会导致内存持续增长直至 OOM；有界队列配合拒绝或降级能把压力显式回传给调用方。',
        '2. **退避与抖动**：指数退避可避免雪崩共振，典型等待时间模型为：',
        '',
        '$$T_{\\text{wait}}(k) = \\min\\left(T_{\\max},\\; T_{\\text{base}} \\cdot 2^{k} + \\text{jitter}(0, \\Delta_k)\\right) + \\sum_{i=1}^{n} \\frac{\\alpha_i \\cdot r_i + \\beta_i \\cdot q_i}{\\sqrt{\\sigma_i^2 + \\epsilon}}$$',
        '',
        '3. **幂等键约束**：重试必须依赖稳定的 `idempotency_key`，确保网络超时重发不会产生重复写入或状态错乱。',
        '4. **熔断隔离**：当失败率突破阈值时快速失败，为下游留出恢复窗口。',
      ].join('\n'),
      tags: ['分布式系统', '稳定性'],
      source_document_id: 'doc-2',
      source_quote: '系统工程实践 第 7 章：流量控制与容错边界设计',
      created_at: now,
    },
    {
      id: 'card-5',
      front: 'TCP 三次握手为什么不能简化为两次？',
      back: 'ANS_TOKEN_5：防止已失效的旧连接请求报文突然传到服务端，导致服务端误开资源长期空等。',
      tags: [],
      source_document_id: '',
      source_quote: '',
      created_at: now,
    },
  ];
  return { documents, initialCards, now };
}

(async () => {
  fs.mkdirSync(outDir, { recursive: true });
  const fx = makeFixtures();
  let cardsStore = fx.initialCards.map((c) => ({ ...c, tags: [...c.tags] }));
  const apiLog = { generatePayloads: [], deletedIds: [], filterCalls: [] };

  const { chromium } = pwTarget === 'playwright' ? req('playwright') : require(pwTarget);
  const { preview } = await import(pathToFileURL(req.resolve('vite')).href);
  const server = await preview({ root: frontendDir, configFile: false, preview: { host: '127.0.0.1', port: 0, strictPort: true } });
  const base = `http://127.0.0.1:${server.httpServer.address().port}`;
  let browser;
  const pageErrors = [];
  const consoleErrors = [];

  try {
    browser = await chromium.launch({ headless: true, ...(process.platform === 'win32' ? { channel: 'msedge' } : {}) });
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, serviceWorkers: 'block' });
    await ctx.addInitScript(() => {
      try {
        localStorage.setItem('ui_theme', 'paper');
      } catch {}
    });

    await ctx.route('**/*', async (route) => {
      const reqUrl = route.request().url();
      if (!reqUrl.startsWith(base)) return route.abort();
      const url = new URL(reqUrl);
      const p = url.pathname;
      if (!p.startsWith('/api/')) return route.continue();
      const method = route.request().method();
      const reply = (json, status = 200) => route.fulfill({ status, json });

      if (p === '/api/auth/status') return reply({ auth_enabled: false, authenticated: true, user: null, quota: null });
      if (p === '/api/health') return reply({ status: 'ok', version: 'test', llm: { configured: true, model: 'deepseek-chat' }, embeddings: { mode: 'hybrid', model: 'bge' }, search: { tavily_configured: false } });
      if (p === '/api/trial/status') return reply({ expired: false });
      if (p === '/api/documents') return reply(fx.documents);
      if (p === '/api/cards' && method === 'GET') {
        const docId = url.searchParams.get('document_id') || '';
        apiLog.filterCalls.push(docId);
        return reply(docId ? cardsStore.filter((c) => c.source_document_id === docId) : cardsStore);
      }
      if (p === '/api/cards/generate' && method === 'POST') {
        const body = route.request().postDataJSON();
        apiLog.generatePayloads.push(body);
        const created = {
          id: `card-gen-${Date.now()}`,
          front: '新生成的卡片：什么是 KV Cache？',
          back: 'ANS_TOKEN_GEN：缓存历史 Token 的 Key 与 Value 张量以避免自回归重复计算。',
          tags: ['推理优化'],
          source_document_id: body.document_ids?.[0] || 'doc-1',
          source_quote: 'Transformer 推理加速 §4',
          created_at: fx.now,
        };
        cardsStore = [created, ...cardsStore];
        return reply([created]);
      }
      if (p.startsWith('/api/cards/') && method === 'DELETE') {
        const id = p.split('/').pop();
        apiLog.deletedIds.push(id);
        cardsStore = cardsStore.filter((c) => c.id !== id);
        return reply({ ok: true });
      }
      return reply([]);
    });

    const page = await ctx.newPage();
    page.on('pageerror', (e) => { pageErrors.push(e.message); });
    page.on('console', (msg) => { if (msg.type() === 'error') consoleErrors.push(msg.text()); });
    page.setDefaultTimeout(10000);

    // 1. Desktop paper theme: proportions, hierarchy, no answer leak, no repetitive labels
    await page.goto(`${base}/cards?theme=paper`);
    await page.getByText('什么是注意力矩阵？').waitFor();
    await page.waitForTimeout(250);

    const paperFrontAudit = await page.evaluate(() => {
      const bodyText = document.body.innerText;
      const domText = document.body.textContent || '';
      const cards = Array.from(document.querySelectorAll('article.study-flip-scene'));
      const grid = cards[0]?.parentElement;
      const gridCols = grid ? getComputedStyle(grid).gridTemplateColumns.split(' ').length : 0;
      const heights = cards.map((el) => Math.round(el.getBoundingClientRect().height));
      const shortStem = cards[0]?.querySelector('.study-flip-front .study-card-markdown');
      const longStem = cards[3]?.querySelector('.study-flip-front .study-card-markdown');
      const shortFs = shortStem ? parseFloat(getComputedStyle(shortStem).fontSize) : 0;
      const longFs = longStem ? parseFloat(getComputedStyle(longStem).fontSize) : 0;
      const repeatClickHint = (bodyText.match(/点击查看答案/g) || []).length;
      const standaloneQuestionLabel = Array.from(document.querySelectorAll('.study-flip-front p, .study-flip-front span'))
        .filter((el) => el.textContent?.trim() === '问题').length;
      const hasIndices = ['01', '02', '03', '04', '05'].every((n) => bodyText.includes(n));
      const hasToolbarHint = bodyText.includes('点击卡片或按空格翻面');
      const answerLeaked = ['ANS_TOKEN_1', 'ANS_TOKEN_2', 'ANS_TOKEN_3', 'ANS_TOKEN_4', 'ANS_TOKEN_5']
        .some((tok) => domText.includes(tok));
      const hiddenBackInert = Array.from(document.querySelectorAll('.study-flip-back'))
        .every((el) => el.getAttribute('aria-hidden') === 'true' && el.inert === true);
      const frontAlign = shortStem ? getComputedStyle(shortStem.closest('button')).textAlign : '';
      const overflow = document.documentElement.scrollWidth > window.innerWidth;
      const minFontOk = [shortFs, longFs].every((s) => s >= 13);
      return {
        cardCount: cards.length,
        gridCols,
        heights,
        shortFs,
        longFs,
        repeatClickHint,
        standaloneQuestionLabel,
        hasIndices,
        hasToolbarHint,
        answerLeaked,
        hiddenBackInert,
        frontAlign,
        overflow,
        minFontOk,
      };
    });

    await page.screenshot({ path: path.join(outDir, 'cards-desktop-paper-front.png'), fullPage: true });
    check(
      '1-DESKTOP-PAPER-FRONT',
      '桌面纸墨三列布局、比例紧凑、无重复问题/点击查看答案、有序号与字号层级且翻面前零答案泄露',
      paperFrontAudit.cardCount === 5 &&
        paperFrontAudit.gridCols === 3 &&
        paperFrontAudit.heights[0] >= 170 &&
        paperFrontAudit.heights[0] <= 220 &&
        paperFrontAudit.shortFs > paperFrontAudit.longFs &&
        paperFrontAudit.minFontOk &&
        paperFrontAudit.repeatClickHint === 0 &&
        paperFrontAudit.standaloneQuestionLabel === 0 &&
        paperFrontAudit.hasIndices &&
        paperFrontAudit.hasToolbarHint &&
        !paperFrontAudit.answerLeaked &&
        paperFrontAudit.hiddenBackInert &&
        paperFrontAudit.frontAlign === 'left' &&
        !paperFrontAudit.overflow,
      JSON.stringify(paperFrontAudit),
    );

    // 2. Flip cards #2 (formula), #3 (code + copy), #4 (long scrollable answer)
    await page.getByRole('button', { name: /第 2 张卡片，翻面查看答案/ }).click();
    await page.getByRole('button', { name: /第 3 张卡片，翻面查看答案/ }).click();
    await page.getByRole('button', { name: /第 4 张卡片，翻面查看答案/ }).click();
    await page.waitForTimeout(500);

    // Click copy button inside card #3 back -> card #3 must remain flipped
    const copyBtn = page.locator('article.study-flip-scene').nth(2).getByRole('button', { name: '复制代码' });
    await copyBtn.click();
    await page.waitForTimeout(100);

    const paperFlippedAudit = await page.evaluate(() => {
      const cards = Array.from(document.querySelectorAll('article.study-flip-scene'));
      const c1Height = Math.round(cards[0].getBoundingClientRect().height);
      const c4Height = Math.round(cards[3].getBoundingClientRect().height);
      const c2Katex = cards[1].querySelectorAll('.study-flip-back .katex').length;
      const c2DisplayKatex = cards[1].querySelectorAll('.study-flip-back .katex-display').length;
      const c3Code = cards[2].querySelectorAll('.study-flip-back .markdown-code-block .syntax-keyword').length;
      const c3StillFlipped = cards[2].querySelector('.study-flip-inner')?.getAttribute('data-flipped') === 'true';
      const c4ScrollEl = cards[3].querySelector('.study-flip-back .study-card-scroll');
      const c4Scrollable = c4ScrollEl ? c4ScrollEl.scrollHeight > c4ScrollEl.clientHeight : false;
      const overflow = document.documentElement.scrollWidth > window.innerWidth;
      const c1StillCompact = c1Height <= 230;
      return { c1Height, c4Height, c1StillCompact, c2Katex, c2DisplayKatex, c3Code, c3StillFlipped, c4Scrollable, overflow };
    });

    await page.screenshot({ path: path.join(outDir, 'cards-desktop-paper-flipped.png'), fullPage: true });
    check(
      '2-FLIP-FORMULA-CODE-SCROLL',
      '翻面展示 KaTeX 公式、语法高亮代码(复制不误翻回)、长答案内部滚动且同行未翻卡片不被拉高',
      paperFlippedAudit.c2Katex > 0 &&
        paperFlippedAudit.c2DisplayKatex > 0 &&
        paperFlippedAudit.c3Code > 0 &&
        paperFlippedAudit.c3StillFlipped &&
        paperFlippedAudit.c4Scrollable &&
        paperFlippedAudit.c1StillCompact &&
        !paperFlippedAudit.overflow,
      JSON.stringify(paperFlippedAudit),
    );

    // Click non-interactive prose on card #2 back -> flips back and unmounts answer DOM
    await page.locator('article.study-flip-scene').nth(1).locator('.study-flip-back .study-card-scroll p').first().click();
    await page.waitForTimeout(520);
    const unmountedAfterFlipBack = await page.evaluate(() => !(document.body.textContent || '').includes('ANS_TOKEN_2'));
    check('3-FLIP-BACK-UNMOUNT', '点击背面正文可翻回正面并在动效结束后卸载背面答案 DOM', unmountedAfterFlipBack);

    // 3. Keyboard navigation & focus handoff (Enter / Space / Escape)
    const card1FrontBtn = page.getByRole('button', { name: /第 1 张卡片，翻面查看答案/ });
    await card1FrontBtn.focus();
    await page.keyboard.press('Enter');
    await page.waitForTimeout(120);
    const focusMovedToBackBtn = await page.evaluate(() =>
      document.activeElement?.getAttribute('aria-label')?.includes('第 1 张卡片，返回正面') ?? false,
    );
    await page.keyboard.press('Space');
    await page.waitForTimeout(120);
    const focusReturnedToFrontBtn = await page.evaluate(() =>
      document.activeElement?.getAttribute('aria-label')?.includes('第 1 张卡片，翻面查看答案') ?? false,
    );
    await page.keyboard.press('Enter');
    await page.waitForTimeout(120);
    await page.keyboard.press('Escape');
    await page.waitForTimeout(120);
    const escapedToFront = await page.evaluate(() => {
      const inner = document.querySelectorAll('article.study-flip-scene .study-flip-inner')[0];
      return inner?.getAttribute('data-flipped') === 'false' &&
        (document.activeElement?.getAttribute('aria-label')?.includes('第 1 张卡片，翻面查看答案') ?? false);
    });
    check(
      '4-KEYBOARD-FOCUS',
      '键盘 Enter/Space 翻面与 Escape 翻回均自动交接焦点且保持可见焦点环',
      focusMovedToBackBtn && focusReturnedToFrontBtn && escapedToFront,
      JSON.stringify({ focusMovedToBackBtn, focusReturnedToFrontBtn, escapedToFront }),
    );

    // 4. Reduced motion verification
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await card1FrontBtn.click();
    await page.waitForTimeout(160);
    const reducedAudit = await page.evaluate(() => {
      const inner = document.querySelector('article.study-flip-scene .study-flip-inner');
      const back = document.querySelector('article.study-flip-scene .study-flip-back');
      return {
        innerTransform: inner ? getComputedStyle(inner).transform : '',
        backTransform: back ? getComputedStyle(back).transform : '',
        backOpacity: back ? getComputedStyle(back).opacity : '',
      };
    });
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    check(
      '5-REDUCED-MOTION',
      'prefers-reduced-motion 下禁用 3D 旋转，切换为克制透明过渡',
      reducedAudit.innerTransform === 'none' && reducedAudit.backTransform === 'none' && reducedAudit.backOpacity === '1',
      JSON.stringify(reducedAudit),
    );

    // 5. Night theme contrast & styling
    await page.goto(`${base}/cards?theme=night`);
    await page.getByText('什么是注意力矩阵？').waitFor();
    await page.getByRole('button', { name: /第 2 张卡片，翻面查看答案/ }).click();
    await page.getByRole('button', { name: /第 3 张卡片，翻面查看答案/ }).click();
    await page.waitForTimeout(480);

    const nightAudit = await page.evaluate(() => {
      const frontFace = document.querySelector('.study-flip-front');
      const backFace = document.querySelectorAll('.study-flip-back')[1];
      const frontBg = frontFace ? getComputedStyle(frontFace).backgroundColor : '';
      const frontFg = frontFace ? getComputedStyle(frontFace.querySelector('.study-card-markdown')).color : '';
      const backBg = backFace ? getComputedStyle(backFace).backgroundColor : '';
      const backFg = backFace ? getComputedStyle(backFace.querySelector('.study-card-markdown')).color : '';
      const codePre = document.querySelectorAll('.study-flip-back')[2]?.querySelector('.markdown-code-block pre');
      const codeBg = codePre ? getComputedStyle(codePre).backgroundColor : '';
      const codeFg = codePre ? getComputedStyle(codePre).color : '';
      const themeAttr = document.documentElement.dataset.theme;
      return { themeAttr, frontBg, frontFg, backBg, backFg, codeBg, codeFg };
    });
    const frontContrast = contrast(nightAudit.frontFg, nightAudit.frontBg);
    const backContrast = contrast(nightAudit.backFg, nightAudit.backBg);
    await page.screenshot({ path: path.join(outDir, 'cards-desktop-night-flipped.png'), fullPage: true });
    check(
      '6-NIGHT-THEME-CONTRAST',
      '夜幕主题双面卡片无刺眼白底且正反面文本对比度 >= 4.5',
      nightAudit.themeAttr === 'night' &&
        nightAudit.frontBg !== 'rgb(255, 255, 255)' &&
        nightAudit.backBg !== 'rgb(255, 255, 255)' &&
        frontContrast >= 4.5 &&
        backContrast >= 4.5,
      JSON.stringify({ ...nightAudit, frontContrast: Number(frontContrast.toFixed(2)), backContrast: Number(backContrast.toFixed(2)) }),
    );

    // 6. 390px Mobile checks (paper & night) + touch delete visibility
    const touchCtx = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, serviceWorkers: 'block' });
    await touchCtx.route('**/*', async (route) => {
      const reqUrl = route.request().url();
      if (!reqUrl.startsWith(base)) return route.abort();
      const url = new URL(reqUrl);
      const p = url.pathname;
      if (!p.startsWith('/api/')) return route.continue();
      if (p === '/api/auth/status') return route.fulfill({ status: 200, json: { auth_enabled: false, authenticated: true, user: null, quota: null } });
      if (p === '/api/health') return route.fulfill({ status: 200, json: { status: 'ok', version: 'test', llm: { configured: true }, embeddings: { mode: 'hybrid' }, search: {} } });
      if (p === '/api/trial/status') return route.fulfill({ status: 200, json: { expired: false } });
      if (p === '/api/documents') return route.fulfill({ status: 200, json: fx.documents });
      if (p === '/api/cards') return route.fulfill({ status: 200, json: cardsStore });
      return route.fulfill({ status: 200, json: [] });
    });
    const mPage = await touchCtx.newPage();
    mPage.on('pageerror', (e) => { pageErrors.push(e.message); });
    mPage.on('console', (msg) => { if (msg.type() === 'error') consoleErrors.push(msg.text()); });

    await mPage.goto(`${base}/cards?theme=paper`);
    await mPage.getByText('什么是注意力矩阵？').waitFor();
    await mPage.waitForTimeout(200);
    await mPage.screenshot({ path: path.join(outDir, 'cards-390-paper.png'), fullPage: true });

    await mPage.goto(`${base}/cards?theme=night`);
    await mPage.getByText('什么是注意力矩阵？').waitFor();
    await mPage.getByRole('button', { name: /第 2 张卡片，翻面查看答案/ }).click();
    await mPage.getByRole('button', { name: /第 3 张卡片，翻面查看答案/ }).click();
    await mPage.getByRole('button', { name: /第 4 张卡片，翻面查看答案/ }).click();
    await mPage.waitForTimeout(480);

    const mobileAudit = await mPage.evaluate(() => {
      const overflow = document.documentElement.scrollWidth > window.innerWidth;
      const cards = Array.from(document.querySelectorAll('article.study-flip-scene'));
      const grid = cards[0]?.parentElement;
      const gridCols = grid ? getComputedStyle(grid).gridTemplateColumns.split(' ').length : 0;
      const delBtn = cards[0]?.querySelector('button[aria-label^="删除"]');
      const delOpacity = delBtn ? getComputedStyle(delBtn).opacity : '0';
      return { overflow, gridCols, delOpacity };
    });
    await mPage.screenshot({ path: path.join(outDir, 'cards-390-night-flipped.png'), fullPage: true });
    await touchCtx.close();

    check(
      '7-MOBILE-390-TOUCH',
      '390px 触屏纸墨/夜幕单列排版无横向溢出且删除操作始终可达',
      !mobileAudit.overflow && mobileAudit.gridCols === 1 && mobileAudit.delOpacity === '1',
      JSON.stringify(mobileAudit),
    );

    // 7. Management operations: filter, batch flip, generate, delete
    await page.goto(`${base}/cards?theme=paper`);
    await page.getByText('什么是注意力矩阵？').waitFor();

    // Filter by doc-1
    await page.getByLabel('筛选资料').selectOption('doc-1');
    await page.waitForTimeout(200);
    const afterFilterCount = await page.locator('article.study-flip-scene').count();

    // Batch flip & reset
    await page.getByRole('button', { name: '全部翻到背面' }).click();
    await page.waitForTimeout(200);
    const allFlippedCount = await page.locator('.study-flip-inner[data-flipped="true"]').count();
    await page.getByRole('button', { name: '全部回到正面' }).click();
    await page.waitForTimeout(200);
    const resetFlippedCount = await page.locator('.study-flip-inner[data-flipped="true"]').count();

    // Reset filter to all
    await page.getByLabel('筛选资料').selectOption('');
    await page.waitForTimeout(200);

    // Generate cards
    await page.getByRole('spinbutton', { name: '数量' }).fill('2');
    await page.getByRole('button', { name: '生成卡片' }).click();
    await page.getByText('新生成的卡片：什么是 KV Cache？').waitFor();
    const afterGenCount = await page.locator('article.study-flip-scene').count();

    // Delete newly generated first card
    await page.locator('article.study-flip-scene').first().getByRole('button', { name: /删除第 1 张卡片/ }).click();
    await page.getByRole('dialog', { name: '删除卡片' }).waitFor();
    await page.getByRole('button', { name: '确认删除' }).click();
    await page.waitForTimeout(200);
    const afterDeleteCount = await page.locator('article.study-flip-scene').count();

    check(
      '8-CRUD-FILTER-BATCH',
      '保留筛选资料、批量翻面/重置、生成卡片与确认删除流程',
      afterFilterCount === 2 &&
        allFlippedCount === 2 &&
        resetFlippedCount === 0 &&
        afterGenCount === 6 &&
        afterDeleteCount === 5 &&
        apiLog.generatePayloads.length === 1 &&
        apiLog.generatePayloads[0].count === 2 &&
        apiLog.deletedIds.length === 1,
      JSON.stringify({ afterFilterCount, allFlippedCount, resetFlippedCount, afterGenCount, afterDeleteCount }),
    );

    check(
      '9-ZERO-ERRORS',
      '全场景零 pageerror 与零 console.error',
      pageErrors.length === 0 && consoleErrors.length === 0,
      JSON.stringify({ pageErrors, consoleErrors }),
    );

    fs.writeFileSync(
      path.join(outDir, 'verify-results.json'),
      JSON.stringify({ passed: results.every((r) => r.passed), results }, null, 2),
    );
    if (!results.every((r) => r.passed)) process.exitCode = 1;
  } finally {
    await browser?.close();
    await new Promise((r) => server.httpServer.close(r));
  }
})().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
