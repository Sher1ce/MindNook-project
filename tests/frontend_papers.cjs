const assert = require('node:assert/strict');
const os = require('node:os');
const path = require('node:path');
const Module = require('node:module');
const frontend = path.resolve(__dirname, '../frontend');
const frontendRequire = Module.createRequire(path.join(frontend, 'package.json'));

const paper = {
  id: 'analysis-1', document_id: 'pdf-1', title: '论文实验阅读',
  source_url: 'https://papers.example/original.pdf', subject_id: 'subject-1',
  warnings: ['本次基于提取的正文进行解读。'], quiz_id: null, created_at: '2026-11-08T00:00:00Z',
  analysis: {
    research_question: '研究参数如何影响预测结果。', methods: '通过控制变量进行对照实验。',
    data_and_experiments: '使用公开数据集并与两个基线对照。', main_findings: ['特定条件下误差降低。'],
    limitations: ['样本规模有限。'], reproducibility: ['固定随机种子并公开代码。'],
    glossary: [{ term: '基线', explanation: '用于比较效果的参照方法。' }],
    key_formulas: [{ formula: 'E=\\frac{1}{n}\\sum_i e_i', explanation: '计算平均误差。', variables: 'n 为样本数，e_i 为误差。' }],
  },
};

async function unit() {
  const { buildSync } = frontendRequire('esbuild');
  const built = buildSync({
    stdin: { contents: 'export * from "./utils/papers"; export { api, paperRequest } from "./api/client";',
      resolveDir: path.join(frontend, 'src'), loader: 'ts' },
    bundle: true, write: false, platform: 'node', format: 'cjs',
  });
  const compiled = new Module(path.join(frontend, 'papers-test.cjs'), module);
  compiled.filename = path.join(frontend, 'papers-test.cjs');
  compiled.paths = Module._nodeModulePaths(frontend);
  compiled._compile(built.outputFiles[0].text, compiled.filename);
  const { paperNote, paperSections, paperSourceLink, api, paperRequest } = compiled.exports;
  const note = paperNote(paper);
  for (const [, title] of paperSections) assert.ok(note.includes(`## ${title}`));
  for (const text of [paper.source_url, '## 术语表', '基线', '## 关键公式解释', paper.analysis.key_formulas[0].formula, ...paper.warnings]) {
    assert.ok(note.includes(text), text);
  }
  assert.ok(note.includes('$$\nE='));
  const empty = paperNote({ ...paper, analysis: { ...paper.analysis, glossary: [], key_formulas: [] } });
  assert.ok(empty.includes('原文未提供可提取的关键公式。'));
  for (const url of ['javascript:alert(1)', '//evil.example', 'data:text/html,evil', '/other']) {
    assert.equal(paperSourceLink(url), undefined);
  }
  assert.equal(paperSourceLink('/api/documents/pdf-1/raw'), '/api/documents/pdf-1/raw');
  const requests = [];
  global.fetch = async (url, init) => {
    requests.push([url, init]);
    return new Response(JSON.stringify(url.endsWith('/text') ? { status: 'ready' } : paper));
  };
  await api.analyzePaper({ document_id: 'pdf-1' });
  await api.analyzePaper({ url: paper.source_url });
  await api.paperChecks('analysis-1', 5, true);
  await api.text('笔记', note, ['论文分析'], 'subject-1', { source_url: paper.source_url });
  assert.equal(requests[0][0], '/api/papers/analyze');
  assert.deepEqual(JSON.parse(requests[2][1].body), { count: 5, save_as_quiz: true });
  assert.equal(JSON.parse(requests[3][1].body).source_url, paper.source_url);
  const originalTimer = global.setTimeout;
  global.setTimeout = callback => originalTimer(callback, 1);
  global.fetch = async (url, { signal }) => new Promise((resolve, reject) => {
    signal.addEventListener('abort', () => reject(new Error('aborted')), { once: true });
  });
  try {
    await assert.rejects(paperRequest('/papers/analyze', {}), error => error.status === 408 && error.message.includes('超时'));
  } finally { global.setTimeout = originalTimer; }
}

