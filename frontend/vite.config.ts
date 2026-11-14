import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

// 未安装 @types/node；仅声明运行时注入的 process.env 读取形状。
declare const process: { env: Record<string, string | undefined> };

// No PWA dependency is installed. Generate a versioned worker from the final
// output so public fonts/KaTeX and lazy chunks are cached before first use.
function offlineShell(): Plugin {
  let root: string;
  let output: string;
  return {
    name: "offline-shell",
    apply: "build",
    configResolved(config) { root = config.root; output = config.build.outDir; },
    async closeBundle() {
      // Vite runs this hook in Node. Runtime imports avoid requiring Node type
      // declarations in this browser-only project's TypeScript dependencies.
      const fsModule = "node:fs";
      const pathModule = "node:path";
      const cryptoModule = "node:crypto";
      const { readdirSync, readFileSync, writeFileSync } = await import(fsModule) as {
        readdirSync(path: string, options: { withFileTypes: true }): { name: string; isDirectory(): boolean }[];
        readFileSync(path: string): Uint8Array;
        writeFileSync(path: string, content: string): void;
      };
      const { join, resolve } = await import(pathModule) as {
        join(...paths: string[]): string; resolve(...paths: string[]): string;
      };
      interface Hash { update(data: string | Uint8Array): Hash; digest(encoding: "hex"): string }
      const { createHash } = await import(cryptoModule) as { createHash(algorithm: string): Hash };
      const outDir = resolve(root, output);
      const files: string[] = [];
      const walk = (directory: string, prefix = "") => {
        for (const entry of readdirSync(directory, { withFileTypes: true })) {
          const relative = `${prefix}${entry.name}`;
          if (entry.isDirectory()) walk(join(directory, entry.name), `${relative}/`);
          else if (relative !== "sw.js" && !relative.endsWith(".map")) files.push(relative);
        }
      };
      walk(outDir);
      files.sort();
      const hash = createHash("sha256");
      for (const file of files) hash.update(file).update(readFileSync(join(outDir, file)));
      const version = hash.digest("hex").slice(0, 16);
      writeFileSync(join(outDir, "sw.js"), `
const CACHE = 'ai-learner-shell-${version}';
const FILES = ${JSON.stringify(files.map(file => `/${file}`))};
const STATIC = new Set(FILES);
self.addEventListener('install', event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(
    FILES.map(url => new Request(url, { cache: 'reload' }))
  )));
});
self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    for (const key of await caches.keys()) {
      if (key.startsWith('ai-learner-shell-') && key !== CACHE) await caches.delete(key);
    }
    await self.clients.claim();
  })());
});
self.addEventListener('message', event => {
  if (event.data?.type === 'SKIP_WAITING') self.skipWaiting();
});
self.addEventListener('fetch', event => {
  const request = event.request;
  const url = new URL(request.url);
  // API responses must never be cached or replaced with HTML, including when
  // /api is opened as a navigation. Existing UI owns network error handling.
  if (request.method !== 'GET' || url.origin !== self.location.origin ||
      url.pathname === '/api' || url.pathname.startsWith('/api/')) return;
  if (request.mode === 'navigate') {
    event.respondWith(caches.open(CACHE).then(cache =>
      cache.match('/index.html').then(response => response || fetch(request))));
  } else if (STATIC.has(url.pathname)) {
    event.respondWith(caches.open(CACHE).then(cache =>
      cache.match(url.pathname).then(response => response || fetch(request))));
  }
});
`);
    },
  };
}
// 本地联调可指向其它后端（如 R7 冒烟用当前代码实例 8011），默认生产 8000。
const apiProxyTarget = process.env.VITE_API_PROXY_TARGET || "http://127.0.0.1:8000";
export default defineConfig({
  plugins: [react(), offlineShell()],
  base: "/",
  server: { proxy: { "/api": apiProxyTarget } },
  build: { outDir: "dist" },
});
