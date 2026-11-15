// Q10 热力图验收的 mock 数据与断言清单（主脚本控行数）。
'use strict';

const PLAN = [
  { id: 'ENV1', name: 'dist 晚于 Q10 交付源文件且含使用串' },
  { id: 'ENV2', name: '临时 preview 端口，不与 8000 同源' },
  { id: 'ENV3', name: '全部业务请求被 mock 拦截，外部请求为 0' },
  { id: 'ENV4', name: '页面脚本错误与控制台错误为 0' },
  { id: 'S1', name: '堆叠条四段 50/30/10/10 精确比例' },
  { id: 'S2', name: '点阵只含近 14 天有变化的知识点' },
  { id: 'S3', name: '未接触折叠、展开最多 60 条并标注余量' },
  { id: 'N1', name: '下一步恰好 5 条且每条可点' },
  { id: 'W1', name: '弱项每学科 ≤3 条，含档位/错题/错因/两个动作' },
  { id: 'W2', name: '无真薄弱时空态正确' },
  { id: 'X1', name: 'NaN 绝迹（mastered=null 显示 0）' },
  { id: 'M1', name: '390px 热力图无横向溢出' },
  { id: 'T1', name: '五皮肤 data-theme 生效且无硬编码色' },
  { id: 'F1', name: '5 张证据截图落盘' },
  { id: 'S4', name: '其他已学独立折叠区：默认收起、展开 3 条、再收起' },
];

const NOW = Date.now();
const hoursAgo = (hours) => new Date(NOW - hours * 3_600_000).toISOString();
const THEMES = ['paper', 'sunny', 'night', 'mist', 'cartoon'];
const SHOTS = [
  'q10-verify-overview.png',
  'q10-verify-stacked.png',
  'q10-verify-weak.png',
  'q10-verify-empty-weak.png',
  'q10-verify-390.png',
];

const zeroCounts = { 没接触过: 0, 见过: 0, 能跟做: 0, 能独立做: 0, 熟练稳定: 0, 能讲明白: 0 };
const overview = {
  // mastered 故意给 null：验证 totals 的 Number.isFinite 兜底不产生 NaN。
  summary: { total: 80, mastered: null, changed_recently: 2, pending_learn: 70 },
  subjects: [
    { subject_id: 's-a', subject_name: '测试甲', total: 10, counts: { ...zeroCounts, 没接触过: 5, 见过: 2, 能跟做: 1, 能独立做: 1, 熟练稳定: 1 }, ratios: { ...zeroCounts }, mastered: 2, changed_recently: 2 },
    { subject_id: 's-fold', subject_name: '折叠科', total: 70, counts: { ...zeroCounts, 没接触过: 70 }, ratios: { ...zeroCounts, 没接触过: 100 }, mastered: 0, changed_recently: 0 },
    { subject_id: 's-empty', subject_name: '英语四级', total: 0, counts: { ...zeroCounts }, ratios: { ...zeroCounts }, mastered: 0, changed_recently: 0 },
  ],
};

function point(id, name, subjectId, subjectName, stage, last, wrong = 0) {
  return {
    id, name, summary: '', detail: '', importance: 1, mastery: 0, understanding_status: stage,
    subject_id: subjectId, subject_name: subjectName, wrong_count: wrong, review_count: 0,
    document_ids: [], last_activity_at: last, created_at: hoursAgo(30),
  };
}
const points = [
  point('p1', '极限-变化点', 's-a', '测试甲', '能独立做', hoursAgo(48)),
  point('p2', '导数-变化点', 's-a', '测试甲', '见过', hoursAgo(120)),
  // 这三条「学过但 14 天无变化」，按规格不应进入近 14 天点阵。
  point('p3', '积分-旧学点', 's-a', '测试甲', '熟练稳定', hoursAgo(720)),
  point('p4', '级数-旧学点', 's-a', '测试甲', '见过', hoursAgo(960)),
  point('p5', '向量-旧学点', 's-a', '测试甲', '能跟做', hoursAgo(1440)),
  ...Array.from({ length: 5 }, (_, index) => point(`p-u${index + 1}`, `未接触${index + 1}`, 's-a', '测试甲', '没接触过', null)),
  ...Array.from({ length: 70 }, (_, index) => point(`fold-${index + 1}`, `折叠未接触${index + 1}`, 's-fold', '折叠科', '没接触过', null)),
];

const weakItem = (index, overrides = {}) => ({
  point_id: `p${index}`, name: `薄弱点 ${index}`, subject: '测试甲', course: '极限基础课',
  stage: '能跟做', wrong_count: 3, error_cause_summary: '计算失误', last_at: hoursAgo(24),
  ...overrides,
});
const weak = {
  per_subject: 3, pending_learn_count: 70,
  groups: [
    {
      subject_id: 's-a', subject_name: '测试甲', total_weak: 5,
      items: [
        weakItem(1, { name: '极限-变化点', stage: '能独立做', wrong_count: 7, error_cause_summary: '概念混淆：极限存在性判断反了', last_at: hoursAgo(2) }),
        weakItem(2),
        weakItem(3, { stage: '见过', wrong_count: 2, error_cause_summary: null }),
        weakItem(4),
      ],
    },
    {
      subject_id: 's-b', subject_name: '薄弱乙', total_weak: 2,
      items: [
        weakItem(11, { subject: '薄弱乙', name: '薄弱乙-1', stage: '见过', wrong_count: 4, error_cause_summary: '条件漏看' }),
        weakItem(12, { subject: '薄弱乙', name: '薄弱乙-2', wrong_count: 1 }),
      ],
    },
  ],
};
const weakEmpty = { per_subject: 3, pending_learn_count: 70, groups: [] };

const sourceFileNames = [
  'src/pages/KnowledgeHeatmapPage.tsx',
  'src/components/heatmap/MasteryStackedRows.tsx',
  'src/components/heatmap/MasteryDots.tsx',
  'src/components/heatmap/WeakPanel.tsx',
  'src/utils/masteryView.ts',
];

module.exports = { PLAN, hoursAgo, THEMES, SHOTS, overview, points, weak, weakEmpty, sourceFileNames };
