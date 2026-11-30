import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";
import { seedUxCase } from "./r7_ux_fixture.mjs";

const domains = {
  intake: [
    47,
    49,
    async () => (await import("./r9_intake_browser.mjs")).verifyIntake,
  ],
  deal: [
    50,
    52,
    async () => (await import("./r9_deal_browser.mjs")).verifyDeal,
  ],
  delivery: [
    53,
    55,
    async () => (await import("./r9_delivery_browser.mjs")).verifyDelivery,
  ],
  weekly: [
    56,
    56,
    async () => (await import("./r9_weekly_browser.mjs")).verifyWeekly,
  ],
};
export async function verifyR9(context) {
  const { page, fixture, web, api, production } = context;
  for (const origin of [web, api])
    assert.equal(new URL(origin).hostname, "127.0.0.1");
  assert.equal(fixture.synthetic, true);
  const only = process.env.R9_DOMAIN;
  if (only) assert.ok(Object.hasOwn(domains, only), "Unknown R9 domain");
  const data = await seedUxCase(api, fixture);
  const folder = process.env.R9_BROWSER_SCREENSHOTS;
  if (folder) await fs.mkdir(folder, { recursive: true });
  const save = async (name) => {
    if (!folder) return;
    assert.match(name, /^[a-z0-9-]+$/);
    await page.screenshot({ path: path.join(folder, name + ".png") });
  };
  const checks = {};
  for (const [name, [first, last, load]] of Object.entries(domains)) {
    if (only && only !== name) continue;
    const verify = await load();
    const results = await verify({ ...context, data, save });
    const expected = [];
    for (let n = first; n <= last; n++)
      expected.push("2." + n + ".1", "2." + n + ".2");
    assert.deepEqual(Object.keys(results).sort(), expected);
    for (const key of expected) {
      assert.ok(
        results[key] && Object.keys(results[key]).length,
        "Missing result for " + key,
      );
      checks[key] = results[key];
    }
    console.log("Verified", name, expected.join(", "));
  }
  if (!only) assert.equal(Object.keys(checks).length, 20);
  const milestone = await page.$eval(
    ".commercial-shell",
    (el) => el.dataset.commercialMilestone,
  );
  assert.ok(/^2\.\d+$/.test(milestone) && Number(milestone.split(".")[1]) >= 56, "R9 business flows require at least milestone 2.56");
  const workbench = await page.$eval(
    ".commercial-shell",
    (el) => el.dataset.workbench,
  );
  assert.equal(workbench, context.stableR8 ? "2.36.1" : "2.36.2");
  return {
    verified_at: new Date().toISOString(),
    milestone,
    workbench,
    scope: only || "all",
    build: production ? "production" : "development",
    environment: "authenticated loopback, disposable SQLite, headless Chrome",
    checks,
  };
}
