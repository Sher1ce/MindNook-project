// Q5 资料库验收的 mock 数据与断言清单（从 frontend_library_verify.cjs 拆出，保证单文件 ≤600 行）。
'use strict';

const PLAN = [
  { id: 'ENV1', name: 'dist 晚于资料库交付源文件且含现行组件标记' },
  { id: 'ENV2', name: '临时 preview 端口，不与 8000 同源' },
  { id: 'ENV3', name: '全部业务请求被 mock 拦截，外部请求为 0' },
  { id: 'ENV4', name: '页面脚本错误与控制台错误为 0' },
  { id: 'A1', name: '无卡片网格，存在扁平资料列表与左侧分类树' },
  { id: 'A2', name: '分类树筛选生效且可返回全部资料' },
  { id: 'A3', name: '点击资料行打开右侧预览抽屉并含详情入口' },
  { id: 'A4', name: '扁平列表展示元数据与解析失败/警告/可合并徽章' },
  { id: 'B1', name: '状态筛选生效且写入 URL' },
  { id: 'B2', name: '类型筛选生效并与状态共存于 URL' },
  { id: 'B3', name: '5 类异常筛选齐全；异常筛选生效且空结果态正确' },
  { id: 'B4', name: '排序生效（按片段数）且写入/移除 URL' },
  { id: 'B5', name: '清空筛选恢复全量并移除 URL 参数' },
  { id: 'C1', name: '详情独立路由 /library/document/:id 可直接打开' },
  { id: 'C2', name: '旧 ?document= 自动重定向到详情路由' },
  { id: 'C3', name: '筛选状态经预览抽屉→详情返回后复原' },
  { id: 'D1', name: '多选后出现批量操作条（已选数量与五个动作）' },
  { id: 'D2', name: '批量删除弹二次确认（份数/不可撤销）' },
  { id: 'D3', name: '批量移动弹目标对话框且未选学科不能确认' },
  { id: 'D4', name: '取消确认期间不发出删除/移动请求' },
  { id: 'E1', name: '390px 无横向溢出且工具栏/列表不越界' },
  { id: 'E2', name: '双公开主题(paper/night)生效且无硬编码色' },
  { id: 'F1', name: '5 张证据截图落盘' },
];

const NOW = Date.now();
const hoursAgo = (hours) => new Date(NOW - hours * 3_600_000).toISOString();
const THEMES = ['paper', 'night'];
const SHOTS = [
  'library-verify-1280-paper.png',
  'library-verify-1280-preview-drawer.png',
  'library-verify-1280-filters.png',
  'library-verify-document-detail.png',
  'library-verify-390-paper.png',
];

const subjects = [
  { id: 's-math', name: '高等数学', description: '极限与微积分', document_count: 4, chunk_count: 20, category_id: 'cat-math', color: '#496989', icon: '📐', created_at: hoursAgo(30) },
  { id: 's-py', name: 'Python 编程', description: '网络与并发', document_count: 3, chunk_count: 10, category_id: 'cat-py', color: '#496989', icon: '💻', created_at: hoursAgo(28) },
  { id: 's-en', name: '英语四级', description: '阅读与写作', document_count: 2, chunk_count: 4, category_id: 'cat-en', color: '#496989', icon: '📖', created_at: hoursAgo(26) },
];

const categories = [
  { id: 'cat-math', parent_id: null, name: '数学', sort: 0, subject_count: 1, document_count: 4, children: [] },
  { id: 'cat-py', parent_id: null, name: '计算机', sort: 1, subject_count: 1, document_count: 3, children: [] },
  { id: 'cat-en', parent_id: null, name: '英语', sort: 2, subject_count: 1, document_count: 2, children: [] },
];

const documentBase = {
  filename: null, source_url: null, tags: [], error: null, summary_status: 'none', raw_available: true,
  needs_confirmation: false, warnings: [], chapter_id: null, chapter_name: null,
};

