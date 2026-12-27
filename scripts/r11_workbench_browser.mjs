import assert from "node:assert/strict";
import path from "node:path";
import { signInFromForm } from "./r5_browser_signin.mjs";
import { seedUxCase } from "./r7_ux_fixture.mjs";

export async function button(page, name) {
  const node = await page.waitForFunction((label) => [...document.querySelectorAll("button")]
    .find(el => !el.disabled && el.checkVisibility() && el.textContent.trim() === label), {}, name);
  await node.asElement().click();
  await node.dispose();
}

export async function fill(page, name, value, root) {
  const field = await page.waitForFunction((label, region) => {
    const scope = region ? document.querySelector(region) : document;
    const named = [...(scope?.querySelectorAll("input,select,textarea") || [])]
      .find(e => e.getAttribute("aria-label") === label && e.matches(":enabled") && e.checkVisibility());
    if (named) return named;
    return [...(scope?.querySelectorAll("label") || [])]
      .find(el => el.checkVisibility() && el.querySelector("span")?.textContent.trim() === label)
      ?.querySelector("select:enabled,textarea:enabled,input:enabled");
  }, {}, name, root || "").catch(async e => {
    const visible = await page.evaluate(() => document.body.innerText.slice(-1600));
    throw new Error("Field " + name + ": " + visible, {cause:e});
  });
  await page.evaluate((el, val) => {
    const isSelect = el instanceof HTMLSelectElement;
    const next = val ?? [...el.options].find(o => o.value && !o.disabled)?.value;
    if (!next) throw Error("The requested form has no selectable evidence");
    const proto = isSelect ? HTMLSelectElement.prototype :
      el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, "value").set.call(el, next);
    el.dispatchEvent(new Event(isSelect ? "change" : "input", {bubbles: true}));
  }, field, value);
  await field.dispose();
}

export async function submit(page, name, suffix) {
  const [response] = await Promise.all([
    page.waitForResponse(r => r.request().method() === "POST" && new URL(r.url()).pathname.endsWith(suffix)),
    button(page, name),
  ]);
  assert.ok(response.ok(), name + ": " + response.status() + " " +
    (response.ok() ? "" : await response.text()));
  return response.json();
}

export async function verifyCommercialR11({page, web, api, fixture, receipt, stable}) {
  assert.equal(fixture.synthetic, true);
  const scheme = stable ? "light" : "dark";
  async function desktop(p) {
    await p.setViewport({width:1440, height:1000});
    await p.emulateMediaFeatures([{name:"prefers-color-scheme", value:scheme}, {name:"prefers-reduced-motion", value:"reduce"}]);
  }
  await desktop(page);
  const folder = path.join(path.dirname(receipt), "screens");
  const consoleIssues = [];
  const stages = [];
  await button(page, "覆盖运营");
  await fill(page, "行业别名", "知识检索");
  const trial = await submit(page, "试算命中变化", "/preview");
  assert.ok(trial.sample_size > 0);
  await page.waitForFunction(() => [...document.querySelectorAll("button")]
    .some(el => el.textContent.trim() === "发布试算词表" && !el.disabled));
  await page.evaluate(() => [...document.querySelectorAll("h3")].find(el => el.textContent === "词表试算")
    .scrollIntoView({block:"start", behavior:"instant"}));
  await page.screenshot({path: path.join(folder, "coverage.png")});
  const updated = await submit(page, "发布试算词表", "/adopt");
  assert.equal(updated.revision, trial.revision + 1);
  await page.waitForFunction((revision) =>
    document.body.innerText.includes("本版词表运行结果（修订 " + revision + "）")
    && [...document.querySelectorAll("input")].some(el => el.value === "知识检索"), {}, updated.revision);
  stages.push("从本空间原文试算并发布新订阅修订");

  const deal = await seedUxCase(api, fixture);
  async function projectPage(user, oid, group, tool, expected, act) {
    const ctx = await page.browser().createBrowserContext();
    try {
      const p = await ctx.newPage();
      p.on("pageerror", err => consoleIssues.push(err.message));
      await desktop(p);
      const url = new URL("/commercial", web);
      url.search = new URLSearchParams({space:fixture.space_id, tab:"business", opportunityId:oid, section:group, tool});
      await p.goto(url.href, {waitUntil:"domcontentloaded"});
      await signInFromForm(p, user, fixture.password);
      await act(p);
      // Read the saved result as a newly authenticated page; this exercises an independent GET.
      const check = await ctx.newPage();
      await desktop(check);
      check.on("pageerror", err => consoleIssues.push(err.message));
      await check.goto(url.href, {waitUntil:"domcontentloaded"});
      await signInFromForm(check, user, fixture.password);
      await check.waitForFunction(text => document.body.innerText.includes(text), {}, expected);
      const evidence = await check.waitForFunction((text, kind) => {
        const selector = kind === "pursuit" ? "details > summary" : "article > h4";
        return [...document.querySelectorAll(selector)].find(el => el.textContent.includes(text) && el.checkVisibility());
      }, {}, expected, tool);
      if (tool === "pursuit") await evidence.asElement().click();
      await check.evaluate(el => el.scrollIntoView({block:"center", behavior:"instant"}), evidence);
      await check.screenshot({path: path.join(folder, (tool === "pursuit" ? "pursuit" : "delivery") + ".png")});
      await evidence.dispose();
      return await check.evaluate(() => document.body.innerText);
    } finally {
      await ctx.close();
    }
  }
  const claim = "先核实第二标包接口与验收条件";
  const text = await projectPage("seller", deal.deal, "presales", "pursuit", claim, async p => {
    const scope = 'section[aria-label="追单推演"]';
    await fill(p, "采购假设", claim, scope);
    await fill(p, "什么事实会推翻假设", "采购方确认接口已经由现有平台承接", scope);
    await fill(p, "公告原文", null, scope);
    const view = await submit(p, "登记采购假设", "/pursuit");
    assert.ok(view.events.some(e => e.claim === claim));
  });
  assert.ok(text.includes(claim));
  stages.push("销售定位标包原文并登记可证伪假设，重新登录读回");

  const batch = "软件服务首批验收";
  const accepted = await projectPage("delivery", fixture.opportunity_id, "delivery", "acceptance", batch, async p => {
    await fill(p, "冻结范围条目", null);
    await fill(p, "验收批次", batch);
    await fill(p, "本批边界", "仅核对当前冻结范围中的交付条目");
    const lot = await submit(p, "建立验收批次", "/acceptance-ledger");
    assert.equal(lot.data.title, batch);
  });
  assert.ok(accepted.includes(batch));
  stages.push("交付按冻结范围建立独立批次，重新登录读回");
  assert.deepEqual(consoleIssues, []);
  return {verified_at:new Date().toISOString(), stages, preview_samples:trial.sample_size,
    published_revision:updated.revision, color_scheme:scheme, extra_page_errors:0,
    screenshots:["coverage.png","pursuit.png","delivery.png"]};
}
