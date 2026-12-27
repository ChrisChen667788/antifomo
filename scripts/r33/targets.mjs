// Run inside a disposable R26 fixture. Reports only control identifiers and
// geometry. No screenshot, input value or account ID is written to the report.
import assert from "node:assert/strict";
import { writeFileSync } from "node:fs";
import { api, launch, open } from "../r26/session.mjs";

const cases = [
  [
    "today",
    "admin",
    [
      ["queueTab", ".cu-desk-views button", 4],
      ["queueSearch", ".af-queue-search input"],
    ],
  ],
  ["business", "admin", [["recordSearch", '[aria-label="搜索商机档案"]']]],
  [
    "intelligence",
    "admin",
    [["radarPicker", 'select[aria-label="切换情报功能"]']],
  ],
  [
    "dealroom",
    "admin",
    [
      ["workspace", ".r21-brand"],
      ["launcher", ".af-launch"],
      ["language", ".desk-language"],
      [
        "organisation",
        'select:has(option:text-is("全部单位")),select:has(option:text-is("All organisations"))',
      ],
      [
        "person",
        'select:has(option:text-is("保留所有人")),select:has(option:text-is("Keep everyone"))',
      ],
    ],
  ],
  [
    "bidroom",
    "editor",
    [
      [
        "requirementSearch",
        'input[aria-label="搜索条款"],input[aria-label="Search requirements"]',
      ],
    ],
  ],
];

// Count the label only when it activates the form control, never a decorative wrapper.
function measure(el) {
  const rect = el.getBoundingClientRect();
  const box = [el, ...(el.labels || [])].find((item) => {
    const r = item.getBoundingClientRect();
    return (
      r.width >= 43.99 &&
      r.height >= 43.99 &&
      getComputedStyle(item).pointerEvents !== "none"
    );
  });
  const x = rect.left + rect.width / 2;
  const y = rect.top + rect.height / 2;
  const top = document.elementFromPoint(x, y);
  const rectInView =
    rect.left >= -1 &&
    rect.right <= innerWidth + 1 &&
    rect.top >= -1 &&
    rect.bottom <= innerHeight + 1;
  const field = el.matches("input, select");
  return {
    width: +rect.width.toFixed(2),
    height: +rect.height.toFixed(2),
    target: box === el ? "control" : box ? "label" : "small",
    reachable:
      rectInView &&
      (el.contains(top) ||
        [...(el.labels || [])].some((label) => label.contains(top))),
    font: parseFloat(getComputedStyle(el).fontSize),
    field,
    clips:
      !field &&
      (el.scrollWidth > el.clientWidth + 1 ||
        el.scrollHeight > el.clientHeight + 1),
  };
}

async function scan(browser, engine, [page, role, selectors], width) {
  const tool = ["dealroom", "bidroom"].includes(page);
  const en = tool && width === 320;
  const { p, ctx, faults } = await open(browser, role, {
    width,
    height: 844,
    touch: true,
    en,
    dark: width === 390,
    ...(tool ? { tool: page } : { tab: page, project: null }),
  });
  try {
    p.setDefaultTimeout(15000);
    const metrics = [];
    for (const [key, selector, count = 1] of selectors) {
      // Empty organisations no longer justify a filter. Verify the empty
      // state first, then populate the fixture via a read-only response so
      // the original selector and its geometry are still exercised.
      if (key === "organisation") {
        await p.locator("[data-people] > li").first().waitFor();
        assert.equal(
          await p.locator(selector).count(),
          0,
          "empty organisation filter",
        );
        await p.route(
          (url) => url.origin === api && url.pathname.endsWith("/dealroom"),
          async (route) => {
            if (route.request().method() !== "GET") return route.abort();
            const response = await route.fetch({ maxRedirects: 0 });
            const room = await response.json();
            room.decision.people.forEach((person, i) => {
              person.org = i % 2 ? "North" : "South";
            });
            await route.fulfill({ response, json: room });
          },
        );
        await p
          .locator("[data-section=summary]")
          .getByRole("button", {
            name: en ? "Reload" : "重新读取",
            exact: true,
          })
          .click();
        await p.locator(selector).first().waitFor();
        assert.equal(
          await p.locator(selector).first().locator("option").count(),
          3,
        );
      }
      const control = p.locator(selector);
      await control.first().waitFor();
      assert.equal(await control.count(), count, key);
      for (let i = 0; i < count; i++) {
        const item = control.nth(i);
        await item.evaluate((el) =>
          el.scrollIntoView({
            block: "center",
            inline: "center",
            behavior: "instant",
          }),
        );
        const result = await item.evaluate(measure);
        metrics.push({ key, ...result });
      }
    }
    if (page === "dealroom") {
      const launcher = p.locator(".af-launch");
      await launcher.focus();
      await p.keyboard.press("Enter");
      const box = p.locator(".af-switch [role=combobox]");
      await box.waitFor();
      assert.ok(
        await box.evaluate((el) => el === document.activeElement),
        "search receives focus",
      );
      await p.keyboard.press("Escape");
      await box.waitFor({ state: "hidden" });
      assert.ok(
        await launcher.evaluate((el) => el === document.activeElement),
        "launcher regains focus",
      );
    }
    const fits = await p.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth + 1,
    );
    return { engine, width, page, en, metrics, fits, faults: faults.length };
  } finally {
    await ctx.close();
  }
}

const rows = [];
const engines = ["chromium", "webkit"];
for (const engine of engines) {
  const browser = await launch(engine);
  try {
    const todo = [390, 320].flatMap((width) => cases.map((c) => [width, c]));
    async function worker() {
      while (todo.length) {
        const [width, c] = todo.shift();
        const row = await scan(browser, engine, c, width);
        rows.push(row);
        writeFileSync("targets.json", JSON.stringify(rows, null, 2));
        console.log(
          engine,
          width,
          c[0],
          row.metrics
            .filter(fails)
            .map((m) => m.key)
            .join(",") || "ok",
        );
      }
    }
    await Promise.all([worker(), worker()]);
  } finally {
    await browser.close();
  }
}
function fails(m) {
  return (
    m.target === "small" || !m.reachable || (m.field && m.font < 16) || m.clips
  );
}
assert.equal(rows.length, cases.length * 2 * engines.length);
assert.ok(
  rows.every((r) => r.fits && !r.faults && !r.metrics.some(fails)),
  "See targets.json for geometry",
);
