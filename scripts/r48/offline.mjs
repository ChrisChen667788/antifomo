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
  const b = await pw[engine].launch({
    headless: true,
    ...(engine === "chromium" && process.env.R26_CHROME
      ? { executablePath: process.env.R26_CHROME }
      : {}),
  });
  try {
    const p = await b.newPage({ viewport: { width: 1420, height: 1180 } });
    const errors = [];
    p.on("pageerror", (e) => errors.push(e.name));
    p.on("request", (r) => {
      if (!r.url().startsWith("file:")) errors.push("remote");
    });
    await p.route(/^https?:/, (r) => r.abort());
    await p.goto(url);
    await p.locator("figure img").first().waitFor();
    await p.evaluate(() =>
      Promise.all([...document.images].map((i) => i.decode())),
    );
    assert.equal(await p.locator("#width").inputValue(), "320");
    assert.equal(await p.locator("#lang").inputValue(), "en");
    assert.equal(await p.locator("#engine").inputValue(), "chromium");
    assert.equal(await p.locator("#title").innerText(), "客户决策链");
    assert.match(await p.locator(".evidence").innerText(), /合成项目/);
    const scenes = p.locator("nav button");
    await scenes.nth(5).click();
    assert.equal(await p.locator("#width").inputValue(), "390");
    await scenes.first().click();
    assert.equal(await p.locator("#width").inputValue(), "320");
    if (process.argv[3] && engine === "chromium")
      await p.screenshot({ path: process.argv[3], fullPage: true });
    const hasLayouts =
      (await scenes.last().getAttribute("data-scene")) === "layout";
    const counts = await p.evaluate(async () => {
      const seen = new Set();
      let pairs = 0,
        layouts = 0;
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
                : [null]) {
              if (width) choose("width", width);
              const images = [...document.querySelectorAll("figure img")];
              const layout = button.dataset.scene === "layout";
              if (images.length !== (layout ? 4 : 2))
                throw Error("incomplete group");
              await Promise.all(images.map((i) => i.decode()));
              images.forEach((img, n) => {
                const v = !layout && n === 0 ? "R44" : "R48";
                if (
                  !img.src.includes("/screens/" + v + "-") ||
                  !img.src.includes(engine + "-") ||
                  !img.src.includes("-" + lang + "-") ||
                  img.naturalWidth !== Number(img.getAttribute("width")) ||
                  img.naturalHeight !== Number(img.getAttribute("height")) ||
                  (width && img.naturalWidth !== Number(width)) ||
                  img.closest("figure").querySelector("figcaption a").href !==
                    img.src
                )
                  throw Error("Mismatched original " + img.src);
                seen.add(img.src);
              });
              if (layout) layouts += images.length;
              else pairs++;
            }
          }
        }
      return [pairs, seen.size, layouts];
    });
    assert.deepEqual(counts, hasLayouts ? [100, 216, 16] : [100, 200, 0]);
    for (const w of [320, 390, 820, 1440]) {
      await p.setViewportSize({ width: w, height: 844 });
      const nav = p.locator("nav button");
      await nav.first().click();
      await p.keyboard.press("ArrowRight");
      assert.equal(await nav.nth(1).getAttribute("aria-pressed"), "true");
      if (w <= 390) {
        await p.locator("#width").selectOption("320");
        for (const f of await p.locator(".settings select").all()) {
          const box = await f.boundingBox();
          assert.ok(box.height >= 44 && box.width >= 44);
        }
        const jump = p.locator("figcaption button");
        await jump.first().click();
        assert.ok(
          await jump.last().evaluate((b) => b === document.activeElement),
        );
        await jump.last().click();
        assert.ok(
          await jump.first().evaluate((b) => b === document.activeElement),
        );
      }
      for (const i of [1, 5, 9, 11, ...(hasLayouts ? [12] : [])]) {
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
    await p.locator("footer a").click();
    await p.locator("#platform").waitFor();
    await p.setViewportSize({ width: 320, height: 640 });
    assert.equal(await p.locator("#tasks select").count(), 7);
    assert.ok(await p.locator("#download").isDisabled());
    await p.locator("#platform").selectOption("ios");
    assert.ok(await p.locator("#full").isDisabled());
    await p.locator("#consent").check();
    await p.locator("#full").selectOption("blocked");
    assert.ok(await p.locator("#platform").isDisabled());
    assert.ok(await p.locator("#download").isEnabled());
    assert.match(await p.locator("#result").innerText(), /待测 6/);
    assert.match(await p.locator("#result").innerText(), /条件不足 1/);
    await p.locator("#consent").uncheck();
    assert.ok(await p.locator("#download").isDisabled());
    assert.ok(
      await p.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth + 1,
      ),
    );
    await p.goto(url);
    await p.locator("header a").click();
    await p.locator("#mode").waitFor();
    assert.equal(await p.locator("#mode").inputValue(), "practice");
    assert.equal(await p.locator("#pair").inputValue(), "R44-R48");
    assert.deepEqual(errors, []);
    console.log(engine, counts, "gallery and study link passed");
  } finally {
    await b.close();
  }
}
