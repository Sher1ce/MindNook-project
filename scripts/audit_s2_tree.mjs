// S2 分类树导航：真实后端联调 + 截图验收。
// 只启动自己的 headless Edge，结束时关闭；测试分类失败也会在 finally 里清掉。
import { Browser, sleep } from 'file:///C:/Users/aa159/.agents/skills/design-taste-frontend/scripts/lib/cdp.mjs';
import { mkdirSync, writeFileSync } from 'node:fs';

process.env.CHROME_PATH ||= 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
const ORIGIN = 'http://127.0.0.1:8000';
const API = `${ORIGIN}/api`;
const TEMP_PREFIX = 'S2 临时验收';
const results = [];
const consoleErrors = [];
let subjectRestore = null;

function check(name, condition, detail = '') {
  results.push({ name, pass: Boolean(condition), detail });
  if (!condition) throw new Error(`CHECK FAILED: ${name}${detail ? ` (${detail})` : ''}`);
}

async function waitFor(page, expression, { timeout = 15000, interval = 150 } = {}) {
  const started = Date.now();
  let last = '';
  while (Date.now() - started < timeout) {
    try {
      const value = await page.eval(expression);
      if (value) return value;
      last = JSON.stringify(value);
    } catch (error) { last = error.message; }
    await sleep(interval);
  }
  throw new Error(`waitFor timeout: ${expression}${last ? ` last=${last}` : ''}`);
}

async function api(path, init) {
  const response = await fetch(`${API}${path}`, init);
  const text = await response.text();
  let body = null;
  try { body = text ? JSON.parse(text) : null; } catch { body = text; }
  if (!response.ok) throw new Error(`${init?.method ?? 'GET'} ${path} -> ${response.status} ${text.slice(0, 300)}`);
  return body;
}

function flatten(nodes) {
  return nodes.flatMap((node) => [node, ...flatten(node.children ?? [])]);
}
function find(nodes, name) {
  return flatten(nodes).find((node) => node.name === name) ?? null;
}

async function tree() {
  return api('/categories/tree?include_counts=true&depth=12');
}

async function purgeTemp() {
  const data = await tree();
  const victims = flatten(data.items).filter((node) => node.name.startsWith(TEMP_PREFIX));
  for (const node of victims) {
    await api(`/categories/${encodeURIComponent(node.id)}`, { method: 'DELETE' });
  }
  return victims.length;
}

async function newPage(browser, width, height, mobile = false) {
  const page = await browser.newPage({ width, height, mobile, dsf: 1, reducedMotion: true });
  const off = browser.on(page.sessionId, 'Runtime.consoleAPICalled', (payload) => {
    if (payload.type === 'error') {
      consoleErrors.push((payload.args ?? []).map((arg) => arg.value ?? arg.description ?? '').join(' ').slice(0, 300));
    }
  });
  page.ownConsoleOff = off;
  return page;
}

async function openLibrary(browser, url, width = 1440, height = 1000, mobile = false) {
  const page = await newPage(browser, width, height, mobile);
  await page.goto(`${ORIGIN}${url}`, { settleMs: 900 });
  await page.eval(() => document.fonts.ready);
  return page;
}

async function closePage(page) {
  page.ownConsoleOff?.();
  await page.close();
}

async function clickTreeName(page, name) {
  return page.eval((value) => {
    const panel = document.querySelector('aside[aria-label="分类导航"]');
    const span = [...panel.querySelectorAll('span[title]')].find((node) => node.title === value);
    if (!span) throw new Error(`tree node not found: ${value}`);
    span.closest('button').click();
  }, name);
}

async function openNodeMenu(page, name) {
  await page.eval((value) => {
    const panel = document.querySelector('aside[aria-label="分类导航"]');
    const span = [...panel.querySelectorAll('span[title]')].find((node) => node.title === value);
    if (!span) throw new Error(`tree node not found: ${value}`);
    const row = span.closest('div.flex.items-center');
    const button = row?.querySelector('button[aria-label$="的更多操作"]');
    if (!button) throw new Error(`menu button not found: ${value}`);
    button.click();
  }, name);
  await waitFor(page, `!!document.querySelector('[role="menu"]')`);
}

