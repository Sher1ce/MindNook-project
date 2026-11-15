// Q11 笔记库验收的 mock 数据与断言清单（主脚本控行数）。
'use strict';

const PLAN = [
  { id: 'ENV1', name: 'dist 晚于笔记前端源文件且含使用串' },
  { id: 'ENV2', name: '临时 preview 端口，不与 8000 同源' },
  { id: 'ENV3', name: '全部业务请求被 mock 拦截，外部请求为 0' },
  { id: 'ENV4', name: '页面脚本错误与非预期控制台错误为 0' },
  { id: 'L1', name: '分层列表：学科 → 课程 → 讲次（笔记行）' },
  { id: 'L2', name: '状态筛选 全部 / 草稿 / 定稿' },
  { id: 'L3', name: '搜索与生成入口可用' },
  { id: 'D1', name: '详情 8 段齐全且顺序正确' },
  { id: 'D2', name: 'citations 可定位 + 「你在这错过 N 次」' },
  { id: 'E1', name: '编辑 409 冲突被拒并提示，不覆盖' },
  { id: 'E2', name: '确认定稿后徽章变化' },
  { id: 'E3', name: '删除有二次确认' },
  { id: 'E4', name: '空态引导正确' },
  { id: 'R1', name: '390px 列表与详情均无横向溢出' },
  { id: 'T1', name: '五皮肤 data-theme 生效且无硬编码色' },
  { id: 'F1', name: '5 张证据截图落盘' },
];

const NOW = Date.now();
const hoursAgo = (hours) => new Date(NOW - hours * 3_600_000).toISOString();
const THEMES = ['paper', 'sunny', 'night', 'mist', 'cartoon'];
const SHOTS = [
  'notes-verify-list.png',
  'notes-verify-detail.png',
  'notes-verify-conflict.png',
  'notes-verify-empty.png',
  'notes-verify-390.png',
];

const subjects = [
  { id: 's-math', name: '高等数学', description: '极限与微积分', document_count: 4, chunk_count: 20, color: '#496989', icon: '📐', created_at: hoursAgo(30) },
  { id: 's-py', name: 'Python 编程', description: '基础语法', document_count: 1, chunk_count: 4, color: '#496989', icon: '💻', created_at: hoursAgo(28) },
];
const courses = [
  {
    id: 'c-1', title: '极限基础课', subject_id: 's-math', subject_name: '高等数学', status: 'active',
    total_lessons: 2, completed_lessons: 1, percent: 50, source_document_ids: ['doc-1'], created_at: hoursAgo(10),
    lessons: [
      { id: 'lesson-1', course_id: 'c-1', order_index: 1, title: '第1讲 极限', status: 'completed', content_md: '', objectives: [] },
      { id: 'lesson-2', course_id: 'c-1', order_index: 2, title: '第2讲 导数', status: 'in_progress', content_md: '', objectives: [] },
    ],
  },
];

const citations = [
  { source: 'document:doc-1', locator: '第 12 页' },
  { source: 'mistake:m-1', locator: '错题本 3-2' },
  { source: 'lesson:lesson-1', locator: '片段 4' },
  { source: 'chunk:chunk-9', locator: '片段 9' },
];
const content = {
  summary: '极限描述的是“无限接近”的过程。',
  points: ['左极限与右极限必须分别存在', '极限存在要求左右极限相等', '连续性用极限定义'],
  why_it_matters: '它是导数、积分与连续性的共同基础。',
  how_to_use: '先判断极限类型，再选等价无穷小 / 洛必达 / 夹逼。',
  pitfalls: ['左右极限不相等时不要直接写极限存在——你在这错过 2 次', '0/0 型不能直接代入得 0。'],
  example: { question: '求 lim(x→0) sin x / x。' },
  self_check: [{ q: '左极限的定义是什么？' }, { q: '什么时候可以用等价无穷小？' }, { q: '函数连续的定义？' }],
  citations,
};

const noteDraft = {
  id: 'note-1', subject_id: 's-math', course_id: 'c-1', lesson_id: 'lesson-1', chapter_key: 'lesson-1',
  title: '第1讲 极限', content_json: content, status: 'draft', degraded: false,
  citations_json: citations, version: 3, created_at: hoursAgo(6), updated_at: hoursAgo(2),
};
const noteConfirmed = {
  ...noteDraft, id: 'note-2', lesson_id: 'lesson-2', chapter_key: 'lesson-2', title: '第2讲 导数',
  status: 'confirmed', version: 5, updated_at: hoursAgo(12), citations_json: [],
  content_json: {
    summary: '导数刻画瞬时变化率。', points: ['导数定义', '求导法则', '链式法则'],
    why_it_matters: '用于研究变化与最值。', how_to_use: '先求导再代入。', pitfalls: ['忘记链式法则。'],
    example: { question: '求 f(x)=x² 的导数。' }, self_check: [{ q: '导数定义？' }, { q: '乘法法则？' }, { q: '链式法则？' }],
    citations: [],
  },
};
const notePython = {
  ...noteDraft, id: 'note-3', subject_id: 's-py', course_id: null, lesson_id: 'lesson-p1', title: '第1讲 Python 基础',
  status: 'draft', degraded: true, version: 1, updated_at: hoursAgo(20), citations_json: [],
  content_json: {
    summary: 'Python 的第一讲。', points: ['变量', '列表', '字典'], why_it_matters: '基础语法决定后续写法。',
    how_to_use: '边写边练。', pitfalls: ['缩进错误。'], example: { question: '打印 hello。' },
    self_check: [{ q: '变量怎么声明？' }, { q: '列表和字典区别？' }, { q: '如何缩进？' }], citations: [],
  },
};
const notes = [noteDraft, noteConfirmed, notePython];

const sourceFileNames = [
  'src/pages/NotesArchivePage.tsx',
  'src/pages/NoteDetailPage.tsx',
  'src/components/notes/NoteStructured.tsx',
  'src/utils/notesView.ts',
  'src/api/client/notes.ts',
  'src/api/types/notes.ts',
];

module.exports = {
  PLAN, hoursAgo, THEMES, SHOTS, subjects, courses, notes, noteDraft, noteConfirmed, notePython,
  content, citations, sourceFileNames,
};
