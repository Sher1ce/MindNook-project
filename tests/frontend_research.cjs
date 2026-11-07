// Run the real TSX renderer and SSE client with the existing frontend dependencies.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const Module = require("node:module");
const frontend = path.resolve(__dirname, "../frontend");
const frontendRequire = Module.createRequire(path.join(frontend, "package.json"));
const React = frontendRequire("react");
const { renderToStaticMarkup } = frontendRequire("react-dom/server");
const { buildSync } = frontendRequire("esbuild");
const built = buildSync({
  stdin: {
    contents: 'export { MarkdownAnswer } from "./components/MarkdownAnswer"; export { streamMessage, ApiError, StreamUnsupportedError } from "./api/client";',
    resolveDir: path.join(frontend, "src"), loader: "ts",
  },
  bundle: true, write: false, platform: "node", format: "cjs",
  external: ["react", "react-dom", "react/jsx-runtime"],
});
const compiled = new Module(path.join(frontend, "research-test.cjs"), module);
compiled.filename = path.join(frontend, "research-test.cjs");
compiled.paths = Module._nodeModulePaths(frontend);
compiled._compile(built.outputFiles[0].text, compiled.filename);
const { MarkdownAnswer, streamMessage, ApiError, StreamUnsupportedError } = compiled.exports;

function markdown() {
  const render = content => renderToStaticMarkup(React.createElement(MarkdownAnswer, { content }));
  const normal = render("行内 $x^2$\n\n$$x=\\frac{1}{2}$$\n\n结束");
  assert.ok(normal.includes('class="katex"'));
  assert.ok(normal.includes('class="katex-display"'));
  assert.ok(normal.includes("结束"));
  for (const formula of ["\\unknown{", "\\frac{", "\\def\\x{\\x}\\x", "{".repeat(10000)]) {
    const html = render(`公式前\n\n$${formula}$\n\n公式后`);
    assert.ok(html.includes("公式前") && html.includes("公式后"));
    assert.ok(html.includes("katex-error"));
  }
  const payloads = [
    '<script>alert(1)</script><img src=x onerror="alert(1)">',
    '[click](javascript:alert%281%29)',
    '$\\href{javascript:alert(1)}{click}$',
    '$\\htmlStyle{background:url(javascript:alert(1))}{x}$',
    '$\\htmlClass{evil-injected-class}{x}$',
    '$\\includegraphics{https://evil.example/tracker}$',
    '<iframe src="https://evil.example/"></iframe>',
  ];
  for (const payload of payloads) {
    const html = render(payload);
    assert.ok(!/<script\b|<iframe\b|<[^>]*\sonerror=|href="javascript:|src="https:\/\/evil\.example|class="evil-injected-class"/i.test(html), html);
  }
  const source = fs.readFileSync(path.join(frontend, "src/components/MarkdownAnswer.tsx"), "utf8");
  assert.ok(!source.includes("dangerouslySetInnerHTML"));
}

const encoder = new TextEncoder();
function response(text, { fragment = false, keepOpen = false } = {}) {
  let canceled = false;
  const body = new ReadableStream({
    start(controller) {
      const bytes = encoder.encode(text);
      if (fragment) {
        for (const byte of bytes) controller.enqueue(new Uint8Array([byte]));
      } else if (bytes.length) controller.enqueue(bytes);
      if (!keepOpen) controller.close();
    },
    cancel() { canceled = true; },
  });
  const result = new Response(body, { headers: { "content-type": "text/event-stream" } });
  global.fetch = async () => result;
  return { body, canceled: () => canceled };
}

async function sse() {
  for (const newline of ["\n", "\r\n", "\r"]) {
    const events = [
      'event: stage', 'data: {"stage":"generate"}', '',
      'event: delta', 'data: {"text":"中文公式 $x$"}', '',
      'event: citations', 'data: {"citations":[],"web_citations":[]}', '',
      'event: meta', 'data: {"mode_used":"tutor"}', '',
      'event: done', 'data: {"message_id":"saved-id"}', '', '',
    ].join(newline);
    const fixture = response(events, { fragment: true, keepOpen: true });
    const seen = [];
    const result = await streamMessage("s", { content: "q" }, {
      onDelta: text => seen.push(text), onDone: () => seen.push("done"),
    });
    assert.equal(result.content, "中文公式 $x$");
    assert.equal(result.message_id, "saved-id");
    assert.equal(result.done, true);
    assert.deepEqual(seen, ["中文公式 $x$", "done"]);
    assert.equal(fixture.body.locked, false);
    assert.equal(fixture.canceled(), true);
  }

  for (const tail of ["", 'event: done\ndata: {"message_id":"half"}', 'event: done\ndata: {}\n\n', 'event: delta\ndata: {broken}\n\n']) {
    const fixture = response('event: delta\ndata: {"text":"保留半截"}\n\n' + tail);
    let partial = "";
    await assert.rejects(streamMessage("s", { content: "q" }, { onDelta: text => { partial += text; } }));
    assert.equal(partial, "保留半截");
    assert.equal(fixture.body.locked, false);
  }

  const errorFixture = response('event: error\ndata: {"detail":"生成失败"}\n\n', { keepOpen: true });
  const errors = [];
  await assert.rejects(streamMessage("s", { content: "q" }, { onError: detail => errors.push(detail) }), ApiError);
  assert.deepEqual(errors, ["生成失败"]);
  assert.equal(errorFixture.canceled(), true);
  assert.equal(errorFixture.body.locked, false);

  const abortFixture = response("", { keepOpen: true });
  const controller = new AbortController();
  const pending = streamMessage("s", { content: "q" }, {}, controller.signal);
  await new Promise(resolve => setTimeout(resolve, 0));
  controller.abort();
  await assert.rejects(pending, error => error.name === "AbortError");
  assert.equal(abortFixture.canceled(), true);
  assert.equal(abortFixture.body.locked, false);

  global.fetch = async () => new Response("unsupported", { status: 405 });
  await assert.rejects(streamMessage("s", { content: "q" }), StreamUnsupportedError);
}

Promise.resolve(process.argv[2] === "markdown" ? markdown() : sse())
  .then(() => process.stdout.write("passed\n"))
  .catch(error => { console.error(error); process.exitCode = 1; });
