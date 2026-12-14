const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const { chromium } = require(process.argv[2] || "playwright");
const { buildSync } = require("../frontend/node_modules/esbuild");
const root = path.resolve(__dirname, "../frontend");
const script = buildSync({
  stdin: { resolveDir: root, loader: "tsx", contents: `
    import {useState} from "react";
    import {createRoot} from "react-dom/client";
    import {MemoryRouter} from "react-router-dom";
    import {ToastProvider} from "./src/components/Toast";
    import {useAgentChat} from "./src/components/chat/useAgentChat";
    import {ChatMessageItem} from "./src/components/ChatMessageItem";
    import {AgentComposer} from "./src/components/chat/AgentComposer";
    function Harness() {
      const chat = useAgentChat();
      const [quote, setQuote] = useState("");
      if (chat.loading) return null;
      return <main>
        <button onClick={() => chat.choose(chat.current)}>重选</button>
        <button onClick={() => setQuote("保留引用")}>引用</button>
        {chat.messages.map(m => <ChatMessageItem key={m.id} message={m} onEditMessage={chat.editMessage}
          onRetry={chat.retryTurn} onImported={() => {}} actionsDisabled={chat.sending} />)}
        <AgentComposer {...chat} sessionId={chat.current.id} textareaRef={chat.textarea}
          onDraftChange={chat.setDraft} onSend={chat.send} quotedText={quote}
          onClearQuote={() => setQuote("")} disabled={false} />
      </main>;
    }
    createRoot(document.body.appendChild(document.createElement("div"))).render(
      <MemoryRouter><ToastProvider><Harness /></ToastProvider></MemoryRouter>);
  ` },
  write: false, bundle: true, jsx: "automatic", define: { "process.env.NODE_ENV": '"production"', "import.meta.env": "{}" },
  loader: { ".css": "empty" }, minify: true,
}).outputFiles[0].text;
const assets = path.join(root, "dist/assets");
const css = fs.readdirSync(assets).filter(x => x.endsWith(".css")).map(x => fs.readFileSync(path.join(assets, x), "utf8")).join("\n");
const session = { id: "s1", title: "测试会话", document_ids: [], message_count: 2 };
const row = (role, id, content, client_turn_id) => ({
  id, role, content, session_id: session.id, client_turn_id, created_at: new Date().toISOString(),
});
async function check(browser, theme) {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, reducedMotion: "reduce" });
  page.setDefaultTimeout(5000);
  const requests = [], errors = [];
  let saved = [row("user", "old1", "原问题"), row("assistant", "old2", "原答案")];
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/*", async route => {
    const req = route.request(), url = new URL(req.url()).pathname;
    if (url === "/") return route.fulfill({ contentType: "text/html", body: '<!doctype html><html data-theme="' + theme + '"><body></body></html>' });
    if (req.method() === "DELETE") errors.push("unexpected deletion");
    if (url.endsWith("/stream")) {
      const data = req.postDataJSON();
      requests.push(data);
      const turn = data.client_turn_id;
      const event = (name, obj) => "event: " + name + "\ndata: " + JSON.stringify({ ...obj, client_turn_id: turn }) + "\n\n";
      if (requests.length === 1) return route.abort("failed");
      const body = event("delta", { text: "部分回答" });
      if (requests.length !== 3) {
        saved = [...saved, row("user", "u"+turn, data.content, turn), row("assistant", "a"+turn, "完整回答", turn)];
      }
      return route.fulfill({ contentType: "text/event-stream", body: body + (requests.length === 4
        ? event("done", { user_message_id: "u"+turn, message_id: "a"+turn }) : "") });
    }
    const json = url.endsWith("/sessions") ? [session] : url.endsWith("/messages") ? saved :
      url.endsWith("/web-usage") ? { usage_today: 0, usage_limit: 20 } : [];
    return route.fulfill({ json });
  });
  await page.goto("https://local.test/");
  await page.addStyleTag({ content: css });
  await page.evaluate(() => {
    let active = 0;
    window.peak = 0;
    const read = FileReader.prototype.readAsDataURL;
    FileReader.prototype.readAsDataURL = function(file) {
      window.peak = Math.max(window.peak, ++active);
      this.addEventListener("load", () => active--, { capture: true, once: true });
      setTimeout(() => read.call(this, file), 25);
    };
    Object.defineProperty(navigator, "clipboard", { value: { writeText: async text => window.copied = text } });
  });
  await page.addScriptTag({ content: script });
  const button = name => page.getByRole("button", { name, exact: true });
  const click = name => button(name).evaluate(el => el.click());
  const input = page.getByLabel("输入问题");
  const count = () => page.locator('[id^="chat-message-"]').count();
  try {
    await click("编辑并重发");
    await page.getByLabel("编辑消息内容").fill("新编辑稿");
    await click("保存并重发");
    await button("重试本轮").waitFor();
    assert.equal(await input.inputValue(), "新编辑稿");
    assert.equal(await page.locator("#chat-message-old2").count(), 1);
    await click("重试本轮");
    await page.getByText("部分回答", { exact: true }).waitFor();
    await page.locator(".chat-message").last().getByLabel("复制回复").evaluate(el => el.click());
    assert.equal(await page.evaluate(() => window.copied), "部分回答");
    assert.ok(requests[0].client_turn_id);
    assert.deepEqual(requests[1], requests[0]);
    await click("重选");
    await page.getByText("完整回答", { exact: true }).waitFor();
    assert.equal(await count(), 4);
    assert.equal(await button("重试本轮").count(), 0);
    assert.equal(await input.inputValue(), "");
    await click("引用");
    await input.fill("附图说明");
    const files = page.locator('input[type="file"]');
    await files.evaluate(el => {
      const dt = new DataTransfer();
      for (let i=0;i<3;i++) dt.items.add(new File([new Uint8Array(8*1024*1024)], i+".png", {type:"image/png"}));
      el.files = dt.files;
      el.dispatchEvent(new Event("change", {bubbles:true}));
    });
    await page.getByText(/20 MiB/).waitFor();
    assert.equal(await button("移除图片").count(), 0);
    await files.setInputFiles([1,2,3,4].map(i => ({name:i+".png", mimeType:"image/png", buffer:Buffer.from("png"+i)})));
    await button("发送").waitFor();
    await click("发送");
    await button("重试本轮").waitFor();
    assert.equal(await page.evaluate(() => window.peak), 2);
    assert.equal(await input.inputValue(), "附图说明");
    assert.equal(await button("移除图片").count(), 4);
    assert.equal(await button("取消引用").count(), 1);
    assert.equal(requests[2].images.length, 4);
    assert.match(requests[2].content, /保留引用/);
    await click("重试本轮");
    await button("重试本轮").waitFor({state:"detached"});
    await page.waitForFunction(() => document.querySelector('[aria-label="输入问题"]').value === "");
    assert.deepEqual(requests[2], requests[3]);
    await button("移除图片").first().waitFor({state:"detached"});
    assert.equal(await button("移除图片").count(), 0);
    assert.equal(await button("取消引用").count(), 0);
    assert.equal(await count(), 6);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    assert.deepEqual(errors, []);
    console.log(theme, "390px PASS");
  } catch (e) {
    console.error(errors, await page.locator("body").innerText(), requests.length);
    throw e;
  } finally { await page.close(); }
}
(async () => {
  const browser = await chromium.launch({ channel: "msedge", headless: true });
  try {
    for (const theme of ["paper","sunny","night","mist","cartoon"]) await check(browser, theme);
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
