import { launch, open } from "./session.mjs";
import fs from "node:fs";
import { createRequire } from "node:module";
import { performance } from "node:perf_hooks";
const require = createRequire(import.meta.url);
const axePath = require.resolve("axe-core/axe.min.js");
const base = "tender-ui";
const all = [];
fs.mkdirSync(base, { recursive: true });
const flush = () =>
  fs.writeFileSync(base + ".json", JSON.stringify(all, null, 2) + "\n");
async function run(b, engine, touch) {
  const start = performance.now(),
    opts = touch
      ? { width: 390, height: 844, touch: true, dark: true }
      : { width: 1440, height: 960 };
  const out = {
    engine,
    ...opts,
    mode: touch ? "tap + native selectOption" : "mouse + keyboard",
    checks: [],
    captures: [],
    faults: [],
    writes: 0,
    pass: false,
  };
  all.push(out);
  let stage = "open",
    ctx;
  try {
    const state = await open(b, "editor", opts);
    ctx = state.ctx;
    const { p, faults } = state;
    out.faults = faults;
    const region = p.locator("[data-workflow=bidroom]"),
      lot = region.locator("select").first();
    const rows = region.locator('[aria-label="标包条款"] button'),
      active = region.locator('[aria-label="标包条款"] [aria-current="true"]');
    const byFile = region.locator('[aria-label="按原件筛选条款"]'),
      byStatus = region.locator('[aria-label="按状态筛选条款"]'),
      jump = region.locator('[aria-label="跳至条款"]');
    const query = region.locator('[aria-label="搜索条款"]'),
      title = region.getByRole("heading", { name: "第 74 项", exact: true });
    const button = (name) => region.getByRole("button", { name, exact: true });
    const choose = (loc) => (touch ? loc.tap() : loc.click());
    p.on("request", (r) => {
      if (
        !["GET", "OPTIONS", "HEAD"].includes(r.method()) &&
        r.url().includes("/bidroom")
      )
        out.writes++;
    });
    const check = (ok, label) => {
      if (!ok) throw Error("assertion " + label);
      out.checks.push(label);
    };
    const focused = (loc) => loc.evaluate((n) => document.activeElement === n);
    const stable = async () => {
      await p.evaluate(async () => {
        await document.fonts.ready;
        await new Promise((r) =>
          requestAnimationFrame(() => requestAnimationFrame(r)),
        );
      });
    };
    async function shot(name) {
      await stable();
      const path = base + "/" + engine + "-" + opts.width + "-" + name + ".png";
      const shape = await p.evaluate(() => ({
        width: innerWidth,
        documentWidth: document.documentElement.scrollWidth,
        documentHeight: document.documentElement.scrollHeight,
      }));
      await p.screenshot({ path });
      if (!(await p.evaluate(() => !!window.axe)))
        await p.addScriptTag({ path: axePath });
      const violations = await p.evaluate(async () => {
        const report = await axe.run(document, {
          runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21aa"] },
        });
        return report.violations.map((v) => [
          v.id,
          v.nodes.map((n) => n.target),
        ]);
      });
      out.captures.push({ path, ...shape, violations });
      check(
        shape.width === opts.width && shape.documentWidth <= shape.width,
        name + " fits",
      );
    }
    stage = "lot";
    const labels = await lot.locator("option").allTextContents();
    const label = labels.find((v) => v.includes("专项长标")),
      other = labels.find((v) => !v.includes("专项长标"));
    check(!!label && !!other, "both lots available");
    await lot.selectOption({ label });
    await rows.nth(79).waitFor();
    check((await rows.count()) === 80, "all 80 requirements loaded");
    const loaded = performance.now();
    stage = "filter-files";
    for (const [name, n] of [
      ["服务验收.xlsx", 3],
      ["原厂授权.pdf", 1],
      ["技术要求.docx", 76],
    ]) {
      await byFile.selectOption({ label: name });
      await stable();
      const cells = await rows.allInnerTexts();
      check(
        cells.length === n && cells.every((text) => text.includes(name)),
        name + " " + n + " items exactly",
      );
      if (n === 3) await shot("sheet");
    }
    stage = "status";
    await byStatus.selectOption("unassigned");
    check((await rows.count()) === 76, "status and filename intersect");
    stage = "multi-term";
    await query.fill("断网 复核");
    check(
      (await rows.count()) === 1 &&
        (await rows.first().innerText()).includes("段落 74"),
      "terms identify clause 74",
    );
    stage = "exact";
    await query.fill("#74");
    check(
      (await rows.count()) === 1 &&
        (await rows.first().innerText()).includes("段落 74"),
      "exact #74 matches",
    );
    if (touch) await choose(rows.first());
    else await query.press("Enter");
    await title.waitFor();
    await stable();
    check(await focused(title), "title focus after search");
    check(
      (await region.locator("blockquote").first().innerText()).includes(
        "夜间断网演练",
      ),
      "evidence for #74",
    );
    await shot("exact");
    stage = "return";
    if (touch) await choose(button("返回条款"));
    else await title.press("Escape");
    await stable();
    check(await focused(active), "focus returns to exact item");
    stage = "switch";
    await lot.selectOption({ label: other });
    await stable();
    check(
      (await query.inputValue()) === "" && (await rows.count()) < 80,
      "other lot is separate",
    );
    await lot.selectOption({ label });
    await stable();
    check(
      (await query.inputValue()) === "#74" &&
        (await byFile.inputValue()) === "技术要求.docx" &&
        (await byStatus.inputValue()) === "unassigned" &&
        (await rows.count()) === 1,
      "lot filter memory",
    );
    check(
      (await active.innerText()).includes("段落 74"),
      "lot selection recovered",
    );
    stage = "clear";
    await choose(button("清除筛选"));
    await stable();
    check(
      (await rows.count()) === 80 && (await focused(query)),
      "clear restores all rows and search focus",
    );
    check(
      (await active.innerText()).includes("段落 74"),
      "clear retains selected row",
    );
    stage = "jump";
    await jump.selectOption("74");
    await title.waitFor();
    await stable();
    check(await focused(title), "jump to 74");
    await choose(button("下一条"));
    await stable();
    check(
      await region
        .getByRole("heading", { name: "第 75 项", exact: true })
        .isVisible(),
      "next to item 75",
    );
    await choose(button("上一条"));
    await stable();
    check(await focused(title), "previous to item 74");
    await shot("reader");
    stage = "back to list";
    await choose(button("返回条款"));
    await stable();
    check(await focused(active), "restored selected row after stepping");
    await p.waitForTimeout(650);
    await p.screenshot({
      path: base + "/" + engine + "-" + opts.width + "-back.png",
    });
    const visibility = await active.evaluate((n) => {
      const b = n.getBoundingClientRect();
      const x = b.left + b.width / 2,
        y = b.top + b.height / 2;
      return {
        y,
        scroll: scrollY,
        innerHeight,
        at: document.elementFromPoint(x, y)?.tagName,
        visible: n.contains(document.elementFromPoint(x, y)),
      };
    });
    out.afterReturn = visibility;
    console.log(visibility);
    check(visibility.visible, "selected item onscreen and unobscured");
    if (touch) {
      await choose(button("定位条款"));
      check(await focused(query), "tap returns to search");
    } else {
      await active.press("End");
      check(await focused(rows.nth(79)), "End previews last row");
      await rows.nth(79).press("Home");
      check(await focused(rows.first()), "Home previews first row");
      await rows.first().press("ArrowDown");
      check(
        (await focused(rows.nth(1))) &&
          (await active.innerText()).includes("段落 74"),
        "ArrowDown moves focus only",
      );
      await rows.nth(1).press("Escape");
      check(await focused(query), "Esc returns to search");
    }
    stage = "empty";
    await query.fill("#810");
    check(
      (await rows.count()) === 0 && (await jump.isDisabled()),
      "no stale jump after empty search",
    );
    await choose(button("清除筛选"));
    await stable();
    check((await rows.count()) === 80, "all rows restored");
    check(out.writes === 0, "no bid write");
    check(out.faults.length === 0, "no page errors");
    out.pass = !out.captures.some((c) => c.violations.length);
    out.elapsedFromReadyIncludingScreensMs = Math.round(
      performance.now() - loaded,
    );
  } catch (e) {
    out.error = {
      stage,
      name: e.name,
      detail: e.message.startsWith("assertion ")
        ? e.message
        : "control not ready or request failed",
    };
  } finally {
    if (ctx) await ctx.close();
    out.totalMs = Math.round(performance.now() - start);
    flush();
    console.log(
      engine,
      opts.width,
      out.pass,
      out.checks.length,
      out.error || "",
      out.captures.map((x) => x.violations.length),
    );
  }
}
for (const engine of ["chromium", "webkit"]) {
  let browser;
  try {
    browser = await launch(engine);
    for (const touch of [false, true]) await run(browser, engine, touch);
  } catch (e) {
    all.push({ engine, pass: false, error: e.name });
    flush();
    console.log(engine, e.name);
  } finally {
    await browser?.close();
  }
}
if (all.length !== 4 || all.some((x) => !x.pass)) process.exitCode = 1;
