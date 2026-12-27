// R40 read-only same-task probe. No account, screen captures, storage dumps,
// raw task strings, customer names or third-party requests in the report.
// R26_PLAYWRIGHT=/absolute/path/to/playwright node atomic-eval.mjs
import { createRequire } from "node:module";
import { writeFileSync } from "node:fs";
import { join } from "node:path";
const { chromium } = createRequire(import.meta.url)(
  process.env.R26_PLAYWRIGHT || "playwright",
);
const source = "https://marmelab.com/atomic-crm-demo/";
const report = {
  source,
  started: new Date().toISOString(),
  fixture:
    "Public mock; one isolated session. Results may vary with mock data.",
  method: [
    "Start at Deals. Chromium headless. Take visible data from the complete initial board in DOM order without scrolling filters.",
    "Use first, middle (floor(n/2)), last. Exclude the company name span. In each deal title choose the longest complete alphanumeric token, length >=4, that occurs in only one initial title. If none, use the whole title. Never replace a failed trial.",
    "Fill search once, press Enter once, observe after 2.3s. Count rendered matches and distinct target cards. Open the exact target even when other results are present, but only if the target itself is unambiguous.",
    "Confirm the same normalized target in the detail heading (allow up to 6 seconds). Press Escape once. If still open, try a visible Close control. Check restored query, exact row and focus; reset search between tasks.",
    "No timing inferences. The mock board may render only a subset. Mobile uses the same session resized after desktop. No automation of edit, save or delete.",
  ],
  network: { allowedGet: 0, blockedGet: 0, blockedNonGet: 0 },
  trials: [],
  mobile: {},
  errors: [],
};
const save = () =>
  writeFileSync(
    join(process.cwd(), "atomic-results.json"),
    JSON.stringify(report, null, 2) + "\n",
  );
const norm = (s) =>
  s.normalize("NFKC").toLowerCase().replace(/\s+/g, " ").trim();
