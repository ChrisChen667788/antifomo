import { exercise as deskChecks } from "./enterprise_desk.mjs";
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
  const { port, project, token } = JSON.parse(line);
  const origin = "http://127.0.0.1:" + port;
  for (const [engine, width, theme] of [
    ["chromium", 1360, "light"],
    ["webkit", 390, "dark"],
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
    page.setDefaultTimeout(150000);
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
        await page.evaluate(() => scrollTo(0, 0));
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
        if (await fold.count()) await fold.click();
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
      if (engine === "chromium") {
        for (const title of [
          "预检演练样本",
          "登记客户与合同",
          "导入下一页商机",
          "分阶段核对管道",
        ])
          await submit(title);
      }
      await record("crm");
      await switchTo("commerce");
      await submit("模拟报价差异");
      await record("commerce");
      await switchTo("capacity");
      if (engine === "chromium") await submit("载入合成排期与经营样例");
      await record("capacity");
      await submit("复算历史公告成本");
      assert.match(await page.locator("#detail").textContent(), /历史样本 351/);
      await switchTo("ops");
      await submit("检查队列与等待时长");
      await record("ops");
      await switchTo("tools");
      if (engine === "chromium") {
        await submit("登记或升级受控工具");
        const preview = page.locator("details").filter({
          has: page.locator("summary", { hasText: "检查将使用的项目字段" }),
        });
        await preview.locator("summary").click();
        await preview.locator("textarea").fill('["next_action"]');
        await btn("检查将使用的项目字段").click();
        await btn("确认操作").click();
        await page.locator("td").filter({ hasText: "title" }).first().waitFor();
        const draft = page.locator("details").filter({
          has: page.locator("summary", { hasText: "试写本地草案" }),
        });
        assert.deepEqual(
          JSON.parse(await draft.locator("textarea").inputValue()),
          ["next_action"],
        );
        await submit("试写本地草案");
      }
      await submit("检查将使用的项目字段");
      await record("tools");
      await ready();
      if (engine === "webkit") {
        await submit("停用当前清单并取回旧描述");
        const archived = await page
          .getByRole("button", { name: /^查看退役前/ })
          .first()
          .textContent();
        await submit(archived);
        assert.match(await page.locator("#detail").textContent(), /历史记录/);
        await submit("转交原生人工复核");
        await record("retired");
      }
      await switchTo("region");
      if (engine === "chromium") {
        await submit("载入地区交接草稿");
        await submit("按新加坡日月顺序确认");
      }
      await submit("生成内部样张");
      await btn("保存 Word 样张").waitFor();
      await record("region");
      await switchTo("coach");
      if (engine === "chromium") await submit("售前首周");
      await submit("独立作答 · P1");
      const answers = page.locator(
        "#coach-answer fieldset input[type=checkbox]",
      );
      await answers.nth(0).check();
      await answers.nth(1).check();
      await record("coach");
      await submit("交卷");
      await page.getByText("P1 · 独立通过", { exact: true }).first().waitFor();
      await record("feedback");
      await switchTo("desk");
      await deskChecks(page);
      await record("desk");
      await btn("断开会话").click();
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