const documents = [
  // 高等数学：第 1 讲有 2 份（折叠组）；第 2 讲单份直接成行；无章节讲义 1 份（未分讲次）。
  { ...documentBase, id: 'doc-m1', title: '第1讲 极限（一）', subject_id: 's-math', subject_name: '高等数学', chapter_id: 'ch-m1', chapter_name: '第 1 讲 极限', source_type: 'pdf', status: 'ready', chunk_count: 12, char_count: 1200, created_at: hoursAgo(2) },
  { ...documentBase, id: 'doc-m2', title: '第1讲 极限（二）', subject_id: 's-math', subject_name: '高等数学', chapter_id: 'ch-m1', chapter_name: '第 1 讲 极限', source_type: 'pdf', status: 'ready', chunk_count: 3, char_count: 300, created_at: hoursAgo(1) },
  { ...documentBase, id: 'doc-m3', title: '第2讲 导数', subject_id: 's-math', subject_name: '高等数学', chapter_id: 'ch-m2', chapter_name: '第 2 讲 导数', source_type: 'txt', status: 'ready', chunk_count: 5, char_count: 500, created_at: hoursAgo(3), warnings: ['OCR 置信度偏低'] },
  { ...documentBase, id: 'doc-m4', title: '第2讲 导数 讲义', subject_id: 's-math', subject_name: '高等数学', source_type: 'md', status: 'ready', chunk_count: 0, char_count: 0, created_at: hoursAgo(4) },
  // Python：标题里的 lesson-03 兜底成同一讲（2 份，且标题主干相同 → 疑似重复）；无章节笔记落在未分讲次。
  { ...documentBase, id: 'doc-p1', title: 'lesson-03 网络编程', subject_id: 's-py', subject_name: 'Python 编程', source_type: 'pdf', status: 'ready', chunk_count: 8, char_count: 800, created_at: hoursAgo(5) },
  { ...documentBase, id: 'doc-p2', title: 'lesson-03 网络编程（续）', subject_id: 's-py', subject_name: 'Python 编程', source_type: 'txt', status: 'ready', chunk_count: 2, char_count: 200, created_at: hoursAgo(6) },
  { ...documentBase, id: 'doc-p3', title: '未命名笔记', subject_id: 's-py', subject_name: 'Python 编程', source_type: 'md', status: 'ready', chunk_count: 0, char_count: 0, created_at: hoursAgo(7), stale: true },
  // 英语：同一章节 2 份（折叠）；一份解析失败（0 片段），一份待确认归类。
  { ...documentBase, id: 'doc-e1', title: '第1讲 阅读 真题', subject_id: 's-en', subject_name: '英语四级', chapter_id: 'ch-en1', chapter_name: '第 1 讲 阅读', source_type: 'pdf', status: 'failed', chunk_count: 0, char_count: 0, created_at: hoursAgo(8) },
  { ...documentBase, id: 'doc-e2', title: '待确认资料', subject_id: 's-en', subject_name: '英语四级', chapter_id: 'ch-en1', chapter_name: '第 1 讲 阅读', source_type: 'md', status: 'ready', chunk_count: 4, char_count: 400, created_at: hoursAgo(9), needs_confirmation: true },
];

const knowledgePoints = [
  { id: 'kp-1', name: '极限的定义', summary: '', detail: '', importance: 1, mastery: 60, understanding_status: '能独立做', subject_id: 's-math', subject_name: '高等数学', wrong_count: 0, review_count: 0, document_ids: ['doc-m1'], last_activity_at: hoursAgo(1), created_at: hoursAgo(20) },
];

const courses = [
  { id: 'course-1', title: '极限基础课', subject_id: 's-math', subject_name: '高等数学', status: 'active', total_lessons: 4, completed_lessons: 1, percent: 25, source_document_ids: ['doc-m1'], created_at: hoursAgo(10) },
];

const stats = { documents: 9, chunks: 34, knowledge_points: 1, subjects: 3, review_due: 0, quizzes: 0, cards: 0 };
const wordbookStats = { total: 10, due_today: 0, new_today: 0, mastered: 2, cet4_total: 0, cet6_total: 0 };
const todaySummary = {
  date: '2026-11-15', generated_at: hoursAgo(0), total: 0, estimated_minutes: 0, completed: false,
  reviews: { count: 0, estimated_minutes: 0, items: [] }, words: { count: 0, estimated_minutes: 0, items: [] },
  knowledge_points: { count: 0, estimated_minutes: 0, items: [] },
};
const plan = { day: '2026-11-15', mode: 'normal', total_minutes: 0, completed_minutes: 0, remaining_minutes: 0, tasks: [] };
const quote = { date: '2026-11-15', favorite: false, quote: { id: 'q-1', text: '温故而知新。', author: '孔子', source: '论语', category: 'inspiration' } };

const sourceFileNames = [
  'src/components/library/DocumentGroupList.tsx',
  'src/components/library/DocumentFilterBar.tsx',
  'src/components/library/BulkActionBar.tsx',
  'src/components/library/BulkMoveDialog.tsx',
  'src/pages/DocumentDetailPage.tsx',
  'src/pages/LibraryPage.tsx',
  'src/utils/documentGroups.ts',
];

function detailOf(doc) {
  return { ...doc, preview: `preview of ${doc.title}` };
}

