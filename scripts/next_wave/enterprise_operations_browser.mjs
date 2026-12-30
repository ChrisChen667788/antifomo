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
const generation = process.env.AF_BROWSER_GENERATION || "10";
const linked = process.env.AF_BROWSER_LINKED === "1";
assert(["9", "10"].includes(generation) && (!linked || generation === "10"));
process.env.AF_BROWSER_GENERATION = generation;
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
    page.setDefaultTimeout(18000);
    try {
      const btn = (name) => page.getByRole("button", { name, exact: true });
      async function ready() {
        await page.waitForFunction(
          () =>
            !document.getElementById("notice").textContent.includes("正在核对"),
        );
        assert(!(await page.locator(".error").count()));
      }
      async function record(name, target) {
        const overflow = await page.evaluate(
          () => document.documentElement.scrollWidth - innerWidth,
        );
        assert(overflow <= 1, name + " overflow");
        assert.deepEqual(errors, []);
        if (target)
          await target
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
        console.log(engine, key);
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
        console.log(engine, name);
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
      function line(text) {
        return page.getByText(text, { exact: false }).first();
      }
      async function expand(name) {
        const fold = page.locator("summary").filter({ hasText: name }).first();
        if (!(await fold.evaluate((el) => el.parentElement.open)))
          await fold.click();
        return fold.locator("..");
      }
      async function login(secret) {
        await page.locator("#project").fill(project);
        await page.locator("#token").fill(secret);
        await btn("进入工作区").click();
        await page.locator("#workspace").waitFor();
        await ready();
      }
      async function logout() {
        await btn("断开会话").click();
        assert.equal(await page.locator("#token").inputValue(), "");
        assert(await page.locator("#start").isVisible());
        assert.equal(await page.locator(".str-chart,.src-list").count(), 0);
      }
      await page.goto(origin + "/console");
      await login(token);
      const create = !linked && engine === "chromium";
      if (generation === "9") {
        assert.equal(
          await page
            .locator(
              'button[data-module="success"]:visible,button[data-module="actions"]:visible',
            )
            .count(),
          0,
        );
      }
      await switchTo("sourcing");
      if (create) await submit("载入订阅演练");
      await page.locator(".src-list").waitFor();
      if (!linked) {
        await line("人工智能知识库建设").waitFor();
        await line("园区物业保洁").waitFor();
      }
      if (create) {
        await logout();
        await login(editor);
        await switchTo("sourcing");
        let card = await expand("人工智能知识库建设");
        await card
          .getByLabel("处理依据", { exact: true })
          .fill("已核对采购方与截止时间");
        await submit("标为有效");
        await logout();
        await login(token);
        await switchTo("sourcing");
        card = await expand("人工智能知识库建设");
        await card
          .getByLabel("处理依据", { exact: true })
          .fill("已核实标包和公告原文");
        await submit("核准转交");
      }
      await line("当前交接 ·").waitFor();
      await record("sourcing", line("当前交接 ·"));
      await switchTo("pursuit");
      if (create) await submit("核准来源和采购人并转入商机");
      await line("已关联采购订阅").waitFor();
      await record("sourced-pursuit", line("已关联采购订阅"));
      await switchTo("strategy");
      if (create) await submit("载入策略演练");
      await page.locator(".str-chart").first().waitFor();
      await line("维持现状").waitFor();
      await record("strategy", line("方案对照"));
      await submit("逆风压力测试");
      await line("我方相对").waitFor();
      await submit("生成演练提纲");
      await line("请先问").waitFor();
      await line("请勿承诺").waitFor();
      await record("strategy-coach", line("请先问"));
      if (create) {
        await logout();
        await login(editor);
        await switchTo("strategy");
        let form = await expand("独立挑战");
        await form.getByLabel("处理决定", { exact: true }).selectOption("通过");
        await form
          .getByLabel("复核意见", { exact: true })
          .fill("样本齐套前不承诺固定上线日");
        await submit("独立挑战");
        await logout();
        await login(token);
        await switchTo("strategy");
        form = await expand("申请会审");
        await form
          .getByLabel("会审摘要", { exact: true })
          .fill("先约同样本测试，再决定是否推进");
        await submit("申请会审");
        await logout();
        await login(editor);
        await switchTo("strategy");
        form = await expand("核准策略");
        await form
          .getByLabel("复核意见", { exact: true })
          .fill("复核演练边界，仅供内部参考");
        await submit("核准策略");
        await logout();
        await login(token);
        await switchTo("strategy");
      }
      await submit("查看核准简报");
      await btn("下载内部简报").waitFor();
      await record("strategy-brief", btn("下载内部简报"));
      if (generation === "10") {
        await switchTo("success");
        if (create) await submit("建立客户成功计划");
        await line("续约倒排").waitFor();
        if (linked) {
          await line("业务回顾 · 已核准").waitFor();
          await submit("生成回顾文件");
          await btn("保存可读回顾稿").waitFor();
          await btn("保存结构化回顾").waitFor();
        } else await line("指定双岗").waitFor();
        await record(
          "success",
          line(linked ? "业务回顾 · 已核准" : "续约倒排"),
        );
        await switchTo("actions");
        await page.locator(".af-actions").waitFor();
        if (linked) {
          await record("actions", page.locator("#detail"));
          const search = page.getByRole("searchbox");
          await search.fill("安排验收");
          assert.equal(await page.locator(".af-entry").count(), 1);
          await page.locator(".af-entry").first().click();
          await btn("返回原项目行动台").waitFor();
          assert.equal(
            await page.locator("#title").textContent(),
            "第二个服务项目",
          );
          await btn("返回原项目行动台").click();
          await page.locator("#back-home").waitFor({ state: "hidden" });
          await ready();
          assert.equal(await search.inputValue(), "安排验收");
          await btn("清除筛选").click();
          assert.equal(await page.locator(".af-entry").count(), 2);
          await logout();
          await login(editor);
          assert.equal(await search.inputValue(), "");
          await page
            .locator(".af-entry")
            .filter({ hasText: "下次续约窗口" })
            .click();
          if (engine === "chromium") await submit("认领行动");
          const receipt = await expand("提交办理结果");
          const file = receipt.locator('input[type="file"]');
          await file.setInputFiles({
            name: "local-proof.txt",
            mimeType: "text/plain",
            buffer: Buffer.from("abc"),
          });
          await receipt.getByText("已计算，仅提交摘要。请保留原件。").waitFor();
          assert.equal(
            await receipt.locator("input[pattern]").inputValue(),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
          );
          await record("receipt", page.locator(".af-task"));
          if (engine === "webkit") {
            await receipt
              .getByLabel("办理说明")
              .fill("现场复验完成，请核对凭证。");
            const payload = page.waitForRequest(
              (r) => r.method() === "POST" && r.url().endsWith("/actions"),
            );
            await submit("提交办理结果");
            const posted = (await payload).postDataJSON().cmd;
            assert.deepEqual(Object.keys(posted).sort(), [
              "action",
              "id",
              "proof",
              "result",
              "version",
            ]);
            assert.equal(
              posted.proof,
              "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
            );
          }
          await submit("生成我的交班清单");
          await btn("保存交班清单").waitFor();
        } else {
          await expand("派发行动");
          await record("delegate", page.locator(".af-edit").first());
          if (create) {
            await submit("派发行动");
            await page.locator(".af-entry").first().waitFor();
          }
        }
      }
      await logout();
      assert.deepEqual(errors, []);
    } catch (e) {
      console.log("failed", engine, checks.length, errors);
      if (
        (await page.locator("#workspace").isVisible()) &&
        !(await page.locator("#token").inputValue())
      )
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
