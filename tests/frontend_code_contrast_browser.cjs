const assert = require('node:assert/strict');
const path = require('node:path');
const { createRequire } = require('node:module');
const { pathToFileURL } = require('node:url');
const { chromium } = require(process.argv[2] || 'playwright');

const frontend = path.resolve(__dirname, '../frontend');
const requireFrontend = createRequire(path.join(frontend, 'package.json'));
const diagram = '摄像头 ──图像──→ TC264 ──PWM──→ 电机\n                 └──→ 编码器反馈';
const command = '# 列出进程\nif ($ready) { Get-Process -Name "pwsh" | Select-Object -First 5 }';
const lesson = {
  id: 'l', course_id: 'c', title: '代码块对比度', order_index: 1, status: 'not_started',
  content_md: ['```', diagram, '```', '', '```powershell', command, '```'].join('\n'),
};
const course = { id: 'c', title: '代码示例', total_lessons: 1, lessons: [lesson], progress: { total: 1, completed: 0 } };
const timestamp = '2026-12-12T00:00:00Z';
const chat = { id: 'sample', title: '信号走向', document_ids: [], created_at: timestamp, updated_at: timestamp };

function luminance(rgb) {
  const values = rgb.match(/\d+(?:\.\d+)?/g).slice(0, 3).map(value => {
    const srgb = Number(value) / 255;
    return srgb <= 0.04045 ? srgb / 12.92 : ((srgb + 0.055) / 1.055) ** 2.4;
  });
  return values[0] * 0.2126 + values[1] * 0.7152 + values[2] * 0.0722;
}

async function main() {
  const { preview } = await import(pathToFileURL(requireFrontend.resolve('vite')).href);
  const server = await preview({ root: frontend, configFile: false, preview: { host: '127.0.0.1', port: 0 } });
  const base = `http://127.0.0.1:${server.httpServer.address().port}`;
  let browser;
  try {
    browser = await chromium.launch({ headless: true, ...(process.platform === 'win32' ? { channel: 'msedge' } : {}) });
    const page = await browser.newPage({ viewport: { width: 390, height: 844 }, serviceWorkers: 'block' });
    let lessonStarts = 0;
    await page.addInitScript(() => localStorage.setItem('onboarding_done', 'true'));
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin !== base) return route.abort();
      if (!url.pathname.startsWith('/api/')) return route.continue();
      if (url.pathname === '/api/courses/c/lessons/l/start') {
        lessonStarts += 1;
        lesson.status = 'in_progress';
        return route.fulfill({ json: { lesson, progress: { in_progress: 1, total: 1, completed: 0 } } });
      }
      const responses = {
        '/api/auth/status': { auth_enabled: false },
        '/api/health': { status: 'ok' },
        '/api/courses/c': course,
        '/api/chat/sessions': [chat],
        '/api/chat/sessions/sample/messages': [{
          id: 'answer', session_id: chat.id, role: 'assistant', content: lesson.content_md, created_at: timestamp,
        }],
      };
      return route.fulfill({ json: responses[url.pathname] ?? [] });
    });
    for (const [route, theme] of [
      ...['paper', 'sunny', 'mist', 'cartoon', 'night'].map(theme => ['/chat?session=sample&', theme]),
      ['/courses/c/lessons/l?', 'paper'],
    ]) {
      await page.goto(`${base}${route}theme=${theme}`);
      const code = page.locator('.markdown-code-block pre code');
      await code.nth(1).waitFor();
      assert.equal(await page.locator('html').getAttribute('data-theme'), theme);
      assert.equal((await code.nth(0).textContent()).trimEnd(), diagram);
      assert.equal((await code.nth(1).textContent()).trimEnd(), command);
      assert.equal(await code.nth(1).locator('.syntax-comment').count(), 1);
      const pairs = await code.evaluateAll(blocks => blocks.flatMap(block => {
        const pre = getComputedStyle(block.parentElement).backgroundColor;
        const background = pre === 'rgba(0, 0, 0, 0)'
          ? getComputedStyle(block.closest('.markdown-code-block')).backgroundColor : pre;
        return [block, ...block.querySelectorAll('span')].map(token => ({
          foreground: getComputedStyle(token).color, background,
        }));
      }));
      const ratios = pairs.map(({ foreground, background }) => {
        const lightness = [luminance(foreground), luminance(background)].sort((a, b) => a - b);
        return (lightness[1] + 0.05) / (lightness[0] + 0.05);
      });
      const minimum = Math.min(...ratios);
      assert.ok(minimum >= 4.5, `${theme}: ${minimum.toFixed(2)}:1`);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      console.log(`${route} ${theme}: minimum unselected code contrast ${minimum.toFixed(2)}:1`);
    }
    const courseTutor = page.locator('#course-tutor-question');
    const globalAsk = page.locator('.mn-quick-ask-fab');
    for (const width of [390, 1280]) {
      await page.setViewportSize({ width, height: 844 });
      await page.goto(`${base}/courses/c/lessons/l`);
      await page.getByRole('button', { name: '开始本节课' }).waitFor();
      assert.equal(lessonStarts, 0);
      assert.equal(await page.getByRole('region', { name: '课时进度操作' }).getByText('开始本节课').count(), 0);
      if (width === 390) {
        assert.equal(await courseTutor.isVisible(), false);
        await page.getByRole('button', { name: '问本节', exact: true }).click();
      }
      await courseTutor.waitFor();
      assert.equal(await courseTutor.count(), 1);
      assert.equal(await globalAsk.count(), 0);
      if (width === 390) {
        await page.keyboard.press('Escape');
        await courseTutor.waitFor({ state: 'hidden' });
      }
      await page.getByRole('link', { name: course.title, exact: true }).click();
      await page.waitForURL(`**/courses/c`);
      await globalAsk.waitFor();
      assert.equal(await globalAsk.count(), 1);
      assert.equal(await courseTutor.count(), 0);
    }
    await page.getByRole('button', { name: '开始学习', exact: true }).click();
    await page.waitForURL('**/courses/c/lessons/l');
    await page.getByRole('region', { name: '课时进度操作' }).getByText('生成练习', { exact: true }).waitFor();
    assert.equal(lessonStarts, 1);
    await page.reload();
    await page.getByRole('region', { name: '课时进度操作' }).getByText('生成练习', { exact: true }).waitFor();
    assert.equal(lessonStarts, 1);
    console.log('Lesson tutor is the only visible Ask AI entry at 390px and 1280px; course overview retains Quick Ask.');
  } finally {
    await browser?.close();
    await new Promise(resolve => server.httpServer.close(resolve));
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
