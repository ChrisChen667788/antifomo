// Scope the browser run to the disposable commercial dataset.
import { launch, open } from "../r26/session.mjs";
import fs from "node:fs";
import { createRequire } from "node:module";
import assert from "node:assert/strict";
const require = createRequire(import.meta.url);
const records = [];
fs.mkdirSync("detail", { recursive: true });
for (const engine of ["chromium", "webkit"]) {
  const b = await launch(engine);
  try {
    for (const width of [320, 390, 1024, 1440]) {
      const id = engine + "-" + width,
        opts = {
          width,
          height: width === 320 ? 700 : 900,
          dark: width === 390 || width === 1024,
          touch: width < 800,
        };
      const { p, ctx, faults } = await open(b, "editor", opts);
      const w = p.locator("[data-workflow=bidroom]");
      const rows = w.locator('[aria-label="标包条款"] button');
      const lot = w.locator("select").first();
      const checks = [];
      const check = async (label, test) => {
        assert.ok(await test, id + " " + label);
        checks.push(label);
      };
      const capture = async (suffix) => {
        await p.mouse.move(0, 0);
        await p.screenshot({ path: "detail/" + id + "-" + suffix + ".png" });
      };
      const hasFocus = (el) => el.evaluate((n) => n === document.activeElement);
      const title = (n) =>
        w.getByRole("heading", { name: "第 " + n + " 项", exact: true });
      const option = lot
        .locator("option")
        .filter({ hasText: "专项长标" })
        .first();
      await option.waitFor({ state: "attached" });
      await lot.selectOption({ label: await option.innerText() });
      await rows.nth(79).waitFor({ state: "attached", timeout: 12000 });
      await check(
        "80 clauses, one tab stop",
        (await rows.count()) === 80 &&
          (await rows.evaluateAll(
            (ns) => ns.filter((n) => n.tabIndex === 0).length === 1,
          )),
      );
      await rows.first().focus();
      await p.keyboard.press("PageDown");
      await check("PageDown to 11", hasFocus(rows.nth(10)));
      await p.keyboard.press("PageUp");
      await check("PageUp to 1", hasFocus(rows.first()));
      await p.keyboard.press("End");
      await check("End to 80", hasFocus(rows.nth(79)));
      await p.keyboard.press("ArrowRight");
      await title(80).waitFor();
      await check("80 opens", hasFocus(title(80)));
      await p.keyboard.press("ArrowLeft");
      await title(79).waitFor();
      await check("previous clause 79", hasFocus(title(79)));
      await capture("read");
      await p.keyboard.press("Escape");
      await check("escape back to 79", hasFocus(rows.nth(78)));
      await w.locator('[aria-label="搜索条款"]').fill("#74");
      await rows.nth(1).waitFor({ state: "detached" });
      await check("unique number", (await rows.count()) === 1);
      await check(
        "no overflow",
        p.evaluate(() => document.documentElement.scrollWidth === innerWidth),
      );
      await capture("search");
      await check("no uncaught errors", !faults.length);
      await ctx.close();
      records.push({ id, checks });
      console.log(id, checks.length);
      fs.writeFileSync(
        "detail/keyboard.json",
        JSON.stringify(records, null, 2),
      );
    }
  } finally {
    await b.close();
  }
}
const b = await launch();
try {
  const contrast = [];
  for (const dark of [false, true]) {
    for (const width of [390, 1440]) {
      const { p, ctx } = await open(b, "admin", {
        tab: "intelligence",
        project: null,
        dark,
        width,
        height: 880,
      });
      await p.addScriptTag({ path: require.resolve("axe-core/axe.min.js") });
      const buttons = p.locator(
        'button[aria-controls="commercial-signal-detail"]',
      );
      await buttons.first().waitFor();
      for (const state of ["rest", "hover", "selected"]) {
        const row = state === "selected" ? buttons.first() : buttons.nth(1);
        if (state === "hover") await row.hover();
        if (state === "selected") await p.mouse.move(0, 0);
        await p.waitForTimeout(220);
        const result = await row.evaluate(async (el) => {
          const label = el.querySelector(".text-slate-500");
          const violations = (
            await window.axe.run(el, { runOnly: ["color-contrast"] })
          ).violations;
          return {
            foreground: getComputedStyle(label).color,
            background: getComputedStyle(el).backgroundColor,
            selected: el.getAttribute("aria-pressed"),
            violations: violations.length,
          };
        });
        assert.equal(result.selected, String(state === "selected"));
        assert.equal(result.violations, 0);
        contrast.push({ dark, width, state, ...result });
      }
      await ctx.close();
    }
  }
  fs.writeFileSync("detail/contrast.json", JSON.stringify(contrast, null, 2));
  console.log("radar", contrast.length);
} finally {
  await b.close();
}
