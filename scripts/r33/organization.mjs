// UI permission checks with a local, synthetic role response only.
// No server-side authorization or tenant isolation claim is made here.
import assert from "node:assert/strict";
import { mkdirSync, writeFileSync } from "node:fs";
import { launch, open, api } from "../r26/session.mjs";

const rows = [];
mkdirSync("org-ui", { recursive: true });
for (const engine of ["chromium", "webkit"]) {
  const b = await launch(engine);
  try {
    for (const width of [1440, 390, 320]) {
      const en = width === 320;
      const { ctx, p, faults } = await open(b, "admin", {
        tool: "people",
        width,
        en,
        height: width === 1440 ? 960 : 844,
        touch: width < 500,
        dark: width === 390,
      });
      try {
        p.setDefaultTimeout(15000);
        let role = "manager";
        let writes = 0;
        const t = (cn, english) => (en ? english : cn);
        await p.route("**/*", (r) => {
          if (!["GET", "HEAD", "OPTIONS"].includes(r.request().method())) {
            writes++;
            return r.abort();
          }
          const url = new URL(r.request().url());
          if (url.origin !== api || !url.pathname.endsWith("/organizations"))
            return r.fallback();
          if (r.request().method() !== "GET") return r.fallback();
          return r.fulfill({
            headers: {
              "access-control-allow-origin": new URL(p.url()).origin,
              "access-control-allow-credentials": "true",
            },
            json: {
              role,
              owner: role === "manager",
              revision: 2,
              authority_revision: 3,
              organizations: [
                { id: "demo05", name: t("华东协作组（演示）", "East (demo)") },
              ],
              organization: "demo05",
            },
          });
        });
        const panel = p.getByRole("article").filter({
          has: p.getByRole("heading", {
            name: t("组织与伙伴", "Organisations & partners"),
            exact: true,
          }),
        });
        const button = (name) =>
          panel.getByRole("button", { name, exact: true });
        const shot = async () => {
          await panel.evaluate((el) =>
            window.scrollBy({
              top:
                el.getBoundingClientRect().top - (innerWidth < 500 ? 18 : 104),
              behavior: "instant",
            }),
          );
          await p.evaluate(() => document.fonts.ready);
          await p.waitForTimeout(180);
          assert.ok(
            await p.evaluate(
              () => document.documentElement.scrollWidth <= innerWidth + 1,
            ),
          );
          const path = "org-ui/" + [engine, width, role].join("-") + ".png";
          await p.screenshot({ path });
          rows.push({ engine, width, role, path });
        };
        await button(t("查看组织工作区", "Open organisations")).click();
        const finder = panel.locator('input[type="search"]');
        const undo = button(t("撤回临时授权", "Revoke access"));
        await finder.fill(t("revoke", "撤回临时授权"));
        await undo.waitFor();
        assert.equal(
          await panel.getByRole("group").getByRole("button").count(),
          1,
        );
        await shot();
        await finder.press("Escape");
        assert.equal(await finder.inputValue(), "");
        assert.ok(await finder.evaluate((e) => e === document.activeElement));
        role = "partner";
        await button(t("重新读取组织", "Reload organisations")).click();
        await button(t("提交补件", "Supply evidence")).waitFor();
        await panel
          .getByText(
            t("外部伙伴 · 授权版本3", "External partner · Authority v3"),
            { exact: true },
          )
          .waitFor();
        assert.equal(await finder.count(), 0);
        assert.equal(await undo.count(), 0);
        assert.equal(
          await panel.getByRole("group").getByRole("button").count(),
          3,
        );
        assert.equal(
          await button(t("发起权限复核", "Start access review")).count(),
          0,
        );
        await shot();
        assert.equal(writes, 0);
        assert.deepEqual(faults, []);
        console.log(engine, width, "manager, partner ok");
      } finally {
        await ctx.close();
      }
    }
  } finally {
    await b.close();
  }
}
writeFileSync("org-ui/results.json", JSON.stringify(rows, null, 2));
