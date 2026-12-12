// Run production components with deterministic hooks and deferred API requests.
const assert = require('node:assert/strict');
const path = require('node:path');
const Module = require('node:module');
const frontend = path.resolve(__dirname, '../frontend');
const req = Module.createRequire(path.join(frontend, 'package.json'));
const { build } = req('esbuild');
const React = req('react');
const api = {};
global.__variantApi = api;

async function bundle(contents, mockApi = true) {
  const output = await build({ stdin: { contents, resolveDir: path.join(frontend, 'src'), loader: 'ts' },
    bundle: true, write: false, platform: 'node', format: 'cjs', jsx: 'automatic',
    external: ['react', 'react/jsx-runtime', 'react-dom'], plugins: [{ name: 'boundaries', setup(build) {
      if (mockApi) build.onLoad({ filter: /api[/\\]client\.ts$/ }, () => ({ loader: 'js', contents: `
        export const api = global.__variantApi;
        export const documentRawUrl = id => '/documents/' + id;
        export const downloadBlob = () => {};
        export const onExamAnswersRevealed = () => () => {};
        export class ApiError extends Error { constructor(status, message) { super(message); this.status = status; } }
        export class ExamApiError extends ApiError { constructor(status, code, message, body = {}) { super(status, message); this.code = code; this.body = body; } }
        export const newIdempotencyKey = () => 'test-key';
        export const examApi = new Proxy({}, { get: (_, prop) => (...args) => global.__variantApi[prop]?.(...args) ?? Promise.resolve(null) });
      ` }));
      build.onLoad({ filter: /quickAsk[/\\]QuickAskContext\.tsx$/ }, () => ({ loader: 'js', contents: 'export const useQuickAskRegister = () => {};' }));
      build.onLoad({ filter: /components[/\\]Toast\.tsx$/ }, () => ({ loader: 'js', contents: 'const toast = () => {}; export const useToast = () => toast;' }));
      build.onResolve({ filter: /^react-router-dom$/ }, () => ({ path: 'router', namespace: 'test' }));
      build.onLoad({ filter: /.*/, namespace: 'test' }, () => ({ loader: 'js', contents: `
        export const useSearchParams = () => [new URLSearchParams('quiz=original')];
        export const Link = 'a';
      ` }));
    } }] });
  const mod = new Module(path.join(frontend, 'variant-test.cjs'), module);
  mod.filename = path.join(frontend, 'variant-test.cjs'); mod.paths = Module._nodeModulePaths(frontend);
  mod._compile(output.outputFiles[0].text, mod.filename);
  return mod.exports;
}
let active;
const same = (a, b) => !!a && !!b && a.length === b.length && a.every((v, i) => Object.is(v, b[i]));
React.useState = initial => {
  const r = active, i = r.index++;
  r.cells[i] ??= { value: typeof initial === 'function' ? initial() : initial };
  return [r.cells[i].value, value => { r.cells[i].value = typeof value === 'function' ? value(r.cells[i].value) : value; }];
};
React.useRef = initial => { const r = active, i = r.index++; return r.cells[i] ??= { current: initial }; };
React.useContext = () => null;  // 契约：无 Provider 时组件使用默认值（如 ExamMode fallback）
React.useId = () => `field-${active.index++}`;
React.useMemo = (fn, deps) => {
  const r = active, i = r.index++;
  if (!r.cells[i] || !same(r.cells[i].deps, deps)) r.cells[i] = { deps, value: fn() };
  return r.cells[i].value;
};
React.useCallback = (fn, deps) => React.useMemo(() => fn, deps);
React.useEffect = (fn, deps) => {
  const r = active, i = r.index++;
  if (!r.cells[i] || !same(r.cells[i].deps, deps)) r.jobs.push(() => { r.cells[i]?.cleanup?.(); r.cells[i] = { deps, cleanup: fn() }; });
};
function renderer(Component, initialProps) {
  return { props: initialProps, cells: [], tree: null,
    render() { active = this; this.index = 0; this.jobs = []; this.tree = Component(this.props); active = null; this.jobs.forEach(fn => fn()); return this; } };
}
function elements(tree, predicate) {
  if (Array.isArray(tree)) return tree.flatMap(t => elements(t, predicate));
  if (!tree || typeof tree !== 'object') return [];
  return [...(predicate(tree) ? [tree] : []), ...elements(tree.props?.children, predicate)];
}
const text = tree => Array.isArray(tree) ? tree.map(text).join(' ') : tree && typeof tree === 'object' ? text(tree.props?.children) : tree ?? '';
const tick = async () => { for (let i = 0; i < 15; i++) await Promise.resolve(); };
const deferred = () => { let resolve, reject; const promise = new Promise((a, b) => { resolve = a; reject = b; }); return { promise, resolve, reject }; };
const button = (r, label) => elements(r.tree, node => node.props?.children === label && typeof node.props?.onClick === 'function')[0];
const question = { id: 'vq', ordinal: 1, type: 'single_choice', stem: '新的条件下如何求解？', options: [{ key: 'A', text: '甲' }, { key: 'B', text: '乙' }] };
const variant = { id: 'v', quiz_id: 'vquiz', original_question_id: 'q', question, last_attempt: null };
const grade = correct => ({ quiz_id: 'vquiz', score: correct ? 100 : 0, correct_count: +correct, total: 1,
  answers: { vq: correct ? 'A' : 'B' }, results: [{ question_id: 'vq', correct, grading_status: 'graded', correct_answer: 'A', my_answer: correct ? 'A' : 'B', explanation: '条件需要重新代入。', score: correct ? 100 : 0 }] });

