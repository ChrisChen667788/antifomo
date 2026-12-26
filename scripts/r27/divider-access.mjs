import { launch, open } from "../r26/session.mjs";
import { createRequire } from "node:module";
import fs from "node:fs";
const require = createRequire(import.meta.url);
const all = [];
for (const engine of ["chromium", "webkit"]) {
  const b = await launch(engine);
  const report = { engine, checks: [], errors: [] };
  all.push(report);
  const check = (name, ok) => {
    if (!ok) throw Error(name);
    report.checks.push(name);
  };
  try {
    const { ctx, p, faults } = await open(b, "admin", {
      en: true,
      touch: true,
      width: 1024,
      height: 768,
      dark: engine === "webkit",
    });
    const grip = p.getByRole("separator", { name: "Opportunity list width" });
    await grip.waitFor();
    await p.addScriptTag({ path: require.resolve("axe-core/axe.min.js") });
    const area = await grip.boundingBox();
    await p.touchscreen.tap(area.x + 12, 742);
    const menu = p.getByRole("group", { name: "Opportunity list width" });
    await menu.waitFor();
    check("visible on tablet tap", await menu.isVisible());
    check(
      "bottom of menu reachable",
      await menu.evaluate(
        (e) => e.getBoundingClientRect().bottom <= innerHeight,
      ),
    );
    const audit = await grip.evaluate(async (e) => {
      const a = await axe.run(e.parentElement, {
        runOnly: {
          type: "tag",
          values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"],
        },
      });
      return a.violations.map((s) => s.id);
    });
    report.violations = audit;
    check("axe on separator and three choices", !audit.length);
    await menu.getByRole("button", { name: /Wide/ }).tap();
    check(
      "tap changes width",
      (await grip.getAttribute("aria-valuenow")) === "368",
    );
    await p.keyboard.press("Space");
    await menu.waitFor();
    await p.evaluate(() => {
      const els = [...document.querySelectorAll('[role="group"] *')].map(
        (e) => [e, getComputedStyle(e).fontSize],
      );
      for (const [e, n] of els)
        e.style.setProperty("font-size", parseFloat(n) * 2 + "px", "important");
    });
    check(
      "enlarged width choices fit",
      await menu.evaluate(
        (e) =>
          e.scrollWidth <= e.clientWidth + 1 &&
          e.getBoundingClientRect().right <= innerWidth,
      ),
    );
    await p.keyboard.press("Escape");
    check("escape closes choices", !(await menu.isVisible()));
    check("no page errors", faults.length === 0);
    await ctx.close();
  } catch (e) {
    report.errors.push(e.message.split("\n")[0].slice(0, 100));
    process.exitCode = 1;
  } finally {
    await b.close();
    fs.writeFileSync("divider-access.json", JSON.stringify(all, null, 2));
    console.log(report);
  }
}
