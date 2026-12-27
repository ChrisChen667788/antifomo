// Only the isolated synthetic deal loaded by r26/session.mjs. Resize the same
// document so the narrow viewport exercises a live desktop layout preference.
import assert from "node:assert/strict";
import { mkdirSync, writeFileSync } from "node:fs";
import { launch, open } from "../r26/session.mjs";

const report = { version: "R46", runs: [] };
const desktop = { width: 1920, height: 1000 };
const phone = { width: 320, height: 844 };
mkdirSync("layout", { recursive: true });

async function run(browser, engine, en) {
  const key = engine + (en ? "-en" : "-zh");
  const row = {
    engine,
    en,
    dark: en,
    ok: false,
    writes: 0,
    states: [],
    shots: [],
  };
  report.runs.push(row);
  const { p, ctx, faults } = await open(browser, "admin", {
    ...desktop,
    en,
    dark: en,
  });
  p.setDefaultTimeout(10000);
  const picker = p.locator(
    '.r23-time select[aria-label="' +
      (en ? "Project layout" : "项目布局") +
      '"]',
  );
  const reset = p.getByRole("button", {
    name: en ? "Restore standard layout" : "恢复标准布局",
    exact: true,
  });
  const rail = p.locator("#r21-queue");
  const toggle = p.locator(".r23-rail-toggle");
  const grip = p.locator('[role="separator"][aria-controls="r21-queue"]');
  const filter = rail.locator('input[type="search"]');
  const current = rail.locator('nav [aria-current="page"] b');

  async function shot(name) {
    const path = "layout/" + key + "-" + name + ".png";
    await p.screenshot({ path, animations: "disabled" });
    row.shots.push(path);
  }

  async function inspect(label, layout, queueWidth, viewport = desktop) {
    await p.waitForSelector('main[data-project-layout="' + layout + '"]');
    await p.evaluate(() => {
      window.scrollTo(0, 0);
      return new Promise((done) =>
        requestAnimationFrame(() => requestAnimationFrame(() => done())),
      );
    });
    const size = await p.evaluate(() => {
      const main = document
        .querySelector("#collaboration-main")
        .getBoundingClientRect();
      const queue = document
        .querySelector("#r21-queue")
        .getBoundingClientRect();
      return {
        viewport: innerWidth,
        main: Math.round(main.width),
        centreError:
          Math.abs(
            main.left + main.right - document.documentElement.clientWidth,
          ) / 2,
        queue: Math.round(queue.width),
        overflow:
          document.documentElement.scrollWidth -
          document.documentElement.clientWidth,
      };
    });
    const state = { label, layout, ...size, picker: await picker.isVisible() };
    row.states.push(state);
    assert.equal(size.viewport, viewport.width);
    assert.ok(size.overflow <= 1, JSON.stringify(state));
    assert.equal(state.picker, viewport === desktop);
    assert.equal(await picker.inputValue(), layout);
    assert.equal(size.queue, queueWidth);
    assert.equal(await grip.isVisible(), queueWidth > 0);
    if (!queueWidth) assert.ok(size.centreError <= 1);
    return size.main;
  }

  try {
    await p.route("**/*", (route) => {
      if (["GET", "HEAD", "OPTIONS"].includes(route.request().method()))
        return route.fallback();
      row.writes++;
      return route.abort();
    });
    await p.locator("[data-reading-switch]").waitFor();
    await picker.waitFor();
    const title = (await current.innerText()).trim();
    assert.ok(title.length > 0);
    await filter.fill(title);
    await grip.press("ArrowRight");
    const width = Number(await grip.getAttribute("aria-valuenow"));
    assert.ok(width > 0);
    await picker.focus();
    const baseline = await inspect("initial", "standard", width);
    await shot("standard");

    await picker.selectOption("reading");
    const reading = await inspect("focus", "reading", 0);
    assert.ok(reading > 600 && reading < baseline);
    await shot("reading");

    await p.setViewportSize(phone);
    await inspect("narrow", "reading", 0, phone);
    assert.equal(await reset.isVisible(), false);
    assert.ok(await p.locator(".r21-mobile").isVisible());
    await shot("narrow");
    await p.setViewportSize(desktop);
    assert.equal(await inspect("resized", "reading", 0), reading);

    await picker.selectOption("wide");
    const full = await inspect("compare", "wide", 0);
    assert.ok(full > baseline && full >= desktop.width - 24);
    await shot("wide");

    await reset.press("Enter");
    assert.equal(await inspect("restored", "standard", width), baseline);
    row.focusReturned = await picker.evaluate(
      (node) => node === document.activeElement,
    );
    assert.ok(row.focusReturned);
    assert.equal(await toggle.getAttribute("aria-expanded"), "true");
    await toggle.click();
    await picker.selectOption("reading");
    await picker.selectOption("standard");
    await inspect("kept-collapsed", "standard", 0);
    assert.equal(await toggle.getAttribute("aria-expanded"), "false");
    await picker.selectOption("wide");
    await toggle.click();
    assert.equal(await inspect("reopened", "standard", width), baseline);
    assert.equal(await filter.inputValue(), title);
    assert.equal((await current.innerText()).trim(), title);
    row.filterRetained = true;
    assert.equal(row.writes, 0);
    assert.deepEqual(faults, []);
    row.ok = true;
    console.log(
      key,
      "standard/reading/wide",
      baseline,
      reading,
      full,
      "rail",
      width,
    );
  } catch (error) {
    row.error = error.message.slice(0, 240);
    console.error("layout failed", key, row.error);
    await shot("failure").catch(() => {});
  } finally {
    await ctx.close();
    writeFileSync("layout/checks.json", JSON.stringify(report, null, 2) + "\n");
  }
}

for (const engine of ["chromium", "webkit"]) {
  const browser = await launch(engine);
  try {
    for (const en of [false, true]) await run(browser, engine, en);
  } finally {
    await browser.close();
  }
}
assert.ok(report.runs.length === 4 && report.runs.every((row) => row.ok));