(async () => {
  const ui = await bundle(`export { VariantPractice } from './components/VariantPractice'; export { QuestionInput } from './components/QuestionInput'; export { LessonQuiz } from './components/LessonQuiz'; export { QuizPage } from './pages/QuizPage';`);
  async function practice() {
    for (const correct of [true, false]) {
      const generated = deferred(), submitted = deferred(); let calls = 0, payload;
      api.generateVariant = (quizId, questionId) => { assert.equal(quizId, 'original'); assert.equal(questionId, 'q'); calls++; return generated.promise; };
      api.submitQuiz = (...args) => { payload = args; return submitted.promise; };
      const r = renderer(ui.VariantPractice, { quizId: 'original', questionId: 'q' }).render();
      const open = button(r, '再练一道变式题');
      open.props.onClick(); open.props.onClick(); r.render();
      assert.equal(calls, 1);
      assert.equal(button(r, '正在生成并校验…').props.disabled, true);
      assert.match(text(r.tree), /正在生成并校验/);
      generated.resolve(variant); await tick(); r.render();
      assert.equal(button(r, '提交变式题').props.disabled, true);
      elements(r.tree, node => node.type === ui.QuestionInput)[0].props.onChange(correct ? 'A' : 'B'); r.render();
      button(r, '提交变式题').props.onClick(); r.render();
      assert.equal(payload[0], 'vquiz'); assert.equal(payload[2], 'variant');
      assert.equal(payload[1][0].question_id, 'vq'); assert.ok(payload[1][0].duration_ms >= 0);
      submitted.resolve(grade(correct)); await tick(); r.render();
      assert.match(text(r.tree), correct ? /答对了.*重算状态/ : /仍答错.*安排复习/);
      assert.equal(button(r, '提交变式题'), undefined);
      assert.equal(elements(r.tree, node => node.type === ui.QuestionInput)[0].props.disabled, true);
    }
  }
  async function recovery() {
    let calls = 0;
    api.generateVariant = async () => { if (!calls++) throw Error('考点不匹配，未保存'); return { ...variant, last_attempt: grade(false) }; };
    const r = renderer(ui.VariantPractice, { quizId: 'original', questionId: 'q' }).render();
    button(r, '再练一道变式题').props.onClick(); await tick(); r.render();
    assert.match(text(r.tree), /考点不匹配/);
    assert.equal(elements(r.tree, node => node.props?.role === 'alert').length, 1);
    button(r, '再练一道变式题').props.onClick(); await tick(); r.render();
    assert.match(text(r.tree), /仍答错.*安排复习/);
    assert.equal(elements(r.tree, node => node.type === ui.QuestionInput)[0].props.value, 'B');
    assert.equal(elements(r.tree, node => node.props?.role === 'alert').length, 0);
    assert.equal(button(r, '提交变式题'), undefined);
    // A grading failure retains the answer and offers a safe retry.
    api.generateVariant = async () => variant;
    api.submitQuiz = async () => { throw Error('提交失败，请重试'); };
    const retry = renderer(ui.VariantPractice, { quizId: 'original', questionId: 'q' }).render();
    button(retry, '再练一道变式题').props.onClick(); await tick(); retry.render();
    elements(retry.tree, node => node.type === ui.QuestionInput)[0].props.onChange('A'); retry.render();
    button(retry, '提交变式题').props.onClick(); await tick(); retry.render();
    assert.equal(button(retry, '提交变式题').props.disabled, false);
    assert.equal(elements(retry.tree, node => node.type === ui.QuestionInput)[0].props.value, 'A');
    assert.match(text(retry.tree), /提交失败，请重试/);
  }
  async function entries() {
    for (const status of ['wrong', 'correct', 'pending']) {
      const result = grade(status === 'correct'); result.results[0].question_id = 'q';
      if (status === 'pending') result.results[0].grading_status = 'pending';
      const quiz = { id: 'original', questions: [{ ...question, id: 'q' }], last_attempt: result };
      api.documents = api.listDocuments = api.quizzes = async () => [];
      api.quiz = async () => quiz;
      const page = renderer(ui.QuizPage).render(); await tick(); page.render();
      const lesson = renderer(ui.LessonQuiz, { quiz, result, onResult() {}, onSubmitting() {}, onRegenerate() {}, regenerateBusy: false }).render();
      for (const r of [page, lesson]) {
        const entries = elements(r.tree, node => node.type === ui.VariantPractice);
        assert.equal(entries.length, status === 'wrong' ? 1 : 0);
        if (entries.length) assert.deepEqual(entries[0].props, { quizId: 'original', questionId: 'q' });
      }
    }
  }
  async function payload() {
    const core = await bundle(`export { api } from './api/client';`, false);
    let sent;
    global.fetch = async (url, options) => { sent = { url, ...options }; return new Response(JSON.stringify(grade(true)), { headers: { 'content-type': 'application/json' } }); };
    await core.api.submitQuiz('vquiz', [{ question_id: 'vq', answer: 'A' }], 'variant');
    assert.match(sent.url, /quizzes\/vquiz\/submit$/);
    assert.equal(JSON.parse(sent.body).source, 'variant');
  }
  await ({ practice, recovery, entries, payload }[process.argv[2]])();
})().catch(error => { console.error(error); process.exitCode = 1; });
