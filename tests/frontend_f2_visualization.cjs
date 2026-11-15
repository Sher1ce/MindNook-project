// Domain: 教. Executable model + runtime guard + shell rendering contracts.
const assert = require('node:assert/strict');
const path = require('node:path');
const { createRequire, Module } = require('node:module');
const frontend = path.resolve(__dirname, '../frontend');
const req = createRequire(path.join(frontend, 'package.json'));
const { buildSync } = req('esbuild');
const built = buildSync({ stdin: {
  contents: `export * from './components/visualization/spec';
    export * from './components/visualization/binomial/model';
    export * from './components/visualization/binomial/BinomialViz';
    export * from './components/visualization/VisualizationHost';
    export { LearningLecture, checkpointContentKey, isCheckpointAnswering } from './components/learning/LearningLecture';`,
  resolveDir: path.join(frontend, 'src'), loader: 'tsx' },
  jsx: 'automatic', bundle: true, write: false, platform: 'node', format: 'cjs',
  external: ['react', 'react-dom', 'react/jsx-runtime'],
});
const compiled = new Module(path.join(frontend, 'f2-test.cjs'), module);
compiled.filename = path.join(frontend, 'f2-test.cjs');
compiled.paths = Module._nodeModulePaths(frontend);
compiled._compile(built.outputFiles[0].text, compiled.filename);
const lib = compiled.exports;
const React = req('react');
const { renderToStaticMarkup: render } = req('react-dom/server');
const cases = require('./fixtures/f2_v1_cases.json');
const spec = cases[0].spec;
const ref = 'sha256:' + 'a'.repeat(64);
let assertions = 0;
const ok = (v, message) => { assertions++; assert.ok(v, message); };
const equal = (a, b) => { assertions++; assert.deepEqual(a, b); };
for (const item of cases) {
  equal(lib.isVisualizationSpecV1(item.spec), item.valid);
  const normalized = lib.normalizeVisualizations({ visualizations: [item.spec], teaching_ref: ref });
  equal(normalized.visualizations.length, item.valid ? 1 : 0);
  const html = render(React.createElement(lib.VisualizationHost, { blockId: 'block', extension: normalized }));
  ok(html.includes(item.valid ? '展开操作示例' : lib.UNAVAILABLE));
  ok(!html.includes('PRIVATE_'));
}
equal(Object.keys(lib.VISUALIZATION_REGISTRY), ['binomial']);
equal(lib.normalizeVisualizations({}), { visualizations: [], visualization_notices: [] });
equal(lib.normalizeVisualizations({ visualizations: [spec] }).visualization_notices[0].fallback_md, spec.fallback_md);
for (const bad of [null, {}, 'bad', [spec, spec, spec]]) {
  equal(lib.normalizeVisualizations({ visualizations: bad }).visualizations, []);
}
equal(lib.normalizeVisualizations({ visualizations: [spec, spec], teaching_ref: ref }).visualization_notices.length, 2);
for (const key of ['n', 'a', 'b']) {
  for (const value of [true, false, null, '1', NaN, Infinity, -Infinity]) {
    equal(lib.isVisualizationSpecV1({ ...spec, params: { ...spec.params, [key]: value } }), false);
  }
}
equal(lib.isVisualizationSpecV1({ ...spec, fallback_md: '<img src=x>' }), false);
equal(lib.isVisualizationSpecV1({ ...spec, knowledge_point_id: null }), false);
equal(lib.isVisualizationSpecV1({ ...spec, params: { ...spec.params, exec: 'evil' } }), false);
let seed = 121;
const random = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 2 ** 32 * 6 - 3; };
for (let n = 0; n <= 12; n++) {
  const row = lib.pascalRows(n)[n];
  equal(row.reduce((sum, item) => sum + item, 0), 2 ** n);
  equal([...row].reverse(), row);
  ok(row.every(Number.isInteger));
  for (const [a, b] of [[0, 0], [-3, 3], [3, -3], [-2, -1], [.25, -.5], ...Array.from({ length: 15 }, () => [random(), random()])]) {
    const model = lib.buildBinomial(n, a, b);
    const magnitude = model.terms.reduce((sum, term) => sum + Math.abs(term.value), 0);
    ok(Math.abs(model.sum - model.direct) <= 1e-9 * Math.max(1, magnitude, Math.abs(model.direct)));
    for (let k = 0; k <= n; k++) {
      equal(model.terms[k].aPower + model.terms[k].bPower, n);
      ok(lib.choiceSamples(n, k).length <= 32);
    }
  }
  for (let k = 0; k <= n; k++) {
    ok(lib.checkPrediction(n, k, [String(row[k]), String(n - k), String(k)]));
    ok(!lib.checkPrediction(n, k, ['9999', '', String(k)]));
  }
}
equal(lib.clampSelection(12, 2), 2);
equal(lib.clampSelection(0, 0), 0);
equal(lib.buildBinomial(0, 0, 0).sum, 1);
equal(lib.buildBinomial(3, 1, -2).terms.map(term => term.value), [1, -6, 12, -8]);
equal(lib.pascalRows(4)[4], [1, 4, 6, 4, 1]);
for (const n of [-1, 13, 1.5, true]) assert.throws(() => lib.buildBinomial(n, 1, 1));
const zero = render(React.createElement(lib.BinomialViz, { spec: { ...spec, params: { n: 0, a: 0, b: 0 } } }));
ok(zero.includes('空乘积为 1'));
ok(!zero.includes('NaN'));
ok(zero.includes('selected_k=0'));
ok(zero.includes('预测下一项'));
// F2-A 方案 Z：检查点作答期间附件收起，作答结束恢复；无作答时保持默认折叠（D3）。
equal(lib.isCheckpointAnswering(undefined), false);
equal(lib.isCheckpointAnswering({}), false);
equal(lib.isCheckpointAnswering({ answer: '   ' }), false);
equal(lib.isCheckpointAnswering({ answer: '共有 5 项' }), true);
equal(lib.isCheckpointAnswering({ busy: true }), true);
equal(lib.isCheckpointAnswering({ answer: '草稿', result: { correct: true } }), false);
equal(lib.isCheckpointAnswering({ answer: '草稿', skipped: true }), false);
const extension = lib.normalizeVisualizations({ visualizations: [spec], teaching_ref: ref });
const answeringHost = render(React.createElement(lib.VisualizationHost,
  { blockId: 'block', extension, answerLocked: true }));
