// Domain: shared. 考试模式（计时 + 锁定问答 + 交互附件不渲染）的静态渲染契约。
// 复用项目现有 Node/esbuild 方式，不引入测试框架；真实页面链路见 frontend_exam_mode_browser.cjs。
const assert = require('node:assert/strict');
const path = require('node:path');
const { createRequire, Module } = require('node:module');
const frontend = path.resolve(__dirname, '../frontend');
const req = createRequire(path.join(frontend, 'package.json'));
const { buildSync } = req('esbuild');
const built = buildSync({ stdin: {
  contents: `export * from './components/exam/ExamMode';
    export { VisualizationHost } from './components/visualization/VisualizationHost';
    export { QuickAskFab } from './components/quickAsk/QuickAskFab';
    export { QuickAskPanel } from './components/quickAsk/QuickAskPanel';
    export { QuickAskProvider } from './components/quickAsk/QuickAskContext';
    export { QuizPage } from './pages/QuizPage';`,
  resolveDir: path.join(frontend, 'src'), loader: 'tsx' },
  jsx: 'automatic', bundle: true, write: false, platform: 'node', format: 'cjs',
  external: ['react', 'react-dom', 'react/jsx-runtime', 'react-dom/server', 'react-router-dom'],
});
const compiled = new Module(path.join(frontend, 'exam-test.cjs'), module);
compiled.filename = path.join(frontend, 'exam-test.cjs');
compiled.paths = Module._nodeModulePaths(frontend);
compiled._compile(built.outputFiles[0].text, compiled.filename);
const lib = compiled.exports;
const React = req('react');
const { renderToStaticMarkup: render } = req('react-dom/server');
const { MemoryRouter } = req('react-router-dom');
const spec = require('./fixtures/f2_v1_cases.json')[0].spec;
const ref = 'sha256:' + 'a'.repeat(64);
const h = React.createElement;
let checks = 0;
const ok = (value, message) => { checks++; assert.ok(value, message); };
const equal = (a, b, message) => { checks++; assert.deepEqual(a, b, message); };

const surface = (node, { locked = false, route = '/' } = {}) => render(h(MemoryRouter, { initialEntries: [route] },
  h(lib.ExamModeProvider, { initialLocked: locked },
    h(lib.QuickAskProvider, null, node))));

// 1) 纯函数：计时格式 + 提交后判定解锁。
equal(lib.formatExamTime(0), '00:00');
equal(lib.formatExamTime(65_000), '01:05');
equal(lib.formatExamTime(65 * 60 * 1000 + 9_000), '65:09');
equal(lib.formatExamTime(-1), '00:00');
equal(lib.examActive(false, false), false, '未载入题目不算考试');
equal(lib.examActive(true, false), true, '答题中锁定');
equal(lib.examActive(true, true), false, '提交后立即解锁');
equal(lib.examActive(false, true), false, '历史已提交记录不锁定');

// 2) 答题状态条：计时器 + 锁定提示。
const bar = render(h(lib.ExamStatusBar, { elapsedMs: 65_000 }));
ok(bar.includes('data-exam-timer'), '计时器节点必须存在');
ok(bar.includes('01:05'), '计时按 mm:ss 展示');
ok(bar.includes('测验进行中，已锁定问答'), '答题界面必须显示问答已锁定');
ok(bar.includes('考试模式'), '答题界面标记考试模式');

// 3) 生成小测验入口：说明进入考试模式后的行为，且尚未开始计时/锁定。
const entry = surface(h(lib.QuizPage, { embedded: true }), { route: '/practice?tab=quiz' });
ok(entry.includes('生成后进入考试模式'), '生成入口需预告考试模式');
ok(!entry.includes('data-exam-timer'), '未生成题目时不出现计时器');
ok(!entry.includes('data-exam-mode'), '未生成题目时不进入考试模式');

// 4) 问答锁定：QuickAsk FAB 与面板都不可用；未锁定时恢复。
const fabLocked = surface(h(lib.QuickAskFab), { route: '/practice?tab=quiz', locked: true });
ok(fabLocked.includes('disabled=""'), '锁定后 FAB 必须禁用');
ok(fabLocked.includes('测验进行中，已锁定问答'), '锁定后 FAB 需给出原因');
ok(fabLocked.includes('已锁定问答'), '锁定后 FAB 文案需可见');
const fabFree = surface(h(lib.QuickAskFab), { route: '/practice?tab=quiz' });
ok(!fabFree.includes('disabled=""'), '解锁后 FAB 可点击');
ok(fabFree.includes('打开问 AI 面板'), '解锁后 FAB 恢复原语义');
const panelLocked = surface(h(lib.QuickAskPanel), { locked: true });
ok(panelLocked.includes('data-exam-ask-lock'), '锁定时面板需显示锁定提示');
ok(panelLocked.includes('测验进行中，已锁定问答'), '锁定时面板提示文案');
ok(!panelLocked.includes('问 AI 输入框'), '锁定时不渲染聊天输入框');
const panelFree = surface(h(lib.QuickAskPanel));
ok(panelFree.includes('问 AI 输入框'), '解锁后聊天输入框恢复');

// 5) 可视化：考试模式不渲染交互附件，只显示「测验中不可用」；非考试模式行为不变（讲解页）。
const extension = { visualizations: [spec], visualization_notices: [], teaching_ref: ref };
const vizLocked = surface(h(lib.VisualizationHost, { blockId: 'b', extension }), { locked: true });
ok(vizLocked.includes('data-exam-viz-lock'), '考试模式需标记附件已锁定');
ok(vizLocked.includes('测验中不可用'), '考试模式需显示附件不可用');
ok(!vizLocked.includes('展开操作示例'), '考试模式不得渲染交互附件入口');
const vizFree = surface(h(lib.VisualizationHost, { blockId: 'b', extension }));
ok(vizFree.includes('展开操作示例'), '讲解页（未锁定）交互附件仍可用');
ok(!vizFree.includes('测验中不可用'), '讲解页不得出现考试锁定提示');

console.log(`frontend_exam_mode: ${checks} checks passed`);
