import { launch, open } from "../r26/session.mjs";
import fs from "node:fs";
import assert from "node:assert/strict";
const all = [];
async function run(engine) {
  const b = await launch(engine);
  const row = { engine, verified: [] };
  all.push(row);
  let ctx;
  try {
    const s = await open(b, "admin", {
      width: 1440,
      height: 960,
      dark: engine === "webkit",
    });
    ctx = s.ctx;
    const p = s.p;
    p.setDefaultTimeout(7000);
    const divider = p.getByRole("separator", { name: "商机队列宽度" }),
      rail = p.locator("#r21-queue"),
      collapse = p.locator(".r23-rail-toggle");
    const tick = () => p.waitForTimeout(140);
    const expected = async (n, id) => {
      await tick();
      await p
        .waitForFunction(
          (n) => document.querySelector("#r21-queue")?.offsetWidth === n,
          n,
          { timeout: 2800 },
        )
        .catch(() => {});
      const width = await rail.evaluate((e) => e.offsetWidth);
      const measured = await divider.getAttribute("aria-valuenow");
      assert.equal(width, n, id + "/" + width);
      assert.equal(+measured, n);
      assert(
        await p.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
      );
      row.verified.push(id);
    };
    const stored = () =>
      p.evaluate(() => localStorage.getItem("af.project-rail.width.v1"));
    await divider.waitFor();
    await expected(281, "default");
    await divider.focus();
    await p.keyboard.press("ArrowRight");
    await expected(289, "arrow");
    await p.keyboard.press("Shift+ArrowLeft");
    await expected(288, "fine");
    await p.keyboard.press("End");
    await expected(448, "max");
    await p.keyboard.press("Home");
    await expected(232, "min");
    await p.keyboard.press("Enter");
    assert.equal(await stored(), null);
    await expected(281, "reset");
    await p.mouse.move(281, 360);
    await p.mouse.down();
    await p.mouse.move(381, 360, { steps: 5 });
    await expected(381, "preview");
    assert.equal(await stored(), null);
    await p.screenshot({ path: "divider-" + engine + "-preview.png" });
    await p.keyboard.press("Escape");
    await p.mouse.up();
    await expected(281, "cancel");
    await p.mouse.move(281, 360);
    await p.mouse.down();
    await p.mouse.move(401, 360, { steps: 5 });
    await p.mouse.up();
    await expected(401, "drag");
    assert.equal(await stored(), "401");
    await collapse.click();
    await tick();
    assert(!(await divider.isVisible()));
    assert(!(await rail.isVisible()));
    await collapse.click();
    await expected(401, "expand");
    await p.setViewportSize({ width: 950, height: 700 });
    await expected(342, "clamp");
    await p.setViewportSize({ width: 390, height: 844 });
    await tick();
    assert(!(await divider.isVisible()));
    await p.setViewportSize({ width: 1440, height: 960 });
    await expected(401, "restore");
    await p.mouse.click(401, 90);
    const selector = p.getByRole("group", { name: "商机队列宽度" });
    await selector.waitFor();
    await p.screenshot({ path: "divider-" + engine + "-widths.png" });
    await selector.getByRole("button", { name: "紧凑" }).click();
    await expected(232, "compact via click");
    await p.keyboard.press("Space");
    await selector.waitFor();
    await p.keyboard.press("ArrowDown");
    assert(
      await selector
        .getByRole("button", { name: "紧凑" })
        .evaluate((e) => e === document.activeElement),
    );
    await p.keyboard.press("ArrowUp");
    assert(
      await selector
        .getByRole("button", { name: "加宽" })
        .evaluate((e) => e === document.activeElement),
    );
    row.verified.push("arrow menu wrap");
    await p.keyboard.press("Escape");
    assert(await divider.evaluate((e) => e === document.activeElement));
    assert(!(await selector.isVisible()));
    row.verified.push("popup cancel");
    await p.mouse.dblclick(232, 270);
    await expected(281, "double-click reset");
    assert.equal(await stored(), null);
    await p.mouse.move(281, 425);
    await p.mouse.down();
    await p.mouse.move(355, 430, { steps: 8 });
    await p.mouse.up();
    await expected(355, "persist");
    await p.reload();
    const sign = p.locator('[autocomplete="username"]');
    await sign.waitFor({ timeout: 12000 });
    const { fixture } = await import("../r26/session.mjs");
    await sign.fill(fixture.admin.username);
    await p.fill("input[type=password]", fixture.admin.password);
    await p.getByRole("button", { name: "登录", exact: true }).click();
    await expected(355, "reload");
    row.pass = true;
    row.errors = s.faults;
  } catch (e) {
    row.issue = e.message.split("\n")[0].slice(0, 95);
    row.trace = e.stack.match(/divider-ui.mjs:(\d+)/)?.[1];
    process.exitCode = 1;
  } finally {
    if (ctx) await ctx.close();
    await b.close();
    console.log(row);
    fs.writeFileSync("divider-ui.json", JSON.stringify(all, null, 2));
  }
}
for (const engine of ["chromium", "webkit"]) await run(engine);

if (all.some((r) => !r.pass || r.errors.length)) process.exitCode = 1;