async function clickIn(page, rootExpression, text) {
  return page.eval(([root, label]) => {
    const scope = root ? document.querySelector(root) : document;
    const button = [...scope.querySelectorAll('button')].find((item) => item.textContent.trim() === label && !item.disabled);
    if (!button) throw new Error(`button not found: ${label}`);
    button.click();
  }, [rootExpression, text]);
}

async function setInput(page, selector, value) {
  return page.eval(([target, next]) => {
    const input = document.querySelector(target);
    if (!input) throw new Error(`input not found: ${target}`);
    const proto = input instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, 'value').set.call(input, next);
    input.dispatchEvent(new Event('input', { bubbles: true }));
  }, [selector, value]);
}

async function clickCategoryTrigger(page) {
  return page.eval(() => {
    const button = [...document.querySelectorAll('button[aria-haspopup="dialog"]')].find((item) => item.innerText.includes('分类：'));
    if (!button) throw new Error('category trigger not found');
    button.click();
  });
}

async function setSelect(page, selector, value) {
  return page.eval(([target, next]) => {
    const select = document.querySelector(target);
    if (!select) throw new Error(`select not found: ${target}`);
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(select, next);
    select.dispatchEvent(new Event('change', { bubbles: true }));
  }, [selector, value]);
}

function audit(page, expression, arg) {
  return page.eval(expression, arg);
}

const browser = await Browser.launch({ extraArgs: ['--disable-extensions'] });
const before = await tree();
const beforeNodes = flatten(before.items);
const math = beforeNodes.find((node) => node.name === '数学');
const linear = beforeNodes.find((node) => node.name === '线性代数');
if (!math || !linear) throw new Error('真实分类树缺少「数学 / 线性代数」');
check('baseline tree has 14 nodes', beforeNodes.length === 14, `got ${beforeNodes.length}`);
mkdirSync('docs/audit', { recursive: true });

