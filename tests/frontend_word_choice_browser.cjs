// Run with node tests/frontend_word_choice_browser.cjs <playwright path> after a frontend build.
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const root = path.resolve(__dirname, "../frontend");
const req = require("node:module").createRequire(path.join(root, "package.json"));

(async () => {
  const { chromium } = process.argv[2] ? require(path.resolve(process.argv[2])) : req("playwright");
  const { preview } = await import(pathToFileURL(req.resolve("vite")).href);
  const server = await preview({ root, configFile: false, preview: { host: "127.0.0.1", port: 0 } });
  let browser;
  try {
    browser = await chromium.launch({ channel: "msedge" });
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    page.setDefaultTimeout(5000);
    const answers = {};
    const questions = ["absolute", "able", "about"].map(stem => ({
      stem, word_id: stem, options: ["A", "B", "C", "D"].map(key => ({ key, text: "释义" + key })),
    }));
    await page.route("**/api/**", route => {
      const request = route.request();
      const url = new URL(request.url()).pathname;
      const reply = json => route.fulfill({ json });
      if (url === "/api/auth/status") return reply({ auth_enabled: false, authenticated: true });
      if (url === "/api/words/plan") return reply({
        goal: { id: "g", book: "cet4", target_per_week: 50 }, daily_quota: 3,
        groups: [{ index: 0, words: questions, state: "in_progress" }], done: {},
      });
      if (url === "/api/words/sessions") return reply({ id: "s", group_index: 0, kind: "group", stage: "choice", questions, answers });
      if (url.endsWith("/s/answer")) {
        const { word_id, option } = request.postDataJSON();
        answers[word_id] = { word_id, option, correct: option === "C", correct_option: "C" };
        return reply(answers[word_id]);
      }
      if (url.endsWith("/s/finish")) return reply({ tested: 3, correct_count: 2, words_done: 3, accuracy: 2/3, wrong_words: ["able"] });
      return reply([]);
    });
    await page.goto("http://127.0.0.1:" + server.httpServer.address().port + "/english");
    const click = text => page.getByText(text, { exact: true }).first().click();
    await click("第 1 组");
    await click("释义C");
    await page.getByText("答对了", { exact: true }).waitFor();
    await click("下一题");
    await click("释义A");
    await page.getByText("答错了，正确选项 C").waitFor();
    await click("退出");
    await click("第 1 组");
    await page.getByText("选择题 3 / 3").waitFor();
    await click("释义C");
    await click("结算本组");
    await page.getByText(/错词：able/).waitFor();
    assert.deepEqual(errors, []);
    assert.equal(Object.keys(answers).length, 3);
    console.log("PASS word choice, feedback, resume, summary");
  } finally {
    await browser?.close();
    server.httpServer.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
