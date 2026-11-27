// Run against a local frontend. No backend, credentials or desktop session needed.
import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import { dirname } from "node:path";
import puppeteer from "puppeteer-core";

const base = new URL(process.env.COMMERCIAL_THEME_URL || "http://127.0.0.1:3048");
assert(["localhost", "127.0.0.1"].includes(base.hostname));
const output = process.env.COMMERCIAL_THEME_RECEIPT;
const browser = await puppeteer.launch({
  executablePath: process.env.CHROME_PATH || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  headless: true,
});
const routes = ["/commercial", "/commercial/preview", "/commercial/preview/r4", "/commercial/preview/r5"];
const checks = [];
try {
  const page = await browser.newPage();
  await page.setRequestInterception(true);
  page.on("request", request => {
    const url = new URL(request.url());
    if (url.origin === base.origin && !url.pathname.startsWith("/api/")) request.continue();
    else request.abort();
  });
  const setSystem = value => page.emulateMediaFeatures([{ name: "prefers-color-scheme", value }]);
  const snapshot = async (mode, theme) => {
    await page.waitForFunction((mode, theme) => {
      const data = document.documentElement.dataset;
      return data.afTheme === theme && data.afThemeMode === mode;
    }, {}, mode, theme);
    await page.waitForSelector(".r4-card, .cu-stat, .cu-login .cu-field");
    return page.evaluate(() => {
      const shell = document.querySelector(".r4-app, .commercial-shell");
      const panel = document.querySelector(".r4-card, .cu-stat, .cu-login .cu-field");
      return {
        page: getComputedStyle(shell).backgroundColor,
        surface: getComputedStyle(panel).backgroundColor,
        text: getComputedStyle(shell).color,
        scheme: getComputedStyle(shell).colorScheme,
      };
    });
  };
  const setPreference = async mode => {
    await page.evaluate(mode => localStorage.setItem("anti_fomo_app_preferences_v1", JSON.stringify({ themeMode: mode })), mode);
    await page.reload({ waitUntil: "networkidle2" });
  };
  for (const route of routes) {
    await setSystem("light");
    const response = await page.goto(new URL(route, base).href, { waitUntil: "networkidle2" });
    assert.equal(response.status(), 200, route);
    const light = await snapshot("system", "light");
    await setSystem("dark");
    const dark = await snapshot("system", "dark");
    assert.equal(light.scheme, "light");
    assert.equal(dark.scheme, "dark");
    for (const key of ["page", "surface", "text"]) assert.notEqual(light[key], dark[key], route + " " + key);

    // Exercise both persisted overrides under the opposite simulated OS scheme.
    await setPreference("light");
    assert.deepEqual(await snapshot("light", "light"), light);
    await setSystem("light");
    await setPreference("dark");
    assert.deepEqual(await snapshot("dark", "dark"), dark);
    await page.evaluate(() => localStorage.removeItem("anti_fomo_app_preferences_v1"));
    checks.push({ route, light, dark, explicitLightPassed: true, explicitDarkPassed: true });
  }
  if (output) {
    await mkdir(dirname(output), { recursive: true });
    await writeFile(output, JSON.stringify({ status: "passed", checkedAt: new Date().toISOString(), checks }, null, 2) + "\n");
  }
  console.log("Theme checks passed for", checks.length, "routes");
} finally {
  await browser.close();
}
