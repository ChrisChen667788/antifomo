import assert from "node:assert/strict";

// Measure the actual authenticated fetch with a disabled HTTP cache. DevTools adds latency to this disposable page only.
export async function measureEvidence(page, button, {expected, signalId, previousQuote, latency = 0}) {
  await page.setCacheEnabled(false);
  await page.emulateNetworkConditions(latency ? {latency, download:10000000, upload:10000000} : null);
  try {
    await button.evaluate((trigger, expectedText) => {
      trigger.addEventListener("click", () => {
        const start=performance.now();
        performance.clearMeasures("evidence-ready");
        const observer=new MutationObserver(() => {
          const text=document.querySelector('[aria-label="证据侧阅"] blockquote')?.textContent;
          if(text?.includes(expectedText)){
            performance.measure("evidence-ready",{start,end:performance.now()});
            observer.disconnect();
          }
        });
        observer.observe(document.querySelector("main"),{childList:true,subtree:true,characterData:true});
      },{once:true,capture:true});
    },expected);
    const fetchResponse=page.waitForResponse(r=>r.request().method()==="GET" &&
      new URL(r.url()).pathname==="/api/intelligence/signals/"+signalId+"/revisions");
    await button.click();
    let pendingChecked=false;
    if(latency){
      const status=await page.waitForSelector('[aria-label="证据侧阅"] [role="status"]',{visible:true});
      assert.match(await status.evaluate(n=>n.innerText),/正在核对原文权限/);
      const state=await page.$eval('[aria-label="证据侧阅"]',n=>({
        text:n.innerText, quotes:n.querySelectorAll("blockquote").length,
        buttons:[...n.querySelectorAll("button:not([disabled])")].map(b=>b.innerText),
      }));
      assert.equal(state.quotes,0);
      if(previousQuote) assert.ok(!state.text.includes(previousQuote));
      assert.deepEqual(state.buttons,["关闭原文"]);
      pendingChecked=true;
    }
    const response=await fetchResponse;
    assert.equal(response.status(),200);
    assert.equal(response.fromCache(),false);
    await page.waitForFunction(()=>performance.getEntriesByName("evidence-ready","measure").length>0);
    const milliseconds=await page.evaluate(()=>Math.round(performance.getEntriesByName("evidence-ready","measure")[0].duration));
    return {cache:"disabled",http_status:response.status(),click_to_quote_ms:milliseconds,added_latency_ms:latency,
      empty_pending_reader_checked:pendingChecked,samples:1};
  } finally {
    await page.emulateNetworkConditions(null);
  }
}

export async function verifyVisitLatency({page,route,click,data,record}) {
  const lot=data.lots.find(l=>l.key==="02");
  await route({...record,section:"presales",tool:"coaching",bidId:lot.bid,rowId:lot.row},"sa");
  const form='form:has([name=working_note])';
  await page.waitForSelector(form,{visible:true});
  const trigger=await page.waitForFunction(()=>[...document.querySelectorAll("button")].find(b=>b.innerText==="核对本包首访原文"));
  const cold=await measureEvidence(page,trigger.asElement(),{expected:"授权书",signalId:data.activeSignalId});
  await click("关闭原文");
  // While a different role's server response is still in flight, the previous role cannot submit a form.
  await page.emulateNetworkConditions({latency:450,download:10000000,upload:10000000});
  try {
    const read=page.waitForResponse(r=>r.url().includes("/coaching/first-visits?") && new URL(r.url()).searchParams.get("role")==="sales");
    await click("销售首访");
    await page.waitForFunction(()=>document.querySelector(".r7-first-visit [role=status]")?.innerText.includes("正在核对"));
    assert.equal(await page.$$eval(".r7-first-visit button",bs=>bs.some(b=>b.textContent==="登记跟进事项"&&b.getClientRects().length&&!b.disabled)),false);
    assert.equal((await read).status(),200);
    await page.waitForFunction(()=>document.querySelector(".r7-first-visit")?.innerText.includes("采购方认可谁出具"));
  } finally {
    await page.emulateNetworkConditions(null);
  }
  return {first_visit_evidence:cold,role_reload_latency_ms:450,hidden_previous_role_submit:true};
}
