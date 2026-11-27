// Headless visual/interaction verification. The preview must issue no API/external requests.
import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";
import puppeteer from "puppeteer-core";

const base = process.env.COMMERCIAL_PREVIEW_URL ?? "http://127.0.0.1:3015";
const destination = process.env.COMMERCIAL_PREVIEW_OUTPUT;
assert(destination, "Select a local artifact output directory");
assert(["127.0.0.1", "localhost"].includes(new URL(base).hostname), "Loopback preview only");
await fs.mkdir(destination, { recursive: true });
const browser = await puppeteer.launch({ executablePath: process.env.CHROME_PATH ?? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", headless: true });
const page = await browser.newPage();
page.setDefaultTimeout(20000);
const errors = [], forbidden = [], screenshots = [];
page.on("pageerror", error => errors.push(String(error)));
await page.setRequestInterception(true);
page.on("request", request => {
  const url = new URL(request.url());
  if ((url.protocol === "data:" || url.protocol === "blob:") || (url.origin === new URL(base).origin && !url.pathname.startsWith("/api/"))) request.continue();
  else { forbidden.push(request.url()); request.abort(); }
});
const click = async (label) => {
  await page.waitForFunction(text => [...document.querySelectorAll("button")].some(node => node.textContent.trim() === text && !node.disabled && node.getClientRects().length), {}, label);
  await page.evaluate(text => [...document.querySelectorAll("button")].find(node => node.textContent.trim() === text && !node.disabled && node.getClientRects().length).click(), label);
};
const waitText = text => page.waitForFunction(value => document.body.innerText.includes(value), {}, text);
async function capture(name) {
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: path.join(destination, name), fullPage: true });
  const sizing = await page.evaluate(() => ({ width: window.innerWidth, scrollWidth: document.documentElement.scrollWidth, height: document.documentElement.scrollHeight }));
  assert(sizing.scrollWidth <= sizing.width + 1, name + " has horizontal overflow");
  screenshots.push({ name, ...sizing });
}
try {
  await page.setViewport({ width: 1440, height: 1000, deviceScaleFactor: 1 });
  await page.goto(base + "/commercial/preview", { waitUntil: "networkidle0" });
  await waitText("澄川制造 · 质量知识服务");
  await capture("01-today-desktop.png");
  await click("情报雷达"); await page.waitForSelector("blockquote");
  await capture("02-radar-desktop.png");
  await click("今日工作"); await click("澄川制造 · 质量知识服务");
  await waitText("业务诊断与路线比较"); await waitText("检索增强问答");
  await capture("03-opportunity-desktop.png");
  await click("草稿与审阅"); await waitText("澄川制造");
  await capture("04-review-desktop.png");
  await click("上下文与经验"); await waitText("上下文");
  await capture("05-memory-desktop.png");
  await page.setViewport({ width: 390, height: 844, deviceScaleFactor: 1 });
  await page.reload({ waitUntil: "networkidle0" }); await waitText("澄川制造 · 质量知识服务");
  await capture("06-today-mobile.png");
  const toggle = await page.$('button[aria-label="展开工作台导航"]'); assert(toggle);
  await toggle.click();
  await page.waitForFunction(() => document.querySelector("#commercial-navigation")?.contains(document.activeElement));
  assert.equal(await page.$eval('button[aria-controls="commercial-navigation"]', node => node.getAttribute("aria-expanded")), "true");
  assert.equal(await page.$eval(".cu-main", node => node.inert), true);
  assert.equal(await page.$eval(".cu-preview-bar", node => node.inert), true);
  const focusDrawerBoundary = async (last = false) => page.evaluate(last => {
    const drawer = document.querySelector("#commercial-navigation");
    const elements = [...drawer.querySelectorAll('a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]')].filter(node => node.tabIndex >= 0 && node.getClientRects().length);
    elements[last ? elements.length - 1 : 0].focus();
  }, last);
  const boundaryFocused = async (last = false) => page.evaluate(last => {
    const elements = [...document.querySelector("#commercial-navigation").querySelectorAll('a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]')].filter(node => node.tabIndex >= 0 && node.getClientRects().length);
    return document.activeElement === elements[last ? elements.length - 1 : 0];
  }, last);
  await focusDrawerBoundary(true); await page.keyboard.press("Tab");
  assert.equal(await boundaryFocused(false), true, "Tab must wrap to the first drawer control");
  await page.keyboard.down("Shift"); await page.keyboard.press("Tab"); await page.keyboard.up("Shift");
  assert.equal(await boundaryFocused(true), true, "Shift+Tab must wrap to the final drawer control");
  await page.keyboard.press("Escape");
  await page.waitForFunction(() => document.activeElement === document.querySelector('button[aria-controls="commercial-navigation"]'));
  assert.equal(await page.$eval('button[aria-controls="commercial-navigation"]', node => node.getAttribute("aria-expanded")), "false");
  assert.equal(await page.$eval(".cu-main", node => node.inert), false);
  await toggle.click();
  await page.waitForFunction(() => document.querySelector(".cu-main")?.inert === true);
  await page.setViewport({ width: 1440, height: 1000, deviceScaleFactor: 1 });
  await page.waitForFunction(() => document.querySelector(".cu-main")?.inert === false);
  assert.equal(await page.$eval(".cu-preview-bar", node => node.inert), false, "Desktop content must not stay inert after resizing");
  await page.setViewport({ width: 390, height: 844, deviceScaleFactor: 1 });
  await page.waitForFunction(() => document.querySelector(".cu-main")?.inert === true);
  await click("情报雷达"); await page.waitForSelector("blockquote");
  await capture("07-radar-mobile.png");
  assert.deepEqual(errors, [], "page exceptions"); assert.deepEqual(forbidden, [], "preview sent API/external requests");
  const receipt = { status: "passed", date: new Date().toISOString(), synthetic: true, headless: true, desktop_mouse_used: false, api_or_external_requests: forbidden, page_errors: errors, screenshots };
  await fs.writeFile(path.join(destination, "preview-check.json"), JSON.stringify(receipt, null, 2) + "\n");
  console.log(JSON.stringify(receipt));
} catch (error) {
  await page.screenshot({ path: path.join(destination, "failure.png"), fullPage: true });
  throw error;
} finally { await browser.close(); }
