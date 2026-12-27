import { launch, open } from "./session.mjs";
import fs from "node:fs";
const base = "tender-ui";
fs.mkdirSync(base, { recursive: true });
const all = [];
for (const engine of ["chromium", "webkit"]) {
  const b = await launch(engine);
  for (const width of [390, 1440]) {
    const touch = width === 390;
    const opts = { width, height: touch ? 844 : 960, touch, dark: touch };
    const out = { engine, ...opts, checks: [], shots: [], pass: false };
    all.push(out);
    let ctx,
      stage = "open";
    try {
      const state = await open(b, "editor", opts);
      ctx = state.ctx;
      const { p, faults } = state;
      const w = p.locator("[data-workflow=bidroom]");
      const lot = w.locator("select").first(),
        jump = w.locator('[aria-label="跳至条款"]'),
        q = w.locator('[aria-label="搜索条款"]');
      const active = w.locator('[aria-label="标包条款"] [aria-current="true"]');
      const title = w.getByRole("heading", { name: "第 74 项", exact: true });
      const go = (loc) => (touch ? loc.tap() : loc.click());
      const check = (ok, text) => {
        if (!ok) throw Error("assert " + text);
        out.checks.push(text);
      };
      const settle = () => p.waitForTimeout(180);
      const scale = () =>
        p.evaluate(() => {
          const nodes = [
            ...document.querySelectorAll("body,body *:not(svg *)"),
          ];
          for (const n of nodes)
            if (n.dataset.testZoom) {
              n.style.removeProperty("font-size");
              n.style.removeProperty("line-height");
            }
          const rows = nodes.map((n) => [
            n,
            parseFloat(getComputedStyle(n).fontSize),
            parseFloat(getComputedStyle(n).lineHeight),
          ]);
          for (const [n, f, l] of rows) {
            n.dataset.testZoom = "yes";
            if (f) n.style.setProperty("font-size", f * 2 + "px", "important");
            if (l)
              n.style.setProperty("line-height", l * 2 + "px", "important");
          }
          return rows.filter(
            ([n, f]) =>
              f > 0 && parseFloat(getComputedStyle(n).fontSize) > f * 1.98,
          ).length;
        });
      const shot = async (name, loc, reveal = false) => {
        stage = name;
        if (reveal)
          await loc.evaluate((n) =>
            n.scrollIntoView({ block: "start", behavior: "instant" }),
          );
        await settle();
        const path =
          base + "/" + engine + "-" + width + "-zoom-" + name + ".png";
        const metrics = await loc.evaluate((n) => {
          const r = n.getBoundingClientRect(),
            x = r.x + r.width / 2,
            y = r.y + r.height / 2,
            hit = document.elementFromPoint(x, y);
          return {
            font: getComputedStyle(n).fontSize,
            y,
            top: r.y,
            bottom: r.y + r.height,
            width: innerWidth,
            pageWidth: document.documentElement.scrollWidth,
            focused: n === document.activeElement,
            centerVisible: n.contains(hit),
          };
        });
        out.shots.push({ name, path, ...metrics });
        await p.screenshot({ path });
        check(metrics.pageWidth === metrics.width, name + " fits");
        return metrics;
      };
      stage = "lot options";
      await lot
        .locator("option")
        .filter({ hasText: "专项长标" })
        .first()
        .waitFor({ state: "attached" });
      const labels = await lot.locator("option").allTextContents();
      await lot.selectOption({
        label: labels.find((x) => x.includes("专项长标")),
      });
      stage = "select long lot";
      await jump.waitFor();
      stage = "filter row 74";
      await q.fill("#74");
      await active.waitFor();
      await p.addStyleTag({
        content:
          "*,*::after,*::before{transition:none!important;animation:none!important}",
      });
      out.scaled = await scale();
      await shot("lot", lot, true);
      await shot("search", q, true);
      await go(active);
      await title.waitFor();
      const first = await shot("title", title);
      await scale();
      const detail = await shot("detail", title);
      await go(w.getByRole("button", { name: "返回条款", exact: true }));
      const back = await shot("back", active);
      await go(w.getByRole("button", { name: "清除筛选", exact: true }));
      await jump.selectOption("74");
      await title.waitFor();
      await scale();
      const jumped = await shot("jump", title);
      await go(w.getByRole("button", { name: "返回条款", exact: true }));
      const unfiltered = await shot("return", active);
      for (const [n, m] of Object.entries({
        first,
        detail,
        back,
        jumped,
        unfiltered,
      }))
        check(m.focused && m.centerVisible, n + " focused and visible");
      check(faults.length === 0, "no exceptions");
      out.pass = true;
    } catch (err) {
      out.error = {
        stage,
        message: err.message.startsWith("assert ") ? err.message : err.name,
      };
    } finally {
      await ctx?.close();
      console.log(
        engine,
        width,
        out.pass,
        out.error || "",
        out.shots.map((s) => [
          s.name,
          s.font,
          Math.round(s.y),
          s.centerVisible,
        ]),
      );
      fs.writeFileSync(
        "tender-large.json",
        JSON.stringify(all, null, 2) + "\n",
      );
    }
  }
  await b.close();
}
if (all.some((x) => !x.pass)) process.exitCode = 1;
