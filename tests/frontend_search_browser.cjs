// Real-browser acceptance against an isolated SQLite database and ephemeral HTTP port.
// node tests/frontend_search_browser.cjs <playwright module>
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const net = require('node:net');
const { spawn, spawnSync } = require('node:child_process');
const { chromium } = require(process.argv[2] || 'playwright');

(async () => {
  const root = path.resolve(__dirname, '..');
  const temporary = fs.mkdtempSync(path.join(os.tmpdir(), 'study-search-audit-'));
  const socket = net.createServer();
  await new Promise(resolve => socket.listen(0, '127.0.0.1', resolve));
  const port = socket.address().port;
  await new Promise(resolve => socket.close(resolve));
  const seed = `
from datetime import timedelta
from app import db
from app.models import Subject, Document, KnowledgePoint, Course, Quiz, Question, LearningEvent, now
db.init_db()
with db.SessionLocal() as session:
    subject = Subject(id='audit-subject', name='线性代数')
    session.add(subject)
    session.flush()
    document = Document(id='audit-document', subject_id=subject.id, title='矩阵与线性变换讲义', summary='矩阵的秩、特征值与线性空间', source_type='text', status='ready')
    point = KnowledgePoint(id='audit-point', subject_id=subject.id, name='矩阵的秩', summary='理解行空间与列空间的维数', detail='用线性无关向量解释矩阵的秩', understanding_status='掌握中')
    course = Course(id='audit-course', subject_id=subject.id, title='矩阵与线性代数基础', description='从向量到矩阵的学习课程')
    quiz = Quiz(id='audit-quiz', title='矩阵自测', document_ids=[document.id])
    session.add_all([document, point, course, quiz])
    session.flush()
    session.add(Question(id='audit-question', quiz_id=quiz.id, ordinal=1, type='short_answer', stem='矩阵的秩与线性无关向量有什么关系？', answer='等于极大线性无关组的向量个数', source_document_id=document.id))
    for index, (kind, text, days) in enumerate([('note','矩阵笔记：列空间维数等于秩',0),('summary','矩阵小结：已理解线性变换',0),('practice','矩阵练习：计算三阶矩阵的秩',0),('note','矩阵旧笔记：初识向量',40)]):
        session.add(LearningEvent(id=f'audit-event-{index}', subject_id=subject.id, knowledge_point_id=point.id, kind=kind, detail={'text':text}, created_at=now()-timedelta(days=days)))
    session.commit()
import uvicorn
uvicorn.run('app.main:app', host='127.0.0.1', port=${port}, log_level='warning')
`;
  const server = spawn(path.join(root, '.venv/Scripts/python.exe'), ['-X', 'utf8', '-c', seed], {
    cwd: root, windowsHide: true,
    env: { ...process.env, PYTHONPATH: path.join(root, 'backend'), TESTING: '1', EMBEDDINGS: 'off',
      DEEPSEEK_API_KEY: '', TAVILY_API_KEY: '', DEFAULT_USER_ID: 'search-audit',
      DATABASE_URL: `sqlite:///${path.join(temporary, 'audit.db').replaceAll('\\', '/')}` },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  let serverOutput = '';
  server.stdout.on('data', data => { serverOutput += data; });
  server.stderr.on('data', data => { serverOutput += data; });
  const base = `http://127.0.0.1:${port}`;
  let browser;
  try {
    let ready = false;
    for (let attempt = 0; attempt < 100; attempt++) {
      try { ready = (await fetch(`${base}/api/health`)).ok; } catch {}
      if (ready) break;
      if (server.exitCode !== null) throw new Error(serverOutput);
      await new Promise(resolve => setTimeout(resolve, 200));
    }
    assert(ready, serverOutput);
    browser = await chromium.launch({ headless: true, ...(process.platform === 'win32' ? { channel: 'msedge' } : {}) });
    const page = await browser.newPage({ viewport: { width: 1440, height: 1080 } });
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    page.setDefaultTimeout(15000);
    const audit = path.join(root, 'docs/audit');
    fs.mkdirSync(audit, { recursive: true });
    const search = () => page.getByRole('combobox', { name: '搜索全部学习内容' });
    const palette = () => page.getByRole('dialog', { name: '全局搜索', exact: true });
    async function openSearch() {
      await page.getByRole('button', { name: '全局搜索', exact: true }).first().waitFor();
      await page.keyboard.press('Control+Shift+K');
      await search().fill('矩阵');
      await palette().getByRole('option').first().waitFor();
    }
    await page.goto(`${base}/library`);
    await page.getByRole('button', { name: '全局搜索', exact: true }).click();
    assert(await search().evaluate(element => element === document.activeElement));
    const searches = [];
    page.on('request', request => { if (new URL(request.url()).pathname === '/api/search') searches.push(request.url()); });
    await search().fill('矩');
    await page.waitForTimeout(100);
    await search().fill('矩阵');
    await palette().getByRole('option').first().waitFor();
    assert.equal(searches.length, 1, '300ms debounce coalesces input');
    assert.equal(await palette().getByRole('option').count(), 8);
    assert.equal(await page.getByRole('listbox').getByRole('group').count(), 5);
    await page.screenshot({ path: path.join(audit, 'search-library.png') });
    await search().press('ArrowDown');
    assert.equal(await search().getAttribute('aria-activedescendant'), await palette().getByRole('option', { selected: true }).getAttribute('id'));
    await search().press('ArrowUp');
    await search().press('Enter');
    await page.waitForURL('**/library?document=audit-document');
    await page.getByRole('dialog', { name: '矩阵与线性变换讲义', exact: true }).waitFor();
    await page.getByRole('button', { name: '关闭', exact: true }).click();
    assert(!new URL(page.url()).searchParams.has('document'));
    await page.route('**/api/documents/audit-document', route => route.fulfill({ status: 503, json: { detail: '资料暂时不可用' } }), { times: 1 });
    await openSearch();
    await search().press('Enter');
    await page.getByText('资料暂时不可用', { exact: true }).waitFor();
    await page.getByRole('button', { name: '重试预览' }).click();
    await page.getByRole('dialog', { name: '矩阵与线性变换讲义', exact: true }).waitFor();
    await page.goBack();
    await page.getByRole('dialog', { name: '矩阵与线性变换讲义', exact: true }).waitFor({ state: 'hidden' });

    for (const [title, url] of [
      ['矩阵的秩', /\/knowledge\?subject=audit-subject&kp=audit-point/],
      ['矩阵的秩与线性无关向量有什么关系？', /\/practice\?tab=quiz&quiz=audit-quiz&question=audit-question/],
      ['矩阵与线性代数基础', /\/courses\/audit-course/],
    ]) {
      console.log(`Checking result route ${title}`);
      await page.goto(`${base}/library`);
      await openSearch();
      await palette().getByRole('option').filter({ has: page.getByText(title, { exact: true }) }).click();
      await page.waitForURL(url);
      if (await page.getByRole('dialog').count()) await page.keyboard.press('Escape');
    }
    await page.goto(`${base}/library`);
    await openSearch();
    await page.getByRole('group', { name: '记录', exact: true }).getByRole('option').first().click();
    await page.waitForURL('**/subjects/audit-subject?tab=records');
    await page.getByText('共 4 条记录，显示最近 4 条', { exact: true }).waitFor();
    await page.getByLabel('记录时间范围', { exact: true }).selectOption('7');
    await page.getByText('共 3 条记录，显示最近 3 条', { exact: true }).waitFor();
    await page.getByRole('checkbox', { name: '笔记', exact: true }).check();
    await page.getByRole('checkbox', { name: '小结', exact: true }).check();
    await page.getByText('共 2 条记录，显示最近 2 条', { exact: true }).waitFor();
    await page.getByLabel('记录关键词', { exact: true }).fill('列空间');
    await page.getByText('共 1 条记录，显示最近 1 条', { exact: true }).waitFor();
    const filter = page.getByRole('search', { name: '筛选学习记录' });
    await filter.evaluate(element => element.scrollIntoView({ block: 'center' }));
    await page.screenshot({ path: path.join(audit, 'search-records.png') });

    // Five skins at desktop and mobile widths, with the real API and content.
    for (const theme of ['paper', 'sunny', 'night', 'mist', 'cartoon']) {
      for (const width of [1440, 390]) {
        await page.setViewportSize({ width, height: 1080 });
        await page.evaluate(theme => { localStorage.setItem('ui_theme', theme); }, theme);
        await page.goto(`${base}/subjects/audit-subject?tab=records`);
        await page.getByText('共 4 条记录，显示最近 4 条', { exact: true }).waitFor();
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false, `${theme} ${width} records overflow`);
        await page.getByRole('button', { name: '全局搜索', exact: true }).filter({ visible: true }).first().click();
        await search().fill('矩阵');
        await palette().getByRole('option').first().waitFor();
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false, `${theme} ${width} search overflow`);
        const bounds = await palette().boundingBox();
        assert(bounds.width <= width && bounds.x >= 0, `${theme} ${width} dialog fits`);
        await search().fill('没有这个关键词');
        await page.getByText('没有匹配内容，试试更短的关键词。', { exact: true }).waitFor();
        await page.keyboard.press('Escape');
      }
    }
    await page.setViewportSize({ width: 1440, height: 1080 });
    await page.goto(`${base}/library`);
    await page.route('**/api/search?*', route => route.fulfill({ status: 503, json: { detail: '搜索暂时不可用' } }), { times: 1 });
    await page.keyboard.press('Control+Shift+K');
    await search().fill('矩阵');
    await page.getByText('搜索暂时不可用', { exact: true }).waitFor();
    await page.getByRole('button', { name: '重试搜索' }).click();
    await palette().getByRole('option').first().waitFor();
    await page.keyboard.press('Escape');
    await page.keyboard.press('Control+k');
    await page.locator('#quick-ask-panel[open]').waitFor();
    assert.deepEqual(errors, []);
    console.log('PASS real API, debounce, keyboard, five result routes, combined filters, retry, five skins at 1440/390; screenshots saved');
  } catch (error) {
    console.error(error);
    throw error;
  } finally {
    if (browser) await browser.close();
    if (process.platform === 'win32') spawnSync('taskkill.exe', ['/F', '/T', '/PID', String(server.pid)], { windowsHide: true });
    else server.kill();
    if (server.exitCode === null) await new Promise(resolve => server.once('exit', resolve));
    for (let attempt = 0; attempt < 20; attempt++) {
      try {
        for (const name of fs.readdirSync(temporary)) fs.unlinkSync(path.join(temporary, name));
        break;
      } catch (error) {
        if (attempt === 19) throw error;
        await new Promise(resolve => setTimeout(resolve, 100));
      }
    }
    fs.rmdirSync(temporary);
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
