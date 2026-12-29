// Isolated loopback only. Never print the session, request bodies or URLs.
import { spawn } from "node:child_process";
import { createInterface } from "node:readline";
import { createRequire } from "node:module";
import { mkdir, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import assert from "node:assert/strict";
const dest = resolve(process.argv[2] || "");
assert(
  process.argv[2] &&
    process.env.AF_ENTERPRISE_TEST === "1" &&
    process.env.WECHAT_AGENT_AUTO_START === "false",
);
await mkdir(dest);
const pw = createRequire(import.meta.url)(
  process.env.R26_PLAYWRIGHT || "playwright",
);
const bidsOnly = process.env.AF_BROWSER_GENERATION === "7";
assert(!bidsOnly || process.env.AF_BROWSER_LINKED !== "1");
process.env.AF_BROWSER_GENERATION = bidsOnly ? "7" : "8";
const sub = spawn(
  process.env.AF_ENTERPRISE_PYTHON || "backend/.venv311/bin/python",
  ["scripts/next_wave/enterprise_browser.py"],
  { stdio: ["pipe", "pipe", "inherit"] },
);
const checks = [];
try {
  const line = (
    await createInterface({ input: sub.stdout })[Symbol.asyncIterator]().next()
  ).value;
  if (!line) throw Error("isolated bootstrap failed");
  const { port, project, token, editor } = JSON.parse(line);
  const origin = "http://127.0.0.1:" + port;
  for (const [engine, width, theme] of [
    ["chromium", 1360, "light"],
    ["webkit", 320, "dark"],
  ]) {
    const browser = await pw[engine].launch({ headless: true });
    const page = await browser.newPage({
      viewport: { width, height: 900 },
      colorScheme: theme,
      hasTouch: width < 450,
    });
    const errors = [];
    page.on("pageerror", () => errors.push("unexpected_page_error"));
    page.on("response", (r) => {
      if (r.status() >= 400) errors.push(r.status());
    });
    await page.route("**/*", (r) =>
      new URL(r.request().url()).origin === origin ? r.continue() : r.abort(),
    );
    page.setDefaultTimeout(45000);
    try {
      const btn = (name) => page.getByRole("button", { name, exact: true });
      async function ready() {
        await page
          .locator("#notice:not(.error)")
          .waitFor({ state: "attached" });
        await page.waitForFunction(
          () =>
            !document.getElementById("notice").textContent.includes("正在核对"),
        );
        assert(!(await page.locator(".error").count()));
      }
      async function record(name) {
        const overflow = await page.evaluate(
          () => document.documentElement.scrollWidth - innerWidth,
        );
        assert(overflow <= 1, name + " overflow");
        assert.deepEqual(errors, []);
        if (name === "quality")
          await page
            .getByText("固定合成题", { exact: false })
            .first()
            .evaluate((el) => el.scrollIntoView({ block: "center" }));
        else if (name === "library" || name === "pending")
          await page
            .locator(".lib-panel")
            .first()
            .evaluate((el) => el.scrollIntoView({ block: "start" }));
        else await page.evaluate(() => scrollTo(0, 0));
        await page.screenshot({
          path: dest + "/" + engine + "-" + name + ".png",
        });
        checks.push({ name, engine, width, theme, overflow });
        console.log(engine, name, "OK");
      }
      async function switchTo(key) {
        const waiting = page.waitForResponse((r) =>
          r.url().endsWith("/enterprise/" + key),
        );
        await page.locator('button[data-module="' + key + '"]').click();
        assert.equal((await waiting).status(), 200);
        await ready();
        await page
          .locator('button[data-module="' + key + '"][aria-current="page"]')
          .waitFor();
      }
      async function submit(name) {
        const fold = page.locator("summary").filter({ hasText: name }).first();
        if (
          (await fold.count()) &&
          !(await fold.evaluate((el) => el.parentElement.open))
        )
          await fold.click();
        await btn(name).first().click();
        const response = page.waitForResponse(
          (r) => r.request().method() === "POST",
        );
        await btn("确认操作").click();
        assert.equal((await response).status(), 200, name);
        await ready();
      }
      await page.goto(origin + "/console");
      await page.locator("#project").fill(project);
      await page.locator("#token").fill(token);
      await btn("进入工作区").click();
      await page.locator("#workspace").waitFor();
      await ready();

      assert.equal(
        await page.locator("#steps > button").count(),
        bidsOnly ? 2 : 4,
      );
      if (process.env.AF_BROWSER_LINKED === "1") {
        assert.equal(
          await page.locator('#steps [data-ready="true"]').count(),
          4,
        );
        for (const key of ["pursuit", "response", "fulfil", "library"]) {
          await switchTo(key);
          assert.equal(
            await page.locator('#steps [data-ready="true"]').count(),
            4,
          );
          await record("linked-" + key);
          if (key === "library")
            await page.locator(".lib-extract").first().waitFor();
        }
      } else {
        await switchTo("pursuit");
        if (engine === "chromium") await submit("载入商机演练");
        await page
          .getByText("人工智能知识库建设", { exact: false })
          .first()
          .waitFor();
        await record("pursuit");
        await switchTo("response");
        if (engine === "chromium") await submit("新建独立应标");
        await page.getByText("标包清单", { exact: false }).first().waitFor();
        await record("response");
        if (!bidsOnly) {
          await switchTo("fulfil");
          if (engine === "chromium") await submit("建立独立交付");
          await record("fulfil");
          await switchTo("library");
          if (engine === "chromium") {
            await submit("新建经验摘录");
            await record("pending");
            await btn("断开会话").click();
            await page.locator("#project").fill(project);
            await page.locator("#token").fill(editor);
            await btn("进入工作区").click();
            await page.locator("#workspace").waitFor();
            await ready();
            await switchTo("library");
            await page
              .getByLabel("复核意见", { exact: true })
              .first()
              .fill("核实复验和确认原文");
            await submit("核准经验");
          }
          await submit("检索经验");
          await page.locator(".lib-extract").first().waitFor();
          await record("library");
          await page
            .locator("summary")
            .filter({ hasText: "限定引用与可选排序" })
            .first()
            .click();
          await submit("准备引用包");
          await submit("核对本地排序");
          await page
            .getByText("未配置本地排序", { exact: true })
            .first()
            .waitFor();
          await submit("回查引文");
          await page
            .getByText("起始字符 10", { exact: false })
            .first()
            .waitFor();
          await submit("对照检索效果");
          await page
            .getByText("固定合成题", { exact: false })
            .first()
            .waitFor();
          await record("quality");
        }
      }
      await btn("断开会话").click();
      assert(!(await page.locator(".lib-extract").count()));
      assert.equal(await page.locator("#token").inputValue(), "");
      assert(await page.locator("#start").isVisible());
    } catch (e) {
      console.log(
        "failed",
        engine,
        checks.length,
        errors,
        (await page.locator("#notice").textContent()).slice(0, 90),
      );
      await page.screenshot({ path: dest + "/" + engine + "-debug.png" });
      throw e;
    } finally {
      await browser.close();
    }
  }
  await writeFile(dest + "/checks.json", JSON.stringify(checks, null, 2), {
    flag: "wx",
  });
} finally {
  sub.stdin.end("stop\n");
}
