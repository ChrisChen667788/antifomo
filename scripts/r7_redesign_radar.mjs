import assert from "node:assert/strict";
import { measureEvidence } from "./r7_workbench_read_latency.mjs";
import { signInFromForm } from "./r5_browser_signin.mjs";

export async function verifyRadarChanges({page,fixture,web,api,click,save}) {
  assert.equal(fixture.synthetic,true);
  assert.equal(new URL(api).hostname,"127.0.0.1");
  const session = await fetch(api+"/api/commercial/auth/login",{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({username:"seller",password:fixture.password})});
  assert.ok(session.ok);
  const headers = {Authorization:"Bearer "+(await session.json()).access_token,"Content-Type":"application/json"};
  async function post(path,body) {
    const res = await fetch(api+path,{method:"POST",headers,body:JSON.stringify(body)});
    assert.ok(res.ok,path+" "+res.status);return res.json();
  }
  const source = await post("/api/intelligence/sources",{
    space_id:fixture.space_id,name:"合成信息化采购变更栏目",entry_url:"https://changes.example/",approved_domains:["changes.example"],
    kind:"procurement",status:"active",authorization_ref:"isolated rehearsal",idempotency_key:"2362-change-source"});
  const ingest=(title,body,key)=>post("/api/intelligence/sources/"+source.id+"/imports",{
    url:"https://changes.example/deal",title,body:"项目编号：DEM-41\n包号：02\n"+body,
    authorization_ref:"isolated rehearsal",idempotency_key:key});
  await ingest("系统集成项目采购公告","投标截止时间：2028年9月10日14时00分","2362-original");
  const result = await ingest("系统集成项目更正公告",[
    "第02包投标截止时间、开标时间由2028年9月10日14时00分更正为2028年9月11日09时00分（北京时间）。",
    "第02包纸质保函送达由2028年8月25日09时00分更正为2028年9月11日09时00分。",
    "第02包技术要求：须提供利旧设备接口联调计划。",
    "第02包投标文件格式：须附集成计划与人员名单。"
  ].join("\n"),"2362-correction");
  const different=await post("/api/intelligence/sources/"+source.id+"/imports",{
    url:"https://changes.example/lot-01",title:"备用网络采购更正公告",body:"项目编号：DEM-41\n包号：01\n第01包技术要求：核实备用链路配置。",
    authorization_ref:"isolated rehearsal",idempotency_key:"2362-other-lot"});
  const revision=result.signals[0].revision_id;
  const url=new URL("/commercial",web);
  url.search=new URLSearchParams({tab:"intelligence",space:fixture.space_id,signalId:result.signals[0].id}).toString();
  await page.goto(url.href,{waitUntil:"networkidle2"});await signInFromForm(page,"seller",fixture.password);
  await click("核对本版变更事项");
  await page.waitForFunction(id=>document.querySelector('select[aria-label="更正或修订公告"]')?.value===id ||
    [...document.querySelectorAll('select')].some(s=>s.value===id),{},revision);
  const table=".r7-obligations";
  await page.waitForSelector(table);
  const getRows=()=>page.$$eval(table+" tbody tr",rs=>rs.map(r=>[...r.cells].map(c=>c.textContent)));
  const rows=await getRows();
  assert.match(rows.find(r=>r[0].includes("投标截止"))[1],/9月10日/);
  assert.match(rows.find(r=>r[0].includes("纸质保函"))[1],/8月25日/);
  assert.equal(rows.find(r=>r[0].includes("技术与实施"))[1],"原值待核");
  const check=async(title,options)=>{
    const handle=await page.waitForFunction((selector,term)=>[...document.querySelectorAll(selector+" tbody tr")].find(r=>r.cells[0].innerText.includes(term))?.querySelector("button"),{},table,title);
    const receipt=await measureEvidence(page,handle.asElement(),options);
    await click("关闭原文");
    return receipt;
  };
  const cold=await check("技术与实施",{expected:"利旧设备",signalId:result.signals[0].id});
  const chooser=await page.waitForFunction(id=>[...document.querySelectorAll("select")].find(s=>s.value===id),{},revision);
  await chooser.asElement().select(different.signals[0].revision_id);
  await check("技术与实施",{expected:"备用链路配置",signalId:different.signals[0].id});
  await chooser.asElement().select(revision);
  const delayed=await check("纸质保函",{expected:"8月25日",signalId:result.signals[0].id,
    previousQuote:"备用链路配置",latency:450});
  const bondRow=await page.waitForFunction(selector=>[...document.querySelectorAll(selector+" tbody tr")].find(r=>r.cells[0].innerText.includes("纸质保函")),{},table);
  const advice=await bondRow.asElement().$("summary"); await advice.click();
  await page.waitForFunction(()=>document.querySelector(".r7-obligations details[open]")?.innerText.includes("纸质件送达地点"));
  await click("售前");
  await page.waitForFunction(()=>document.querySelector(".r7-obligations details[open]")?.innerText.includes("向商务交接所需附件"));
  await save("radar-correction");
  await click("雷达收件箱"); await click("公告更正"); await page.waitForSelector(table);
  return {changed_obligations:rows.length,version:result.signals[0].version,exact_revision_from_signal:true,verified_spans:3,first_open:cold,cross_lot_delayed_read:delayed,role_advice:["sales","sa"]};
}
