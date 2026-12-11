const assert = require('node:assert/strict');
const { createRequire } = require('node:module');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { chromium } = require(process.argv[2] || 'playwright');

const frontend = path.resolve(__dirname, '../frontend');
const resolveFrontend = createRequire(path.join(frontend, 'package.json')).resolve;
const counts = { '没接触过': 3, '见过': 0, '能跟做': 0, '能独立做': 0, '熟练稳定': 0, '能讲明白': 0 };
const names = ['传输层协议', '应用层架构', '交换机工作原理'];
const points = names.map((name, index) => ({
  id: `point-${index}`, name, subject_id: 'net', subject_name: '计算机网络',
  summary: '独立学习知识点', detail: '', mastery: 45, importance: 3,
  understanding_status: '没接触过', evidence_count: 0, wrong_count: 0,
  document_ids: [], chapter_ids: ['chapter-net'], questions: [], documents: [],
  grouped_records: index ? [] : [
    { id: 'point-0', name }, { id: 'point-alias', name: '传输层协议！' },
  ],
}));

async function main() {
  const { preview } = await import(pathToFileURL(resolveFrontend('vite')).href);
  const server = await preview({ root: frontend, configFile: false, preview: { host: '127.0.0.1', port: 0 } });
  let browser;
  try {
    browser = await chromium.launch({ channel: 'msedge', headless: true });
    const page = await browser.newPage({ viewport: { width: 390, height: 844 }, serviceWorkers: 'block' });
    await page.addInitScript(() => localStorage.setItem('onboarding_done', 'true'));
    const base = `http://127.0.0.1:${server.httpServer.address().port}`;
    const errors = [];
    const selectedBatches = [];
    let failOnce = true;
    page.on('pageerror', error => errors.push(error.message));
    await page.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.origin !== base) return route.abort();
      if (!url.pathname.startsWith('/api/')) return route.continue();
      const reply = (json, status = 200) => route.fulfill({ status, json });
      if (url.pathname === '/api/auth/status') return reply({ auth_enabled: false });
      if (url.pathname === '/api/health') return reply({ status: 'ok', version: '3.9' });
      if (url.pathname === '/api/mastery/overview') return reply({
        subjects: [{ subject_id: 'net', subject_name: '计算机网络', total: points.length,
          counts: { ...counts, '没接触过': points.length }, ratios: {}, mastered: 0, changed_recently: 0 }],
        summary: { total: points.length, mastered: 0, changed_recently: 0, pending_learn: points.length },
      });
      if (url.pathname === '/api/mastery/weak') return reply({ groups: [], pending_learn_count: points.length });
      if (url.pathname.includes('/chapters')) return reply([{ id: 'chapter-net', name: '网络分层' }]);
      if (url.pathname === '/api/knowledge-points/batch-delete') {
        const { ids } = route.request().postDataJSON();
        selectedBatches.push(ids);
        if (failOnce) {
          failOnce = false;
          return reply({ detail: '测试删除失败，请重试' }, 500);
        }
        for (let index = points.length - 1; index >= 0; index--) {
          if (ids.includes(points[index].id)) points.splice(index, 1);
        }
        return reply({ ok: true });
      }
      if (url.pathname === '/api/knowledge-points') return reply(url.searchParams.get('subject_id') === 'none' ? [] : points);
      const point = points.find(item => url.pathname === `/api/knowledge-points/${item.id}`);
      if (point) return reply(point);
      return reply([]);
    });

    await page.goto(`${base}/knowledge/heatmap`);
    await page.getByRole('link', { name: '管理计算机网络知识点' }).click();
    await page.getByRole('heading', { name: /网络分层/ }).waitFor();
    await page.getByRole('button', { name: names[0], exact: true }).click();
    const detail = page.getByRole('dialog', { name: names[0], exact: true });
    assert.equal(await detail.getByText(/掌握度 45/).count(), 0);
    await detail.getByRole('button', { name: '删除知识点' }).click();
    const confirm = page.getByRole('dialog', { name: '删除知识点' });
    await confirm.getByText('传输层协议！', { exact: true }).waitFor();
    await confirm.getByRole('button', { name: '取消', exact: true }).click();
    assert.deepEqual(selectedBatches, []);
    await detail.getByRole('button', { name: '删除知识点' }).click();
    await confirm.getByRole('button', { name: '确认删除' }).click();
    await confirm.getByRole('alert').waitFor();
    await confirm.getByRole('button', { name: '确认删除' }).click();
    await detail.waitFor({ state: 'hidden' });
    await page.getByRole('button', { name: names[0], exact: true }).waitFor({ state: 'hidden' });
    assert.equal(await page.evaluate(() => document.body.style.overflow), '');

    await page.getByLabel('全选本页').check();
    await page.getByRole('button', { name: '删除所选' }).click();
    await page.getByRole('dialog', { name: '删除所选知识点' }).getByRole('button', { name: '确认删除' }).click();
    await page.getByText('还没有知识点', { exact: true }).waitFor();
    assert.deepEqual(selectedBatches, [['point-0', 'point-alias'], ['point-0', 'point-alias'], ['point-1', 'point-2']]);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    assert.deepEqual(errors, []);
    console.log('Knowledge management passed: map navigation, single and bulk deletion, cancel, retry and 390px.');
  } finally {
    await browser?.close();
    await new Promise(resolve => server.httpServer.close(resolve));
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
