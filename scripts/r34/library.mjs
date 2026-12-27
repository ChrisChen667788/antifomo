// Change tabs with two overlapping permission reads. Intercept only the
// synthetic entry in this isolated browser. No project mutation or paste.
import { launch, open, api } from "../r26/session.mjs";
import assert from "node:assert/strict";
import { mkdirSync, writeFileSync } from "node:fs";
const rows = [];
mkdirSync("library", { recursive: true });
const row = {
  id: "synthetic-access",
  revision: 2,
  usable: true,
  review_state: "approved",
  data: {
    title: "演练 · 非标付款说明",
    body: "演练正文，仅授权时可见。",
    scenario: "演练",
    owner_id: "synthetic-owner",
    product_version: "1",
    approval: "approved",
    expires_at: "2099-12-31",
    usage_scope: "space",
    sources: [],
  },
};
const endpoint = "/api/commercial/knowledge-entries";
const detail = endpoint + "/" + row.id + "/revisions/2";
for (const engine of ["chromium", "webkit"]) {
  const b = await launch(engine);
  try {
    for (const width of [1440, 390]) {
      const { p, ctx, faults } = await open(b, "admin", {
        tab: "business",
        tool: "library",
        project: "deal",
        width,
        height: width === 390 ? 844 : 960,
        dark: width === 390,
        touch: width === 390,
      });
      const name = engine + "-" + width;
      let writes = 0,
        reads = 0;
      try {
        p.setDefaultTimeout(15000);
        const back = () =>
          p.evaluate(() =>
            document.dispatchEvent(new Event("visibilitychange")),
          );
        const list = p.getByRole("button", { name: "答案库", exact: true });
        const rival = p.getByRole("button", {
          name: "竞品与伙伴",
          exact: true,
        });
        await list.waitFor();
        const search = p.getByRole("search", { name: "方案资料检索" });
        const go = search.getByRole("button", { name: "检索", exact: true });
        await go.waitFor();
        const sizes = await go.evaluate((el) => {
          const input = el.closest("form").querySelector("input");
          const size = parseFloat(getComputedStyle(el).fontSize);
          const measure = (factor) => {
            el.style.setProperty("font-size", size * factor + "px", "important");
            const range = document.createRange();
            range.selectNodeContents(el.lastChild);
            const rect = el.getBoundingClientRect();
            return {
              lines: range.getClientRects().length,
              fits: rect.left >= input.getBoundingClientRect().right &&
                rect.right <= innerWidth && el.scrollWidth <= el.clientWidth + 1 &&
                document.documentElement.scrollWidth <= innerWidth + 1,
            };
          };
          const checks = [measure(1), measure(2)];
          el.style.removeProperty("font-size");
          return checks;
        });
        for (const size of sizes) {
          assert.equal(size.lines, 1);
          assert.ok(size.fits, name + " search control overflows");
        }
        const holds = [];
        await p.route("**/*", async (route) => {
          const req = route.request(),
            url = new URL(req.url());
          if (!["GET", "HEAD", "OPTIONS"].includes(req.method())) {
            writes++;
            return route.abort();
          }
          if (url.origin !== api || req.method() !== "GET")
            return route.fallback();
          const respond = (json, status = 200) =>
            route.fulfill({
              status,
              json,
              headers: {
                "access-control-allow-origin": new URL(p.url()).origin,
              },
            });
          if (url.pathname === endpoint)
            return respond({ items: [row], total: 1 });
          if (url.pathname !== detail) return route.fallback();
          const index = ++reads;
          if (index === 1) return respond(row);
          await new Promise((resolve) => holds.push(resolve));
          if (index === 3) return respond({ detail: "withdrawn" }, 404);
          return respond(row);
        });
        await rival.click();
        await list.click();
        await p.getByRole("button", { name: /演练 · 非标付款说明/ }).click();
        const body = p.getByText(row.data.body, { exact: true });
        const status = p.getByText("正在核对条目访问权限…", { exact: true });
        await body.waitFor();
        const pending = async (n) => {
          const found = p.waitForRequest(
            (r) => new URL(r.url()).pathname === detail && r.method() === "GET",
          );
          await back();
          await found;
          await status.waitFor();
          assert.equal(await body.count(), 0);
          for (let i = 0; i < 100 && holds.length < n; i++)
            await p.waitForTimeout(30);
          assert.equal(holds.length, n);
        };
        await pending(1);
        await status.evaluate((el) => el.scrollIntoView({ block: "center" }));
        await p.screenshot({ path: "library/" + name + "-pending.png" });
        await pending(2);
        const release = async (i) => {
          const response = p.waitForResponse(
            (r) =>
              new URL(r.url()).pathname === detail &&
              r.request().method() === "GET",
          );
          holds[i]();
          await (await response).finished();
        };
        await release(0);
        await p.evaluate(
          () =>
            new Promise((done) =>
              requestAnimationFrame(() => requestAnimationFrame(() => done())),
            ),
        );
        assert.ok(await status.isVisible());
        assert.equal(await body.count(), 0);
        await release(1);
        await status.waitFor({ state: "hidden" });
        assert.equal(await body.count(), 0);
        assert.equal(reads, 3);
        assert.equal(writes, 0);
        assert.deepEqual(faults, []);
        rows.push({
          engine,
          width,
          reads,
          writes,
          searchLabelChecks: sizes.length,
          staleIgnored: true,
          withdrawn: true,
        });
        console.log(name, "permission recheck passed");
      } finally {
        await ctx.close();
      }
    }
  } finally {
    await b.close();
  }
}
writeFileSync("library/checks.json", JSON.stringify(rows, null, 2) + "\n");
