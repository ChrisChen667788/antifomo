import { launch, open } from "./session.mjs";
import fs from "node:fs";
const results = [];
for (let engine of ["chromium", "webkit"]) {
  const b = await launch(engine);
  try {
    let { ctx, p, faults } = await open(b, "admin", {
      tab: "business",
      project: null,
    });
    const check = async (reason, value) => {
      results.push({ engine, reason, ok: value });
      console.log(engine, reason, value);
      if (!value) throw Error(reason);
    };
    const field = p.locator('input[aria-label="搜索商机档案"]');
    const btn = (name) => p.getByRole("button", { name, exact: true }).first();
    const value = async (expected) => {
      await field.waitFor();
      await p
        .waitForFunction(
          (t) =>
            document.querySelector('input[aria-label="搜索商机档案"]')
              ?.value === t,
          expected,
          { timeout: 2500 },
        )
        .catch(() => {});
      return (await field.inputValue()) === expected;
    };
    await field.fill("园区");
    await btn("紧凑行").click();
    await check(
      "unique row",
      (await p
        .locator("[aria-label=商机列表] button[data-return-focus]")
        .count()) === 1,
    );
    await btn("情报雷达").click();
    await p.waitForURL(/tab=intelligence/);
    await btn("商机档案").click();
    await check("filter after sidebar roundtrip", await value("园区"));
    await check(
      "density after sidebar",
      (await btn("紧凑行").getAttribute("aria-pressed")) === "true",
    );
    await field.fill("门店");
    await p.goBack();
    await p.waitForURL(/tab=intelligence/);
    await p.goBack();
    await check("history previous query", await value("园区"));
    await p.goForward();
    await p.waitForURL(/tab=intelligence/);
    await p.goForward();
    await check("history latest query", await value("门店"));
    await field.fill("园区");
    await field.press("Enter");
    const back = p
      .getByRole("button", { name: /返回商机列表|返回上一页/ })
      .first();
    await back.waitFor();
    await back.click();
    await check("return from unique detail", await value("园区"));
    await check(
      "private screen state",
      await p.evaluate(
        () =>
          !decodeURIComponent(
            location.href + JSON.stringify(history.state),
          ).includes("园区"),
      ),
    );
    await check("no page errors", !faults.length);
    await ctx.close();
  } catch (e) {
    console.log(e.message.slice(0, 360));
    process.exitCode = 1;
  } finally {
    await b.close();
    fs.writeFileSync("filter.json", JSON.stringify(results, null, 2));
  }
}
