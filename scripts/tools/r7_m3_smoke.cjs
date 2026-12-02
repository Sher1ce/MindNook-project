/**
 * R7-M3 CDP 冒烟：headless Edge 走 DevTools 协议，逐页检查白屏 / console error /
 * 关键网络请求，并把截图写入 docs/audit。
 * 用法：node scripts/tools/r7_m3_smoke.cjs <baseUrl> <outDir> <tag> <pagesJson> [expects]
 *   pagesJson: [["path","outName"],...]；expects 可选 JSON：{assertApi: ["/api/today"], forbidApi: ["/api/cram/today"]}
 * 退出码：0=全部通过，1=有页面失败。
 */
"use strict";

const { spawn } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const EDGE = process.env.R7_EDGE_PATH || "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe";
const DEBUG_PORT = Number(process.env.R7_CDP_PORT || 9223);

function sleep(ms) { return new Promise((resolve) => setTimeout(resolve, ms)); }

async function httpJson(url, init) {
  const res = await fetch(url, init);
  if (!res.ok) throw new Error(`HTTP ${res.status} @ ${url}`);
  return res.json();
}

/** 极简 CDP 客户端（Node 内置 WebSocket）。 */
class Cdp {
  constructor(wsUrl) {
    this.nextId = 1;
    this.pending = new Map();
    this.events = [];
    this.ws = new WebSocket(wsUrl);
  }
  open() {
    return new Promise((resolve, reject) => {
      this.ws.addEventListener("open", () => resolve(), { once: true });
      this.ws.addEventListener("error", (event) => reject(new Error(`ws error: ${event.message || ""}`)), { once: true });
    });
  }
  async waitOpen() {
    while (this.ws.readyState !== 1) await sleep(50);
  }
  onMessage(event) {
    const msg = JSON.parse(event.data);
    if (msg.id !== undefined && this.pending.has(msg.id)) {
      const { resolve, reject } = this.pending.get(msg.id);
      this.pending.delete(msg.id);
      if (msg.error) reject(new Error(`${msg.error.code}: ${msg.error.message}`));
      else resolve(msg.result);
    } else if (msg.method) {
      this.events.push(msg);
    }
  }
  send(method, params = {}) {
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }
  close() { try { this.ws.close(); } catch { /* ignore */ } }
}

async function newPage(debugHost) {
  const target = await httpJson(`http://${debugHost}/json/new?about:blank`, { method: "PUT" });
  const cdp = new Cdp(target.webSocketDebuggerUrl);
  cdp.ws.addEventListener("message", (event) => cdp.onMessage(event));
  await cdp.open();
  await cdp.send("Page.enable");
  await cdp.send("Runtime.enable");
  await cdp.send("Network.enable");
  await cdp.send("Log.enable");
  await cdp.send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 1200, deviceScaleFactor: 1, mobile: false });
  return cdp;
}

async function navigateAndSettle(cdp, url, settleMs = 1500, timeoutMs = 15000) {
  cdp.events.length = 0;
  console.log(`      导航 ${url}`);
  await cdp.send("Page.navigate", { url });
  const deadline = Date.now() + timeoutMs;
  let idleSince = Date.now() + settleMs;
  while (Date.now() < deadline) {
    await sleep(400);
    const state = await cdp.send("Runtime.evaluate", {
      expression: "document.readyState",
      returnByValue: true,
    }).catch(() => ({ result: { value: "loading" } }));
    if (state.result.value === "complete") {
      if (Date.now() >= idleSince) return true;
    } else {
      idleSince = Date.now() + settleMs;
    }
  }
  return false;
}

function consoleProblems(events) {
  const problems = [];
  for (const event of events) {
    if (event.method === "Runtime.exceptionThrown") {
      const detail = event.params.exceptionDetails;
      const text = (detail.exception && detail.exception.description) || detail.text || "exception";
      problems.push(`exception: ${text.split("\n")[0].slice(0, 200)}`);
    } else if (event.method === "Runtime.consoleAPICalled" && event.params.type === "error") {
      const text = (event.params.args || []).map((arg) => arg.value ?? arg.description ?? "").join(" ").slice(0, 200);
      problems.push(`console.error: ${text}`);
    } else if (event.method === "Log.entryAdded" && event.params.entry.level === "error") {
      problems.push(`log.error: ${String(event.params.entry.text || "").slice(0, 200)}`);
    }
  }
  return problems;
}

