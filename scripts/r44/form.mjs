// Same task, separate builds. Run from a disposable R26 directory per build.
// --baseline exercises the existing R40 Pricing shortcut. No customer data.
import assert from "node:assert/strict";
import { basename } from "node:path";
import { writeFileSync } from "node:fs";
import { api, launch, open } from "../r26/session.mjs";

const baseline =
  process.argv.includes("--baseline") ||
  basename(process.cwd()).startsWith("r44-base-");
const report = {
  version: baseline ? "R40" : process.argv.includes("--r48") ? "R48" : "R44",
  fixture:
    "Local synthetic GET response only. No server-side proposal or grants changed.",
  task: [
    "Given a verified passage and SGD currency, locate the empty quote reference.",
    "Given the quote reference and amount, locate the empty payment conditions.",
    "With invalid amount and a mismatched quotation, locate the quotation.",
  ],
  method:
    "Start from the same form heading for each task. Exclude sign-in, data entry, scrolling to the heading and captures. Count pointer activations and Tab presses until exact input focus. Use the R40 Pricing button, not a full tab traversal. R40 quotation uses the visible quote box. Automated elapsedMs includes Playwright actionability and two frames, not human time or an optimal path.",
  runs: [],
};
const save = () =>
  writeFileSync("form.json", JSON.stringify(report, null, 2) + "\n");
const frames = (p) =>
  p.evaluate(
    () =>
      new Promise((done) =>
        requestAnimationFrame(() => requestAnimationFrame(() => done())),
      ),
  );