const title = (s) => s.trim().replace(/^-\s*/, "").trim();
const choose = (all, i) => {
  const t = all[i],
    words = (t.match(/[\p{L}\p{N}]{4,}/gu) || []).sort(
      (a, b) => b.length - a.length,
    );
  const token = words.find(
    (w) => all.filter((s) => norm(s).includes(norm(w))).length === 1,
  );
  const value = token || t;
  return {
    value,
    kind: token ? "unique token" : "full title",
    before: all.filter((s) => norm(s).includes(norm(value))).length,
  };
};
(async () => {
  const b = await chromium.launch({ headless: true });
  report.chromium = b.version();
  let step = "load";
  try {
    const c = await b.newContext({
      serviceWorkers: "block",
      viewport: { width: 1440, height: 960 },
      locale: "en-US",
    });
    await c.route("**/*", (r) => {
      const req = r.request(),
        url = new URL(req.url());
      if (req.method() !== "GET") {
        report.network.blockedNonGet++;
        return r.abort();
      }
      if (
        url.origin !== "https://marmelab.com" ||
        url.username ||
        url.password
      ) {
        report.network.blockedGet++;
        return r.abort();
      }
      report.network.allowedGet++;
      return r.continue();
    });
    await c.routeWebSocket("**/*", (ws) => ws.close());
    const p = await c.newPage();
    p.setDefaultTimeout(5000);
    await p.goto(source, { waitUntil: "domcontentloaded", timeout: 18000 });
    step = "Deals";
    await p
      .getByRole("link", { name: "Deals", exact: true })
      .click({ timeout: 15000 });
    const rows = p
      .getByRole("main")
      .getByRole("button")
      .filter({ has: p.locator("p") });
    const q = p.getByRole("textbox", { name: "Search" });
    const dialogs = p.getByRole("dialog");
    const titles = async () =>
      (
        await rows.evaluateAll((els) =>
          els.map((el) =>
            Array.from(el.querySelector("p").childNodes)
              .filter((n) => n.nodeType === 3)
              .map((n) => n.textContent)
              .join(""),
          ),
        )
      ).map(title);
    await rows.first().waitFor({ timeout: 15000 });
    await p.waitForTimeout(900);
    const all = await titles();
    if (all.length < 3 || all.some((t) => !t))
      throw Error("No unambiguous deal-title text");
    const picks = [0, Math.floor(all.length / 2), all.length - 1];
    report.board = { rows: all.length, positions: picks };
    save();
    async function test(width, idx) {
      const target = all[idx],
        { value, kind, before } = choose(all, idx);
      const run = {
        width,
        index: idx,
        kind,
        initialContains: before,
        actions: [],
      };
      report.trials.push(run);
      const locate = async () => {
        const list = await titles();
        const matching = list.filter((t) => t === target);
        return {
          count: list.length,
          exact: matching.length,
          position: list.indexOf(target),
        };
      };
      step = "search";
      await q.fill(value);
      run.actions.push("fill");
      await q.press("Enter");
      run.actions.push("Enter");
      await p.waitForTimeout(2300);
      const matches = await locate();
      run.search = {
        count: matches.count,
        exact: matches.exact,
        unique: matches.exact === 1 && matches.count === 1,
        query: (await q.inputValue()) === value,
      };
      save();
      if (matches.exact === 1) {
        step = "open";
        const origin = p.url();
        const row = rows.nth(matches.position);
        if ((await titles())[matches.position] !== target)
          throw Error("unstable");
        await row.click();
        run.actions.push("open");
        await p.waitForTimeout(950);
        const modal = (await dialogs.count()) === 1;
        const changed = p.url() !== origin;
        const detail = modal ? dialogs.first() : p.locator("body");
        let matched = false;
        for (let i = 0; i < 20; i++) {
          const headings = await detail.getByRole("heading").allTextContents();
          if (
            (modal || changed) &&
            headings.some((t) => norm(t).includes(norm(target)))
          ) {
            matched = true;
            break;
          }
          await p.waitForTimeout(250);
        }
        const titleInDetail = norm(await detail.innerText()).includes(
          norm(target),
        );
        run.detail = { modal, changed, matched, titleInDetail };
        save();
        step = "return";
        await p.keyboard.press("Escape");
        run.actions.push("Escape");
        await p.waitForTimeout(900);
        if ((await dialogs.count()) || !(await q.isVisible())) {
          const close = p.getByRole("button", { name: /^close$/i });
          if ((await close.count()) === 1) {
            await close.click();
            run.actions.push("Close");
            await p.waitForTimeout(700);
          }
        }
        const restored = (await q.isVisible()) && !(await dialogs.count());
        const after = await locate();
        run.return = {
          restored,
          query: restored && (await q.inputValue()) === value,
          count: after.count,
          exact: after.exact,
          focused:
            after.exact === 1 &&
            (await rows
              .nth(after.position)
              .evaluate((el) => el === document.activeElement)),
          urlRestored: p.url() === origin,
        };
        if (!restored) throw Error("return blocked");
      }
      step = "reset";
      await q.fill("");
      await p.waitForTimeout(1600);
      run.reset = (await rows.count()) === all.length;
      save();
      if (!run.reset) throw Error("board changed");
    }
    for (const idx of picks) await test(1440, idx);
    step = "mobile";
    await p.setViewportSize({ width: 390, height: 844 });
    await p.waitForTimeout(2300);
    const mobile = report.mobile;
    mobile.width = 390;
    mobile.dealsLink = await p
      .getByRole("link", { name: "Deals", exact: true })
      .count();
    mobile.dealsButton = await p
      .getByRole("button", { name: "Deals", exact: true })
      .count();
    mobile.dealsHeading = await p
      .getByRole("heading", { name: /deals/i })
      .count();
    mobile.dealsText = await p.getByText("Deals", { exact: true }).count();
    mobile.search = await q.count();
    mobile.rows = await rows.count();
    mobile.dealsLinksByRoute = await p.evaluate(
      () =>
        [...document.querySelectorAll("a[href]")].filter((x) =>
          x.href.includes("/deals"),
        ).length,
    );
    mobile.hasMobileNotice = await p.evaluate(() =>
      /mobile|desktop|screen size|larger screen|not found|unavailable|not supported/i.test(
        document.body.innerText,
      ),
    );
    mobile.overflow = await p.evaluate(
      () => document.documentElement.scrollWidth > innerWidth + 1,
    );
    if (mobile.search === 1 && mobile.rows === all.length)
      for (const idx of picks) await test(390, idx);
    else
      mobile.limitation =
        "Same Deals board and search controls unavailable under desktop selectors after resize. No assumption of feature absence.";
  } catch (e) {
    report.errors.push({ step, kind: e.name });
    process.exitCode = 1;
  } finally {
    for (const w of [1440, 390]) {
      const rows = report.trials.filter((r) => r.width === w);
      report[w] = {
        attempts: rows.length,
        unique: rows.filter((r) => r.search?.unique).length,
        matched: rows.filter((r) => r.detail?.matched).length,
        closed: rows.filter((r) => r.return?.restored).length,
        queryRetained: rows.filter((r) => r.return?.query).length,
        focusReturned: rows.filter((r) => r.return?.focused).length,
      };
    }
    save();
    console.log(report[1440], report[390], report.mobile, report.errors);
    await b.close();
  }
})().catch((e) => {
  report.errors.push({ step: "launch", kind: e.name });
  save();
  process.exitCode = 1;
});
