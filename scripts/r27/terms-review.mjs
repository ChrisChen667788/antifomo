import { launch, open } from "../r26/session.mjs";
import fs from "node:fs";
const rows = [];
for (const engine of ["chromium", "webkit"]) {
  const b = await launch(engine);
  try {
    for (const width of [1440, 390, 320]) {
      const { ctx, p, faults } = await open(b, "finance", {
        width,
        height: width === 1440 ? 960 : 844,
        dark: width === 390,
        touch: width < 800,
        en: width === 320,
      });
      const id = engine + "-" + width;
      const w = p.locator("[data-workflow]").first();
      await w.locator("[data-department]").first().waitFor();
      if (width === 320)
        await p.addStyleTag({
          content:
            "html{font-size:200%}[data-workflow] :is(button,input,summary,small,p,dd,dt,b,strong,span){font-size:24px!important;line-height:1.5!important}",
        });
      await p.screenshot({ path: "terms-" + id + ".png" });
      const checks = await w.evaluate((w) => [
        document.documentElement.scrollWidth <= innerWidth,
        w.querySelector("dl dd")?.textContent === "CNY 360000.00",
        w.querySelectorAll("[data-department] p svg").length === 3,
        ![...w.querySelectorAll("dl dd, [data-department], button")].some(
          (e) => e.clientWidth > 0 && e.scrollWidth > e.clientWidth + 1,
        ),
      ]);
      rows.push({ id, checks, faults });
      await ctx.close();
      fs.writeFileSync("terms-review.json", JSON.stringify(rows, null, 2));
      console.log(id, checks, faults);
    }
  } finally {
    await b.close();
  }
}

if (
  rows.length !== 6 ||
  rows.some((r) => r.faults.length || !r.checks.every(Boolean))
)
  process.exitCode = 1;
