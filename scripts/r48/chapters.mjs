// Test the paths between chapters on live, synthetic projects. No customer data.
import assert from "node:assert/strict";
import { writeFileSync } from "node:fs";
import { launch, open } from "../r26/session.mjs";
const result = [];
for (const engine of ["chromium", "webkit"]) {
  const browser = await launch(engine);
  try {
    for (const en of [false, true]) {
      const { p, ctx, faults } = await open(browser, "admin", {
        width: 320,
        height: 844,
        en,
        dark: !en,
        touch: true,
      });
      const row = { engine, en, writes: 0, ok: false, path: [], hits: 0 };
      result.push(row);
      await p.route("**/*", (route) => {
        if (["GET", "HEAD", "OPTIONS"].includes(route.request().method()))
          return route.fallback();
        row.writes++;
        return route.abort();
      });
      try {
        const button = (key) => p.locator("[data-chapter=" + key + "]");
        const footer = p.locator("[data-reading-footer] button");
        const search = p.getByRole("searchbox", {
          name: en ? "Search joint actions" : "搜索共同行动",
        });
        await button("all").focus();
        await p.keyboard.press("End");
        assert.equal(
          await button("outlook").evaluate((e) => e.matches(":focus")),
          true,
        );
        assert.equal(await button("all").getAttribute("aria-pressed"), "true");
        await p.keyboard.press("Home");
        await p.keyboard.press("ArrowRight");
        await p.keyboard.press("Enter");
        const verify = async (key) => {
          await p.waitForFunction((id) => {
            const b = document.querySelector("[data-chapter=" + id + "]");
            return (
              b.matches(":focus") &&
              b.getAttribute("aria-pressed") === "true" &&
              b.getBoundingClientRect().top >= -1 &&
              b.getBoundingClientRect().bottom <= innerHeight + 1
            );
          }, key);
          const hits = await p
            .locator(
              "[data-reading-switch] button,[data-reading-footer] button",
            )
            .evaluateAll((nodes) =>
              nodes.map((node) => {
                const box = node.getBoundingClientRect();
                return Math.min(box.width, box.height);
              }),
            );
          assert.ok(hits.every((size) => size >= 43.99));
          row.hits += hits.length;
          row.path.push(key);
        };
        await verify("decision");
        await footer.last().tap();
        await verify("contacts");
        const source = p.locator("[data-section^=contact-] details").first();
        await source.locator("summary").tap();
        assert.ok(await source.evaluate((d) => d.open));
        await footer.last().tap();
        await verify("steps");
        await search.fill("林岚");
        await footer.first().tap();
        await verify("contacts");
        assert.ok(await source.evaluate((d) => d.open));
        await footer.last().tap();
        await verify("steps");
        assert.equal(await search.inputValue(), "林岚");
        await footer.last().tap();
        await verify("outlook");
        await footer.last().tap();
        await verify("all");
        assert.equal(await footer.count(), 0);
        assert.equal(await search.inputValue(), "林岚");
        assert.equal(await p.locator("[data-section^=contact-]").count(), 6);
        assert.ok(
          await p.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth + 1,
          ),
        );
        assert.deepEqual(faults, []);
        assert.equal(row.writes, 0);
        row.ok = true;
      } finally {
        await ctx.close();
        writeFileSync("chapters.json", JSON.stringify(result, null, 2) + "\n");
      }
    }
  } finally {
    await browser.close();
  }
}
console.log("Reading sequences passed", result.length);
