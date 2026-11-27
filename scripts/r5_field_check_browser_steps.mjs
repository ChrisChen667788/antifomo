import assert from "node:assert/strict";
import { signInFromForm } from "./r5_browser_signin.mjs";

export async function runFieldCheckBrowser({ browser, fixture, web, api }) {
  assert(
    fixture.synthetic &&
      [api, web].every((s) => new URL(s).hostname === "127.0.0.1"),
  );
  const auth = await fetch(api + "/api/commercial/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: "seller", password: fixture.password }),
  });
  assert.equal(auth.status, 200);
  const token = (await auth.json()).access_token;
  async function post(url, body) {
    const res = await fetch(api + url, {
      method: "POST",
      headers: {
        Authorization: "Bearer " + token,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(body),
    });
    assert(res.ok, url + " " + res.status + " " + (await res.clone().text()));
    return res.json();
  }
  const sid = fixture.space_id,
    user = fixture.participants.sales,
    title = "逐字段核查浏览器演练",
    rowLabel = "控制金额核查";
  const base = "/api/intelligence/sources";
  const src = await post(base, {
    space_id: sid,
    name: "字段演练源",
    entry_url: "https://check.invalid/",
    approved_domains: ["check.invalid"],
    authorization_ref: "isolated",
    kind: "procurement",
    status: "active",
    idempotency_key: "field-src",
  });
  const body = "采购人：演练甲方\n项目编号：F-223\n包号：A\n";
  async function notice(path, change) {
    return (
      await post(base + "/" + src.id + "/imports", {
        title: change ? "更正公告" : "采购公告",
        url: "https://check.invalid/" + path,
        body: body + (change ? "更正后最高限价：150万元" : "最高限价：200万元"),
        authorization_ref: "isolated",
        idempotency_key: path,
      })
    ).signals[0];
  }
  const original = await notice("orig", false);
  const account = await post("/api/commercial/accounts", {
    space_id: sid,
    name: "核查演练客户",
    signal_ids: [original.id],
    idempotency_key: "field-account",
  });
  const opp = await post("/api/commercial/opportunities", {
    space_id: sid,
    account_id: account.id,
    signal_id: original.id,
    title,
    owner_id: user,
    next_action: "核对",
    reason: "演练",
    idempotency_key: "field-op",
  });
  const bids = "/api/commercial/opportunities/" + opp.id + "/bids";
  let bid = await post(bids, {
    package_key: "A",
    title: "字段演练甲包",
    idempotency_key: "field-bid",
  });
  const pin = (s) => {
    const seg = s.spans.find((x) => x.text.includes("最高限价"));
    return {
      signal_id: s.id,
      revision_id: s.revision_id,
      span_id: seg.id,
      quote: seg.text,
    };
  };
  const origPin = pin(original);
  bid = await post(bids + "/" + bid.id + "/requirements", {
    label: rowLabel,
    category: "document",
    quote: origPin.quote,
    evidence: origPin,
    owner_id: fixture.participants.sa,
    reviewer_id: user,
    expected_revision: bid.revision,
    idempotency_key: "field-row",
  });
  const context = await browser.createBrowserContext();
  const page = await context.newPage();
  page.setDefaultTimeout(30000);
  await page.setViewport({width:1440,height:960});
  await page.setRequestInterception(true);
  page.on("request", request => {
    const address = new URL(request.url());
    void ([web, api].includes(address.origin) || ["data:", "blob:", "about:"].includes(address.protocol) ? request.continue() : request.abort());
  });
  const waitText = (t) =>
    page.waitForFunction((x) => document.body.innerText.includes(x), {}, t);
  async function click(text, tag = "button", partial = false) {
    const handle = await page.waitForFunction(
      (t, k, p) =>
        [...document.querySelectorAll(k)].find(
          (e) =>
            !e.disabled &&
            e.offsetHeight &&
            (p ? e.innerText.includes(t) : e.innerText.trim() === t),
        ),
      {},
      text,
      tag,
      partial,
    ).catch(async e => {throw new Error("Missing "+tag+" "+text+" in "+(await page.evaluate(()=>document.body.innerText)).slice(-2400),{cause:e})});
    await handle.asElement().click();
    await handle.dispose();
  }
  async function field(label) {
    const el = await page.waitForFunction(
      (l) =>
        [...document.querySelectorAll("label")]
          .find((e) => e.offsetHeight && e.firstChild?.textContent.trim() === l)
          ?.querySelector("select,input,textarea"),
      {},
      label,
    );
    return el.asElement();
  }
  async function commit(text, which) {
    const saved = page.waitForResponse(
      (r) =>
        r.request().method() === "POST" &&
        new URL(r.url()).pathname.endsWith("/" + which),
    );
    await click(text);
    const result = await saved;
    assert.equal(result.status(), 200);
    return result.json();
  }
  try {
    await page.goto(web + "/commercial", { waitUntil: "networkidle2" });
    await signInFromForm(page, "seller", fixture.password);
    await click("客户与商机");
    await click(title, "button", true);
    await click("政策与投标响应");
    await click(rowLabel, "summary", true);
    await click("字段核查");
    await waitText("核对或补充字段");
    await (await field("字段")).select("amount");
    await click("核对原文候选", "button", true);
    await waitText("原文中的字段值");
    let board = await commit("确认此字段", "amount");
    assert.equal(board.fields.find((f) => f.key === "amount").value, "200万元");
    await click("查看原文与位置", "summary");
    await waitText("公告第 1 版");
    await waitText("第 4 段");
    await (await field("字段")).select("subject");
    await (await field("核查备注或待补资料")).type("签收身份待登记");
    board = await commit("登记待补证", "subject");
    assert.equal(
      board.fields.find((f) => f.key === "subject").status,
      "needs_evidence",
    );
    const news = await notice("change", true),
      ev = pin(news);
    await post(bids + "/" + bid.id + "/corrections", {
      kind: "requirements",
      evidence: ev,
      raw_text: ev.quote,
      affected_row_ids: [bid.data.rows[0].id],
      expected_revision: bid.revision,
      idempotency_key: "field-correction",
    });
    await click("字段核查");
    await click("字段核查");
    await waitText("依据已变，待复核");
    await waitText("更正公告");
    assert.equal(
      await page.$$eval(
        "dt",
        (els) =>
          els.filter((e) => e.innerText.includes("依据已变，待复核")).length,
      ),
      2,
    );
    return {
      scope:
        "Isolated signed-in Chromium, programmatic source publication, synthetic accounts and sources",
      signed_in_role: "assigned bid reviewer",
      quote_from_initial_source: "200万元",
      paragraph: 4,
      confirmed_fields: 1,
      requested_fields: 1,
      stale_after_external_correction: 2,
      production_identity: false,
      wechat_touched: false,
    };
  } finally {
    await context.close();
  }
}
