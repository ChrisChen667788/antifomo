// Local component close-ups. No workspace data, network, physical mouse, or mock API.
import { build } from "vite";
import puppeteer from "puppeteer-core";
import assert from "node:assert/strict";
import path from "node:path";
import { readFile, writeFile, mkdtemp, mkdir, rm } from "node:fs/promises";
import { fileURLToPath } from "node:url";

const root = path.resolve(fileURLToPath(new URL("../", import.meta.url)));
const ui = path.join(root, "src/components/commercial");
const destination = path.resolve(process.argv[2] || "docs/r17/delivery");
await mkdir(destination, { recursive: true });
await mkdir(path.join(root, "output"), { recursive: true });
const tmp = await mkdtemp(path.join(root, "output", "delivery-film-"));
const entry = path.join(tmp, "frames.jsx");
const shots = {
  change: ["交付项目", "范围变更", "加一轮联调，要多投入多少？"],
  acceptance: ["交付验收台账", "复测对比", "整改后，离验收标准还差几项？"],
  dispatch: ["工单与回访", "服务交班", "谁在值守，什么情况需要升级？"],
  recovery: ["客户成功计划", "健康诊断", "请求成功率，何时能回到目标线？"],
};
const jsx = `
import {createRoot} from "react-dom/client";
import {ScopeScenario} from "@/components/commercial/r17-handoff";
import {RunComparison} from "@/components/commercial/r17-acceptance";
import {EscalationBrief} from "@/components/commercial/r17-dispatch";
import {HealthRecovery} from "@/components/commercial/r17-success";

const data={items:[{id:"a",revision:2,title:"联调支持"}],changes:[
  {id:"1",status:"pending",item_id:"a",item_revision:2,new_value:"新增一轮全链路测试",effort_days:2.5,additional_cost:4800,delay_days:2,dependencies:"测试账号、脱敏样本与预发环境",acceptance_impact:"在原 50 项清单上复测，保留两轮报告"},
  {id:"2",status:"pending",item_id:"a",item_revision:2,new_value:"新增两轮全链路测试",effort_days:5,additional_cost:9600,delay_days:4,dependencies:"需保留预发环境",acceptance_impact:"保留三轮报告"},
]};
const protocol={basis_digest:"frozen",conditions_digest:"fixed",minimum_percent:96,sample_size:50};
const first={...protocol,kind:"sample",run_id:"first",parent_run:null,trace_id:"first",tested:50,passed:41,meets:false,workflow_minutes:14.5};
const retest={...first,kind:"retest",run_id:"retry",parent_run:"first",passed:46,workflow_minutes:11};
const row={revision:6,clocks:{as_of:"2026-12-18T09:15:00+08:00",first_response_minutes:6,response_status:"responded",reopen_count:1,overdue:true},
  data:{state:"open",contract:{id:"registered"},owner_id:"service",shift:{received:true,receiver_id:"service",
  readback:{escalation:"值班主管 → 平台组",observe_until:"2026-12-18T11:00:00+08:00",next_visit_at:"2026-12-18T14:00:00+08:00"}}},
  handover:{can_promise:true,missing:[],state:"accepted",on_duty:"service"}};
const observation={observed_on:"2026-12-18",active:28,eligible:37,successful:96,requests:100};
const views={
  change:<ScopeScenario prefix="demo" data={data}/>,
  acceptance:<RunComparison data={{protocol,samples:[first,retest]}}/>,
  dispatch:<EscalationBrief row={row} member={()=> "服务二组 · 林青"}/>,
  recovery:<HealthRecovery data={{targets:{adoption:80,reliability:98},observations:[{...observation,observed_on:"2026-12-11",eligible:35,requests:110},observation]}}/>,
};
createRoot(document.querySelector("main")).render(views[document.body.id]);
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
  for (const [key, [section, mode, title]] of Object.entries(shots)) {
    const p = await browser.newPage();
    const errors = [];
    p.on("pageerror", (error) => errors.push(error.message));
    await p.setOfflineMode(true);
    await p.setViewport({ width: 1024, height: 576, deviceScaleFactor: 1.875 });
    p.setDefaultTimeout(5000);
    await p.setContent(`<html lang="zh-CN"><body id="${key}" class="commercial-shell" data-workbench="candidate">
    <article><header><b>Anti-FOMO</b><span>${section}　/　${mode}</span></header><h1>${title}</h1>
    <main></main><footer><span>企业知识助手 · 接口联调</span><span>功能特写　/　合成演练数据</span></footer></article></body></html>`);
    await p.addStyleTag({ content: skin + "\n" + css + "\n" + sheets });
    await p.addScriptTag({ content: code });
    await p.waitForSelector("summary").catch((e) => {
      throw new Error(errors.join(",") || e.message);
    });
    await p.evaluate(() => {
      document.querySelector("summary").click();
      document.querySelector('input[type="checkbox"]')?.click();
    });
    await p.evaluate(() => document.fonts.ready);
    if (key === "change")
      await p.waitForFunction(() =>
        document.body.innerText.includes("4800.00"),
      );
    assert.deepEqual(errors, []);
    const height = await p.evaluate(() => document.body.scrollHeight);
    assert(height <= 576, key + " height " + height);
    await p.screenshot({ path: path.join(destination, key + ".png") });
    await p.setViewport({ width: 390, height: 844, deviceScaleFactor: 1 });
    assert(
      await p.evaluate(() => document.body.scrollWidth <= 390),
      key + " narrow overflow",
    );
    await p.close();
    console.log(key + " 1920x1080; 390px overflow check passed");
  }
} finally {
  await browser?.close();
  await rm(tmp, { recursive: true, force: true });
}
