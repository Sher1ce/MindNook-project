// Synthetic fixtures for frontend_plus_matrix_browser.cjs (zero real DB writes).
'use strict';

function buildFixtures() {
  const now = '2026-12-14T02:00:00Z';
  const subjects = [
    { id: 'sub-math', name: '高等数学', description: '微积分核心', document_count: 2, chunk_count: 14, category_id: null, color: '#496989', icon: '📐', created_at: now },
    { id: 'sub-cs', name: '计算机系统', description: 'Linux 与网络', document_count: 1, chunk_count: 8, category_id: null, color: '#467773', icon: '💻', created_at: now },
  ];
  const documents = [
    { id: 'doc-1', title: '线性代数导论.pdf', source_type: 'pdf', subject_id: 'sub-math', subject_name: '高等数学', status: 'ready', tags: [], chunk_count: 8, char_count: 2400, created_at: now, raw_available: true, has_clean_text: true },
    { id: 'doc-2', title: '系统命令速查.md', source_type: 'text', subject_id: 'sub-cs', subject_name: '计算机系统', status: 'ready', tags: [], chunk_count: 6, char_count: 1200, created_at: now, raw_available: false, has_clean_text: true },
  ];
  const courseV4 = {
    id: 'c-plus',
    title: '系统与线性代数组合课程',
    description: '含真实学习目标与生成状态收敛验证',
    subject_id: 'sub-math',
    engine_version: 4,
    total_lessons: 3,
    completed_lessons: 0,
    next_lesson_id: 'les-1',
    created_at: now,
    updated_at: now,
    lessons: [
      {
        id: 'les-1', course_id: 'c-plus', ordinal: 1, chapter: '第一章 基础夯实',
        title: '矩阵乘法与空间变换', status: 'in_progress', estimated_minutes: 60, quiz_id: 'q-123',
        objectives: ['理解矩阵乘法结合律', '掌握线性变换的几何意义'],
        generation: { lesson_id: 'les-1', status: 'ready', attempt: 1, retryable: false },
      },
      {
        id: 'les-2', course_id: 'c-plus', ordinal: 2, chapter: '第一章 基础夯实',
        title: 'Linux 管道与进程控制', status: 'not_started', estimated_minutes: 60, quiz_id: null,
        objectives: ['使用 grep -rn "foo" 定位文本'],
        generation: { lesson_id: 'les-2', status: 'pending', attempt: 1, retryable: false },
      },
      {
        id: 'les-3', course_id: 'c-plus', ordinal: 3, chapter: '第一章 基础夯实',
        title: '异常恢复与边界重试', status: 'not_started', estimated_minutes: 60, quiz_id: null,
        objectives: [],
        generation: { lesson_id: 'les-3', status: 'failed', attempt: 1, retryable: true, error: { message: '上游生成超时，可点击重试。' } },
      },
    ],
    generation: {
      course_id: 'c-plus', engine_version: 4, status: 'partial', version: 2,
      counts: { total: 3, ready: 1, pending: 1, researching: 0, generating: 0, failed: 1 },
      lessons: [],
    },
  };
  const lesson1Detail = {
    ...courseV4.lessons[0],
    content_md: [
      '## 核心直觉',
      '',
      '当输入空间经过变换矩阵时，可通过下方交互视图观察权重热力与步骤流。',
      '',
      '```bash',
      'python -m pytest -q tests/test_math.py',
      '```',
      '',
      '```viz-scene',
      JSON.stringify({ kind: 'matrix-attention', title: '注意力权重热力', tokens: ['Query', 'Key', 'Value'] }),
      '```',
      '',
      '```interactive-html',
      '<div class="mn-card"><svg width="24" height="24"><circle cx="12" cy="12" r="8" /></svg><div class="step-note" style="background:#ffffff;color:#111111">内联互动实验画布</div><button class="mn-btn mn-btn-primary">验证对比</button></div>',
      '```',
      '',
    ].join('\n'),
    quiz_id: 'q-123',
  };
  const quiz123 = {
    id: 'q-123',
    title: '系统命令与公式测试卷',
    document_ids: ['doc-1'],
    activity_kind: 'practice',
    created_at: now,
    questions: [
      {
        id: 'qs-1', ordinal: 1, type: 'single_choice', subject_id: 'sub-cs',
        stem: 'Run `ls  -la  /var/log` and compute $\\alpha + \\beta = 1$ in Linux shell:',
        options: [
          { key: 'A', text: 'First option with a very long analytical explanation wrapped across multiple lines so we verify the wrapped text aligns cleanly after the key.' },
          { key: 'B', text: 'Second option `echo   "ok"` with preserved spacing' },
        ],
      },
      {
        id: 'qs-2', ordinal: 2, type: 'short_answer', subject_id: 'sub-math',
        stem: 'Explain $\\int_0^1 x^2\\,dx$ convergence in `numpy.linalg`.',
        options: [],
      },
    ],
  };
  const goodQuestions = [
    {
      id: 'gq-1', quiz_id: 'q-123', question_id: 'qs-2', subject_id: 'sub-math',
      category: 'classic', status: 'suggested', score: 0.92, version: 'gq-v2',
      stem: 'Explain `pip install -e .` vs $\\sum_{i=1}^n x_i$ usage.',
      reason: '高频易混题干排版与深链验证',
    },
  ];
  const cards = [
    { id: 'card-1', front: '什么是注意力矩阵？', back: '用于度量 Query 与 Key 之间的相关性分布，长文本应可滚动查看而不在暗黑模式出现白底。\n'.repeat(12), source_quote: '线性代数导论 p.3', tags: ['Transformer', '核心概念'], due_at: now },
  ];
  const writingHistory = [
    { id: 'wr-1', task_id: 'wt-1', task_type: 'essay', level: 'cet6', task_prompt: 'Describe sustainable campus design.', score: 13, max_score: 15, band: '优秀', created_at: now },
  ];
  const writingStats = {
    total: 1, avg_score: 13.0,
    by_type: { essay: 1, translation: 0, sentence: 0 },
    trend: [{ date: '2026-12-14', score: 13 }],
  };
  const writingReport = {
    id: 'wr-1', score: 13, max_score: 15, band: '优秀', band_desc: '结构清晰', word_count: 145,
    overall: '总体表达地道，夜景下卡片应无刺眼白底。',
    task: { id: 'wt-1', type: 'essay', level: 'cet6', prompt: 'Describe sustainable campus design.' },
    dimensions: [{ name: '结构', score: 5, max: 5, comment: '清晰' }],
    sentence_fixes: [{ original: 'There is a lot problems.', issue: '主谓一致', suggestion: 'There are many problems.' }],
    upgrades: [{ original: 'good', better: 'effective', note: '用词精准' }],
    reference: 'Sample reference essay paragraph.',
  };
  return { subjects, documents, courseV4, lesson1Detail, quiz123, goodQuestions, cards, writingHistory, writingStats, writingReport, now };
}

module.exports = { buildFixtures };
