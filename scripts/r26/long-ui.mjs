import { launch, open, api } from "./session.mjs";
import fs from "node:fs";
import assert from "node:assert/strict";
const report = {
  source:
    "R26 local signed-in fixture. GET-only after login. All extra actions and mixed or long reviews are browser-side synthetic responses, not server records.",
  runs: [],
};
const save = () =>
  fs.writeFileSync("long-ui.json", JSON.stringify(report, null, 2));
const deal = (d) => {
  const sample = d.ledger.steps.find((s) => s.can_move && s.state === "open"),
    closed = d.ledger.steps.find((s) => s.state === "done" && s.receipt?.valid);
  const actions = [
    "提交夜班数据脱敏样例",
    "复核试点验收记录",
    "确认业务负责人签收",
    "核对工单分类及抽样规则",
    "核对试点范围与验收材料",
  ];
  d.ledger.steps = Array.from({ length: 60 }, (_, i) => {
    const n = i + 1,
      done = n % 3 === 0;
    const s = structuredClone(done ? closed : sample);
    if (done) s.receipt.note = "联测回执 QR-" + n;
    return {
      ...s,
      id: "trial-" + n,
      state: done ? "done" : n % 3 === 1 ? "open" : "late",
      note:
        (n === 58 ? actions[4] : actions[i % actions.length]) +
        " · 第" +
        n +
        "批",
      depends: null,
      moves: [],
      customer_task: "确认夜班样本覆盖范围，安排门店负责人复测。",
    };
  });
  d.next_id = d.ledger.steps[0].id;
};
const terms = (d, stress) => {
  const extra = stress
    ? "请对照验收附表核实服务时段、测试材料和付款节点。".repeat(21)
    : "";
  d.revision += stress ? 2 : 1;
  d.reviews.finance.note =
    "核对账期和验收单据后，同意按验收后 30 日内付款。" +
    extra +
    "财务复核完毕。";
  d.reviews.legal.note =
    "请明确首批 80 家门店的服务边界，另附节假日响应规则。" +
    extra +
    "补齐后请重新提交。";
  if (stress) {
    d.reviews.delivery.note = extra + "交付复核完毕。";
    return;
  }
  delete d.reviews.delivery;
  d.reviews.legal.decision = "return";
  Object.assign(d, {
    state: "blocked",
    reason: "",
    release: null,
    handoff: null,
    usable: false,
    signed: false,
    paid: false,
    receipts: {},
    ticket: null,
    linked_cases: [],
    events: [],
  });
};
async function run(b, tool, mode, engine) {
  const touch = mode !== "desktop",
    narrow = mode === "large",
    width = narrow ? 320 : touch ? 390 : 1440,
    height = touch ? 844 : 960,
    termsPage = tool === "terms";
  const row = {
    engine,
    tool,
    mode,
    touch,
    width,
    height,
    checks: [],
    captures: [],
    blockedWrites: 0,
    interceptedGets: 0,
  };
  report.runs.push(row);
  let ctx,
    stage = "login";
  try {
    const session = await open(b, termsPage ? "finance" : "admin", {
      width,
      height,
      touch,
      dark: touch,
    });
    ctx = session.ctx;
    const { p, faults } = session;
    p.setDefaultTimeout(4000);
    let state = "normal";
    const w = p.locator("[data-workflow]").first();
    const press = (el) => (touch ? el.tap() : el.click());
    const btn = (name) =>
      w.getByRole("button", { name, exact: typeof name === "string" });
    const tick = () => p.waitForTimeout(140);
    const focus = async (el, label) => {
      await tick();
      assert(await el.evaluate((e) => e === document.activeElement), label);
      row.checks.push(label);
    };
    const widthOK = async (label) => {
      const m = await w.evaluate((e) => ({
        page: document.documentElement.scrollWidth,
        inner: innerWidth,
        over: [
          ...e.querySelectorAll(
            "[data-plan-row], [data-department], button, input, summary, details[open] small",
          ),
        ]
          .filter((x) => x.clientWidth > 0 && x.scrollWidth > x.clientWidth + 2)
          .map((x) => x.tagName)
          .slice(0, 5),
      }));
      assert(m.page <= m.inner + 1, label + " overflow " + JSON.stringify(m));
      assert(!m.over.length, label + " clipped " + JSON.stringify(m.over));
      row.checks.push(label);
    };
    const capture = async (el, tag, offset = 0) => {
      if (narrow || engine !== "chromium") return;
      const path = "long-ui-" + tag + "-" + mode + ".png";
      await p.waitForTimeout(500);
      await el.evaluate(
        (e, n) =>
          window.scrollBy({
            top: e.getBoundingClientRect().top - n,
            behavior: "instant",
          }),
        offset,
      );
      await tick();
      await p.screenshot({ path });
      row.captures.push(path);
    };
    if (narrow)
      await p.addStyleTag({
        content:
          "html {font-size: 200% !important} [data-workflow] :is(button, input, summary, small, p, dd, dt, b, strong, span) { font-size: 24px !important; line-height: 1.5 !important }",
      });
    await p.route("**/*", (r) => {
      if (["GET", "HEAD", "OPTIONS"].includes(r.request().method()))
        return r.fallback();
      row.blockedWrites++;
      return r.abort();
    });
    // The signed baseline must finish loading before a reload can be
    // intercepted. A network idle gap alone can precede the first GET.
    stage = "original project";
    await w
      .locator(
        termsPage
          ? "[data-department=legal]"
          : '[data-section="contacts"] button[data-section^="seat-"]',
      )
      .first()
      .waitFor({ timeout: 15000 });
    const end = termsPage ? "/promises" : "/dealroom";
    await p.route(
      (url) => url.origin === api && url.pathname.endsWith(end),
      async (route) => {
        if (route.request().method() !== "GET") return route.fallback();
        const response = await route.fetch(),
          d = await response.json();
        if (termsPage) terms(d, state === "stress");
        else deal(d);
        row.interceptedGets++;
        await route.fulfill({ response, json: d });
      },
    );
    if (!termsPage) {
      stage = "decision roles";
      const nav = w.locator("[data-section=summary] nav"),
        contacts = w.locator("[data-section=contacts]"),
        roles = contacts.locator('button[data-section^="seat-"]');
      assert.equal(await roles.count(), 6);
      await press(nav.getByRole("button", { name: /待跟进角色/ }));
      await focus(contacts, "decision focus");
      // Legal is supportive but relies on a procurement contact with no confirmed stance.
      assert.deepEqual(
        await roles.evaluateAll((buttons) =>
          buttons.map((b) => b.dataset.section).sort(),
        ),
        ["seat-legal", "seat-procurement", "seat-security"],
      );
      row.checks.push("6 roles to 2 direct risks plus 1 downstream dependency");
      await capture(
        touch ? contacts : w.locator("[data-section=summary]"),
        "roles",
        touch ? 8 : 12,
      );
      const target = roles.last();
      await press(target);
      await w.locator("[data-section=editor] [name=alias]").waitFor();
      await press(btn("取消"));
      await focus(target, "exact role restored");
      await press(contacts.locator("button[aria-pressed]"));
      assert.equal(await roles.count(), 6);
      stage = "60 action plan";
      const steps = w.locator("[data-section=steps]"),
        rows = w.locator("[data-plan-row]"),
        q = steps.locator("input[type=search]"),
        only = steps.locator("button[aria-pressed]");
      await press(btn("重新读取"));
      await rows.nth(59).waitFor();
      await press(nav.getByRole("button", { name: /未结行动/ }));
      await focus(steps, "open action focus");
      assert.equal(await rows.count(), 40);
      assert.equal(await only.getAttribute("aria-pressed"), "true");
      row.checks.push("60 actions to 40 unfinished");
      await widthOK("large list reflows");
      stage = "action search Enter";
      const query = "林岚 第58批";
      await q.fill(query);
      assert.equal(await rows.count(), 1);
      await capture(touch ? steps : contacts, "deal", touch ? 8 : 12);
      await q.press("Enter");
      await focus(rows, "Enter focuses unique result");
      stage = "reschedule and return";
      const move = rows.locator(
        "[data-step-id=trial-58][data-step-action=reschedule]",
      );
      if (touch) await move.tap();
      else await move.press("Enter");
      await focus(w.locator("[data-section=editor]"), "edit focus");
      await press(btn("取消"));
      await focus(move, "exact action button restored");
      assert.equal(await q.inputValue(), query);
      stage = "reset and receipt search";
      await q.press("Escape");
      await focus(q, "Escape clears search but retains open filter");
      assert.equal(await q.inputValue(), "");
      assert.equal(await rows.count(), 40);
      await q.fill("QR-60");
      assert.equal(await rows.count(), 0);
      await press(btn("清除筛选"));
      await focus(q, "reset empty state");
      assert.equal(await rows.count(), 60);
      await q.fill("qr-60");
      assert.equal(await rows.count(), 1);
      await press(rows.locator("summary").first());
      assert(
        await rows
          .getByText("联测回执 QR-60", { exact: true })
          .first()
          .isVisible(),
      );
      row.checks.push("closed receipt can be found and read");
      await press(btn("返回计划摘要"));
      await focus(w.locator("[data-section=summary]"), "return to plan");
    } else {
      stage = "signed fixture";
      const approved = w.locator("summary").filter({ hasText: "查看通过意见" }),
        go = btn("前往办理"),
        area = w.locator("article").filter({ hasText: "本次办理" }),
        facts = w.locator("summary").filter({ hasText: "查看付款条件" });
      const compact = w.locator("[data-department] small:visible");
      await compact.nth(2).waitFor();
      assert.equal(await compact.count(), 3);
      assert(
        (await compact.allInnerTexts()).every((t) =>
          t.includes("已核对首批门店范围"),
        ),
      );
      assert.equal(await approved.count(), 0);
      row.checks.push(
        "3 short approvals inline without a redundant disclosure",
      );
      await press(go);
      await focus(area, "action panel focus");
      await press(btn("返回会签摘要"));
      await focus(go, "review jump restored");
      await press(facts);
      assert.equal(await facts.locator("..").locator("dd:visible").count(), 11);
      await press(btn("收起并返回核对项"));
      await focus(facts, "11 evidence fields collapse and return");
      stage = "mixed reviews";
      await press(btn("重新核对"));
      const pending = btn(/法务 · 待修改/);
      await pending.waitFor();
      assert.match(await pending.innerText(), /交付 · 待复核/);
      const overview = w.locator("article").filter({ hasText: "部门会签" }),
        head = overview.getByRole("heading", { name: "部门会签" });
      await press(pending);
      await focus(head, "returned and pending jump");
      const narrowReviews = btn(/只看未通过部门/);
      if (await narrowReviews.count()) {
        await press(narrowReviews);
        assert.equal(await overview.locator("[data-department]").count(), 2);
        assert.equal(await overview.locator("[data-decision=approve]").count(), 0);
        assert.equal(await overview.locator("[data-department=legal]").count(), 1);
        assert.equal(await overview.locator("[data-department=delivery]").count(), 1);
        await capture(head, "outstanding", 136);
        await widthOK("outstanding reviews only");
        await press(narrowReviews);
        assert.equal(await overview.locator("[data-department]").count(), 3);
      }
      const legal = overview.locator(
        "[data-department=legal][data-decision=return]",
      );
      assert.match(await legal.innerText(), /补齐后请重新提交/);
      assert.match(
        await overview.locator("[data-department=delivery]").innerText(),
        /待复核/,
      );
      assert.match(await approved.innerText(), /1/);
      await press(approved);
      assert.match(await approved.locator("..").innerText(), /财务复核完毕/);
      row.checks.push(
        "one approved note, legal return and open delivery visible",
      );
      await widthOK("mixed notes reflow");
      await capture(touch ? head : overview, "terms", touch ? 24 : 131);
      stage = "long reviews";
      state = "stress";
      await press(btn("重新核对"));
      await approved.filter({ hasText: "3" }).waitFor();
      await press(approved);
      const comments = approved.locator("..").locator("small:visible");
      row.reviewLengths = (await comments.allInnerTexts()).map((x) => x.length);
      assert(
        row.reviewLengths.length === 3 &&
          row.reviewLengths.every((n) => n >= 500),
      );
      assert(
        await comments.evaluateAll((els) =>
          els.every((e) => e.scrollHeight <= e.clientHeight + 1),
        ),
      );
      await widthOK("three 500+ character reviews reflow");
      await press(go);
      await focus(area, "jump over extended review notes");
    }
    stage = "errors and write guard";
    assert.equal(row.blockedWrites, 0);
    assert.deepEqual(faults, []);
    row.ok = true;
  } catch (e) {
    row.ok = false;
    row.problem = {
      stage,
      error: e.message.split("\n")[0].slice(0, 160),
      line: e.stack.match(/long-ui.mjs:(\d+)/)?.[1],
    };
  } finally {
    if (ctx) await ctx.close();
    save();
    console.log(tool, mode, engine, row.ok, row.problem ?? row.checks.length);
  }
}
for (const engine of process.argv.slice(2).length
  ? process.argv.slice(2)
  : ["chromium", "webkit"]) {
  const b = await launch(engine);
  try {
    for (const mode of ["desktop", "mobile", "large"])
      await Promise.all(
        ["dealroom", "terms"].map((tool) => run(b, tool, mode, engine)),
      );
  } finally {
    await b.close();
  }
}
save();
if (report.runs.some((r) => !r.ok)) process.exitCode = 1;
