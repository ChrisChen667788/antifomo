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
    ["11", "12"].includes(generation) &&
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
      assert(response.headers()["x-af-contract"]?.startsWith(generation + "."));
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
        generation === "11" ? 9 : 11,
      );
      for (const key of ["rollout", "outlook"]) {
        assert.equal(
          await page.locator('#steps [data-module="' + key + '"]').count(),
          generation === "11" ? 0 : 1,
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
    async function expand(name) {
      step = "expand " + name;
      const summary = detail
        .locator("summary")
        .filter({ hasText: name })
        .first();
      const fold = summary.locator("..");
      if (!(await fold.evaluate((el) => el.open))) await summary.click();
      return fold;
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
        .locator(".ol-metrics strong, .pilot-stats strong")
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
    async function reviewMeeting(amount) {
      const form = await expand("跨项目例会");
      await field("target", form).fill("200000.00");
      const { result } = await send("生成例会摘要");
      const meeting = result.meeting;
      assert.equal(meeting.open, 1);
      assert.equal(meeting.projected, amount);
      assert.equal(meeting.shortfall, 20000000 - amount);
      assert.equal(meeting.stress_gap, 20000000);
      await heading("最大一笔没能签下，会差多少").waitFor();
      await record("meeting");
      const copy = await readDownload(
        "下载脱敏例会摘要",
        "outlook-review.json",
      );
      assert.deepEqual(copy.meeting, meeting);
      assert(!JSON.stringify(copy).includes(project));
    }
    async function linkedWork() {
      const mutual = await switchTo("mutual");
      assert.equal(mutual.state.phase, "approved");
      await record("mutual");
      await record("milestones", heading("双方里程碑"));
      const m = await send("查看验证交接单");
      assert.equal(m.ctx.rev, mutual.ctx.rev);
      assert.equal(m.result.handoff.target, 12);
      await record("mutual-handoff", button("下载内部验证交接单"));
      assert.deepEqual(
        await readDownload("下载内部验证交接单", "pilot-goals.json"),
        m.result.handoff,
      );
      const pilot = await switchTo("pilot");
      assert.equal(pilot.state.phase, "approved");
      assert.equal(pilot.state.linked, true);
      await record("pilot");
      await expand("逐题复核");
      await record(
        "paired-results",
        detail.locator("summary").filter({ hasText: "逐题复核" }),
      );
      const p = await send("准备交接摘要");
      assert.equal(p.ctx.rev, pilot.ctx.rev);
      const brief = await readDownload("下载验证摘要", "pilot-summary.json");
      assert.deepEqual(brief, p.result.brief);
      assert.equal(brief.comparison.trial.passed, 3);
      assert(!JSON.stringify(brief).includes("P01"));
      await record("pilot-handoff", heading("交接限制与后续安排"));
      if (generation === "11") return;
      const rollout = await switchTo("rollout");
      assert.equal(rollout.state.phase, "accepted");
      await heading("服务已接收").waitFor();
      await record("rollout");
      await record("service", heading("服务交接"));
      const receipt = await send("生成签收摘要");
      assert.equal(receipt.ctx.rev, rollout.ctx.rev);
      const handoff = await readDownload(
        "下载内部签收摘要",
        "rollout-receipt.json",
      );
      assert.deepEqual(handoff, receipt.result.receipt);
      assert.equal(handoff.waves.length, 1);
      assert.equal(handoff.waves[0].version, "S2");
      await record("rollout-receipt", button("下载内部签收摘要"));
      const forecast = await switchTo("outlook");
      assert.equal(forecast.state.phase, "已复核");
      assert.equal(forecast.state.current.tier, "承诺");
      assert.equal(Object.keys(forecast.state.pins).length, 3);
      assert(
        Date.parse(forecast.state.effective_until) <
          Date.parse(forecast.state.current.expires),
      );
      await detail.getByText(/关联依据先到期/).waitFor();
      await record("linked-forecast");
      await reviewMeeting(13114000);
    }
    async function emptyEvaluation() {
      await switchTo("mutual");
      await heading("倒排客户决策日").waitFor();
      await record("new-mutual");
      const m = await send("载入协作演练");
      assert.equal(m.state.phase, "draft");
      assert.equal(m.state.demo, true);
      await record("mutual-draft");
      await switchTo("pilot");
      await heading("拟定验证章程").waitFor();
      const form = await expand("新建独立验证");
      for (const [key, value] of Object.entries({
        title: "制度检索验证",
        objective: "核对引用的版本是否正确",
        inside: "脱敏的试验问题",
        outside: "实际客户数据和业务承诺",
      }))
        await field(key, form).fill(value);
      await record("pilot-charter", form);
      const p = await send("新建独立验证");
      assert.equal(p.state.phase, "plan");
      assert.equal(p.state.linked, false);
      assert.notEqual(p.state.owner, p.state.reviewer);
      await record("pilot-draft");
    }
    async function emptyForecast() {
      await switchTo("rollout");
      await heading("安排分批上线").waitFor();
      await record("new-rollout");
      await switchTo("outlook");
      await heading("本期能落下多少订单").waitFor();
      for (const [key, value] of Object.entries({
        amount: "120000.50",
        probability: "80",
        locator: "合成纪要第 3 页",
        evidence: "客户已评估试点范围，尚需采购会议确认。",
        quote: "采购已批准",
        reason: "仍待买方决定。",
      }))
        await field(key).fill(value);
      await button("提交预测").click();
      await detail
        .getByText("请从原文中逐字选择引用。", { exact: true })
        .waitFor();
      assert(await page.locator("#verify").isHidden());
      await record("quote-warning", field("quote"));
      await field("quote").fill("尚需采购会议确认");
      const proposal = await send("提交预测");
      assert.equal(proposal.state.phase, "待复核");
      assert.equal(proposal.state.current.amount, 12000050);
      assert.equal(await button("核准预测").count(), 0);
      await record("proposed");
      await logout();
      await login(editor);
      await switchTo("outlook");
      const form = await expand("核准预测");
      await field("note", form).fill("对照第 3 页记录，保留为管道。");
      await record("review", form);
      const approved = await send("核准预测");
      assert.equal(approved.state.phase, "已复核");
      await record("approved");
      await field("question").fill("采购谁拍板");
      const risk = await send("查本次风险");
      assert.equal(risk.ctx.rev, approved.ctx.rev);
      assert.equal(risk.result.route, "rules");
      assert.equal(risk.result.approved, false);
      assert.deepEqual(
        risk.result.items.map((x) => x.key),
        ["buyer"],
      );
      await record("buyer-risk");
      await field("question").fill("能开多少发票");
      const none = await send("查本次风险");
      assert.equal(none.result.reason, "no_evidence");
      assert.equal(none.result.items.length, 0);
      await record("no-evidence");
      await reviewMeeting(9600040);
    }
    await page.goto(origin + "/console");
    const initial = await login(token);
    assert.equal(initial.module, "actions");
    if (linked) await linkedWork();
    else if (generation === "11") await emptyEvaluation();
    else await emptyForecast();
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
