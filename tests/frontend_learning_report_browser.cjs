const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require(process.argv[2] || 'playwright');
const base = process.argv[3] || 'http://127.0.0.1:8014';
const screenshot = process.argv[4] || 'tests/artifacts/report-preview.png';

(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  const errors = [];
  try {
    for (const theme of ['paper', 'sunny', 'night', 'mist', 'cartoon']) {
      const context = await browser.newContext({ viewport: { width: 1440, height: 1080 } });
      await context.addInitScript(value => localStorage.setItem('ui_theme', value), theme);
      const page = await context.newPage();
      page.on('pageerror', error => errors.push(error.message));
      const subjects = await (await page.request.get(`${base}/api/subjects`)).json();
      const subject = subjects.find(row => row.name.includes('红岩'));
      assert.ok(subject);
      await page.goto(`${base}/subjects/${subject.id}?tab=records`);
      const exportButton = page.getByRole('button', { name: '导出学习报告', exact: true });
      await exportButton.click();
      const dialog = page.getByRole('dialog');
      const preview = dialog.getByRole('region', { name: '学习报告预览' });
      await preview.getByRole('heading', { name: '概览', exact: true }).waitFor();
      const range = dialog.getByLabel('时间范围', { exact: true });
      assert.equal(await range.inputValue(), '30');
      for (const value of ['7', '365', '30']) {
        const responsePromise = page.waitForResponse(response => response.url().includes('/api/learning/report?'));
        await range.selectOption(value);
        const response = await responsePromise;
        assert.equal(response.status(), 200);
        const result = await response.json();
        await preview.getByRole('heading', { name: '概览', exact: true }).waitFor();
        assert.equal(await preview.locator('h1').innerText(), result.markdown.split('\n')[0].slice(2));
      }
      const downloadPromise = page.waitForEvent('download');
      await dialog.getByRole('button', { name: '下载 .md', exact: true }).click();
      const download = await downloadPromise;
      assert.match(download.suggestedFilename(), /学习报告_\d{4}-\d{2}-\d{2}_\d{4}-\d{2}-\d{2}\.md$/);
      const content = await fs.readFile(await download.path(), 'utf8');
      for (const heading of ['概览', '薄弱点', '学习事件时间线', '归纳师笔记', '下一步建议']) {
        assert.ok(content.includes(`## ${heading}`));
      }
      await dialog.evaluate(async element => {
        await Promise.all(element.getAnimations().map(animation => animation.finished));
      });
      if (theme === 'paper') await page.screenshot({ path: path.resolve(screenshot) });
      await page.screenshot({ path: path.resolve(`tests/artifacts/report-${theme}.png`) });
      await page.setViewportSize({ width: 390, height: 844 });
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
      assert.equal(await dialog.evaluate(element => element.scrollWidth <= element.clientWidth), true);
      assert.equal(await preview.locator('th').first().evaluate(element => getComputedStyle(element).whiteSpace), 'nowrap');
      await page.screenshot({ path: path.resolve(`tests/artifacts/report-${theme}-mobile.png`), fullPage: true });
      await page.keyboard.press('Escape');
      await dialog.waitFor({ state: 'hidden' });
      assert.equal(await exportButton.evaluate(element => element === document.activeElement), true);
      // Retry through the same panel after an API failure.
      await page.route('**/api/learning/report?*', route => route.fulfill({ status: 503, json: { detail: '报告暂时不可用，请重试。' } }));
      await exportButton.click();
      await dialog.getByRole('alert').waitFor();
      assert.equal(await dialog.getByRole('button', { name: '下载 .md', exact: true }).isDisabled(), true);
      await page.unroute('**/api/learning/report?*');
      await dialog.getByRole('button', { name: '重试', exact: true }).click();
      await preview.getByRole('heading', { name: '概览', exact: true }).waitFor();
      await context.close();
      console.log(`${theme}: report ranges, Markdown preview, Blob download, error retry, keyboard and 390px passed`);
    }
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