function handleMockApi(route, base, requests, externalRequests) {
  const request = route.request();
  const method = request.method();
  const url = new URL(request.url());
  if (url.origin !== base) {
    externalRequests.push(url.href);
    return route.abort();
  }
  if (!url.pathname.startsWith('/api/')) return route.continue();
  requests.push({ method, url: `${url.pathname}${url.search}` });
  const reply = (payload) => route.fulfill({ json: payload });
  const endpoint = url.pathname;

  if (endpoint === '/api/auth/status') return reply({ auth_enabled: false, authenticated: false, user: null, quota: null });
  if (endpoint === '/api/system/trial-status') return reply({ active: false });
  if (endpoint === '/api/subjects') return reply(subjects);
  if (endpoint === '/api/categories/tree') return reply({ items: categories, total: categories.length });
  if (endpoint === '/api/stats') return reply(stats);
  if (endpoint === '/api/wordbook/stats') return reply(wordbookStats);
  if (endpoint === '/api/knowledge-points') return reply(knowledgePoints);
  if (endpoint === '/api/courses') return reply(courses);
  if (endpoint === '/api/today') return reply(todaySummary);
  if (endpoint === '/api/learning/plan') return reply(plan);
  if (endpoint === '/api/quotes/today') return reply(quote);
  if (endpoint === '/api/health') return reply({ status: 'ok', version: '4.1', llm_mode: 'fake' });
  if (endpoint === '/api/documents/scopes') return reply([]);
  const contentMatch = endpoint.match(/^\/api\/documents\/([^/]+)\/content$/);
  if (contentMatch) {
    const doc = documents.find((item) => item.id === decodeURIComponent(contentMatch[1]));
    return doc
      ? reply({ document_id: doc.id, text: `正文预览：${doc.title}`, text_clean: `正文预览：${doc.title}`, truncated: false })
      : route.fulfill({ status: 404, json: { detail: '资料不存在' } });
  }
  const weakPagesMatch = endpoint.match(/^\/api\/documents\/([^/]+)\/weak-pages$/);
  if (weakPagesMatch) return reply({ weak_pages: [], warnings: [] });
  const profileMatch = endpoint.match(/^\/api\/documents\/([^/]+)\/profile$/);
  if (profileMatch) {
    return reply({ document_id: decodeURIComponent(profileMatch[1]), role: 'unknown', stage: 'unknown', user_note: '', intent_source: null, source_revision: 1 });
  }
  const detailMatch = endpoint.match(/^\/api\/documents\/([^/]+)$/);
  if (detailMatch) {
    const doc = documents.find((item) => item.id === decodeURIComponent(detailMatch[1]));
    return doc ? reply(detailOf(doc)) : route.fulfill({ status: 404, json: { detail: '资料不存在' } });
  }
  if (endpoint === '/api/documents') {
    const subjectParam = url.searchParams.get('subject_id');
    return reply(subjectParam ? documents.filter((doc) => doc.subject_id === subjectParam) : documents);
  }
  return reply([]);
}

const fs = require('node:fs');
const path = require('node:path');

function walkFiles(dir, out = []) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const target = path.join(dir, entry.name);
    if (entry.isDirectory()) walkFiles(target, out);
    else out.push(target);
  }
  return out;
}

function checkBuildFreshness(frontend) {
  const distIndex = path.join(frontend, 'dist/index.html');
  const featureSourceFiles = [
    'src/pages/LibraryPage.tsx', 'src/components/library/DocumentGroupList.tsx',
    'src/components/library/DocumentFilterBar.tsx', 'src/components/library/DocumentPreviewDrawer.tsx',
    'src/components/library/BulkActionBar.tsx', 'src/components/library/BulkMoveDialog.tsx',
    'src/utils/documentGroups.ts', 'src/App.tsx',
  ].map((file) => path.join(frontend, file));
  const allSourceFiles = [
    ...walkFiles(path.join(frontend, 'src')),
    path.join(frontend, 'index.html'), path.join(frontend, 'vite.config.ts'),
    path.join(frontend, 'tailwind.config.js'), path.join(frontend, 'postcss.config.js'),
  ].filter((file) => fs.existsSync(file));
  const featureNewestMs = Math.max(...featureSourceFiles.filter((file) => fs.existsSync(file)).map((file) => fs.statSync(file).mtimeMs));
  const allNewestMs = Math.max(...allSourceFiles.map((file) => fs.statSync(file).mtimeMs));
  const distMs = fs.existsSync(distIndex) ? fs.statSync(distIndex).mtimeMs : 0;
  const bundleFiles = fs.existsSync(path.join(frontend, 'dist/assets'))
    ? walkFiles(path.join(frontend, 'dist/assets')).filter((file) => file.endsWith('.js')) : [];
  const bundleText = bundleFiles.map((file) => fs.readFileSync(file, 'utf8')).join('\n');
  const bundleMarkers = ['资料库工具栏', '按类型筛选', 'library/document', '批量操作'];
  const bundleHasMarkers = bundleMarkers.every((marker) => bundleText.includes(marker));
  return {
    distMs, featureNewestMs, allNewestMs, sourceFileCount: allSourceFiles.length,
    bundleMarkers, bundleHasMarkers,
    ok: Boolean(distMs) && distMs >= featureNewestMs && bundleHasMarkers,
  };
}

module.exports = {
  PLAN, THEMES, SHOTS, subjects, categories, documents, knowledgePoints, courses,
  stats, wordbookStats, todaySummary, plan, quote, sourceFileNames, detailOf, handleMockApi, checkBuildFreshness,
};
