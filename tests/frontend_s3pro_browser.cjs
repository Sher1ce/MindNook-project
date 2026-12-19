const path = require("node:path");
const assert = require("node:assert/strict");
const { chromium } = require(process.argv[2] || "playwright");
const frontend = path.resolve(__dirname, "../frontend");
process.chdir(frontend);
async function run() {
  const { createServer } = await import("../frontend/node_modules/vite/dist/node/index.js");
  const server = await createServer({ server: { port: 0, host: "127.0.0.1", open: false } });
  let browser;
  try {
    await server.listen();
    const base = server.resolvedUrls.local[0];
    browser = await chromium.launch({ headless: true, ...(process.platform === "win32" ? { channel: "msedge" } : {}) });
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    page.setDefaultTimeout(15000);
    page.on("pageerror", console.error);
    await page.route("**/*", route => {
      const url = route.request().url();
      if (url === base) return route.fulfill({ contentType: "text/html", body: '<div id="root"></div>' });
      if (!url.startsWith(base)) return route.abort();
      if (url.includes("/api/teaching-suggestions/")) return route.fulfill({ json: { draft_id: url.includes("/m/") ? "micro" : "chapter", route: "/courses" } });
      if (url.includes("/api/notes/n/confirm")) return route.fulfill({ json: { id: "n", status: "confirmed" } });
      if (url.startsWith(base+"api/")) return route.abort();
      return route.continue();
    });
    await page.goto(base);
    const script = require("../frontend/node_modules/esbuild").buildSync({
      stdin: { resolveDir: frontend, loader: "tsx", contents: `
        import {createRoot} from 'react-dom/client';
        import {MemoryRouter,useLocation} from 'react-router-dom';
        import {MicroLessonProposalCard} from './src/components/chat/MicroLessonProposalCard';
        import {CourseDraftBanner} from './src/components/courses/CourseDraftBanner';
        import {AutoDraftBadgeActions} from './src/components/notes/AutoDraftBadgeActions';
        import {RetestFeedback} from './src/components/review/RetestFeedback';
        import {TodayGreetingBar} from './src/components/home/TodayGreetingBar';
        function Scene(){
          const location=useLocation();
          return <><output>{location.search}</output>
            <TodayGreetingBar greeting={{headline:"今天学什么"}} subjects={[]} intent={{daily_budget_minutes:30}} examSprint={{sprint_active:true}} onSwitchToNormalPolicy={()=>window.restored=true}/>
            <CourseDraftBanner initialDrafts={[{id:"c", title:"函数与极限"}]}/>
            <MicroLessonProposalCard proposal={{id:"m",title:"极限"}}/>
            <RetestFeedback result={{auto_retest_scheduled:{task_id:"t"}}}/>
            <AutoDraftBadgeActions compact note={{id:"n", origin:"ai_draft", status:"draft"}} onConfirmed={()=>window.saved=true}/>
          </>;
        }
        createRoot(document.getElementById("root")).render(<MemoryRouter><Scene/></MemoryRouter>);
      ` }, bundle: true, write: false, jsx: "automatic", define: { "process.env.NODE_ENV": '"production"' },
    });
    await page.evaluate(() => import("/src/index.css").then(()=>true));
    await page.addScriptTag({ content: script.outputFiles[0].text });
    await page.getByText("一键开读").waitFor();
    for (const theme of ["paper","night","mist","sunny","cartoon"]) {
      const overflow = await page.evaluate(value => {
        document.documentElement.dataset.theme = value;
        return document.documentElement.scrollWidth - innerWidth;
      }, theme);
      assert.equal(overflow, 0, theme+" overflow "+overflow);
    }
    await page.getByText("切回常规",{exact:false}).first().click();
    await page.getByText("转正",{exact:true}).click();
    await page.waitForFunction(() => window.saved && window.restored);
    await page.getByText("一键开读").click();
    await page.getByText("?draft=chapter").waitFor();
    await page.getByText("一键开启微课").click();
    await page.getByText("?draft=micro").waitFor();
    await page.getByText("已安排 24 小时后复测",{exact:false}).waitFor();
    console.log("S3pro component interactions passed at 390px");
  } finally { await browser?.close(); await server.close(); }
}
run().catch(error => { console.error(error); process.exitCode=1; });
