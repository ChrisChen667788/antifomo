// Run against the single-file handoff after bundle.py. No network, no personal browser profile.
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import assert from "node:assert/strict";
import puppeteer from "puppeteer-core";

const url = pathToFileURL(
  resolve(process.argv[2] || "output/r20/Anti-FOMO-2.246.2.html"),
).href;
const browser = await puppeteer.launch({
  executablePath:
    process.env.CHROME_PATH ||
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  headless: true,
});
try {
  const page = await browser.newPage(),
    problems = [];
  page.on("pageerror", (e) => problems.push(String(e)));
  page.on("request", (r) => {
    if (!r.url().startsWith("data:") && r.url() !== url)
      problems.push("external request");
  });
  await page.setOfflineMode(true);
  await page.goto(url);
  const checks = [];
  for (const [width, height, scheme] of [
    [1440, 990, "light"],
    [390, 844, "dark"],
  ]) {
    await page.setViewport({ width, height });
    await page.emulateMediaFeatures([
      { name: "prefers-color-scheme", value: scheme },
    ]);
    const count = await page.$$eval("nav button", (els) => els.length);
    assert.equal(count, 21);
    let images = 0;
    for (let n = 0; n < count; n++) {
      if (width < 600) await page.select("select", String(n));
      else await page.keyboard.press(n === 0 ? "Home" : "ArrowRight");
      assert.equal(await page.$eval("select", (e) => e.value), String(n));
      for (const previous of n < 2 ? [false, true] : [false]) {
        if (previous) await page.click("#compare");
        const result = await page.$eval("#shot", async (img) => {
          await img.decode();
          const b = img.getBoundingClientRect();
          return {
            visible: b.width > 0 && b.height > 0,
            intrinsic: img.naturalWidth,
            heading: document.querySelector("h1").textContent,
            page: document.documentElement.scrollWidth,
            original: img.src.startsWith("data:image/png;base64,"),
          };
        });
        assert.ok(
          result.visible &&
            result.original &&
            result.page <= width &&
            [390, 1440].includes(result.intrinsic),
        );
        assert.equal(result.heading.endsWith("改版前"), previous);
        images++;
      }
    }
    await page.click("#frame");
    await page.waitForSelector("dialog[open]");
    await page.keyboard.press("Escape");
    await page.waitForSelector("dialog[open]", { hidden: true });
    checks.push({ width, height, scheme, images });
  }
  assert.deepEqual(problems, []);
  console.log(JSON.stringify({ checks, problems, offline: true }, null, 2));
} finally {
  await browser.close();
}
