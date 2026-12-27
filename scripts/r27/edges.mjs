// Every button in a narrow horizontal rail must be reachable even when
// automatic focus scrolling leaves a small part of the label on-screen.
import { launch, open } from "../r26/session.mjs";
import assert from "node:assert/strict";
import fs from "node:fs";

const results = [];
const scenarios = [
  [
    "intelligence",
    { tab: "intelligence", project: null },
    ".cu-radar-destinations",
  ],
  [
    "project",
    { tab: "business", project: "bid" },
    'nav[aria-label="当前分区工具"]',
  ],
  ["queue", { project: null, tool: undefined }, 'nav[aria-label="项目列表"]'],
  ["outcomes", { tab: "outcomes", project: null }, ".cu-role-stats"],
  ["tools", { tool: "dealroom", en: true }, ".r21-nav"],
];
for (const engine of ["chromium", "webkit"]) {
  const b = await launch(engine);
  try {
    for (const [id, params, selector] of scenarios) {
      const mobile = id !== "tools";
      const { p, ctx, faults } = await open(b, "admin", {
        ...params,
        width: mobile ? 390 : 1024,
        height: 844,
        touch: mobile,
        dark: true,
      });
      const row = { engine, id, checks: [] };
      results.push(row);
      const strip = p.locator(selector).first();
      await strip.waitFor();
      await p.keyboard.press("Tab");
      if (id === "outcomes") {
        const ok = await strip.evaluate((el) => {
          const fixed = el.querySelector("tbody th");
          const x = fixed.getBoundingClientRect().left;
          el.scrollLeft = el.scrollWidth;
          return (
            el.scrollLeft > 0 &&
            Math.abs(x - fixed.getBoundingClientRect().left) <= 1 &&
            el.tabIndex === 0
          );
        });
        assert.ok(ok, "pinned first column");
        row.checks.push("pinned");
      } else {
        const buttons = strip.locator("button:visible:enabled");
        const n = await buttons.count();
        assert.ok(n, id + " loaded");
        for (const i of [...Array.from({ length: n }, (_, j) => j), 0]) {
          const button = buttons.nth(i);
          await button.evaluate((el) => el.focus());
          await p.evaluate(
            () =>
              new Promise((done) =>
                requestAnimationFrame(() =>
                  requestAnimationFrame(() => done()),
                ),
              ),
          );
          const result = await button.evaluate((el, selector) => {
            const wrapper = el.closest(selector);
            const r = el.getBoundingClientRect(),
              host = wrapper.getBoundingClientRect();
            const centered = document.elementFromPoint(
              r.left + r.width / 2,
              r.top + r.height / 2,
            );
            return [
              document.activeElement === el,
              r.left >= host.left - 1,
              r.right <= host.right + 1,
              el.contains(centered),
            ];
          }, selector);
          assert.ok(
            result.every(Boolean),
            [engine, id, i, ...result].join(" "),
          );
          row.checks.push(i);
        }
      }
      assert.ok(!faults.length);
      await ctx.close();
      console.log(engine, id, row.checks.length);
    }
  } finally {
    fs.writeFileSync("edges.json", JSON.stringify(results, null, 2));
    await b.close();
  }
}
