// Optional browser acceptance. Pass the design-taste skill's scripts/lib/cdp.mjs path.
const assert = require('node:assert/strict');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { createRequire } = require('node:module');
const root = path.resolve(__dirname, '../frontend');
const req = createRequire(path.join(root, 'package.json'));

(async () => {
  const { Browser, sleep } = await import(pathToFileURL(process.argv[2]).href);
  const { preview } = await import(pathToFileURL(req.resolve('vite')).href);
  const server = await preview({ root, configFile: false,
    build: { outDir: path.resolve(__dirname, 'artifacts/good-questions-build') },
    preview: { host: '127.0.0.1', port: 0, strictPort: true } });
  const base = `http://127.0.0.1:${server.httpServer.address().port}`;
  let browser;
  try {
    browser = await Browser.launch();
    const page = await browser.newPage({ width: 1440, height: 1000, reducedMotion: true });
    await page.send('Page.addScriptToEvaluateOnNewDocument', { source: `
      const categories = ['classic', 'comprehensive', 'trap'];
      const stems = ['求函数 f(x)=x^2 的导数，并说明求导公式的适用条件',
        '结合中值定理和导数，判断函数在给定区间的单调性',
        '使用洛必达法则计算极限前，需要核验哪些条件？'];
      let entries = categories.map((category, index) => ({ id: String(index), question_id: 'q' + index,
        quiz_id: 'original', subject_id: index === 2 ? 'physics' : 'math', knowledge_point_id: 'kp' + index,
        category, reason: '答案与考点核验通过，解析质量0.92。独立推导与验算一致。覆盖增益100%，有效样本不足5，错误率未参与评分。',
        score: 0.7, version: 'good-questions-v1', status: 'suggested', stem: stems[index], created_at: '2026-11-09' }));
      window.failGoodList = false;
      window.failScan = false;
      window.fetch = async function(input, init = {}) {
        const url = new URL(input, location.origin);
        const endpoint = url.pathname;
        if (endpoint === '/api/health') return Response.json({ status: 'ok', version: 'Beta 1.10' });
        if (endpoint === '/api/subjects') return Response.json([
          { id: 'math', name: '数学', color: '#1d4ed8', icon: '', created_at: '2026-11-09' },
          { id: 'physics', name: '物理', color: '#15803d', icon: '', created_at: '2026-11-09' }]);
        if (endpoint === '/api/good-questions') {
          if (window.failGoodList) return Response.json({ detail: '好题库加载失败，请重试' }, { status: 503 });
          return Response.json(entries.filter(row => row.status !== 'rejected'
            && (!url.searchParams.get('category') || row.category === url.searchParams.get('category'))
            && (!url.searchParams.get('subject_id') || row.subject_id === url.searchParams.get('subject_id'))));
        }
        if (endpoint === '/api/good-questions/scan') {
          if (window.failScan) return Response.json({ detail: '扫描失败，请重试' }, { status: 503 });
          return Response.json({ scanned: 3, suggested: 0, version: 'good-questions-v1',
            decisions: [{ question_id: 'q0', outcome: 'skipped', reason: '已在好题库' }] });
        }
        if (/good-questions\\/[^/]+\\/(accept|reject)$/.test(endpoint)) {
          const id = endpoint.split('/').at(-2);
          const row = entries.find(item => item.id === id);
          row.status = endpoint.endsWith('accept') ? 'accepted' : 'rejected';
          return Response.json(row);
        }
        if (endpoint === '/api/quizzes/original') return Response.json({ id: 'original', title: '数学自测', created_at: '2026-11-09',
          questions: entries.map((row, index) => ({ id: row.question_id, ordinal: index + 1, type: 'calculation', stem: row.stem, options: [] })),
          last_attempt: null });
        return Response.json([]);
      };
    ` });
    const waitFor = async expression => {
      for (let attempt = 0; attempt < 100; attempt++) {
        if (await page.eval(expression)) return;
        await sleep(50);
      }
      throw new Error(`Timed out waiting for ${expression}\n${await page.eval("document.querySelector('main').innerText")}\n${JSON.stringify(page.consoleErrors)}`);
    };
    const click = async label => {
      const found = await page.eval(text => {
        const button = [...document.querySelectorAll('main button')].find(node => node.textContent.trim() === text);
        if (!button || button.disabled) return false;
        button.click(); return true;
      }, label);
      assert.equal(found, true, `Missing or disabled button ${label}`);
    };
    await page.goto(`${base}/good-questions`);
    await waitFor("document.querySelectorAll('main article').length === 3");
    assert.equal(await page.eval("!!document.querySelector('aside a[href=\"/good-questions\"]')"), true);
    await page.screenshot({ path: path.resolve(__dirname, 'artifacts/good-questions-desktop.png'), format: 'png', fullPage: true });
    await click('综合题');
    await waitFor("document.querySelectorAll('main article').length === 1 && document.querySelector('main article').textContent.includes('中值定理')");
    await click('采纳');
    await waitFor("document.querySelector('main article').textContent.includes('已采纳')");
    await click('否决');
    await waitFor("document.querySelector('main').textContent.includes('当前分类暂无好题')");
    await click('全部');
    await waitFor("document.querySelectorAll('main article').length === 2");
    await page.eval(() => {
      const select = document.querySelector('select[aria-label="好题学科"]');
      select.value = 'physics'; select.dispatchEvent(new Event('change', { bubbles: true }));
    });
    await waitFor("document.querySelectorAll('main article').length === 1 && document.querySelector('main article').textContent.includes('洛必达')");
    await page.eval("document.querySelectorAll('button[aria-label=\"关闭提示\"]').forEach(button => button.click())");
    await page.setViewport({ width: 390, height: 844, mobile: true });
    assert.equal(await page.eval("document.documentElement.scrollWidth <= innerWidth"), true);
    await page.screenshot({ path: path.resolve(__dirname, 'artifacts/good-questions-mobile.png'), format: 'png' });
    await click('手动扫描');
    await waitFor("document.querySelector('main').textContent.includes('已扫描 3 题')");
    await page.eval("window.failScan = true");
    await click('手动扫描');
    await waitFor("[...document.querySelectorAll('main [role=alert]')].some(node => node.textContent.includes('扫描失败'))");
    await page.eval("window.failScan = false; window.failGoodList = true");
    await click('重新加载');
    await waitFor("[...document.querySelectorAll('main [role=alert]')].some(node => node.textContent.includes('加载失败'))");
    await page.eval("window.failGoodList = false");
    await click('重新加载');
    await waitFor("document.querySelectorAll('main article').length === 1");
    await page.eval("document.querySelector('main article a').click()");
    await waitFor("location.pathname === '/quiz' && location.search.includes('question=q2') && !!document.getElementById('question-q2')");
    assert.equal(await page.eval(() => {
      const rect = document.getElementById('question-q2').getBoundingClientRect();
      return rect.top < innerHeight && rect.bottom > 0;
    }), true);
    assert.deepEqual(page.consoleErrors, []);
    console.log('Good questions browser acceptance passed at 1440px and 390px');
  } finally {
    if (browser) await browser.close();
    await new Promise(resolve => server.httpServer.close(resolve));
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
