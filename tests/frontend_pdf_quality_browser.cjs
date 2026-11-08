// node tests/frontend_pdf_quality_browser.cjs <playwright module>
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
const { pathToFileURL } = require('node:url');
const root = path.resolve(__dirname, '../frontend');
const req = createRequire(path.join(root, 'package.json'));

(async () => {
  const { preview } = await import(pathToFileURL(req.resolve('vite')).href);
  const server = await preview({ root, configFile: false, preview: { host: '127.0.0.1', port: 0, strictPort: true } });
  const { chromium } = require(process.argv[2] || 'playwright');
  const browser = await chromium.launch({ headless: true, ...(process.platform === 'win32' ? { channel: 'msedge' } : {}) });
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  page.setDefaultTimeout(15000);
  const errors = []; page.on('pageerror', error => errors.push(error.message));
  let reject = true, requests = 0;
  const doc = { id: 'math', title: '习题1.3–1.5答案', filename: 'answers.pdf', source_type: 'pdf', source_url: null,
    tags: ['习题答案'], status: 'ready', chunk_count: 7, char_count: 3000, summary_status: 'none',
    created_at: '2026-11-08T00:00:00Z', error: null, warnings: ['p.1：解析质量警告：可能缺失数学符号 √，需图像核对', 'p.2：OCR 兜底：补齐 2 个区域；数学公式仍需核对原 PDF'] };
  await page.route('**/api/**', async route => {
    const endpoint = new URL(route.request().url()).pathname;
    if (endpoint === '/api/documents/math/reparse') {
      requests++;
      if (reject) return route.fulfill({ status: 422, json: { detail: '解析失败；原有片段已保留' } });
      doc.warnings = ['p.2：OCR 兜底：补齐 2 个区域；数学公式仍需核对原 PDF'];
      doc.chunk_count = 8;
      return route.fulfill({ json: doc });
    }
    if (endpoint === '/api/documents') return route.fulfill({ json: [doc] });
    if (endpoint === '/api/stats') return route.fulfill({ json: { documents: 1, chunks: 7, quizzes: 0, review_due: 0, cards: 0, subjects: 0 } });
    if (endpoint === '/api/words/stats') return route.fulfill({ json: { total: 0, due_today: 0 } });
    return route.fulfill({ json: [] });
  });
  try {
    await page.goto(`http://127.0.0.1:${server.httpServer.address().port}/library`);
    const summary = page.getByText('解析质量警告（2）', { exact: true });
    await summary.click();
    await page.getByText(/可能缺失数学符号 √/).waitFor();
    await page.getByRole('button', { name: '重新解析 习题1.3–1.5答案', exact: true }).click();
    await page.getByRole('alert').filter({ hasText: '原有片段已保留' }).waitFor();
    await page.getByText('7 个片段', { exact: true }).waitFor();
    assert.equal(requests, 1);
    const dir = path.join(__dirname, 'artifacts/t38'); fs.mkdirSync(dir, { recursive: true });
    await page.screenshot({ path: path.join(dir, 'library-desktop.png'), fullPage: true });
    await page.setViewportSize({ width: 390, height: 844 });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    await page.screenshot({ path: path.join(dir, 'library-mobile.png'), fullPage: true });
    reject = false;
    await page.getByRole('button', { name: '重新解析 习题1.3–1.5答案', exact: true }).click();
    await page.getByText('8 个片段', { exact: true }).waitFor();
    await page.getByText('解析质量警告（1）', { exact: true }).waitFor();
    assert.equal(requests, 2); assert.deepEqual(errors, []);
    console.log('T38 browser: desktop/mobile warnings, failure retention, successful refresh, no overflow or JS errors.');
  } finally { await browser.close(); await new Promise(resolve => server.httpServer.close(resolve)); }
})().catch(error => { console.error(error); process.exitCode = 1; });
