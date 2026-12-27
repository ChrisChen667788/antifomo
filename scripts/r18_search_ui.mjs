// Offline component replay from the isolated project API probe.
import { build } from "vite";
import puppeteer from "puppeteer-core";
import assert from "node:assert/strict";
import path from "node:path";
import { readFile, writeFile, mkdtemp, mkdir, rm } from "node:fs/promises";
import { fileURLToPath } from "node:url";

const root = path.resolve(fileURLToPath(new URL("../", import.meta.url)));
const ui = path.join(root, "src/components/commercial");
const destination = path.resolve(process.argv[2] || "output/r18-search");
await mkdir(destination, { recursive: true });
await mkdir(path.join(root, "output"), { recursive: true });
const tmp = await mkdtemp(path.join(root, "output", "method-test-"));
const entry = path.join(tmp, "frames.jsx");
const scene = JSON.parse(
  await readFile(path.join(destination, "scene.json"), "utf8"),
);
assert.equal(scene.items.length, 2);
const jsx = `
import {createRoot} from "react-dom/client";
import {useState} from "react";
import {MethodTools, MatchReview} from "@/components/commercial/r18-memory";
const data=${JSON.stringify(scene)};
function View(){
 const [input, change]=useState("交付验收样本怎样复测并保留环境版本？");
 const [result,set]=useState(data);
 return <>
 <h1>{input}</h1>
 <MethodTools busy={false} project={true} query={input} run={()=>{}} recall={result} fill={q=>{change(q); set(null)}} />
 {result && <MatchReview item={result.items[0]}/>}
 </>;
}
createRoot(document.querySelector("main")).render(<View/>);
`;
const skin = await readFile(path.join(ui, "workbench-edition.css"), "utf8");
const css = `
* {box-sizing:border-box}
:root {color-scheme:light;font:17px/1.55 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif}
body {margin:0;background:#f3f6fb;color:var(--work-text)}
button,select,input{font:inherit;color:inherit}
button{border:0;background:none}
p,dl,dd,dt,h1{margin:0}
article{max-width:862px;width:92%;margin:auto}
header,footer{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;color:var(--work-muted)}
header{border-bottom:1px solid var(--work-border);padding-bottom:12px}
header b {letter-spacing:-.03em;color:var(--work-accent);font-size:1.24rem}
footer{font-size:.79rem;padding-top:6px}
h1{letter-spacing:-.035em;font-size:1.75rem;line-height:1.32;margin:22px 0 18px}
body{min-height:100vh;display:flex;align-items:center;padding:18px 0}
details{background:var(--work-page)}
@media(max-width:640px){:root{font-size:16px}h1{font-size:1.45rem}}
`;
let browser;
try {
  await writeFile(entry, jsx);
  const result = await build({
    root,
    configFile: false,
    envFile: false,
    logLevel: "error",
    css: { postcss: { plugins: [] } },
    resolve: { alias: { "@": path.join(root, "src") } },
    define: { "process.env.NODE_ENV": '"production"' },
    build: {
      write: false,
      lib: { entry, formats: ["iife"], name: "Presentation" },
    },
  });
  const files = (Array.isArray(result) ? result[0] : result).output;
  const code = files.find((f) => f.type === "chunk").code;
  const sheets = files
    .filter((f) => f.fileName.endsWith(".css"))
    .map((f) => f.source)
    .join("\n");
  assert(sheets.length);
  browser = await puppeteer.launch({
    headless: true,
    executablePath:
      process.env.CHROME_PATH ||
      "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    args: [
      "--disable-background-networking",
      "--disable-extensions",
      "--disable-sync",
    ],
  });
  const p = await browser.newPage();
  const errors = [];
  p.on("pageerror", (error) => errors.push(error.message));
  await p.setOfflineMode(true);
  await p.setViewport({ width: 1180, height: 922, deviceScaleFactor: 1.5 });
  p.setDefaultTimeout(5000);
  await p.setContent(`<!doctype html><html lang="zh-CN"><body class="commercial-shell" data-workbench="candidate">
  <article><header><b>Anti-FOMO</b><span>项目经验　/　交付复验</span></header>
  <main></main><footer><span>方法对照与采用前自查</span><span>合成项目　/　组件演练</span></footer></article></body></html>`);
  await p.addStyleTag({ content: skin + "\n" + css + "\n" + sheets });
  await p.addScriptTag({ content: code });
  await p.waitForSelector("summary");
  const select = async (prefix) =>
    p.evaluate((prefix) => {
      const control = [...document.querySelectorAll("button, summary")].find(
        (el) => el.textContent.startsWith(prefix),
      );
      if (!control) throw Error(prefix);
      control.click();
    }, prefix);
  await select("对照前两条");
  await select("采用前自查");
  await p.evaluate(() =>
    document.querySelector('input[type="checkbox"]').click(),
  );
  await p.waitForFunction(() => document.body.innerText.includes("已核 1/4"));
  await p.evaluate(() => document.fonts.ready);
  await p.screenshot({
    path: path.join(destination, "method.png"),
    fullPage: true,
  });
  await p.setViewport({ width: 390, height: 844, deviceScaleFactor: 1 });
  assert(
    await p.evaluate(() => document.documentElement.scrollWidth <= 390),
    "narrow view overflow",
  );
  await select("按岗位选择");
  await select("售前");
  await select("替换问题");
  await p.waitForFunction(() =>
    document.querySelector("h1").textContent.includes("经销商"),
  );
  assert(
    !(await p.evaluate(() => document.body.innerText.includes("已核 1/4"))),
  );
  assert.deepEqual(errors, []);
  console.log(
    "1180 / 390 px: review, compare, role switch, clear and refill passed",
  );
} finally {
  await browser?.close();
  await rm(tmp, { recursive: true, force: true });
}
