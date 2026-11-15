// Q9 首页 AI（学习总管）验收的 mock 数据与断言清单（主脚本控行数）。
'use strict';

const PLAN = [
  { id: 'ENV1', name: 'dist 晚于 Q9 源文件且含使用串' },
  { id: 'ENV2', name: '临时 preview 端口，不与 8000 同源' },
  { id: 'ENV3', name: '全部业务请求被 mock 拦截，外部请求为 0' },
  { id: 'ENV4', name: '页面脚本错误与控制台错误为 0' },
  { id: 'A1', name: 'ask 结果：Markdown+KaTeX 公式、surface=home' },
  { id: 'A2', name: 'citations 可点且 href 正确' },
  { id: 'A3', name: '建议动作卡点击只跳转、不发写请求' },
  { id: 'D1', name: 'degraded 显示「仅文字回答」文案与警示样式' },
  { id: 'H1', name: '首页 ≤3 条提醒，每条现在处理/稍后，可稍后消失' },
  { id: 'H2', name: '无 hints 时整块不占位' },
  { id: 'S1', name: '设置开关 PUT 持久化' },
  { id: 'S2', name: '关闭后首页零 /hints 请求' },
  { id: 'R1', name: '390px 首页与问 AI 面板无横向溢出' },
  { id: 'T1', name: '五皮肤 data-theme 生效且无硬编码色' },
  { id: 'F1', name: '5 张证据截图落盘' },
];

const NOW = Date.now();
const hoursAgo = (hours) => new Date(NOW - hours * 3_600_000).toISOString();
const THEMES = ['paper', 'sunny', 'night', 'mist', 'cartoon'];
const SHOTS = [
  'q9-verify-hints.png',
  'q9-verify-answer.png',
  'q9-verify-degraded.png',
  'q9-verify-settings.png',
  'q9-verify-390.png',
];

const hints = [
  { kind: 'plan', title: '今天还有 2 项任务', detail: '先做 25 分钟的极限练习，再复习错题。', actions: [{ kind: 'practice', label: '现在去做', target: {} }] },
  { kind: 'review', title: '3 个复习点今天到期', detail: '到期复习会掉档，建议今天内处理。', actions: [{ kind: 'open_review', label: '去复习', target: {} }] },
  { kind: 'note', title: '第 1 讲笔记待确认', detail: '确认后进入复习材料。', actions: [{ kind: 'open_note', label: '查看笔记', target: { note_id: 'note-1' } }] },
  { kind: 'weak', title: '第 4 条不应出现', detail: '超过 3 条应被前端截断。', actions: [] },
];

const answer = {
  answer_md: '## 结论\n\n先复习**极限**，再做两道题。\n\n公式：$\\lim_{x\\to 0}\\frac{\\sin x}{x}=1$\n',
  citations: [{ source: 'document:doc-1', locator: '第 12 页' }, { source: 'mistake:m-1', locator: '错题本 3-2' }],
  suggested_actions: [
    { kind: 'practice', label: '去练极限', target: {} },
    { kind: 'reteach', label: '重讲极限', target: { point_id: 'p1' } },
    { kind: 'generate_note', label: '生成笔记', target: {} },
  ],
  used_tools: [], degraded: false,
};
const degradedAnswer = {
  answer_md: '## 仅文字结论\n\n今天先把今日任务做完，再回来问细节。',
  citations: [], suggested_actions: [], used_tools: [], degraded: true,
};

const subjects = [
  { id: 's-math', name: '高等数学', description: '极限与微积分', document_count: 1, chunk_count: 4, category_id: 'cat-math', color: '#496989', icon: '📐', created_at: hoursAgo(20) },
];
const categories = [{ id: 'cat-math', parent_id: null, name: '数学', sort: 0, subject_count: 1, document_count: 1, children: [] }];
const courses = [{ id: 'c-1', title: '极限基础课', subject_id: 's-math', subject_name: '高等数学', status: 'active', total_lessons: 2, completed_lessons: 1, percent: 50, source_document_ids: ['doc-1'], created_at: hoursAgo(10) }];
const stats = { documents: 0, chunks: 0, knowledge_points: 0, subjects: 1, review_due: 0, quizzes: 0, cards: 0 };
const wordbookStats = { total: 0, due_today: 0, new_today: 0, mastered: 0, cet4_total: 0, cet6_total: 0 };
const points = [];
const documents = [];
const today = {
  date: '2026-11-15', generated_at: hoursAgo(0), total: 0, estimated_minutes: 0, completed: false,
  reviews: { count: 0, estimated_minutes: 0, items: [] }, words: { count: 0, estimated_minutes: 0, items: [] },
  knowledge_points: { count: 0, estimated_minutes: 0, items: [] },
};
const plan = { day: '2026-11-15', mode: 'normal', total_minutes: 0, completed_minutes: 0, remaining_minutes: 0, tasks: [] };
const quote = { date: '2026-11-15', favorite: false, quote: null };
const masteryMap = { subjects: [], points: [], weak: [], summary: { total: 0, mastered: 0, learning: 0, untouched: 0, accuracy_7d: null } };
const profile = { goal: '期末', level: '本科', preference: '先思路', daily_minutes: 30 };
const quotePreferences = { quote_enabled: true, quote_categories: 'all' };
const exportInfo = { db_size: 1024, uploads_size: 0, document_count: 0, subject_count: 1, app_version: '1.22', can_export: true };
const backups = { backups: [], count: 0 };
const health = { status: 'ok', version: 'Beta 1.22', llm: { configured: false, model: '' }, search: { tavily_configured: false }, embeddings: { mode: 'fts', model: '' } };

const sourceFileNames = [
  'src/components/assistant/AssistantAskPanel.tsx',
  'src/components/assistant/AssistantHints.tsx',
  'src/utils/assistantView.ts',
  'src/pages/SettingsPage.tsx',
  'src/pages/LibraryPage.tsx',
  'src/components/quickAsk/QuickAskPanel.tsx',
];

module.exports = {
  PLAN, hoursAgo, THEMES, SHOTS, hints, answer, degradedAnswer,
  subjects, categories, courses, stats, wordbookStats, points, documents, today, plan, quote,
  masteryMap, profile, quotePreferences, exportInfo, backups, health, sourceFileNames,
};
