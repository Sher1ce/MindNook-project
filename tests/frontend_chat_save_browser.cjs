const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require(process.argv[2] || 'playwright');
const base = process.argv[3] || 'http://127.0.0.1:8013';

(async () => {
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  const errors = [];
  try {
    for (const theme of ['paper', 'sunny', 'night', 'mist', 'cartoon']) {
      const context = await browser.newContext({ viewport: { width: 1440, height: 1080 } });
      await context.addInitScript(value => localStorage.setItem('ui_theme', value), theme);
      const page = await context.newPage();
      page.on('pageerror', error => errors.push(error.message));
      const sessionId = `chat-save-${theme}`;
      await page.goto(`${base}/chat?session=${sessionId}`);
      const answer = page.locator(`#chat-message-chat-answer-${theme}`);
      const note = answer.getByRole('button', { name: '存为笔记', exact: true });
      await note.waitFor();
      // Hover reveals both controls, and focus alone also reveals them.
      await page.mouse.move(0, 0);
      assert.equal(await answer.locator('.chat-save-actions').evaluate(el => getComputedStyle(el).opacity), '0');
      await note.focus();
      assert.equal(await answer.locator('.chat-save-actions').evaluate(el => getComputedStyle(el).opacity), '1');
      await note.evaluate(element => element.blur());
      await answer.hover();
      if (theme === 'paper') await page.screenshot({ path: path.resolve('docs/audit/chat-save-note.png'), fullPage: true });
      await page.screenshot({ path: path.resolve(`tests/artifacts/chat-save-${theme}.png`), fullPage: true });
      await note.click();
      await page.getByText('已存入学习档案', { exact: true }).first().waitFor();
      assert.equal(await answer.getByRole('button', { name: '存为笔记：已保存' }).isDisabled(), true);
      await answer.getByRole('button', { name: '存入知识点', exact: true }).click();
      const dialog = page.getByRole('dialog');
      const subject = dialog.getByLabel('学科', { exact: true });
      await page.waitForFunction(() => document.querySelector('dialog select')?.options.length > 1);
      assert.equal(await subject.inputValue(), 'chat-save-subject');
      assert.ok((await dialog.getByLabel('名称', { exact: true }).inputValue()).length <= 20);
      await page.setViewportSize({ width: 390, height: 844 });
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
      await dialog.evaluate(async element => {
        await Promise.all(element.getAnimations().map(animation => animation.finished));
      });
      await page.screenshot({ path: path.resolve(`tests/artifacts/chat-save-${theme}-dialog-mobile.png`), fullPage: true });
      await page.setViewportSize({ width: 1440, height: 1080 });
      await dialog.getByLabel('名称', { exact: true }).fill(`应力集中${theme}`);
      await dialog.getByRole('button', { name: '确认保存' }).click();
      await dialog.waitFor({ state: 'hidden' });
      assert.equal(await answer.getByRole('button', { name: '存入知识点：已保存' }).isDisabled(), true);
      await page.reload();
      await answer.getByRole('button', { name: '存入知识点：已保存' }).waitFor();
      assert.equal(await answer.getByRole('button', { name: '存为笔记：已保存' }).isDisabled(), true);
      const points = await (await page.request.get(`${base}/api/knowledge-points?subject_id=chat-save-subject`)).json();
      assert.ok(points.some(point => point.name === `应力集中${theme}`));
      await page.goto(`${base}/subjects/chat-save-subject?tab=records`);
      const record = page.locator('li').filter({ hasText: '应力集中是构件几何形状突然变化时' }).first();
      await record.getByRole('link', { name: '查看原对话' }).waitFor();
      const documentLink = record.getByRole('link', { name: '材料力学 · 应力集中 · 第 3 页' });
      assert.equal(await documentLink.getAttribute('href'), '/library?document=chat-save-document');
      assert.equal(await record.getByRole('link', { name: '应力集中参考资料' }).getAttribute('href'), 'https://example.org/stress');
      await documentLink.click();
      await page.getByRole('dialog').waitFor();
      assert.match(await page.getByRole('dialog').innerText(), /材料力学 · 应力集中/);
      await page.goto(`${base}/chat?session=${sessionId}`);
      await page.setViewportSize({ width: 390, height: 844 });
      await page.reload();
      await answer.getByRole('button', { name: '存入知识点：已保存' }).waitFor();
      await answer.getByRole('button', { name: '存入知识点：已保存' }).scrollIntoViewIfNeeded();
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
      await page.screenshot({ path: path.resolve(`tests/artifacts/chat-save-${theme}-mobile.png`), fullPage: true });
      await context.close();
      console.log(`${theme}: saved note/point, reload state, records, source preview and 390px passed`);
    }
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
