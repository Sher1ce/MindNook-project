'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
const { pathToFileURL } = require('node:url');

const repoRoot = path.resolve(__dirname, '..');
const frontend = path.join(repoRoot, 'frontend');
const req = createRequire(path.join(frontend, 'package.json'));
const outDir = path.join(repoRoot, 'tests/artifacts/settings-redesign');
const outJson = path.join(outDir, 'verify.json');

const results = [];
function check(id, name, pass, detail = '') {
  results.push({ id, name, passed: Boolean(pass), detail: String(detail).slice(0, 260) });
  console.log(`${pass ? 'PASS' : 'FAIL'} [${id}] ${name}${detail ? ` | ${detail}` : ''}`);
}

function luminance(rgb) {
  const m = rgb.match(/\d+(?:\.\d+)?/g);
  if (!m || m.length < 3) return 0;
  const [r, g, b] = m.slice(0, 3).map((v) => {
    const s = Number(v) / 255;
    return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(fg, bg) {
  const [l1, l2] = [luminance(fg), luminance(bg)].sort((a, b) => a - b);
  return (l2 + 0.05) / (l1 + 0.05);
}

const ADMIN_USER = {
  user_id: 'u-admin', username: 'admin', display_name: '站点管理员', role: 'admin',
  is_active: true, created_at: '2026-12-01T00:00:00Z', last_login_at: '2026-12-12T00:00:00Z',
};
const MEMBER_USER = {
  user_id: 'u-alice', username: 'alice', display_name: '李同学', role: 'member',
  is_active: true, created_at: '2026-12-02T00:00:00Z', last_login_at: '2026-12-12T00:00:00Z',
};

function makeState() {
  return {
    mode: 'admin', // 'admin' | 'member' | 'local'
    adminApiCalls: [],
    failOverview: false,
    failRawUsers: false,
    failInvites: false,
    failCreateInvite: false,
    failSaveUser: false,
    failFeedback: false,
    force403Users: false,
    holdOverview: null,
    holdRevoke: null,
    holdFeedbackToggle: null,
    patchPayloads: [],
    deleteInviteCalls: 0,
    feedbackToggleCalls: 0,
    invites: [
      { code: 'MINDNOOK-SECRET-99', label: '数学一班', max_uses: 10, used_count: 2, expires_at: '2027-01-10T00:00:00Z', created_by: 'u-admin', is_active: true, created_at: '2026-12-10T00:00:00Z' },
    ],
    rawUsers: [
      { ...ADMIN_USER, daily_chat_limit: null, daily_web_limit: null },
      { ...MEMBER_USER, daily_chat_limit: null, daily_web_limit: 20 },
    ],
    overviewUsers: [
      { ...ADMIN_USER, daily_chat_used: 3, daily_chat_limit: null, daily_web_used: 1, daily_web_limit: null, documents_count: 4, sessions_count: 5, messages_count: 18, knowledge_points_count: 12 },
      { ...MEMBER_USER, daily_chat_used: 6, daily_chat_limit: 100, daily_web_used: 2, daily_web_limit: 20, documents_count: 2, sessions_count: 3, messages_count: 9, knowledge_points_count: 5 },
    ],
    feedbacks: [
      { id: 'fb-1', user_id: 'u-alice', username: 'alice', category: '功能建议', content: '希望设置页支持手机端快捷跳转', page_path: '/chat', images: [], status: 'open', created_at: '2026-12-12T08:00:00Z' },
    ],
  };
}

(async () => {
  const fallbackPw = 'C:/Users/aa159/AppData/Local/npm-cache/_npx/e41f203b7505f1fb/node_modules/playwright';
  const pwTarget = process.argv[2] ? path.resolve(process.argv[2]) : (fs.existsSync(fallbackPw) ? fallbackPw : 'playwright');
  const { chromium } = pwTarget === 'playwright' ? req('playwright') : require(pwTarget);
  fs.mkdirSync(outDir, { recursive: true });
  const { preview } = await import(pathToFileURL(req.resolve('vite')).href);
  const server = await preview({ root: frontend, configFile: false, preview: { host: '127.0.0.1', port: 0, strictPort: true } });
  const base = `http://127.0.0.1:${server.httpServer.address().port}`;
  let browser;
  const pageErrors = [];

  try {
    browser = await chromium.launch({ headless: true, ...(process.platform === 'win32' ? { channel: 'msedge' } : {}) });
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, serviceWorkers: 'block' });
    await context.addInitScript(() => {
      try { localStorage.setItem('onboarding_done', 'true'); } catch {}
    });
    const page = await context.newPage();
    page.setDefaultTimeout(10000);
    page.on('pageerror', (e) => pageErrors.push(e.message));
    const st = makeState();

    await context.route('**/*', async (route) => {
      const url = new URL(route.request().url());
      if (url.origin !== base) return route.abort();
      if (!url.pathname.startsWith('/api/')) return route.continue();
      const p = url.pathname;
      const m = route.request().method();
      const reply = (json, status = 200) => route.fulfill({ status, json });

      if (p === '/api/auth/status') {
        if (st.mode === 'local') return reply({ auth_enabled: false, authenticated: false, user: null, quota: null });
        const user = st.mode === 'admin' ? ADMIN_USER : MEMBER_USER;
        return reply({
          auth_enabled: true, authenticated: true, user,
          quota: { daily_chat_used: 2, daily_chat_limit: st.mode === 'admin' ? null : 100, daily_web_used: 1, daily_web_limit: st.mode === 'admin' ? null : 20 },
        });
      }
      if (p === '/api/health') return reply({ status: 'ok', version: '3.9', llm: { configured: true, model: 'deepseek-chat' }, search: { tavily_configured: true }, embeddings: { mode: 'hybrid', model: 'bge' } });
      if (p === '/api/system/trial-status') return reply({ active: false, expired: false });
      if (p === '/api/system/llm-config') {
        if (st.mode === 'member') return reply({ can_edit: false, allow_shared_llm_fallback: true, configured: false, api_key_masked: '', base_url: 'https://api.deepseek.com', model: 'deepseek-chat', fast_model: '', vision_enabled: false, vision_model: '', tavily_configured: false, tavily_key_masked: '', data_dir: '' });
        return reply({ can_edit: true, allow_shared_llm_fallback: true, configured: true, api_key_masked: 'sk-***88', base_url: 'https://api.deepseek.com', model: 'deepseek-chat', fast_model: '', vision_enabled: true, vision_model: 'deepseek-chat', tavily_configured: true, tavily_key_masked: 'tvly-***11', data_dir: '/data' });
      }
      if (p === '/api/system/my-llm-config') return reply({ effective_source: 'shared', tavily_effective_source: 'none', allow_shared_llm_fallback: true, configured: false, api_key_masked: '', base_url: 'https://api.deepseek.com', model: 'deepseek-chat', fast_model: '', vision_enabled: false, vision_model: '', tavily_configured: false, tavily_key_masked: '' });
      if (p === '/api/quotes/preferences') return reply({ quote_enabled: true, quote_categories: 'all' });
      if (p === '/api/profile') return reply({ goal: '期末', level: '良好', preference: '先思路', daily_minutes: 30 });
      if (p === '/api/ai/assistant/settings') return reply({ ai_proactive_hints: true });
      if (p === '/api/data/export/info') return reply({ document_count: 4, subject_count: 1, db_size: 1024, uploads_size: 2048, can_export: true });
      if (p === '/api/data/backups') return reply({ backups: [] });

      if (p === '/api/auth/admin/overview') {
        st.adminApiCalls.push(p);
        if (st.holdOverview) { await st.holdOverview(); }
        if (st.failOverview) return reply({ detail: '概览服务暂时不可用' }, 500);
        return reply({
          totals: { users: st.overviewUsers.length, active_users: st.overviewUsers.filter((u) => u.is_active).length, invites_active: st.invites.filter((i) => i.is_active).length, documents: 6, chat_sessions: 8, chat_messages: 27, knowledge_points: 17, db_bytes: 20480, uploads_bytes: 40960 },
          users: st.overviewUsers,
        });
      }
      if (p === '/api/auth/users') {
        st.adminApiCalls.push(p);
        if (st.force403Users) return reply({ detail: '仅管理员可执行此操作' }, 403);
        if (st.failRawUsers) return reply({ detail: '配额明细读取失败' }, 500);
        return reply(st.rawUsers);
      }
      if (p.startsWith('/api/auth/users/') && m === 'PATCH') {
        st.adminApiCalls.push(p);
        const uid = decodeURIComponent(p.split('/').pop());
        const body = route.request().postDataJSON();
        st.patchPayloads.push({ uid, body });
        if (st.failSaveUser) return reply({ detail: '保存失败，请检查配额' }, 500);
        st.rawUsers = st.rawUsers.map((u) => u.user_id === uid ? { ...u, ...body } : u);
        st.overviewUsers = st.overviewUsers.map((u) => u.user_id === uid ? { ...u, ...body, daily_chat_limit: body.daily_chat_limit === null ? 100 : (body.daily_chat_limit ?? u.daily_chat_limit) } : u);
        return reply(st.rawUsers.find((u) => u.user_id === uid));
      }
      if (p.startsWith('/api/auth/users/') && m === 'DELETE') {
        st.adminApiCalls.push(p);
        const uid = decodeURIComponent(p.split('/').pop());
        st.rawUsers = st.rawUsers.filter((u) => u.user_id !== uid);
        st.overviewUsers = st.overviewUsers.filter((u) => u.user_id !== uid);
        return reply({ ok: true });
      }
      if (p === '/api/auth/invites' && m === 'GET') {
        st.adminApiCalls.push(p);
        if (st.failInvites) return reply({ detail: '邀请码服务异常' }, 500);
        return reply(st.invites);
      }
      if (p === '/api/auth/invites' && m === 'POST') {
        st.adminApiCalls.push(p);
        if (st.failCreateInvite) return reply({ detail: '邀请码已存在' }, 409);
        const body = route.request().postDataJSON();
        const created = { code: body.code || 'RANDOM-CODE-7788', label: body.label || '', max_uses: body.max_uses || 10, used_count: 0, expires_at: body.expires_at || null, created_by: 'u-admin', is_active: true, created_at: '2026-12-13T00:00:00Z' };
        st.invites = [created, ...st.invites];
        return reply(created);
      }
      if (p.startsWith('/api/auth/invites/') && m === 'DELETE') {
        st.adminApiCalls.push(p);
        st.deleteInviteCalls += 1;
        if (st.holdRevoke) await st.holdRevoke();
        const code = decodeURIComponent(p.split('/').pop());
        st.invites = st.invites.map((i) => i.code === code ? { ...i, is_active: false } : i);
        return reply({ ok: true });
      }
      if (p === '/api/feedback' && m === 'GET') {
        st.adminApiCalls.push(p);
        if (st.failFeedback) return reply({ detail: '反馈列表异常' }, 500);
        return reply(st.feedbacks);
      }
      if (p.startsWith('/api/feedback/') && m === 'PATCH') {
        st.adminApiCalls.push(p);
        st.feedbackToggleCalls += 1;
        if (st.holdFeedbackToggle) await st.holdFeedbackToggle();
        const fid = decodeURIComponent(p.split('/').pop());
        const body = route.request().postDataJSON();
        st.feedbacks = st.feedbacks.map((f) => f.id === fid ? { ...f, status: body.status } : f);
        return reply(st.feedbacks.find((f) => f.id === fid));
      }
      if (p === '/api/chat/sessions') return reply([{ id: 's-1', title: '测试会话', document_ids: [], created_at: '2026-12-12T00:00:00Z', updated_at: '2026-12-12T00:00:00Z' }]);
      if (p === '/api/chat/sessions/s-1/messages') return reply([]);
      return reply([]);
    });

    // 1. Admin default landing = Personal Settings (account), zero admin requests
    st.mode = 'admin';
    st.adminApiCalls = [];
    await page.goto(`${base}/settings`);
    await page.getByRole('heading', { name: '账号与用量' }).waitFor();
    const noAppSidebar = (await page.locator('aside[aria-label="应用侧栏"]').count()) === 0;
    const hasBackWorkspace = (await page.getByRole('link', { name: '返回工作区' }).count()) > 0;
    const pwdBtn = page.getByRole('button', { name: /展开修改|收起/ });
    const pwdCollapsedByDefault = (await pwdBtn.getAttribute('aria-expanded')) === 'false';
    await pwdBtn.click();
    const pwdExpandedOnClick = (await page.locator('#account-password-form').count()) === 1;
    check('1-ADMIN-DEFAULT-PERSONAL', '独立设置工作区(无应用侧栏+返回工作区)、默认落点「账号与用量」、密码区默认折叠且零后台请求',
      noAppSidebar && hasBackWorkspace && pwdCollapsedByDefault && pwdExpandedOnClick && st.adminApiCalls.length === 0 && (await page.locator('nav[aria-label="设置分类"]').innerText()).includes('站点管理'),
      `adminCalls=${st.adminApiCalls.length}, noSidebar=${noAppSidebar}, back=${hasBackWorkspace}, pwdCollapsed=${pwdCollapsedByDefault}`);

    // 2. Non-admin direct admin URL fallback + zero admin requests
    st.mode = 'member';
    st.adminApiCalls = [];
    await page.goto(`${base}/settings?tab=overview`);
    await page.getByRole('heading', { name: '账号与用量' }).waitFor();
    const memberNavText = await page.locator('nav[aria-label="设置分类"]').innerText();
    check('2-MEMBER-FALLBACK', '普通成员直达后台地址安全回退到个人设置且无后台请求',
      st.adminApiCalls.length === 0 && !memberNavText.includes('站点管理') && !page.url().includes('tab=overview'),
      `url=${page.url()}, calls=${st.adminApiCalls.length}`);

    // 3. Local mode default = llm, no admin group even though isAdmin=true locally
    st.mode = 'local';
    st.adminApiCalls = [];
    await page.goto(`${base}/settings?tab=members`);
    await page.getByRole('heading', { name: '模型与 API 密钥' }).waitFor();
    const localText = await page.locator('main').innerText();
    check('3-LOCAL-DEFAULT-AND-GATE', '本地模式默认「模型与密钥」(本机配置)且拦截站点管理直达',
      st.adminApiCalls.length === 0 && localText.includes('本机配置') && !(await page.locator('nav[aria-label="设置分类"]').innerText()).includes('站点管理'));

    // 4. Chat Tavily deep link -> /settings?tab=llm (admin sees 站点共享配置, member sees 个人密钥)
    st.mode = 'member';
    await page.goto(`${base}/chat`);
    await page.getByRole('button', { name: /自动联网/ }).click();
    const tavilyLink = page.getByRole('link', { name: /去设置配置 Tavily/ });
    const href = await tavilyLink.getAttribute('href');
    await tavilyLink.click();
    await page.getByRole('heading', { name: '我的模型与 API 密钥' }).waitFor();
    check('4-TAVILY-DEEPLINK-MEMBER', '对话 Tavily 深链直达 /settings?tab=llm 并展示个人密钥范围',
      href === '/settings?tab=llm' && page.url().includes('/settings?tab=llm') && (await page.locator('main').innerText()).includes('个人密钥'));

    // 5. Admin overview, refresh error preservation, URL reload & back
    st.mode = 'admin';
    st.adminApiCalls = [];
    await page.goto(`${base}/settings?tab=overview`);
    await page.getByRole('heading', { name: '站点概览' }).waitFor();
    check('5-OVERVIEW-ONDEMAND', '概览仅发 /api/auth/admin/overview 请求并展示生效用量上限',
      st.adminApiCalls.every((p) => p === '/api/auth/admin/overview') && (await page.locator('main').innerText()).includes('生效用量上限'));
    st.failOverview = true;
    await page.getByRole('button', { name: '刷新' }).click();
    await page.getByRole('alert').waitFor();
    check('5-OVERVIEW-REFRESH-PRESERVE', '概览刷新失败保留已有摘要并提供重试',
      (await page.locator('main').innerText()).includes('活跃 / 总账号') && (await page.getByRole('button', { name: '重试' }).count()) > 0);
    st.failOverview = false;

    await page.getByRole('button', { name: '管理邀请码' }).click();
    await page.getByRole('heading', { name: '邀请码' }).waitFor();
    await page.reload();
    await page.getByRole('heading', { name: '邀请码' }).waitFor();
    await page.goBack();
    await page.getByRole('heading', { name: '站点概览' }).waitFor();
    check('5-URL-REFRESH-BACK', 'URL 查询参数支持刷新保位与浏览器返回', true);

    // 6. Invites: masked by default, view/hide, copy, drawer focus + input preservation + row lock
    await page.getByRole('button', { name: '管理邀请码' }).click();
    await page.getByRole('heading', { name: '邀请码' }).waitFor();
    await page.locator('main ul > li').first().waitFor();
    const inviteListText = await page.locator('main').innerText();
    check('6-INVITE-MASKED', '邀请码默认掩码展示', !inviteListText.includes('MINDNOOK-SECRET-99') && inviteListText.includes('MIND••••'));
    await page.getByRole('button', { name: /查看邀请码/ }).click();
    check('6-INVITE-REVEAL', '点击查看展示完整邀请码', (await page.locator('main').innerText()).includes('MINDNOOK-SECRET-99'));
    await page.getByRole('button', { name: /隐藏邀请码/ }).click();

    const createBtn = page.getByRole('button', { name: '创建邀请码' });
    await createBtn.focus();
    await createBtn.click();
    await page.getByRole('dialog').waitFor();
    await page.getByLabel(/备注/).fill('物理二班');
    st.failCreateInvite = true;
    await page.getByRole('button', { name: '确认生成' }).click();
    await page.getByRole('dialog').locator('form [role="alert"]').waitFor();
    const preservedNote = await page.getByLabel(/备注/).inputValue();
    check('6-INVITE-FAIL-PRESERVE', '创建邀请码失败保留输入且抽屉保持打开', preservedNote === '物理二班' && (await page.getByRole('dialog').isVisible()));
    st.failCreateInvite = false;
    await page.getByRole('button', { name: '确认生成' }).click();
    await page.waitForFunction(() => !document.querySelector('dialog[open]'));
    const restoredToCreate = await page.evaluate(() => document.activeElement?.textContent?.includes('创建邀请码'));
    check('6-INVITE-CREATE-FOCUS-RETURN', '创建邀请码成功更新列表并将焦点还给触发按钮',
      (await page.locator('main').innerText()).includes('物理二班') && restoredToCreate);

    let releaseRevoke;
    st.holdRevoke = () => new Promise((r) => { releaseRevoke = r; });
    const firstInviteRow = page.locator('main ul > li').first();
    const revokeBtn = firstInviteRow.locator('button', { hasText: '停用' });
    await revokeBtn.click();
    await page.getByRole('dialog').waitFor();
    const confirmRevokeBtn = page.getByRole('dialog').getByRole('button', { name: '确认停用' });
    await confirmRevokeBtn.click();
    for (let i = 0; i < 80 && !releaseRevoke; i += 1) await page.waitForTimeout(25);
    assert.ok(releaseRevoke, 'revoke request should start');
    await confirmRevokeBtn.click({ force: true });
    check('6-INVITE-ROW-LOCK', '邀请码停用二次确认与行级锁阻止重复提交且完成前不改状态',
      st.deleteInviteCalls === 1 && (await firstInviteRow.innerText()).includes('有效'));
    releaseRevoke();
    st.holdRevoke = null;
    await page.waitForFunction(() => !document.querySelector('dialog[open]'));
    await firstInviteRow.getByText('已停用').waitFor();

    // 7. Members: filter, raw quota fail disables save, retry enables, default->null, save fail preserves input, delete
    st.failRawUsers = true;
    await page.goto(`${base}/settings?tab=members`);
    await page.getByRole('heading', { name: '成员' }).waitFor();
    await page.getByLabel('筛选成员').fill('不存在的人');
    await page.getByText('没有匹配的成员').waitFor();
    await page.getByRole('button', { name: '清除筛选' }).click();
    await page.getByText('@alice').waitFor();
    check('7-MEMBER-FILTER-AND-CLEAR', '成员筛选区分无匹配并支持清除筛选', true);

    await page.getByRole('button', { name: '管理' }).nth(1).click();
    await page.getByRole('dialog').waitFor();
    const saveDisabledOnFail = await page.getByRole('button', { name: '保存成员设置' }).isDisabled();
    check('7-MEMBER-RAW-FAIL-DISABLE', '成员原始配额读取失败时禁用保存', saveDisabledOnFail);
    st.failRawUsers = false;
    await page.getByRole('button', { name: '重试读取配额' }).click();
    await page.waitForFunction(() => {
      const btn = Array.from(document.querySelectorAll('button')).find((el) => el.textContent?.includes('保存成员设置'));
      return Boolean(btn && !btn.disabled);
    });

    await page.getByLabel('显示昵称').fill('李同学新昵称');
    await page.getByRole('group', { name: '每日联网搜索上限' }).getByLabel('沿用站点默认').check();
    st.failSaveUser = true;
    await page.getByRole('button', { name: '保存成员设置' }).click();
    await page.getByRole('dialog').locator('form [role="alert"]').waitFor();
    check('7-MEMBER-SAVE-FAIL-PRESERVE', '成员保存失败保留输入', (await page.getByLabel('显示昵称').inputValue()) === '李同学新昵称');
    st.failSaveUser = false;
    await page.getByRole('button', { name: '保存成员设置' }).click();
    await page.waitForFunction(() => !document.querySelector('dialog[open]'));
    const lastPatch = st.patchPayloads[st.patchPayloads.length - 1];
    check('7-MEMBER-NULL-DEFAULT', '恢复站点默认配额提交 null', lastPatch?.body?.daily_web_limit === null && lastPatch?.body?.daily_chat_limit === null);

    // Delete member inside drawer danger zone
    await page.getByRole('button', { name: '管理' }).nth(1).click();
    await page.getByRole('dialog').waitFor();
    await page.getByRole('button', { name: '删除成员账号' }).click();
    await page.getByText(/确定永久删除账号/).waitFor();
    await page.getByRole('button', { name: '确认删除' }).click();
    await page.waitForFunction(() => !document.querySelector('dialog[open]'));
    check('7-MEMBER-DELETE', '详情独立操作区删除成员写明对象与影响并更新列表', !(await page.locator('main').innerText()).includes('@alice'));

    // 8. Feedback: expand item then resolve with row lock
    await page.goto(`${base}/settings?tab=feedback`);
    await page.getByRole('heading', { name: '用户反馈' }).waitFor();
    check('8-FEEDBACK-COLLAPSED', '反馈默认折叠详情', (await page.getByRole('button', { name: '标记已解决' }).count()) === 0);
    await page.getByRole('button', { name: /功能建议/ }).click();
    await page.getByRole('button', { name: '标记已解决' }).click();
    await page.getByRole('button', { name: '重新打开' }).waitFor();
    check('8-FEEDBACK-RESOLVE', '展开一条反馈后处理并切换为已解决', true);

    // 9. Stale response guard + 403 permission refresh & clear
    let releaseSlowOverview;
    st.holdOverview = () => new Promise((r) => { releaseSlowOverview = r; });
    await page.goto(`${base}/settings?tab=overview`);
    for (let i = 0; i < 80 && !releaseSlowOverview; i += 1) await page.waitForTimeout(25);
    assert.ok(releaseSlowOverview, 'overview request should start');
    await page.locator('nav[aria-label="设置分类"]').getByRole('button', { name: /邀请码/ }).click();
    await page.getByRole('heading', { name: '邀请码' }).waitFor();
    st.failOverview = true;
    releaseSlowOverview();
    st.holdOverview = null;
    await page.waitForTimeout(80);
    check('9-STALE-RESPONSE-IGNORED', '切换分区后过期失败响应被忽略不污染当前视图',
      (await page.getByRole('heading', { name: '邀请码' }).count()) === 1 && (await page.locator('main [role="alert"]').count()) === 0);
    st.failOverview = false;

    st.force403Users = true;
    st.mode = 'member';
    await page.locator('nav[aria-label="设置分类"]').getByRole('button', { name: /成员/ }).click();
    await page.getByRole('heading', { name: '账号与用量' }).waitFor();
    check('9-403-CLEAR-AND-FALLBACK', '后台收到 403 刷新权限、清除管理数据并回退个人设置',
      !(await page.locator('nav[aria-label="设置分类"]').innerText()).includes('站点管理'));
    st.force403Users = false;

    // 10. 390px Mobile + 3 Public Themes + Legacy Fallback + Reduced Motion
    st.mode = 'admin';
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`${base}/settings`);
    await page.getByText('个人设置').waitFor();
    const mobileOverflowList = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    await page.getByRole('button', { name: /成员/ }).click();
    await page.getByRole('button', { name: '返回设置目录' }).waitFor();
    await page.getByLabel('筛选成员').waitFor();
    const mobileMetrics = await page.evaluate(() => {
      const input = document.querySelector('input[type="search"]');
      const backBtn = Array.from(document.querySelectorAll('button')).find((b) => b.textContent.includes('返回设置目录'));
      return {
        overflow: document.documentElement.scrollWidth > window.innerWidth,
        inputFontPx: input ? parseFloat(getComputedStyle(input).fontSize) : 0,
        backHeight: backBtn ? backBtn.getBoundingClientRect().height : 0,
      };
    });
    check('10-MOBILE-390', '390px 先呈现分区列表、进入后显示返回入口、无横向溢出、输入>=16px且触控>=44px',
      !mobileOverflowList && !mobileMetrics.overflow && mobileMetrics.inputFontPx >= 16 && mobileMetrics.backHeight >= 44,
      JSON.stringify(mobileMetrics));

    await page.goto(`${base}/settings?tab=appearance`);
    await page.getByRole('heading', { name: '外观与皮肤' }).waitFor();
    const radios = page.locator('[role="radiogroup"][aria-label="皮肤选择"] [role="radio"]');
    await radios.first().waitFor();
    const radioCount = await radios.count();
    await radios.nth(0).focus();
    await page.keyboard.press('ArrowRight');
    const nightSelected = await radios.nth(1).getAttribute('aria-checked');
    const themeResults = [];
    for (const [idx, tid] of [[0, 'paper'], [1, 'night']]) {
      await radios.nth(idx).click();
      await page.waitForTimeout(160);
      const info = await page.evaluate(() => {
        const panel = document.querySelector('main .rounded-panel');
        const h2 = document.querySelector('main h2');
        const fg = h2 ? getComputedStyle(h2).color : getComputedStyle(document.body).color;
        const bg = panel ? getComputedStyle(panel).backgroundColor : getComputedStyle(document.body).backgroundColor;
        return { theme: document.documentElement.dataset.theme, fg, bg };
      });
      themeResults.push({ tid, ratio: Number(contrast(info.fg, info.bg).toFixed(2)), actual: info.theme });
    }
    const mainText = await page.locator('main').innerText();
    const hasOnlyDevice = mainText.includes('当前设备');
    check('10-TWO-THEMES-AND-KB', '双公开主题(纸墨/夜幕)键盘切换、仅当前设备说明与文本对比度 >=4.5',
      radioCount === 2 && nightSelected === 'true' && themeResults.every((t) => t.actual === t.tid && t.ratio >= 4.5) && hasOnlyDevice,
      JSON.stringify({ radioCount, nightSelected, hasOnlyDevice, themeResults }));

    // Legacy localStorage theme fallback (mist / sunny / cartoon -> paper)
    const fallbacks = [];
    for (const legacy of ['mist', 'sunny', 'cartoon']) {
      await page.evaluate((v) => localStorage.setItem('ui_theme', v), legacy);
      await page.reload();
      await page.getByRole('heading', { name: '外观与皮肤' }).waitFor();
      fallbacks.push(await page.evaluate(() => ({ theme: document.documentElement.dataset.theme, stored: localStorage.getItem('ui_theme') })));
    }
    check('10-LEGACY-THEME-FALLBACK', '旧标识 mist / sunny / cartoon 在 localStorage 中无闪烁迁回 paper',
      fallbacks.every((t) => t.theme === 'paper' && t.stored === 'paper'), JSON.stringify(fallbacks));

    await page.screenshot({ path: path.join(outDir, 'settings-390-paper.png'), fullPage: true });
    check('10-ZERO-PAGEERRORS', '全程无未捕获 pageerror', pageErrors.length === 0, pageErrors.join('; '));

    fs.writeFileSync(outJson, JSON.stringify({ passed: results.every((r) => r.passed), results }, null, 2));
    if (!results.every((r) => r.passed)) process.exitCode = 1;
  } finally {
    if (browser) await browser.close();
    await new Promise((r) => server.httpServer.close(r));
  }
})().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
