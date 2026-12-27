// Only the disposable team and loopback servers provisioned by scripts/r26/run.py.
import assert from "node:assert/strict";
import fs from "node:fs";
import { launch, open } from "../r26/session.mjs";

const runs = [];
const fit = async (p) =>
  assert.equal(
    await p.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth + 1,
    ),
    true,
  );

async function views(p) {
  const q = p.getByLabel("搜索商机档案");
  const due = p.getByLabel("跟进时间范围");
  await due.selectOption("soon");
  await q.fill("private-search-177");
  await p.locator("summary").filter({ hasText: "我的视图" }).click();
  await p.getByRole("button", { name: "固定当前条件", exact: true }).click();
  const pins = await p.evaluate(() =>
    Object.keys(localStorage)
      .filter((k) => k.startsWith("antifomo:records:v1:"))
      .map((k) => [k, localStorage.getItem(k)]),
  );
  assert.equal(pins.length, 1);
  assert.equal(pins[0][1], "1");
  assert.ok(!pins[0][0].includes("private-search"));
  await due.selectOption("all");
  await p
    .getByRole("button", { name: "所有负责人 · 未来 24 小时", exact: true })
    .click();
  assert.equal(await due.inputValue(), "soon");
  assert.equal(await q.inputValue(), "");
}

async function terms(p) {
  const summary = p.getByText("逐句对照已提交的条款", { exact: true });
  await summary.click();
  assert.equal(
    await p.getByText("加用本地模型复核", { exact: true }).count(),
    0,
  );
  const button = p.getByRole("button", { name: "按规则对照" });
  const [response] = await Promise.all([
    p.waitForResponse(
      (r) =>
        r.url().endsWith("/promises/clause-check") &&
        r.request().method() === "POST",
    ),
    button.click(),
  ]);
  const out = await response.json();
  assert.equal(response.status(), 200);
  assert.equal(out.mode, "rules");
  assert.ok(out.review_required && out.matches.length);
  assert.deepEqual(Object.keys(response.request().postDataJSON()).sort(), [
    "expected_revision",
    "mode",
    "signal_revision",
  ]);
  await p
    .getByText(/仅规则 ·/)
    .first()
    .waitFor();
  await summary.scrollIntoViewIfNeeded();
  return { candidates: out.matches.length };
}

