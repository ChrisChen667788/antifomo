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
      ["R44AB", "R44BA", "R48AB", "R48BA"],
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
    const { R48, R44 } = data.summary[0];
    assert.equal(R48.bothAttempted + R44.bothAttempted, 4);
    assert.equal(R48.gained + R44.gained, 2);
    assert.equal(R48.lost + R44.lost, 0);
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
    assert.equal(data.schema, "af-study-2");
    assert.equal(data.pair, "R44-R48");
    assert.equal(new Set(data.rows.map((x) => x.id)).size, 7);
    assert.equal(data.summary[0][a.version].rounds[0].errorRate, 0.5);
    assert.equal(data.summary[0][a.version].rounds[0].independentRate, 0.5);
    assert.equal(
      data.summary[0].change.rounds[0].errorRate,
      a.version === "R48" ? 0.5 : -0.5,
    );
    assert.equal(data.summary[0].change.pairedMedianChangeMs, null);
    assert.equal(data.summary[1][e.version].rounds[1].independentRate, null);
    const merge = async (...datasets) => {
      await page.locator("#files").setInputFiles(
        datasets.map((x, i) => ({
          name: "fixture" + i + ".json",
          mimeType: "application/json",
          buffer: Buffer.isBuffer(x) ? x : Buffer.from(JSON.stringify(x)),
        })),
      );
      await page.waitForFunction(
        () => !document.getElementById("load").disabled,
      );
      return val("notice");
    };
    const clear = async () => {
      page.once("dialog", (d) => d.accept());
      await click("reset");
    };
    const exportBatch = async () => {
      const promise = page.waitForEvent("download");
      await click("save");
      const result = await promise;
      return JSON.parse(await readFile(await result.path(), "utf8"));
    };
    await page.reload();
    for (const [key, different, original] of [
      ["mode", "observed", "practice"],
      ["pair", "R40-R44", "R44-R48"],
      ["locale", "en", "zh"],
      ["device", "phone", "desktop"],
    ]) {
      await choose(key, different);
      assert.match(await merge(data), /不匹配/);
      assert.equal(await enabled("save"), false);
      await choose(key, original);
    }
    const corruptions = [
      (x) => {
        x.rows[0].name = "<b>private</b>";
      },
      (x) => {
        x.rows[0].rounds[0].independent = false;
      },
      (x) => {
        x.rows[0].rounds[0].errors = -1;
      },
      (x) => {
        x.rows[0].rounds[0].ms = 300000;
      },
      (x) => {
        x.rows[0].rounds[0].task = x.rows[0].order[1];
      },
      (x) => {
        x.rows[0].role = "__proto__";
      },
      (x) => {
        x.rows[1].id = x.rows[0].id;
      },
      (x) => {
        x.rows[1].id = x.rows[1].id.replace("practice", "observed");
      },
      (x) => {
        x.summary[0].R48.assigned = 900;
      },
      (x) => {
        x.schema = "af-study-1";
      },
    ];
    for (const alter of corruptions) {
      const corrupt = structuredClone(data);
      alter(corrupt);
      assert.match(await merge(data, corrupt), /未合并/);
      assert.equal(await enabled("save"), false);
      assert.doesNotMatch(await val("notice"), /private/);
    }
    assert.match(await merge(Buffer.from("{")), /无法读取/);
    assert.match(await merge(Buffer.alloc(1024 * 1024 + 1)), /MiB/);
    await choose("role", "销售");
    await choose("level", "熟手");
    await click("enroll");
    await sample("ok", 61000);
    await sample("ok", 41000);
    const single = await exportBatch();
    assert.equal(single.rows[0].code, "P001");
    assert.match(
      await merge(data, data),
      /新增 7 场，跳过 7 场重复记录。共 8 场/,
    );
    assert.equal(await enabled("pair"), false);
    assert.equal(await enabled("mode"), false);
    assert.match(await merge(data), /新增 0 场/);
    const conflict = structuredClone(data);
    conflict.rows[0].rounds[0].errors = 5; // count changes, per-person rate doesn't
    assert.match(await merge(conflict), /同一场次有不同记录/);
    const cumulative = await exportBatch();
    assert.equal(cumulative.rows.length, 8);
    assert.equal(cumulative.summary.length, 5);
    assert.equal(cumulative.rows[1].id, data.rows[0].id);
    assert.equal(cumulative.rows[1].code, "P002");
    assert.deepEqual(cumulative.summary.slice(1), data.summary);
    await page.setViewportSize({ width: 320, height: 568 });
    await inside();
    await clear();
    assert.match(await merge(data, single, cumulative), /新增 8 场，跳过 8 场/);
    await choose("role", "销售");
    await choose("level", "熟手");
    for (let i = 0; i < 3; i++) {
      await click("enroll");
      page.once("dialog", (d) => d.accept());
      await click("skip");
    }
    const balanced = await exportBatch();
    const experienced = balanced.summary.find((s) => s.name === "销售 · 熟手");
    assert.equal(experienced.incompleteBlock, false);
    assert.equal(
      experienced[single.rows[0].version].rounds[0].independentLowerBound,
      0.5,
    );
    await clear();
    await choose("pair", "R40-R44");
    await choose("locale", "en");
    await choose("device", "phone");
    await click("enroll");
    assert.match(await val("title"), /R4[04]/);
    assert.match(await val("task"), /^Who can introduce/);
    assert.equal(await page.locator("#task").getAttribute("lang"), "en");
    page.once("dialog", (d) => d.accept());
    await click("skip");
    const legacy = await exportBatch();
    assert.equal(legacy.pair, "R40-R44");
    assert.equal(legacy.locale, "en");
    assert.equal(legacy.device, "phone");
    assert.match(await merge(legacy), /新增 0 场/);
    assert.equal(
      await page.evaluate(() => localStorage.length + sessionStorage.length),
      0,
    );
    await clear();
    assert.deepEqual(faults, []);
    console.log(
      engine,
      "offline practice, allocation, timer, outcomes, export, privacy, reflow, cross-session merge, rejection, replay, stratified metrics and legacy pairs passed",
    );
  } finally {
    await browser.close();
  }
}