function apiRequests(events, method = "") {
  const urls = [];
  for (const event of events) {
    if (event.method === "Network.requestWillBeSent") {
      const url = String(event.params.request.url || "");
      if (url.includes("/api/")) {
        const pathOnly = url.slice(url.indexOf("/api/"));
        urls.push(`${event.params.request.method || method} ${pathOnly}`);
      }
    }
  }
  return urls;
}

async function screenshot(cdp, file) {
  const shot = await cdp.send("Page.captureScreenshot", { format: "png" });
  fs.writeFileSync(file, Buffer.from(shot.data, "base64"));
}

async function smokePage(cdp, { path: pagePath, name, clickText, afterClick, expectText, width }, baseUrl, outDir, tag, expects) {
  const problems = [];
  if (width) {
    await cdp.send("Emulation.setDeviceMetricsOverride", { width, height: 844, deviceScaleFactor: 1, mobile: true });
  }
  const settled = await navigateAndSettle(cdp, baseUrl + pagePath);
  if (!settled) problems.push("页面 15 秒内未稳定");

  if (clickText) {
    const clickResult = await cdp.send("Runtime.evaluate", {
      expression: `(() => { const buttons = Array.from(document.querySelectorAll("button")); const target = buttons.find(b => (b.textContent || "").includes(${JSON.stringify(clickText)})); if (!target) return "not-found"; target.click(); return "clicked"; })()`,
      returnByValue: true,
    }).catch(() => ({ result: { value: "error" } }));
    if (clickResult.result.value !== "clicked") {
      problems.push(`找不到按钮「${clickText}」：${clickResult.result.value}`);
    } else {
      await sleep(1800);
    }
  }
  const settledAfter = afterClick ? await navigateAndSettle(cdp, baseUrl + afterClick) : true;
  if (!settledAfter) problems.push("点击后页面未稳定");

  const textCheck = await cdp.send("Runtime.evaluate", {
    expression: "JSON.stringify({text: (document.body ? document.body.innerText.length : 0), root: document.getElementById('root') ? document.getElementById('root').children.length : 0})",
    returnByValue: true,
  }).catch(() => ({ result: { value: "{}" } }));
  const dom = JSON.parse(textCheck.result.value || "{}");
  if ((dom.text || 0) < 40 || (dom.root || 0) === 0) {
    problems.push(`疑似白屏（body 文本 ${dom.text} 字 / root 子节点 ${dom.root} 个）`);
  }

  const consoleIssues = consoleProblems(cdp.events);
  problems.push(...consoleIssues.map((item) => `console: ${item}`));

  if (Array.isArray(expectText)) {
    const textValue = String(dom.text);
    const bodyText = await cdp.send("Runtime.evaluate", {
      expression: "document.body ? document.body.innerText : ''",
      returnByValue: true,
    }).catch(() => ({ result: { value: "" } }));
    const fullText = String(bodyText.result.value || "");
    for (const needle of expectText) {
      if (!fullText.includes(needle)) problems.push(`页面缺少文本「${needle}」（现有 ${textValue} 字）`);
    }
  }

  const requests = apiRequests(cdp.events);
  for (const must of (expects.assertApi || [])) {
    if (!requests.some((req) => req.includes(must))) problems.push(`缺少期望请求 ${must}`);
  }
  for (const forbid of (expects.forbidApi || [])) {
    if (requests.some((req) => req.includes(forbid))) problems.push(`出现不应有的请求 ${forbid}（${requests.filter((req) => req.includes(forbid)).join("、")}）`);
  }

  const file = path.join(outDir, `${tag}-${name}.png`);
  await screenshot(cdp, file);
  const domInfo = `body 文本 ${dom.text} 字 / root 子节点 ${dom.root} 个`;
  const status = problems.length ? "FAIL" : "PASS";
  console.log(`[${status}] ${pagePath}${clickText ? `（点击「${clickText}」）` : ""} → ${file} (${domInfo})${problems.length ? `\n      ${problems.join("\n      ")}` : ""}`);
  if (problems.length) console.log(`      请求：${requests.join(" ")}`);
  return { name, status, problems, requests, file };
}