async function bid(p, engine) {
  await p.getByRole("button", { name: "交班摘要", exact: true }).click();
  const brief = p.getByLabel("交班摘要预览");
  const text = await brief.inputValue();
  assert.ok(
    text.length > 5 && !/原厂对本标包|园区内网|须覆盖正式上线/.test(text),
  );
  await brief.scrollIntoViewIfNeeded();
  await p.screenshot({ path: engine + "-handoff.png" });
  const [response] = await Promise.all([
    p.waitForResponse(
      (r) =>
        r.request().method() === "GET" &&
        r.url().endsWith("/reference-preview"),
    ),
    p.getByText("引用迁移预演", { exact: true }).click(),
  ]);
  assert.equal(response.status(), 200);
  const plan = await response.json();
  assert.equal(plan.eligible, 5);
  if (engine === "chromium") {
    const action = p.getByRole("button", { name: /新增测试映射/ });
    assert.equal(plan.mapped, 0);
    await action.waitFor();
    assert.ok(await action.isDisabled());
    await p.getByRole("checkbox", { name: /我已确认当前连接/ }).check();
    const [saved] = await Promise.all([
      p.waitForResponse(
        (r) =>
          r.request().method() === "POST" &&
          r.url().endsWith("/reference-preview"),
      ),
      action.click(),
    ]);
    assert.equal(saved.status(), 200);
    assert.deepEqual(Object.keys(saved.request().postDataJSON()).sort(), [
      "expected_revision",
      "plan_id",
    ]);
    assert.equal((await saved.json()).mapped, 5);
    await p.getByText(/测试映射已核对/).waitFor();
  } else {
    assert.equal(plan.mapped, 5);
    await p.getByRole("group", { name: "筛选引用状态" }).waitFor();
  }
  await p.getByText("引用迁移预演", { exact: true }).scrollIntoViewIfNeeded();
  await p.getByText("第 18 页 · 第 1 行", { exact: true }).first().waitFor();
  await p.screenshot({ path: engine + "-mapping.png" });
  const region = p.getByRole("region", { name: "复核其他引用来源" });
  async function inspect(source, button, method = "GET") {
    const [response] = await Promise.all([
      p.waitForResponse(
        (r) =>
          r.request().method() === method &&
          r.url().endsWith("/reference-inventory?source=" + source),
      ),
      region.getByRole("button", { name: button }).click(),
    ]);
    assert.equal(response.status(), 200);
    const result = await response.json();
    assert.equal(result.source, source);
    assert.equal(result.basis, plan.basis);
    assert.equal(result.revision, plan.revision);
    assert.equal(result.references.length, result.mapped);
    await region.getByRole("status").filter({ hasText: /·/ }).waitFor();
    assert.ok(!(await region.innerText()).includes(result.plan_id));
    return result;
  }
  const formal = await inspect("formal", "正式响应");
  assert.equal(formal.eligible + formal.blocked, 0);
  const notices = await inspect("notice", /公告/);
  assert.ok(notices.eligible > 0 && notices.eligible <= 80);
  if (engine === "chromium") {
    assert.equal(notices.mapped, 0);
    const save = region.getByRole("button", { name: /写入来源测试映射/ });
    assert.ok(await save.isDisabled());
    await region.getByRole("checkbox").check();
    const result = await inspect("notice", /写入来源测试映射/, "POST");
    assert.equal(result.mapped, notices.eligible);
  } else {
    assert.equal(notices.mapped, notices.eligible);
  }
  const [status] = await Promise.all([
    p.waitForResponse((r) => r.url().endsWith("/reference-control")),
    p.getByRole("button", { name: "检查切换条件", exact: true }).click(),
  ]);
  assert.equal(status.status(), 200);
  assert.equal((await status.json()).mode, "legacy");
  const [ledger] = await Promise.all([
    p.waitForResponse((r) => r.url().endsWith("/reference-ledger")),
    p.getByText("原文定位与影响范围", { exact: true }).click(),
  ]);
  assert.equal(ledger.status(), 200);
  const entries = (await ledger.json()).entries;
  assert.equal(entries.filter((r) => r.kind === "bid").length, 5);
  const [checked] = await Promise.all([
    p.waitForResponse((r) => r.url().endsWith("/reference-read")),
    p.getByRole("button", { name: "复核选段", exact: true }).click(),
  ]);
  assert.equal(checked.status(), 200);
  const selected = await checked.json();
  assert.equal(selected.selection, selected.text);
  await p
    .locator("mark")
    .filter({ hasText: selected.selection })
    .first()
    .waitFor();
  await p
    .getByText("原文定位与影响范围", { exact: true })
    .evaluate((el) => el.scrollIntoView({ block: "start" }));
  await fit(p);
  await p.screenshot({ path: engine + "-reader.png" });
  return {
    mapped: 5,
    notice: notices.eligible,
    emptyFormalBook: true,
    reader: entries.length,
    mode: "legacy",
  };
}

async function decisions(p) {
  const sections = p.getByRole("navigation", { name: "决策链分区" });
  await sections.waitFor();
  for (const name of ["授权", "意见", "行动", "复测", "交接", "参与人"]) {
    const button = sections.getByRole("button", { name, exact: true });
    await button.click();
    assert.equal(await button.getAttribute("aria-pressed"), "true");
    await fit(p);
  }
  await sections.evaluate((el) => el.scrollIntoView({ block: "center" }));
  return { sections: 6 };
}

