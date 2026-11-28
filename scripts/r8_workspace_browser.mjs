import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";
import { seedUxCase } from "./r7_ux_fixture.mjs";

const domains = {
  radar: [
    37,
    39,
    async () => (await import("./r8_radar_browser.mjs")).verifyRadar,
  ],
  revenue: [
    40,
    42,
    async () => (await import("./r8_revenue_browser.mjs")).verifyRevenue,
  ],
  materials: [
    43,
    44,
    async () => (await import("./r8_materials_browser.mjs")).verifyMaterials,
  ],
  portfolio: [
    45,
    46,
    async () => (await import("./r8_portfolio_browser.mjs")).verifyPortfolio,
  ],
};
export async function verifyR8(context) {
  const { page, fixture, web, api, production } = context;
  for (const origin of [web, api])
    assert.equal(new URL(origin).hostname, "127.0.0.1");
  assert.equal(fixture.synthetic, true);
  const only = process.env.R8_DOMAIN;
  if (only)
    assert.ok(
      ["cross", "layout"].includes(only) || Object.hasOwn(domains, only),
      "Unknown R8 domain",
    );
  const data = await seedUxCase(api, fixture);
  const folder = process.env.R8_BROWSER_SCREENSHOTS;
  if (folder) await fs.mkdir(folder, { recursive: true });
  const save = async (name) => {
    if (!folder) return;
    assert.match(name, /^[a-z0-9-]+$/);
    await page.screenshot({ path: path.join(folder, name + ".png") });
  };
  let stableNavigation;
  if (context.stableR8) {
    const { verifyStableNavigation } =
      await import("./r8_stable_navigation.mjs");
    stableNavigation = await verifyStableNavigation(context);
  }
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
  let layout;
  if (only === "layout") {
    const { verifyR8Layout } = await import("./r8_layout_browser.mjs");
    layout = await verifyR8Layout({ ...context, data, save });
  }
  let crossDomain;
  if (!only || only === "cross") {
    const { verifyCrossDomain } = await import("./r8_cross_domain_browser.mjs");
    crossDomain = await verifyCrossDomain({ ...context, data, save });
  }
  const milestone = await page.$eval(
    ".commercial-shell",
    (el) => el.dataset.commercialMilestone,
  );
  assert.match(milestone, /^2\.\d+$/);
  assert.ok(Number(milestone.split(".")[1]) >= 46);
  const workbench = await page.$eval(
    ".commercial-shell",
    (el) => el.dataset.workbench,
  );
  assert.equal(workbench, context.stableR8 ? "2.36.1" : "2.36.2");
  return {
    verified_at: new Date().toISOString(),
    milestone,
    workbench,
    stable_navigation: stableNavigation,
    scope: only || "all",
    build: production ? "production" : "development",
    environment: "authenticated loopback, disposable SQLite, headless Chrome",
    checks,
    cross_domain: crossDomain,
    layout,
  };
}
