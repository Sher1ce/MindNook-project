// Execute production TS/TSX with deterministic hooks, deferred requests and fake HTTP.
// No network, browser, or additional npm dependencies are needed for pytest.
const assert = require('node:assert/strict');
const path = require('node:path');
const Module = require('node:module');
const frontend = path.resolve(__dirname, '../frontend');
const req = Module.createRequire(path.join(frontend, 'package.json'));
const { build } = req('esbuild');
(async () => {
const React = req('react');
const storage = new Map();
global.sessionStorage = { getItem: k => storage.get(k) ?? null, setItem: (k, v) => storage.set(k, v), removeItem: k => storage.delete(k) };
global.window = { addEventListener() {}, removeEventListener() {}, setInterval: () => 1 };
global.document = { visibilityState: 'visible', addEventListener() {}, removeEventListener() {} };
let frames = [];
global.requestAnimationFrame = callback => (frames.push(callback), frames.length);
global.cancelAnimationFrame = id => { frames[id - 1] = null; };
function flushFrames() { const jobs = frames; frames = []; jobs.forEach(fn => fn?.()); }
const tick = async () => { for (let i = 0; i < 12; i++) await Promise.resolve(); };
const deferred = () => { let resolve, reject; const promise = new Promise((a, b) => { resolve = a; reject = b; }); return { promise, resolve, reject }; };
async function bundle(contents, plugins = []) {
  const output = await build({ stdin: { contents, resolveDir: path.join(frontend, 'src'), loader: 'ts' },
    bundle: true, write: false, platform: 'node', format: 'cjs', jsx: 'automatic',
    external: ['react', 'react/jsx-runtime', 'react-dom'], plugins });
  const mod = new Module(path.join(frontend, 'course-test.cjs'), module);
  mod.filename = path.join(frontend, 'course-test.cjs'); mod.paths = Module._nodeModulePaths(frontend);
  mod._compile(output.outputFiles[0].text, mod.filename);
  return mod.exports;
}
const core = await bundle('export * from "./utils/courses"; export * from "./utils/courseRequests"; export * from "./utils/courseGeneration"; export * from "./api/client";');
let params = { courseId: 'A', lessonId: 'lA' };
const notifications = [];
const notify = (...args) => notifications.push(args);
const mock = { api: {}, stream: null, tutor: null, documentRawUrl: core.documentRawUrl };
global.__courseTest = mock;
global.__courseParams = () => params;
const ui = await bundle(`
  export { CourseDetailPage } from "./pages/CourseDetailPage";
  export { CoursesPage } from "./pages/CoursesPage";
  export { LessonPage } from "./pages/LessonPage";
  export { CourseWizardModal } from "./components/CourseWizardModal";
  export { CourseTutorPanel } from "./components/CourseTutorPanel";
  export { ApiError, StreamUnsupportedError } from "./api/client";
`, [{ name: 'test-boundaries', setup(build) {
  build.onLoad({ filter: /quickAsk[/\\]QuickAskContext\.tsx$/ }, () => ({ loader: 'js', contents: `
    export const useQuickAskRegister = () => {};
  ` }));
  build.onLoad({ filter: /api[/\\]client\.ts$/ }, () => ({ loader: 'js', contents: `
    export const api = global.__courseTest.api;
    export const DEFAULT_SUBJECT_LAYOUT = {};
    export const detectSubjectTrackType = () => "custom";
    export const documentRawUrl = (...args) => global.__courseTest.documentRawUrl(...args);
    export class ApiError extends Error { constructor(detail, status) { super(detail); this.status = status; } }
    export class StreamUnsupportedError extends Error {}
    export const streamCourseTutor = (...args) => global.__courseTest.stream(...args);
    export const courseTutor = (...args) => global.__courseTest.tutor(...args);
  ` }));
  build.onResolve({ filter: /^react-router-dom$/ }, () => ({ path: 'router', namespace: 'test' }));
  build.onLoad({ filter: /.*/, namespace: 'test' }, () => ({ loader: 'js', contents: `
    const navigate = () => {};
    export const useSearchParams = () => [new URLSearchParams(), () => {}];
    export const useParams = () => global.__courseParams();
    export const useLocation = () => ({ pathname: "/courses", search: "", hash: "" });
    export const useNavigate = () => navigate;
    export const Link = 'a';
  ` }));
} }]);

let active;
const same = (a, b) => a && b && a.length === b.length && a.every((x, i) => Object.is(x, b[i]));
React.useState = initial => {
  const renderer = active, i = renderer.index++;
  if (!renderer.cells[i]) renderer.cells[i] = { value: typeof initial === 'function' ? initial() : initial };
  return [renderer.cells[i].value, value => { renderer.cells[i].value = typeof value === 'function' ? value(renderer.cells[i].value) : value; }];
};
React.useRef = initial => { const r = active, i = r.index++; return r.cells[i] ??= { current: initial }; };
React.useMemo = (fn, deps) => {
  const r = active, i = r.index++;
  if (!r.cells[i] || !same(r.cells[i].deps, deps)) r.cells[i] = { deps, value: fn() };
  return r.cells[i].value;
};
React.useCallback = (fn, deps) => React.useMemo(() => fn, deps);
React.useContext = () => notify;
React.useEffect = (fn, deps) => {
  const r = active, i = r.index++;
  if (!r.cells[i] || !same(r.cells[i].deps, deps)) {
    r.jobs.push(() => { r.cells[i]?.cleanup?.(); r.cells[i] = { deps, cleanup: fn() }; });
  }
};
React.useLayoutEffect = React.useEffect;
function renderer(Component, props = {}) {
  return { cells: [], index: 0, jobs: [], tree: null,
    render() { active = this; this.index = 0; this.jobs = []; this.tree = Component(props); active = null; this.jobs.forEach(fn => fn()); return this.tree; },
    close() { this.cells.forEach(cell => cell?.cleanup?.()); },
  };
}
function elements(tree, predicate) {
  if (Array.isArray(tree)) return tree.flatMap(node => elements(node, predicate));
  if (!tree || typeof tree !== 'object') return [];
  return [...(predicate(tree) ? [tree] : []), ...elements(tree.props?.children, predicate)];
}
const button = (r, text) => elements(r.tree, node => node.props?.children === text && typeof node.props?.onClick === 'function')[0];
const textarea = r => elements(r.tree, node => node.type === 'textarea')[0];
const course = (id, version = 1, status = 'not_started') => core.normalizeCourse({
  id, title: `Course ${id}`, stable_version: version, total_lessons: 1,
  progress: { course_id: id, stable_version: version, completed: status === 'completed' ? 1 : 0,
    total: 1, in_progress: 0, not_started: 1, needs_review: 0, percent: status === 'completed' ? 100 : 0,
    status: status === 'completed' ? 'completed' : 'active', next_lesson: null },
  lessons: [{ id: `l${id}`, course_id: id, order_index: 1, title: `Lesson ${id}`, status,
    stable_version: version, content_md: '# Content', objectives: [], quiz_id: null }],
});
async function normalization() {
  const raw = course('A', 9);
  assert.equal(raw.stable_version, 9);
  assert.equal(raw.lessons[0].stable_version, 9);
  assert.deepEqual(Object.keys(raw.progress).filter(k => ['course_id', 'stable_version', 'status', 'in_progress', 'not_started', 'needs_review', 'next_lesson'].includes(k)).length, 7);
  const normalized = core.normalizeLessonState({ stable_version: 10, lesson: { ...raw.lessons[0], stable_version: 10 }, progress: { ...raw.progress, stable_version: 10 } });
  assert.equal(normalized.stable_version, 10);
  assert.equal(core.acceptCourse(raw, course('A', 8), 'A'), raw);
  assert.equal(core.acceptCourse(raw, course('B', 20), 'A'), raw);
  assert.equal(core.applyLessonState(raw, { ...normalized, stable_version: 8 }, 'A'), raw);
  assert.equal(core.applyLessonState(raw, normalized, 'A').stable_version, 10);
  const gate = new core.CourseRequestGate();
  assert.equal(gate.acceptVersion(9), true);
  assert.equal(gate.acceptVersion(8), false);
  global.fetch = async () => new Response(JSON.stringify(course('B', 100)));
  await assert.rejects(core.getCourse('A'), error => error instanceof core.ApiError && error.message.includes('当前地址'));
}
async function races() {
  for (const Page of [ui.CourseDetailPage, ui.LessonPage]) {
    for (const oldError of [false, true]) {
      params = { courseId: 'A', lessonId: 'lA' };
      const a = deferred(), b = deferred();
      const signals = [];
      mock.api.course = (id, signal) => { signals.push(signal); return id === 'A' ? a.promise : b.promise; };
      const r = renderer(Page); r.render();
      params = { courseId: 'B', lessonId: 'lB' }; r.render();
      assert.equal(signals[0].aborted, true);
      if (oldError) a.reject(new ui.ApiError('old missing', 404)); else a.resolve(course('A'));
      await tick(); r.render();
      assert.ok(elements(r.tree, node => node.props?.['aria-label']?.startsWith('正在加载')).length, 'Old finally must not stop new loading');
      b.resolve(course('B')); await tick(); r.render();
      assert.ok(r.cells.some(cell => cell?.value?.id === 'B'));
      if (!oldError) a.resolve(course('A'));
      await tick(); r.render();
      assert.ok(!r.cells.some(cell => cell?.value === 'old missing'));
      assert.ok(!r.cells.some(cell => cell?.value?.id === 'A'));
      r.close();
    }
    params = { courseId: 'A', lessonId: 'lA' };
    const a = deferred();
    mock.api.course = id => id === 'A' ? a.promise : Promise.resolve(course('B'));
    const r = renderer(Page); r.render();
    params = { courseId: 'B', lessonId: 'lB' }; r.render(); await tick(); r.render();
    a.resolve(course('A')); await tick(); r.render();
    assert.ok(r.cells.some(cell => cell?.value?.id === 'B'));
    assert.ok(!r.cells.some(cell => cell?.value?.id === 'A'));
    r.close();
  }
  // Slow GET after a successful mutation cannot overwrite the version or progress.
  params = { courseId: 'A', lessonId: 'lA' };
  const stale = deferred(); let reads = 0;
  mock.api.course = () => { reads++; return reads === 1 ? Promise.resolve(course('A')) : stale.promise; };
  mock.api.startLesson = async () => ({ stable_version: 2, lesson: course('A', 2, 'in_progress').lessons[0], progress: course('A', 2).progress });
  mock.api.completeLesson = async () => ({ stable_version: 3, lesson: course('A', 3, 'completed').lessons[0], progress: course('A', 3, 'completed').progress });
  const r = renderer(ui.LessonPage); r.render(); await tick(); r.render();
  button(r, '开始本节课').props.onClick(); await tick(); r.render();
  button(r, '自主完成（自评）').props.onClick(); await tick(); r.render();
  stale.resolve(course('A', 2)); await tick(); r.render();
  const saved = r.cells.find(cell => cell?.value?.id === 'A').value;
  assert.equal(saved.stable_version, 3); assert.equal(saved.lessons[0].status, 'completed');
  r.close();
}
async function pagination() {
  let called;
  mock.api.coursePage = async after => { called = after; return { items: [course(after ? 'B' : 'A')], total: 204, next_cursor: after ? null : 'cursor', has_more: !after }; };
  const r = renderer(ui.CoursesPage); r.render(); await tick(); r.render();
  button(r, '加载更多课程').props.onClick(); await tick(); r.render();
  assert.equal(called, 'cursor');
  assert.deepEqual(r.cells[0].value.map(c => c.id), ['A', 'B']);
  assert.equal(button(r, '加载更多课程'), undefined);
  r.close();
}
async function generation() {
  const input = { request_id: 'same-request', document_ids: ['doc'], goal: 'Goal', duration_hours: 12 };
  core.saveCourseGeneration(input);
  mock.api.documents = async () => [];
  const bodies = [];
  mock.api.courseGeneration = async () => { throw new ui.ApiError('pending', 404); };
  mock.api.generateCourse = async body => { bodies.push(body); throw new TypeError('lost response after commit'); };
  const first = renderer(ui.CourseWizardModal, { onClose() {}, onCreated() {} }); first.render();
  button(first, '恢复 / 重试原请求').props.onClick(); await tick(); first.render(); first.close();
  assert.deepEqual(core.pendingCourseGeneration().input, input);
  const created = [];
  mock.api.generateCourse = async body => { bodies.push(body); return course('saved'); };
  const reopened = renderer(ui.CourseWizardModal, { onClose() {}, onCreated: c => created.push(c) }); reopened.render();
  button(reopened, '恢复 / 重试原请求').props.onClick(); await tick();
  assert.deepEqual(bodies, [input, input]); assert.equal(created[0].id, 'saved');
  assert.equal(core.pendingCourseGeneration(), null); reopened.close();
  const topicInput = { request_id: 'topic-request', document_ids: [], title: 'Python', learner_level: '零基础' };
  core.saveCourseGeneration(topicInput);
  assert.deepEqual(core.pendingCourseGeneration().input, topicInput);
  core.clearCourseGeneration(topicInput.request_id);
  assert.equal(core.pendingCourseGeneration(), null);
}
async function exerciseRecovery() {
  params = { courseId: 'A', lessonId: 'lA' };
  let current = 'old';
  const calls = [];
  mock.api.course = async () => { const value = course('A', 1, 'in_progress'); value.lessons[0].quiz_id = current; return value; };
  mock.api.quiz = async id => ({ id, questions: [{ id: 'q', ordinal: 1, type: 'true_false', stem: 'Q', options: [] }], last_attempt: null });
  mock.api.lessonExercise = async (courseId, lessonId, regenerate, expected) => {
    calls.push({ regenerate, expected });
    if (current === 'old') { current = 'new'; throw new TypeError('lost committed response'); }
    throw new ui.ApiError('already replaced', 409);
  };
  const first = renderer(ui.LessonPage); first.render(); await tick(); first.render();
  button(first, '重新生成练习').props.onClick(); await tick(); first.render(); first.close();
  assert.equal(sessionStorage.getItem('study-agent:exercise:A:lA'), 'old');
  const restored = renderer(ui.LessonPage); restored.render(); await tick(); restored.render();
  button(restored, '重新生成练习').props.onClick(); await tick(); restored.render();
  assert.deepEqual(calls, [{ regenerate: true, expected: 'old' }, { regenerate: true, expected: 'old' }]);
  assert.equal(sessionStorage.getItem('study-agent:exercise:A:lA'), null);
  assert.ok(restored.cells.some(cell => cell?.value?.id === 'new'));
  restored.close();
}
async function fallback() {
  mock.stream = async () => { throw new ui.StreamUnsupportedError(); };
  const calls = [];
  mock.tutor = (id, body, signal) => { const d = deferred(); calls.push({ signal, ...d }); return d.promise; };
  const r = renderer(ui.CourseTutorPanel, { courseId: 'A', lessonId: 'lA', lessonTitle: 'A' });
  r.render(); textarea(r).props.onChange({ target: { value: 'first' } }); r.render();
  elements(r.tree, node => node.type === 'form')[0].props.onSubmit({ preventDefault() {} });
  await tick(); r.render(); assert.ok(calls[0].signal instanceof AbortSignal);
  button(r, '停止').props.onClick(); assert.equal(calls[0].signal.aborted, true);
  r.render(); textarea(r).props.onChange({ target: { value: 'second' } }); r.render();
  elements(r.tree, node => node.type === 'form')[0].props.onSubmit({ preventDefault() {} });
  await tick(); r.render();
  calls[0].resolve({ answer: 'OLD', citations: [] }); await tick(); r.render();
  assert.ok(button(r, '停止'), 'Old finally cannot clear a new request');
  assert.ok(!r.cells[0].value.some(m => m.answer === 'OLD'));
  r.close(); assert.equal(calls[1].signal.aborted, true);
  calls[1].resolve({ answer: 'after unmount', citations: [] }); await tick();
  assert.ok(!r.cells[0].value.some(m => m.answer === 'after unmount'));
  let observed;
  global.fetch = async (url, init) => {
    observed = init.signal;
    return new Promise((resolve, reject) => init.signal.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError'))));
  };
  const controller = new AbortController();
  const result = core.courseTutor('A', { lesson_id: 'lA', question: 'Q' }, controller.signal);
  controller.abort(); await assert.rejects(result, error => error.name === 'AbortError');
  assert.equal(observed, controller.signal);
}
async function scrolling() {
  let handlers;
  mock.stream = (id, body, h) => { handlers = h; return new Promise(() => {}); };
  const r = renderer(ui.CourseTutorPanel, { courseId: 'A', lessonId: 'lA', lessonTitle: 'A' }); r.render();
  const suggestion = elements(r.tree, node => node.type === 'button' && node.props?.children === '用一句话总结本节重点')[0];
  suggestion.props.onClick(); await tick(); r.render();
  const node = { scrollTop: 0, scrollHeight: 1000, clientHeight: 200 };
  let list = elements(r.tree, element => element.props?.onScroll)[0]; list.ref.current = node;
  handlers.onDelta('long answer '.repeat(100)); r.render(); flushFrames();
  assert.equal(node.scrollTop, 1000);
  node.scrollTop = 100; list.props.onScroll({ currentTarget: node }); r.render();
  node.scrollHeight = 2000; handlers.onDelta('more '.repeat(100)); r.render(); flushFrames();
  assert.equal(node.scrollTop, 100); assert.ok(button(r, '回到最新'));
  button(r, '回到最新').props.onClick(); assert.equal(node.scrollTop, 2000);
  handlers.onDelta('last'); r.render(); flushFrames(); assert.equal(node.scrollTop, 2000); r.close();
}
async function keyboard() {
  let sent = 0;
  mock.stream = async () => { sent++; return { content: 'done', citations: [], done: true }; };
  const r = renderer(ui.CourseTutorPanel, { courseId: 'A', lessonId: 'lA', lessonTitle: 'A' }); r.render();
  textarea(r).props.onChange({ target: { value: 'line1\nline2' } }); r.render();
  for (const event of [{}, { shiftKey: true }, { ctrlKey: true, composing: true }, { metaKey: true, composing: true }]) {
    let prevented = false;
    textarea(r).props.onKeyDown({ key: 'Enter', ...event, nativeEvent: { isComposing: !!event.composing }, preventDefault() { prevented = true; } });
    assert.equal(prevented, false); assert.equal(sent, 0);
  }
  for (const modifier of ['ctrlKey', 'metaKey']) {
    let prevented = false;
    textarea(r).props.onKeyDown({ key: 'Enter', [modifier]: true, nativeEvent: { isComposing: false }, preventDefault() { prevented = true; } });
    await tick(); r.render(); assert.equal(prevented, true);
    textarea(r).props.onChange({ target: { value: 'next' } }); r.render();
  }
  assert.equal(sent, 2); r.close();
}
async function intake() {
  mock.api.listDocuments = async () => [];
  const r = renderer(ui.CourseWizardModal, { onClose() {}, onCreated() {} });
  r.render(); await tick(); r.render();
  const materials = () => elements(r.tree, el => el.props?.onImported)[0];
  const doc = { id: "d1", title: "Lecture", status: "ready", chunk_count: 2, total_pages: 4 };
  for (const pending of [true, false, false]) {
    const node = materials();
    const child = renderer(node.type, node.props);
    child.render();
    mock.api.upload = async () => ({ ...doc, indexed_pages: pending ? 3 : 4, pending_pages: pending ? [2] : [] });
    elements(child.tree, el => el.props?.type === "file")[0].props.onChange({currentTarget: {files: [{name:"1.pdf"}]}});
    await tick(); r.render();
    assert.deepEqual(materials().props.selected, pending ? [] : ["d1"]);
    assert.equal(materials().props.documents.length, 1);
  }
  r.close();
}
const cases = { intake, normalization, races, pagination, generation, exerciseRecovery, fallback, scrolling, keyboard };
await cases[process.argv[2]]();
console.log(`passed: ${process.argv[2]}`);
})().catch(error => { console.error(error); process.exitCode = 1; });
