// Browser acceptance check. Pass a Playwright module path and preview URL if needed.
const assert = require('node:assert/strict');
const os = require('node:os');
const path = require('node:path');
const { chromium } = require(process.argv[2] || 'playwright');

(async () => {
  const browser = await chromium.launch({ ...(process.platform === 'win32' ? { channel: 'msedge' } : {}), headless: true });
  try {
    const page = await browser.newPage();
    let stored = { goal: '期末', level: '未设置', preference: '先思路', daily_minutes: 30 };
    let failSave = false;
    let failLoad = true;
    await page.route('**/api/**', async (route) => {
      const url = new URL(route.request().url());
      if (url.pathname === '/api/profile') {
        if (route.request().method() === 'PUT') {
          if (failSave) return route.fulfill({ status: 503, json: { detail: '失败' } });
          stored = route.request().postDataJSON();
        } else if (failLoad) {
          return route.fulfill({ status: 503, json: { detail: '失败' } });
        }
        return route.fulfill({ json: stored });
      }
      if (url.pathname === '/api/health') return route.fulfill({ json: {
        status: 'ok', version: 'test', llm: { configured: false },
        embeddings: { mode: 'fts', model: 'test' }, search: { tavily_configured: false },
      } });
      return route.fulfill({ json: [] });
    });
    await page.goto(`${process.argv[3] || 'http://127.0.0.1:5187'}/settings`);
    await page.getByText('档案加载失败，请重试。').waitFor();
    failLoad = false;
    await page.getByRole('button', { name: '重新加载档案' }).click();
    await page.getByLabel('当前水平').fill('基础薄弱');
    await page.getByRole('combobox', { name: /^学习目标/ }).selectOption('考研');
    await page.getByLabel('讲解偏好').selectOption('直接答案');
    await page.getByLabel('每日可用分钟').fill('0');
    assert.equal(await page.getByRole('button', { name: '保存档案' }).isDisabled(), true);
    await page.getByLabel('每日可用分钟').fill('45');
    failSave = true;
    await page.getByRole('button', { name: '保存档案' }).click();
    await page.getByText('保存失败，修改已保留，请重试。').waitFor();
    assert.equal(await page.getByLabel('当前水平').inputValue(), '基础薄弱');
    failSave = false;
    await page.getByRole('button', { name: '保存档案' }).click();
    await page.getByText('已保存，下次提问即生效').waitFor();
    assert.deepEqual(stored, { goal: '考研', level: '基础薄弱', preference: '直接答案', daily_minutes: 45 });
    await page.reload();
    await page.getByLabel('当前水平').waitFor();
    assert.equal(await page.getByLabel('当前水平').inputValue(), '基础薄弱');
    for (const width of [1280, 390]) {
      await page.setViewportSize({ width, height: 900 });
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
      await page.screenshot({ path: path.join(os.tmpdir(), `study-profile-${width}.png`), fullPage: true });
    }
    console.log('Profile browser checks passed: retry, edit, validate, save, reload, desktop/mobile layout.');
  } finally {
    await browser.close();
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
