// Read one synthetic opportunity, compare complete (unfiltered) states, then
// exercise a defined route to the same waiting action. No stored session.
import { launch, open } from "../r26/session.mjs";
import assert from "node:assert/strict";
import { writeFileSync, mkdirSync } from "node:fs";
const baseline = process.argv.includes("--baseline");
const report = { version: baseline ? "R40" : process.argv.includes("--r48") ? "R48" : "R44", runs: [] };
mkdirSync("reading", { recursive: true });
const tick = (p) =>
  p.evaluate(
    () =>
      new Promise((done) =>
        requestAnimationFrame(() => requestAnimationFrame(() => done())),
      ),
  );
async function run(b, engine, width, en) {
  const touch = width < 1000;
  const { p, ctx, faults } = await open(b, "admin", {
    width,
    height: touch ? 844 : 960,
    en,
    dark: touch && !en,
    touch,
  });
  const key = [engine, width, en ? "en" : "zh"].join("-");
  const row = {
    engine,
    width,
    en,
    ok: false,
    writes: 0,
    shots: [],
    trials: [],
  };
  report.runs.push(row);
  p.setDefaultTimeout(10000);
  await p.route("**/*", (r) => {
    if (["GET", "HEAD", "OPTIONS"].includes(r.request().method()))
      return r.fallback();
    row.writes++;
    return r.abort();
  });
  const data = (k) => p.locator('[data-section="' + k + '"]');
  const chapter = (k) => p.locator('[data-chapter="' + k + '"]');
  const press = (el) => (touch ? el.tap() : el.click());
  const shot = async (name, el) => {
    if (el)
      await el.evaluate((n) =>
        window.scrollBy({
          top: n.getBoundingClientRect().top - 12,
          behavior: "instant",
        }),
      );
    await tick(p);
    const path = "reading/" + key + "-" + name + ".png";
    await p.screenshot({ path });
    row.shots.push(path);
  };
  try {
    await chapter("all").waitFor();
    await tick(p);
    await p.evaluate(() => window.scrollTo(0, 0));
    const sectionKeys = [
      "summary",
      "decision",
      "contacts",
      "steps",
      "value",
      "forecast",
    ];
    row.full = await p.evaluate((keys) => {
      const area = (k) => document.querySelector('[data-section="' + k + '"]');
      return {
        height: document.documentElement.scrollHeight,
        over: document.documentElement.scrollWidth - innerWidth,
        mode: document.querySelector("[data-reading]").dataset.reading,
        heights: Object.fromEntries(keys.map((k) => [k, area(k).offsetHeight])),
        roles: [
          ...area("contacts").querySelectorAll("[data-section^=contact-]"),
        ].filter((e) => e.offsetHeight).length,
        actions: [...document.querySelectorAll("[data-plan-row]")].filter(
          (e) => e.offsetHeight,
        ).length,
        checks: area("summary").querySelectorAll("li").length,
        sourceCount: area("contacts").querySelectorAll(
          "[data-section^=contact-] details",
        ).length,
        people: area("decision").querySelectorAll("[data-people] > li").length,
      };
    }, sectionKeys);
    assert.equal(row.full.mode, "all");
    assert.ok(row.full.over <= 1);
    assert.deepEqual(
      [row.full.roles, row.full.actions, row.full.checks, row.full.sourceCount],
      [6, 3, 3, 6],
    );
    assert.ok(Object.values(row.full.heights).every((h) => h > 0));
    await shot("start");
    await shot("network", data("decision"));
    await shot("roles", data("contacts"));
    await shot("review", data("value"));
    const scope = p.locator(
      'select[aria-label="' + (en ? "Action scope" : "行动范围") + '"]',
    );
    const risk = data("risk-action");
    const items = p.locator("[data-plan-row]");
    for (let pass = 1; pass <= 2; pass++) {
      // Activate the summary's plan link then the risk option on R40.
      // Measure semantic operations including selection, excluding reset/scroll.
      await p.evaluate(() => window.scrollTo(0, 0));
      await tick(p);
      const start = performance.now();
      if (baseline) {
        await press(data("summary").locator("nav button").nth(1));
        await scope.selectOption("risk");
      } else await press(risk);
      await p.waitForFunction(
        () => document.querySelectorAll("[data-plan-row]").length === 1,
      );
      assert.ok((await items.first().innerText()).includes("扩面回收期"));
      await tick(p);
      row.trials.push({
        pass,
        operations: baseline
          ? ["open actions", "select risk"]
          : ["review risk"],
        elapsedMs: Math.round(performance.now() - start),
      });
      if (pass === 1) await shot("risk", data("steps"));
      if (baseline) {
        await scope.selectOption("all");
        await press(data("steps").locator("button[aria-pressed=true]").first());
      } else {
        await press(
          data("steps").getByRole("button", {
            name: en ? "Back to checks" : "返回承诺检查",
          }),
        );
        await p.waitForFunction(
          () => document.activeElement?.dataset.section === "risk-action",
        );
      }
      assert.equal(await items.count(), 3);
    }
    await press(chapter("outlook"));
    await press(data("priority-action"));
    await tick(p);
    row.priorityVisible = await items.first().isVisible();
    row.priorityFocus = await items
      .first()
      .evaluate((n) => n === document.activeElement);
    if (!baseline) {
      assert.ok(row.priorityVisible && row.priorityFocus);
      await press(
        data("steps").getByRole("button", {
          name: en ? "Return to priority" : "返回优先事项",
        }),
      );
      await tick(p);
      assert.equal(
        await chapter("outlook").getAttribute("aria-pressed"),
        "true",
      );
      assert.ok(
        await data("priority-action").evaluate(
          (n) => n === document.activeElement,
        ),
      );
    }
    assert.equal(row.writes, 0);
    assert.deepEqual(faults, []);
    row.ok = true;
    console.log(
      key,
      row.full.height,
      row.full.people,
      "focus",
      row.priorityFocus,
    );
  } catch (e) {
    console.log("failed", key, e.message.slice(0, 225));
    await shot("failure");
  } finally {
    await ctx.close();
    writeFileSync(
      "reading/checks.json",
      JSON.stringify(report, null, 2) + "\n",
    );
  }
}
for (const engine of ["chromium", "webkit"]) {
  const b = await launch(engine);
  try {
    for (const width of [390, 320, 1440])
      await Promise.all([false, true].map((en) => run(b, engine, width, en)));
  } finally {
    await b.close();
  }
}
assert.ok(report.runs.length === 12 && report.runs.every((r) => r.ok));
