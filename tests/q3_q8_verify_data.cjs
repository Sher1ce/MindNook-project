// Q3 详情 + 三层分组 + Q8 视觉验收的 mock 数据与断言清单（主脚本控行数用）。
'use strict';

const PLAN = [
  { id: 'ENV1', name: 'dist 晚于本次交付源文件且含 Q3/Q8 标记' },
  { id: 'ENV2', name: '临时 preview 端口，不与 8000 同源' },
  { id: 'ENV3', name: '全部业务请求被 mock 拦截，外部请求为 0' },
  { id: 'ENV4', name: '页面脚本错误与控制台错误为 0' },
  { id: 'A1', name: '详情页头职责句 + 唯一主行动' },
  { id: 'A2', name: '体检三块齐全：基础 / 清洗统计 / 异常提示' },
  { id: 'A3', name: '清洗统计数字与 OCR 异常结论正确' },
  { id: 'A4', name: '净化正文默认 8 段，展开更多/收起可用' },
  { id: 'A5', name: '净化↔原文切换，原文 ⟦?⟧ 高亮' },
  { id: 'A6', name: '删除走二次确认，取消不写库' },
  { id: 'B1', name: '有可信 courses 数据时显示课程层' },
  { id: 'B2', name: '低置信归属不进课程层（未归课程）' },
  { id: 'B3', name: '课程 → 讲次 → 资料 逐层展开' },
  { id: 'B4', name: '/scopes 400 时自动退回两层' },
  { id: 'B5', name: '/scopes 空数组时自动退回两层' },
  { id: 'B6', name: 'scopes 恢复后课程层重新出现' },
  { id: 'C1', name: '大类头 40 高 / 13·600 / 极淡底 / sticky' },
  { id: 'C2', name: '学科行 60 高 / 17·700 / 4px 色条 / 迷你进度条' },
  { id: 'C3', name: '三级缩进：大类 < 学科 < 课程' },
  { id: 'C4', name: '390px 学科档案无横向溢出' },
  { id: 'C5', name: '390px 详情与资料库也无横向溢出' },
  { id: 'C6', name: '五皮肤 data-theme 生效且无硬编码色' },
  { id: 'C7', name: '6 张证据截图落盘' },
];

const NOW = Date.now();
const hoursAgo = (hours) => new Date(NOW - hours * 3_600_000).toISOString();
const THEMES = ['paper', 'sunny', 'night', 'mist', 'cartoon'];
const SHOTS = [
  'q3-q8-detail-health.png',
  'q3-q8-detail-original.png',
  'q3-q8-grouping-courses.png',
  'q3-q8-grouping-fallback.png',
  'q3-q8-subjects-visual.png',
  'q3-q8-390.png',
];

const baseDoc = {
  filename: null, source_url: null, tags: [], error: null, summary_status: 'none', raw_available: true,
  needs_confirmation: false, warnings: [], chapter_id: null, chapter_name: null,
};

// ---- Q3 详情 ----
const detailDoc = {
  ...baseDoc, id: 'doc-1', title: '第1讲 极限（一）', subject_id: 's-math', subject_name: '高等数学',
  chapter_id: 'ch-1', chapter_name: '第 1 讲 极限', source_type: 'pdf', status: 'ready',
  chunk_count: 12, char_count: 1200, created_at: hoursAgo(3), tags: ['讲义'], preview: '',
  has_clean: true,
  clean_stats: {
    removed_emoji: 3, removed_decor: 2, removed_headers: 1, unknown_glyphs: 25,
    chars_before: 500, chars_after: 470,
    unknown_positions: [
      { page: 1, line: 2, column: 4, glyph: '⟦?⟧' },
      { page: 2, line: 5, column: 1, glyph: '⟦?⟧' },
    ],
  },
};
const cleanBlocks = Array.from({ length: 9 }, (_, index) => `净化第 ${index + 1} 段：极限的定义与推导。`);
const rawBlocks = Array.from({ length: 9 }, (_, index) => `原文第 ${index + 1} 段：`
  + (index === 1 || index === 4 ? '未识别内容 ⟦?⟧ 保留。' : '公式 f(x) 与文字原样保留。'));
