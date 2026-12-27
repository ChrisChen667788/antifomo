import { open, launch } from "../r26/session.mjs";
import fs from "node:fs";
import { createRequire } from "node:module";
const req = createRequire(import.meta.url);
const axePath = req.resolve("axe-core/axe.min.js");
const out = [];
const save = () =>
  fs.writeFileSync("list-checks.json", JSON.stringify(out, null, 2));
const wait = (p) => p.waitForTimeout(180);
for (const engine of process.argv.slice(2).length
  ? process.argv.slice(2)
  : ["chromium", "webkit"]) {
  const b = await launch(engine);
  try {
    for (const width of [1440, 1024, 390, 320, 768, 1280]) {
      const row = { engine, width, checks: [], axe: [], errors: [] };
      out.push(row);
      let ctx;
      try {
        const touch = width <= 768,
          dark = [390, 1280].includes(width),
          height = width <= 400 ? 844 : 960;
        const data = await open(b, "admin", {
          project: null,
          tab: "business",
          width,
          height,
          touch,
          dark,
        });
        ctx = data.ctx;
        const { p, faults } = data;
        const btn = (name) =>
          p.getByRole("button", { name, exact: true }).first();
        const shot = async (stage) => {
          await wait(p);
          await p.screenshot({
            path: "list-" + engine + "-" + width + "-" + stage + ".png",
          });
        };
        const verify = (name, ok) => {
          if (!ok) throw Error(name);
          row.checks.push(name);
        };
        const field = p.locator("[aria-label=搜索商机档案]");
        const rows = p.locator(
          "[aria-label=商机列表] button[data-column=record]",
        );
        const focused = (el) =>
          el.evaluate((e) => e === document.activeElement);
        const exec = async (el) => (touch ? el.tap() : el.click());
        await rows.first().waitFor();
        const fit = async (stage) =>
          verify(
            "fit " + stage,
            await p.evaluate(
              () =>
                document.documentElement.scrollWidth <= innerWidth &&
                [...document.querySelectorAll("dialog")].every(
                  (el) => el.scrollWidth <= el.clientWidth + 1,
                ),
            ),
          );
        const audit = async (stage) => {
          if (engine !== "chromium" || ![1440, 390].includes(width)) return;
          if (!(await p.evaluate(() => !!window.axe)))
            await p.addScriptTag({ path: axePath });
          const v = await p.evaluate(async () => {
            const a = await window.axe.run(document, {
              runOnly: {
                type: "tag",
                values: ["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"],
              },
            });
            return a.violations.map((r) => [
              r.id,
              r.nodes[0].target,
              r.nodes[0].failureSummary,
            ]);
          });
          row.axe.push({ stage, v });
        };
        const zoom = async () =>
          p.evaluate(() => {
            let fields = [
              ...document.querySelectorAll("body,body *:not(svg *)"),
            ].map((el) => [
              el,
              parseFloat(getComputedStyle(el).fontSize),
              parseFloat(getComputedStyle(el).lineHeight),
            ]);
            for (let [e, f, l] of fields) {
              if (!e.dataset.zoom) {
                if (f)
                  e.style.setProperty("font-size", f * 2 + "px", "important");
                if (l)
                  e.style.setProperty("line-height", l * 2 + "px", "important");
                e.dataset.zoom = "yes";
              }
            }
          });
        await shot("base");
        await fit("base");
        await audit("base");
        await field.focus();
        await p.keyboard.press("ArrowDown");
        verify("search to first", await focused(rows.first()));
        await p.keyboard.press("End");
        verify("end", await focused(rows.last()));
        await p.keyboard.press("Home");
        verify("home", await focused(rows.first()));
        await p.keyboard.press("ArrowRight");
        const dialog = p.getByRole("dialog");
        await dialog.waitFor();
        await p.keyboard.press("ArrowRight");
        await shot("peek");
        await fit("peek");
        await audit("peek");
        verify(
          "step from selected",
          (await dialog.innerText()).includes("2 /"),
        );
        await p.keyboard.press("Escape");
        verify("return last viewed", await focused(rows.nth(1)));
        await p.keyboard.press("Escape");
        verify("row to search", await focused(field));
        await field.fill("园区");
        await btn("紧凑行").click();
        await shot("filter");
        verify("one result", (await rows.count()) === 1);
        await exec(btn("清除筛选"));
        verify("reset focus", await focused(field));
        await p.locator("[aria-label=商机排序]").selectOption("due");
        await shot("sort");
        await audit("sort");
        await fit("sort");
        if (width === 390 || width === 1440 || width === 320) {
          await zoom();
          await wait(p);
          await shot("zoom");
          await fit("zoom");
          await exec(btn("速览第 1 项"));
          await dialog.waitFor();
          await zoom();
          await wait(p);
          await shot("zoompeek");
          await fit("zoompeek");
          await exec(btn("关闭速览"));
          verify(
            "restore focus to preview opener",
            await focused(btn("速览第 1 项")),
          );
        }
        await exec(btn("客户主体"));
        await p.locator("[aria-label=客户主体列表]").waitFor();
        await shot("customer");
        await fit("customer");
        verify("no page faults", faults.length === 0);
      } catch (e) {
        row.errors.push(e.message.split("\n")[0].slice(0, 115));
      } finally {
        await ctx?.close();
        console.log(
          engine,
          width,
          row.checks.length,
          row.errors,
          JSON.stringify(row.axe).slice(0, 225),
        );
        save();
      }
    }
  } finally {
    await b.close();
  }
}

if (out.some((r) => r.errors.length || r.axe.some((a) => a.v.length)))
  process.exitCode = 1;
