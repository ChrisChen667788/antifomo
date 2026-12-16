import assert from "node:assert/strict";
import { signInFromForm } from "./r5_browser_signin.mjs";

export async function verifyFirstVisit({page, fixture, web, click}) {
  const {space_id:space, opportunity_id:oid, participants} = fixture;
  const params = new URLSearchParams({space, tab:"business", opportunityId:oid, section:"overview"});
  const records=[];
  for (const width of [1440, 390]) {
    await page.setViewport({width,height:width===390 ? 844 : 1000});
    await page.goto(web + "/commercial?" + params, {waitUntil:"networkidle2"});
    await signInFromForm(page, "seller", fixture.password);
    await click("填写商机首访单");
    await page.waitForSelector('[name="customer_facts"]', {visible:true});
    const metrics=await page.evaluate(() => {
      const field=document.querySelector('[name="customer_facts"]');
      const box=field.getBoundingClientRect();
      const form=field.closest("form");
      return {viewport:innerWidth, document_width:document.documentElement.scrollWidth,
        first_field_top:Math.round(box.top), height:innerHeight,
        columns:new Set([...form.querySelectorAll('input,textarea,select')].map(el=>Math.round(el.getBoundingClientRect().left))).size,
        visible_questions:form.closest("section").querySelectorAll("ol > li").length};
    });
    assert.equal(metrics.viewport,metrics.document_width);
    assert.equal(metrics.visible_questions,3);
    assert(metrics.first_field_top < metrics.height, JSON.stringify(metrics));
    if(width===390) assert.equal(metrics.columns,1, JSON.stringify(metrics));
    const reply="合成买方确认需要验收审计记录 "+width;
    await page.type('[name="customer_facts"]',reply);
    await page.select('[name="owner_id"]',participants.sa);
    await page.$eval('[name="due_at"]',e=>{
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(e,"2027-03-02T16:30");
      e.dispatchEvent(new Event("input",{bubbles:true}));
    });
    const post=page.waitForResponse(r=>r.request().method()==="POST" && r.url().endsWith("/meetings"));
    await click("保存首访并分派");
    const response=await post;
    assert.equal(response.status(),200);
    const receipt=await response.json();
    assert.equal(receipt.data.owner_id,participants.sa);
    assert.equal(receipt.data.customer_facts,reply);
    assert.equal(new Date(receipt.data.due_at).toISOString(),"2027-03-02T08:30:00.000Z");
    await page.waitForFunction(()=>document.querySelector('[name="customer_facts"]')?.value==="");
    await click("返回商机");
    await page.waitForFunction(()=>new URL(location).searchParams.get("tool")!=="firstVisit");
    records.push({...metrics,owner_matches:true,saved:true,returned:true});
  }
  const context = await page.browser().createBrowserContext();
  try {
    const receiver=await context.newPage();
    const dest=new URL(web+"/commercial?"+params);dest.searchParams.set("tool","firstVisit");dest.searchParams.set("section","presales");
    await receiver.goto(dest.href,{waitUntil:"networkidle2"});
    await signInFromForm(receiver,"sa",fixture.password);
    await receiver.waitForFunction(()=>document.body.textContent.includes("合成买方确认需要验收审计记录 390"));
    return {environment:"isolated synthetic", sales_views:records, independent_presales_readback:true};
  } finally {await context.close();}
}