const detailContent = {
  text: rawBlocks.join('\n\n'), text_clean: cleanBlocks.join('\n\n'),
  char_count: 1200, chunk_count: 12, truncated: false,
};

// ---- 资料库三层分组（学科 → 课程 → 讲次） ----
const libSubjects = [
  { id: 's-math', name: '高等数学', description: '极限与微积分', document_count: 4, chunk_count: 20, category_id: 'cat-math', color: '#496989', icon: '📐', created_at: hoursAgo(30) },
  { id: 's-py', name: 'Python 编程', description: '基础语法', document_count: 1, chunk_count: 4, category_id: 'cat-py', color: '#496989', icon: '💻', created_at: hoursAgo(28) },
];
const libCategories = [
  { id: 'cat-math', parent_id: null, name: '数学', sort: 0, subject_count: 1, document_count: 4, children: [] },
  { id: 'cat-py', parent_id: null, name: '计算机', sort: 1, subject_count: 1, document_count: 1, children: [] },
];
const libDocuments = [
  { ...baseDoc, id: 'doc-1', title: '第1讲 极限（一）', subject_id: 's-math', subject_name: '高等数学', chapter_id: 'ch-1', chapter_name: '第 1 讲 极限', source_type: 'pdf', status: 'ready', chunk_count: 12, char_count: 1200, created_at: hoursAgo(3) },
  { ...baseDoc, id: 'doc-2', title: '第1讲 极限（二）', subject_id: 's-math', subject_name: '高等数学', chapter_id: 'ch-1', chapter_name: '第 1 讲 极限', source_type: 'pdf', status: 'ready', chunk_count: 3, char_count: 300, created_at: hoursAgo(2) },
  { ...baseDoc, id: 'doc-3', title: '第2讲 导数', subject_id: 's-math', subject_name: '高等数学', chapter_id: 'ch-2', chapter_name: '第 2 讲 导数', source_type: 'txt', status: 'ready', chunk_count: 5, char_count: 500, created_at: hoursAgo(4) },
  { ...baseDoc, id: 'doc-4', title: '未归课程资料', subject_id: 's-math', subject_name: '高等数学', source_type: 'md', status: 'ready', chunk_count: 2, char_count: 200, created_at: hoursAgo(5) },
  { ...baseDoc, id: 'doc-5', title: 'Python 基础', subject_id: 's-py', subject_name: 'Python 编程', source_type: 'pdf', status: 'ready', chunk_count: 4, char_count: 400, created_at: hoursAgo(6) },
];
const libCourses = [
  { id: 'c-1', title: '极限基础课', subject_id: 's-math', subject_name: '高等数学', status: 'active', total_lessons: 4, completed_lessons: 1, percent: 25, source_document_ids: ['doc-1', 'doc-2'], created_at: hoursAgo(10) },
  { id: 'c-2', title: '导数进阶课', subject_id: 's-math', subject_name: '高等数学', status: 'draft', total_lessons: 3, completed_lessons: 0, percent: 0, source_document_ids: ['doc-3'], created_at: hoursAgo(9) },
];
const scopesGood = [
  { document_id: 'doc-1', course_id: 'c-1', lesson_id: 'l-1', confidence: 0.92, reason: 'course_source' },
  { document_id: 'doc-2', course_id: 'c-1', lesson_id: 'l-1', confidence: 0.88, reason: 'course_source' },
  { document_id: 'doc-3', course_id: 'c-2', lesson_id: 'l-2', confidence: 0.81, reason: 'title_match' },
  { document_id: 'doc-4', course_id: 'c-1', lesson_id: null, confidence: 0.3, reason: 'ambiguous' },
];

