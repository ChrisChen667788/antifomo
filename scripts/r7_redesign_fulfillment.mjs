// Real role logins and writes against the disposable R7 fixture.
import assert from "node:assert/strict";
import { signInFromForm } from "./r5_browser_signin.mjs";

export async function verifyFulfillment({
  page,
  fixture,
  web,
  api,
  click,
  service,
  save,
}) {
  assert.equal(fixture.synthetic, true);
  for (const url of [api, web])
    assert.equal(new URL(url).hostname, "127.0.0.1");
  const deal = "/api/commercial/opportunities/" + fixture.opportunity_id;
  const board = deal + "/fulfillment",
    cid = service.ticket.id;
  const path = board + "/cases/" + cid;
  const headers = new Map();
  async function request(actor, url, body) {
    if (!headers.has(actor)) {
      const login = await fetch(api + "/api/commercial/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: actor, password: fixture.password }),
      });
      assert.equal(login.status, 200);
      headers.set(actor, {
        "Content-Type": "application/json",
        Authorization: "Bearer " + (await login.json()).access_token,
      });
    }
    const res = await fetch(api + url, {
      headers: headers.get(actor),
      method: body ? "POST" : "GET",
      body: body
        ? JSON.stringify({ ...body, idempotency_key: crypto.randomUUID() })
        : undefined,
    });
    assert.equal(res.status, 200, url + " " + res.status);
    return res.json();
  }
  async function open(actor, ticket) {
    const url = new URL("/commercial", web);
    url.search = new URLSearchParams({
      space: fixture.space_id,
      tab: "business",
      opportunityId: fixture.opportunity_id,
      section: "delivery",
      tool: "fulfillment",
      ...(ticket ? { caseId: ticket } : {}),
    });
    await page.goto(url.href, { waitUntil: "networkidle2" });
    await signInFromForm(page, actor, fixture.password);
    await page.waitForSelector('[data-workbench="2.36.2"]');
  }
  async function disclosure(label) {
    const handle = await page.waitForFunction(
      (t) =>
        [...document.querySelectorAll("summary")].find(
          (el) => el.innerText.trim() === t && el.checkVisibility(),
        ),
      {},
      label,
    );
    if (!(await handle.evaluate((el) => el.parentElement.open)))
      await handle.asElement().click();
    await handle.dispose();
  }
  async function fill(label, value) {
    const field = await page.waitForFunction(
      (t) =>
        [...document.querySelectorAll("input,textarea,select")].find(
          (el) =>
            el.getAttribute("aria-label") === t &&
            el.checkVisibility() &&
            !el.disabled,
        ),
      {},
      label,
    );
    await field.evaluate((el, v) => {
      Object.getOwnPropertyDescriptor(
        Object.getPrototypeOf(el),
        "value",
      ).set.call(el, v);
      el.dispatchEvent(
        new Event(el.tagName === "SELECT" ? "change" : "input", {
          bubbles: true,
        }),
      );
    }, value);
    await field.dispose();
  }
  async function submit(endpoint, label) {
    const [res] = await Promise.all([
      page.waitForResponse(
        (r) =>
          r.request().method() === "POST" &&
          new URL(r.url()).pathname.endsWith(endpoint),
      ),
      click(label),
    ]);
    assert.equal(res.status(), 200, endpoint + " " + res.status());
    await page.waitForFunction(() =>
      document.querySelector("main")?.innerText.includes("办理记录已保存"),
    );
    return res.json();
  }
  const lookup = async () =>
    (await request("service", board)).cases.find((c) => c.id === cid);
  const initial = await lookup();
  assert.equal(initial.diagnosis.state, "paused");
  await open("service", cid);
  await disclosure("安排主动回访");
  await fill("回访原因", "联调窗口待确认");
  await fill("处理及回访动作", "请客户核对窗口");
  await fill("回访日期", "2030-12-02");
  await submit("/followups", "保存回访安排");
  await disclosure("调整回访安排");
  await fill("回访日期", "2030-12-04");
  await submit("/followups", "保存回访安排");
  const changed = await lookup();
  assert.equal(changed.data.r7_followup.due_on, "2030-12-04");
  assert.equal(
    changed.diagnosis.remaining_minutes,
    initial.diagnosis.remaining_minutes,
  );
  assert.equal(changed.data.r7_followup_history.at(-1).status, "rescheduled");
  await save("contract-followup");
  await click("外部数据接口时限待确认");
  await page.waitForFunction(() =>
    document
      .querySelector('[aria-label="当前工单详情"]')
      ?.innerText.includes("时限未知"),
  );
  await click("核对工单与合同规则");
  await page.waitForFunction(
    () => new URL(location.href).searchParams.get("tool") === "service",
  );
  await page.goBack();
  await page.waitForFunction(() =>
    document
      .querySelector('[aria-label="当前工单详情"]')
      ?.innerText.includes("时限未知"),
  );

  const scope = (await request("seller", board)).scopes.find(
    (s) => s.purpose === "internal",
  );
  const signal = (
    await request(
      "seller",
      "/api/intelligence/signals?space_id=" + fixture.space_id,
    )
  ).find((s) => s.title === "离线授权范围");
  assert.ok(signal?.spans?.length);
  const evidence = {
    signal_id: signal.id,
    revision_id: signal.revision_id,
    span_id: signal.spans[0].id,
    quote: signal.spans[0].text,
  };
  const { delivery_id, revision, item_id, purpose } = scope;
  const metric = await request("seller", board + "/metrics", {
    expected_revision: 0,
    scope: { delivery_id, revision, item_id, purpose },
    metric: "可检索样本数",
    comparison: "at_least",
    target: 20,
    unit: "条",
  });
  await request("seller", board + "/metrics/" + metric.id + "/measurements", {
    expected_revision: metric.revision,
    observed: 20,
    environment: "合成验收环境",
    measured_at: new Date().toISOString(),
    evidence,
  });
  await open("seller");
  await page.waitForFunction(() =>
    document.querySelector("main")?.innerText.includes("可检索样本数"),
  );
  assert.equal(
    await page.$$eval(
      "summary",
      (els) => els.filter((el) => el.textContent === "办理独立复核").length,
    ),
    0,
  );
  await open("delivery");
  await disclosure("办理独立复核");
  await fill("核实结果", "confirm");
  await fill("核实依据", "已独立核查原始材料和计量条件");
  await submit("/verification", "保存核实意见");
  const verified = (await request("delivery", board)).metrics.find(
    (m) => m.id === metric.id,
  );
  assert.equal(verified.data.review.actor, fixture.participants.delivery);
  assert.equal(verified.data.state, "confirmed");
  await save("delivery-verification");

  // Prepare a customer statement and a pending candidate on the original case.
  const reply = await request("service", path + "/replies", {
    expected_revision: changed.revision,
    conversation: "服务回访 2362",
    feedback: "拟扩大服务覆盖范围",
  });
  const suggestion = {
    reply_id: reply.data.r7_replies.at(-1).id,
    action: "suggest",
    kind: "renewal",
    department: "园区服务处",
    owner_id: fixture.participants.sales,
    value: "现场支持范围扩大",
    counterevidence: "采购预算待核",
    next_step: "核实覆盖园区与预算",
    evidence,
  };
  await request("service", path + "/expansions", {
    ...suggestion,
    expected_revision: reply.revision,
  });
  await open("seller", cid);
  await click("续约结果");
  await disclosure("续约与扩展线索");
  await fill("销售决定", "return");
  await fill("转商机或退回依据", "请补充预计范围");
  await submit("/expansions", "保存销售决定");
  const declined = await lookup();
  await request("service", path + "/expansions", {
    ...suggestion,
    next_step: "取回补充范围后确认预算",
    expected_revision: declined.revision,
  });
  await click("刷新履约记录");
  await disclosure("续约与扩展线索");
  await fill("销售决定", "accept");
  await fill("转商机或退回依据", "范围已补充，销售接手核实预算");
  await submit("/expansions", "保存销售决定");
  const final = await lookup();
  const decisions = final.data.expansions.filter(
    (c) => c.department === suggestion.department,
  );
  assert.deepEqual(
    decisions.map((c) => c.status),
    ["returned", "accepted"],
  );
  assert.equal(decisions[1].reply_id, reply.data.r7_replies.at(-1).id);
  assert.ok(decisions[1].opportunity_id);
  await page.waitForFunction(() =>
    document
      .querySelector('[aria-label="续约交接回执"]')
      ?.innerText.includes("销售已接手"),
  );
  await save("renewal-receipt");
  return {
    pause_minutes_before: initial.diagnosis.remaining_minutes,
    pause_minutes_after: changed.diagnosis.remaining_minutes,
    visit_before: "2030-12-02",
    visit_after: changed.data.r7_followup.due_on,
    missing_contract_view: true,
    independent_verification: verified.data.state,
    renewal_history: decisions.map((c) => c.status),
  };
}
