// Verify native control hit areas and multiline workflow labels on narrow screens.
import { launch, open } from "../r26/session.mjs";
import fs from "node:fs";
import assert from "node:assert/strict";
const report = [];
fs.mkdirSync("mobile", { recursive: true });
for (const engine of ["chromium", "webkit"]) {
  const browser = await launch(engine);
  try {
    for (const width of [320, 390, 768]) {
      const opts = {
        width,
        height: width === 768 ? 1024 : 844,
        touch: true,
        en: true,
        dark: width === 390,
      };
      const { p, ctx, faults } = await open(browser, "service", opts);
      try {
        const picker = p.locator(".desk-mobile-switch select");
        await picker.waitFor({ state: "attached", timeout: 13000 });
        const check = async (scale) => {
          const data = await p.locator(".desk-mobile-switch").evaluate((el) => {
            const words = el.querySelector("span"),
              native = el.querySelector("select");
            const a = words.getBoundingClientRect(),
              b = native.getBoundingClientRect();
            const hits = el.parentElement.querySelectorAll("button,select");
            return {
              label:
                words.textContent === native.selectedOptions[0].textContent,
              full:
                words.scrollWidth <= words.clientWidth + 1 &&
                words.scrollHeight <= words.clientHeight + 1,
              equivalent:
                Math.abs(a.width - b.width) < 2 &&
                Math.abs(a.height - b.height) < 2,
              target: [...hits].every(
                (e) => e.offsetHeight >= 44 && e.offsetWidth >= 44,
              ),
              reachable:
                document.elementFromPoint(
                  b.x + b.width / 2,
                  b.y + b.height / 2,
                ) === native,
              fits: document.documentElement.scrollWidth <= innerWidth,
              named: native.getAttribute("aria-label") === "Jump to workflow",
            };
          });
          assert.ok(
            Object.values(data).every(Boolean),
            JSON.stringify({ engine, width, scale, data }),
          );
          report.push({ engine, width, scale, ...data });
          await p.screenshot({
            path: "mobile/" + engine + "-" + width + "-" + scale + ".png",
          });
        };
        await picker.evaluate((el) => el.scrollIntoView({ block: "center" }));
        await check(1);
        await p.addStyleTag({
          content:
            ".desk-mobile-switch > span {font-size:32px!important; line-height:1.4!important}",
        });
        await picker.evaluate((el) => el.scrollIntoView({ block: "center" }));
        await check(2);
        await picker.selectOption("terms");
        await p.locator('[data-workflow="terms"]').waitFor({ timeout: 11000 });
        assert.equal(await picker.inputValue(), "terms");
        assert.equal(faults.length, 0);
      } finally {
        await ctx.close();
      }
    }
  } finally {
    fs.writeFileSync("mobile/checks.json", JSON.stringify(report, null, 2));
    await browser.close();
  }
}
console.log(report.length, "mobile states");
