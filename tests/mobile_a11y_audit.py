"""Read-only mobile/a11y browser audit. No packages or server restart required.

Run: python tests/mobile_a11y_audit.py
Options: --base-url URL --engine auto|playwright|cdp --output-dir DIR
PLAYWRIGHT_MODULE and NODE_BINARY override runtime discovery. Auto first tries
Node Playwright (like frontend_*_browser.cjs), then isolated Edge headless/CDP.
Results and optional screenshots live outside the repository by default.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
VIEWPORTS = [(390, 844), (768, 1024)]
RULES = r"""(() => {
  const root = document.documentElement;
  const visible = el => el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden';
  const describe = el => ({tag: el.tagName.toLowerCase(), class: el.getAttribute('class') || '',
    width: Math.round(el.getBoundingClientRect().width * 100) / 100});
  const name = el => el.getAttribute('aria-label') ||
    (el.getAttribute('aria-labelledby') || '').split(/\s+/).map(id => document.getElementById(id)?.textContent || '').join('').trim() ||
    el.textContent.trim() || el.getAttribute('title');
  const overflow = [...document.querySelectorAll('body *')].filter(visible).flatMap(el => {
    const rect = el.getBoundingClientRect();
    if (rect.right <= root.clientWidth + 1 && rect.left >= -1 && el.scrollWidth <= el.clientWidth + 1) return [];
    if (!rect.width || el instanceof SVGElement || el.classList.contains('sr-only')) return [];
    let container = el;
    while (container && container !== document.body && !/auto|scroll|hidden|clip/.test(getComputedStyle(container).overflowX)) container = container.parentElement;
    return [{...describe(el), left: Math.round(rect.left), right: Math.round(rect.right),
      scrollWidth: el.scrollWidth, container: container && container !== document.body ? describe(container) : null,
      containedScroll: !!container && /auto|scroll/.test(getComputedStyle(container).overflowX)}];
  });
  const scope = 'aside[aria-label="应用侧栏"] button, aside[aria-label="应用侧栏"] a, .app-mobile-header button, dialog[open] button';
  const unnamedControls = [...document.querySelectorAll(scope)].filter(visible).filter(el => !name(el)).map(describe);
  const focus = document.activeElement;
  const style = focus instanceof HTMLElement ? getComputedStyle(focus) : null;
  return {url: location.pathname + location.search, viewportWidth: innerWidth, clientWidth: root.clientWidth, scrollWidth: root.scrollWidth,
    h1: [...document.querySelectorAll('h1')].map(el => el.textContent.trim()), overflow, unnamedControls,
    focus: {tag: focus?.tagName, name: focus ? name(focus) : null,
      visible: !!style && focus.matches(':focus-visible') && ((style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) >= 2 && !['transparent', 'rgba(0, 0, 0, 0)'].includes(style.outlineColor)) || style.boxShadow !== 'none')},
    reducedMotion: matchMedia('(prefers-reduced-motion: reduce)').matches,
    moving: [...document.querySelectorAll('body *')].filter(visible).filter(el => el.getAnimations().some(a =>
      a.effect?.target === el && a.playState === 'running' && a.effect.getTiming().iterations === Infinity)).map(describe),
    text: document.querySelector('main')?.innerText.slice(0, 160)};
})()"""

# A tiny line-based adapter keeps the exact same DOM rules in both engines.
PLAYWRIGHT_RUNNER = r"""
const readline = require('node:readline');
(async () => {
  const {chromium} = require(process.argv[1]);
  const browser = await chromium.launch({headless: true, ...(process.platform === 'win32' ? {channel: 'msedge'} : {})});
  const context = await browser.newContext();
  const page = await context.newPage();
  const cdp = await context.newCDPSession(page);
  await cdp.send('Network.enable');
  console.log(JSON.stringify({ready: true}));
  for await (const line of readline.createInterface({input: process.stdin})) {
    try {
      const {method, args} = JSON.parse(line);
      let result;
      if (method === 'goto') await page.goto(args[0], {waitUntil: 'domcontentloaded', timeout: 30000});
      else if (method === 'viewport') await page.setViewportSize({width: args[0], height: args[1]});
      else if (method === 'evaluate') result = await page.evaluate(args[0]);
      else if (method === 'key') await page.keyboard.press(args[0]);
      else if (method === 'reduced') await page.emulateMedia({reducedMotion: args[0] ? 'reduce' : 'no-preference'});
      else if (method === 'latency') await cdp.send('Network.emulateNetworkConditions', {offline: false, latency: args[0], downloadThroughput: -1, uploadThroughput: -1});
      else if (method === 'screenshot') await page.screenshot({path: args[0], fullPage: true});
      else if (method === 'close') break;
      else throw new Error('Unknown method: ' + method);
      console.log(JSON.stringify({result: result ?? null}));
    } catch (e) { console.log(JSON.stringify({error: e.message})); }
  }
  await browser.close();
})().catch(e => { console.log(JSON.stringify({error: e.message})); process.exitCode = 1; });
"""


def fetch_json(url, method='GET'):
    with urlopen(Request(url, method=method), timeout=15) as response:
        return json.load(response)


class PlaywrightBrowser:
    def __init__(self, node, module):
        self.process = subprocess.Popen([node, '-e', PLAYWRIGHT_RUNNER, module], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding='utf-8')
        try:
            response = json.loads(self.process.stdout.readline())
            if not response.get('ready'):
                raise RuntimeError(response)
        except Exception:
            self.process.terminate()
            self.process.wait(timeout=10)
            raise

    def call(self, method, *args):
        self.process.stdin.write(json.dumps({'method': method, 'args': args}) + '\n')
        self.process.stdin.flush()
        response = json.loads(self.process.stdout.readline())
        if 'error' in response:
            raise RuntimeError(response['error'])
        return response['result']

    def close(self):
        if self.process.poll() is None:
            self.process.stdin.write('{"method":"close"}\n')
            self.process.stdin.flush()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                self.process.wait(timeout=10)


class WebSocket:
    """Minimal localhost RFC 6455 text client; stdlib only for the CDP fallback."""
    def __init__(self, url):
        parsed = urlsplit(url)
        self.socket = socket.create_connection((parsed.hostname, parsed.port), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode()
        self.socket.sendall((f'GET {parsed.path} HTTP/1.1\r\nHost: {parsed.netloc}\r\n'
                             f'Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n'
                             'Sec-WebSocket-Version: 13\r\n\r\n').encode())
        header = b''
        while not header.endswith(b'\r\n\r\n'):
            header += self.read(1)
        accept = base64.b64encode(hashlib.sha1((key + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11').encode()).digest())
        if b' 101 ' not in header or accept.lower() not in header.lower():
            raise RuntimeError('CDP WebSocket upgrade rejected')

    def read(self, count):
        data = b''
        while len(data) < count:
            chunk = self.socket.recv(count - len(data))
            if not chunk:
                raise RuntimeError('CDP connection closed')
            data += chunk
        return data

    def send(self, data, opcode=1):
        payload = data.encode() if isinstance(data, str) else data
        size = len(payload)
        length = bytes([0x80 | size]) if size < 126 else (b'\xfe' + struct.pack('!H', size) if size < 65536 else b'\xff' + struct.pack('!Q', size))
        mask = os.urandom(4)
        self.socket.sendall(bytes([0x80 | opcode]) + length + mask + bytes(x ^ mask[i % 4] for i, x in enumerate(payload)))

    def receive(self):
        message = b''
        while True:
            first, second = self.read(2)
            size = second & 127
            if size == 126:
                size = struct.unpack('!H', self.read(2))[0]
            elif size == 127:
                size = struct.unpack('!Q', self.read(8))[0]
            mask = self.read(4) if second & 128 else None
            payload = self.read(size)
            if mask:
                payload = bytes(x ^ mask[i % 4] for i, x in enumerate(payload))
            opcode = first & 15
            if opcode == 8:
                raise RuntimeError('CDP closed the socket')
            if opcode == 9:
                self.send(payload, 10)
                continue
            if opcode in (0, 1):
                message += payload
                if first & 128:
                    return json.loads(message)


class CDPBrowser:
    def __init__(self):
        edge = os.environ.get('EDGE_BINARY') or next((str(p) for p in [
            Path(os.environ.get('PROGRAMFILES(X86)', 'C:/Program Files (x86)')) / 'Microsoft/Edge/Application/msedge.exe',
            Path(os.environ.get('PROGRAMFILES', 'C:/Program Files')) / 'Microsoft/Edge/Application/msedge.exe',
        ] if p.is_file()), None) or shutil.which('microsoft-edge') or shutil.which('chromium')
        if not edge:
            raise RuntimeError('Edge not found; set EDGE_BINARY')
        self.profile = tempfile.TemporaryDirectory(prefix='mobile-a11y-edge-')
        self.process = subprocess.Popen([edge, '--headless=new', '--disable-gpu', '--no-first-run',
            '--no-default-browser-check', '--remote-debugging-address=127.0.0.1', '--remote-debugging-port=0',
            f'--user-data-dir={self.profile.name}', 'about:blank'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.ws = None
        self.serial = 0
        try:
            deadline = time.monotonic() + 20
            port_file = Path(self.profile.name) / 'DevToolsActivePort'
            while not port_file.exists() and time.monotonic() < deadline:
                time.sleep(.1)
            port = int(port_file.read_text().splitlines()[0])
            target = fetch_json(f'http://127.0.0.1:{port}/json/new?about:blank', 'PUT')
            self.ws = WebSocket(target['webSocketDebuggerUrl'])
            self.command('Page.enable')
            self.command('Runtime.enable')
            self.command('Network.enable')
        except Exception:
            self.close()
            raise

    def command(self, method, **params):
        self.serial += 1
        self.ws.send(json.dumps({'id': self.serial, 'method': method, 'params': params}))
        while True:
            result = self.ws.receive()
            if result.get('id') == self.serial:
                if 'error' in result:
                    raise RuntimeError(result['error'])
                return result.get('result', {})

    def call(self, method, *args):
        if method == 'evaluate':
            result = self.command('Runtime.evaluate', expression=args[0], returnByValue=True, awaitPromise=True)
            if 'exceptionDetails' in result:
                raise RuntimeError(result['exceptionDetails'])
            return result['result'].get('value')
        if method == 'goto':
            result = self.command('Page.navigate', url=args[0])
            if result.get('errorText'):
                raise RuntimeError(result['errorText'])
        elif method == 'viewport':
            self.command('Emulation.setDeviceMetricsOverride', width=args[0], height=args[1], deviceScaleFactor=1, mobile=False)
        elif method == 'reduced':
            self.command('Emulation.setEmulatedMedia', features=[{'name': 'prefers-reduced-motion', 'value': 'reduce' if args[0] else 'no-preference'}])
        elif method == 'latency':
            self.command('Network.emulateNetworkConditions', offline=False, latency=args[0], downloadThroughput=-1, uploadThroughput=-1)
        elif method == 'key':
            code = {'Tab': 9, 'Escape': 27}[args[0]]
            for kind in ('keyDown', 'keyUp'):
                self.command('Input.dispatchKeyEvent', type=kind, key=args[0], code=args[0], windowsVirtualKeyCode=code)
        elif method == 'screenshot':
            data = self.command('Page.captureScreenshot', captureBeyondViewport=True)
            Path(args[0]).write_bytes(base64.b64decode(data['data']))
        else:
            raise ValueError(method)

    def close(self):
        if self.ws:
            try:
                self.command('Browser.close')
            except (OSError, RuntimeError):
                pass
            self.ws.socket.close()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            self.process.wait(timeout=5)
        for _ in range(20):
            try:
                self.profile.cleanup()
                break
            except OSError:
                time.sleep(.1)


def playwright_candidates():
    home = Path.home()
    runtimes = [home / '.dsh/dsh-runtimes/dsh-primary-runtime/dependencies/node',
                home / '.cache/codex-runtimes/codex-primary-runtime/dependencies/node']
    nodes = [os.environ.get('NODE_BINARY'), shutil.which('node')]
    nodes += [str(p / 'bin/node.exe') for p in runtimes]
    modules = [os.environ.get('PLAYWRIGHT_MODULE'), str(ROOT / 'frontend/node_modules/playwright'), 'playwright']
    modules += [str(p / 'node_modules/playwright') for p in runtimes]
    for node in dict.fromkeys(n for n in nodes if n and Path(n).is_file()):
        for module in dict.fromkeys(m for m in modules if m):
            probe = subprocess.run([node, '-e', 'require(process.argv[1])', module], capture_output=True, timeout=10)
            if probe.returncode == 0:
                yield node, module


def wait_ready(browser):
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        if browser.call('evaluate', "!!document.querySelector('main') && !document.querySelector('main [aria-label=\"正在加载学习页\"]')"):
            # Let real API responses and entrance animations settle. No writes or mocks.
            time.sleep(1.5)
            return
        time.sleep(.1)
    raise RuntimeError('Application main did not render')


def audit(browser, args, subject_id):
    records, failures = [], []
    routes = ['/', '/practice', '/subjects', '/learning/' + subject_id, '/chat']

    def record(route, width, height, state='default', focus=False):
        result = browser.call('evaluate', RULES)
        result.update(route=route, viewport=f'{width}x{height}', state=state)
        issues = []
        if result['scrollWidth'] > result['clientWidth'] + 1:
            issues.append('horizontal overflow')
        if len(result['h1']) != 1:
            issues.append(f"h1 count={len(result['h1'])}")
        if result['unnamedControls']:
            issues.append('unnamed Sidebar/Modal controls')
        if focus and not result['focus']['visible']:
            issues.append('keyboard focus invisible')
        if focus:
            result['focusFailures'] = browser.call('evaluate', r"""(() => {
              const previous = document.activeElement;
              const failures = [];
              const scope = document.querySelector('dialog[open]') || document;
              for (const el of scope.querySelectorAll('a[href],button,input,select,textarea,summary,[tabindex]:not([tabindex="-1"])')) {
                if (!el.getClientRects().length || el.disabled || getComputedStyle(el).visibility === 'hidden') continue;
                el.focus({preventScroll: true});
                if (document.activeElement !== el) continue;
                const s = getComputedStyle(el);
                if (!el.matches(':focus-visible') || ((s.outlineStyle === 'none' || parseFloat(s.outlineWidth) < 2 || ['transparent','rgba(0, 0, 0, 0)'].includes(s.outlineColor)) && s.boxShadow === 'none'))
                  failures.push({tag: el.tagName, class: el.getAttribute('class'), outline: s.outline});
              }
              previous.focus({preventScroll: true});
              return failures;
            })()""")
            if result['focusFailures']:
                issues.append('focus indicator missing on rendered controls')
        if result['reducedMotion'] and result['moving']:
            issues.append('infinite animation with reduced motion')
        result['issues'] = issues
        records.append(result)
        failures.extend(f'{route} {width}x{height} {state}: {issue}' for issue in issues)
        print(f"{result['viewport']} {route} [{state}] {result['scrollWidth']}/{result['clientWidth']} h1={len(result['h1'])}: {', '.join(issues) or 'PASS'}", flush=True)
        if args.screenshots and state == 'default':
            name = ('learning' if route.startswith('/learning/') else route.strip('/') or 'library')
            browser.call('screenshot', str(args.output_dir / f'{name}-{width}.png'))

    for width, height in VIEWPORTS:
        browser.call('viewport', width, height)
        for route in routes:
            browser.call('goto', args.base_url + route)
            wait_ready(browser)
            record(route, width, height)
            browser.call('key', 'Tab')
            record(route, width, height, 'keyboard', focus=True)
            if route == '/practice':
                for tab in ['quiz', 'review', 'good-questions', 'cram']:
                    browser.call('evaluate', f"document.getElementById('practice-tab-{tab}').click()")
                    time.sleep(.6)
                    record(route, width, height, 'tab-' + tab)
            if route == '/subjects':
                opened = browser.call('evaluate', "(() => { const b = [...document.querySelectorAll('main button')].find(b => b.textContent.trim() === '新建学科'); b?.focus(); b?.click(); return !!b; })()")
                if not opened:
                    raise RuntimeError('New subject modal trigger not found')
                time.sleep(.3)
                if not browser.call('evaluate', "!!document.querySelector('dialog[open][aria-labelledby]')"):
                    raise RuntimeError('Modal did not open')
                browser.call('key', 'Tab')
                record(route, width, height, 'modal-keyboard', focus=True)
                # A long title and tall body exercise the shared Modal's bounds.
                browser.call('evaluate', "(() => { const d = document.querySelector('dialog[open]'); d.querySelector('h2').textContent = '移动端长标题与弹窗正文滚动检查'.repeat(6); const content = document.createElement('div'); content.style.height = '120vh'; d.lastElementChild.append(content); })()")
                bounds = browser.call('evaluate', "(() => { const d = document.querySelector('dialog[open]'); const r = d.getBoundingClientRect(); return {top: r.top, bottom: r.bottom, height: innerHeight, scrollLocked: document.body.style.overflow === 'hidden'}; })()")
                if bounds['top'] < -1 or bounds['bottom'] > bounds['height'] + 1 or not bounds['scrollLocked']:
                    failures.append(f'Modal viewport/scroll lock failed: {width}: {bounds}')
                record(route, width, height, 'modal-long-content')
                trapped = browser.call('evaluate', "document.querySelector('dialog[open]').contains(document.activeElement)")
                for _ in range(8):
                    browser.call('key', 'Tab')
                    trapped = trapped and browser.call('evaluate', "document.querySelector('dialog[open]').contains(document.activeElement) || document.activeElement === document.body")
                browser.call('key', 'Escape')
                time.sleep(.1)
                restored = browser.call('evaluate', "!document.querySelector('dialog[open]') && document.activeElement.textContent.trim() === '新建学科'")
                if not trapped or not restored:
                    failures.append(f'Modal focus trap/restore failed: {width}')
            if route == '/' and width == 390:
                browser.call('evaluate', "(() => { const b = document.querySelector('[aria-label=\"打开菜单\"]'); b.focus(); b.click(); })()")
                time.sleep(.3)
                browser.call('key', 'Tab')
                record(route, width, height, 'drawer-keyboard', focus=True)
                trapped = True
                for _ in range(12):
                    browser.call('key', 'Tab')
                    trapped = trapped and browser.call('evaluate', "document.querySelector('#mobile-navigation').contains(document.activeElement) || document.activeElement === document.body")
                browser.call('key', 'Escape')
                time.sleep(.1)
                restored = browser.call('evaluate', "!document.querySelector('#mobile-navigation') && document.activeElement.getAttribute('aria-label') === '打开菜单'")
                if not trapped or not restored:
                    failures.append('Sidebar focus trap/restore failed')
            browser.call('reduced', True)
            time.sleep(.2)
            record(route, width, height, 'reduced-motion')
            browser.call('reduced', False)
        # Exercise the actual SPA loading/error branches without writing data.
        learning = '/learning/' + subject_id
        browser.call('latency', 2500)
        browser.call('reduced', True)
        browser.call('evaluate', f"history.pushState(null, '', {json.dumps(learning)}); dispatchEvent(new PopStateEvent('popstate'))")
        time.sleep(.15)
        if not browser.call('evaluate', "!!document.querySelector('[aria-label=\"正在加载学习页\"]')"):
            raise RuntimeError('Learning loading state was not exercised')
        record(learning, width, height, 'loading-reduced-motion')
        browser.call('latency', 0)
        browser.call('reduced', False)
        wait_ready(browser)
        record(learning, width, height, 'loading-to-ready')
        missing = '/learning/__mobile_audit_missing_subject__'
        browser.call('goto', args.base_url + missing)
        wait_ready(browser)
        if not browser.call('evaluate', "document.querySelector('main').textContent.includes('学习页加载失败')"):
            raise RuntimeError('Learning error state was not exercised')
        record(missing, width, height, 'error-fallback')
    return records, failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', default='http://127.0.0.1:8000')
    parser.add_argument('--engine', choices=['auto', 'playwright', 'cdp'], default='auto')
    parser.add_argument('--subject-id', help='Override automatic 红岩 subject discovery')
    parser.add_argument('--output-dir', type=Path, default=Path(tempfile.gettempdir()) / 'study-agent-mobile-a11y')
    parser.add_argument('--screenshots', action='store_true')
    args = parser.parse_args()
    args.base_url = args.base_url.rstrip('/')
    args.output_dir.mkdir(parents=True, exist_ok=True)
    browser = None
    try:
        subjects = fetch_json(args.base_url + '/api/subjects')
        subject_id = args.subject_id or next((s['id'] for s in subjects if '红岩' in s['name']), None)
        if not subject_id:
            raise RuntimeError('红岩 subject not found; use --subject-id for a prepared test database')
        if args.engine != 'cdp':
            for node, module in playwright_candidates():
                try:
                    browser = PlaywrightBrowser(node, module)
                    engine = f'Playwright + Edge ({node}; {module})'
                    break
                except Exception as error:
                    print(f'Playwright unavailable: {error}', file=sys.stderr)
            if browser is None and args.engine == 'playwright':
                raise RuntimeError('No usable Node/Playwright runtime; set NODE_BINARY / PLAYWRIGHT_MODULE')
        if browser is None:
            browser = CDPBrowser()
            engine = 'Edge headless + stdlib CDP rules'
        print('Engine: ' + engine, flush=True)
        records, failures = audit(browser, args, subject_id)
        result = {'engine': engine, 'baseUrl': args.base_url, 'subjectId': subject_id,
                  'records': records, 'failures': failures}
        output = args.output_dir / 'results.json'
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'{len(records)} checks, {len(failures)} failures. Results: {output}')
        return bool(failures)
    finally:
        if browser:
            browser.close()


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    try:
        sys.exit(main())
    except Exception as exc:
        print(f'Audit failed: {exc}', file=sys.stderr)
        sys.exit(2)
