// Use a disposable R26 session seeded with the introduction chain and the
// 80-row lot from r26/long.mjs. This probe never seeds data or saves a form.
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { launch, open } from "../r26/session.mjs";

const dir = "r34";
mkdirSync(dir, { recursive: true });
const runs = [];
const engines = process.argv.slice(2);
if (!engines.length) engines.push("chromium", "webkit");
if (engines.some((e) => !["chromium", "webkit"].includes(e)))
  throw Error("Expected chromium or webkit");

async function terms({ p, press, focus, check, shot, stage }) {
  stage("approval overview");
  const legal = p.locator("[data-department=legal] button");
  const field = p.locator("[data-term-field=clause]");
  const details = field.locator("xpath=ancestor::details[1]");
  await legal.waitFor();
  check("initially collapsed", !(await details.evaluate((el) => el.open)));
  await shot(
    "terms",
    p.getByRole("heading", { name: "部门会签", exact: true }),
  );
  stage("legal to exception clause");
  await press(legal);
  await focus(field, "clause focused");
  check(
    "clause highlighted",
    (await field.getAttribute("data-inspecting")) === "true",
  );
  await shot("clause", field, 214);
  const back = field.getByRole("button", { name: "返回法务会签" });
  stage("return to legal");
  await press(back);
  await focus(legal, "exact legal control restored");
  check("collapsed again", !(await details.evaluate((el) => el.open)));
  stage("preserve expanded state");
  await press(details.locator("summary").first());
  await press(legal);
  await focus(field, "open disclosure focuses clause");
  await press(back);
  await focus(legal, "return from expanded disclosure");
  check("remains expanded", await details.evaluate((el) => el.open));
}

async function deal({ p, press, focus, check, shot, stage }) {
  stage("contact coverage");
  const group = p.getByRole("group", { name: "联系路径概览" });
  const shortcut = group.locator("button[data-route]").last();
  await group.waitFor();
  check(
    "one disclosure indicator per person",
    await p
      .locator("[data-people] li[data-review-item] > details > summary")
      .evaluateAll(
        (nodes) =>
          nodes.length > 0 &&
          nodes.every(
            (node) =>
              node.querySelectorAll("svg").length === 1 &&
              ["none", "normal"].includes(
                getComputedStyle(node, "::before").content,
              ),
          ),
      ),
  );
  await shot("coverage", group, 195);
  const route = await shortcut.getAttribute("data-route");
  const target = p
    .locator('li[data-review-item][data-route="' + route + '"]')
    .first();
  await press(shortcut);
  await focus(target, "first matching participant");
  await press(target.getByRole("button", { name: "返回联系概览" }));
  await focus(shortcut, "exact coverage shortcut restored");
  stage("introduction path");
  const source = p.getByRole("button", { name: /^定位引荐人/ }).first();
  await press(source);
  const back = p.getByRole("button", { name: "返回引荐路径" });
  const person = p.locator("li[data-review-item]").filter({ has: back });
  await focus(person, "introducer focused");
  await shot("introduction", person, 204);
  await press(back);
  await focus(source, "exact introduction link restored");
}

