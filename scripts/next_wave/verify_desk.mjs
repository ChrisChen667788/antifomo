import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";
import path from "node:path";
import assert from "node:assert/strict";
const { chromium, webkit } = createRequire(import.meta.url)(
  process.env.R26_PLAYWRIGHT || "playwright",
);
const url = pathToFileURL(
  path.join(import.meta.dirname, "review_desk.html"),
).href;
async function trial(b, name, w) {
  const p = await b.newPage({
    viewport: { width: w, height: w === 320 ? 568 : 860 },
    colorScheme: w === 320 ? "dark" : "light",
    hasTouch: w === 320,
  });
  const issues = [];
  p.on("pageerror", (e) => issues.push(e.message));
  p.on("request", (r) => {
    if (!r.url().startsWith("file:")) issues.push("external");
  });
  p.setDefaultTimeout(6500);
  const $ = (x) => p.locator(x);
  await p.goto(url);
  await $("#save").waitFor();
  const shot = async (tag) => {
    if (process.env.DESK_SHOTS)
      await p.screenshot({
        path: path.join(
          process.env.DESK_SHOTS,
          name + "-" + w + "-" + tag + ".png",
        ),
      });
  };
  const widthCheck = async () =>
    assert.equal(
      await p.evaluate(() => document.documentElement.scrollWidth - innerWidth),
      0,
    );
  await widthCheck();
  await shot("open");
  if (w > 1000) {
    await $("#divider").focus();
    await p.keyboard.press("ArrowLeft");
    assert.equal(await $("#divider").getAttribute("aria-valuenow"), "55");
    await p.keyboard.press("Home");
    assert.equal(await $("#divider").getAttribute("aria-valuenow"), "36");

    const delta = await $(".scroll").evaluate((root) => {
      const row = root.querySelector("tbody tr");
      const read = () => [
        row.children[0].getBoundingClientRect().x,
        row.children[1].getBoundingClientRect().x,
      ];
      const a = read();
      root.scrollLeft = 600;
      return [root.scrollLeft, ...read().map((x, i) => x - a[i])];
    });
    console.log("locked columns", delta);
    await $("#reset").click();
    assert.ok(delta[0] > 0 && delta.slice(1).every((n) => Math.abs(n) < 1));
  }
  await $("#language").click();
  await widthCheck();
  const distance = await $("#save").evaluate(
    (e) => e.getBoundingClientRect().bottom + scrollY,
  );
  assert.ok(distance < 568 * 3);
  await shot("english");
  await $("#filter").click();
  await $("#r1").click();
  await $("#note").fill("mine");
  await $("#next").fill("my next");
  await $("#nav button").nth(1).click();
  const nodes = await $(".node").allTextContents();
  await $("#detail .pad button").first().click();
  assert.deepEqual(nodes, await $(".list .node").allTextContents());
  await $("#nav button").nth(2).click();
  await $("#detail button").first().click();
  assert.equal(await p.evaluate(() => document.activeElement.id), "r1");
  await $("#nav button").nth(3).click();
  await $("details").first().locator("summary").click();
  assert.ok(await $("details").first().locator("p").isVisible());
  await $("#nav button").first().click();
  assert.equal(await $("#note").inputValue(), "mine");
  await $("#simulate").click();
  await $("#save").click();
  await $("#merge").waitFor();
  await $("input[name=note][value=local]").check();
  await $("input[name=next][value=other]").check();
  await shot("resolve");
  await $("#compare button").last().click();
  assert.equal(await $("#next").inputValue(), "Attach signatures");
  assert.equal(await $("#note").inputValue(), "mine");
  assert.equal(await p.evaluate(() => document.activeElement.id), "save");
  await $("#nav button").nth(2).click();
  await p.reload();
  assert.equal(await $("#active").textContent(), "Recovery time");
  assert.equal(await $("#filter").getAttribute("aria-pressed"), "true");
  await $("#nav button").first().click();
  assert.equal(await $("#note").inputValue(), "");
  if (w > 1000) await $("#view").click();
  await p.evaluate(() => (document.documentElement.style.fontSize = "200%"));
  await widthCheck();
  await p.evaluate(() =>
    sessionStorage.setItem(
      "af.review.sample/v2",
      JSON.stringify({ revision: "old", selected: 4, only: true }),
    ),
  );
  await p.reload();
  assert.equal(await $("#active").textContent(), "接口响应时间");
  assert.deepEqual(issues, []);
  console.log(name, w, "english task bottom", distance, "pass");
  await p.close();
}
(async () => {
  for (const [name, driver] of Object.entries({ chromium, webkit })) {
    const executablePath =
      name === "chromium"
        ? process.env.R26_CHROME ||
          (process.platform === "darwin"
            ? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
            : undefined)
        : undefined;
    const b = await driver.launch({ headless: true, executablePath });
    try {
      for (const w of [1440, 320]) await trial(b, name, w);
    } finally {
      await b.close();
    }
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
