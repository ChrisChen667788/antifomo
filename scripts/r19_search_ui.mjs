// Offline component replay from the isolated project API probe.
import { build } from "vite";
import puppeteer from "puppeteer-core";
import assert from "node:assert/strict";
import path from "node:path";
import { readFile, writeFile, mkdtemp, mkdir, rm } from "node:fs/promises";
import { fileURLToPath } from "node:url";

const root = path.resolve(fileURLToPath(new URL("../", import.meta.url)));
const ui = path.join(root, "src/components/commercial");
const destination = path.resolve(process.argv[2] || "output/r19/search");
await mkdir(destination, { recursive: true });
await mkdir(path.join(root, "output"), { recursive: true });
const tmp = await mkdtemp(path.join(root, "output", "method-test-"));
const entry = path.join(tmp, "frames.jsx");
const scene = JSON.parse(
  await readFile(path.join(destination, "scene.json"), "utf8"),
);
assert.equal(scene.item.method_evidence.role_match, "cross");
const jsx = `
import {createRoot} from "react-dom/client";
import {useState} from "react";
import {MethodFollowup,RoleTransfer,SourceCheck} from "@/components/commercial/r19-memory";
const data=${JSON.stringify(scene)};
function View(){
 const [checked,set]=useState(false);
 const result={method_mode:"task",method_options:data.options,method_selected:checked?data.selected:null};
 return <>
 <h1>{data.query}</h1>
 <MethodFollowup result={result} busy={false} choose={()=>set(true)} reset={()=>set(false)} />
 {checked&&<>
   <RoleTransfer item={data.item}/>
   <b>{data.item.skill_fields.applies}</b>
   <p>{data.item.skill_fields.steps}</p>
   <SourceCheck body={data.original} markers={data.item.method_evidence.markers}/>
   <div>{data.original.raw_text}</div>
 </>}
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
  <main></main><footer><span>交付复测与依据核验</span><span>合成项目　/　组件演练</span></footer></article></body></html>`);
  await p.addStyleTag({ content: skin + "\n" + css + "\n" + sheets });
  await p.addScriptTag({ content: code });
  await p.waitForSelector("button");
  const select = async (prefix) =>
    p.evaluate((prefix) => {
      const control = [...document.querySelectorAll("button, summary")].find(
        (el) => el.textContent.startsWith(prefix),
      );
      if (!control) throw Error(prefix);
      control.click();
    }, prefix);
  await select("检查两轮");
  await p.waitForSelector("summary");
  await select("跨岗参考");
  await p.waitForSelector('input[type="checkbox"]');
  await p.evaluate(() =>
    document.querySelector('input[type="checkbox"]').click(),
  );
  await p.evaluate(() => document.fonts.ready);
  await p.screenshot({
    path: path.join(destination, "verification.png"),
    fullPage: true,
  });
  await p.setViewport({ width: 390, height: 844, deviceScaleFactor: 1 });
  assert(
    await p.evaluate(() => document.documentElement.scrollWidth <= 390),
    "narrow view overflow",
  );
  await select("返回修改");
  await p.waitForFunction(() => !document.querySelector("summary"));
  assert(
    !(await p.evaluate(() => document.body.innerText.includes("另建一轮记录"))),
  );
  assert.deepEqual(errors, []);
  console.log(
    "1180/390: select procedure, inspect handoff, locate evidence, reset passed",
  );
} finally {
  await browser?.close();
  await rm(tmp, { recursive: true, force: true });
}