async function tender({ p, press, focus, check, shot, stage, touch }) {
  stage("80-row seeded lot");
  const panel = p.locator("[data-workflow=bidroom]");
  const lot = panel
    .locator("select")
    .filter({ has: p.locator("option", { hasText: "专项长标" }) });
  await lot.waitFor();
  const value = await lot
    .locator("option", { hasText: "专项长标" })
    .first()
    .getAttribute("value");
  await lot.selectOption(value);
  const rows = panel.locator('[aria-label="标包条款"] button');
  await rows.nth(79).waitFor();
  check("all 80 requirements", (await rows.count()) === 80);
  stage("original distribution");
  const show = panel.getByRole("button", { name: /原件分布/ });
  await press(show);
  const sources = panel.getByRole("group", { name: "按原件查看条款" });
  await sources.waitFor();
  check("three source files", (await sources.locator("button").count()) === 3);
  await shot("sources", show, 184);
  const query = panel.getByLabel("搜索条款", { exact: true });
  const file = panel.getByLabel("按原件筛选条款", { exact: true });
  await press(sources.getByRole("button", { name: /技术要求/ }));
  await focus(query, "original filter to search");
  check("76 matching rows", (await rows.count()) === 76);
  stage("search and read");
  await press(panel.getByRole("button", { name: "直达条款搜索" }));
  await focus(query, "search shortcut");
  await query.fill("断网 复核");
  check("unique matching clause", (await rows.count()) === 1);
  if (touch) await press(rows.first());
  else await query.press("Enter");
  const title = panel.getByRole("heading", { name: "第 74 项", exact: true });
  await focus(title, "matching reader heading");
  await shot("reader", title, 171);
  stage("back to filtered list");
  if (touch)
    await press(panel.getByRole("button", { name: "返回条款", exact: true }));
  else await title.press("Escape");
  await focus(rows.first(), "same result restored");
  check(
    "filters and selection preserved",
    (await query.inputValue()) === "断网 复核" &&
      (await file.inputValue()) === "技术要求.docx" &&
      (await rows.count()) === 1 &&
      (await rows.first().getAttribute("aria-current")) === "true",
  );
}

async function run(browser, engine, touch, role, scenario) {
  const width = touch ? 390 : 1440;
  const result = {
    engine,
    width,
    scenario: scenario.name,
    checks: [],
    captures: [],
    blockedWrites: 0,
    ok: false,
  };
  runs.push(result);
  let ctx,
    step = "open fixture";
  try {
    const session = await open(browser, role, {
      width,
      height: touch ? 844 : 960,
      touch,
      dark: touch,
    });
    ctx = session.ctx;
    const { p, faults } = session;
    p.setDefaultTimeout(9000);
    await p.route("**/*", (route) => {
      if (["GET", "HEAD", "OPTIONS"].includes(route.request().method()))
        return route.fallback(); // Keep session.mjs origin and channel exclusions.
      result.blockedWrites++;
      return route.abort();
    });
    const check = (label, passed) => {
      if (!passed) {
        step = label;
        throw Error("Check failed");
      }
      result.checks.push(label);
    };
    const settle = () =>
      p.evaluate(
        () =>
          new Promise((resolve) =>
            requestAnimationFrame(() => requestAnimationFrame(() => resolve())),
          ),
      );
    const focus = async (locator, name) => {
      await locator.waitFor();
      await settle();
      check(
        name,
        await locator.evaluate((node) => node === document.activeElement),
      );
    };
    const shot = async (name, locator, offset = 150) => {
      await locator.evaluate((node, top) => {
        window.scrollBy({
          top: node.getBoundingClientRect().top - top,
          behavior: "instant",
        });
      }, offset);
      await settle();
      check(
        name + " fits viewport",
        await p.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
      );
      const file = engine + "-" + width + "-" + name + ".png";
      await p.screenshot({ path: join(dir, file), animations: "disabled" });
      result.captures.push(file);
    };
    await scenario({
      p,
      touch,
      focus,
      check,
      shot,
      press: (el) => (touch ? el.tap() : el.click()),
      stage: (name) => {
        step = name;
      },
    });
    check("no writes attempted", result.blockedWrites === 0);
    check("no browser errors", faults.length === 0);
    result.ok = true;
  } catch {
    // Do not serialize locators, browser errors, request URLs or page contents.
    result.failedAt = step;
  } finally {
    if (ctx) await ctx.close();
    writeFileSync(
      join(dir, "scenarios.json"),
      JSON.stringify(runs, null, 2) + "\n",
    );
    console.log(
      engine,
      width,
      result.scenario,
      result.ok ? "pass" : result.failedAt,
    );
  }
}

for (const engine of engines) {
  const browser = await launch(engine);
  try {
    for (const touch of [false, true]) {
      await Promise.all([
        run(browser, engine, touch, "finance", terms),
        run(browser, engine, touch, "admin", deal),
        run(browser, engine, touch, "editor", tender),
      ]);
    }
  } finally {
    await browser.close();
  }
}
if (runs.some((result) => !result.ok)) process.exitCode = 1;