async function exercise(browser, engine, width, en) {
  const touch = width === 390;
  const lang = en ? "en" : "zh";
  const row = {
    engine,
    width,
    height: touch ? 844 : 960,
    lang,
    touch,
    dark: touch,
    writes: 0,
    intercepted: 0,
    trials: [],
    shots: [],
    ok: false,
  };
  report.runs.push(row);
  let ctx,
    stage = "sign-in";
  try {
    const session = await open(browser, "finance", {
      width,
      height: row.height,
      en,
      dark: touch,
      touch,
    });
    ctx = session.ctx;
    const { p, faults } = session;
    p.setDefaultTimeout(10000);
    await p.route("**/*", (r) => {
      if (["GET", "OPTIONS", "HEAD"].includes(r.request().method()))
        return r.fallback();
      row.writes++;
      return r.abort();
    });
    const w = p.locator('[data-workflow="terms"]');
    const press = (el) => (touch ? el.tap() : el.click());
    const btn = (name) => w.getByRole("button", { name, exact: true });
    stage = "fixture";
    await w.locator("[data-department=legal]").waitFor();
    await p.route(
      (url) => url.origin === api && url.pathname.endsWith("/promises"),
      async (route) => {
        if (route.request().method() !== "GET") return route.fallback();
        const response = await route.fetch({ maxRedirects: 0 });
        const board = await response.json();
        row.intercepted++;
        await route.fulfill({
          response,
          json: {
            ...board,
            revision: board.revision + 1,
            roles: ["sales"],
            proposal: null,
            handoff: null,
            state: "empty",
            reason: "",
            usable: false,
            reviews: {},
            release: null,
            linked_cases: [],
            ticket: null,
            events: [],
            signed: false,
            paid: false,
            receipts: {},
          },
        });
      },
    );
    await press(btn(en ? "Reload" : "重新核对"));
    const f = w.locator('form:has([name="quote_ref"])');
    const control = (key) => f.locator('[name="' + key + '"]');
    const quote = f.locator("textarea:not([name])");
    const currency = control("currency");
    await currency.waitFor();
    const meter = f.locator("[data-form-completion]");
    assert.equal(
      await meter.count(),
      baseline ? 0 : 1,
      "Wrong build or progress header missing",
    );
    assert.equal(await f.locator("[required]").count(), 15);
    assert.ok((await quote.inputValue()).trim().length > 1);
    await currency.selectOption("SGD");

    async function locate(key, expected, target, tag) {
      stage = key;
      const head = f.locator("legend").first();
      await head.evaluate(
        (e, top) => {
          window.scrollBy({
            top: e.getBoundingClientRect().top - top,
            behavior: "instant",
          });
          if (document.activeElement instanceof HTMLElement)
            document.activeElement.blur();
        },
        touch ? 36 : 110,
      );
      await frames(p);
      assert.ok(
        await p.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
        "Page overflow",
      );
      const trigger = baseline
        ? key === "quote"
          ? quote
          : btn(en ? "Pricing" : "报价付款")
        : meter.getByRole("button");
      if (!baseline) {
        const progress = meter.getByRole("progressbar");
        assert.equal(await progress.getAttribute("value"), String(expected));
        assert.equal(await progress.getAttribute("max"), "15");
        assert.equal(
          await trigger.getAttribute("aria-controls"),
          await target.getAttribute("id"),
        );
      }
      const bounds = await trigger.boundingBox();
      assert.ok(
        bounds && bounds.y >= -1 && bounds.y + bounds.height <= row.height + 1,
        "Shortcut outside viewport",
      );
      if (touch) assert.ok(bounds.height >= 43.99, "Short touch target");
      const shot =
        "form-" + engine + "-" + width + "-" + lang + "-" + tag + ".png";
      await p.screenshot({ path: shot });
      row.shots.push(shot);
      const steps = [
        baseline ? (key === "quote" ? "quote" : "pricing") : "field shortcut",
      ];
      const start = performance.now();
      await press(trigger);
      if (baseline && key === "payment") {
        for (let i = 0; i < 2; i++) {
          await p.keyboard.press("Tab");
          steps.push("Tab");
        }
      }
      await frames(p);
      const elapsedMs = Math.round(performance.now() - start);
      const result = await target.evaluate((e) => {
        const r = e.getBoundingClientRect();
        return {
          focused: document.activeElement === e,
          onScreen: r.top >= -1 && r.bottom <= innerHeight + 1,
        };
      });
      row.trials.push({ key, steps, elapsedMs, ...result });
      assert.ok(result.focused && result.onScreen, JSON.stringify(result));
      assert.equal(await currency.inputValue(), "SGD");
      assert.equal(row.writes, 0, "Write attempted");
    }
    await locate("quote_ref", 3, control("quote_ref"), "currency");
    await control("quote_ref").fill("RFQ-208");
    await control("amount").fill("360000.00");
    await locate("payment", 5, control("payment"), "payment");
    await control("amount").fill("12.345");
    await quote.fill(en ? "Unverified quotation" : "与所选依据不一致");
    await locate("quote", 5, quote, "correction");
    assert.equal(await control("quote_ref").inputValue(), "RFQ-208");
    assert.equal(await control("amount").inputValue(), "12.345");
    assert.ok(await f.locator('[type="submit"]').isDisabled());
    if (!baseline) {
      assert.equal(
        await control("amount").getAttribute("aria-invalid"),
        "true",
      );
      assert.equal(await quote.getAttribute("aria-invalid"), "true");
    }
    assert.equal(row.intercepted, 1);
    assert.equal(row.writes, 0);
    assert.deepEqual(faults, []);
    row.ok = true;
  } catch (e) {
    row.problem = {
      stage,
      type: e.name,
      line: e.stack.match(/form.mjs:(\d+)/)?.[1],
    };
    console.log(row.problem);
  } finally {
    if (ctx) await ctx.close();
    save();
    console.log(
      "form",
      engine,
      width,
      lang,
      row.ok,
      row.trials.map((t) => t.steps.length),
    );
  }
}
for (const name of ["chromium", "webkit"]) {
  const browser = await launch(name);
  try {
    for (const width of [1440, 390])
      await Promise.all(
        [false, true].map((en) => exercise(browser, name, width, en)),
      );
  } finally {
    await browser.close();
  }
}
assert.ok(
  report.runs.length === 8 && report.runs.every((r) => r.ok),
  "Check form.json",
);
