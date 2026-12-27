// Focus and failure checks in a disposable session. Never touch a system
// clipboard, press a confirmation, or submit a change.
import assert from "node:assert/strict";
import { mkdirSync, writeFileSync, readFileSync } from "node:fs";
import { launch, open } from "../r26/session.mjs";
const rows = [];
const audit = JSON.parse(readFileSync("launch/index.json", "utf8"));
assert.equal(new Set(audit.map((s) => s.name)).size, 102);
assert.ok(
  audit.every(
    (s) => s.errors.length === 0 && s.axe.length === 0 && s.label?.trim(),
  ),
);
mkdirSync("admin", { recursive: true });
for (const engine of ["chromium", "webkit"]) {
  const browser = await launch(engine);
  try {
    for (const width of [390, 1440, 320]) {
      const touch = width <= 390;
      for (const tab of ["members", "quality"]) {
        const { ctx, p, faults } = await open(browser, "admin", {
          tab,
          project: null,
          width,
          touch,
          dark: width === 390,
          height: touch ? 844 : 960,
        });
        const prefix = engine + "-" + width + "-" + tab;
        let writes = 0;
        try {
          p.setDefaultTimeout(12000);
          await p.route("**/*", (route) => {
            if (["GET", "HEAD", "OPTIONS"].includes(route.request().method()))
              return route.fallback();
            writes++;
            return route.abort();
          });
          const press = async (locator) => {
            if (touch) await locator.tap();
            else {
              await locator.focus();
              await locator.press("Enter");
            }
          };
          const checkFocus = async (locator) => {
            await locator.waitFor();
            await p.waitForFunction(
              (el) => el === document.activeElement,
              await locator.elementHandle(),
            );
          };
          const capture = async (label, el) => {
            await el.evaluate((n) =>
              n.scrollIntoView({ block: "center", behavior: "instant" }),
            );
            assert.ok(
              await p.evaluate(
                () => document.documentElement.scrollWidth <= innerWidth,
              ),
              prefix + " " + label,
            );
            await p.screenshot({
              path: "admin/" + prefix + "-" + label + ".png",
            });
          };
          if (tab === "members") {
            const row = p.locator('li[data-role="editor"]').first();
            const reveal = row.getByRole("button", { name: /查看完整编号/ });
            await press(reveal);
            const number = row.locator("code[tabindex]");
            await number.waitFor();
            const identifier = await number.textContent();
            assert.ok(identifier.length > 12);
            await p.evaluate(() => {
              Object.defineProperty(navigator, "clipboard", {
                configurable: true,
                value: {
                  writeText: async () => {
                    throw new Error("denied in isolated test");
                  },
                },
              });
            });
            const copy = row.getByRole("button", {
              name: "复制编号",
              exact: true,
            });
            await press(copy);
            await row.getByText(/无法自动复制/).waitFor();
            await capture("fallback", number);
            await copy.press("Escape");
            await checkFocus(reveal);
            const revoke = row.getByRole("button", {
              name: "撤销权限",
              exact: true,
            });
            await press(revoke);
            const dialog = p.getByRole("alertdialog", {
              name: "确认撤销空间权限",
            });
            const keep = dialog.getByRole("button", { name: "保留权限" });
            await checkFocus(keep);
            assert.ok(
              await dialog
                .locator("code")
                .evaluate((el, id) => el.textContent === id, identifier),
            );
            await capture("keep", dialog);
            await keep.press("Escape");
            await checkFocus(revoke);
            assert.equal(await dialog.count(), 0);
          } else {
            const form = p
              .locator("form.cu-project-form")
              .filter({
                has: p.getByRole("progressbar", { name: "已填写必填项" }),
              })
              .first();
            const progress = form.getByRole("progressbar");
            const jump = form.getByRole("button", { name: /定位待填项/ });
            await capture("progress", progress);
            const count = await progress.evaluate((el) => [el.value, el.max]);
            await press(jump);
            const field = form.locator(
              "textarea:focus,input:focus,select:focus",
            );
            await field.waitFor();
            assert.equal(await field.inputValue(), "");
            await field.fill("独立环境，保留原材料并由负责人完成复核。");
            await p.waitForFunction(
              ([el, n]) => el.value === n,
              [await progress.elementHandle(), count[0] + 1],
            );
            await capture("complete", progress);
          }
          assert.deepEqual(faults, []);
          assert.equal(writes, 0);
          rows.push({ engine, width, tab, writes, ok: true });
          console.log(prefix, "pass");
        } finally {
          await ctx.close();
        }
      }
    }
  } finally {
    await browser.close();
  }
}
writeFileSync("admin/results.json", JSON.stringify(rows, null, 2) + "\n");
