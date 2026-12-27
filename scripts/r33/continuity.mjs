// Run in an R26 fixture after seeding a deal with an introduction chain.
// Only the disposable account signs in. Never change project records.
import assert from "node:assert/strict";
import { mkdirSync, writeFileSync } from "node:fs";
import { launch, open } from "../r26/session.mjs";

const result = [];
mkdirSync("continuity", { recursive: true });
for (const engine of ["chromium", "webkit"]) {
  const browser = await launch(engine);
  try {
    for (const tab of ["collaboration", "today"]) {
      const { p, ctx, faults } = await open(browser, "admin", {
        tab,
        project: tab === "today" ? null : "deal",
      });
      p.setDefaultTimeout(15000);
      const writes = [];
      p.on("request", (request) => {
        if (!["GET", "HEAD", "OPTIONS"].includes(request.method()))
          writes.push(request.method());
      });
      const checks = [];
      const verify = (name, ok) => {
        assert.ok(ok, engine + " " + tab + " " + name);
        checks.push(name);
      };
      const focused = (el) =>
        el.evaluate((node) => node === document.activeElement);
      if (tab === "today") {
        const search = p.getByLabel("搜索队列", { exact: true });
        const row = p.locator(".cu-ledger tr:has([data-reason])").first();
        const trigger = row.locator("[data-reason]");
        const title = row.locator(".cu-record-link");
        await title.waitFor();
        await search.focus();
        await p.keyboard.press("ArrowDown");
        verify("search to row", await focused(title));
        await p.keyboard.press("ArrowRight");
        await p.locator(".cu-queue-basis").waitFor();
        verify("peek without focus loss", await focused(title));
        await p.keyboard.press("ArrowRight");
        verify(
          "idempotent peek",
          (await trigger.getAttribute("aria-expanded")) === "true",
        );
        await p.keyboard.press("Escape");
        await p.locator(".cu-queue-basis").waitFor({ state: "hidden" });
        await p.keyboard.press("Escape");
        verify("back to queue search", await focused(search));
      } else {
        const filter = p.getByLabel("搜索商机", { exact: true });
        const list = p.locator("#r21-queue nav button");
        const first = list.first();
        const last = list.last();
        await first.waitFor();
        await filter.focus();
        await p.keyboard.press("ArrowDown");
        verify("search to project list", await focused(first));
        await p.keyboard.press("End");
        verify("last project", await focused(last));
        await p.keyboard.press("Escape");
        verify("back to project search", await focused(filter));
        const origin = p.getByRole("button", { name: /^定位引荐人/ }).first();
        await origin.waitFor();
        await origin.click();
        const back = p.getByRole("button", { name: "返回引荐路径" });
        await back.waitFor();
        verify(
          "introducer receives focus",
          await back.evaluate(
            (el) =>
              el.closest("li[data-review-item]") === document.activeElement,
          ),
        );
        await back.click();
        verify("return to exact link", await focused(origin));
        await origin.evaluate((el) => el.scrollIntoView({ block: "center" }));
        await p.locator(".r23-strip[data-pinned] .desk-context").waitFor();
        verify(
          "sticky project context",
          (await p.locator(".desk-context").innerText()) ===
            (await p.locator("main h1").innerText()),
        );
        await p.mouse.move(1, 1);
        await p.screenshot({ path: "continuity/" + engine + "-path.png" });
        await p.keyboard.press("Control+k");
        const dialog = p.locator("dialog.af-switch[open]");
        await dialog.getByRole("button", { name: "商机", exact: true }).click();
        const search = dialog.getByRole("combobox");
        await search.fill("客户推进");
        await dialog.getByRole("button", { name: /查看全部结果/ }).click();
        verify(
          "query survives scope recovery",
          (await search.inputValue()) === "客户推进" && (await focused(search)),
        );
        verify(
          "exact label ranked first",
          (await dialog.getByRole("option").first().innerText()).includes(
            "客户推进",
          ),
        );
        await p.keyboard.press("Escape");
      }
      verify("no project writes", writes.length === 0);
      verify("no browser errors", faults.length === 0);
      result.push({ engine, tab, checks });
      writeFileSync("continuity/summary.json", JSON.stringify(result, null, 2));
      console.log(engine, tab, checks.length);
      await ctx.close();
    }
  } finally {
    await browser.close();
  }
}