async function volumes(p) {
  const button = p.getByRole("button", { name: "长卷与证明", exact: true });
  const [response] = await Promise.all([
    p.waitForResponse(
      (r) =>
        r.request().method() === "GET" && r.url().endsWith("/bidroom/volumes"),
    ),
    button.click(),
  ]);
  assert.equal(response.status(), 200);
  const desk = await response.json();
  assert.equal(desk.volumes.length, 0);
  await p.getByRole("button", { name: "登记或换版", exact: true }).click();
  await button.evaluate((el) => el.scrollIntoView({ block: "start" }));
  await fit(p);
  return { volumes: 0, opened: "register" };
}

// Explicit opt-in. Only the four public filters and limit reach the fixed TED API.
const live = process.env.AF_LIVE_TED === "1";
async function ted(p) {
  for (const name of [
    "赛道监测",
    "采购跟进",
    "跨页核查采购过程 · 变更、排期与授标",
    "欧盟 TED · 公开采购试搜",
  ])
    await p.getByText(name, { exact: true }).first().click();
  const form = p.locator("form").filter({ has: p.locator('[name="cpv"]') });
  for (const [key, value] of Object.entries({
    country: "FRA",
    cpv: "72000000",
    since: "2026-12-21",
    until: "2026-12-24",
  }))
    await form.locator('[name="' + key + '"]').fill(value);
  await form.locator("select").selectOption("3");
  await form.locator('[name="confirmed"]').check();
  await form.getByRole("button", { name: "查询 TED 公告" }).click();
  const result = p.getByLabel("欧盟公告候选");
  await result.locator("article").first().waitFor({ timeout: 35000 });
  const urls = await result
    .locator("a")
    .evaluateAll((nodes) => nodes.map((el) => el.href));
  assert(
    urls.every((url) =>
      url.startsWith("https://ted.europa.eu/en/notice/-/detail/"),
    ),
  );
  await result.evaluate((el) => el.scrollIntoView({ block: "center" }));
  await p.waitForTimeout(600);
  return { urls };
}

const lots = process.env.AF_LOT_DEMO === "1";
for (const pass of lots ? ["base", "lots"] : ["base"]) {
  for (const engine of ["chromium", "webkit"]) {
    const browser = await launch(engine);
    try {
      for (const [name, task, role, options] of pass === "lots"
        ? [
            [
              "lot",
              (await import("./volumes-demo.mjs")).lotDemo,
              "manager",
              { project: "bid", tool: "bidroom" },
            ],
          ]
        : [
            ...(live
              ? [["ted", ted, "admin", { tab: "intelligence", project: null }]]
              : []),
            ["views", views, "admin", { tab: "business", project: null }],
            ["terms", terms, "legal", {}],
            ["decisions", decisions, "admin", {}],
            ["volumes", volumes, "admin", { project: "bid", tool: "bidroom" }],
            ["bid", bid, "admin", { project: "bid", tool: "bidroom" }],
          ]) {
        const mobile = engine === "webkit";
        const { ctx, p, faults } = await open(browser, role, {
          ...options,
          width: mobile ? 390 : 1440,
          height: mobile ? 844 : 960,
          dark: mobile,
          touch: mobile,
        });
        try {
          p.setDefaultTimeout(35000);
          const data = await task(p, engine);
          await fit(p);
          assert.deepEqual(faults, []);
          await p.screenshot({ path: engine + "-" + name + ".png" });
          runs.push({ engine, name, passed: true, ...data });
          console.log(engine, name, "ok");
        } catch (error) {
          await p
            .screenshot({ path: engine + "-" + name + "-failure.png" })
            .catch(() => {});
          console.error(engine, name, error.message.slice(0, 440));
          runs.push({ engine, name, passed: false });
        } finally {
          await ctx.close();
        }
      }
    } finally {
      await browser.close();
    }
  }
}
fs.writeFileSync("scenarios.json", JSON.stringify(runs, null, 2));
assert.equal(
  runs.filter((r) => r.passed).length,
  10 + (live ? 2 : 0) + (lots ? 2 : 0),
);
