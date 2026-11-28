// Domain: ?. Q6 ??????????????????????
'use strict';

const fs = require('node:fs');
const path = require('node:path');

const THEMES = ['paper', 'sunny', 'night', 'mist', 'cartoon'];
const SCREENSHOTS = [
  'home-verify-1280-paper.png',
  'home-verify-1280-night.png',
  'home-verify-1280-cartoon.png',
  'home-verify-390-paper.png',
  'home-verify-1280-pending-empty.png',
];

/** 六档掌握度 → 0–1 权重（产品口径），由 mock 状态独立算期望百分比，不读实现源码。 */
const STAGE_WEIGHT = { 没接触过: 0, 见过: 0.2, 能跟做: 0.4, 能独立做: 0.6, 熟练稳定: 0.8, 能讲明白: 1 };
function percentOf(points) {
  if (!points.length) return null;
  return Math.round((points.reduce((sum, point) => sum + (STAGE_WEIGHT[point.understanding_status] ?? 0), 0) / points.length) * 100);
}
function expectedBadges(points) {
  const bySubject = new Map();
  for (const point of points) {
    if (!point.subject_id) continue;
    bySubject.set(point.subject_id, [...(bySubject.get(point.subject_id) ?? []), point]);
  }
  const scoped = (ids) => ids.flatMap((id) => bySubject.get(id) ?? []);
  const map = {};
  const put = (name, value) => { if (value !== null && value > 0) map[name] = `掌握度 ${value}%`; };
  put('全部资料', percentOf(points));
  put('数学', percentOf(scoped(['s-calc', 's-lin'])));
  put('高等数学', percentOf(scoped(['s-calc'])));
  put('计算机', percentOf(scoped(['s-py'])));
  put('Python', percentOf(scoped(['s-py'])));
  put('英语', percentOf(scoped(['s-en'])));
  return map;
}

