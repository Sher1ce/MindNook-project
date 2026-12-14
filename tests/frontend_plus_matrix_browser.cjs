// 全站前端 Plus 隔离浏览器验收（覆盖 2 主题、390px/桌面对比度、四大优先事项、Neon 交叉评审回归用例）
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
const { pathToFileURL } = require('node:url');
const { buildFixtures } = require('./frontend_plus_matrix_data.cjs');

const repoRoot = path.resolve(__dirname, '..');
const frontend = path.join(repoRoot, 'frontend');
const req = createRequire(path.join(frontend, 'package.json'));
const outDir = path.join(repoRoot, 'tests/artifacts/frontend-plus');
const outJson = path.join(outDir, 'matrix-verify.json');

const results = [];
function check(id, name, pass, detail = '') {
  results.push({ id, name, passed: Boolean(pass), detail: String(detail).slice(0, 320) });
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

(async () => {
  fs.mkdirSync(outDir, { recursive: true });
  const fx = buildFixtures();
  const pwTarget = process.argv[2] ? path.resolve(process.argv[2]) : 'playwright';
  const { chromium } = pwTarget === 'playwright' ? req('playwright') : require(pwTarget);
  const { preview } = await import(pathToFileURL(req.resolve('vite')).href);
  const server = await preview({ root: frontend, configFile: false, preview: { host: '127.0.0.1', port: 0, strictPort: true } });
  const base = `http://127.0.0.1:${server.httpServer.address().port}`;
  let browser;
  const pageErrors = [];

  const st = {
    authEnabled: false,
    failDocContent: false,
    failDocDelete: false,
    failWisdomOverview: false,
    holdWisdomSub1: null,
    wsFiles: { '笔记/a.md': '# 文件 A\n原文 A 内容', '笔记/b.md': '# 文件 B\n原文 B 不可被覆盖' },
    invites: [
      { code: 'INV-A111', label: 'A班', max_uses: 5, used_count: 1, expires_at: null, created_by: 'u1', is_active: true, created_at: fx.now },
      { code: 'INV-B222', label: 'B班', max_uses: 5, used_count: 1, expires_at: null, created_by: 'u1', is_active: true, created_at: fx.now },
    ],
    feedbacks: [
      { id: 'fb-1', user_id: 'u2', username: 'bob', category: '问题反馈', content: '第一条反馈', page_path: '/ocr', images: [], status: 'open', created_at: fx.now },
      { id: 'fb-2', user_id: 'u3', username: 'carol', category: '体验建议', content: '第二条反馈', page_path: '/quiz', images: [], status: 'open', created_at: fx.now },
    ],
    holdFeedbackResolve: {},
    notes100: Array.from({ length: 100 }, (_, i) => ({
      id: `note-${i}`, title: `第 ${i + 1} 份笔记`, status: 'draft', course_id: 'c-plus', subject_id: 'sub-math',
      lesson_id: `les-${i}`, version: 1, degraded: false, updated_at: fx.now, created_at: fx.now,
      content_json: { summary: '摘要', points: ['a', 'b', 'c'], why_it_matters: 'y', how_to_use: 'h', pitfalls: ['p'], example: { question: 'q' }, self_check: [{ q: '1' }, { q: '2' }, { q: '3' }], citations: [], mistake_links: [] },
    })),
    kps500: Array.from({ length: 500 }, (_, i) => ({
      id: `kp-${i}`, name: `知识点 ${i + 1}`, subject_id: 'sub-math', understanding_status: '待评估', mastery: 50, evidence_count: 1,
    })),
    llmSaves: 0,
    ocrSessions: 0,
    merged: [],
  };

  try {
    browser = await chromium.launch({ headless: true, ...(process.platform === 'win32' ? { channel: 'msedge' } : {}) });
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, serviceWorkers: 'block' });
    await ctx.route('**/*', async (route) => {
      const reqUrl = route.request().url();
      if (!reqUrl.startsWith(base)) return route.abort();
      const url = new URL(reqUrl);
      const p = url.pathname;
      if (!p.startsWith('/api/')) return route.continue();
      const m = route.request().method();
      const reply = (json, status = 200) => route.fulfill({ status, json });

      if (p === '/api/auth/status') {
        return st.authEnabled
          ? reply({ auth_enabled: true, authenticated: true, user: { user_id: 'u-adm', username: 'admin', display_name: '管理员', role: 'admin', is_active: true, created_at: fx.now, last_login_at: fx.now }, quota: null })
          : reply({ auth_enabled: false, authenticated: true, user: null, quota: null });
      }
      if (p === '/api/health') return reply({ status: 'ok', version: '2026.12-test', llm: { configured: true, model: 'deepseek-chat' }, embeddings: { mode: 'hybrid', model: 'bge' }, search: { tavily_configured: true } });
      if (p === '/api/trial/status') return reply({ expired: false });
      if (p === '/api/stats') return reply({ documents: 2, cards: 99, quizzes: 1, review_due: 2, mistake_redo: 0 });
      if (p === '/api/subjects') return reply(fx.subjects);
      if (p === '/api/categories/tree') return reply({ items: [] });
      if (p === '/api/documents') return reply(fx.documents);
      if (p === '/api/documents/doc-1' && m === 'DELETE') return st.failDocDelete ? reply({ detail: '删除失败' }, 500) : reply({ ok: true });
      if (p === '/api/documents/doc-1') return reply({ ...fx.documents[0], preview: '线性代数摘要', warnings: [], chunks: [] });
      if (p === '/api/documents/doc-1/weak-pages') return reply({ document_id: 'doc-1', total_pages: 3, weak_pages: [] });
      if (p === '/api/documents/doc-1/profile') return reply({ document_id: 'doc-1', role: null, stage: null, note: '' });
      if (p === '/api/documents/doc-1/content') return st.failDocContent ? reply({ detail: '正文超时' }, 500) : reply({ text: '原文文本', text_clean: '净化正文 $E=mc^2$', truncated: false });
      if (p === '/api/documents/duplicates/candidates') return reply({ clusters: [{ recommended_primary_id: 'doc-1', document_ids: ['doc-1', 'doc-2'] }], pairs: [{ left_id: 'doc-1', right_id: 'doc-2', jaccard_similarity: 0.9, sequence_similarity: 0.92 }] });
      if (p === '/api/documents/merge' && m === 'POST') { st.merged.push(route.request().postDataJSON()); return reply({ primary: fx.documents[0], duplicate_ids: ['doc-2'] }); }
      if (p === '/api/courses') return reply([fx.courseV4]);
      if (p === '/api/courses/c-plus') return reply(fx.courseV4);
      if (p === '/api/courses/c-plus/generation') return reply(fx.courseV4.generation);
      if (p === '/api/courses/c-plus/lessons/les-1') return reply(fx.lesson1Detail);
      if (p === '/api/courses/c-plus/lessons/les-1/discussions') return reply({ items: [] });
      if (p === '/api/quizzes') return reply([{ id: 'q-123', title: fx.quiz123.title, question_count: 2, last_score: null, created_at: fx.now }]);
      if (p === '/api/quizzes/q-123') return reply(fx.quiz123);
      if (p === '/api/quizzes/q-123/estimate') return reply({ detail: 'not summative' }, 404);
      if (p === '/api/quizzes/attempts/active') return reply(null);
      if (p === '/api/good-questions') return reply(fx.goodQuestions);
      if (p === '/api/cards') return reply(fx.cards);
      if (p === '/api/writing/submissions') return reply(fx.writingHistory);
      if (p === '/api/writing/stats') return reply(fx.writingStats);
      if (p === '/api/writing/submissions/wr-1') return reply(fx.writingReport);
      if (p === '/api/words') return reply([{ word: 'resilient', status: 'learning', phonetic: '/rɪˈzɪliənt/', translation: ['有弹性的', '能迅速恢复的'] }]);
      if (p === '/api/words/stats') return reply({ total: 1, due_today: 1, new: 0, learning: 1, mastered: 0 });
      if (p === '/api/words/plan') return reply({ goal: { id: 'g1', book: 'cet4', target_per_week: 50 }, today: '2026-12-14', groups: [], done: { words_done: 0, groups_done: 0 }, stage_quiz: null });
      if (p === '/api/words/due') return reply([{ word: { word: 'resilient', phonetic: '/rɪˈzɪliənt/', translation: ['有弹性的'] }, familiarity: 1 }]);
      if (p.startsWith('/api/words/') && p.endsWith('/options')) return reply(['有弹性的', '脆弱的', '延迟的', '隐蔽的']);
      if (p === '/api/retention/summary') return reply({ due_today: 1, passed_rate_7d: 80, failed_recent: [{ event_id: 'ret-0', question: 'What is $\\det(A)$?', due_at: fx.now }] });
      if (p === '/api/retention/due') return reply([{ event_id: 'ret-1', question: 'Compute $\\int_0^1 x\\,dx$ cleanly.', due_at: fx.now }]);
      if (p === '/api/review/stats') return reply({ due_today: 1, mastered: 2, quota: 10 });
      if (p === '/api/learning-plan') return reply({ mode: 'normal', target_minutes: 30, tasks: [] });
      if (p === '/api/notes') return reply({ items: st.notes100, total: 120 });
      if (p === '/api/knowledge-points') {
        if (url.searchParams.get('limit') === '500') return reply(st.kps500);
        return reply({ detail: 'KP fail' }, 500);
      }
      if (p === '/api/mastery/overview') return reply({ summary: { total: 500, levels: {} }, subjects: [{ subject_id: 'sub-math', subject_name: '高等数学', total: 500, mastered: 100, levels: {} }] });
      if (p === '/api/mastery/weak') return reply({ pending_learn_count: 0, groups: [] });
      if (p === '/api/knowledge-prerequisites/all') return reply([]);
      if (p === '/api/workspace/files') return reply({ files: Object.keys(st.wsFiles) });
      if (p === '/api/workspace/file' && m === 'GET') {
        const target = url.searchParams.get('path');
        return reply({ path: target, content: st.wsFiles[target] ?? '' });
      }
      if (p === '/api/workspace/file' && m === 'PUT') {
        const body = route.request().postDataJSON();
        st.wsFiles[body.path] = body.content;
        return reply({ path: body.path, ok: true });
      }
      if (p === '/api/workspace/file' && m === 'DELETE') {
        const target = url.searchParams.get('path');
        delete st.wsFiles[target];
        return reply({ ok: true });
      }
      if (p === '/api/system/llm-config' && m === 'GET') return reply({ can_edit: true, allow_shared_llm_fallback: true, configured: true, api_key_masked: 'sk-***88', base_url: 'https://api.deepseek.com', model: 'deepseek-chat', fast_model: '', vision_enabled: true, tavily_configured: true, tavily_key_masked: 'tvly-***11' });
      if (p === '/api/system/llm-config' && m === 'PUT') { st.llmSaves += 1; return reply({ can_edit: true, ...route.request().postDataJSON(), configured: true, api_key_masked: 'sk-***99' }); }
      if (p === '/api/wisdom/overview') {
        const sid = url.searchParams.get('subject_id');
        if (st.failWisdomOverview) return reply({ detail: '脉络服务错误' }, 500);
        if (sid === 'sub-math' && st.holdWisdomSub1) await st.holdWisdomSub1();
        return reply({ subject_id: sid || 'sub-cs', subjects: [{ id: 'sub-math', name: '高等数学', node_count: 1 }, { id: 'sub-cs', name: '计算机系统', node_count: 1 }], nodes: [{ id: `n-${sid || 'cs'}`, title: `节点_${sid || 'cs'}`, spine_order: 1, exam_anchor_count: 1, urgent_count: 0, summary: '摘要', anchors: [{ id: 'a1', kind: 'exam', document_id: 'doc-1', document_title: '线性代数导论.pdf', locator: 'p.2' }], subskills: [], memories: [] }], links: [], document_profiles: [], urgent_count: 0 });
      }
      if (p === '/api/ocr/capabilities') return reply({ vision_available: false, vision_model: null });
      if (p === '/api/ocr/preview') return reply({ mode_used: 'fast', calibrated: false, elapsed_ms: 12, line_count: 1, width: 100, height: 100, text: '识别公式 y = x^2', blocks: [{ type: 'text', text: '识别公式 y = x^2' }] });
      if (p === '/api/documents/upload') return reply({ id: 'doc-ocr', title: 'ocr.png', status: 'ready', subject_id: null, chunk_count: 1 });
      if (p === '/api/chat/sessions' && m === 'POST') { st.ocrSessions += 1; return reply({ id: 'sess-ocr-99', title: 'ocr.png', document_ids: ['doc-ocr'], created_at: fx.now, updated_at: fx.now }); }
      if (p === '/api/chat/sessions/sess-ocr-99/messages' && m === 'POST') return reply({ assistant_message: { id: 'm1', role: 'assistant', content: '这是图片解题步骤。', citations: [] } });
      if (p === '/api/auth/invites' && m === 'GET') return reply(st.invites);
      if (p === '/api/feedback' && m === 'GET') return reply(st.feedbacks);
      if (p.startsWith('/api/feedback/') && m === 'PATCH') {
        const fid = p.split('/').pop();
        if (st.holdFeedbackResolve[fid]) await st.holdFeedbackResolve[fid]();
        if (fid === 'fb-1') return reply({ detail: '更新冲突' }, 500);
        st.feedbacks = st.feedbacks.map((f) => f.id === fid ? { ...f, status: 'resolved' } : f);
        return reply(st.feedbacks.find((f) => f.id === fid));
      }
      if (p === '/api/data/export/info') return reply({ document_count: 2, subject_count: 2, db_size: 1024, uploads_size: 1024, can_export: true });
      if (p === '/api/data/backups') return reply({ backups: [] });
      if (p === '/api/checkin/summary') return reply({ current_streak: 2, total_active_days: 3, today_checked_in: true, calendar: [{ date: '2026-12-14', checked_in: true, xp: 30 }] });
      if (p === '/api/quotes/preferences') return reply({ quote_enabled: true, quote_categories: 'all' });
      if (p === '/api/ai/assistant/settings') return reply({ ai_proactive_hints: false });
      if (p === '/api/quick-review/due') return reply({ items: [], total_due: 0 });
      return reply([]);
    });

    const page = await ctx.newPage();
    page.on('pageerror', (e) => { pageErrors.push(e.message); console.error('PAGEERROR:', e.message); });
    page.on('console', (msg) => { if (msg.type() === 'error') console.error('CONSOLE ERROR:', msg.text()); });
    page.setDefaultTimeout(10000);

    // 1. Legacy mist -> paper migration + splash zero flicker check + Home KP count never uses card count
    await page.addInitScript(() => {
      try {
        if (!sessionStorage.getItem('__seededMist')) {
          sessionStorage.setItem('__seededMist', '1');
          localStorage.setItem('ui_theme', 'mist');
        }
      } catch {}
    });
    await page.goto(`${base}/`);
    await page.waitForSelector('h2');
    const toggleRightBtn = page.getByRole('button', { name: '展开右侧学习栏' });
    await toggleRightBtn.waitFor();
    await toggleRightBtn.click();
    await page.waitForTimeout(400);
    await page.waitForSelector('h2:has-text("今天，继续学习")');
    const migr = await page.evaluate(() => ({
      theme: document.documentElement.dataset.theme,
      stored: localStorage.getItem('ui_theme'),
      kpiText: document.body.innerText,
    }));
    check('1-MIST-TO-PAPER-AND-HOME-KP', 'mist 无闪烁迁回 paper；首页 KP 失败不误用卡片数(99)',
      migr.theme === 'paper' && migr.stored === 'paper' && !migr.kpiText.includes('99') && migr.kpiText.includes('—'),
      JSON.stringify({ theme: migr.theme, stored: migr.stored }));
    await page.screenshot({ path: path.join(outDir, 'home-1280-paper.png') });

    // 2. CourseLessonDirectory Priority 1 check
    await page.goto(`${base}/courses/c-plus?theme=paper`);
    await page.getByText('理解矩阵乘法结合律').waitFor();
    const dirText = await page.locator('main ol').first().innerText();
    const minMatches = (dirText.match(/约 1 小时/g) || []).length;
    const objMatches = (dirText.match(/个目标/g) || []).length;
    check('2-COURSE-DIRECTORY', '课程目录展示真实目标、不机械重复约1小时或目标数、高亮当前可读、弱化待生成并保留失败重试',
      dirText.includes('理解矩阵乘法结合律') && dirText.includes('当前可读') && dirText.includes('待生成') && dirText.includes('上游生成超时') && minMatches === 1 && objMatches === 0,
      `目录ol内约1小时次数=${minMatches}, 机械目标数=${objMatches}`);
    await page.screenshot({ path: path.join(outDir, 'course-dir-paper.png') });

    // 3. Quiz Deep Link (/quiz -> /practice?tab=quiz&quiz=...&question=...) + Question Typography Priority 2
    await page.goto(`${base}/quiz?quiz=q-123&question=qs-2`);
    await page.getByRole('heading', { name: /Run ls -la \/var\/log/ }).waitFor();
    const deepUrl = page.url();
    const typo = await page.evaluate(() => {
      const h = document.querySelector('#question-qs-1 h2');
      const code = h?.querySelector('code');
      const optB = Array.from(document.querySelectorAll('#question-qs-1 label span')).find((el) => el.textContent?.includes('echo'));
      return {
        hFont: h ? getComputedStyle(h).fontFamily : '',
        codeFont: code ? getComputedStyle(code).fontFamily : '',
        codeWs: code ? getComputedStyle(code).whiteSpace : '',
        codeText: code?.textContent || '',
        hasKatex: Boolean(document.querySelector('#question-qs-1 .katex')),
        optOk: Boolean(optB),
      };
    });
    // Switch away to review tab -> should clear quiz/question params
    await page.getByRole('button', { name: /错题与好题/ }).click();
    await page.waitForTimeout(100);
    const clearedOnTab = page.url();
    await page.screenshot({ path: path.join(outDir, 'quiz-paper.png') });
    check('3-QUIZ-DEEPLINK-AND-TYPO', '旧 /quiz 保留参数、离开清空、题干无衬线+真等宽内联命令+空格+KaTeX',
      deepUrl.includes('tab=quiz') && deepUrl.includes('quiz=q-123') && deepUrl.includes('question=qs-2')
      && !clearedOnTab.includes('quiz=q-123') && !typo.hFont.includes('Instrument Serif')
      && /mono|Consolas|Courier/i.test(typo.codeFont) && typo.codeText.includes('  ') && typo.hasKatex,
      JSON.stringify({ deepUrl, clearedOnTab, hFont: typo.hFont, codeFont: typo.codeFont }));

    // 4. Night mode contrast across Cards / WritingHistory / WordPractice / MatrixAttention / Viz iframe
    await page.goto(`${base}/cards?theme=night`);
    await page.getByText('什么是注意力矩阵？').waitFor();
    const cardsBg = await page.evaluate(() => getComputedStyle(document.querySelector('.flip-face')).backgroundColor);
    await page.goto(`${base}/english?tab=writing&theme=night`);
    await page.getByText('Describe sustainable campus design.').waitFor();
    const writingBg = await page.evaluate(() => getComputedStyle(document.querySelector('.rounded-panel')).backgroundColor);
    await page.goto(`${base}/courses/c-plus/lessons/les-1?theme=night`);
    await page.getByText('核心直觉').waitFor();
    await page.waitForTimeout(300);
    const cellPairs = await page.evaluate(() => {
      const cells = Array.from(document.querySelectorAll('table td')).slice(1, 5);
      return cells.map((td) => ({ fg: getComputedStyle(td).color, bg: getComputedStyle(td).backgroundColor, txt: td.textContent }));
    });
    const iframeEl = page.locator('iframe').first();
    await iframeEl.waitFor({ timeout: 5000 }).catch(() => {});
    const iframeFrame = page.frameLocator('iframe').first();
    await iframeFrame.locator('.step-note').waitFor({ timeout: 5000 });
    const iframeNoteBg = await iframeFrame.locator('.step-note').evaluate((el) => getComputedStyle(el).backgroundColor);
    const iframeNoteFg = await iframeFrame.locator('.step-note').evaluate((el) => getComputedStyle(el).color);
    const matrixMin = cellPairs.length ? Math.min(...cellPairs.map((c) => contrast(c.fg, c.bg))) : 0;
    const iframeContrast = contrast(iframeNoteFg, iframeNoteBg);
    await page.screenshot({ path: path.join(outDir, 'lesson-viz-night.png') });
    check('4-NIGHT-CONTRAST-AND-VIZ', '夜幕无白底卡片且热力矩阵/互动 iframe 对比度 >=4.5',
      cardsBg !== 'rgb(255, 255, 255)' && writingBg !== 'rgb(255, 255, 255)' && matrixMin >= 4.5 && iframeContrast >= 4.5 && iframeNoteBg !== 'rgb(255, 255, 255)',
      JSON.stringify({ cardsBg, writingBg, matrixMin: Number(matrixMin.toFixed(2)), iframeNoteBg, iframeContrast: Number(iframeContrast.toFixed(2)) }));

    // 5. WorkspacePage: unsaved draft kept + same-name create/rename blocked + print article mounted while editing
    await page.goto(`${base}/notes/archive?tab=workspace&theme=paper`);
    await page.getByRole('button', { name: '编辑' }).click();
    const editor = page.getByLabel('编辑工作区笔记正文');
    await editor.fill('# 文件 A\n草稿内容XYZ');
    await page.getByRole('button', { name: '笔记/b.md', exact: true }).click();
    await page.waitForFunction(() => document.querySelector('textarea')?.value.includes('原文 B 不可被覆盖'));
    // Try creating same-name 笔记/b.md
    await page.getByPlaceholder('高数/泰勒笔记.md').fill('笔记/b.md');
    await page.getByRole('button', { name: '新建', exact: true }).click();
    await page.getByText(/已存在/).waitFor();
    await page.getByRole('button', { name: '笔记/a.md', exact: true }).click();
    await page.getByRole('button', { name: '编辑' }).click().catch(() => {});
    const draftValue = await page.getByLabel('编辑工作区笔记正文').inputValue();
    const printPreviewHasDraft = await page.evaluate(() => Array.from(document.querySelectorAll('article.print\\:block')).some((a) => a.textContent?.includes('草稿内容XYZ')));
    check('5-WORKSPACE-DRAFT-OVERWRITE-PRINT', '工作区切文件保草稿、同名新建不覆盖、编辑态打印容器含当前正文',
      draftValue.includes('草稿内容XYZ') && printPreviewHasDraft && st.wsFiles['笔记/b.md'].includes('原文 B 不可被覆盖'),
      `printHasDraft=${printPreviewHasDraft}`);

    // 6. DocumentDetailPage: filtered list -> detail -> content fail retry -> delete fail stays -> delete ok returns filtered URL
    st.failDocContent = true;
    await page.goto(`${base}/library?q=线性`);
    await page.getByRole('button', { name: /线性代数导论\.pdf/ }).first().click();
    await page.getByRole('link', { name: /详情/ }).click();
    await page.getByRole('button', { name: '重试加载正文' }).waitFor();
    st.failDocContent = false;
    await page.getByRole('button', { name: '重试加载正文' }).click();
    await page.getByText('净化正文').waitFor();
    st.failDocDelete = true;
    await page.locator('details:has-text("修复与整理") summary').click();
    await page.getByRole('button', { name: '删除资料' }).click();
    await page.getByRole('button', { name: '确认删除' }).click();
    await page.getByRole('dialog').getByRole('alert').waitFor();
    st.failDocDelete = false;
    await page.getByRole('button', { name: '确认删除' }).click();
    await page.waitForURL(`${base}/library?q=%E7%BA%BF%E6%80%A7`);
    check('6-DOC-DETAIL-RETRY-AND-RETURN', '资料正文失败可重试、删除失败留详情、删除成功回原筛选列表',
      page.url().includes('/library?q='), page.url());

    // 7. Settings workspace + LLM empty-key URL change guard + Local hides cloud quota + Admin Feedback concurrent toggles
    await page.goto(`${base}/courses/c-plus`);
    await page.getByRole('link', { name: '设置' }).click();
    await page.getByRole('link', { name: '返回工作区' }).waitFor();
    const backHref = await page.getByRole('link', { name: '返回工作区' }).getAttribute('href');
    const localSettingsText = await page.locator('main').innerText();
    const localExcludesCloudQuota = !localSettingsText.includes('允许普通成员使用站点共享体验额度');
    await page.locator('input[type="url"]').fill('https://example-new-endpoint.com/v1');
    await page.getByRole('button', { name: '保存并立即生效' }).click();
    await page.getByText(/留空不会沿用旧密钥/).waitFor();
    await page.getByRole('link', { name: '返回工作区' }).click();
    await page.waitForURL(`${base}/courses/c-plus`);

    st.authEnabled = true;
    await page.goto(`${base}/settings?tab=feedback`);
    await page.getByRole('button', { name: /问题反馈/ }).click();
    await page.getByRole('button', { name: /体验建议/ }).click();
    let rel1, rel2;
    st.holdFeedbackResolve['fb-1'] = () => new Promise((r) => { rel1 = r; });
    st.holdFeedbackResolve['fb-2'] = () => new Promise((r) => { rel2 = r; });
    const solveBtns = page.getByRole('button', { name: '标记已解决' });
    await solveBtns.nth(0).click();
    await solveBtns.nth(1).click();
    for (let i = 0; i < 40 && (!rel1 || !rel2); i++) await page.waitForTimeout(25);
    rel2(); await page.waitForTimeout(80); rel1();
    await page.waitForTimeout(100);
    const fbAlertVisible = (await page.locator('li:has-text("第一条反馈") [role="alert"]').count()) === 1;
    const fb2Resolved = (await page.locator('li:has-text("第二条反馈")').innerText()).includes('已解决');
    check('7-SETTINGS-SCOPE-AND-OUTOFORDER', '独立设置返回工作区、改BaseURL空密钥拦截、本地隐藏云额度、反馈双行倒序分别落定状态',
      backHref === '/courses/c-plus' && localExcludesCloudQuota && st.llmSaves === 0 && fbAlertVisible && fb2Resolved,
      `backHref=${backHref}, llmSaves=${st.llmSaves}, fbAlert=${fbAlertVisible}, fb2=${fb2Resolved}`);

    // 8. OCR + Feedback paste isolation + Notes 100 / Heatmap 500 + Memories stale race + 390px GoodQuestions & Night
    await page.goto(`${base}/ocr`);
    await page.locator('button[aria-label="反馈"]').click();
    await page.getByRole('dialog', { name: '提交反馈' }).waitFor();
    await page.evaluate(() => {
      const dt = new DataTransfer();
      dt.items.add(new File([new Uint8Array([137, 80, 78, 71])], 'modal.png', { type: 'image/png' }));
      const ev = new ClipboardEvent('paste', { clipboardData: dt, bubbles: true });
      document.querySelector('dialog[open] textarea')?.dispatchEvent(ev);
    });
    const ocrStillEmpty = (await page.getByText('选择图片后自动识别').count()) === 1;
    await page.keyboard.press('Escape');

    await page.goto(`${base}/memories?subject_id=sub-cs`);
    await page.getByRole('heading', { name: '节点_sub-cs' }).waitFor();
    let relSlowMath;
    st.holdWisdomSub1 = () => new Promise((r) => { relSlowMath = r; });
    await page.getByLabel('切换学科').selectOption('sub-math');
    for (let i = 0; i < 40 && !relSlowMath; i++) await page.waitForTimeout(25);
    await page.getByLabel('切换学科').selectOption('sub-cs');
    await page.getByRole('heading', { name: '节点_sub-cs' }).waitFor();
    relSlowMath();
    await page.waitForTimeout(80);
    const notStale = (await page.locator('main').innerText()).includes('节点_sub-cs');

    await page.goto(`${base}/notes/archive`);
    await page.getByText(/单次加载上限 100|共 120 份/).waitFor();
    await page.goto(`${base}/knowledge/heatmap`);
    await page.getByText(/前 500 个知识点/).waitFor();

    // 390px checks: Practice Good Questions single primary bottom button & Retention formula + Night no-overflow
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`${base}/practice?tab=good-questions&theme=paper`);
    await page.getByRole('heading', { name: '好题库' }).waitFor();
    const mobilePrimaryCount = await page.locator('.page-primary-mobile').count();
    await page.getByRole('button', { name: '好题库的更多操作' }).click();
    await page.getByRole('menuitem', { name: '手动扫描' }).waitFor();
    await page.goto(`${base}/practice?tab=retest&theme=night`);
    await page.getByRole('button', { name: /待复测 1 题/ }).click();
    await page.getByRole('dialog', { name: '今日复测' }).waitFor();
    const retHasKatex = (await page.locator('dialog[open] .katex').count()) > 0;
    const overflow390 = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    await page.screenshot({ path: path.join(outDir, 'practice-390-night.png') });

    check('8-ISOLATION-CAPS-390-PRIMARY', '反馈粘图不改底页、智慧库防竞态、100/500界限提示、390px好题单主按钮及复测KaTeX',
      ocrStillEmpty && notStale && mobilePrimaryCount === 1 && retHasKatex && !overflow390,
      `ocrEmpty=${ocrStillEmpty}, notStale=${notStale}, primary390=${mobilePrimaryCount}, retKatex=${retHasKatex}, overflow=${overflow390}`);

    check('9-ZERO-PAGEERRORS', '全矩阵零 pageerror', pageErrors.length === 0, pageErrors.join('; '));
    fs.writeFileSync(outJson, JSON.stringify({ passed: results.every((r) => r.passed), results }, null, 2));
    if (!results.every((r) => r.passed)) process.exitCode = 1;
  } finally {
    await browser?.close();
    await new Promise((r) => server.httpServer.close(r));
  }
})().catch((err) => { console.error(err); process.exitCode = 1; });
