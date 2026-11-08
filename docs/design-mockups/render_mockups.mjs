/** Re-render and audit all 12 views using Microsoft Edge headless. Node 22+, no packages. */
import { spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, writeFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const root = dirname(fileURLToPath(import.meta.url));
const edge = [process.env.EDGE_PATH, 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', 'C:/Program Files/Microsoft/Edge/Application/msedge.exe'].find(p => p && existsSync(p));
if (!edge) throw new Error('Microsoft Edge not found. Set EDGE_PATH.');
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const directions = [['a', 'paper-studio'], ['b', 'duolingo'], ['c', 'linear'], ['d', 'homework']];
const requested = process.argv.slice(2);
const report = { browser: 'Microsoft Edge headless', viewport: { width: 1440, height: 900, deviceScaleFactor: 1 }, views: [], errors: [] };

async function connect(wsUrl) {
  const ws = new WebSocket(wsUrl);
  const pending = new Map();
  let id = 0;
  await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
  ws.onmessage = event => {
    const message = JSON.parse(event.data);
    if (!message.id || !pending.has(message.id)) return;
    const { resolve, reject, timer } = pending.get(message.id);
    pending.delete(message.id); clearTimeout(timer);
    if (message.error) reject(new Error(JSON.stringify(message.error))); else resolve(message.result);
  };
  return {
    ws,
    send(method, params = {}, sessionId) {
      return new Promise((resolve, reject) => {
        const n = ++id;
        const timer = setTimeout(() => { pending.delete(n); reject(new Error(`CDP timeout: ${method}`)); }, 15000);
        pending.set(n, { resolve, reject, timer });
        ws.send(JSON.stringify({ id: n, method, params, ...(sessionId ? { sessionId } : {}) }));
      });
    }
  };
}

for (const [direction, slug] of directions) {
  if (requested.length && !requested.includes(direction)) continue;
  const profile = mkdtempSync(join(tmpdir(), 'ai-learner-mockups-'));
  // Browser caches are temporary OS runtime data, outside the repository.
  const profileAbsolute = resolve(profile);
  if (!profileAbsolute.startsWith(resolve(tmpdir()) + '\\') && !profileAbsolute.startsWith(resolve(tmpdir()) + '/')) throw new Error('Unsafe temporary profile path');
  let client;
  const proc = spawn(edge, ['--headless=new', '--disable-gpu', '--hide-scrollbars', '--no-first-run', '--no-default-browser-check', '--remote-debugging-port=0', `--user-data-dir=${profile}`, '--window-size=1440,900', '--force-device-scale-factor=1', '--force-color-profile=srgb', '--disable-extensions', '--disable-background-networking', 'about:blank'], { windowsHide: true, stdio: 'ignore' });
  try {
    let port;
    for (let tries = 0; tries < 120; tries++) {
      const activePort = join(profile, 'DevToolsActivePort');
      if (existsSync(activePort)) { port = readFileSync(activePort, 'utf8').split('\n')[0].trim(); break; }
      await sleep(100);
    }
    if (!port) throw new Error('Edge did not expose DevToolsActivePort');
    const version = await (await fetch(`http://127.0.0.1:${port}/json/version`)).json();
    client = await connect(version.webSocketDebuggerUrl);
    const { targetId } = await client.send('Target.createTarget', { url: 'about:blank' });
    const { sessionId } = await client.send('Target.attachToTarget', { targetId, flatten: true });
    const send = (method, params) => client.send(method, params, sessionId);
    const evaluate = async expression => {
      const result = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
      if (result.exceptionDetails) throw new Error(JSON.stringify(result.exceptionDetails));
      return result.result.value;
    };
    await send('Page.enable'); await send('Runtime.enable'); await send('Network.enable');
    // The artifact must function with network traffic unavailable.
    await send('Network.emulateNetworkConditions', { offline: true, latency: 0, downloadThroughput: -1, uploadThroughput: -1 });
    await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
    for (const screen of ['library', 'knowledge', 'vocabulary']) {
      const url = pathToFileURL(join(root, `${direction}-${slug}.html`));
      url.searchParams.set('screen', screen);
      await send('Page.navigate', { url: url.href });
      for (let tries = 0; tries < 60; tries++) {
        if (await evaluate(`document.readyState === 'complete' && typeof window.mockupState === 'function'`)) break;
        await sleep(100);
      }
      await sleep(450);
      await evaluate(`document.fonts.ready.then(() => true)`);
      // Motion exists in B; pause at a stable phase for the selection screenshots.
      await evaluate(`document.getAnimations().forEach(a => { a.currentTime = 800; a.pause(); })`);
      const metrics = await evaluate(`(() => {
        const screen=document.querySelector('.screen:not([hidden])');
        const visible=e=>e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden';
        const leaves=[...screen.querySelectorAll('a,button,input,h1,h2,h3,p,small,span,strong,td')].filter(e=>visible(e)&&!e.closest('svg')&&e.textContent.trim()&&!e.classList.contains('sr-only'));
        const out=leaves.filter(e=>{const r=e.getBoundingClientRect();return r.left<-.5||r.right>1440.5||r.top<-.5||r.bottom>900.5;}).map(e=>({tag:e.tagName,class:e.className,text:e.textContent.trim().slice(0,80),rect:{x:Math.round(e.getBoundingClientRect().x),y:Math.round(e.getBoundingClientRect().y),bottom:Math.round(e.getBoundingClientRect().bottom),right:Math.round(e.getBoundingClientRect().right)}}));
        const clipped=leaves.filter(e=>{const r=e.getBoundingClientRect();for(let p=e.parentElement;p&&p!==screen;p=p.parentElement){const s=getComputedStyle(p);if(['hidden','clip'].includes(s.overflowY)){const pr=p.getBoundingClientRect();if(r.bottom>pr.bottom+1)return true;}}return false;}).map(e=>e.textContent.trim().slice(0,60));
        return {state:window.mockupState(),screenSize:{width:screen.offsetWidth,height:screen.offsetHeight},documentSize:{width:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight},outOfBounds:out,clipped,externalResources:performance.getEntriesByType('resource').filter(r=>/^https?:/.test(r.name)).map(r=>r.name),visibleButtons:[...screen.querySelectorAll('button,a.btn')].filter(visible).map(e=>e.textContent.trim())};
      })()`);
      const screenshot = `${direction}-${screen}.png`;
      const { data } = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false, clip: { x: 0, y: 0, width: 1440, height: 900, scale: 1 } });
      const png = Buffer.from(data, 'base64');
      writeFileSync(join(root, screenshot), png);
      const pngSize = { width: png.readUInt32BE(16), height: png.readUInt32BE(20) };
      const checks = [];
      if (screen === 'vocabulary') {
        await evaluate(`document.querySelector('.screen:not([hidden]) [data-flip]').click()`);
        checks.push({ name: 'flip hides definitions and disables ratings', pass: await evaluate(`!mockupState().showingAnswer && [...document.querySelectorAll('.screen:not([hidden]) .answer')].every(e=>e.hidden) && document.querySelector('.screen:not([hidden]) [data-rating]').disabled`) });
        await send('Input.dispatchKeyEvent', { type: 'keyDown', code: 'Space', key: ' ' });
        await send('Input.dispatchKeyEvent', { type: 'keyUp', code: 'Space', key: ' ' });
        checks.push({ name: 'space reveals answer', pass: await evaluate(`mockupState().showingAnswer`) });
        await send('Input.dispatchKeyEvent', { type: 'keyDown', code: 'Digit3', key: '3' });
        await send('Input.dispatchKeyEvent', { type: 'keyUp', code: 'Digit3', key: '3' });
        checks.push({ name: 'rating advances to ambition and 8/20', pass: await evaluate(`mockupState().word==='ambition'&&document.querySelector('.screen:not([hidden]) [data-session-count]').textContent==='8 / 20'`) });
      }
      if (screen === 'library') {
        checks.push({ name: 'three learning destinations link to real offline views', pass: await evaluate(`['library','knowledge','vocabulary'].every(s=>document.querySelector('.screen:not([hidden]) a.navitem[href="?screen='+s+'"]'))`) });
        const hasSearch = await evaluate(`Boolean(document.querySelector('.screen:not([hidden]) [data-search]'))`);
        if (hasSearch) {
          await evaluate(`(()=>{const s=document.querySelector('.screen:not([hidden]) [data-search]');s.value='CET4';s.dispatchEvent(new Event('input',{bubbles:true}));})()`);
          checks.push({ name: 'search filters library to CET4', pass: await evaluate(`[...document.querySelectorAll('.screen:not([hidden]) [data-resource]')].filter(e=>!e.hidden).length===1`) });
        }
      }
      if (screen === 'knowledge') {
        await evaluate(`document.querySelector('.screen:not([hidden]) [data-knowledge="next"]').click()`);
        checks.push({ name: 'next displays basic differentiation card', pass: await evaluate(`document.querySelector('.screen:not([hidden]) .next-knowledge').textContent.includes('基本求导公式')`) });
      }
      const view = { direction, screen, file: `${direction}-${slug}.html`, screenshot, pngSize, ...metrics, checks };
      report.views.push(view);
      console.log(`${screenshot}: ${pngSize.width}x${pngSize.height}, outside=${metrics.outOfBounds.length}, clipped=${metrics.clipped.length}, interactions=${checks.every(c=>c.pass)?'PASS':'FAIL'}`);
      if (metrics.outOfBounds.length) console.log(JSON.stringify(metrics.outOfBounds));
      if (checks.some(c=>!c.pass)) report.errors.push({ direction, screen, checks: checks.filter(c=>!c.pass) });
    }
  } catch (error) {
    report.errors.push({ direction, error: error.message });
    console.error(direction, error.message);
  } finally {
    if (client) { try { await client.send('Browser.close'); } catch {} client.ws.close(); }
    // Required memory discipline: terminate Edge after rendering each direction.
    spawnSync('taskkill', ['/F', '/IM', 'msedge.exe'], { windowsHide: true, stdio: 'ignore' });
    proc.kill();
    await sleep(250);
    // Verify target path is the generated profile under the system temporary directory.
    if (profileAbsolute === resolve(profile) && (profileAbsolute.startsWith(resolve(tmpdir()) + '\\') || profileAbsolute.startsWith(resolve(tmpdir()) + '/'))) {
      try { rmSync(profileAbsolute, { recursive: true, force: true, maxRetries: 4, retryDelay: 150 }); } catch {}
    }
  }
}
writeFileSync(join(root, 'render-report.json'), JSON.stringify(report, null, 2));
if (report.errors.length || report.views.some(v => v.outOfBounds.length || v.clipped.length || v.pngSize.width!==1440 || v.pngSize.height!==900)) process.exitCode = 1;