// Run against the dev server or production preview with a Playwright module path.
async function browserCheck() {
  const { chromium } = require(process.argv[2]);
  const browser = await chromium.launch({ headless: true, ...(process.platform === 'win32' ? { channel: 'msedge' } : {}) });
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(10000);
    const errors = [];
    page.on('pageerror', error => { errors.push(error.message); console.error(error.message); });
    let analyses = 0, savedNote = null, generated = null, savedQuiz = null;
    let failAnalyze = true, failQuestions = true, failNote = true;
    const documents = ['pdf', 'url', 'text'].map((kind, i) => ({
      id: `${kind}-1`, title: `${kind} 学习资料`, source_type: kind, source_url: null, tags: [],
      status: 'ready', chunk_count: 3, char_count: 600, created_at: paper.created_at,
      subject_id: null, subject_name: null, raw_available: kind === 'pdf',
    }));
    await page.route('**/api/**', async route => {
      const request = route.request();
      const url = new URL(request.url());
      const endpoint = url.pathname;
      if (!endpoint.startsWith('/api/')) return route.continue();
      const reply = json => route.fulfill({ json });
      const fail = detail => route.fulfill({ status: 504, json: { detail } });
      if (endpoint === '/api/papers/analyze') {
        analyses++;
        if (failAnalyze) return fail('论文处理超时，请稍后重试，或先上传 PDF 后再分析');
        return reply(paper);
      }
      if (endpoint === '/api/papers/analysis-1') return reply({ ...paper, quiz_id: savedQuiz?.id ?? null });
      if (endpoint === '/api/papers/analysis-2') return reply({ ...paper, id: 'analysis-2', title: '另一篇论文', quiz_id: null });
      if (endpoint === '/api/papers/analysis-1/questions') {
        if (failQuestions) return fail('检查题生成失败，请稍后重试');
        const body = request.postDataJSON();
        generated ??= Array.from({ length: body.count }, (_, i) => ({ type: 'single_choice', stem: `检查论文结论依据 ${i + 1}`,
          options: [{ key: 'A', text: '基于实验' }, { key: 'B', text: '凭空推测' }], answer: 'A',
          explanation: '结论应与实验对应。', source_document_id: 'pdf-1', source_quote: '原文实验依据。' }));
        if (body.save_as_quiz) savedQuiz = { id: 'paper-quiz', title: '论文读懂检查', created_at: paper.created_at,
          questions: generated.map((item, i) => ({ ...item, id: `q-${i}`, ordinal: i + 1 })), last_attempt: null };
        return reply({ questions: generated, quiz: savedQuiz });
      }
      if (endpoint === '/api/documents/text') {
        if (failNote) return fail('笔记保存失败，请重试');
        savedNote = request.postDataJSON();
        return reply({ id: 'note-1', status: 'ready' });
      }
      if (endpoint === '/api/quizzes/paper-quiz') return reply(savedQuiz);
      if (endpoint === '/api/quizzes/paper-quiz/submit') return reply({ quiz_id: 'paper-quiz', score: 100,
        correct_count: 3, total: 3, results: [] });
      if (endpoint === '/api/subjects') return reply([{ id: 'subject-1', name: '研究方法', document_count: 0 }]);
      if (endpoint === '/api/documents') return reply(documents);
      if (endpoint === '/api/stats') return reply({ documents: 3, chunks: 9, review_due: 0 });
      if (endpoint === '/api/today') return reply({ total: 0, estimated_minutes: 0, completed: false,
        reviews: { count: 0, items: [] }, words: { count: 0, items: [] }, knowledge_points: { count: 0, items: [] } });
      return reply([]);
    });
    const base = process.argv[3] || 'http://127.0.0.1:5188';
    await page.goto(`${base}/library`);
    const links = page.getByRole('link', { name: '论文分析', exact: true });
    try { await links.first().waitFor(); }
    catch (error) { console.error(await page.locator('body').innerText()); throw error; }
    assert.equal(await links.count(), 2);
    await links.first().click();
    await page.getByRole('button', { name: '重试分析' }).waitFor();
    assert.equal(analyses, 1, 'StrictMode must not duplicate analysis');
    failAnalyze = false;
    await page.getByRole('button', { name: '重试分析' }).click();
    await page.getByRole('heading', { name: '研究问题', exact: true }).waitFor();
    assert.equal(analyses, 2);
    for (const name of ['方法', '数据与实验', '主要结论', '局限性', '可复现要点', '术语表', '关键公式解释']) {
      assert.equal(await page.getByRole('heading', { name, exact: true }).count(), 1);
    }
    assert.equal(await page.locator('.katex-display').count(), 1);
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 900 });
      await page.waitForTimeout(400);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      await page.screenshot({ path: path.join(os.tmpdir(), `study-papers-${width}.png`), fullPage: true });
    }
    await page.getByLabel('检查题数量').selectOption('3');
    await page.getByRole('button', { name: '生成检查题', exact: true }).click();
    await page.getByText('检查题生成失败，请稍后重试', { exact: true }).waitFor();
    failQuestions = false;
    await page.getByRole('button', { name: '生成检查题', exact: true }).click();
    await page.getByRole('button', { name: '保存为一次自测' }).waitFor();
    assert.equal(await page.locator('#checks details').count(), 3);
    await page.locator('#checks summary').first().click();
    await page.getByText('参考答案：A', { exact: true }).first().waitFor();
    await page.getByRole('button', { name: '保存为一次自测' }).click();
    await page.getByRole('link', { name: '进入自测' }).waitFor();
    await page.getByRole('button', { name: '保存笔记', exact: true }).click();
    await page.getByText('笔记保存失败，请重试', { exact: true }).waitFor();
    failNote = false;
    await page.getByRole('button', { name: '保存笔记', exact: true }).click();
    await page.getByRole('button', { name: '笔记已保存' }).waitFor();
    assert.deepEqual(savedNote.tags, ['论文分析']);
    assert.equal(savedNote.source_url, paper.source_url);
    assert.equal(savedNote.subject_id, 'subject-1');
    for (const text of ['研究问题', '数据与实验', '术语表', '关键公式解释', paper.source_url]) {
      assert.ok(savedNote.text.includes(text));
    }
    await page.getByRole('link', { name: '进入自测' }).click();
    await page.getByRole('heading', { name: '1. 检查论文结论依据 1', exact: true }).waitFor();
    const choices = page.getByRole('radio', { name: 'A. 基于实验', exact: true });
    for (let i = 0; i < 3; i++) await choices.nth(i).check();
    await page.getByRole('button', { name: '提交答案', exact: true }).click();
    await page.getByText('本次自测得分', { exact: true }).waitFor();
    await page.goto(`${base}/papers?analysis=analysis-2`);
    await page.getByRole('button', { name: '保存笔记', exact: true }).waitFor();
    assert.equal(await page.getByRole('link', { name: '进入自测' }).count(), 0);
    assert.deepEqual(errors, []);
  } finally { await browser.close(); }
}

(process.argv[2] ? browserCheck() : unit())
  .then(() => console.log('Paper frontend checks passed.'))
  .catch(error => { console.error(error); process.exitCode = 1; });
