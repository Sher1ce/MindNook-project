// Domain: ?. Q8 ??????????????????????????
'use strict';

async function verifySubjectScenarios({
  page, gotoSubjects, reloadSubjects, screenshot, base, shotsDir, report,
  requests, documentRequests, state, expectedGroups, baseSubjects, mastery, courses, eq, ok, fmt, snip,
}) {
  // ---------- B 大类分组 ----------
  const groupSnapshot = () => page.evaluate(() => [...document.querySelectorAll('main section[aria-label="学科分组列表"] h2 > button')].map((button) => {
    const controls = button.getAttribute('aria-controls');
    const panel = controls ? document.getElementById(controls) : null;
    const text = button.innerText.replace(/\s+/g, ' ').trim();
    const stats = text.match(/^(.*?)\s*(\d+) 个学科$/);
    const style = panel ? getComputedStyle(panel) : null;
    return {
      name: stats?.[1] ?? text, count: stats ? Number(stats[2]) : null,
      controls, expanded: button.getAttribute('aria-expanded'), panelHidden: panel?.hidden,
      linked: panel?.tagName === 'UL' && panel.parentElement === button.parentElement.parentElement,
      subjects: panel ? [...panel.children].map((child) => child.matches('li[data-subject]') ? child.dataset.subject : null) : [],
      columns: style?.display === 'grid' ? style.gridTemplateColumns.trim().split(/\s+/).filter((track) => Number.parseFloat(track) > 0).length : 0,
    };
  }));
  const card = (id) => page.locator('main li[data-subject="' + id + '"]');
  const groups = await groupSnapshot();
  const groupsExpected = expectedGroups();
  eq('B1', groupsExpected.length, groups.length);
  eq('B2', groupsExpected.map((group) => group.name), groups.map((group) => group.name));
  eq('B3', groupsExpected.map((group) => group.subjectIds.length), groups.map((group) => group.count));
  eq('B4', groupsExpected.map((group) => group.subjectIds), groups.map((group) => group.subjects));

  const mathButton = page.getByRole('button', { name: /^数学\s*\d+ 个学科$/ });
  await mathButton.press('Space');
  await card('s-calc').waitFor({ state: 'hidden' });
  const mathCollapsed = (await groupSnapshot()).find((group) => group.name === '数学');
  const otherCardVisible = await card('s-py').isVisible();
  await mathButton.press('Enter');
  await card('s-calc').waitFor({ state: 'visible' });
  ok('B5', 'aria-expanded 与 hidden 同步，其他组仍可见，本组可恢复', mathCollapsed?.expanded === 'false'
    && mathCollapsed.panelHidden && otherCardVisible && await mathButton.getAttribute('aria-expanded') === 'true',
  fmt({ mathCollapsed, otherCardVisible }));

  state.calcCategory = 'cat-py';
  await reloadSubjects();
  const groupedStats = (items) => items.map(({ name, subjectIds }) => ({ name, subjects: subjectIds, count: subjectIds.length }));
  const regrouped = await groupSnapshot();
  eq('B6', groupedStats(expectedGroups()), regrouped.map(({ name, subjects, count }) => ({ name, subjects, count })));
  state.calcCategory = 'cat-calc';
  await reloadSubjects();

  // ---------- C 语义化卡片与卡片内容 ----------
  const cardSnapshot = () => page.locator('main [data-subject]').evaluateAll((cards) => cards.map((element) => {
    const style = getComputedStyle(element);
    const palette = document.createElement('span').style;
    palette.backgroundColor = style.getPropertyValue('--ground').trim();
    palette.borderColor = style.getPropertyValue('--border').trim();
    const widths = [style.borderTopWidth, style.borderRightWidth, style.borderBottomWidth, style.borderLeftWidth];
    return {
      id: element.dataset.subject,
      level: element.tagName, panel: element.parentElement.id,
      documents: element.querySelector('[data-metric="documents"]')?.textContent.trim(),
      background: style.backgroundColor, border: style.borderColor, radius: style.borderTopLeftRadius,
      themed: style.backgroundColor === palette.backgroundColor && style.borderColor === palette.borderColor
        && widths.every((width) => width === widths[0] && Number.parseFloat(width) > 0)
        && style.borderTopLeftRadius === style.getPropertyValue('--radius-panel').trim() && Number.parseFloat(style.borderTopLeftRadius) > 0,
    };
  }));
  const cards = await cardSnapshot();
  eq('C1', groupsExpected.flatMap((group) => group.subjectIds.map((id) => ({ id, level: 'LI', panel: 'subject-group-' + group.id }))),
    cards.map(({ id, level, panel }) => ({ id, level, panel })));
  ok('C2', '每张卡片使用面板底色、均匀边框及面板圆角', cards.length > 0 && cards.every((item) => item.themed), snip(fmt(cards)));
  const calcMetrics = await card('s-calc').evaluate((element) => {
    const progress = element.querySelector('[role="progressbar"]');
    return {
      knowledge: element.querySelector('[data-metric="knowledge"]')?.textContent.trim(),
      progress: ['aria-label', 'aria-valuemin', 'aria-valuemax', 'aria-valuenow'].map((attr) => progress?.getAttribute(attr)),
      due: element.querySelector('[data-metric="due"]')?.textContent.trim(),
      activity: element.querySelector('time[data-metric="activity"]')?.dateTime,
    };
  });
  const documents = Object.fromEntries(baseSubjects.map((subject) => [subject.id, subject.document_count + ' 份资料']));
  eq('C4', { documents, knowledge: '40 个知识点', progress: ['掌握度 50%', '0', '100', '50'], due: '3 项复习到期', activity: mastery.points[0].last_activity_at },
    { documents: Object.fromEntries(cards.map((item) => [item.id, item.documents])), ...calcMetrics });

  const linkChecks = await Promise.all(baseSubjects.map(async ({ id, name }) => {
    const item = card(id);
    const href = '/subjects/' + encodeURIComponent(id);
    const titleLink = item.getByRole('heading', { level: 3, name, exact: true }).getByRole('link', { name, exact: true });
    const entryLink = item.getByRole('link', { name: '进入学科：' + name, exact: true });
    const menu = item.getByRole('button', { name: name + '的操作', exact: true });
    return await titleLink.count() === 1 && await titleLink.getAttribute('href') === href
      && await entryLink.count() === 1 && await entryLink.getAttribute('href') === href
      && await menu.count() === 1 && await menu.getAttribute('aria-haspopup') === 'menu';
  }));
  ok('C5', '每张卡片有同名标题链接、具名详情入口与操作菜单按钮', linkChecks.every(Boolean), fmt(linkChecks));
  ok('C6', '每个组头 aria-controls 指向本组的唯一列表面板，默认展开',
    groups.length === groupsExpected.length && groups.every((group) => group.linked && group.expanded === 'true' && group.panelHidden === false)
    && new Set(groups.map((group) => group.controls)).size === groups.length, snip(fmt(groups), 420));

  // ---------- D 卡片内课程预览、折叠和跳转 ----------
  const courseSnapshot = (subjectId) => card(subjectId).evaluate((element) => {
    const toggle = element.querySelector('[data-course-toggle]');
    const list = element.querySelector('ul[aria-label]');
    return {
      text: toggle?.innerText.trim(), expanded: toggle?.getAttribute('aria-expanded'),
      controls: toggle?.getAttribute('aria-controls'), listId: list?.id, label: list?.getAttribute('aria-label'),
      links: [...element.querySelectorAll('a[href^="/courses/"]')].filter((link) => link.getClientRects().length > 0).map((link) => ({
        href: link.getAttribute('href'), nested: link.closest('li')?.parentElement === list,
      })),
    };
  });
  const courseHrefs = (subjectId) => courses.filter((course) => course.subject_id === subjectId).map((course) => '/courses/' + course.id);
  const visibleHrefs = ({ links }) => links.map((link) => link.href);
  const pyCourses = courseHrefs('s-py');
  const pyPreview = pyCourses.slice(0, 2);
  const pyBefore = await courseSnapshot('s-py');
  const calcBefore = await courseSnapshot('s-calc');
  ok('D1', '展开按钮有课程数量和 aria-expanded=false，aria-controls 指向本卡片具名列表',
    pyBefore.text === '另有 ' + (pyCourses.length - pyPreview.length) + ' 门课程'
    && pyBefore.expanded === 'false' && Boolean(pyBefore.controls) && pyBefore.controls === pyBefore.listId
    && pyBefore.label === baseSubjects.find((subject) => subject.id === 's-py').name + '的课程', fmt(pyBefore));
  eq('D2', pyPreview, visibleHrefs(pyBefore));

  const pyToggle = card('s-py').locator('button[data-course-toggle]');
  const extraCourse = card('s-py').locator('a[href="' + pyCourses.at(-1) + '"]');
  await pyToggle.press('Enter');
  await extraCourse.waitFor({ state: 'visible' });
  const pyExpanded = await courseSnapshot('s-py');
  eq('D3', { expanded: 'true', links: pyCourses.map((href) => ({ href, nested: true })) },
    { expanded: pyExpanded.expanded, links: pyExpanded.links }, pyExpanded.text);
  eq('D4', groupsExpected.map((group) => group.subjectIds), (await groupSnapshot()).map((group) => group.subjects));
  const english = await courseSnapshot('s-en');
  const linear = await courseSnapshot('s-lin');
  eq('D5', [{ links: courseHrefs('s-en'), hasToggle: false }, { links: [], hasToggle: false }],
    [english, linear].map((item) => ({ links: visibleHrefs(item), hasToggle: Boolean(item.expanded) })));
  eq('D6', calcBefore, await courseSnapshot('s-calc'));
  await screenshot('q8-verify-courses-expanded.png');

  await pyToggle.click();
  await extraCourse.waitFor({ state: 'hidden' });
  const pyCollapsed = await courseSnapshot('s-py');
  eq('D7', { expanded: 'false', links: pyPreview }, { expanded: pyCollapsed.expanded, links: visibleHrefs(pyCollapsed) });
  eq('D8', 0, await page.locator('main a[href="/courses/course-orphan"]').count());
  const linkedCourse = courses.find((course) => course.id === 'course-py-1');
  const targetCourse = '/courses/' + linkedCourse.id;
  await card('s-py').getByRole('link', { name: new RegExp(linkedCourse.title) }).click();
  await page.waitForURL(base + targetCourse);
  await page.getByRole('heading', { level: 1, name: linkedCourse.title, exact: true }).waitFor();
  ok('D9', targetCourse + ' 渲染对应课程标题', requests.includes('/api' + targetCourse), page.url(), linkedCourse.title);
  await gotoSubjects();

  // ---------- E 未分类入口（数据显隐 + 真实数量） ----------
  const unclassifiedSnapshot = () => page.evaluate(() => {
    const links = [...document.querySelectorAll('main a[href="/library?subject=none"]')];
    const link = links[0] || null;
    const groupSection = [...document.querySelectorAll('main section')].find((section) => section.querySelector('h2 button[aria-controls]'));
    const text = link ? (link.innerText || '').replace(/\s+/g, ' ').trim() : null;
    const match = text ? text.match(/(\d+)\s*份/) : null;
    return {
      count: links.length,
      visible: link ? Boolean(link.offsetWidth || link.offsetHeight || link.getClientRects().length) : false,
      text,
      number: match ? Number(match[1]) : null,
      href: link ? link.getAttribute('href') : null,
      inGroupSection: Boolean(groupSection && link && groupSection.contains(link)),
      html: link ? link.outerHTML.slice(0, 260) : null,
    };
  });
  const looseTwo = await unclassifiedSnapshot();
  ok('E1', '恰好 1 个链接、可见、href=/library?subject=none', looseTwo.count === 1 && looseTwo.visible && looseTwo.href === '/library?subject=none', `count=${looseTwo.count}，visible=${looseTwo.visible}，href=${looseTwo.href}`, snip(looseTwo.html));
  ok('E2', '链接写出「未分类资料」与真实数量 2 份（mock 返回 2 条）', looseTwo.number === 2 && (looseTwo.text || '').includes('未分类资料') && (looseTwo.text || '').includes('2 份'), `text=${snip(looseTwo.text)}，解析数量=${looseTwo.number}`, snip(looseTwo.html));
  ok('E6', '未分类入口不在分组列表 section 内（页面级入口）', looseTwo.inGroupSection === false, `在分组 section 内=${looseTwo.inGroupSection}`, snip(looseTwo.html));

  state.unclassifiedCount = 1;
  await reloadSubjects();
  const looseOne = await unclassifiedSnapshot();
  ok('E3', '数量改为 1 后链接显示 1 份（不是固定文案）', looseOne.number === 1 && (looseOne.text || '').includes('1 份'), `text=${snip(looseOne.text)}，解析数量=${looseOne.number}`, snip(looseOne.html));

  state.unclassifiedCount = 0;
  const docRequestsBeforeZero = documentRequests.length;
  await reloadSubjects();
  const looseZero = await unclassifiedSnapshot();
  const mainText = await page.locator('main').innerText();
  const zeroGroups = await groupSnapshot();
  ok('E4', '未分类为 0 时链接消失且页面无「未分类资料」文案', looseZero.count === 0 && !mainText.includes('未分类资料'), `links=${looseZero.count}，文案出现=${mainText.includes('未分类资料')}`, snip(looseZero.html || '无链接'));
  const zeroRequested = documentRequests.length > docRequestsBeforeZero;
  const unassignedGroupKept = zeroGroups.some((group) => group.name === '未分类学科' && group.subjects.includes('s-free')) && await card('s-free').isVisible();
  ok('E5', '重新请求未分类资料接口，未分类学科组和卡片继续显示', zeroRequested && unassignedGroupKept,
    fmt({ zeroRequested, unassignedGroupKept, groups: zeroGroups.map((group) => group.name) }));
  await screenshot('q8-verify-unclassified-empty.png');
  state.unclassifiedCount = 2;
  await reloadSubjects();

  // ---------- F 响应式、皮肤与截图 ----------
  const layouts = [];
  for (const [width, columns] of [[1440, 3], [1024, 2], [768, 2], [390, 1]]) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 1000 });
    const groupColumns = (await groupSnapshot()).map((group) => group.columns);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    layouts.push({ width, columns, groupColumns, overflow });
  }
  ok('C3', '各组按视口宽度切换为 3/2/2/1 列网格', layouts.every(({ columns, groupColumns }) =>
    groupColumns.length === groupsExpected.length && groupColumns.every((actual) => actual === columns)), fmt(layouts));
  ok('F1', '各宽度的页面 scrollWidth ≤ innerWidth', layouts.every((layout) => !layout.overflow), fmt(layouts));

  const mobileCardVisible = await card('s-calc').isVisible();
  await pyToggle.click();
  await extraCourse.waitFor({ state: 'visible' });
  const mobileCourses = await courseSnapshot('s-py');
  ok('F2', '390px 下学科卡片可见，展开后显示全部课程', mobileCardVisible && mobileCourses.expanded === 'true'
    && visibleHrefs(mobileCourses).join(',') === pyCourses.join(','), fmt({ mobileCardVisible, mobileCourses }));
  await screenshot('q8-verify-mobile-390.png');

  await page.setViewportSize({ width: 1440, height: 1000 });
  const themes = [];
  for (const theme of ['paper', 'sunny', 'night', 'mist', 'cartoon']) {
    await gotoSubjects(theme);
    const current = await page.locator('html').getAttribute('data-theme');
    const themeCards = await cardSnapshot();
    themes.push({ theme, current, cards: themeCards.length, mismatched: themeCards.filter((item) => !item.themed).map((item) => item.id) });
  }
  ok('F4', '每套皮肤生效且所有卡片遵循该皮肤的面板样式', themes.every((theme) => theme.current === theme.theme
    && theme.cards === baseSubjects.length && theme.mismatched.length === 0), fmt(themes));
  await screenshot('q8-verify-cartoon.png');
  ok('F3', '本次生成 5 张截图且均 >5KB', report.screenshots.length === 5 && report.screenshots.every((shot) => shot.bytes > 5000), fmt(report.screenshots), shotsDir);
}

module.exports = { verifySubjectScenarios };
