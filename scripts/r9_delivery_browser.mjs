import assert from "node:assert/strict";
import { signInFromForm } from "./r5_browser_signin.mjs";

export async function verifyDelivery({ page, fixture, web, api, click, save }) {
  const oid = fixture.opportunity_id,
    users = fixture.participants;
  const base = "/api/commercial/opportunities/" + oid;
  const labels = {
    "scope-change": "冻结范围变更单",
    risk: "交付风险登记与销项",
    recurrence: "服务复发问题复盘",
  };
  let domain, root;
  const result = {};
  async function open(who, kind) {
    domain = kind;
    const params = new URLSearchParams({
      space: fixture.space_id,
      tab: "business",
      opportunityId: oid,
      section: "delivery",
      tool: kind === "recurrence" ? "service" : "delivery",
    });
    await page.goto(web + "/commercial?" + params, {
      waitUntil: "networkidle2",
    });
    await signInFromForm(page, who, fixture.password);
    const summary = await page.waitForFunction(
      (name) =>
        [...document.querySelectorAll("summary")].find(
          (s) => s.textContent.trim() === name,
        ),
      {},
      labels[kind],
    );
    await summary.asElement().click();
    await summary.dispose();
    root = 'section[aria-label="' + labels[kind] + '"]';
    await page.waitForSelector(root, { visible: true });
  }
  async function submit(name, values) {
    await page.waitForFunction(
      (selector, name) =>
        [
          ...(document
            .querySelector(selector)
            ?.querySelectorAll("form button") ?? []),
        ].some((b) => b.textContent.trim() === name),
      {},
      root,
      name,
    );
    for (const [key, input] of Object.entries(values)) {
      await page.evaluate(
        (selector, name, key, input) => {
          const form = [
            ...document.querySelector(selector).querySelectorAll("form"),
          ].find((f) => f.querySelector("button")?.textContent.trim() === name);
          const el = form.elements.namedItem(key);
          const value =
            input === "@first"
              ? [...el.options].find((o) => o.value)?.value
              : input;
          if (!value) throw Error("Missing option for " + key);
          Object.getOwnPropertyDescriptor(
            Object.getPrototypeOf(el),
            "value",
          ).set.call(el, value);
          el.dispatchEvent(
            new Event(el.tagName === "SELECT" ? "change" : "input", {
              bubbles: true,
            }),
          );
        },
        root,
        name,
        key,
        input,
      );
    }
    const [resp] = await Promise.all([
      page.waitForResponse(
        (r) =>
          r.request().method() === "POST" &&
          new URL(r.url()).pathname.includes("/delivery-control/" + domain),
      ),
      click(name),
    ]);
    assert.equal(resp.status(), 200, name + " " + (await resp.text()));
    const row = await resp.json();
    await page.waitForFunction(
      (selector, v) =>
        [...document.querySelector(selector).querySelectorAll("h4")].some(
          (el) => el.textContent.endsWith("第 " + v + " 版"),
        ),
      {},
      root,
      row.revision,
    );
    return row;
  }
  await open("sa", "scope-change");
  const select = root + ' select[aria-label="冻结范围条目"]';
  await page.waitForFunction(
    (s) => document.querySelector(s)?.options.length > 1,
    {},
    select,
  );
  await page.select(
    select,
    await page.$eval(select, (el) => el.options[1].value),
  );
  const requested = await submit("提交冻结范围变更单", {
    field: "acceptance_criteria",
    proposed: "新增高峰联调样例",
    impact: "联调延长一日",
  });
  assert.ok(requested.data.before && requested.basis.digest);
  result["2.53.1"] = {
    frozen_revision: requested.data.scope.revision,
    frozen_field: requested.data.field,
    original_read_from_baseline: true,
  };
  await open("delivery", "scope-change");
  await submit("记录范围审议", {
    action: "return",
    boundary: "请明确仅限演练环境",
  });
  await open("sa", "scope-change");
  await submit("补正范围变更单", {
    proposed: "演练环境新增高峰联调样例",
    impact: "仅演练环境延长一日",
  });
  await open("delivery", "scope-change");
  const accepted = await submit("记录范围审议", {
    action: "approve",
    boundary: "仅用于演练环境验收",
  });
  assert.equal(accepted.data.history.at(-1).actor_id, users.delivery);
  assert.equal(accepted.data.state, "approved");
  result["2.53.2"] = {
    actions: accepted.data.history.map((h) => h.action),
    boundary: accepted.data.boundary,
    independent_review:
      accepted.data.author !== accepted.data.history.at(-1).actor_id,
  };
  await save("scope-amendment");
  await open("delivery", "risk");
  const risk = await submit("登记交付风险", {
    title: "验收前网络连通风险",
    owner_id: users.delivery,
    probability: "4",
    impact: "5",
    mitigation: "现场复测两轮并留存日志",
    due_on: "2030-05-06",
  });
  assert.equal(risk.data.priority, "high");
  result["2.54.1"] = {
    score: risk.data.score,
    priority: risk.data.priority,
    owner_role: risk.data.owner_role,
  };
  await submit("提交风险处置证据", {
    scope: "@first",
    result: "验收记录第 2 页，有首轮连通结果",
  });
  await open("sa", "risk");
  await submit("记录风险复验", {
    action: "return",
    finding: "补充第二轮测试时间",
  });
  await open("delivery", "risk");
  await submit("提交风险处置证据", {
    scope: "@first",
    result: "两次网络流量复测通过，附件索引 R2",
  });
  await open("sa", "risk");
  const closed = await submit("记录风险复验", {
    action: "close",
    finding: "对照冻结范围核实两轮试连记录",
  });
  assert.equal(closed.data.state, "closed");
  assert.equal(closed.data.history.at(-1).actor_id, users.sa);
  result["2.54.2"] = {
    actions: closed.data.history.map((h) => h.action),
    frozen_evidence_submissions: closed.basis.evidence.length,
    independent_verifier: true,
  };
  await save("risk-closure");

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
  async function req(path, body) {
    const resp = await fetch(api + base + path, {
      method: body ? "POST" : "GET",
      headers,
      body: body ? JSON.stringify(body) : undefined,
    });
    assert.equal(
      resp.status,
      200,
      path + " " + (resp.ok ? "" : await resp.text()),
    );
    return resp.json();
  }
  const scope = (await req("/fulfillment")).scopes[0];
  const cases = [];
  for (let i = 1; i <= 3; i++) {
    const ticket = await req("/service-cases", {
      title: "演练接口断流 " + i,
      impact: "分批推送延迟",
      delivery_id: scope.delivery_id,
      delivery_revision: scope.revision,
      purpose: scope.purpose,
      item_id: scope.item_id,
      owner_id: users.service,
      idempotency_key: "r9-problem-ticket-" + i,
    });
    cases.push(ticket);
  }
  await open("service", "recurrence");
  for (const t of cases.slice(0, 2)) {
    const label = await page.waitForFunction(
      (selector, title) =>
        [...document.querySelector(selector).querySelectorAll("label")].find(
          (l) =>
            l.querySelector("input[type=checkbox]") &&
            l.textContent.includes(title),
        ),
      {},
      root,
      t.data.title,
    );
    await label.asElement().click();
    await label.dispose();
  }
  const problem = await submit("建立复发问题复盘", {
    title: "接口间歇断流",
    cause: "峰值重试放大",
    corrective_action: "增加退避并监测",
    unknowns: "高负荷待验证",
  });
  assert.deepEqual(
    problem.basis.cases.map((c) => c.id).sort(),
    cases
      .slice(0, 2)
      .map((c) => c.id)
      .sort(),
  );
  result["2.55.1"] = {
    pinned_service_cases: problem.basis.cases.length,
    unknowns: problem.data.unknowns,
  };
  await submit("安排复发观察期", {
    start_on: "2025-01-01",
    end_on: "2025-01-04",
    criterion: "连续 72 小时无新中断",
  });
  const caseOption = await page.$eval(
    root + ' select[name="case"]',
    (s, title) =>
      [...s.options].find((o) => o.textContent.includes(title)).value,
    cases[2].data.title,
  );
  await submit("记录再次复发", {
    observed_on: "2025-01-02",
    case: caseOption,
    finding: "新工单记录再次中断",
  });
  await submit("安排复发观察期", {
    start_on: "2025-01-03",
    end_on: "2025-01-06",
    criterion: "增加退避后无中断",
  });
  const verified = await submit("记录验证通过", {
    observed_on: "2025-01-06",
    finding: "整段日志无新中断",
  });
  assert.equal(verified.data.state, "verified");
  assert.equal(verified.basis.cases.length, 3);
  await save("service-recurrence");
  await click("查看工单 · " + cases[2].data.title, true);
  await page.waitForFunction(
    (id, title) =>
      new URL(location.href).searchParams.get("caseId") === id &&
      [...document.querySelectorAll("h3,h4,strong")].some((el) =>
        el.textContent.includes(title),
      ),
    {},
    cases[2].id,
    cases[2].data.title,
  );
  result["2.55.2"] = {
    actions: verified.data.history.map((h) => h.action),
    opened_recurrence_case: true,
  };
  return result;
}
