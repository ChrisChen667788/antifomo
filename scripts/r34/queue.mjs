// Run from the synthetic trial directory with scripts/r26/run.py.
import { launch, open } from "../r26/session.mjs";
import { sampleContrast } from "./contrast.mjs";
import assert from "node:assert/strict";
import { mkdirSync, writeFileSync } from "node:fs";

mkdirSync("r34", { recursive: true });
const results = [];
for (const engine of ["chromium", "webkit"]) {
  const browser = await launch(engine);
  try {
    for (const width of [390, 1440, 320, 820]) {
      const mobile = width <= 820;
      const opts = {
        width,
        height: width === 320 ? 700 : mobile ? 844 : 960,
        touch: mobile,
        dark: width === 390,
      };
      const { p, ctx, faults } = await open(browser, "admin", {
        ...opts,
        tab: "today",
        project: null,
      });
      const writes = [];
      p.on("request", (req) => {
        if (!["HEAD", "GET", "OPTIONS"].includes(req.method()))
          writes.push(req.method());
      });
      const rows = p.locator(".cu-ledger tbody tr:has(.cu-record-link)");
      const control = p.getByRole("button", { name: "紧凑行", exact: true });
      const measure = async () =>
        rows.evaluateAll((els) => ({
          titles: els.map(
            (el) => el.querySelector(".cu-record-link").textContent,
          ),
          total: Math.round(
            els.reduce((h, el) => h + el.getBoundingClientRect().height, 0),
          ),
          visible: els.filter(
            (el) => el.getBoundingClientRect().bottom <= innerHeight,
          ).length,
          overflow: document.documentElement.scrollWidth > innerWidth,
          missed: els
            .flatMap((el) => [...el.querySelectorAll("button")])
            .filter((el) => {
              const { x, y, width, height } = el.getBoundingClientRect();
              return (
                y >= 0 &&
                y + height <= innerHeight &&
                !el.contains(
                  document.elementFromPoint(x + width / 2, y + height / 2),
                )
              );
            }).length,
        }));
      await rows.first().waitFor();
      const name = "r34/" + engine + "-" + width;
      const before = await measure();
      if (width >= 820) {
        const actions = p.locator(".cu-user-actions button:visible");
        assert.equal(await actions.count(), 2);
        assert.ok(
          await actions.evaluateAll((nodes) =>
            nodes.every((node) => {
              const text = Array.from(node.childNodes).find(
                (n) => n.nodeType === Node.TEXT_NODE && n.nodeValue.trim(),
              );
              if (!text) return false;
              const range = document.createRange();
              range.selectNodeContents(text);
              return range.getClientRects().length === 1;
            }),
          ),
          name + " sidebar action wrapped within a word",
        );
      }
      const standardShot = await p.screenshot({ path: name + "-standard.png" });
      const samples = await sampleContrast(p, standardShot, width);
      if (mobile) await control.tap();
      else {
        await control.focus();
        await p.keyboard.press("Space");
      }
      await p.locator('.cu-desk[data-density="compact"]').waitFor();
      assert.equal(await control.getAttribute("aria-pressed"), "true");
      const after = await measure();
      const compactShot = await p.screenshot({ path: name + "-compact.png" });
      samples.push(
        ...(await sampleContrast(p, compactShot, width))
          .filter((sample) => sample.name === "density")
          .map((sample) => ({ ...sample, name: "densityActive" })),
      );
      assert.deepEqual(before.titles, after.titles);
      assert.ok(before.titles.length > 1);
      assert.ok(
        after.total < before.total,
        name + " density " + after.total + "/" + before.total,
      );
      assert.ok(
        !before.overflow && !after.overflow && !before.missed && !after.missed,
        name + " layout",
      );
      const area = await control.boundingBox();
      if (mobile)
        assert.ok(area.width >= 44 && area.height >= 44, name + " tap area");
      const reason = rows.first().locator("[data-reason]");
      await reason.click();
      await p.locator(".cu-queue-basis").waitFor();
      await control.click();
      await p.locator('.cu-desk[data-density="standard"]').waitFor();
      assert.equal(await reason.getAttribute("aria-expanded"), "true");
      assert.deepEqual(faults, []);
      assert.deepEqual(writes, []);
      const report = {
        engine,
        width,
        rows: before.titles.length,
        standard: before.total,
        compact: after.total,
        visible: [before.visible, after.visible],
        hitSize: [area.width, area.height],
        keptReason: true,
        samples,
      };
      results.push(report);
      console.log(JSON.stringify(report));
      await ctx.close();
      if (![390, 1440].includes(width)) continue;
      const deal = await open(browser, "admin", opts);
      for (const [section, label] of [
        ["value", "对照结果"],
        ["forecast", "预测档位"],
      ]) {
        const jump = deal.p
          .getByRole("button", { name: new RegExp(label) })
          .first();
        await jump.click();
        const target = deal.p.locator('[data-section="' + section + '"]');
        await target.waitFor();
        assert.ok(
          await target.evaluate(
            (el) => el.closest("details").open && el === document.activeElement,
          ),
          name + " section " + section,
        );
        if (section === "value")
          await deal.p.screenshot({ path: name + "-outlook.png" });
      }
      assert.deepEqual(deal.faults, []);
      report.outlook = true;
      await deal.ctx.close();
    }
  } finally {
    await browser.close();
  }
}
writeFileSync("r34/queue.json", JSON.stringify(results, null, 2) + "\n");
