// Smoke test and decode every screenshot through the viewer offline.
import { createRequire } from "node:module";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import assert from "node:assert/strict";
const pw = createRequire(import.meta.url)(
  process.env.R26_PLAYWRIGHT || "playwright",
);
const url = pathToFileURL(resolve(process.argv[2], "index.html")).href;
for (const engine of ["chromium", "webkit"]) {
  const b = await pw[engine].launch({ headless: true });
  try {
    const p = await b.newPage({ viewport: { width: 1420, height: 1180 } });
    const errors = [];
    p.on("pageerror", (e) => errors.push(e.name));
    p.on("request", (r) => {
      if (!r.url().startsWith("file:")) errors.push("remote");
    });
    await p.goto(url);
    await p.locator("figure img").first().waitFor();
    await p.evaluate(() =>
      Promise.all([...document.images].map((i) => i.decode())),
    );
    if (process.argv[3] && engine === "chromium")
      await p.screenshot({ path: process.argv[3], fullPage: true });
    const counts = await p.evaluate(async () => {
      const seen = new Set();
      let pairs = 0;
      const choose = (id, v) => {
        const f = document.getElementById(id);
        f.value = v;
        f.dispatchEvent(new Event("change"));
      };
      const nav = [...document.querySelectorAll("nav button")];
      for (const engine of ["chromium", "webkit"])
        for (const lang of ["zh", "en"]) {
          choose("engine", engine);
          choose("lang", lang);
          for (const [index, button] of nav.entries()) {
            button.click();
            for (const width of index < 5
              ? ["390", "320", "1440"]
              : index < 8
                ? ["390", "1440"]
                : ["390"]) {
              choose("width", width);
              const images = [...document.querySelectorAll("figure img")];
              if (images.length !== 2) throw Error("pair");
              await Promise.all(images.map((i) => i.decode()));
              images.forEach((i) => seen.add(i.src));
              pairs++;
            }
          }
        }
      return [pairs, seen.size];
    });
    assert.deepEqual(counts, [92, 184]);
    for (const w of [320, 390, 820, 1440]) {
      await p.setViewportSize({ width: w, height: 844 });
      const nav = p.locator("nav button");
      await nav.first().click();
      await p.keyboard.press("ArrowRight");
      assert.equal(await nav.nth(1).getAttribute("aria-pressed"), "true");
      for (const i of [1, 5, 9]) {
        await nav.nth(i).click();
        await p.evaluate(() =>
          Promise.all([...document.images].map((i) => i.decode())),
        );
        assert.ok(
          await p.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth + 1,
          ),
          engine + " width " + w,
        );
      }
    }
    await p.locator("header a").click();
    await p.locator("#mode").waitFor();
    assert.deepEqual(errors, []);
    console.log(engine, counts, "gallery and study link passed");
  } finally {
    await b.close();
  }
}
