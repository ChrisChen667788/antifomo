import assert from "node:assert/strict";
import { signInFromForm } from "./r5_browser_signin.mjs";

export async function verifyDeal({
  page,
  fixture,
  data,
  web,
  api,
  click,
  save,
}) {
  for (const origin of [web, api])
    assert.equal(new URL(origin).hostname, "127.0.0.1");
  assert.equal(fixture.synthetic, true);
  const checks = {};
  const base = "/api/commercial/opportunities/" + data.deal;
  async function session(user) {
    const login = await fetch(api + "/api/commercial/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: user, password: fixture.password }),
    });
    assert.ok(login.ok);
    const { access_token } = await login.json();
    return async (path, input) => {
      const response = await fetch(api + path, {
        method: input ? "POST" : "GET",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer " + access_token,
        },
        ...(input ? { body: JSON.stringify(input) } : {}),
      });
      assert.ok(
        response.ok,
        path +
          " " +
          response.status +
          " " +
          (!response.ok ? await response.text() : ""),
      );
      return response.json();
    };
  }
  const seller = await session("seller"),
    sa = await session("sa");
  // Seed only the pre-existing procurement notice, package link and independently reviewed measurement.
  const body =
    "采购人：华东公共服务中心\n统一社会信用代码：91310000000000020X\n项目编号：YJ-630\n包号：02\n响应时延最高 40 分；响应时延现场实测 85 ms";
  const doc = (
    await seller("/api/intelligence/sources/" + data.sourceId + "/imports", {
      title: "第 02 包测试与评分细则",
      url: "https://tender.example/r9-scoring",
      body,
      authorization_ref: "合成采购档案",
      idempotency_key: "r9-clauses",
    })
  ).signals[0];
  const span = doc.spans.find((s) => s.text.includes("40 分"));
  assert.ok(span);
  const ref = {
    signal_id: doc.id,
    revision_id: doc.revision_id,
    span_id: span.id,
    quote: span.text,
  };
  const lot = data.lots.find((b) => b.key === "02");
  const currentBid = (await seller(base + "/bids")).items.find(
    (b) => b.id === lot.bid,
  );
  await seller(base + "/bids/" + lot.bid + "/requirements", {
    label: "响应时延",
    category: "scoring",
    quote: "响应时延最高 40 分",
    evidence: ref,
    expected_revision: currentBid.revision,
    idempotency_key: "r9-score-source",
  });
  const plan = await sa(base + "/pocs", {
    title: "02 包时延验证",
    sample: "合成检索样本",
    environment: "隔离环境",
    data_scale: "十条",
    interfaces: "检索",
    compute: "CPU",
    network: "内网",
    acceptance: "响应时延",
    rollback: "回到基线版本",
    owner_id: fixture.participants.sa,
    scope: "internal",
    routes: ["ai", "data", "process"].map((route) => ({
      route,
      decision: "deferred",
      reason: "同样本对照",
    })),
    measurements: [
      {
        metric: "响应时延",
        threshold: 100,
        comparison: "at_most",
        unit: "ms",
        observed: 85,
        evidence: ref,
      },
    ],
    idempotency_key: "r9-poc",
  });
  await seller(base + "/pocs/" + plan.id + "/review", {
    expected_revision: 1,
    idempotency_key: "r9-plan-review",
    reason: "复核合成测试结果",
  });
  async function open(user, tool, label) {
    const url = new URL("/commercial", web);
    url.search = new URLSearchParams({
      space: fixture.space_id,
      tab: "business",
      opportunityId: data.deal,
      section: tool === "delivery" ? "delivery" : "presales",
      tool,
    }).toString();
    const navigationDialog = async (dialog) => {
      // Every prior test form has been saved and independently read back.
      if (dialog.type() === "beforeunload") await dialog.accept();
      else await dialog.dismiss();
    };
    page.on("dialog", navigationDialog);
    try {
      await page.goto(url.href, { waitUntil: "domcontentloaded" });
    } finally {
      page.off("dialog", navigationDialog);
    }
    await signInFromForm(page, user, fixture.password);
    if (tool === "delivery") await click("架构与 POC");
    const summary = await page.waitForFunction(
      (t) =>
        [...document.querySelectorAll("summary")].find(
          (x) => x.textContent === t && x.checkVisibility(),
        ),
      {},
      label,
    );
    await summary.asElement().click();
    await summary.dispose();
    return 'section[aria-label="' + label + '"]';
  }
  async function rendered(section, text) {
    await page.waitForFunction(
      (s, t) =>
        document
          .querySelector(s)
          ?.innerText.replace(/\s+/g, "")
          .includes(t.replace(/\s+/g, "")) &&
        !document.querySelector(s + ' form[aria-busy="true"]'),
      {},
      section,
      text,
    );
  }
  async function fill(section, fields) {
    // Each controlled change renders before setting the next field.
    for (const [name, value] of Object.entries(fields)) {
      const selector = section + " [name=" + JSON.stringify(name) + "]";
      await page.waitForSelector(selector, { visible: true });
      await page.$eval(
        selector,
        (el, v) => {
          const setter = Object.getOwnPropertyDescriptor(
            Object.getPrototypeOf(el),
            "value",
          ).set;
          setter.call(el, v);
          el.dispatchEvent(
            new Event(el.tagName === "SELECT" ? "change" : "input", {
              bubbles: true,
            }),
          );
        },
        value,
      );
    }
  }
  async function selectByLabel(section, label, value) {
    const found = await page.waitForFunction(
      (s, l, v) =>
        [...(document.querySelector(s)?.querySelectorAll("label") ?? [])]
          .find((e) => e.firstElementChild?.textContent === l)
          ?.querySelector("select")
          ?.querySelector('option[value="' + v + '"]')?.parentElement,
      {},
      section,
      label,
      value,
    );
    await found.asElement().select(value);
    await found.dispose();
  }
  async function submit(button, path) {
    const watch = page.waitForResponse(
      (r) =>
        r.request().method() === "POST" && new URL(r.url()).pathname === path,
    );
    await click(button);
    const response = await watch;
    assert.ok(
      response.ok(),
      path +
        " " +
        response.status() +
        " " +
        (!response.ok() ? await response.text() : ""),
    );
    return response.json();
  }
  const stake = await open("sa", "meetings", "客户角色与核实分工"),
    st = base + "/deal-review/stakeholders";
  await fill(stake, {
    name: "采购办公室",
    role: "procurement",
    certainty: "confirmed",
    basis: "公告已披露采购经办部门",
  });
  const option = await page.$eval(
    stake + ' [name="evidence"]',
    (s) => [...s.options].find((o) => o.text.includes("采购人"))?.value,
  );
  assert.ok(option);
  await fill(stake, { evidence: option });
  const person = await submit("登记客户角色", st);
  assert.equal(person.data.certainty, "confirmed");
  const map = await seller(st);
  assert.equal(map.coverage.procurement, "confirmed");
  assert.equal(map.coverage.decision, "missing");
  checks["2.50.1"] = {
    role: "procurement",
    certainty: person.data.certainty,
    visible_to_sales: true,
  };
  await fill(stake, {
    owner_id: fixture.participants.sales,
    next_step: "访谈预算决策人",
    due: "2032-04-15T10:30",
  });
  // The role registration and follow-up forms both have a role selector.
  const follow = await page.$(
    stake + ' form:has([name="next_step"]) [name="role"]',
  );
  await follow.select("decision");
  const task = await submit("分派核实任务", st);
  assert.ok(
    (await seller(base + "/assignments")).items.some(
      (x) => x.id === task.data.assignment_id,
    ),
  );
  checks["2.50.2"] = { coverage: map.coverage, assigned_to_sales: true };
  await rendered(stake, "访谈预算决策人");
  await save("deal-role-coverage");
  const matrix = await open("sa", "bid", "标包评分测算"),
    sc = base + "/deal-review/scoring";
  await selectByLabel(matrix, "测算标包", lot.bid);
  const clause = await page.waitForFunction(
    (s) =>
      [...document.querySelectorAll(s + ' [name="evidence"] option')].find(
        (o) => o.textContent.trim() === "响应时延最高 40 分",
      )?.value,
    {},
    matrix,
  );
  const clauseOption = await clause.jsonValue();
  await clause.dispose();
  await fill(matrix, {
    label: "响应时延",
    points: "40",
    evidence: clauseOption,
  });
  const rule = await submit("保存评分条款", sc);
  assert.deepEqual(rule.data.missing, ["响应时延"]);
  assert.equal(rule.data.rows[0].evidence.quote, "响应时延最高 40 分");
  checks["2.51.1"] = {
    lot: rule.data.package_key,
    points: rule.data.maximum,
    cited_original: true,
  };
  await rendered(matrix, "待响应 1 项");
  const estimateForm = matrix + ' form:has([name="estimate"])';
  await fill(estimateForm, {
    row_id: rule.data.rows[0].id,
    response: "附实测报告与联调计划",
    estimate: "32.5",
  });
  const scoredResponse = await submit("保存拟响应与估分", sc + "/" + rule.id);
  assert.equal(scoredResponse.data.gap, 7.5);
  assert.deepEqual(scoredResponse.data.missing, []);
  checks["2.51.2"] = {
    forecast: scoredResponse.data.forecast,
    gap: scoredResponse.data.gap,
    missing: 0,
  };
  await rendered(matrix, "差额 7.5 分");
  await save("deal-scoring");
  const gate = await open("sa", "delivery", "验证准入评审"),
    ga = base + "/deal-review/readiness";
  await selectByLabel(gate, "已复核验证计划", plan.id);
  await fill(gate, { threshold: "90", w0: "100", r0: "yes" });
  const assessment = await submit("计算准入结论", ga);
  assert.equal(assessment.data.score, 100);
  assert.equal(assessment.data.metrics[0].observed, 85);
  assert.equal(assessment.data.metrics[0].basis_status, "verified");
  assert.equal(assessment.data.recommendation, "go");
  checks["2.52.1"] = {
    approved_revision: assessment.data.poc_revision,
    evidence_pinned: true,
    required_metric_score: assessment.data.score,
    measurement_evidence: assessment.data.metrics[0].basis_status,
    observed_field_verified: true,
  };
  await rendered(gate, "建议继续");
  const signature = await open("seller", "delivery", "验证准入评审");
  await fill(signature, {
    decision: "go",
    reason: "已核实证据与必过时延，批准进入下一阶段",
  });
  const signed = await submit("签署验证评审", ga + "/" + assessment.id);
  assert.notEqual(signed.data.author_id, signed.data.signer_id);
  assert.equal(
    (await sa(ga)).items.find((r) => r.id === signed.id).data.status,
    "go",
  );
  checks["2.52.2"] = {
    independent_signer: true,
    decision: signed.data.status,
    readback: true,
  };
  await rendered(signature, "已核实证据与必过时延");
  await save("deal-gate-signature");
  return checks;
}
