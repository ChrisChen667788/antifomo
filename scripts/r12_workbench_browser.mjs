// Authenticated headless rehearsal on the disposable space provisioned by the R5 runner.
import assert from "node:assert/strict";
import path from "node:path";
import { button, fill, submit } from "./r11_workbench_browser.mjs";
import { exerciseBidRecovery } from "./r12_bid_recovery_browser.mjs";
import { seedRoleCase } from "./r7_roles_browser.mjs";
import { seedUxCase } from "./r7_ux_fixture.mjs";
import { signInFromForm } from "./r5_browser_signin.mjs";

export async function verifyR12({ page, web, api, fixture, receipt, stable }) {
  assert.ok(fixture.synthetic);
  const problems = [];
  const screens = [];
  const stages = [];
  const scheme = stable ? "light" : "dark";
  async function show(p, text, filename) {
    const anchor = await p.waitForFunction(
      (value) =>
        [
          ...document.querySelectorAll(
            "p,h3,h4,h5,li,summary,td,dt,strong,button",
          ),
        ].find((el) => el.checkVisibility() && el.textContent.includes(value)),
      {},
      text,
    );
    await p.evaluate(
      (el) => el.scrollIntoView({ block: "center", behavior: "instant" }),
      anchor,
    );
    await anchor.dispose();
    await p.screenshot({
      path: path.join(path.dirname(receipt), "screens", filename),
    });
    screens.push(filename);
  }
  async function signed(user, url, action) {
    const context = await page.browser().createBrowserContext();
    try {
      const p = await context.newPage();
      p.on("pageerror", (err) => problems.push(err.message));
      await p.setViewport({ width: 1440, height: 1000 });
      await p.emulateMediaFeatures([
        { name: "prefers-color-scheme", value: scheme },
      ]);
      await p.goto(url.href, { waitUntil: "domcontentloaded" });
      await signInFromForm(p, user, fixture.password);
      return await action(p);
    } finally {
      await context.close();
    }
  }
  function project(oid, section, tool) {
    const url = new URL("/commercial", web);
    url.search = new URLSearchParams({
      space: fixture.space_id,
      tab: "business",
      opportunityId: oid,
      section,
      tool,
    });
    return url;
  }
  await button(page, "连续采集");
  await radarJourney(page, show, stages);
  const deal = await seedUxCase(api, fixture);
  const book = project(deal.deal, "presales", "responseBook");
  const active = deal.lots.find((lot) => lot.key === "02");
  await signed("seller", book, (p) => splitClause(p, active));
  await signed("seller", book, (p) => reviewClause(p, active, show));
  stages.push("售前编写子要求，重新登录读回标包原文和验收要求");

  await exerciseBidRecovery({ api, fixture, deal, lot: active, signed, url: book, show });
  stages.push("证明撤回后封存旧稿并从仍有权限的标包重新建稿");

  await seedRoleCase(fixture, api);
  const projectUrl = project(fixture.opportunity_id, "delivery", "successPlan");
  const planTitle = "知识检索服务采用与续约";
  await signed("service", projectUrl, async (p) => {
    await fill(p, "来源服务工单", null);
    await fill(p, "计划名称", planTitle);
    await fill(p, "服务承诺（每行一项）", "每月复核知识检索的可用性和实际采用");
    const saved = await submit(p, "建立客户成功计划", "/success-plans");
    assert.equal(saved.data.title, planTitle);
  });
  await signed("service", projectUrl, (p) => show(p, planTitle, "success.png"));
  stages.push("服务从工单建立客户成功计划并在新会话读回");
  assert.deepEqual(problems, []);
  return {
    stages,
    screens,
    scheme,
    page_errors: problems.length,
    synthetic: true,
  };
}

const criterion = "核验供应商授权书的签发主体与有效期";
async function selectPackage(p, lot) {
  await fill(p, "响应标包", lot.bid);
  await fill(p, "标包条款", lot.row);
}
async function splitClause(p, lot) {
  await selectPackage(p, lot);
  await fill(p, "验收检查项", criterion);
  await submit(p, "登记验收子项", "/response-book/" + lot.bid);
}
async function reviewClause(p, lot, show) {
  await selectPackage(p, lot);
  await show(p, criterion, "response-book.png");
}

async function radarJourney(page, show, stages) {
  await fill(page, "赛道订阅", null);
  await fill(page, "最多轮数", "2");
  const created = await submit(page, "创建采集计划", "/radar-cycles");
  assert.equal(created.max_rounds, 2);
  assert.equal(
    (await submit(page, "暂停后续轮次", "/actions")).status,
    "paused",
  );
  assert.equal(
    (await submit(page, "恢复连续采集", "/actions")).status,
    "active",
  );
  await show(page, "已执行 0 / 2 轮", "cycle.png");
  stages.push("销售运营创建两轮采集计划，暂停后恢复并读回进度");
}
