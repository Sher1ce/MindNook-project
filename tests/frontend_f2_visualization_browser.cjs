// Domain: 教. Built application, mocked offline APIs; never touches port 8000.
// node tests/frontend_f2_visualization_browser.cjs <installed playwright module>
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
const { pathToFileURL } = require('node:url');
const frontend = path.resolve(__dirname, '../frontend');
const req = createRequire(path.join(frontend, 'package.json'));
const spec = require('./fixtures/f2_v1_cases.json')[0].spec;
const ref = 'sha256:' + 'a'.repeat(64);
const output = path.join(__dirname, 'artifacts/f2');
const checkpoints = [{ id: 'cp', after_paragraph: 2, prompt: '请解释计数与项值的区别', hint: '比较对象' }];
const lecture = '## 二项式方法\n\n从每个括号选择一个字母，观察组合数的来源。\n\n讲解末尾：计数与带符号项值需要分别理解。';
const extension = { visualizations: [spec], visualization_notices: [], teaching_ref: ref };
const subject = { id: 's', name: 'F2 数学', document_count: 0, created_at: '2026-11-14T00:00:00Z' };
const course = { id: 'c', subject_id: 's', title: 'F2 课程', total_lessons: 1,
  status: 'active', source_document_ids: [], created_at: '2026-11-14T00:00:00Z' };
const lesson = { id: 'l', course_id: 'c', title: '二项式方法', content_md: lecture, order_index: 1, status: 'in_progress' };