await purgeTemp();
try {
  /* ---------- 1. 桌面 paper：树宽度、数量、选中筛选 ---------- */
  const paper = await openLibrary(browser, '/library?theme=paper');
  await waitFor(paper, `!!document.querySelector('aside[aria-label="分类导航"]') && document.body.innerText.includes('高等数学')`);
  const paperState = await audit(paper, `(() => {
    const panel = document.querySelector('aside[aria-label="分类导航"]');
    const nodeMenus = panel.querySelectorAll('button[aria-label$="的更多操作"]').length;
    const names = [...panel.querySelectorAll('span[title]')].map((span) => span.title);
    const sizes = [...panel.querySelectorAll('span')].map((span) => parseFloat(getComputedStyle(span).fontSize)).filter(Number.isFinite);
    return {
      width: panel.getBoundingClientRect().width,
      nodeMenus,
      names,
      theme: document.documentElement.dataset.theme,
      minFont: Math.min(...sizes),
      overflow: document.documentElement.scrollWidth - innerWidth,
      bodyText: document.body.innerText,
      rootSelected: panel.querySelector('button[aria-current="true"]')?.innerText.includes('全部资料') ?? false,
    };
  })()`);
  check('desktop category panel is 240px', paperState.width === 240, String(paperState.width));
  check('desktop renders 14 category nodes', paperState.nodeMenus === 14, String(paperState.nodeMenus));
  check('paper theme applied', paperState.theme === 'paper');
  check('tree text >= 13px', paperState.minFont >= 13, String(paperState.minFont));
  check('paper desktop has no horizontal overflow', paperState.overflow <= 0, String(paperState.overflow));
  check('root shows all-subject/all-document counts', paperState.bodyText.includes('7 学科 · 49 资料'), 'missing 7 学科 · 49 资料');
  check('node shows subject/document counts', paperState.bodyText.includes('1 学科 · 8 资料'), 'missing 1 学科 · 8 资料');
  check('全部资料 root is selected by default', paperState.rootSelected);

  // 展开 / 收起
  await paper.eval(() => document.querySelector('button[aria-label="收起「数学」"]').click());
  await waitFor(paper, `!document.querySelector('aside[aria-label="分类导航"] span[title="高等数学"]')`);
  check('category node collapses its children', true);
  await paper.eval(() => document.querySelector('button[aria-label="展开「数学」"]').click());
  await waitFor(paper, `!!document.querySelector('aside[aria-label="分类导航"] span[title="高等数学"]')`);
  check('category node expands its children', true);

  await clickTreeName(paper, '数学');
  await waitFor(paper, `location.search.includes('category=${math.id}') && document.body.innerText.includes('1 个学科 · 8 份资料 · 1 门课程')`);
  await waitFor(paper, `document.querySelectorAll('.library-doc-grid > *').length === 8`);
  const filtered = await audit(paper, `(() => {
    const equipment = document.querySelector('section[aria-labelledby="equipment-title"]');
    return {
      selected: [...document.querySelectorAll('aside[aria-label="分类导航"] div')].some((row) => row.className.includes('bg-active') && row.innerText.includes('数学')),
      cards: [...equipment.querySelectorAll('a[aria-label^="进入："]')].map((anchor) => anchor.getAttribute('aria-label')),
      docs: document.querySelectorAll('.library-doc-grid > *').length,
    };
  })()`);
  check('clicking 数学 filters the main equipment cards', filtered.cards.length === 2 && filtered.cards.some((label) => label.includes('高等数学')) && !filtered.cards.join(' ').includes('红岩'), JSON.stringify(filtered.cards));
  check('clicking 数学 filters document list to 8', filtered.docs === 8);
  check('selected tree node is highlighted', filtered.selected);
  await audit(paper, `scrollTo(0, 0)`);
  await sleep(500);
  await paper.screenshot({ path: 'docs/audit/s2-tree-paper-1440.png', format: 'png' });

  // 节点「⋯」菜单
  await openNodeMenu(paper, '数学');
  const menu = await audit(paper, `(() => {
    const node = document.querySelector('[role="menu"]');
    const deleteItem = [...node.querySelectorAll('[role="menuitem"]')].find((item) => item.textContent.trim() === '删除分类');
    return { items: [...node.querySelectorAll('[role="menuitem"]')].map((item) => item.textContent.trim()), text: node.innerText, deleteDisabled: deleteItem?.disabled };
  })()`);
  check('node menu has create/rename/move/delete', ['新建子分类', '重命名', '移动', '删除分类'].every((label) => menu.items.includes(label)), JSON.stringify(menu.items));
  check('delete is disabled with a move-out hint', menu.text.includes('请先移空') && menu.deleteDisabled === true, JSON.stringify(menu));
  await sleep(300);
  await paper.screenshot({ path: 'docs/audit/s2-tree-menu-1440.png', format: 'png' });
  await paper.eval(() => document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })));
  await waitFor(paper, `!document.querySelector('[role="menu"]')`);

  // 与现有学科筛选互斥
  await audit(paper, `(() => {
    const strip = document.querySelector('[aria-label="按学科筛选"]');
    const pill = [...strip.querySelectorAll('button')].find((button) => button.innerText.includes('高等数学'));
    pill.click();
  })()`);
  await waitFor(paper, `location.search.includes('subject=0a43099a') && !location.search.includes('category=')`);
  check('subject filter clears category (mutually exclusive)', true);
  await paper.eval(() => {
    const root = [...document.querySelectorAll('aside[aria-label="分类导航"] button')].find((button) => button.innerText.includes('全部资料'));
    root.click();
  });
  await waitFor(paper, `!location.search.includes('subject=')`);

  // 折叠 / 展开 + 记忆
  await paper.eval(() => document.querySelector('button[aria-label="收起分类树"]').click());
  await waitFor(paper, `!!document.querySelector('aside[aria-label="分类导航（已收起）"]')`);
  await waitFor(paper, `Math.round(document.querySelector('aside[aria-label="分类导航（已收起）"]').getBoundingClientRect().width) === 44`);
  const rail = await audit(paper, `document.querySelector('aside[aria-label="分类导航（已收起）"]').getBoundingClientRect().width`);
  check('desktop tree collapses to 44px rail', Math.round(rail) === 44, String(rail));
  await paper.send('Page.reload', {});
  await sleep(1100);
  await waitFor(paper, `!!document.querySelector('aside[aria-label="分类导航（已收起）"]')`);
  check('collapsed state survives reload', true);
  await paper.eval(() => document.querySelector('button[aria-label="展开分类树"]').click());
  await waitFor(paper, `!!document.querySelector('aside[aria-label="分类导航"]')`);
  await waitFor(paper, `Math.round(document.querySelector('aside[aria-label="分类导航"]').getBoundingClientRect().width) === 240`);
  await closePage(paper);

  /* ---------- 2. cartoon 皮肤 ---------- */
  const cartoon = await openLibrary(browser, '/library?theme=cartoon');
  await waitFor(cartoon, `document.documentElement.dataset.theme === 'cartoon' && document.body.innerText.includes('高等数学')`);
  await clickTreeName(cartoon, '数学');
  await waitFor(cartoon, `document.body.innerText.includes('1 个学科 · 8 份资料 · 1 门课程') && document.querySelectorAll('.library-doc-grid > *').length === 8`);
  const cartoonState = await audit(cartoon, `(() => {
    const panel = document.querySelector('aside[aria-label="分类导航"]');
    const selected = [...panel.querySelectorAll('div')].find((row) => row.className.includes('bg-active'));
    return {
      width: panel.getBoundingClientRect().width,
      selectedBg: selected ? getComputedStyle(selected).backgroundColor : '',
      panelBg: getComputedStyle(panel.parentElement).backgroundColor,
      overflow: document.documentElement.scrollWidth - innerWidth,
      names: panel.querySelectorAll('button[aria-label$="的更多操作"]').length,
    };
  })()`);
  check('cartoon tree is 240px and has 14 nodes', cartoonState.width === 240 && cartoonState.names === 14, JSON.stringify(cartoonState));
  check('cartoon selected row has a distinct highlight', cartoonState.selectedBg && cartoonState.selectedBg !== cartoonState.panelBg, `${cartoonState.selectedBg} vs ${cartoonState.panelBg}`);
  check('cartoon desktop has no horizontal overflow', cartoonState.overflow <= 0, String(cartoonState.overflow));
  await audit(cartoon, `scrollTo(0, 0)`);
  await sleep(500);
  await cartoon.screenshot({ path: 'docs/audit/s2-tree-cartoon-1440.png', format: 'png' });
  await closePage(cartoon);

  /* ---------- 3. 390px 移动端底部抽屉 ---------- */
  const mobile = await openLibrary(browser, '/library?theme=paper', 390, 844, true);
  await waitFor(mobile, `!!document.querySelector('button[aria-haspopup="dialog"]') && !document.querySelector('aside[aria-label="分类导航"]')`);
  const mobileClosed = await audit(mobile, `(() => ({
    overflow: document.documentElement.scrollWidth - innerWidth,
    trigger: [...document.querySelectorAll('button[aria-haspopup="dialog"]')].some((button) => button.innerText.includes('分类：')),
  }))()`);
  check('390px shows category trigger instead of desktop aside', mobileClosed.trigger);
  check('390px page has no horizontal overflow', mobileClosed.overflow <= 0, String(mobileClosed.overflow));
  await clickCategoryTrigger(mobile);
  await waitFor(mobile, `!!document.querySelector('[role="dialog"][aria-label="分类导航"]')`);
  const drawer = await audit(mobile, `(() => {
    const node = document.querySelector('[role="dialog"][aria-label="分类导航"]');
    const rect = node.getBoundingClientRect();
    const panel = node;
    return {
      width: rect.width,
      bottom: rect.bottom,
      left: rect.left,
      height: rect.height,
      nodes: node.querySelectorAll('button[aria-label$="的更多操作"]').length,
      overflow: document.documentElement.scrollWidth - innerWidth,
      bodyOverflow: getComputedStyle(document.body).overflow,
    };
  })()`);
  check('mobile drawer is full-width', Math.round(drawer.width) === 390, String(drawer.width));
  check('mobile drawer is anchored to the bottom', Math.abs(drawer.bottom - 844) <= 2, String(drawer.bottom));
  check('mobile drawer lists 14 nodes', drawer.nodes === 14, String(drawer.nodes));
  check('mobile drawer locks body scroll', drawer.bodyOverflow === 'hidden', drawer.bodyOverflow);
  check('390px drawer has no horizontal overflow', drawer.overflow <= 0, String(drawer.overflow));
  await sleep(450); // 等 panel-in 透明度动画结束，避免截到半透明抽屉
  await mobile.screenshot({ path: 'docs/audit/s2-tree-mobile-390.png', format: 'png' });
  // 抽屉内选中后关闭
  await mobile.eval(() => {
    const dialog = document.querySelector('[role="dialog"][aria-label="分类导航"]');
    const span = [...dialog.querySelectorAll('span[title]')].find((node) => node.title === '数学');
    span.closest('button').click();
  });
  await waitFor(mobile, `!document.querySelector('[role="dialog"][aria-label="分类导航"]') && location.search.includes('category=${math.id}')`);
  check('selecting a category from mobile drawer closes it and filters', true);
  await closePage(mobile);

  /* ---------- 3.5 空分类空态：不能误报「资料库还空着」 ---------- */
  const empty = await openLibrary(browser, `/library?theme=paper&category=${linear.id}`);
  await waitFor(empty, `document.querySelectorAll('aside[aria-label="分类导航"] button[aria-label$="的更多操作"]').length === 14`);
  await waitFor(empty, `document.body.innerText.includes('「线性代数」下还没有学科')`);
  const emptyState = await audit(empty, `(() => {
    const strip = document.querySelector('[aria-label="按学科筛选"]');
    return {
      generic: document.body.innerText.includes('开始建立你的资料库'),
      subjectless: document.body.innerText.includes('「线性代数」下还没有学科'),
      pillPressed: strip.querySelector('button').getAttribute('aria-pressed'),
    };
  })()`);
  check('empty category explains it has no subjects', emptyState.subjectless && !emptyState.generic, JSON.stringify(emptyState));
  check('category filter does not highlight the all-subjects pill', emptyState.pillPressed === 'false', String(emptyState.pillPressed));
  await empty.eval(() => {
    const heading = [...document.querySelectorAll('h3')].find((node) => node.innerText.includes('还没有学科'));
    heading?.scrollIntoView({ block: 'center' });
  });
  await sleep(300);
  await empty.screenshot({ path: 'docs/audit/s2-tree-empty-1440.png', format: 'png' });
  await closePage(empty);

  /* ---------- 4. 五皮肤 × 桌面/移动 冒烟 + 现有上传/搜索/列表 ---------- */
  for (const theme of ['paper', 'sunny', 'night', 'mist', 'cartoon']) {
    for (const [width, height] of [[1440, 1000], [390, 844]]) {
      const page = await openLibrary(browser, `/library?theme=${theme}`, width, height, width === 390);
      try {
        await waitFor(page, `document.documentElement.dataset.theme === '${theme}' && (${width === 390 ? `!!document.querySelector('button[aria-haspopup="dialog"]')` : `!!document.querySelector('aside[aria-label="分类导航"]')`})`);
        if (width === 1440) {
          await waitFor(page, `document.querySelectorAll('aside[aria-label="分类导航"] button[aria-label$="的更多操作"]').length === 14`);
          const state = await audit(page, `(() => {
            const panel = document.querySelector('aside[aria-label="分类导航"]');
            return { width: panel.getBoundingClientRect().width, nodes: panel.querySelectorAll('button[aria-label$="的更多操作"]').length, overflow: document.documentElement.scrollWidth - innerWidth };
          })()`);
          check(`${theme} desktop tree 240/14`, state.width === 240 && state.nodes === 14, JSON.stringify(state));
          check(`${theme} desktop no overflow`, state.overflow <= 0, String(state.overflow));
          await clickTreeName(page, '数学');
          await waitFor(page, `document.body.innerText.includes('1 个学科 · 8 份资料 · 1 门课程')`);
        } else {
          await clickCategoryTrigger(page);
          await waitFor(page, `!!document.querySelector('[role="dialog"][aria-label="分类导航"]')`);
          await waitFor(page, `document.querySelectorAll('[role="dialog"][aria-label="分类导航"] button[aria-label$="的更多操作"]').length === 14`);
          const state = await audit(page, `(() => {
            const dialog = document.querySelector('[role="dialog"][aria-label="分类导航"]');
            return { nodes: dialog.querySelectorAll('button[aria-label$="的更多操作"]').length, overflow: document.documentElement.scrollWidth - innerWidth };
          })()`);
          check(`${theme} mobile drawer 14 nodes`, state.nodes === 14, String(state.nodes));
          check(`${theme} mobile no overflow`, state.overflow <= 0, String(state.overflow));
        }
      } finally { await closePage(page); }
    }
  }

  const functional = await openLibrary(browser, '/library?theme=paper');
  await waitFor(functional, `document.querySelectorAll('.library-doc-grid > *').length === 49`);
  check('existing document list still lists all 49 docs', true);
  const upload = await audit(functional, `(() => {
    const zone = document.querySelector('[role="button"][aria-label="上传学习资料"]');
    const input = document.querySelector('input[type="file"]');
    return { zone: !!zone, input: !!input };
  })()`);
  check('upload zone and file input still render', upload.zone && upload.input);
  await setInput(functional, 'input[aria-label="搜索资料"]', '高等数学');
  await waitFor(functional, `location.search.includes('q=') && document.querySelectorAll('.library-doc-grid > *').length > 0`, { timeout: 8000 });
  const search = await audit(functional, `(() => ({ docs: document.querySelectorAll('.library-doc-grid > *').length, failed: document.body.innerText.includes('资料加载失败') }))()`);
  check('search still returns results without failure', search.docs > 0 && !search.failed, JSON.stringify(search));
  await closePage(functional);

  /* ---------- 5. 真实分类 CRUD：建 → 改名 → 移到数学下 → 删除 ---------- */
  const crud = await openLibrary(browser, '/library?theme=paper');
  await waitFor(crud, `document.body.innerText.includes('高等数学')`);
  await crud.eval(() => { window.confirm = () => true; });
  // 移动目标必须排除自身和整棵子树
  await openNodeMenu(crud, '数学');
  await clickIn(crud, '[role="menu"]', '移动');
  await waitFor(crud, `!!document.querySelector('dialog[open] select[aria-label="目标父分类"]')`);
  const mathMoveOptions = await audit(crud, `[...document.querySelectorAll('dialog[open] select[aria-label="目标父分类"] option')].map((option) => option.value)`);
  const higherMath = find(beforeNodes, '高等数学');
  check('move dialog excludes self and descendants', !mathMoveOptions.includes(math.id) && !mathMoveOptions.includes(higherMath.id), JSON.stringify(mathMoveOptions.length));
  await clickIn(crud, 'dialog[open]', '取消');
  await waitFor(crud, `!document.querySelector('dialog[open]')`);
  await crud.eval(() => document.querySelector('button[aria-label="新建根分类"]').click());
  await waitFor(crud, `!!document.querySelector('dialog[open] input[aria-label="分类名称"]')`);
  await setInput(crud, 'dialog[open] input[aria-label="分类名称"]', `${TEMP_PREFIX}分类`);
  await clickIn(crud, 'dialog[open]', '创建');
  await waitFor(crud, `!document.querySelector('dialog[open]') && [...document.querySelectorAll('aside[aria-label="分类导航"] span[title]')].some((span) => span.title === '${TEMP_PREFIX}分类')`);
  const created = find((await tree()).items, `${TEMP_PREFIX}分类`);
  check('temporary category created via UI', Boolean(created));
  check('tree grew to 15 after creation', flatten((await tree()).items).length === 15);

  await openNodeMenu(crud, `${TEMP_PREFIX}分类`);
  await clickIn(crud, '[role="menu"]', '重命名');
  await waitFor(crud, `!!document.querySelector('dialog[open] input[aria-label="分类名称"]')`);
  await setInput(crud, 'dialog[open] input[aria-label="分类名称"]', `${TEMP_PREFIX}-改名`);
  await clickIn(crud, 'dialog[open]', '保存');
  await waitFor(crud, `!document.querySelector('dialog[open]') && [...document.querySelectorAll('aside[aria-label="分类导航"] span[title]')].some((span) => span.title === '${TEMP_PREFIX}-改名')`);
  check('temporary category renamed via UI', Boolean(find((await tree()).items, `${TEMP_PREFIX}-改名`)));

  await openNodeMenu(crud, `${TEMP_PREFIX}-改名`);
  await clickIn(crud, '[role="menu"]', '移动');
  await waitFor(crud, `!!document.querySelector('dialog[open] select[aria-label="目标父分类"]')`);
  const moveTargets = await audit(crud, `[...document.querySelectorAll('dialog[open] select[aria-label="目标父分类"] option')].map((option) => option.value)`);
  check('move dialog excludes self and own subtree', !moveTargets.includes(find((await tree()).items, `${TEMP_PREFIX}-改名`).id), JSON.stringify(moveTargets.length));
  await setSelect(crud, 'dialog[open] select[aria-label="目标父分类"]', math.id);
  await clickIn(crud, 'dialog[open]', '移动');
  await waitFor(crud, `!document.querySelector('dialog[open]')`);
  let moved = null;
  for (let index = 0; index < 20 && !moved; index += 1) {
    moved = find((await tree()).items, `${TEMP_PREFIX}-改名`);
    if (moved?.parent_id === math.id) break;
    moved = null;
    await sleep(200);
  }
  check('temporary category moved under 数学 via UI', moved?.parent_id === math.id, JSON.stringify(moved));

  await openNodeMenu(crud, `${TEMP_PREFIX}-改名`);
  await clickIn(crud, '[role="menu"]', '删除分类');
  await waitFor(crud, `![...document.querySelectorAll('aside[aria-label="分类导航"] span[title]')].some((span) => span.title === '${TEMP_PREFIX}-改名')`, { timeout: 8000 });
  const after = await tree();
  check('temporary category deleted and tree back to 14', flatten(after.items).length === 14 && !find(after.items, `${TEMP_PREFIX}-改名`), String(flatten(after.items).length));

  // 菜单「新建子分类」：在数学下建临时子分类，再删掉
  await openNodeMenu(crud, '数学');
  await clickIn(crud, '[role="menu"]', '新建子分类');
  await waitFor(crud, `!!document.querySelector('dialog[open] input[aria-label="分类名称"]')`);
  const childDialogTitle = await audit(crud, `document.querySelector('dialog[open] h2').innerText`);
  check('create-child dialog names the parent category', childDialogTitle.includes('在「数学」下新建分类'), childDialogTitle);
  await setInput(crud, 'dialog[open] input[aria-label="分类名称"]', `${TEMP_PREFIX}子分类`);
  await clickIn(crud, 'dialog[open]', '创建');
  await waitFor(crud, `!document.querySelector('dialog[open]') && [...document.querySelectorAll('aside[aria-label="分类导航"] span[title]')].some((span) => span.title === '${TEMP_PREFIX}子分类')`);
  const child = find((await tree()).items, `${TEMP_PREFIX}子分类`);
  check('child category created under 数学 via menu', child?.parent_id === math.id, JSON.stringify(child));
  await openNodeMenu(crud, `${TEMP_PREFIX}子分类`);
  await clickIn(crud, '[role="menu"]', '删除分类');
  await waitFor(crud, `![...document.querySelectorAll('aside[aria-label="分类导航"] span[title]')].some((span) => span.title === '${TEMP_PREFIX}子分类')`, { timeout: 8000 });
  const afterChild = await tree();
  check('child category deleted and tree back to 14', flatten(afterChild.items).length === 14 && !find(afterChild.items, `${TEMP_PREFIX}子分类`), String(flatten(afterChild.items).length));
  await closePage(crud);

  /* ---------- 6. 未分类学科：节点菜单移出 → 未分类区归类 ---------- */
  const subjectsBefore = await api('/subjects');
  const network = subjectsBefore.find((subject) => subject.name === '计算机网络');
  check('fixture subject 计算机网络 is assigned to a category', Boolean(network?.category_id), JSON.stringify(network));
  subjectRestore = { id: network.id, categoryId: network.category_id };
  const unassignedPage = await openLibrary(browser, '/library?theme=paper');
  await waitFor(unassignedPage, `document.querySelectorAll('aside[aria-label="分类导航"] button[aria-label$="的更多操作"]').length === 14`);
  await openNodeMenu(unassignedPage, '计算机网络');
  const menuText = await audit(unassignedPage, `document.querySelector('[role="menu"]').innerText`);
  check('node menu lists the direct subject and its 移出 action', menuText.includes('学科归属') && menuText.includes('计算机网络') && menuText.includes('移出'), menuText.slice(0, 200));
  await clickIn(unassignedPage, '[role="menu"]', '移出');
  let unassignedSubject = null;
  for (let index = 0; index < 30; index += 1) {
    unassignedSubject = (await api('/subjects')).find((subject) => subject.id === network.id);
    if (!unassignedSubject?.category_id) break;
    unassignedSubject = null;
    await sleep(200);
  }
  check('menu 移出 clears the subject category', unassignedSubject && !unassignedSubject.category_id, JSON.stringify(unassignedSubject));
  await waitFor(unassignedPage, `document.body.innerText.includes('未分类学科（1）')`);
  check('unassigned area shows the moved-out subject', true);
  const rootTotals = await audit(unassignedPage, `document.querySelector('aside[aria-label="分类导航"]').innerText`);
  check('全部资料 total still includes the unassigned subject', rootTotals.includes('7 学科 · 49 资料'), rootTotals.slice(0, 120));
  await unassignedPage.eval(() => document.querySelector('button[aria-label="把「计算机网络」移动到分类"]').click());
  await waitFor(unassignedPage, `!!document.querySelector('dialog[open] select[aria-label="目标分类"]')`);
  await setSelect(unassignedPage, 'dialog[open] select[aria-label="目标分类"]', network.category_id);
  await clickIn(unassignedPage, 'dialog[open]', '归类');
  let restored = null;
  for (let index = 0; index < 30; index += 1) {
    restored = (await api('/subjects')).find((subject) => subject.id === network.id);
    if (restored?.category_id === network.category_id) break;
    restored = null;
    await sleep(200);
  }
  check('unassigned area assigns the subject back', restored?.category_id === network.category_id, JSON.stringify(restored));
  await waitFor(unassignedPage, `document.body.innerText.includes('未分类学科（0）')`);
  check('unassigned area returns to zero', true);
  await closePage(unassignedPage);

  check('no browser console errors', consoleErrors.length === 0, consoleErrors.join(' | '));

  writeFileSync('docs/audit/s2-tree-checks.json', JSON.stringify({
    checkedAt: new Date().toISOString(),
    baselineNodes: beforeNodes.length,
    baselineMathId: math.id,
    results,
    consoleErrors,
  }, null, 2));

  console.log(JSON.stringify({
    passed: results.filter((item) => item.pass).length,
    failed: results.filter((item) => !item.pass).length,
    total: results.length,
    consoleErrors,
    screenshots: [
      'docs/audit/s2-tree-paper-1440.png',
      'docs/audit/s2-tree-cartoon-1440.png',
      'docs/audit/s2-tree-menu-1440.png',
      'docs/audit/s2-tree-mobile-390.png',
      'docs/audit/s2-tree-empty-1440.png',
    ],
  }, null, 2));
} finally {
  // 失败时也必须清掉临时分类 / 还原学科归属；先尝试再退出，避免污染真实库。
  await purgeTemp().catch((error) => console.error('purgeTemp failed:', error.message));
  if (subjectRestore) {
    await api('/categories/assign', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ subject_id: subjectRestore.id, category_id: subjectRestore.categoryId }),
    }).catch((error) => console.error('subject restore failed:', error.message));
  }
  const final = await tree().catch(() => null);
  if (final) console.error(`FINAL_NODE_COUNT=${flatten(final.items).length}`);
  await browser.close();
}
