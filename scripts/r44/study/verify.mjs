// Only practice data is recorded, in a fresh browser with no product session.
import { createRequire } from "node:module";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
const pw = createRequire(import.meta.url)(
  process.env.R26_PLAYWRIGHT || "playwright",
);
const url = new URL("index.html", import.meta.url).href;
for (const engine of ["chromium", "webkit"]) {
  const browser = await pw[engine].launch({ headless: true });
  try {
    const page = await browser.newPage({
      viewport: { width: 390, height: 844 },
      acceptDownloads: true,
    });
    const faults = [];
    page.on("pageerror", (e) => faults.push(e.message));
    page.on("request", (r) => {
      if (!r.url().startsWith("file:") && !r.url().startsWith("blob:"))
        faults.push("network");
    });
    await page.route(/^https?:/, (r) => r.abort());
    page.setDefaultTimeout(5000);
    // Controlled elapsed time on this observer page only.
    await page.addInitScript(() => {
      let now = 0;
      Object.defineProperty(performance, "now", { value: () => now });
      window.advance = (ms) => {
        now += ms;
      };
    });
    await page.goto(url);
    const click = (id) => page.locator("#" + id).click();
    const enabled = (id) => page.locator("#" + id).isEnabled();
    const val = (id) => page.locator("#" + id).innerText();
    const choose = (id, value) => page.locator("#" + id).selectOption(value);
    const inside = async () =>
      assert.ok(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
        "page width",
      );
    const step = (ms) => page.evaluate((n) => window.advance(n), ms);
    await choose("mode", "observed");
    assert.equal(await enabled("enroll"), false);
    assert.equal(await enabled("save"), false);
    await choose("mode", "practice");
    for (const width of [1440, 390, 320]) {
      await page.setViewportSize({ width, height: 844 });
      await page.emulateMedia({
        colorScheme: width === 390 ? "dark" : "light",
      });
      await inside();
    }
    await page.evaluate(() => {
      document.documentElement.style.fontSize = "200%";
    });
    await inside();
    await page.setViewportSize({ width: 390, height: 844 });
    const sample = async (kind, ms) => {
      await click("start");
      await step(ms);
      if (kind === "help") await click("help");
      if (kind === "error") {
        await click("wrong");
        await click("help");
        await click("undo");
      }
      await inside();
      if (kind === "timeout")
        await page.locator("#review").waitFor({ state: "visible" });
      else await click(kind === "abandon" ? "abandon" : "stop");
      if (kind !== "abandon" && kind !== "timeout") {
        const checks = page.locator("#checks input");
        await checks.first().check();
        if (kind !== "incomplete") await checks.last().check();
      }
      assert.equal(await enabled("record"), false);
      await click("confirm");
      await click("record");
    };
    for (let j = 0; j < 4; j++) {
      await click("enroll");
      assert.equal(await enabled("mode"), false);
      assert.equal(await enabled("save"), false);
      await sample(
        ["error", "help", "abandon", "timeout"][j],
        j === 3 ? 300002 : 62000,
      );
      assert.match(await val("title"), /第 2 题/);
      await sample(j === 2 ? "incomplete" : "ok", 46000);
      await inside();
    }
    for (const role of ["售前", "交付", "服务"]) {
      await choose("role", role);
      await click("enroll");
      assert.match(await val("info"), new RegExp(role));
      await sample("ok", 43000);
      page.once("dialog", (d) => d.accept());
      await click("skip");
    }
    const downloaded = page.waitForEvent("download");
    await click("save");
    const file = await downloaded;
    assert.match(file.suggestedFilename(), /practice-7/);
    const data = JSON.parse(await readFile(await file.path(), "utf8"));
    assert.equal(data.mode, "practice");
    assert.equal(data.rows.length, 7);
    assert.equal(data.summary.length, 4);
    assert.deepEqual(
      data.rows
        .slice(0, 4)
        .map((p) => p.version + p.order)
        .sort(),
      ["R40AB", "R40BA", "R44AB", "R44BA"],
    );
    assert.ok(
      data.rows
        .slice(0, 4)
        .every((p) => p.rounds.map((r) => r.task).join("") === p.order),
    );
    const [a, b, c, d, e] = data.rows;
    assert.ok(
      a.rounds[0].independent &&
        a.rounds[0].errors === 1 &&
        a.rounds[0].help === 0,
    );
    assert.ok(!b.rounds[0].independent && b.rounds[0].verified);
    assert.equal(c.rounds[0].reason, "abandoned");
    assert.ok(!c.rounds[1].verified);
    assert.equal(d.rounds[0].reason, "timeout");
    assert.equal(d.rounds[0].ms, 300000);
    assert.equal(data.summary[0][a.version].medianSecondMinusFirstMs, -16000);
    const { R40, R44 } = data.summary[0];
    assert.equal(R40.bothAttempted + R44.bothAttempted, 4);
    assert.equal(R40.gained + R44.gained, 2);
    assert.equal(R40.lost + R44.lost, 0);
    assert.equal(data.summary[0].incompleteBlock, false);
    assert.equal(data.summary[1][e.version].rounds[1].missing, 1);
    assert.equal(
      data.summary[1][e.version].rounds[1].medianIndependentMs,
      null,
    );
    assert.equal(data.summary[1][e.version].withdrawn, 1);
    assert.equal(data.summary[1].incompleteBlock, true);
    assert.ok(!JSON.stringify(data).includes("工单"));
    page.once("dialog", (d) => d.accept());
    await click("reset");
    assert.equal(await enabled("save"), false);
    assert.equal(await enabled("mode"), true);
    assert.deepEqual(faults, []);
    console.log(
      engine,
      "offline practice, allocation, timer, outcomes, export, privacy and reflow passed",
    );
  } finally {
    await browser.close();
  }
}
