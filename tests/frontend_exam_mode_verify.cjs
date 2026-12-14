// Q-Exam 独立验收（真实后端临时库 + 真实前端构建 + 无头 Edge/CDP）
// 不修改业务代码与生产库；仅新增本脚本与临时文件。
// 运行：node tests/frontend_exam_mode_verify.cjs [--out docs/audit/exam-verify.json]
'use strict';
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawn, execFileSync } = require('node:child_process');

const ROOT = path.resolve(__dirname, '..');
const PY = path.join(ROOT, '.venv', 'Scripts', 'python.exe');
const EDGE = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
const PORT = 8123, CDP_PORT = 9333;
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), 'exam-verify-'));
const DB = path.join(TMP, 'exam.db');
const SHOTS = path.join(ROOT, 'docs', 'audit');
const args = process.argv.slice(2);
const outPath = path.resolve(args[args.indexOf('--out') + 1] || path.join(SHOTS, 'exam-verify.json'));
const sqliteUrl = `sqlite:///${DB.replace(/\\/g, '/')}`;

const rows = [];
function rec(id, name, expected, actual, ok, evidence) {
  rows.push({ id, name, expected: String(expected), actual: String(actual), passed: !!ok, evidence: evidence || '' });
}
function ok(id, name, cond, actual, evidence) { rec(id, name, true, actual, !!cond, evidence); return !!cond; }
const sleep = ms => new Promise(r => setTimeout(r, ms));

// ---------- 1) 临时库 + 种子（3 题 summative 卷） ----------
const seed = `
import sys; sys.path.insert(0, r'${path.join(ROOT, 'backend')}')
from app.db import init_db, SessionLocal
from app.models import Quiz, Question
init_db(); db = SessionLocal()
q = Quiz(user_id='local', title='考试模式验收卷', document_ids=[], activity_kind='summative')
db.add(q); db.flush()
for i, (stem, ans, expl) in enumerate([('1+1=?', 'A', '基础加法'), ('2*3=?', 'B', '乘法'), ('9-4=?', 'C', '减法')], start=1):
    db.add(Question(user_id='local', quiz_id=q.id, ordinal=i, type='single_choice', stem=stem,
                    options=[{'key':'A','text':'甲'},{'key':'B','text':'乙'},{'key':'C','text':'丙'}],
                    answer=ans, explanation=expl, kp_analysis='内部笔记不应下发', difficulty='easy'))
db.commit(); print('QID=' + q.id)
`;
const seeded = execFileSync(PY, ['-c', seed], { cwd: ROOT, encoding: 'utf8', env: { ...process.env, DATABASE_URL: sqliteUrl } });
const qid = (seeded.match(/QID=([0-9a-f-]{36})/) || [])[1];
if (!qid) throw new Error('seed failed: ' + seeded);

// ---------- 2) 后端（exam 开关 on） ----------
const logFd = fs.openSync(path.join(TMP, 'server.log'), 'w');
const server = spawn(PY, ['-m', 'uvicorn', 'app.main:app', '--app-dir', 'backend', '--host', '127.0.0.1', '--port', String(PORT)],
  { cwd: ROOT, env: { ...process.env, DATABASE_URL: sqliteUrl, EXAM_MODE_ENABLED: 'true' }, stdio: ['ignore', logFd, logFd] });

// ---------- 3) 无头 Edge ----------
const edge = spawn(EDGE, ['--headless=new', '--disable-gpu', '--hide-scrollbars',
  `--remote-debugging-port=${CDP_PORT}`, `--user-data-dir=${path.join(TMP, 'edge')}`, '--window-size=1280,900', 'about:blank'],
  { stdio: 'ignore' });