ok(answeringHost.includes('二项式展开演示'));
ok(answeringHost.includes(lib.ANSWERING_LOCK_TEXT));
ok(!answeringHost.includes('展开操作示例'));
ok(!answeringHost.includes('二项式定理交互'));
const idleHost = render(React.createElement(lib.VisualizationHost, { blockId: 'block', extension }));
ok(idleHost.includes('展开操作示例'));
ok(!idleHost.includes(lib.ANSWERING_LOCK_TEXT));
ok(!idleHost.includes('二项式定理交互'));
const foldCheckpoint = { id: 'cp', prompt: '解释选择', after_paragraph: 1 };
const foldHtml = render(React.createElement(lib.LearningLecture, {
  content: 'LECTURE_BODY', blockId: 'b', checkpoints: [foldCheckpoint],
  checkpointStates: { [lib.checkpointContentKey(foldCheckpoint)]: { answer: '草稿' } },
  onCheckpointChange() {},
  afterLecture: React.createElement(lib.VisualizationHost, { blockId: 'b', extension, answerLocked: true }),
}));
ok(foldHtml.includes(lib.ANSWERING_LOCK_TEXT));
ok(foldHtml.indexOf('LECTURE_BODY') < foldHtml.indexOf(lib.ANSWERING_LOCK_TEXT));
// Both original lecture branches compose the same post-lecture slot.
for (const checkpoints of [[], [{ id: 'cp', prompt: '解释选择', after_paragraph: 1 }]]) {
  const html = render(React.createElement(lib.LearningLecture, { content: 'LECTURE_BODY', blockId: 'b', checkpoints,
    onCheckpointChange() {}, afterLecture: React.createElement('div', null, 'AFTER_LECTURE') }));
  ok(html.indexOf('LECTURE_BODY') < html.indexOf('AFTER_LECTURE'));
}
// A future kind fits the unchanged shell but stays rejected by the production guard.
const derivative = { ...spec, kind: 'derivative_tangent', params: { curve_id: 'quadratic', x0: 1, h: .5 } };
equal(Object.keys(derivative).sort(), Object.keys(spec).sort());
equal(lib.isVisualizationSpecV1(derivative), false);
console.log(`F2 frontend PASS: ${assertions} assertions`);
