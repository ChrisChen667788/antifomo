import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";
import { signInFromForm } from "./r5_browser_signin.mjs";

export async function verifyR7Workspace({
  page,
  fixture,
  api,
  click,
  downloads,
  downloaded,
  candidate = false,
}) {
  assert.equal(fixture.synthetic, true);
  const login = await fetch(api + "/api/commercial/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: "seller", password: fixture.password }),
  });
  assert.equal(login.status, 200);
  const token = (await login.json()).access_token;
  async function seed(url, data) {
    const response = await fetch(api + url, {
      method: "POST",
      headers: {
        Authorization: "Bearer " + token,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(data),
    });
    assert.ok(
      response.ok,
      "Could not prepare synthetic pilot: " + response.status + " " + url,
    );
    return response.json();
  }
  const cases = fixture.case_opportunities.slice(0, 3).map((opp, index) => ({
    opportunity_id: opp.id,
    kind: ["ai", "digital", "insufficient"][index],
    difficulty: index === 2 ? "uncertain" : "routine",
  }));
  const pilotPath = "/api/commercial/spaces/" + fixture.space_id + "/pilot";
  const trial = await seed(pilotPath, {
    title: "企业数字化商机隔离演练",
    environment: "rehearsal",
    start_date: "2026-11-19",
    end_date: "2026-12-02",
    participants: fixture.participants,
    cases,
    data_permission: "只使用合成资料",
    baseline_tool: "原工作方式",
    success_criteria: "按同一任务核对耗时",
    exit_procedure: "由演练负责人退出",
    idempotency_key: "r7-browser-start",
  });
  const pilot = pilotPath + "/" + trial.id;
  const signed = await seed(pilot + "/confirm", {
    expected_revision: trial.revision,
    idempotency_key: "sign",
    attestation: "rehearsal",
    note: "认领隔离数据",
  });
  await seed(pilot + "/observation", {
    expected_revision: signed.revision,
    idempotency_key: "observe",
    opportunity_id: cases[0].opportunity_id,
    outcome: "completed",
    result: 1,
    baseline_minutes: 12,
    assisted_minutes: 16,
    maintenance_minutes: 1,
    actual_cost_fen: 0,
    note: "本次核查多花四分钟",
  });

  const checks = {};
  async function contains(text) {
    await page.waitForFunction(
      (t) => document.body.innerText.includes(t),
      {},
      text,
    );
  }
  const screenshots = process.env.R7_BROWSER_SCREENSHOTS;
  async function capture(name) {
    if (!screenshots) return;
    await fs.mkdir(screenshots, { recursive: true });
    await page.screenshot({ path: path.join(screenshots, name + ".png") });
  }
  async function formField(label) {
    const handle = await page.waitForFunction(
      (wanted) => {
        const field = [...document.querySelectorAll("label")].find(
          (l) =>
            l.getClientRects().length &&
            l.textContent.trim().startsWith(wanted),
        );
        return field?.querySelector(
          "select:enabled,textarea:enabled,input:enabled",
        );
      },
      {},
      label,
    );
    return handle.asElement();
  }
  async function fillText(label, value) {
    const input = await formField(label);
    await input.evaluate((element, text) => {
      const prototype =
        element instanceof HTMLTextAreaElement
          ? HTMLTextAreaElement.prototype
          : HTMLInputElement.prototype;
      Object.getOwnPropertyDescriptor(prototype, "value").set.call(
        element,
        text,
      );
      element.dispatchEvent(new Event("input", { bubbles: true }));
    }, value);
  }
  async function afterRequest(act, suffix, method = "GET") {
    if (process.env.R5_BROWSER_TRACE === "1")
      console.log("Checking", method, suffix);
    const [response] = await Promise.all([
      page.waitForResponse(
        (res) =>
          res.url().startsWith(api + "/") &&
          new URL(res.url()).pathname.endsWith(suffix) &&
          res.request().method() === method,
      ),
      act(),
    ]);
    assert.equal(response.status(), 200, method + " " + suffix);
    return response;
  }
  async function projectTool(label) {
    if (candidate) {
      const tools = await page.waitForSelector(".cu-section-tools", {visible: true});
      if (!await tools.evaluate(el => el.open)) await (await tools.$("summary")).click();
    }
    await click(label);
  }
  await signInFromForm(page, "seller", fixture.password);
  await page.waitForSelector('[data-workbench="' + (candidate ? "2.36.2" : "2.36.1") + '"]');
  await click("情报雷达");
  await afterRequest(() => click("来源运营"), "/coverage-periods");
  await click("登记新周期");
  const source = await page.waitForFunction(() => {
    const select = document.querySelector('select[name="source"]');
    return [...(select?.options || [])].find(
      (o) => o.textContent === "隔离验收资料",
    )?.value;
  });
  await (await formField("来源栏目")).select(await source.jsonValue());
  for (const label of ["开始日期", "结束日期"]) {
    await (
      await formField(label)
    ).evaluate((input) => {
      input.value = "2026-11-20";
      input.dispatchEvent(new Event("input", { bubbles: true }));
      input.dispatchEvent(new Event("change", { bubbles: true }));
    });
  }
  await (await formField("清单依据")).type("隔离公告目录");
  await (
    await formField("应收录公告网址")
  ).type("https://fixture.example/missing-notice");
  await afterRequest(() => click("保存核查周期"), "/coverage-periods", "POST");
  await contains("待补 1");
  await capture("coverage-period");
  checks["2.27"] = "从页面登记一个应收录网址，列表读回一条待补";
  await click(candidate ? "商机档案" : "客户与商机");
  await click(fixture.opportunity_title, true);
  await Promise.all([
    afterRequest(() => click("售前与投标"), "/policy-opportunity-actions"),
    page.waitForResponse(
      (res) =>
        res.url().startsWith(api + "/") &&
        res.url().endsWith("/bid-qualification-decisions") &&
        res.status() === 200,
    ),
  ]);
  checks["2.28"] = "商机加载政策适用性";
  checks["2.29"] = "同一商机加载标包资格决策";
  await projectTool("项目会审");
  await page.waitForSelector(
    'nav[aria-label="当前分区工具"] [data-return-focus="tool-review"][aria-current="page"]',
  );
  await projectTool("新人首访准备");
  await contains("新人演练");
  checks["2.30"] = "从同一商机打开新人演练";
  checks["2.32"] = "从同一商机打开项目会审";
  await afterRequest(() => projectTool("竞品异议"), "/objections");
  await click("登记新问题");
  const question = "现有平台能否沿用部署方案？";
  await fillText("客户问了什么", question);
  await fillText("尚不能承诺什么", "等待售前核实适用版本");
  await afterRequest(() => click("登记客户异议"), "/objections", "POST");
  await contains(question);
  await projectTool("新人首访准备");
  await afterRequest(() => projectTool("竞品异议"), "/objections");
  await contains(question);
  await page.evaluate(
    (title) =>
      [...document.querySelectorAll("h3")]
        .find((h) => h.textContent === title)
        ?.scrollIntoView({ block: "center" }),
    question,
  );
  await capture("competitor-objection");
  checks["2.31"] = "在页面登记待核异议，重新打开后读回";
  const delivery = await page.waitForSelector('nav[aria-label="商机分区"] [data-return-focus="group-delivery"]', {visible:true});
  await delivery.click();
  const board = await (await afterRequest(() => projectTool("履约与续约"), "/fulfillment")).json();
  await contains("交付承诺");
  await click("合同履约");
  if (candidate) {
    if (board.cases.length) {
      const cases = await page.waitForSelector('table[aria-label="本项目服务工单"]', {visible:true});
      assert.equal(await cases.$$eval("tbody tr", rows => rows.length), board.cases.length);
      await contains(board.cases[0].data.title);
    } else {
      await contains("当前项目没有获准查看的服务工单。");
    }
  } else {
    await formField("服务工单");
  }
  await click("续约结果");
  await contains("接手后成交率");
  checks["2.33"] = "从商机加载交付承诺";
  checks["2.34"] = "在服务工单入口查看合同履约";
  checks["2.35"] = "查看续约候选及接手后成交率";
  await click("空间管理");
  await afterRequest(() => click("岗位成效"), "/outcomes");
  if (candidate) await (await page.waitForSelector(".cu-outcome-filter summary", {visible:true})).click();
  const env = await formField("试点环境");
  await afterRequest(() => env.select("rehearsal"), "/outcomes");
  await contains(candidate ? "多用 4 分钟" : "节时 -4 分钟");
  await capture("role-outcomes");
  await afterRequest(() => click("导出筛选明细"), "/outcomes/export");
  const csv = await downloaded(path.join(downloads, "岗位成效-rehearsal.csv"));
  assert.ok(csv.toString("utf8").includes("rehearsal,"));
  assert.ok(csv.toString("utf8").includes(cases[0].opportunity_id));
  await click("打开商机");
  await contains(fixture.case_opportunities[0].title);
  await page.waitForSelector('nav[aria-label="商机分区"]');
  checks["2.36"] = "切换试点环境，读到负节时，从浏览器下载 CSV 并回到原商机";
  return Object.fromEntries(Object.entries(checks).sort());
}