let ws, msgId = 0; const pending = new Map();
function cdp(method, params = {}) {
  const id = ++msgId; ws.send(JSON.stringify({ id, method, params }));
  return new Promise((res, rej) => { pending.set(id, { res, rej });
    setTimeout(() => { if (pending.has(id)) { pending.delete(id); rej(new Error('cdp timeout ' + method)); } }, 20000); });
}
async function evaluate(expr) {
  const r = await cdp('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error('JS: ' + (r.exceptionDetails.exception?.description || ''));
  return r.result?.value;
}
async function shot(name) {
  const r = await cdp('Page.captureScreenshot', { format: 'png' });
  fs.writeFileSync(path.join(SHOTS, `exam-verify-${name}.png`), Buffer.from(r.data, 'base64'));
}
const body = () => evaluate('document.body.innerText');
async function waitForText(re, ms = 8000) {
  const end = Date.now() + ms;
  let last = '';
  while (Date.now() < end) {
    last = await body();
    if (re.test(last)) return last;
    await sleep(400);
  }
  return last;
}
const clickText = t => evaluate(`(() => { const el=[...document.querySelectorAll('button,a,[role=button],label')].find(n=>(n.textContent||'').includes(${JSON.stringify(t)})); if(!el) return false; el.scrollIntoView({block:'center'}); el.click(); return true; })()`);

(async () => {
  const api = async (p, opt = {}) => {
    const r = await fetch(`http://127.0.0.1:${PORT}${p}`, { headers: { 'Content-Type': 'application/json' }, ...opt });
    return { status: r.status, json: await r.json().catch(() => null) };
  };
  try {
    for (let i = 0; i < 60; i++) { try { const h = await api('/api/health'); if (h.status === 200) break; } catch {} await sleep(500); }
    let target = null;
    for (let i = 0; i < 40 && !target; i++) {
      try { const list = await (await fetch(`http://127.0.0.1:${CDP_PORT}/json/list`)).json(); target = list.find(t => t.type === 'page'); } catch {}
      if (!target) await sleep(400);
    }
    if (!target) throw new Error('no CDP target');
    ws = new WebSocket(target.webSocketDebuggerUrl);
    ws.onmessage = ev => { const m = JSON.parse(ev.data);
      if (m.id && pending.has(m.id)) { const p = pending.get(m.id); pending.delete(m.id); m.error ? p.rej(new Error(m.error.message)) : p.res(m.result); } };
    await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; });
    await cdp('Page.enable'); await cdp('Runtime.enable');
    await cdp('Page.addScriptToEvaluateOnNewDocument', { source: 'window.confirm = () => true;' });
    const url = `http://127.0.0.1:${PORT}/practice?tab=quiz&quiz=${qid}`;

    // ===== 阶段 A：入口（无进行中作答）=====
    await cdp('Page.navigate', { url }); await sleep(3500);
    const entry = await body();
    ok('A0', '入口页能渲染（不白屏）', entry.trim().length > 20, `bodyLen=${entry.trim().length}`);
    await shot('entry');
    ok('A1', '出现「开始考试」', /开始考试/.test(entry), entry.slice(0, 60));
    ok('A2', '建议时长选项（含建议+分钟/秒）', /建议/.test(entry) && /分钟|秒/.test(entry), entry.slice(0, 60));
    ok('A3', '自定义时长选项', /自定义时长/.test(entry), '');
    ok('A4', '严格限时选项', /严格限时/.test(entry), '');
    const preExamMarker = await evaluate(`!!document.querySelector('[data-exam-mode="active"]')`);
    const preChat = await api('/api/chat/sessions');
    ok('A5', '开考前不计时且问答未锁定', !preExamMarker && preChat.status === 200, `marker=${preExamMarker} chat=${preChat.status}`);

    // ===== 阶段 B：服务端开考 + 考试态 UI + 真实后端锁校验 =====
    const start = await api(`/api/quizzes/${qid}/attempts/start`, { method: 'POST', body: JSON.stringify({ mode: 'strict', time_limit_seconds: 600 }) });
    ok('B0', '服务端开考 200', start.status === 200 || start.status === 201, `status=${start.status}`);
    await cdp('Page.navigate', { url }); await sleep(3500);
    const run = await body();
    const examMarker = await evaluate(`!!document.querySelector('[data-exam-mode="active"]')`);
    const entered = examMarker || /交卷/.test(run);
    ok('B1', '进入考试态（data-exam-mode 或交卷按钮）', entered, `marker=${examMarker} body=${run.slice(0, 50)}`);
    ok('B1b', '粘性倒计时可见（mm:ss / h:mm:ss）', /\d{1,3}:\d{2}/.test(run), (run.match(/\d{1,3}:\d{2}/) || [''])[0]);
    ok('B2', '问答被锁定', /测验进行中|已锁定|锁定问答/.test(run), '');
    ok('B3', '题号导航标记未答', await evaluate(`!!document.querySelector('[aria-label*="未答"]')`), '');
    const lockChat = await api('/api/chat/sessions');
    const lockCourse = await api('/api/courses/generate', {
      method: 'POST',
      body: JSON.stringify({ engine_version: 4, title: '考试期建课校验', goal: '验证考试锁', document_ids: [] }),
    });
    ok('B2b', '真实后端锁定问答与建课（409 EXAM_ACTIVE）',
      lockChat.status === 409 && lockChat.json?.detail?.code === 'EXAM_ACTIVE'
      && lockCourse.status === 409 && lockCourse.json?.detail?.code === 'EXAM_ACTIVE',
      `chat=${lockChat.status}/${lockChat.json?.detail?.code} course=${lockCourse.status}/${lockCourse.json?.detail?.code}`);
    if (!entered) {
      rec('B4', '未进入考试态 → 后续 D/E 段不执行', true, 'skipped', false, 'sentinels');
      await shot('running');
      throw Object.assign(new Error('exam mode not entered'), { soft: true });
    }
    await shot('running');

    // ===== 阶段 C：草稿保存 + 刷新恢复 =====
    const picked = await evaluate(`(() => { const el=[...document.querySelectorAll('[role=radio],button,label')].find(n=>/甲|A/.test(n.textContent||'')); if(!el) return false; el.click(); return true; })()`);
    ok('C0', '能选择选项', picked, '');
    ok('C1a', '保存状态徽章可见（保存中/已保存）', /保存中|已保存/.test(await waitForText(/保存中|已保存/, 6000)), '');
    await sleep(1500);
    await cdp('Page.reload'); await sleep(3500);
    const reloaded = await body();
    ok('C1', '刷新后恢复考试态', /交卷/.test(reloaded), reloaded.slice(0, 50));
    const draft = await api(`/api/quizzes/${qid}/attempts/current`);
    const draftId = draft.json?.attempt_id || draft.json?.id;
    ok('C2', '服务端返回进行中 attempt（attempt_id 或 id）', draft.status === 200 && !!draftId, `status=${draft.status} keys=${Object.keys(draft.json || {}).join(',')}`);
    await shot('reload');

    // ===== 阶段 D：提前部分交卷（有未答题，走 ConfirmActionDialog 二次确认）=====
    await clickText('交卷');
    await waitForText(/确认交卷/, 5000);
    const confirmed = await evaluate(`(() => { const btn=[...document.querySelectorAll('dialog[open] button')].find(n=>(n.textContent||'').trim()==='确认交卷'); if(!btn) return false; btn.click(); return true; })()`);
    ok('D0', '未答完交卷弹出二次确认并确认提交', confirmed, '');
    const result = await waitForText(/已交卷|时间到/, 8000);
    ok('D1', '交卷后出现结果', /已交卷|时间到/.test(result), result.slice(0, 60));
    ok('D2', '未作答题显示为「未作答」而非错误/0分', /未作答/.test(result) && !/错误\s*[2-9]/.test(result), result.slice(0, 120));
    const postChat = await api('/api/chat/sessions');
    const postActive = await api('/api/quizzes/attempts/active');
    ok('D3', '交卷后真实后端解除锁定且无进行中考试', postChat.status === 200 && postActive.status === 200 && postActive.json === null,
      `chat=${postChat.status} active=${postActive.status}/${JSON.stringify(postActive.json)}`);
    await shot('result');

    // ===== 阶段 E：显式揭示才显示解析 =====
    ok('E1', '揭示前无解析内容', !/基础加法|乘法|减法/.test(result), '');
    ok('E2a', '揭示按钮存在', await clickText('查看参考答案与解析'), '');
    await sleep(1500);
    await evaluate(`(() => { [...document.querySelectorAll('details:not([open]) > summary')].forEach(n=>n.click()); return true; })()`);
    const revealed = await waitForText(/基础加法/, 8000);
    ok('E2', '点击后显示参考答案与解析', /参考答案|解析/.test(revealed) && /基础加法/.test(revealed), revealed.slice(-160));
    await shot('revealed');

    // ===== 阶段 F：390px 无横向溢出 =====
    await cdp('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
    await sleep(1200);
    const ov = await evaluate('({sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth})');
    ok('F1', '390px 无横向溢出', ov.sw <= ov.cw + 1, JSON.stringify(ov));
    await shot('390');

    // ===== 阶段 G：答案与内部笔记隔离 =====
    const quizRes = await api(`/api/quizzes/${qid}`);
    const raw = JSON.stringify(quizRes.json || {});
    ok('G1', '公开响应不含 kp_analysis 内容', !/内部笔记不应下发/.test(raw), '');
    ok('G2', '公开响应不含答案字段（A/B/C 原值）', !/"answer":"[ABC]"/.test(raw), raw.slice(0, 80));
  } catch (e) {
    if (!e.soft) rec('ERR', '脚本异常', 'no error', e.message, false);
  } finally {
    try { ws && ws.close(); } catch {}
    try { edge.kill(); } catch {}
    try { server.kill(); } catch {}
    await sleep(800);
    const failed = rows.filter(r => !r.passed);
    const report = { generated_at: new Date().toISOString(), base_url: `http://127.0.0.1:${PORT}`, quiz_id: qid,
      total: rows.length, passed: rows.length - failed.length, failed: failed.length, rows };
    fs.mkdirSync(path.dirname(outPath), { recursive: true });
    fs.writeFileSync(outPath, JSON.stringify(report, null, 2));
    fs.rmSync(TMP, { recursive: true, force: true });
    console.log(JSON.stringify({ total: report.total, passed: report.passed, failed: report.failed, out: outPath }));
    process.exit(failed.length ? 1 : 0);
  }
})();
