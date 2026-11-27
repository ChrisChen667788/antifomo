import assert from "node:assert/strict";
import { signInFromForm } from "./r5_browser_signin.mjs";

export async function verifyRevenue({ page, fixture, web, api, click, save }) {
  const oid = fixture.opportunity_id,
    users = fixture.participants;
  const base = "/api/commercial/opportunities/" + oid;
  const login = await fetch(api + "/api/commercial/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: "seller", password: fixture.password }),
  });
  assert.equal(login.status, 200);
  const headers = {
    Authorization: "Bearer " + (await login.json()).access_token,
    "Content-Type": "application/json",
  };
  async function request(endpoint, body) {
    const r = await fetch(api + base + endpoint, {
      method: body ? "POST" : "GET",
      headers,
      body: body ? JSON.stringify(body) : undefined,
    });
    assert.ok(r.ok, endpoint + " " + r.status);
    return r.json();
  }
  const result = {};
  async function open(user, tool, title) {
    const params = new URLSearchParams({
      space: fixture.space_id,
      tab: "business",
      opportunityId: oid,
      section: tool === "meetings" ? "presales" : "delivery",
      tool,
    });
    await page.goto(web + "/commercial?" + params, {
      waitUntil: "networkidle2",
    });
    await signInFromForm(page, user, fixture.password);
    const summary = await page.waitForFunction(
      (text) =>
        [...document.querySelectorAll("summary")].find(
          (s) => s.textContent === text,
        ),
      {},
      title,
    );
    await summary.asElement().click();
    return 'section[aria-label="' + title + '"]';
  }
  async function submit(root, name, fields, domain, recheck = false) {
    await page.waitForSelector(root, { visible: true });
    await page
      .waitForFunction(
        (r, n) =>
          [...document.querySelector(r).querySelectorAll("button")].some(
            (b) => b.innerText.trim() === n,
          ),
        { timeout: 15000 },
        root,
        name,
      )
      .catch(async (err) => {
        throw Error(
          name +
            " unavailable: " +
            (await page.$eval(root, (s) =>
              JSON.stringify(
                [...s.querySelectorAll("button")].map((b) => [
                  b.innerText,
                  b.textContent,
                ]),
              ),
            )),
          { cause: err },
        );
      });
    await page.evaluate(
      (r, n, values) => {
        const form = [
          ...document.querySelector(r).querySelectorAll("form"),
        ].find((f) =>
          [...f.querySelectorAll("button")].some(
            (b) => b.innerText.trim() === n,
          ),
        );
        if (!form && Object.keys(values).length) throw Error("Missing " + n);
        for (const [key, value] of Object.entries(values)) {
          const el = form.elements.namedItem(key);
          Object.getOwnPropertyDescriptor(
            Object.getPrototypeOf(el),
            "value",
          ).set.call(el, value);
          el.dispatchEvent(
            new Event(el.tagName === "SELECT" ? "change" : "input", {
              bubbles: true,
            }),
          );
        }
      },
      root,
      name,
      fields,
    );
    if (recheck) {
      const read = page.waitForResponse((r) =>
        r.request().method() === "GET" && new URL(r.url()).pathname.endsWith("/team-work/" + domain),
      );
      await page.evaluate(() => window.dispatchEvent(new Event("focus")));
      assert.equal((await read).status(), 200);
      await page.waitForFunction((r, n, values) => {
        const root = document.querySelector(r);
        if (n === "保存本岗拜访议程") return !!root?.querySelector('input[type="checkbox"]:checked');
        const form = [...(root?.querySelectorAll("form") ?? [])].find((f) =>
          [...f.querySelectorAll("button")].some(b => b.innerText.trim() === n),
        );
        return form && Object.entries(values).every(([key, value]) => form.elements.namedItem(key)?.value === value);
      }, {}, root, name, fields);
    }
    const [r] = await Promise.all([
      page.waitForResponse(
        (r) =>
          r.request().method() === "POST" &&
          new URL(r.url()).pathname.includes("/team-work/" + domain),
      ),
      click(name),
    ]);
    assert.equal(r.status(), 200, name + " " + (await r.text()));
    const row = await r.json();
    await page.waitForFunction(
      (r, v) =>
        [...(document.querySelector(r)?.querySelectorAll("article h4") || [])].some(h=>h.textContent.endsWith("第 "+v+" 版")) &&
        window.dispatchEvent(new Event("beforeunload",{cancelable:true})),
      {},
      root,
      row.revision,
    );
    return row;
  }
  let section = await open("seller", "meetings", "议程与会后落实");
  await page.waitForSelector(section + ' input[type="checkbox"]');
  await page.click(section + ' input[type="checkbox"]');
  const a = await submit(section, "保存本岗拜访议程", {}, "agenda", true);
  assert.equal(a.data.cards.length, 1);
  assert.ok(a.basis.source_id);
  const [origin] = await Promise.all([
    page.waitForResponse(response => new URL(response.url()).pathname.endsWith("/migrations/items/"+a.basis.source_id) && response.request().method()==="GET"),
    click("查阅议程来源报告"),
  ]);
  assert.equal(origin.status(),200);
  await page.waitForFunction(root => document.querySelector(root)?.innerText.includes("演练项目预算 125 万元"), {}, section);
  result["2.40.1"] = {
    topics: a.data.cards.length,
    chosen_topics_survived_recheck: true,
    report_revision: a.basis.revision,
    original_report_section_read: true,
  };
  const d = await submit(
    section,
    "登记本题结果",
    {
      disposition: "investigate",
      note: "确认客户预算归属",
      owner_id: users.sales,
      due_on: "2030-07-01",
    },
    "agenda",
  );
  const feedback = Object.values(d.data.results)[0];
  assert.ok(
    (await request("/assignments")).items.some(
      (x) => x.id === feedback.assignment_id && x.owner_id === users.sales,
    ),
  );
  result["2.40.2"] = {
    disposition: feedback.disposition,
    created_project_assignment: true,
  };
  await save("visit-agenda");
  section = await open("sa", "delivery", "交付材料签收");
  const h = await submit(
    section,
    "冻结交接材料清单",
    { materials: "验收环境参数表", conditions: "接口人尚待确认" },
    "handoff",
    true,
  );
  assert.ok(h.basis.digest);
  result["2.41.1"] = {
    pinned_revision: h.data.scope.revision,
    manifest_draft_survived_recheck: true,
    state: h.data.state,
  };
  section = await open("delivery", "delivery", "交付材料签收");
  const returned = await submit(
    section,
    "登记交付处置",
    { decision: "return", note: "请补联调联系人" },
    "handoff",
  );
  assert.equal(returned.data.state, "returned");
  section = await open("sa", "delivery", "交付材料签收");
  const revised = await submit(
    section,
    "补正并再次提交",
    {
      materials: "验收环境参数表\n联调联系人表",
      conditions: "",
      note: "已补联系人",
    },
    "handoff",
  );
  assert.equal(revised.data.materials.length, 2);
  section = await open("delivery", "delivery", "交付材料签收");
  const accepted = await submit(
    section,
    "登记交付处置",
    { decision: "accept", note: "两份材料已核对" },
    "handoff",
  );
  assert.equal(accepted.data.state, "accepted");
  result["2.41.2"] = {
    states: accepted.data.history.map((x) => x.action),
    revision: accepted.revision,
  };
  await save("delivery-manifest");
  const scope = (await request("/fulfillment")).scopes[0];
  const contract = await request("/service-contracts", {
    contract_ref: "年度支持服务协议",
    calendar: "24x7",
    sla_minutes: 120,
    expected_revision: 0,
    idempotency_key: "r8-c",
  });
  const ticket = await request("/service-cases", {
    title: "R8客户回访",
    impact: "核验合同续签范围",
    delivery_id: scope.delivery_id,
    delivery_revision: scope.revision,
    purpose: scope.purpose,
    item_id: scope.item_id,
    contract: { id: contract.id, revision: contract.revision },
    owner_id: users.service,
    idempotency_key: "r8-ticket",
  });
  section = await open("service", "service", "续约准备清单");
  const selector = section + " label > select";
  await page.waitForSelector(selector);
  const index = await page.$eval(
    selector,
    (s, title) =>
      [...s.options].find((o) => o.textContent.startsWith(title)).value,
    ticket.data.title,
  );
  await page.select(selector, index);
  const ready = await submit(
    section,
    "登记续约准备清单",
    {
      sales_owner_id: users.sales,
      service_owner_id: users.service,
      due_on: "2030-07-01",
    },
    "renewal",
  );
  assert.deepEqual(
    ready.basis.checks.map((c) => c.ready),
    [true, false, false],
  );
  result["2.42.1"] = {
    source_revision: ready.data.case_revision,
    readiness: ready.basis.checks,
  };
  await submit(
    section,
    "保存本岗回执",
    { state: "done", result: "支持范围已核对" },
    "renewal",
    true,
  );
  section = await open("seller", "service", "续约准备清单");
  const closed = await submit(
    section,
    "保存本岗回执",
    { state: "done", result: "已确认下次续约沟通" },
    "renewal",
  );
  assert.deepEqual(
    Object.values(closed.data.tasks).map((t) => t.state),
    ["done", "done"],
  );
  result["2.42.2"] = {
    service_receipt_draft_survived_recheck: true,
    source_case_preserved: closed.data.case_id === ticket.id,
    two_role_receipts: closed.data.history.map((h) => h.role),
  };
  await save("renewal-readiness");
  return result;
}
