// Real team UI against an isolated fixture produced by r5_provision_team_browser.py.
import assert from "node:assert/strict";
import {readFile,writeFile} from "node:fs/promises";
import puppeteer from "puppeteer-core";
import {signInFromForm} from "./r5_browser_signin.mjs";

const [seedFile, webAddress, apiAddress, outputFile] = process.argv.slice(2);
if (!outputFile) throw new Error("Usage: node scripts/r6_radar_browser.mjs SYNTHETIC-ACCESS WEB API OUTPUT");
const seed = JSON.parse(await readFile(seedFile,"utf8"));
const web = new URL(webAddress), api = new URL(apiAddress);
for (const url of [web,api]) assert(["localhost","127.0.0.1"].includes(url.hostname));
assert.equal(seed.username, "r5-browser-owner");
const browser = await puppeteer.launch({headless:true,executablePath:process.env.CHROME_PATH ?? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"});
try {
  const page = await browser.newPage();
  await page.setViewport({width:1440,height:1000});
  await page.setRequestInterception(true);
  page.on("request", req => {
    const u = new URL(req.url());
    if (u.protocol === "data:" || [api.origin,web.origin].includes(u.origin)) void req.continue();
    else void req.abort();
  });
  const errors=[], writes=[];
  page.on("pageerror",err=>errors.push(err.message));
  page.on("response",r=>{
    const u=new URL(r.url());
    if(u.origin===api.origin && u.pathname.includes("/radar-operations/") && r.request().method()!=="OPTIONS"){
      writes.push({action:u.pathname.endsWith("/refresh")?"receive":"subscribe",status:r.status()});
    }
  });
  async function click(text,selector="button"){
    const element=await page.waitForFunction((label,sel)=>[...document.querySelectorAll(sel)].find(el=>
      el.textContent.trim()===label && !el.disabled && el.getClientRects().length),{},text,selector);
    await element.asElement().click();await element.dispose();
  }
  const has = text=>page.waitForFunction(value=>document.body.innerText.includes(value),{},text);
  async function field(label,value){
    await page.evaluate((label,value)=>{
      const input=[...document.querySelectorAll("label")].find(el=>el.textContent.trim()===label)?.querySelector("input");
      if(!input) throw Error("Missing field: "+label);
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(input,value);
      input.dispatchEvent(new Event("input",{bubbles:true}));
    },label,value);
  }
  await page.goto(new URL("/commercial",web).href,{waitUntil:"networkidle2"});
  await signInFromForm(page,seed.username,seed.password);
  await click("情报雷达");await click("雷达运营");await has("合成仓储项目采购来源");
  await field("关注名称","仓储现场演练");
  await field("能力（多个词用逗号分隔）","仓储知识库");
  await page.evaluate(()=>[...document.querySelectorAll("label")].find(l=>l.textContent.trim()==="合成仓储项目采购来源").querySelector("input").click());
  await click("建立关注");await has("个人关注条件已保存。");await has("投标截止时间待核");
  await click("接收本次提醒");await has("新增 1 条站内提醒，已收过 0 条。");
  await click("接收本次提醒");await has("新增 0 条站内提醒，已收过 1 条。");
  await click("暂停关注");await click("恢复关注");await has("投标截止时间待核");
  await click("查看来源与补录入口");await click("人工导入已授权原文","summary");
  await has("本次导入授权依据");await has("获准路径");
  assert.equal(errors.length,0);
  assert.equal(writes.filter(v=>v.action==="receive" && v.status===200).length,2);
  assert(writes.some(v=>v.action==="subscribe" && v.status===201));
  const report={scope:"isolated synthetic fixture; local headless Chromium",account:"synthetic workspace owner",
    completed:["team login","source-level counts","personal interest","missing deadline","new receipt","duplicate receipt","pause and resume","source fallback form"],
    receipts:[{new:1,repeated:0},{new:0,repeated:1}],successful_writes:writes.length,page_errors:errors.length,
    public_subscription:false,desktop_automation:false};
  await writeFile(outputFile,JSON.stringify(report,null,2)+"\n");console.log(JSON.stringify(report));
}finally{await browser.close();}