async function verifyPendingBadgesAndLayout({
  page, gotoHome, screenshot, state, pointsNow, PLAN, ok, snip, frontend, repoRoot, shotsDir,
}) {
  const sourceFilesToScan = [
    'src/components/home/ContinueLearningStrip.tsx',
    'src/components/home/PendingPanel.tsx',
    'src/utils/mastery.ts',
    'src/pages/LibraryPage.tsx',
    'src/components/category/CategoryTreePanel.tsx',
    'src/components/category/LibraryCategoryLayout.tsx',
  ].map((file) => path.join(frontend, file));

  // D1：待处理有数据时三行齐全。
  const pendingInfo = await page.evaluate(() => {
    const section = document.querySelector('main section[aria-labelledby="pending-title"]');
    if (!section) return null;
    return {
      heading: section.querySelector('h2')?.innerText.trim() ?? null,
      badge: section.innerText.includes('3 类'),
      rows: [...section.querySelectorAll('li')].map((row) => ({
        text: (row.innerText || '').replace(/\s+/g, ' ').trim(),
        link: [...row.querySelectorAll('a')].map((anchor) => ({ href: anchor.getAttribute('href'), text: (anchor.innerText || '').trim(), label: anchor.getAttribute('aria-label') })),
      })),
    };
  });
  const pendingLabels = pendingInfo?.rows.map((row) => row.text.split(' ')[0]) ?? [];
  const pendingLinks = pendingInfo?.rows.map((row) => row.link[0]) ?? [];
  const pendingOk = Boolean(pendingInfo) && pendingInfo.rows.length === 3 && pendingInfo.badge
    && pendingLabels.join('|') === '到期复习|待确认归类|解析失败'
    && pendingInfo.rows[0].text.includes('4 项') && pendingInfo.rows[1].text.includes('1 份') && pendingInfo.rows[2].text.includes('1 份')
    && pendingLinks[0]?.href === '/practice?tab=review' && pendingLinks[0]?.text === '去复习'
    && pendingLinks[1]?.href === '/library' && pendingLinks[2]?.href === '/library'
    && (pendingLinks[0]?.label || '').includes('4 项');
  ok('D1', PLAN[11].name, '待处理 3 行：到期复习 4 项→/practice?tab=review；待确认归类 1 份→/library；解析失败 1 份→/library', pendingOk, `rows=${pendingInfo?.rows.length}，badge=${pendingInfo?.badge}，labels=${pendingLabels.join('|')}，links=${pendingLinks.map((link) => link.href).join(',')}`, snip(pendingInfo?.rows.map((row) => row.text).join(' || '), 320));

  // E1：分类树徽章（有数据）——百分比由 mock 状态独立算。
  const badgeInfo = () => page.evaluate(() => {
    const aside = document.querySelector('aside[aria-label="分类导航"]');
    if (!aside) return null;
    return [...aside.querySelectorAll('span[aria-label^="掌握度 "]')].map((chip) => {
      const button = chip.closest('button');
      return { name: button?.querySelector('span')?.textContent?.trim() ?? null, value: chip.getAttribute('aria-label') };
    });
  });
  const badgesMixed = await badgeInfo();
  const badgeMap = Object.fromEntries((badgesMixed ?? []).map((badge) => [badge.name, badge.value]));
  const expectedMixed = expectedBadges(pointsNow());
  const badgesMixedOk = Boolean(badgesMixed) && badgesMixed.length === 3
    && JSON.stringify(badgeMap) === JSON.stringify(expectedMixed)
    && badgeMap['数学'] === '掌握度 70%' && badgeMap['高等数学'] === '掌握度 70%' && badgeMap['全部资料'] === '掌握度 47%';
  ok('E1', PLAN[13].name, '数学 70%、高等数学 70%、全部资料 47%，计算机/英语无徽章，共 3 枚', badgesMixedOk, `实际=${JSON.stringify(badgeMap)}，期望=${JSON.stringify(expectedMixed)}`, '百分比由 mock 六档状态独立计算：s-calc=(0.6+0.8)/2；root=(1.4+0)/3');

  // F1/F2：五皮肤（1280）——主题生效、无横向溢出、运行时颜色随主题变化。
  const themeResults = [];
  const themeColors = {};
  for (const theme of THEMES) {
    await page.setViewportSize({ width: 1280, height: 1000 });
    await gotoHome(theme);
    const result = await page.evaluate(() => {
      const section = document.querySelector('main section[aria-labelledby="continue-learning-title"]');
      const style = section ? getComputedStyle(section) : null;
      return {
        theme: document.documentElement.getAttribute('data-theme'),
        overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
        background: style?.backgroundColor ?? null,
        color: style?.color ?? null,
        pending: Boolean(document.querySelector('main section[aria-labelledby="pending-title"]')),
      };
    });
    themeResults.push({ expected: theme, domTheme: result.theme, overflow: result.overflow, pending: result.pending });
    themeColors[theme] = { background: result.background, color: result.color };
    if (theme === 'night') await screenshot('home-verify-1280-night.png');
    if (theme === 'cartoon') await screenshot('home-verify-1280-cartoon.png');
  }
  const themesOk = themeResults.length === THEMES.length
    && themeResults.every((result) => result.domTheme === result.expected && result.overflow === false && result.pending === true);
  ok('F1', PLAN[17].name, '五个皮肤 data-theme 全部生效、1280 均无横向溢出、三块完整（含待处理）', themesOk, `主题=${themeResults.map((result) => `${result.expected}:${result.overflow ? '溢出' : 'ok'}`).join(' | ')}`, themeResults.map((result) => `${result.expected}→dom=${result.domTheme}`).join(' ; '));

  const colorMatches = [];
  for (const file of sourceFilesToScan) {
    if (!fs.existsSync(file)) { colorMatches.push(`${path.relative(repoRoot, file)}:缺失`); continue; }
    const source = fs.readFileSync(file, 'utf8');
    const matches = source.match(/#[0-9a-fA-F]{3,8}\b|\brgba?\([^)]*\)|\bhsla?\([^)]*\)/g) || [];
    if (matches.length) colorMatches.push(`${path.relative(repoRoot, file)}:${matches.join(',')}`);
  }
  // 注意：夜幕是「浅灰画布 + 深色侧栏」，内容底色本来就是白色，不能拿 paper/night 的背景色是否相同当判据。
  // 正确判据：新组件源码无硬编码色 + 五皮肤实际计算色随 token 变化（至少 3 种签名）。
  const colorSignatures = new Set(themeResults.map((result) => `${themeColors[result.expected]?.background}|${themeColors[result.expected]?.color}`));
  const runtimeThemed = colorSignatures.size >= 3 && themeColors.paper?.color !== themeColors.night?.color;
  ok('F2', PLAN[18].name, 'Q6 组件源码无硬编码 hex/rgb/hsl；五皮肤区块计算色至少 3 种签名且纸墨/夜幕文字色不同（走主题 token）', colorMatches.length === 0 && runtimeThemed, `源码命中=${colorMatches.join(' ; ') || '无'}；计算色签名=${colorSignatures.size} 种`, `${[...colorSignatures].join(' ; ')}；theme.ts 仅作元数据（未扫描）`);

  // D2：零数据时待处理整块不渲染。
  state.documents = 'zero';
  state.reviewDue = 0;
  await page.setViewportSize({ width: 1280, height: 1000 });
  await gotoHome('paper');
  const zeroPending = await page.evaluate(() => {
    const section = document.querySelector('main section[aria-labelledby="pending-title"]');
    const mainText = document.querySelector('main')?.innerText || '';
    const overview = [...document.querySelectorAll('main details')].find((details) => (details.innerText || '').includes('学习总览'));
    const position = (element) => { if (!element) return null; const box = element.getBoundingClientRect(); return Math.round(box.top + window.scrollY); };
    return {
      pending: Boolean(section),
      text: mainText.includes('待处理'),
      today: position(document.querySelector('main section[aria-labelledby="today-tasks-title"]')),
      continueLearning: position(document.querySelector('main section[aria-labelledby="continue-learning-title"]')),
      overview: position(overview),
      badges: document.querySelectorAll('aside[aria-label="分类导航"] span[aria-label^="掌握度 "]').length,
    };
  });
  const zeroPendingOk = zeroPending.pending === false && zeroPending.text === false
    && zeroPending.today !== null && zeroPending.continueLearning !== null && zeroPending.overview !== null
    && zeroPending.today < zeroPending.continueLearning && zeroPending.continueLearning < zeroPending.overview;
  ok('D2', PLAN[12].name, '待处理 section 与「待处理」文案都不存在；今日任务、继续学习、学习总览仍在且顺序正确；混合知识点下徽章仍 3 枚', zeroPendingOk && zeroPending.badges === 3, `pending=${zeroPending.pending}，text=${zeroPending.text}，Y=${zeroPending.today}/${zeroPending.continueLearning}/${zeroPending.overview}，badges=${zeroPending.badges}`, 'mock: review_due=0 且无待确认/解析失败资料');
  await screenshot('home-verify-1280-pending-empty.png');

  // E2：无知识点数据 → 无徽章。
  state.points = 'none';
  state.documents = 'full';
  state.reviewDue = 4;
  await gotoHome('paper');
  const badgesNone = await badgeInfo();
  const categoryStillThere = await page.evaluate(() => Boolean([...document.querySelectorAll('aside[aria-label="分类导航"] button')].find((button) => (button.innerText || '').includes('数学'))));
  ok('E2', PLAN[14].name, '知识点为空时徽章 0 枚，但分类节点（数学）仍在渲染', (badgesNone?.length ?? -1) === 0 && categoryStillThere, `badges=${badgesNone?.length}，数学节点=${categoryStillThere}`, 'mock: /api/knowledge-points → []');

  // E3：全「没接触过」→ 0% 不显示。
  state.points = 'untouched';
  await gotoHome('paper');
  const badgesUntouched = await badgeInfo();
  ok('E3', PLAN[15].name, '所有知识点都是「没接触过」（0%）时徽章 0 枚', (badgesUntouched?.length ?? -1) === 0, `badges=${badgesUntouched?.length}`, 'mock: 3 个知识点 understanding_status=没接触过，权重 0 → categoryMasteryPercents 不入表');

  // E4：恢复混合数据 → 徽章重新出现（反静态渲染）。
  state.points = 'mixed';
  await gotoHome('paper');
  const badgesRestored = await badgeInfo();
  const restoredMap = Object.fromEntries((badgesRestored ?? []).map((badge) => [badge.name, badge.value]));
  ok('E4', PLAN[16].name, '切回混合数据后徽章重新出现，数值与首次一致（数学 70%）', (badgesRestored?.length ?? -1) === 3 && restoredMap['数学'] === '掌握度 70%', `badges=${badgesRestored?.length}，数学=${restoredMap['数学']}`, JSON.stringify(restoredMap));

  // F3：390px。
  await page.setViewportSize({ width: 390, height: 844 });
  await gotoHome('paper');
  const mobile = await page.evaluate(() => {
    const overflow = document.documentElement.scrollWidth > window.innerWidth + 1;
    const box = (selector) => {
      const element = document.querySelector(selector);
      if (!element) return null;
      const rect = element.getBoundingClientRect();
      return { left: Math.round(rect.left), right: Math.round(rect.right), width: Math.round(rect.width) };
    };
    return {
      overflow,
      today: box('main section[aria-labelledby="today-tasks-title"]'),
      continueLearning: box('main section[aria-labelledby="continue-learning-title"]'),
      pending: box('main section[aria-labelledby="pending-title"]'),
      continueItems: document.querySelectorAll('main section[aria-labelledby="continue-learning-title"] li').length,
      viewport: window.innerWidth,
    };
  });
  const mobileFits = [mobile.today, mobile.continueLearning, mobile.pending].every((item) => item && item.right <= mobile.viewport + 1 && item.width > 0);
  ok('F3', PLAN[19].name, '390px scrollWidth 不超宽，三块都在视口内且继续学习 2 项可读', mobile.overflow === false && mobileFits && mobile.continueItems === 2, `overflow=${mobile.overflow}，today=${JSON.stringify(mobile.today)}，continue=${JSON.stringify(mobile.continueLearning)}，pending=${JSON.stringify(mobile.pending)}`, `viewport=${mobile.viewport}`);
  await screenshot('home-verify-390-paper.png');

  // F4：5 张截图落盘。
  const screenshotChecks = SCREENSHOTS.map((name) => {
    const file = path.join(shotsDir, name);
    return { name, exists: fs.existsSync(file), bytes: fs.existsSync(file) ? fs.statSync(file).size : 0 };
  });
  ok('F4', PLAN[20].name, '5 张截图都存在且 >5KB', screenshotChecks.every((item) => item.exists && item.bytes > 5000), screenshotChecks.map((item) => `${item.name}:${item.bytes}B`).join(' | '), shotsDir);
}

module.exports = { verifyPendingBadgesAndLayout };