(async () => {
  fs.mkdirSync(output, { recursive: true });
  const { preview } = await import(pathToFileURL(req.resolve('vite')).href);
  const server = await preview({ root: frontend, configFile: false, preview: { host: '127.0.0.1', port: 0, strictPort: true } });
  const base = `http://127.0.0.1:${server.httpServer.address().port}`;
  let browser;
  let checks = 0;
  const ok = (value, message) => { checks++; assert.ok(value, message); };
  try {
    const { chromium } = require(process.argv[2] || 'playwright');
    browser = await chromium.launch({ headless: true, ...(process.platform === 'win32' ? { channel: 'msedge' } : {}) });
    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, serviceWorkers: 'block' });
    const page = await context.newPage();
    page.setDefaultTimeout(10000);
    const errors = [];
    const writes = [];
    let checkpointBranch = true;
    let broken = '';
    let slowDeep = false;
    page.on('pageerror', error => errors.push(error.message));
    await context.route('**/*', async route => {
      const request = route.request();
      const url = new URL(request.url());
      if (url.origin !== base) throw new Error('Browser test attempted external request');
      if (!url.pathname.startsWith('/api/')) return route.continue();
      const reply = json => route.fulfill({ json });
      if (request.method() !== 'GET') writes.push(url.pathname);
      if (url.pathname === '/api/learning/start') return reply({ subject, course, lesson,
        assistant: { subject_id: 's', persona: '', style: {}, contract: '', version: 1 },
        blocks: ['b1', 'b2'].map((id, i) => ({ id, title: `二项式方法 ${i + 1}`, order_index: i, has_teaching: true })), progress: { done: 0, total: 2 } });
      if (/\/blocks\/b[12]\/teach$/.test(url.pathname)) {
        const body = request.postDataJSON();
        if (slowDeep && (body.depth === 'deep' || body.style === 'formal_first')) await new Promise(resolve => setTimeout(resolve, 700));
        const data = { block_id: url.pathname.split('/')[4], lecture_md: lecture,
          questions: [], checkpoints: checkpointBranch ? checkpoints : [], depth: body.depth === 'auto' ? 'standard' : body.depth,
          style: body.style, cached: true, ...extension,
          teaching_ref: 'sha256:' + require('node:crypto').createHash('sha256').update(`${url.pathname}:${body.depth}:${body.style}`).digest('hex') };
        if (broken === 'missing') { delete data.visualizations; delete data.visualization_notices; delete data.teaching_ref; }
        else if (broken) data.visualizations = [{ ...spec, ...(broken === 'kind' ? { kind: 'unknown' }
          : broken === 'version' ? { schema_version: 2 } : { params: { n: true, a: 1, b: 1 }, fallback_md: 'PRIVATE_BAD_FALLBACK' }) }];
        return reply(data);
      }
      if (/\/blocks\/b[12]\/checkpoint\/answer$/.test(url.pathname)) {
        return reply({ correct: true, feedback: '项数与指数和都正确。', hint: '比较对象' });
      }
      if (url.pathname === '/api/subjects') return reply([subject]);
      if (/\/subjects\/s$/.test(url.pathname)) return reply(subject);
      if (url.pathname === '/api/learning/insights/daily') return reply({ date: '2026-11-14', weak_points: [], learned_blocks: 0, answered: 0, correct: 0, duration_minutes: 0, summary: '', suggestion: '' });
      if (url.pathname.includes('/assistant')) return reply({ subject_id: 's', persona: '', style: {}, contract: '', version: 1 });
      if (url.pathname.includes('/settings')) return reply({});
      return reply([]);
    });
    for (const theme of ['paper', 'sunny', 'night', 'mist', 'cartoon']) {
      await page.goto(`${base}/learning/s?theme=${theme}`);
      ok(await page.locator('html').getAttribute('data-theme') === theme, 'actual theme must match screenshot label');
      const expand = page.getByRole('button', { name: '展开操作示例', exact: true });
      await expand.waitFor();
      ok(await page.getByRole('region', { name: '二项式定理交互' }).count() === 0, 'starts collapsed');
      await expand.click();
      const viz = page.getByRole('region', { name: '二项式定理交互' });
      await viz.waitFor();
      const writeBaseline = writes.length;
      const n = page.getByRole('slider', { name: '调整 n', exact: true });
      await n.focus();
      await page.keyboard.press('End');
      await page.getByRole('button', { name: '选择 k=12，系数 1', exact: true }).click();
      await page.keyboard.press('Tab');
      await n.focus();
      await page.keyboard.press('Home');
      ok((await page.locator('[data-viz-params]').textContent()).includes('selected_k=0'), 'n clamps selection');
      ok((await viz.textContent()).includes('空乘积为 1'));
      await n.press('ArrowRight');
      await n.press('ArrowRight');
      await n.press('ArrowRight');
      await page.getByRole('button', { name: '逐项播放', exact: true }).click();
      await page.getByRole('button', { name: '下一项', exact: true }).click();
      await page.getByRole('button', { name: '暂停', exact: true }).click();
      ok(await page.getByRole('button', { name: '下一项', exact: true }).isDisabled());
      await page.getByRole('button', { name: '继续', exact: true }).click();
      await page.getByRole('button', { name: '预测下一项', exact: true }).click();
      for (const [label, value] of [['组合数系数', '0'], ['a 的幂次', '0'], ['b 的幂次', '0']]) await page.getByRole('textbox', { name: `预测${label}` }).fill(value);
      await page.getByRole('button', { name: '核对并揭晓', exact: true }).click();
      ok((await viz.textContent()).includes('本地预测有误'));
      for (const [label, value] of [['组合数系数', '3'], ['a 的幂次', '1'], ['b 的幂次', '2']]) await page.getByRole('textbox', { name: `预测${label}` }).fill(value);
      await page.getByRole('button', { name: '核对并揭晓', exact: true }).click();
      ok((await viz.textContent()).includes('本地预测正确'));
      await page.getByRole('button', { name: '查看这一项并继续', exact: true }).click();
      await page.getByRole('button', { name: '重置', exact: true }).click();
      await page.getByRole('slider', { name: '调整 b', exact: true }).focus();
      await page.keyboard.press('Home');
      await page.getByRole('button', { name: '选择 k=1，系数 3', exact: true }).click();
      ok((await viz.textContent()).includes('为负，负号来自'));
      for (const width of [1440, 390]) {
        await page.setViewportSize({ width, height: 1000 });
        await n.focus(); await page.keyboard.press('End');
        ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${theme} ${width} page overflows`);
        ok(await page.locator('[data-viz-host]').evaluate(el => el.scrollWidth <= el.clientWidth), `${theme} ${width} host overflows`);
        await page.evaluate(() => { document.activeElement?.blur(); window.scrollTo(0, 0); });
        await page.screenshot({ path: path.join(output, `${theme}-${width}.png`), fullPage: true });
      }
      ok(writes.length === writeBaseline, 'local interactions must send zero write requests');
      await page.getByRole('button', { name: '收起操作示例', exact: true }).click();
      await page.getByRole('button', { name: '展开操作示例', exact: true }).click();
      ok((await page.locator('[data-viz-params]').textContent()).includes('n=3，a=1，b=1，selected_k=0'), 'collapse resets run');
      ok(await page.locator('article').evaluate(el => {
        const host = el.querySelector('[data-viz-host]');
        const marker = host.previousElementSibling;
        return marker?.getAttribute('aria-hidden') === 'true' && !!el.querySelector('.markdown');
      }), 'body/checkpoints, reading marker, attachment order');
    }
    // F2-A 方案 Z：检查点作答时附件自动收起，提交/跳过后恢复展开；无作答保持默认折叠。
    await page.reload();
    await page.getByRole('button', { name: '展开操作示例', exact: true }).waitFor();
    ok(await page.getByText('作答中，附件已收起', { exact: true }).count() === 0, 'no answering keeps default collapsed state');
    await page.getByRole('button', { name: '展开操作示例', exact: true }).click();
    await page.getByRole('region', { name: '二项式定理交互' }).waitFor();
    const checkpointInput = page.getByPlaceholder('写下你的理解…');
    await checkpointInput.fill('展开式有 5 项，指数和恒为 4');
    ok(await page.getByText('作答中，附件已收起', { exact: true }).count() === 1, 'answering folds attachment');
    ok(await page.getByRole('region', { name: '二项式定理交互' }).count() === 0, 'attachment body hidden while answering');
    ok(await page.getByText('二项式展开演示', { exact: true }).count() === 1, 'attachment title stays visible while folded');
    ok(await page.getByRole('button', { name: '展开操作示例', exact: true }).count() === 0, 'no expand button while answering');
    await page.getByRole('button', { name: '提交', exact: true }).click();
    await page.getByText('作答中，附件已收起', { exact: true }).waitFor({ state: 'detached' });
    ok(await page.getByRole('region', { name: '二项式定理交互' }).count() === 1, 'attachment restores after submit');
    await page.reload();
    await page.getByRole('button', { name: '展开操作示例', exact: true }).click();
    await page.getByRole('region', { name: '二项式定理交互' }).waitFor();
    await page.getByPlaceholder('写下你的理解…').fill('先跳过着');
    await page.getByRole('button', { name: '跳过', exact: true }).click();
    await page.getByText('作答中，附件已收起', { exact: true }).waitFor({ state: 'detached' });
    ok(await page.getByRole('region', { name: '二项式定理交互' }).count() === 1, 'attachment restores after skip');
    checkpointBranch = false;
    await page.reload();
    await page.getByRole('button', { name: '展开操作示例', exact: true }).click();
    ok((await page.locator('article').textContent()).includes('讲解末尾'));
    for (broken of ['kind', 'version', 'params', 'missing']) {
      await page.reload();
      await page.getByText('讲解末尾：计数与带符号项值需要分别理解。', { exact: true }).waitFor();
      ok((await page.locator('article').textContent()).includes('讲解末尾'));
      if (broken !== 'missing') ok(await page.getByText('交互暂不可用，以下为文字说明', { exact: true }).count() === 1);
      else ok(await page.getByText('交互暂不可用，以下为文字说明', { exact: true }).count() === 0);
      ok(!(await page.locator('article').textContent()).includes('PRIVATE_BAD_FALLBACK'));
    }
    broken = ''; slowDeep = true;
    await page.reload();
    await page.getByRole('button', { name: '展开操作示例', exact: true }).waitFor();
    await page.getByText('深入', { exact: true }).click();
    await page.getByText('标准', { exact: true }).click();
    await page.waitForTimeout(900);
    await page.getByRole('button', { name: '展开操作示例', exact: true }).click();
    ok((await page.locator('[data-viz-params]').textContent()).includes('n=3'));
    ok(await page.getByRole('radio', { name: '标准', exact: true }).isChecked(), 'last requested depth wins');
    const styleControl = page.getByRole('combobox', { name: '没听懂？换个讲法' });
    await styleControl.selectOption('formal_first');
    await styleControl.selectOption('default');
    await page.waitForTimeout(900);
    ok(await styleControl.inputValue() === 'default', 'last requested style wins');
    await page.getByRole('button', { name: '展开操作示例', exact: true }).click();
    ok((await page.locator('[data-viz-params]').textContent()).includes('selected_k=0'));
    ok(errors.length === 0, errors.join('\n'));

    // Separate test-only rendered page injects a throwing child; production registry stays static.
    const harness = req('esbuild').buildSync({ stdin: { loader: 'tsx', resolveDir: path.join(frontend, 'src'), contents: `
      import React from 'react'; import {createRoot} from 'react-dom/client';
      import {VisualizationErrorBoundary, VisualizationHost} from './components/visualization/VisualizationHost';
      function Throw(){throw new Error('F2 expected renderer failure');}
      const spec=${JSON.stringify(spec)};
      window.events=[];
      createRoot(document.getElementById('root')).render(<><p>BODY_SURVIVES</p><VisualizationErrorBoundary fallback={spec.fallback_md}><Throw/></VisualizationErrorBoundary>
      <VisualizationHost blockId="b" extension={${JSON.stringify(extension)}} onEvent={e=>window.events.push(e)}/></>);`
    }, bundle: true, write: false, format: 'iife', platform: 'browser', jsx: 'automatic' }).outputFiles[0].text;
    const css = fs.readdirSync(path.join(frontend, 'dist/assets')).filter(name => name.endsWith('.css'));
    await page.route('**/__f2_test', route => route.fulfill({ contentType: 'text/html', body: `<!doctype html><html><head>${css.map(name => `<link rel="stylesheet" href="/assets/${name}">`).join('')}</head><body><main id="root"></main><script src="/__f2_test.js"></script></body></html>` }));
    await page.route('**/__f2_test.js', route => route.fulfill({ contentType: 'text/javascript', body: harness }));
    await page.goto(`${base}/__f2_test`);
    await page.getByText('交互暂不可用，以下为文字说明', { exact: true }).waitFor();
    ok(await page.getByText('BODY_SURVIVES', { exact: true }).count() === 1);
    ok(await page.getByText(spec.fallback_md, { exact: true }).count() === 1);
    await page.getByRole('button', { name: '展开操作示例', exact: true }).click();
    await page.getByRole('slider', { name: '调整 n', exact: true }).press('ArrowRight');
    await page.getByRole('button', { name: '选择 k=1，系数 4', exact: true }).click();
    await page.getByRole('button', { name: '重置', exact: true }).click();
    const events = await page.evaluate(() => window.events);
    ok(events.length === 3);
    ok(events.every((e, i) => e.seq === i + 1 && e.protocol_version === 1 && e.teaching_ref === ref && e.visualization_id === spec.id && e.elapsed_ms >= 0));
    ok(events.every(e => e.run_id === events[0].run_id));
    await page.getByRole('button', { name: '收起操作示例', exact: true }).click();
    await page.getByRole('button', { name: '展开操作示例', exact: true }).click();
    await page.getByRole('button', { name: '重置', exact: true }).click();
    ok((await page.evaluate(() => window.events.at(-1))).run_id !== events[0].run_id);
    const unexpectedErrors = errors.filter(message => message !== 'F2 expected renderer failure');
    ok(unexpectedErrors.length === 0, unexpectedErrors.join('\n'));
    fs.writeFileSync(path.join(output, 'result.json'), JSON.stringify({ checks, themes: 5, widths: [1440, 390],
      unexpectedErrors, expectedFaults: errors.length - unexpectedErrors.length,
      liveDatabase: false, realDevice: false }, null, 2));
    console.log(`F2 browser PASS: ${checks} checks; five themes, 1440/390; offline production page + injected fault`);
    await context.close();
  } finally { if (browser) await browser.close(); await new Promise(resolve => server.httpServer.close(resolve)); }
})().catch(error => { console.error(error); process.exitCode = 1; });
