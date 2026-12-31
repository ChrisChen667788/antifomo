// Rehearse with a fresh loopback team for each browser. No real browser profile,
// provider credential, external request or pre-existing database is required.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { resolve } from "node:path";
import { createInterface } from "node:readline";

const { AF_BROWSER_GENERATION: generation, AF_BROWSER_LINKED } = process.env;
assert(
  process.argv[2] &&
    ["17", "18", "19", "20"].includes(generation) &&
    ["0", "1"].includes(AF_BROWSER_LINKED) &&
    process.env.AF_ENTERPRISE_TEST === "1" &&
    process.env.WECHAT_AGENT_AUTO_START === "false",
);
const linked = AF_BROWSER_LINKED === "1";
const dest = resolve(process.argv[2]);
const pw = createRequire(import.meta.url)(
  process.env.R26_PLAYWRIGHT || "playwright",
);
const checks = [];
await mkdir(dest);

async function exercise(engine, width, theme, boot) {
  const { port, project, token, editor } = boot;
  const origin = "http://127.0.0.1:" + port;
  const browser = await pw[engine].launch({ headless: true });
  const errors = [];
  let step = "connect";
  try {
    const page = await browser.newPage({
      viewport: { width, height: 900 },
      colorScheme: theme,
      hasTouch: width < 500,
      serviceWorkers: "block",
    });
    page.setDefaultTimeout(20000);
    page.on("pageerror", () => errors.push("pageerror"));
    page.on("response", (r) => {
      if (r.status() >= 400) errors.push(r.status());
    });
    await page.route("**/*", (r) => {
      if (new URL(r.request().url()).origin === origin) return r.continue();
      errors.push("unexpected_network");
      return r.abort();
    });
    const button = (name) => page.getByRole("button", { name, exact: true });
    const detail = page.locator("#detail");
    const field = (key, root = detail) => root.locator('[name="' + key + '"]');
    const heading = (name) =>
      detail.getByRole("heading", { name, exact: true });
    const notice = page.locator("#notice");
    async function settled(response) {
      assert.equal(response.status(), 200, step);
      const contract = response.headers()["x-af-contract"];
      if (generation === "20") assert.equal(contract, "24.49.0-alpha.3");
      else assert(contract?.startsWith(generation + "."));
      await page.waitForFunction(
        () =>
          !document.getElementById("notice").textContent.includes("正在核对"),
      );
      assert(
        !((await notice.getAttribute("class")) || "").includes("error"),
        step,
      );
      const value = await response.json();
      const dump = JSON.stringify(value);
      assert(
        !dump.includes(token) &&
          !dump.includes(editor) &&
          !dump.includes('"_grant"') &&
          !dump.includes('"_tickets"'),
      );
      return value;
    }
    async function login(secret) {
      step = "login";
      await page.locator("#project").fill(project);
      await page.locator("#token").fill(secret);
      const response = page.waitForResponse((r) =>
        r.url().endsWith("/enterprise/actions"),
      );
      await button("进入工作区").click();
      const data = await settled(await response);
      await page.locator("#workspace").waitFor();
      assert.equal(await page.locator("#token").inputValue(), "");
      assert.equal(
        await page.locator("#steps button").count(),
        generation === "17" ? 20 : 22,
      );
      for (const key of ["calibration", "practicum"]) {
        assert.equal(
          await page.locator('#steps [data-module="' + key + '"]').count(),
          generation === "17" ? 0 : 1,
        );
      }
      return data;
    }
    async function logout() {
      step = "logout";
      await button("断开会话").click();
      await page.locator("#start").waitFor();
      for (const name of ["token", "project"])
        assert.equal(await page.locator("#" + name).inputValue(), "");
      for (const id of [
        "detail",
        "advanced",
        "output",
        "steps",
        "title",
        "tenant",
        "rev",
        "notice",
        "prompt",
        "summary",
      ])
        assert.equal(await page.locator("#" + id).textContent(), "", id);
      assert(await page.locator("#workspace").isHidden());
    }
    async function switchTo(key) {
      step = "open " + key;
      const response = page.waitForResponse((r) =>
        r.url().endsWith("/enterprise/" + key),
      );
      const tab = page.locator('#steps button[data-module="' + key + '"]');
      await tab.click();
      const data = await settled(await response);
      assert.equal(data.module, key);
      assert.equal(await tab.getAttribute("aria-current"), "page");
      return data;
    }
    async function send(name) {
      step = "send " + name;
      await button(name).click();
      const modal = page.locator("#verify");
      await modal.waitFor();
      assert.equal(await modal.locator("#prompt").textContent(), name);
      const response = page.waitForResponse(
        (r) => r.request().method() === "POST",
      );
      await button("确认操作").click();
      return settled(await response);
    }
    async function record(name, target = detail) {
      step = "record " + name;
      await target
        .first()
        .evaluate((el) => el.scrollIntoView({ block: "start" }));
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - innerWidth,
      );
      assert(overflow <= 1, "page width");
      const brokenValues = await page
        .locator(".ff-source, .trace-mark, .ff-metrics span")
        .evaluateAll(
          (nodes) =>
            nodes.filter((node) => {
              const range = document.createRange();
              range.selectNodeContents(node);
              const lines = new Set(
                Array.from(range.getClientRects(), (r) => Math.round(r.top)),
              );
              return lines.size > 1 || node.scrollWidth > node.clientWidth + 1;
            }).length,
        );
      assert.equal(brokenValues, 0, "metric wraps or clips: " + name);
      assert.deepEqual(errors, []);
      const text = await page.locator("body").innerText();
      assert(!text.includes(token) && !text.includes(editor));
      await page.screenshot({
        path: dest + "/" + engine + "-" + name + ".png",
      });
      checks.push({
        name,
        generation,
        linked,
        engine,
        width,
        theme,
        overflow,
        brokenValues,
      });
      console.log(engine, name, "OK");
    }
    async function readDownload(name, expectedFile) {
      step = "download " + name;
      const pending = page.waitForEvent("download");
      await button(name).click();
      const download = await pending;
      assert.equal(download.suggestedFilename(), expectedFile);
      const raw = await readFile(await download.path(), "utf8");
      assert(
        !raw.includes(token) &&
          !raw.includes(editor) &&
          !raw.includes('"_grant"'),
      );
      await download.delete();
      return JSON.parse(raw);
    }

    async function read(name) {
      step = "read " + name;
      const response = page.waitForResponse(
        (r) => r.request().method() === "POST",
      );
      await button(name).click();
      const data = await settled(await response);
      await detail.locator(".ff-results").waitFor();
      assert(
        await detail
          .locator(".ff-results")
          .evaluate((e) => e === document.activeElement),
      );
      return data.result;
    }

    async function linkedWork() {
      await switchTo("finder");
      await field("role").selectOption("交付");
      await field("question").fill(
        "验收打回，原厂账号没给，客户还要免费加一套接口",
      );
      const multi = await read("查找经验");
      assert.deepEqual(Object.keys(multi.routes).sort(), [
        "dependency",
        "rework",
        "scope",
      ]);
      assert.equal(multi.cards[0].cause, "rework");
      await record("multi");
      if (generation === "20") {
        const tasks = detail.locator(".ff-handoffs");
        assert.equal(multi.handoff.length, 3);
        const count = tasks.locator("li:not([hidden])");
        await tasks.getByRole("checkbox").first().check();
        await detail.getByRole("button", { name: "只看未核对" }).click();
        assert.equal(await count.count(), 2);
        await count.first().getByRole("checkbox").check();
        assert.equal(await count.count(), 1);
        await detail
          .getByRole("button", { name: "显示全部", exact: true })
          .click();
        assert.equal(await count.count(), 3);
        await record("handoff", detail.locator(".ff-review").first());
        const proof = detail.locator(".ff-events");
        assert(multi.events.some((e) => e.actor === "external"));
        await proof.locator("summary").focus();
        await page.keyboard.press("Enter");
        assert.equal(await proof.locator("li").count(), multi.events.length);
        await record("events", detail.locator(".ff-results"));
        await field("question").fill(
          "原预算300元，正式下调10%，第一期支付了200元，第二期付清70元",
        );
        const settled = await read("查找经验");
        assert.equal(settled.comparison.status, "equal");
        await proof.locator("summary").click();
        assert(settled.operations.length > 1);
        assert.deepEqual(
          await proof.locator(".ff-proof p").allTextContents(),
          settled.operations,
        );
        await record("math", detail.locator(".ff-results"));
        const subscription = "实施项目预算3600元，实际9个月每季度付1200元。";
        await field("question").fill(subscription);
        const recurring = await read("查找经验");
        assert.equal(recurring.comparison.status, "equal");
        assert.equal(recurring.routes.stable, "balance");
        await proof.locator("summary").click();
        assert.deepEqual(
          await proof.locator(".ff-proof p").allTextContents(),
          recurring.operations,
        );
        await record("billing", detail.locator(".ff-results"));
        await field("question").fill(subscription + "另有服务费还没入账。");
        const missing = await read("查找经验");
        assert.equal(missing.comparison.status, "ambiguous");
        assert.equal(missing.guidance.origin, "ledger");
        assert(!missing.routes.stable);
        await record("billing-open", detail.locator(".ff-results"));
        const result = detail.locator(".ff-results");
        await field("question").fill(
          "本月应收85000元，首笔到账52000元，第二笔到账33000元，后来退款3000元。核对回款和目标是否一致？",
        );
        const receipt = await read("查找经验");
        assert.equal(receipt.comparison.scope, "income");
        assert.equal(receipt.comparison.status, "different");
        assert.match(await result.innerText(), /实际低于基准/);
        assert(!receipt.routes.stable);
        await proof.locator("summary").click();
        await record("receipt", result);
        await field("question").fill(
          "应收8000元，第一笔到账6000元，第二笔金额还没确认。回款目标是否达标？",
        );
        const pending = await read("查找经验");
        assert.equal(pending.comparison.status, "ambiguous");
        assert.match(await result.innerText(), /请补充尚未确认/);
        await record("unsettled", result);
        await field("question").fill(
          "合同应收3万元，资金已经回笼30000元，还差多少？",
        );
        const assisted = await read("查找经验");
        assert.equal(assisted.role_assisted, true);
        assert(!assisted.routes.stable);
        await proof.locator("summary").click();
        assert.match(await result.innerText(), /本地模型辅助/);
        await record("assisted", result);
        for (const [step, expected, name] of [
          ["发货", "equal", "dispatch"],
          ["送达", "different", "arrival"],
          ["签收", "different", "signature"],
          ["验收", "ambiguous", "acceptance-missing"],
        ]) {
          await field("question").fill(
            `订单要求交付80台，库房发货80台，物流送达78台，客户签收72台。实际${step}数量跟订单一致吗？`,
          );
          const stage = await read("查找经验");
          assert.equal(stage.comparison.status, expected);
          assert.equal(stage.comparison.scope, "goods");
          assert(!stage.routes.stable);
          assert((await result.innerText()).includes(step));
          if (expected === "ambiguous") {
            assert.match(stage.guidance.question, /验收/);
          }
          await record(name, result);
        }
        const sheet = detail.locator(".ff-check");
        await sheet.locator("summary").click();
        const writes = [];
        const watch = (req) => {
          if (req.method() === "POST" || req.url().includes("A81"))
            writes.push(req.method());
        };
        page.on("request", watch);
        await sheet.getByLabel("目标数量", { exact: true }).fill("80");
        await sheet.getByLabel("第 1 笔编号").fill("A81");
        await sheet.getByLabel("第 1 笔数值").fill("75");
        await sheet.getByRole("button", { name: "添加明细" }).click();
        await sheet.getByLabel("第 2 笔编号").fill("A82");
        await sheet.getByLabel("第 2 笔数值").fill("3");
        const agree = sheet.getByRole("checkbox");
        await agree.check();
        await sheet.getByRole("button", { name: "复算差额" }).click();
        const math = sheet.locator("output");
        assert.match(await math.innerText(), /少 2/);
        await record("local-proof", detail.locator(".ff-review").first());
        await sheet.getByLabel("第 2 笔数值").fill("4");
        assert.equal(await math.textContent(), "");
        assert(!(await agree.isChecked()));
        await sheet.getByLabel("第 2 笔移除").click();
        await sheet.getByRole("button", { name: "清空复算" }).click();
        assert.equal(await sheet.getByLabel("第 1 笔编号").inputValue(), "");
        assert.deepEqual(writes, []);
        page.off("request", watch);
        await field("question").fill("换一个项目");
        assert.equal(await sheet.count(), 0);
        await field("question").fill(
          "晴屿百货想让我们免费加个合同没写的跨店调班功能，已交的交班表又把夜班记重了。有没有跟客户谈清新增范围、把错表修好再验的经验？调班功能客户已经撤了，现在只想参考交班表怎么返工复验。",
        );
        const changed = await read("查找经验");
        assert.deepEqual(Object.keys(changed.routes), ["rework"]);
        assert.match(await result.locator(".ff-changes").innerText(), /撤回/);
        await record("withdrawn", result);
      }
      await field("question").fill(
        "预算十万，实际花了十万，还得免费给两家店开权限",
      );
      const bal = await read("查找经验");
      assert.equal(bal.comparison.status, "equal");
      assert.deepEqual(Object.keys(bal.routes).sort(), ["scope", "stable"]);
      await record("balance");
      if (Number(generation) >= 19) {
        await field("question").fill("返工字段在哪里改颜色");
        const uiOnly = await read("查找经验");
        assert.equal(uiOnly.guidance.kind, "field");
        assert.deepEqual(uiOnly.routes, {});
        await record("field", detail.locator(".ff-results"));
        await field("question").fill("这事卡着了");
        assert.equal(await detail.locator(".ff-results").isVisible(), false);
        const uncertain = await read("查找经验");
        assert.deepEqual(uncertain.guidance.options, ["dependency"]);
        assert.equal(uncertain.cards.length, 0);
        await record("clarify", detail.locator(".ff-results"));
        const confirmed = await read(
          await detail.locator(".ff-clarify button").first().innerText(),
        );
        assert.deepEqual(confirmed.routes, { dependency: "selected" });
        await field("question").fill(
          "验收被打回，预算八万，已付八万，另有尾款未结清",
        );
        const pending = await read("查找经验");
        assert.equal(pending.comparison.status, "ambiguous");
        assert.deepEqual(Object.keys(pending.routes), ["rework"]);
        await record("pending", detail.locator(".ff-results"));
        const ledger = detail.locator(".ff-ledger");
        await ledger.locator("summary").click();
        const checked = ledger.locator(".ff-settled");
        const confirm = ledger.locator(".ff-confirm");
        const output = ledger.locator('[role="status"]');
        const requests = [];
        const track = (r) => requests.push(r.method());
        page.on("request", track);
        await button("核算差额").click();
        assert((await output.innerText()).includes("未结清"));
        for (const i of [0, 1]) {
          await ledger.locator(".ff-approved").nth(i).fill("100.1");
          await ledger
            .locator(".ff-actual")
            .nth(i)
            .fill(i ? "100.2" : "100");
          await checked.nth(i).check();
        }
        await confirm.check();
        await button("核算差额").click();
        assert((await output.innerText()).includes("合计持平但阶段互抵"));
        assert((await output.innerText()).includes("-0.1 元"));
        await record(
          "ledger",
          width < 500 ? ledger.locator(".ff-confirm") : ledger,
        );
        await ledger.locator(".ff-actual").nth(1).fill("100.21");
        assert.equal(await output.textContent(), "");
        assert(!(await confirm.isChecked()));
        await confirm.check();
        await button("核算差额").click();
        assert((await output.innerText()).includes("差额 0.01 元"));
        await button("添加阶段").click();
        assert.equal(await ledger.locator("fieldset").count(), 3);
        await ledger
          .locator("fieldset")
          .last()
          .getByRole("button", { name: "移除阶段" })
          .click();
        assert.equal(await ledger.locator("fieldset").count(), 2);
        assert.deepEqual(requests, []);
        page.off("request", track);
        await button("补充提问").click();
        assert(
          await field("question").evaluate(
            (e) =>
              e === document.activeElement &&
              e.selectionStart === e.value.length &&
              e.value.length > 0,
          ),
        );
      }
      await switchTo("fieldcheck");
      await field("question").fill("预算十万，实际花了十万");
      await field("stable").check();
      await field("redacted").check();
      const result = await send("同题对照");
      assert.equal(result.result.comparison.candidate.exact, true);
      const diff = await readDownload("下载本题对照", "query-comparison.json");
      assert.equal(diff.verified_real, false);
      assert(!JSON.stringify(diff).includes("十万"));
      await record("compare");
      if (generation === "17") return;
      await switchTo("calibration");
      await record("learning");
      await switchTo("finder");
      await field("role").selectOption("交付");
      await field("question").fill("白鹭折返");
      const learned = await read("查找经验");
      assert.deepEqual(learned.routes, { rework: "reviewed" });
      await record("reviewed");
      await switchTo("practicum");
      await send("发起试用");
      await record("practicum");
      await logout();
      await login(editor);
      await switchTo("practicum");
      await field("agree").check();
      await send("确认参加");
      for (let i = 0; i < 4; i++) {
        await send("开始本题");
        await send("查找经验");
        for (const k of ["cause", "decision", "effort"])
          await field(k).selectOption({ index: 1 });
        if (!i) await record("practice");
        await send("提交判断");
      }
      await logout();
      await login(token);
      await switchTo("practicum");
      const data = await send("生成分组报告");
      assert.equal(data.result.report.groups.length, 1);
      if (Number(generation) >= 19)
        assert.deepEqual(data.result.report.arms, {
          baseline: "V" + (Number(generation) - 1),
          candidate: "V" + generation,
        });
      assert.deepEqual(
        await readDownload("下载分组报告", "practicum.json"),
        data.result.report,
      );
      await record("results");
    }
    async function blank() {
      await switchTo("finder");
      await heading("找项目经验").waitFor();
      await field("question").fill("今天开会的会议室在哪");
      const off = await read("查找经验");
      assert.equal(off.status, "unknown");
      await record("negative");
      await field("question").fill("不查返工，只看客户免费加需求");
      const scoped = await read("查找经验");
      assert.deepEqual(scoped.excluded, ["rework"]);
      assert.deepEqual(Object.keys(scoped.routes), ["scope"]);
      assert.equal(scoped.status, "no_evidence");
      await record("negation");
      await field("question").fill("预算十万，实际花了九万");
      const diff = await read("查找经验");
      assert.equal(diff.comparison.status, "different");
      assert(!diff.routes.stable);
      await record("unequal");
      await switchTo("fieldcheck");
      await send("发起检验");
      await record("open");
      await logout();
      await login(editor);
      await switchTo("fieldcheck");
      await field("consent").check();
      await send("确认检验范围");
      await field("question").waitFor();
      if (generation === "17") return;
      await switchTo("calibration");
      await record("empty");
      await switchTo("practicum");
      await record("uninvited");
    }
    await page.goto(origin + "/console");
    await login(token);
    if (linked) await linkedWork();
    else await blank();
    await logout();
    await record("signed-out", page.locator("#start"));
  } catch (error) {
    // No account, URL, secret or request body can appear in the diagnostic.
    throw Error(
      [engine, step, error.name, error.code || "", errors.join(",")].join(
        " · ",
      ),
    );
  } finally {
    await browser.close();
  }
}

for (const [engine, width, theme] of [
  ["chromium", 1360, "light"],
  ["webkit", 320, "dark"],
]) {
  const sub = spawn(
    process.env.AF_ENTERPRISE_PYTHON || "backend/.venv311/bin/python",
    ["scripts/next_wave/enterprise_browser.py"],
    { stdio: ["pipe", "pipe", "inherit"] },
  );
  const exited = once(sub, "exit");
  try {
    const line = (
      await createInterface({ input: sub.stdout })
        [Symbol.asyncIterator]()
        .next()
    ).value;
    if (!line) throw Error("isolated bootstrap failed");
    await exercise(engine, width, theme, JSON.parse(line));
  } finally {
    if (!sub.stdin.destroyed) sub.stdin.end();
    const [code] = await exited;
    if (code !== 0) throw Error("isolated bootstrap did not exit cleanly");
  }
}
await writeFile(dest + "/checks.json", JSON.stringify(checks, null, 2) + "\n", {
  flag: "wx",
});
