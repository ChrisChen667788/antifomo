// Local-only rehearsal across two real browser tabs on the same migrated project.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createRequire } from "node:module";
import { createInterface } from "node:readline";
import { mkdir, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { exercise } from "./enterprise_desk.mjs";
const pw = createRequire(import.meta.url)(
  process.env.R26_PLAYWRIGHT || "playwright",
);
assert(
  process.env.AF_ENTERPRISE_TEST === "1" &&
    process.env.WECHAT_AGENT_AUTO_START === "false" &&
    process.argv[2],
);
const dest = resolve(process.argv[2]);
await mkdir(dest);
const server = spawn(
  process.env.AF_ENTERPRISE_PYTHON || "backend/.venv311/bin/python",
  ["scripts/next_wave/enterprise_browser.py"],
  { stdio: ["pipe", "pipe", "inherit"] },
);
const results = [];
const at = (p, k) => p.locator('[data-desk="' + k + '"]');
async function done(p) {
  await p.waitForFunction(
    () => !document.getElementById("notice").textContent.includes("正在核对"),
  );
}
async function post(p, status = 200) {
  const res = p.waitForResponse((r) => r.request().method() === "POST");
  await p.locator("#verify button[value=proceed]").click();
  assert.equal((await res).status(), status);
  await done(p);
}
async function compare(p) {
  const res = p.waitForResponse(
    (r) =>
      r.request().method() === "GET" && r.url().endsWith("/enterprise/desk"),
  );
  await at(p, "compare").click();
  assert.equal((await res).status(), 200);
  await done(p);
}
async function addOpinion(p) {
  await at(p, "go-opinions").click();
  await p.locator(".ad-opinion summary").click();
  await p.locator(".ad-opinion input").fill("C4");
  await p.locator(".ad-opinion textarea").fill("Clarify support hours");
  await at(p, "opinion").click();
  await post(p);
}
try {
  const line = (
    await createInterface({ input: server.stdout })
      [Symbol.asyncIterator]()
      .next()
  ).value;
  if (!line) throw Error("no isolated fixture");
  const { port, project, token } = JSON.parse(line),
    origin = "http://127.0.0.1:" + port;
  for (const engine of ["chromium", "webkit"]) {
    const browser = await pw[engine].launch({ headless: true });
    const errors = [];
    try {
      const context = await browser.newContext({
        viewport: { width: 1380, height: 900 },
        colorScheme: engine === "webkit" ? "dark" : "light",
      });
      await context.route("**/*", (r) =>
        new URL(r.request().url()).origin === origin ? r.continue() : r.abort(),
      );
      async function login(p) {
        p.setDefaultTimeout(52000);
        p.on("pageerror", () => errors.push("page_error"));
        await p.goto(origin + "/console");
        await p.locator("#project").fill(project);
        await p.locator("#token").fill(token);
        await p.locator("#connect button").click();
        await p.locator("#workspace").waitFor();
        await done(p);
      }
      const a = await context.newPage();
      await login(a);
      if (engine === "chromium") {
        for (const name of ["预检演练样本", "登记客户与合同"]) {
          const fold = a.locator("summary").filter({ hasText: name }).first();
          if (await fold.count()) await fold.click();
          await a.getByRole("button", { name, exact: true }).first().click();
          await post(a);
        }
      }
      await a.locator('[data-module="desk"]').click();
      await a.locator(".afdesk").waitFor();
      await done(a);
      console.log(engine, "loaded");
      await exercise(a);
      console.log(engine, "keyboard, columns, graph, saved readback");
      const b = await context.newPage();
      await login(b);
      await b.locator('[data-module="desk"]').click();
      await b.locator(".afdesk").waitFor();
      await done(b);
      await at(a, "review").fill("First " + engine);
      await at(b, "review").fill("Second " + engine);
      await at(b, "next").fill("Call " + engine);
      await at(a, "save").click();
      await post(a);
      await at(b, "save").click();
      await post(b, 409);
      assert(await b.locator("#notice.error").isVisible());
      assert.equal(await at(b, "review").inputValue(), "Second " + engine);
      await compare(b);
      await at(b, "mine-review").waitFor();
      assert(await at(b, "save").isDisabled());
      assert.equal(
        await b.evaluate(() => document.activeElement.dataset.desk),
        "mine-review",
      );
      await b.screenshot({ path: dest + "/" + engine + "-conflict.png" });
      await at(b, "theirs-review").click();
      assert.equal(await at(b, "review").inputValue(), "First " + engine);
      assert.equal(await at(b, "next").inputValue(), "Call " + engine);
      await at(b, "save").click();
      await post(b);
      await compare(a);
      assert.equal(await at(a, "next").inputValue(), "Call " + engine);
      console.log(engine, "stale revision refused, field merge roundtrip");
      await addOpinion(a);
      await addOpinion(a);
      const group = a.locator(".ad-clause details").first();
      await group.locator("summary").click();
      assert((await group.locator("p").count()) >= 2);
      await at(a, "go-customer").click();
      assert((await a.locator("[data-node]").count()) >= 3);
      await at(a, "open-crm").click();
      await a.locator('[data-module="crm"][aria-current]').waitFor();
      await a.locator('[data-module="desk"]').click();
      await at(a, "open-crm").waitFor();
      assert.equal(
        await a.evaluate(() => document.activeElement.dataset.desk),
        "open-crm",
      );
      await at(a, "go-source").click();
      await a.setViewportSize({ width: 320, height: 568 });
      await at(a, "language").click();
      await at(a, "list").click();
      const measure = () =>
        a.evaluate(() => {
          const act = document.querySelector("[data-desk=write]");
          return {
            width: innerWidth,
            overflow: document.documentElement.scrollWidth - innerWidth,
            priorityBottom: Math.ceil(
              act.getBoundingClientRect().bottom + scrollY,
            ),
            clipped: [...document.querySelectorAll(".afdesk button")].filter(
              (x) =>
                x.offsetWidth &&
                (x.scrollWidth > x.clientWidth + 1 ||
                  x.scrollHeight > x.clientHeight + 1),
            ).length,
          };
        });
      const normal = await measure();
      assert(normal.priorityBottom <= 568 * 3);
      assert.equal(normal.overflow, 0);
      await a.evaluate(() => scrollTo(0, 0));
      await a.screenshot({ path: dest + "/" + engine + "-320.png" });
      await a.evaluate(
        () => (document.documentElement.style.fontSize = "30px"),
      );
      const large = await measure();
      assert.equal(large.overflow, 0);
      assert.equal(large.clipped, 0);
      await at(a, "list").click();
      assert(await a.locator(".ad-rows").isVisible());
      await at(a, "go-customer").click();
      await at(a, "go-source").click();
      assert.equal(
        await a.evaluate(() =>
          JSON.stringify(sessionStorage).includes("First "),
        ),
        false,
      );
      await a.evaluate(() => {
        window.adCount = 0;
        new MutationObserver(() => window.adCount++).observe(
          document.querySelector(".ad-status"),
          { childList: true },
        );
      });
      await at(a, "save").click();
      await at(a, "save").click();
      assert.equal(await a.evaluate(() => window.adCount), 1);
      assert.deepEqual(errors, []);
      results.push({
        engine,
        normal,
        large,
        conflict: 409,
        duplicateStatusChanges: 1,
      });
      console.log(engine, JSON.stringify(results.at(-1)));
    } finally {
      await browser.close();
    }
  }
  await writeFile(dest + "/checks.json", JSON.stringify(results, null, 2), {
    flag: "wx",
  });
} finally {
  server.stdin.end("stop\n");
}
