// Execute the real TSX components with React's server renderer and seeded hook state.
// Uses the frontend's existing dependencies, without an additional test framework.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { createRequire } = require("node:module");
const frontend = path.resolve(__dirname, "../frontend");
const frontendRequire = createRequire(path.join(frontend, "package.json"));
const ts = frontendRequire("typescript");
const React = frontendRequire("react");
const { renderToStaticMarkup } = frontendRequire("react-dom/server");

for (const extension of [".ts", ".tsx"]) {
  require.extensions[extension] = (module, filename) => {
    const { outputText } = ts.transpileModule(fs.readFileSync(filename, "utf8"), {
      compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX,
        target: ts.ScriptTarget.ES2022, esModuleInterop: true },
      fileName: filename,
    });
    module._compile(outputText, filename);
  };
}

let state = [];
let cursor = 0;
const buttons = [];
React.useState = initial => {
  const index = cursor++;
  if (!(index in state)) state[index] = typeof initial === "function" ? initial() : initial;
  return [state[index], value => { state[index] = typeof value === "function" ? value(state[index]) : value; }];
};
function render(Component, props = {}) {
  cursor = 0;
  buttons.length = 0;
  return renderToStaticMarkup(React.createElement(Component, props));
}
function mock(relativePath, exports) {
  const filename = path.join(frontend, "src", relativePath);
  require.cache[filename] = { id: filename, filename, loaded: true, exports };
}
mock("components/Button.tsx", {
  Button: ({ children, onClick, disabled }) => {
    buttons.push({ children, onClick });
    return React.createElement("button", { disabled }, children);
  },
});

async function quizHistory() {
  const routerPath = frontendRequire.resolve("react-router-dom");
  const router = frontendRequire("react-router-dom");
  require.cache[routerPath].exports = { ...router, useSearchParams: () => [new URLSearchParams(), () => {}] };
  const attempt = {
    quiz_id: "quiz", score: 50, correct_count: 0, total: 1,
    answers: { question: "my saved answer" }, snapshot_available: true,
    results: [{ question_id: "question", correct: false, my_answer: "my saved answer",
      your_answer: "my saved answer", correct_answer: "reference answer", score: 50,
      explanation: "saved explanation", source_quote: "saved source quote" }],
  };
  const quiz = {
    id: "quiz", questions: [{ id: "question", ordinal: 1, type: "short_answer", stem: "Question", options: [] }],
    last_attempt: attempt,
  };
  mock("api/client.ts", { api: { quiz: async () => quiz } });
  const { QuizPage } = require(path.join(frontend, "src/pages/QuizPage.tsx"));
  const history = [{ id: "quiz", title: "History", created_at: "2026-11-07", question_count: 1, last_score: 50 }];
  state = [[], [], 10, ["single_choice"], "medium", history, null, {}, null, false, false, false];
  render(QuizPage);
  await buttons.find(button => button.children === "查看").onClick();
  assert.deepEqual(state[7], attempt.answers);
  assert.equal(state[8], attempt);
  const html = render(QuizPage);
  for (const text of ["本次自测得分", "答案对照", "my saved answer", "reference answer", "saved explanation", "saved source quote", "本题得分 50"]) {
    assert.ok(html.includes(text), text);
  }
  assert.ok(html.includes("disabled"));
  assert.ok(!html.includes("提交答案"));
  assert.ok(!html.includes("已作答 0 题"));
  quiz.last_attempt = { ...attempt, answers: {}, results: [], correct_count: null, snapshot_available: false };
  await buttons.find(button => button.children === "查看").onClick();
  const legacyHtml = render(QuizPage);
  assert.ok(legacyHtml.includes("该历史记录仅保留总分，未保存作答明细与解析"));
  assert.ok(!legacyHtml.includes("提交答案"));
}

function writingComparison() {
  const { WritingCompare } = require(path.join(frontend, "src/components/WritingCompare.tsx"));
  const makeFix = original => ({ original, issue: "issue", suggestion: "suggestion" });
  const before = {
    id: "before", created_at: "2026-11-06", score: 8, band: "", dimensions: [],
    sentence_fixes: [makeFix("which harms their health and study"), makeFix("removed original"), makeFix("")],
  };
  const after = {
    id: "after", created_at: "2026-11-07", score: 9, band: "", dimensions: [],
    content: "The issue remains, which harms their health and study.",
    // 新报告遗漏仍存在的错误，并再次指出已从正文删除的旧句。
    sentence_fixes: [makeFix("removed original"), makeFix("new original")],
  };
  state = [[before, after], false, "", 0];
  const html = render(WritingCompare, { items: [after, before], onClose() {} });
  const remaining = html.split("仍存在（1 条）")[1].split("已解决（1 条）")[0];
  const resolved = html.split("已解决（1 条）")[1];
  assert.ok(remaining.includes("which harms their health and study"));
  assert.ok(!remaining.includes("removed original"));
  assert.ok(resolved.includes("removed original"));
  assert.ok(!resolved.includes("which harms their health and study"));
  assert.ok(html.includes("新增（1 条）"));
}

Promise.resolve(process.argv[2] === "quiz" ? quizHistory() : writingComparison())
  .then(() => process.stdout.write("passed\n"))
  .catch(error => { console.error(error); process.exitCode = 1; });
