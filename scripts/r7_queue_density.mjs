import assert from "node:assert/strict";
import { signInFromForm } from "./r5_browser_signin.mjs";

// Enlarge one authorized HTTP result locally. Navigation, sorting, pagination,
// record reopening, keyboard input and selected-row rendering use the normal UI.
export async function checkQueueDensity({page, web, fixture}) {
  await page.evaluateOnNewDocument(() => {
    const read = window.fetch.bind(window);
    window.fetch = async (...args) => {
      const response = await read(...args);
      if (!response.ok || !new URL(response.url, location.href).pathname.endsWith("/commercial/today")) return response;
      const body = await response.clone().json();
      const first = [...body.evidence_needed, ...body.actionable].find(row => row.followup_priority);
      if (!first) throw new Error("Missing authorized opportunity with follow-up priority");
      const items = Array.from({length:100}, (_, i) => ({
        ...first,
        // Keep one resolvable project on page two for the record/Back check.
        id: i === 30 ? first.id : "10000000-0000-4000-a000-" + String(i+1).padStart(12,"0"),
        title: i < 48 ? "区域公共信息系统数字化综合服务平台及配套系统升级项目第二批技术服务采购 " + (i < 24 ? "北区" : "南区") + " 第 " + (i%24+1) + " 包" : "设备服务采购 " + (i+1),
        deadline: i === 99 ? null : new Date(Date.UTC(2030, 0, 1+i, 1)).toISOString(),
        next_action: "核实第 " + (i+1) + " 项材料",
        queue_context:{...first.queue_context, package_number:String(i%24+1)},
      })).reverse();
      return new Response(JSON.stringify({...body, actionable:items, evidence_needed:[], closed:[], exploration:[], assignments:[]}), {headers:{"Content-Type":"application/json"}});
    };
  });
  const ledger = 'table[aria-label="商机工作队列"]';
  const toggle = 'button[aria-label^="跟进依据："]';
  const pagination = 'nav[aria-label="商机队列分页"]';
  const onPage = async number => {
    await page.waitForFunction((selector, expected) => document.querySelector(selector)?.textContent.includes(expected), {}, pagination, "第 " + number + "/4 页");
  };
  let pageNumber = 1;
  async function moveTo(target) {
    while (pageNumber !== target) {
      const next = pageNumber < target;
      const control = await page.$(pagination + (next ? " button:last-child" : " button:first-of-type"));
      assert.ok(control);
      await control.focus();
      await page.keyboard.press("Enter");
      await control.dispose();
      pageNumber += next ? 1 : -1;
      await onPage(pageNumber);
      await page.waitForFunction(table => document.activeElement === document.querySelector(table+" tbody tr th button"), {}, ledger);
    }
  }
  await page.setViewport({width:1440, height:900});
  await page.goto(web+"/commercial?tab=today&queue_view=actionable&queue_owner=all&queue_due=all&queue_sort=due",{waitUntil:"networkidle2"});
  await signInFromForm(page,"seller",fixture.password);
  await onPage(1);
  const visible = await page.$$eval(ledger+" tbody tr", all => all.filter(row => { const r=row.getBoundingClientRect(); return r.y >= 0 && r.bottom <= innerHeight; }).length);
  const seen = [];
  let reads = 0;
  const track = req => { if (new URL(req.url()).pathname.startsWith("/api/")) reads++; };
  page.on("request",track);
  try {
    for (let n=1; n<=4; n++) {
      await moveTo(n);
      const rows = await page.$$eval(ledger+" tbody th button", buttons => buttons.map(button => ({
        key:button.dataset.returnFocus, title:button.textContent, due:button.closest("tr").querySelector("time").getAttribute("datetime"),
      })));
      assert.equal(rows.length,25);
      seen.push(...rows);
    }
    assert.equal(new Set(seen.map(r=>r.key)).size,100);
    assert.equal(seen.filter(r=>r.title.includes("区域公共信息系统")).length,48);
    assert.equal(new Set(seen.slice(0,48).map(r=>r.title)).size,48);
    assert.equal(seen.at(-1).due,null);
    assert.deepEqual(seen.slice(0,-1).map(r=>r.due), [...seen.slice(0,-1).map(r=>r.due)].sort());
    // Preserve the comparable local row-selection clock. Page changes are real
    // keyboard operations and are checked separately, outside the two-frame clock.
    const times = [];
    let wrong = 0;
    for (let i=0;i<30;i++) {
      const index = i<20 ? i%2 : (i*7)%100;
      await moveTo(1+Math.floor(index/25));
      const sample = await page.evaluate(async ({ledger,toggle,key}) => {
        const row = [...document.querySelectorAll(ledger+" tbody th button")].find(b=>b.dataset.returnFocus===key)?.closest("tr");
        const button = row?.querySelector(toggle);
        if (!button) throw new Error("Expected synthetic record is missing on this page");
        const started = performance.now();
        button.click();
        await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
        const selected = document.querySelector(ledger+' tr[data-selected="true"]');
        return {time:performance.now()-started, ok:selected===row && button.getAttribute("aria-expanded")==="true" && selected.nextElementSibling?.classList.contains("cu-queue-basis")};
      }, {ledger,toggle,key:seen[index].key});
      times.push(sample.time);
      if (!sample.ok) wrong++;
    }
    times.sort((a,b)=>a-b);
    const result = {rows:seen.length,page_size:25,pages:4,similar_names:48,visible,wrong,median_ms:Math.round((times[14]+times[15])/2),p95_ms:Math.round(times[28]),n:times.length,alternating_ab:20};
    assert.equal(result.wrong,0);
    assert.ok(result.visible>=6 && result.p95_ms<=150,JSON.stringify(result));
    assert.equal(reads,0,"Local paging and row selection must not fetch each record");
    // A real detail read and the Back revalidation are expected beyond the clock.
    page.off("request",track);
    await moveTo(2);
    const target = seen[30].key;
    const record = '[data-return-focus="'+target+'"]';
    const reason = '[data-return-focus="reason-'+target.slice(5)+'"]';
    await page.$eval(reason, button => { if (button.getAttribute("aria-expanded")!=="true") button.click(); });
    await page.focus(record);
    await page.keyboard.press("Enter");
    await page.waitForFunction(id=>new URL(location.href).searchParams.get("opportunityId")===id,{},target.slice(5));
    await page.waitForSelector('table[aria-label="标包核查"], [aria-label="商机分区"]');
    await page.goBack();
    await onPage(2);
    await page.waitForFunction(({record,reason}) =>
      document.activeElement===document.querySelector(record) &&
      document.querySelector(reason)?.getAttribute("aria-expanded")==="true" &&
      [...document.querySelectorAll('nav[aria-label="选择工作队列"] button')].some(b=>b.getAttribute("aria-pressed")==="true" && b.textContent.includes("可行动")),
    {}, {record,reason});
    return {...result,additional_requests:reads,global_date_order:true,unknown_last:true,keyboard_paging:true,returned_to_same_page_filter_focus_and_selection:true};
  } finally { page.off("request",track); }
}
