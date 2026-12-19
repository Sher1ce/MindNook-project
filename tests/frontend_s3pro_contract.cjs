const assert = require("node:assert/strict");
const path = require("node:path");
const { buildSync } = require("../frontend/node_modules/esbuild");
const root = path.resolve(__dirname, "../frontend/src");
const bundle = buildSync({
  stdin: { resolveDir: root, contents: `
    export * from "./api/client/automation";
    export * from "./api/client/home";
    export * from "./api/client/notes";
    export * from "./api/client/core";
    export * from "./components/review/RetestFeedback";
  ` },
  bundle: true, platform: "node", write: false, format: "cjs", jsx: "automatic",
});
const bundled = { exports: {} };
new Function("module", "require", bundle.outputFiles[0].text)(bundled, require);
const api = bundled.exports;
async function verify() {
  const home = api.normalizeHomePayload({ automation: {
    event_cursor: 17, policy: { effective_mode: "exam", mode: "auto" },
    suggestions: [{ id: "s", title: "A", kind: "chapter_course" }, { id: "m", title: "M", kind: "micro_course" }],
    due_retests: [{ id: "t" }], draft_notes: [{ id: "n" }],
  } });
  assert.equal(home.automation.course_drafts.length, 1);
  assert.equal(home.automation.exam_sprint.sprint_active, true);
  assert.equal(home.automation.due_retests[0].id, "t");
  assert.equal(home.pending_auto_draft_count, 1);
  let url;
  global.fetch = async input => {
    url = input;
    return Response.json({ draft_id: "d/1", route: "/courses", review_item_id: "r" });
  };
  assert.equal((await api.acceptTeachingSuggestion("s")).action_href, "/courses?draft=d%2F1");
  assert.equal((await api.startRetest("t")).review_item_id, "r");
  assert.equal(url, "/api/retests/t/start");
  await api.listNotes({ origin: "ai_draft", status: "draft" });
  assert.match(url, /origin=ai_draft&status=draft/);
  assert.equal(api.promotion({ before: "能跟做", after: "能独立做" }).promoted, true);
  assert.equal(api.promotion({ before: "能跟做", after: "见过" }), null);
  const done = { message_id: "a", micro_lesson_proposal: { id: "m", title: "M" } };
  const result = await api.consumeEventStream(new Response("event: done\ndata: " + JSON.stringify(done) + "\n\n"), {});
  assert.equal(result.micro_lesson_proposal.id, "m");
  const frame = 'id: 18\ndata: {"kind":"chapter_course"}\n\n';
  global.fetch = async input => { url = input; return new Response(frame + frame); };
  const events = [];
  const stop = api.subscribeAutomationEvents({ after: home.automation.event_cursor, onEvent: e => events.push(e) });
  await new Promise(resolve => setTimeout(resolve, 20));
  stop();
  assert.equal(url, "/api/automation/events?after=17");
  assert.deepEqual(events.map(e => e.type), ["chapter_course"]);
  console.log("S3pro frontend contracts passed");
}
verify().catch(error => { console.error(error); process.exitCode = 1; });
