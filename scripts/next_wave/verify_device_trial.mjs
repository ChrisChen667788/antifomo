// Synthetic events test this offline instrument, not physical devices or a11y speech.
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFile } from "node:fs/promises";
import { existsSync } from "node:fs";

const { chromium, webkit } = createRequire(import.meta.url)(process.env.R26_PLAYWRIGHT || "playwright");
const source = new URL("device_trial.html", import.meta.url).href;
const chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const errors = [];
async function test(browser, name, device, negative) {
 const page = await browser.newPage({
   viewport: {width: device==="mac"?980:320,height:700},
   hasTouch: device!=="mac", acceptDownloads:true, colorScheme:negative?"dark":"light",
   offline:true
 });
 page.setDefaultTimeout(7000);
 page.on("pageerror", e=>errors.push(e.message));
 page.on("request", req=>{
  if (req.url()!==source && !req.url().startsWith("blob:")) errors.push("unexpected request");
 });
 const q=s=>page.locator("#"+s);
 // WebKit blocks even file: navigation with offline mode; parse the same bytes in memory.
 if(name === 'webkit') await page.setContent(await readFile(new URL(source),'utf8'));
 else await page.goto(source);
 await q("begin").click();
 assert.equal(await q("tasks").isVisible(),false);
 await q("device").selectOption(device);
 await q("system").fill("18.3");
 await q("mode").selectOption("declared");
 await q("begin").click();
 await q("tasks").waitFor();
 assert.equal(await q("device").isDisabled(),true);
 const fit=async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth+1));
 await fit();
 if (device==="mac"){
  await q("heading").click();await q("close").click();
  assert.equal(await page.evaluate(()=>document.activeElement.id),"heading");
  await q("safari-check").selectOption("confirmed");
  await q("start").click();
  if(negative) await q("route").locator("button").nth(2).focus();
  else for(const i of [1,2,3]) await q("route").locator("button").nth(i).focus();
  await q("voiceover-check").selectOption("confirmed");
 }else{
  await q("before").click();
  if(!negative) await page.evaluate(()=>{document.documentElement.style.fontSize="200%"});
  await q("after").click();
  await fit();
  await q("large_text-check").selectOption("confirmed");
  for(const i of (negative?[1,0,2]:[0,1,2])) await q("targets").locator("button").nth(i).tap();
  await q("touch-check").selectOption("confirmed");
  await q("phrase").focus();
  const composition = type=>q("phrase").evaluate((el,t)=>el.dispatchEvent(new CompositionEvent(t,{bubbles:true,data:"test-canary"})),type);
  if(negative)await composition("compositionend");
  await composition("compositionstart");await composition("compositionupdate");
  await q("phrase").press("Enter");
  assert.match(await q("ime-note").innerText(),/未触发搜索/);
  await composition("compositionend");
  await q("phrase").fill(negative?"secret-canary":"验收");
  await q("submit").click();
  await q("ime-check").selectOption("confirmed");
 }
 const downloading=page.waitForEvent("download");
 await q("save").click();
 const saved = await downloading;
 const text=await readFile(await saved.path(),"utf8");
 assert.equal(text,await q("json").inputValue());
 assert.doesNotMatch(text,/canary/);
 const data=JSON.parse(text);
 assert.equal(data.origin,"automation");
 assert.equal(data.device,device);
 for(const k of ["physical","passed","proof_authenticity_verified","production_approved"])assert.equal(data[k],false);
 assert.equal(data.actions.length,device==="mac"?2:3);
 const checks=Object.fromEntries(data.actions.map(row=>[row.action,row]));
 if(device==="mac"){
   assert.ok(checks.safari.events.returned);
   assert.equal(checks.voiceover.missing,negative);
   assert.equal(checks.voiceover.issues.length>0,negative);
   assert.equal(checks.voiceover.requires_review,negative);
 }else{
   assert.equal(checks.large_text.issues.length>0,negative);
   assert.equal(checks.touch.issues.length>0,negative);
   assert.equal(checks.ime.events.deferred_enter,1);
   assert.equal(checks.ime.events.matches,!negative);
   assert.ok(checks.ime.issues.includes("合成事件非系统触发"));
   assert.equal(checks.ime.issues.includes("合成事件顺序异常"),negative);
   assert.equal(checks.ime.requires_review,true);
   await q("phrase").fill("different");
   assert.equal(await q("ime-check").inputValue(),"pending");
   assert.equal(await q("json").inputValue(),"");
 }
 await page.close();
 console.log(name,device,negative?"failure detection":"expected flow","OK");
}
for (const engine of [chromium,webkit]) {
 const browser=await engine.launch({headless:true,...(engine===chromium&&existsSync(chrome)?{executablePath:chrome}:{})});
 try{
  for(const [device,negative] of [["ios",false],["android",true],["mac",false],["mac",true]])
    await test(browser,engine.name(),device,negative);
 }finally{await browser.close()}
}
assert.deepEqual(errors,[]);
console.log("8 offline simulations only · no physical or production acceptance");
