// Run from a disposable commercial fixture. No settings are submitted.
import { launch, open } from "../r26/session.mjs";
import { createRequire } from "node:module";
import fs from "node:fs";
import assert from "node:assert/strict";
const require = createRequire(import.meta.url);
const rows = [];
fs.mkdirSync("admin", { recursive: true });
const panels = {
  profile: "组织名称",
  members: "搜索成员",
  runs: "当前空间暂无运行记录。",
  migration: "暂无迁移批次。",
  quality: "统计窗口",
};
for (const engine of ["chromium", "webkit"]) {
  const browser = await launch(engine);
  try {
    const jobs = [1440, 390, 320].flatMap((width) =>
      Object.keys(panels).map((tab) => ({ tab, width })),
    );
    async function probe() {
      while (jobs.length) {
        const { tab, width } = jobs.shift(),
          name = engine + "-" + tab + "-" + width;
        const { p, ctx, faults } = await open(browser, "admin", {
          width,
          height: width === 1440 ? 960 : 844,
          touch: width < 800,
          dark: width === 390,
          project: null,
          tab,
        });
        try {
          p.setDefaultTimeout(12000);
          const checks = [];
          const test = (message, ok) => {
            assert.ok(ok, name + " " + message);
            checks.push(message);
          };
          const button = (label) =>
            p.getByRole("button", { name: label, exact: true });
          const snap = async (suffix) => {
            await p.mouse.move(0, 0);
            await p.screenshot({ path: "admin/" + name + suffix + ".png" });
            test(
              "fit" + suffix,
              await p.evaluate(
                () => document.documentElement.scrollWidth === innerWidth,
              ),
            );
          };
          const title = panels[tab];
          await (
            tab === "quality"
              ? p.getByRole("combobox", { name: title })
              : ["profile", "members"].includes(tab)
                ? p.getByLabel(title, { exact: true })
                : p.getByText(title, { exact: true })
          )
            .first()
            .waitFor();
          if (tab === "quality") await p.locator("[data-gate]").waitFor();
          if (tab === "members")
            await p.locator('[aria-label="成员与权限"]').waitFor();
          await snap("");
          if (tab === "profile") {
            await button("添加研究主题").click();
            const subject = p.getByLabel("主题2名称", { exact: true });
            await subject.waitFor();
            await p.waitForSelector("input:focus");
            test(
              "focus new topic",
              await subject.evaluate((el) => el === document.activeElement),
            );
            await subject.fill("隔离演练主题");
            await button("移除主题 2").click();
            await button("撤销移除").click();
            test("undo name", (await subject.inputValue()) === "隔离演练主题");
            await p.waitForFunction(
              () => document.activeElement?.value === "隔离演练主题",
            );
            const timing = p.getByLabel("时机", { exact: true });
            await timing.fill(String(Number(await timing.inputValue()) + 5));
            await p.locator("[data-bad=true]").waitFor();
            await snap("-weights");
          } else if (tab === "members") {
            const q = p.getByLabel("搜索成员", { exact: true });
            await q.fill("no_such_user_r28");
            await button("清除筛选").click();
            test(
              "search refocus",
              await q.evaluate((el) => el === document.activeElement),
            );
            await q.press("ArrowDown");
            test(
              "first editable",
              await button("修改权限")
                .first()
                .evaluate((el) => el === document.activeElement),
            );
            await p.keyboard.press("Escape");
            test(
              "escape search",
              await q.evaluate((el) => el === document.activeElement),
            );
            await button("修改权限").first().click();
            await p.getByText(/当前权限 ·/).waitFor();
            await snap("-edit");
            await button("取消").click();
          } else if (tab === "quality") {
            await p
              .getByRole("combobox", { name: "统计窗口" })
              .selectOption("7");
            await button("刷新看板").evaluate((el) => el.focus());
            await p.waitForFunction(() =>
              Array.from(document.querySelectorAll("button")).some(
                (el) => el.textContent.trim() === "刷新看板" && !el.disabled,
              ),
            );
            test(
              "no stale warning",
              !(await p.getByText(/以下指标仍为/).isVisible()),
            );
          }
          if (engine === "chromium") {
            await p.addScriptTag({
              path: require.resolve("axe-core/axe.min.js"),
            });
            const issues = await p.evaluate(async () =>
              (
                await window.axe.run(document, {
                  runOnly: {
                    type: "tag",
                    values: ["wcag2a", "wcag2aa", "wcag21aa"],
                  },
                })
              ).violations.map((x) => [x.id, x.nodes.map((n) => n.target)]),
            );
            test("axe " + JSON.stringify(issues), issues.length === 0);
          }
          test("no uncaught errors", !faults.length);
          rows.push({ name, checks });
          fs.writeFileSync("admin/checks.json", JSON.stringify(rows, null, 2));
          console.log(name, checks.length);
        } finally {
          await ctx.close();
        }
      }
    }
    await Promise.all([probe(), probe()]);
  } finally {
    await browser.close();
  }
}