async function main() {
  const [baseUrl, outDir, tag, pagesJson, expectsJson] = process.argv.slice(2);
  if (!baseUrl || !outDir || !tag || !pagesJson) {
    console.error("用法：node scripts/tools/r7_m3_smoke.cjs <baseUrl> <outDir> <tag> <pagesJson> [expectsJson]");
    return 1;
  }
  const pages = JSON.parse(pagesJson);
  const expects = expectsJson ? JSON.parse(expectsJson) : {};
  fs.mkdirSync(outDir, { recursive: true });

  const profileDir = fs.mkdtempSync(path.join(os.tmpdir(), "r7m3-edge-"));
  const debugHost = `127.0.0.1:${DEBUG_PORT}`;
  const edge = spawn(EDGE, [
    "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
    "--disable-extensions", "--mute-audio", "--remote-allow-origins=*",
    `--remote-debugging-port=${DEBUG_PORT}`, `--user-data-dir=${profileDir}`,
    "about:blank",
  ], { stdio: "ignore" });

  try {
    // 等调试端口就绪。
    let version = null;
    for (let i = 0; i < 50; i += 1) {
      try {
        version = await httpJson(`http://${debugHost}/json/version`);
        break;
      } catch {
        await sleep(300);
      }
    }
    if (!version) throw new Error("Edge 调试端口未就绪");

    const results = [];
    for (const pageSpec of pages) {
      const spec = Array.isArray(pageSpec)
        ? {
          path: pageSpec[0], name: pageSpec[1], clickText: pageSpec[2], afterClick: pageSpec[3],
          pageExpects: typeof pageSpec[4] === "object" && pageSpec[4] !== null ? pageSpec[4] : {},
          expectText: Array.isArray(pageSpec[5]) ? pageSpec[5] : undefined,
          width: typeof pageSpec[6] === "number" ? pageSpec[6] : undefined,
        }
        : pageSpec;
      const mergedExpects = { ...expects, ...(spec.pageExpects || {}) };
      const cdp = await newPage(debugHost);
      try {
        results.push(await smokePage(cdp, spec, baseUrl, outDir, tag, mergedExpects));
      } finally {
        cdp.close();
      }
    }

    // 关闭浏览器：Browser.close 走 CDP，不误杀用户自己的 Edge；失败时按 PID 树强杀。
    try {
      const browserCdp = new Cdp(version.webSocketDebuggerUrl);
      browserCdp.ws.addEventListener("message", (event) => browserCdp.onMessage(event));
      await browserCdp.open();
      await browserCdp.send("Browser.close").catch(() => undefined);
    } catch {
      /* ignore */
    }
    await sleep(1000);
    try { edge.kill(); } catch { /* ignore */ }
    await sleep(1500);
    if (edge.pid) {
      try {
        require("node:child_process").execFileSync("taskkill", ["/PID", String(edge.pid), "/T", "/F"], { stdio: "ignore" });
      } catch { /* ignore */ }
    }
    for (let attempt = 0; attempt < 6; attempt += 1) {
      try {
        fs.rmSync(profileDir, { recursive: true, force: true });
        break;
      } catch {
        await sleep(800);
      }
    }

    const failed = results.filter((result) => result.status === "FAIL");
    if (failed.length) {
      console.error(`\n${failed.length}/${results.length} 个页面冒烟失败`);
      return 1;
    }
    console.log(`\n全部 ${results.length} 页冒烟通过（${tag}）。`);
    return 0;
  } catch (cause) {
    console.error("冒烟异常：", cause);
    try { edge.kill(); } catch { /* ignore */ }
    await sleep(1500);
    if (edge.pid) {
      try {
        require("node:child_process").execFileSync("taskkill", ["/PID", String(edge.pid), "/T", "/F"], { stdio: "ignore" });
      } catch { /* ignore */ }
    }
    for (let attempt = 0; attempt < 6; attempt += 1) {
      try {
        fs.rmSync(profileDir, { recursive: true, force: true });
        break;
      } catch {
        await sleep(800);
      }
    }
    return 1;
  }
}

main().then((code) => { process.exitCode = code; });
