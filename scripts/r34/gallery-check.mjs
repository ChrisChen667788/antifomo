// Offline playback, image integrity and keyboard/viewport checks.
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";
import assert from "node:assert/strict";
const pw = createRequire(import.meta.url)(
  process.env.R26_PLAYWRIGHT || "playwright",
);
const url = pathToFileURL(resolve(process.argv[2], "index.html"));
for (const engine of ["chromium", "webkit"]) {
  const browser = await pw[engine].launch({ headless: true });
  try {
    const p = await browser.newPage({
      viewport: { width: 1440, height: 1080 },
    });
    const faults = [];
    p.on("pageerror", (e) => faults.push(e.name));
    p.on("request", (r) => {
      if (!r.url().startsWith("file:"))
        faults.push("unexpected external request");
    });
    await p.goto(url.href);
    await p.waitForSelector("#stage img");
    const count = await p.evaluate(async () => {
      const paths = [
        ...new Set(data.flatMap((d) => [d.after, d.before]).filter(Boolean)),
      ];
      for (let i = 0; i < paths.length; i += 5)
        await Promise.all(
          paths.slice(i, i + 5).map((src) => {
            const image = new Image();
            image.src = src;
            return image.decode();
          }),
        );
      return { images: paths.length, views: data.length };
    });
    for (const width of [1440, 390, 320]) {
      await p.setViewportSize({ width, height: width > 600 ? 1080 : 844 });
      for (const key of ["b", "a", "d"]) {
        await p.keyboard.press(key);
        const images = await p.locator("#stage img").count();
        assert.equal(images, key === "d" ? 2 : 1);
        await p.waitForFunction(() =>
          [...document.images].every((i) => i.complete && i.naturalWidth),
        );
        assert.ok(
          await p.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth + 1,
          ),
          engine + " layout " + width,
        );
      }
    }
    const title = p.locator("#title");
    await p.keyboard.press("ArrowRight");
    const r40 = (await p.locator(".identity").innerText()).includes("R40");
    assert.match(await title.textContent(), r40 ? /跨流程返回/ : /行距/);
    if (r40) {
      await p.getByRole("button", {name:"流程实拍"}).click();
      assert.match(await title.textContent(), /承诺与预测/);
    }
    await p.getByRole("button", { name: "办理过程" }).click();
    assert.match(await title.textContent(), /联系路径/);
    await p.getByRole("button", { name: "管理细节" }).click();
    assert.match(await title.textContent(), /成员权限/);
    await p.getByRole("button", { name: "专项", exact: true }).click();
    assert.equal(await p.locator('[data-v="0"]').isDisabled(), true);
    await p.locator("#shortcuts").uncheck();
    const keep = await title.textContent();
    await p.keyboard.press("ArrowRight");
    assert.equal(await title.textContent(), keep);
    await p.getByRole("button", { name: "下一张" }).click();
    assert.notEqual(await title.textContent(), keep);
    assert.deepEqual(faults, []);
    console.log(engine, JSON.stringify(count), "offline navigation passed");
  } finally {
    await browser.close();
  }
}