// ---- Q8 学科档案视觉 ----
const archiveSubjects = [
  { id: 's-calc', name: '高等数学', description: '极限与微积分', document_count: 10, chunk_count: 240, category_id: 'cat-math', color: '#496989', icon: '📐', created_at: hoursAgo(30) },
  { id: 's-lin', name: '线性代数', description: '矩阵与特征值', document_count: 4, chunk_count: 60, category_id: 'cat-math', color: '#496989', icon: '📐', created_at: hoursAgo(25) },
];
const archiveCategories = [
  { id: 'cat-math', parent_id: null, name: '数学', sort: 0, subject_count: 2, document_count: 14, children: [] },
];
const archiveCourses = [
  { id: 'course-1', title: '极限基础课', subject_id: 's-calc', subject_name: '高等数学', status: 'active', total_lessons: 4, completed_lessons: 1, percent: 25, source_document_ids: [] },
  { id: 'course-2', title: '导数进阶课', subject_id: 's-calc', subject_name: '高等数学', status: 'draft', total_lessons: 3, completed_lessons: 0, percent: 0, source_document_ids: [] },
];
const masteryMap = {
  subjects: [
    { id: 's-calc', name: '高等数学', total: 40, levels: { 能独立做: 10, 熟练稳定: 8, 能讲明白: 2, 没接触过: 20 } },
    { id: 's-lin', name: '线性代数', total: 0, levels: {} },
  ],
  points: [], weak: [], summary: { total: 40, mastered: 20, learning: 0, untouched: 20, accuracy_7d: null },
};
const reviewDue = [{ id: 's-calc', name: '高等数学', due_today: 3 }];
const knowledgePoints = [
  { id: 'kp-1', name: '极限的定义', summary: '', detail: '', importance: 1, mastery: 60, understanding_status: '能独立做', subject_id: 's-math', subject_name: '高等数学', wrong_count: 0, review_count: 0, document_ids: ['doc-1'], last_activity_at: hoursAgo(1), created_at: hoursAgo(20) },
];
const stats = { documents: 5, chunks: 26, knowledge_points: 1, subjects: 2, review_due: 0, quizzes: 0, cards: 0 };
const wordbookStats = { total: 0, due_today: 0, new_today: 0, mastered: 0, cet4_total: 0, cet6_total: 0 };
const todaySummary = {
  date: '2026-11-15', generated_at: hoursAgo(0), total: 0, estimated_minutes: 0, completed: false,
  reviews: { count: 0, estimated_minutes: 0, items: [] }, words: { count: 0, estimated_minutes: 0, items: [] },
  knowledge_points: { count: 0, estimated_minutes: 0, items: [] },
};
const plan = { day: '2026-11-15', mode: 'normal', total_minutes: 0, completed_minutes: 0, remaining_minutes: 0, tasks: [] };
const quote = { date: '2026-11-15', favorite: false, quote: { id: 'q-1', text: '温故而知新。', author: '孔子', source: '论语', category: 'inspiration' } };

const sourceFileNames = [
  'src/pages/DocumentDetailPage.tsx',
  'src/components/library/DocumentHealth.tsx',
  'src/components/library/DocumentContent.tsx',
  'src/components/library/DocumentGroupList.tsx',
  'src/pages/LibraryPage.tsx',
  'src/pages/SubjectsPage.tsx',
  'src/components/subject/SubjectArchiveList.tsx',
  'src/utils/documentGroups.ts',
  'src/utils/documentHealth.ts',
  'src/hooks/useDocumentGrouping.ts',
];

module.exports = {
  PLAN, THEMES, SHOTS, hoursAgo, baseDoc,
  detailDoc, detailContent, cleanBlocks, rawBlocks,
  libSubjects, libCategories, libDocuments, libCourses, scopesGood,
  archiveSubjects, archiveCategories, archiveCourses, masteryMap, reviewDue, knowledgePoints,
  stats, wordbookStats, todaySummary, plan, quote, sourceFileNames,
};
