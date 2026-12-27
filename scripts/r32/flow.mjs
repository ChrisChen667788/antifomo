// Run from a disposable evidence directory with the r26/session fixture.
import fs from "node:fs";
import { createRequire } from "node:module";
import assert from "node:assert/strict";
import { launch, open } from "../r26/session.mjs";
const require = createRequire(import.meta.url);
const out = [];
fs.mkdirSync("flow", { recursive: true });

for (const engine of ["chromium", "webkit"]) {
  const browser = await launch(engine);
  try {
    for (const width of [390, 1440, 320]) {
      for (const tab of ["business", "today"]) {
        const id = [engine, width, tab].join("-"),
          row = { id, checks: [] };
        out.push(row);
        let session;
        try {
          session = await open(browser, "admin", {
            width,
            height: width < 800 ? 844 : 960,
            dark: width === 390,
            touch: width < 800,
            project: null,
            tab,
          });
          const { p, faults } = session;
          const check = async (message, test) => {
            assert.ok(await test, id + " " + message);
            row.checks.push(message);
          };
          const button = (name) => p.getByRole("button", { name, exact: true });
          const press = (locator) =>
            width < 800 ? locator.tap() : locator.click();
          const search = p.getByLabel(
            tab === "business" ? "搜索商机档案" : "搜索队列",
          );
          const undo = button("撤销清除筛选");
          const focused = (locator) =>
            locator.evaluate((el) => document.activeElement === el);
          const ledger = p.locator(
            tab === "business"
              ? "[aria-label=商机列表] button[data-column=record]"
              : "[aria-label=商机工作队列] .cu-record-link",
          );
          await ledger.first().waitFor({ timeout: 15000 });
          const before = await ledger.count();
          await check("more than one row", before > 1);
          let writes = 0;
          p.on("request", (r) => {
            if (/^(POST|DELETE|PATCH|PUT)$/.test(r.method())) writes++;
          });
          await search.fill("园区");
          let stage;
          if (tab === "business") {
            stage = p.getByLabel("商机阶段筛选");
            await stage.selectOption("lead");
          }
          await check("exact search", (await ledger.count()) === 1);
          const clear =
            tab === "business" || width >= 800
              ? button("清除筛选")
              : button("重置条件");
          await press(clear);
          await undo.waitFor();
          await check("cleared results", (await ledger.count()) === before);
          await check("focus after clear", focused(search));
          await check(
            "no overflow",
            p.evaluate(
              () => document.documentElement.scrollWidth <= innerWidth,
            ),
          );
          await check(
            "visible touch target",
            undo.evaluate(
              (el, touch) =>
                el.getBoundingClientRect().height >= (touch ? 44 : 32),
              width < 800,
            ),
          );
          await p.mouse.move(0, 0);
          await p.screenshot({ path: "flow/" + id + ".png" });
          if (engine === "chromium") {
            await p.addScriptTag({
              path: require.resolve("axe-core/axe.min.js"),
            });
            const violations = await p.evaluate(async () =>
              (
                await window.axe.run(document, {
                  runOnly: {
                    type: "tag",
                    values: ["wcag2a", "wcag2aa", "wcag21aa"],
                  },
                })
              ).violations.map((v) => v.id),
            );
            await check(
              "undo accessibility " + violations.join(","),
              !violations.length,
            );
          }
          await press(undo);
          await check("restored text", (await search.inputValue()) === "园区");
          await check("restored results", (await ledger.count()) === 1);
          await check("focus after undo", focused(search));
          if (stage)
            await check(
              "restored stage",
              (await stage.inputValue()) === "lead",
            );
          await search.press("Escape");
          await button("撤销清除搜索").waitFor();
          await search.fill("未命中短语");
          await check(
            "stale undo dismissed",
            !(await button("撤销清除搜索").isVisible()),
          );
          await check(
            "no stored search",
            p.evaluate(
              () =>
                ![
                  location.href,
                  JSON.stringify(localStorage),
                  JSON.stringify(sessionStorage),
                ].some((v) => decodeURIComponent(v).includes("未命中短语")),
            ),
          );
          if (tab === "today") {
            await search.fill("园区");
            let finish;
            const paused = new Promise((resolve) => {
              finish = resolve;
            });
            let calls = 0;
            await p.route("**/api/commercial/today?*", async (route) => {
              if (route.request().method() === "GET") {
                calls++;
                await paused;
              }
              await route.fallback();
            });
            const refresh = button("刷新今日工作");
            await refresh.focus();
            await p.keyboard.press("Enter");
            await p
              .locator('[aria-label="刷新今日工作"][aria-busy=true]')
              .waitFor();
            await p.keyboard.press("Enter");
            await check(
              "rows retained during refresh",
              (await ledger.count()) === 1,
            );
            finish();
            await p
              .getByText("已刷新", { exact: true })
              .waitFor({ state: "attached" });
            await check("single refresh", calls === 1);
            await check("focus after refresh", focused(refresh));
            await check(
              "criteria after refresh",
              (await search.inputValue()) === "园区",
            );
          }
          await check("no writes", writes === 0);
          await check("no page errors", !faults.length);
        } catch (error) {
          row.error = error.message.split("\n")[0].slice(0, 150);
          row.line = error.stack?.match(/flow\.mjs:(\d+)/)?.[1];
          process.exitCode = 1;
        } finally {
          console.log(id, row.checks.length, row.error ?? "ok", row.line ?? "");
          fs.writeFileSync("flow/checks.json", JSON.stringify(out, null, 2));
          await session?.ctx.close();
        }
      }
    }
  } finally {
    await browser.close();
  }
}
