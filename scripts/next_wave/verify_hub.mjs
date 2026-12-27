import { createRequire } from "node:module";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { readFile } from "node:fs/promises";
import { createInterface } from "node:readline";
import path from "node:path";
import assert from "node:assert/strict";

const { chromium, webkit } = createRequire(import.meta.url)(
  process.env.R26_PLAYWRIGHT || "playwright",
);
async function trial(browser, name, width, url) {
  const mobile = width === 320;
  const p = await browser.newPage({
    viewport: { width, height: mobile ? 568 : 900 },
    colorScheme: mobile ? "dark" : "light",
    hasTouch: mobile,
    acceptDownloads: true,
  });
  p.setDefaultTimeout(20000);
  const issues = [];
  p.on("pageerror", (e) => issues.push(e.message));
  p.on("request", (r) => {
    if (!r.url().startsWith(url) && !r.url().startsWith("blob:" + url))
      issues.push("external");
  });
  const $ = (s) => p.locator(s);
  const done = async () => {
    try {
      await $("#save:enabled").waitFor();
    } catch (err) {
      console.error(
        name,
        width,
        await $("#title").textContent(),
        await $("#failure").textContent(),
        await $("#message").textContent(),
        issues,
      );
      throw err;
    }
  };
  const open = async (key) => {
    if (mobile) await $("#choose").click();
    await $(
      (mobile ? "#options" : "#menu") + ' button[data-key="' + key + '"]',
    ).click();
    await $(`#menu button[data-key="${key}"][aria-current]`).waitFor({
      state: "attached",
    });
  };
  const shot = async (key) => {
    if (process.env.HUB_SHOTS) {
      await p.mouse.move(1, 1);
      await p.screenshot({
        animations: "disabled",
        path: path.join(
          process.env.HUB_SHOTS,
          name + "-" + width + "-" + key + ".png",
        ),
      });
    }
  };
  const fit = async (key) => {
    assert.equal(
      await p.evaluate(() => document.documentElement.scrollWidth - innerWidth),
      0,
      key,
    );
  };
  await p.goto(url);
  await done();
  const keys = await $("#menu button").evaluateAll((buttons) =>
    buttons.map((b) => b.dataset.key),
  );
  assert.equal(keys.length, 11);
  for (const key of keys) {
    await open(key);
    await done();
    assert.ok((await $("#message").innerText()).trim().length > 3, key);
    assert.ok((await $("#output").innerText()).trim().length > 3, key);
    await fit(key);
    if (mobile) {
      await $("#peek").tap();
      assert.equal(await p.evaluate(() => document.activeElement.id), "result");
      await fit(key);
    }
    await shot(key);
    if (mobile) await $("#return").tap();
  }
  // Recalculation and partial edits can never share stale results.
  await open("quote");
  await done();
  const subtotal = p.getByLabel("小计", { exact: true }).first();
  await $(".edit-line").last().click();
  assert.equal(await p.evaluate(() => document.activeElement.value), "110.00");
  await $(".edit-line").first().click();
  assert.equal(await p.evaluate(() => document.activeElement.value), "30.00");
  await subtotal.fill("30.01");
  assert.ok(await $("#save").isDisabled());
  assert.equal(await $("#output").innerText(), "");
  await open("partner");
  await done();
  await open("quote");
  assert.equal(await subtotal.inputValue(), "30.01");
  assert.ok(await $("#save").isDisabled());
  await $("#run").click();
  await done();
  assert.match(await $("#message").innerText(), /143.01/);
  await shot("quote-fixed");
  const d = p.waitForEvent("download");
  await $("#save").click();
  const download = await d;
  const receipt = JSON.parse(await readFile(await download.path(), "utf8"));
  assert.equal(receipt.approval, false);
  assert.equal(receipt.synthetic, true);
  assert.equal(receipt.scene, "quote");
  assert.ok(!("data" in receipt));
  await $("#back").click();
  await done();
  assert.equal(await subtotal.inputValue(), "30.00");
  await subtotal.fill("12.33");
  await $("#reset").click();
  await done();
  assert.equal(await subtotal.inputValue(), "30.00");
  await $("#back").click();
  await done();
  assert.equal(await subtotal.inputValue(), "12.33");
  await $("#reset").click();
  await done();
  // A stale reply must not re-enable download or overwrite a newer task.
  let release;
  const blocked = new Promise((r) => {
    release = r;
  });
  let notify;
  const started = new Promise((r) => {
    notify = r;
  });
  await p.route(
    "**/review",
    async (r) => {
      notify();
      await blocked;
      await r.fulfill({
        status: 200,
        json: { headline: "stale", columns: ["X"], rows: [[0]], notes: [] },
      });
    },
    { times: 1 },
  );
  await $("#run").click();
  await started;
  await subtotal.fill("30.03");
  release();
  await p.waitForLoadState("networkidle");
  assert.ok(await $("#save").isDisabled());
  assert.doesNotMatch(await $("#message").innerText(), /stale/);
  await p.route("**/review", (r) => r.fulfill({ status: 422, json: {} }), {
    times: 1,
  });
  await $("#run").click();
  await p.getByText(/无法核对/).waitFor();
  assert.equal(await subtotal.inputValue(), "30.03");
  assert.ok(await $("#save").isDisabled());
  await $("#run").click();
  await done();
  await open("handoff");
  await done();
  const add = $(".add button").last();
  await add.evaluate((el) => {
    for (let n = el; n; n = n.parentElement)
      if (n.tagName === "DETAILS") n.open = true;
  });
  await add.click();
  await $("#run").click();
  await done();
  assert.match(await $("#output").innerText(), /已收回/);
  await open("forecast");
  await done();
  const result = $("#fields label")
    .filter({ hasText: /^结果签约/ })
    .locator("select")
    .first();
  await result.selectOption("未决");
  await $("#run").click();
  await done();
  await fit("forecast");
  await p.reload();
  await done();
  await open("quote");
  await done();
  assert.equal(await subtotal.inputValue(), "30.00");
  assert.deepEqual(issues, []);
  console.log(
    name,
    width,
    keys.length,
    "scenes, calculation, download, undo, reset, stale, retry, reclaim, forecast, reload OK",
  );
  await p.close();
}
const child = spawn(
  process.env.HUB_PYTHON || "backend/.venv311/bin/python",
  ["-B", path.join(import.meta.dirname, "review_hub.py")],
  { stdio: ["ignore", "pipe", "inherit"] },
);
const lines = createInterface({ input: child.stdout });
try {
  const { value: url } = await lines[Symbol.asyncIterator]().next();
  assert.match(url, /^http:\/\/127\.0\.0\.1:\d+\/$/);
  for (const [name, engine] of Object.entries({ chromium, webkit })) {
    const b = await engine.launch({ headless: true });
    try {
      for (const w of [1440, 320]) await trial(b, name, w, url);
    } finally {
      await b.close();
    }
  }
} finally {
  lines.close();
  if (child.exitCode === null && child.signalCode === null) {
    const stop = once(child, "exit");
    child.kill("SIGINT");
    await stop;
  }
}
