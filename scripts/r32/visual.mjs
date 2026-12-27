import { launch, open } from "../r26/session.mjs";
import fs from "node:fs";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const results = [];
fs.mkdirSync("visual", { recursive: true });
for (const engine of ["chromium", "webkit"]) {
  const browser = await launch(engine);
  try {
    const todo = [1440, 390, 320].flatMap((width) =>
      ["admin", "editor", "legal"].map((role) => ({ width, role })),
    );
    async function work() {
      while (todo.length) {
        const { width, role } = todo.shift(),
          en = width === 320,
          id = engine + "-" + role + "-" + width;
        const { p, ctx, faults } = await open(browser, role, {
          width,
          en,
          height: width === 1440 ? 960 : 844,
          touch: width < 800,
          dark: width === 390,
        });
        try {
          p.setDefaultTimeout(10000);
          const root = p.locator("[data-workflow]").first();
          const checked = [];
          const verify = (key, result) => {
            assert.ok(result, id + " " + key);
            checked.push(key);
          };
          let subject;
          if (role === "admin") {
            const btn = root.getByRole("button", {
              name: en ? /Introductions/ : /引荐路径/,
            });
            await btn.click();
            subject = root.locator("[data-route]").first();
            verify(
              "two routes",
              (await root.locator("[data-route]").count()) === 2,
            );
          } else if (role === "editor") {
            const lot = root.locator("select").first();
            const option = lot
              .locator("option")
              .filter({ hasText: "专项长标" })
              .first();
            await option.waitFor({ state: "attached" });
            await lot.selectOption({ label: await option.innerText() });
            const btn = root.getByRole("button", {
              name: en ? /Source breakdown/ : /原件分布/,
            });
            await btn.click();
            subject = root.getByRole("group", {
              name: en ? "Browse by original" : "按原件查看条款",
            });
            verify(
              "three files",
              (await subject.locator("button").count()) === 3,
            );
          } else {
            subject = root.getByRole("list", {
              name: en ? "Commitments and receipts" : "商业承诺与回执",
            });
            await subject.waitFor();
            verify(
              "four independent facts",
              (await subject.locator("li[data-receipt]").count()) === 4,
            );
          }
          await subject.scrollIntoViewIfNeeded();
          await p.mouse.move(0, 0);
          await p.waitForTimeout(180);
          await p.screenshot({ path: "visual/" + id + ".png" });
          verify(
            "fits",
            await p.evaluate(
              () => document.documentElement.scrollWidth === innerWidth,
            ),
          );
          verify(
            "text not clipped",
            await subject.evaluate((el) =>
              [el, ...el.querySelectorAll("button,li,small,b")].every(
                (x) => !x.clientWidth || x.scrollWidth <= x.clientWidth + 2,
              ),
            ),
          );
          if (engine === "chromium") {
            await p.addScriptTag({
              path: require.resolve("axe-core/axe.min.js"),
            });
            const issues = await subject.evaluate(async (el) =>
              (
                await window.axe.run(el, {
                  runOnly: {
                    type: "tag",
                    values: ["wcag2a", "wcag2aa", "wcag21aa"],
                  },
                })
              ).violations.map((v) => v.id),
            );
            verify("axe " + issues.join(","), !issues.length);
          }
          if (role === "admin") {
            await subject.locator("li button").last().click();
            await p.waitForSelector('[data-section^="contact-"]:focus');
            verify("contact focused", true);
          } else if (role === "editor") {
            await subject
              .getByRole("button", { name: /服务验收.xlsx/ })
              .click();
            await p.waitForFunction(
              () =>
                document.querySelectorAll(
                  '[aria-label="标包条款"] button,[aria-label="Lot requirements"] button',
                ).length === 3,
            );
            verify("three remaining", true);
          }
          verify("no uncaught errors", !faults.length);
          results.push({ id, checked });
          console.log(id, checked.length);
        } finally {
          await ctx.close();
        }
      }
    }
    await Promise.all([work(), work()]);
  } finally {
    fs.writeFileSync("visual/checks.json", JSON.stringify(results, null, 2));
    await browser.close();
  }
}
