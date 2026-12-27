// Public report contains only aggregate counts from disposable commercial projects.
import assert from "node:assert/strict";
import { mkdirSync, writeFileSync } from "node:fs";
import { launch, open, api } from "../r26/session.mjs";

const results = [];
const folder = "r40";
mkdirSync(folder, { recursive: true });
const button = (p, name) => p.getByRole("button", { name, exact: true });
const frames = (p) =>
  p.evaluate(
    () =>
      new Promise((done) =>
        requestAnimationFrame(() => requestAnimationFrame(() => done())),
      ),
  );
async function focus(locator) {
  await locator.waitFor();
  await locator
    .page()
    .waitForFunction(
      (el) => el === document.activeElement,
      await locator.elementHandle(),
      { timeout: 3500 },
    );
}
async function exercise(browser, engine, width, task, role, args = {}) {
  const touch = width < 1000;
  const en = width === 320 || width === 844;
  const options = {
    width,
    height: width === 844 ? 390 : touch ? 844 : 960,
    touch,
    dark: width === 390 || width === 844,
    en,
    ...args,
  };
  const { p, ctx, faults } = await open(browser, role, options);
  const key = engine + "-" + width + "-" + task.name;
  const row = {
    engine,
    width,
    task: task.name,
    language: en ? "en" : "zh",
    checks: [],
    shots: [],
    writes: 0,
    ok: false,
  };
  results.push(row);
  const check = (name, ok = true) => {
    assert.ok(ok, name);
    row.checks.push(name);
  };
  const press = (el) => (touch ? el.tap() : el.click());
  const dims = () =>
    p.evaluate(() => ({
      height: document.documentElement.scrollHeight,
      over: document.documentElement.scrollWidth - innerWidth,
    }));
  const shot = async (tag, el, top = 120) => {
    if (el)
      await el.evaluate(
        (node, t) =>
          window.scrollBy({
            top: node.getBoundingClientRect().top - t,
            behavior: "instant",
          }),
        top,
      );
    await frames(p);
    check(tag + " reflow", (await dims()).over <= 1);
    const path = key + "-" + tag + ".png";
    await p.screenshot({ path: folder + "/" + path });
    row.shots.push(path);
  };
  try {
    p.setDefaultTimeout(12000);
    await p.route("**/*", (r) => {
      if (["GET", "HEAD", "OPTIONS"].includes(r.request().method()))
        return r.fallback();
      row.writes++;
      return r.abort();
    });
    await task({
      p,
      role,
      row,
      en,
      engine,
      width,
      press,
      touch,
      shot,
      dims,
      check,
    });
    assert.deepEqual(faults, []);
    assert.equal(row.writes, 0);
    row.ok = true;
    console.log(key, "pass", row.checks.length);
  } catch (err) {
    console.error(
      key,
      "failed after",
      row.checks.at(-1),
      err.message.slice(0, 430),
    );
    await p
      .screenshot({ path: folder + "/" + key + "-failed.png" })
      .catch(() => {});
  } finally {
    await ctx.close();
    writeFileSync(
      folder + "/checks.json",
      JSON.stringify(results, null, 2) + "\n",
    );
  }
}
async function plan({ p, row, check, shot, press, dims, touch }) {
  const chapter = (id) => p.locator('[data-chapter="' + id + '"]');
  const area = (id) => p.locator('[data-section="' + id + '"]');
  const index = p.locator("[data-reading-switch]");
  await index.waitFor();
  row.all = (await dims()).height;
  await press(chapter("decision"));
  const map = p.locator("[data-dependency-map]");
  await press(map.locator("button[aria-expanded]"));
  const target = map.locator("[data-dependency-target]").first();
  await target.waitFor();
  await shot("routes", map, 85);
  await press(target);
  await press(button(p, "返回联系概览"));
  await focus(target);
  check("graph return");
  await press(chapter("contacts"));
  check(
    "filtered to roles",
    (await area("contacts").isVisible()) && !(await area("steps").isVisible()),
  );
  await press(
    p
      .locator("[data-section=summary] nav")
      .getByRole("button", { name: /未结行动/ }),
  );
  await focus(area("steps"));
  check(
    "cross-section focus",
    (await chapter("steps").getAttribute("aria-pressed")) === "true",
  );
  const q = p.getByRole("searchbox", { name: "搜索共同行动" });
  await q.fill("林岚");
  await press(chapter("outlook"));
  const ladder = p.locator("[data-forecast-ladder]");
  await ladder.waitFor();
  check(
    "forecast eligibility",
    (await ladder.locator("li").count()) === 3 &&
      (await ladder.locator("li[aria-current=true]").count()) === 1,
  );
  await shot("forecast", ladder, 180);
  await press(chapter("steps"));
  check("filter preserved", (await q.inputValue()) === "林岚");
  row.actions = (await dims()).height;
  check("focus reduces reading", row.actions < row.all);
  await shot("actions", index, 40);
  if (touch)
    await p.getByLabel("切换流程", { exact: true }).selectOption("bidroom");
  else await press(button(p, "投标核对").first());
  await p.locator("[data-workflow=bidroom]").waitFor();
  await press(button(p, "快速前往"));
  await press(button(p, "最近"));
  const resume = p
    .getByRole("dialog")
    .getByRole("option", { name: /客户推进/ });
  await resume.waitFor();
  await shot("recent");
  await press(resume);
  await q.waitFor();
  check(
    "history restores context",
    (await q.inputValue()) === "林岚" &&
      (await chapter("steps").getAttribute("aria-pressed")) === "true",
  );
  await press(chapter("all"));
  check(
    "all available",
    (await area("decision").isVisible()) &&
      (await area("contacts").isVisible()),
  );
}
async function tender({ p, press, shot, check }) {
  const panel = p.locator("[data-workflow=bidroom]");
  const lot = panel
    .locator("select")
    .filter({ has: p.locator("option", { hasText: "专项长标" }) });
  await lot.selectOption(
    await lot
      .locator("option", { hasText: "专项长标" })
      .first()
      .getAttribute("value"),
  );
  const items = panel.locator('[aria-label="标包条款"] button');
  await items.nth(79).waitFor();
  const q = panel.getByLabel("搜索条款", { exact: true });
  await q.fill("断网 复核");
  check("80 to one", (await items.count()) === 1);
  await press(items.first());
  const marks = panel.locator("blockquote mark");
  const block = panel.locator("blockquote").filter({ has: p.locator("mark") });
  await marks.first().waitFor();
  const quote = await block.textContent();
  check("marks found", (await marks.count()) >= 2);
  await press(button(p, "原文下一处"));
  check(
    "next mark",
    (await marks.nth(1).getAttribute("data-current")) === "true",
  );
  await shot("hits", block, 256);
  await press(button(p, "原文上一处"));
  check(
    "original intact",
    (await block.textContent()) === quote &&
      (await marks.first().getAttribute("data-current")) === "true",
  );
  await press(button(p, "返回条款"));
  await focus(items.first());
  check("clause return", (await q.inputValue()) === "断网 复核");
}
async function language({ p, row, check, press, shot, width }) {
  const jump = p.locator('a[href="#active-workflow"]');
  await jump.waitFor({ state: "attached" });
  await jump.focus();
  await jump.press("Enter");
  await focus(p.locator("#active-workflow"));
  check("keyboard bypass");
  check(
    "language boundary",
    (await p.locator(".r21-root").getAttribute("lang")) === "en" &&
      (await p.locator("main h1 bdi").getAttribute("lang")) === "zh",
  );
  await p.addStyleTag({
    content:
      "html{font-size:200%!important} .r21-page :is(small,span,button,strong,summary,dd,p,input,select){font-size:24px!important;line-height:1.55!important}",
  });
  await frames(p);
  const choices = p.locator("[data-reading-switch] button");
  await choices.first().waitFor();
  const audit = await choices.evaluateAll((els) =>
    els.map((el) => {
      const { width, height } = el.getBoundingClientRect();
      return (
        width >= 44 && height >= 44 && el.scrollWidth <= el.clientWidth + 1
      );
    }),
  );
  check("large text and touch", audit.length === 5 && audit.every(Boolean));
  await press(p.locator('[data-chapter="contacts"]'));
  await shot(
    "bilingual",
    p.locator("[data-reading-switch]"),
    width === 320 ? 54 : 15,
  );
  row.targets = audit.length;
}
async function queue({ p, check, shot, row }) {
  const search = p.getByLabel("搜索队列", { exact: true });
  const rows = p.locator(".cu-ledger tbody .cu-record-link");
  await rows.first().waitFor();
  await search.fill("不存在的演练事项");
  const clear = button(p, "只清除关键词");
  await clear.waitFor();
  await shot("empty");
  await clear.click();
  await focus(search);
  await button(p, "撤销清除搜索").click();
  check(
    "undo restores phrase",
    (await search.inputValue()) === "不存在的演练事项",
  );
  await clear.click();
  await rows.first().waitFor();
  const first = await rows
    .first()
    .evaluate((el) => el.firstChild.textContent.trim());
  await search.fill(first);
  let requests = 0;
  await p.route(
    (url) => url.origin === api && url.pathname === "/api/commercial/today",
    async (r) => {
      if (r.request().method() !== "GET") return r.fallback();
      requests++;
      if (requests !== 1) return r.fallback();
      return r.fulfill({
        status: 503,
        json: { detail: "temporary" },
        headers: { "access-control-allow-origin": new URL(p.url()).origin },
      });
    },
  );
  const retry = button(p, "重新读取队列");
  const refresh = button(p, "刷新今日工作");
  await refresh.click();
  await retry.waitFor();
  await p.waitForTimeout(3700);
  check("error persists", await retry.isVisible());
  row.unknownCount = await p.getByText("数量待确认", { exact: true }).isVisible();
  await shot("retry", retry, 300);
  await retry.click();
  await retry.waitFor({ state: "hidden" });
  await rows.first().waitFor();
  await focus(refresh);
  check(
    "one retry and preserved filter",
    requests === 2 && (await search.inputValue()) === first,
  );
  row.reads = requests;
}
async function lookup({ p, check, row, width }) {
  const q = p.getByLabel("搜索队列", { exact: true });
  const rows = p.locator(".cu-ledger tbody .cu-record-link");
  await rows.first().waitFor();
  const titles = await rows.evaluateAll((els) =>
    els.map((el) => el.firstChild.textContent.trim()),
  );
  check("3 distinct items", titles.length >= 3);
  row.initial = titles.length;
  row.trials = [];
  for (const id of [0, Math.floor(titles.length / 2), titles.length - 1]) {
    const title = titles[id];
    const words = (title.match(/[\p{L}\p{N}]{4,}/gu) || []).sort(
      (a, b) => b.length - a.length,
    );
    const needle =
      words.find((t) => titles.filter((v) => v.includes(t)).length === 1) ||
      title;
    await q.fill(needle);
    await p.waitForTimeout(350);
    const count = await rows.count();
    const exact =
      (await rows
        .first()
        .evaluate((el) => el.firstChild.textContent.trim())) === title;
    check("target unique", count === 1 && exact);
    const ref = await rows.first().getAttribute("data-return-focus");
    await rows.first().click();
    await p.waitForURL((url) => url.searchParams.get("tab") === "business");
    await p
      .locator(".cu-content")
      .getByText(title, { exact: true })
      .first()
      .waitFor();
    check("target in detail");
    await p.goBack();
    await q.waitFor();
    await rows.first().waitFor();
    check("search restored", (await q.inputValue()) === needle);
    const returned =
      (await rows.first().getAttribute("data-return-focus")) === ref;
    await frames(p);
    const focused = await p
      .waitForFunction(
        (el) => el === document.activeElement,
        await rows.first().elementHandle(),
        { timeout: 2500 },
      )
      .then(
        () => true,
        () => false,
      );
    row.trials.push({ width, id, count, exact, returned, focused });
    check("same item", returned);
    await q.fill("");
    await rows.nth(titles.length - 1).waitFor();
  }
}
const cases = [
  [queue, "admin", { tab: "today", project: null }],
  [lookup, "admin", { tab: "today", project: null }],
  [plan, "admin", {}],
  [tender, "editor", {}],
  [language, "admin", {}],
];
const only = process.argv.slice(2);
for (const engine of ["chromium", "webkit"]) {
  if (only.length && !only.includes(engine)) continue;
  const browser = await launch(engine);
  try {
    for (const [task, role, args] of cases) {
      if (only.length && !only.includes(task.name)) continue;
      for (const width of task === language ? [320, 844] : [390, 1440]) {
        if (only.length && !only.includes(String(width))) continue;
        await exercise(browser, engine, width, task, role, args);
      }
    }
  } finally {
    await browser.close();
  }
}
assert.ok(results.length && results.every((r) => r.ok), "Task regression");
