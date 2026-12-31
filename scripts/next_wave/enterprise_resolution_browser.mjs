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
    ["13", "14"].includes(generation) &&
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
        generation === "13" ? 13 : 15,
      );
      for (const key of ["signoff", "variance"]) {
        assert.equal(
          await page.locator('#steps [data-module="' + key + '"]').count(),
          generation === "13" ? 0 : 1,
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
        .locator(
          ".scope-stats strong, .est-stats strong, .so-stats dd, .vr-economics strong",
        )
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

    async function linkedWork() {
      await switchTo("scope");
      const scope = await send("查看计价清单");
      assert.equal(scope.result.handoff.items.length, 2);
      assert.deepEqual(
        await readDownload("下载内部计价清单", "scope-handoff.json"),
        scope.result.handoff,
      );
      await record("scope");
      const price = await switchTo("estimate");
      assert.equal(price.state.phase, "accepted");
      const handoff = await send("生成交接清单");
      const data = await readDownload("下载交接清单", "estimate-handoff.json");
      assert.deepEqual(data, handoff.result.brief);
      assert.equal(data.total, 400000);
      assert(!Object.hasOwn(data, "cost"));
      await record("estimate");
      await expand("比较议价与超支");
      const scenario = await send("比较议价与超支");
      assert.equal(scenario.result.compare.profit_delta, -40000);
      await record("scenario");
      if (generation === "13") return;
      const state = await switchTo("signoff");
      assert.equal(state.state.phase, "accepted");
      const proof = await send("生成签收摘要");
      assert.deepEqual(
        await readDownload("下载内部签收摘要", "signoff-internal.json"),
        proof.result.receipt,
      );
      await record("signoff");
      await switchTo("variance");
      const open = await send("从验收单开始复盘");
      assert.equal(open.state.gap, -180000);
      await record("gap");
      await field("cause").selectOption("reuse");
      await field("proof").fill("两店复用工时表 04");
      assert.equal((await send("登记差额")).state.gap, 0);
      await field("remedy").fill("复验两店流程，核对节省的返工时间");
      await send("由我跟进整改");
      await field("before").fill("60");
      await field("after").fill("30");
      await field("evidence").fill("复测数据第 7 行");
      assert.equal((await send("提交实测")).state.phase, "submitted");
      await logout();
      await login(editor);
      await switchTo("variance");
      const review = await expand("复核结果");
      await field("approve", review).selectOption("true");
      await field("reason", review).fill("已核对相同样本");
      const approved = await send("复核结果");
      assert.equal(approved.state.phase, "closed");
      assert.equal(approved.state.current.attempts[0].share, false);
      const file = await send("生成内部复盘单");
      assert.deepEqual(
        await readDownload("下载内部复盘单", "variance-review.json"),
        file.result.report,
      );
      await record("review");
    }
    async function blank() {
      if (generation === "14") {
        await switchTo("signoff");
        await heading("承接变更验收").waitFor();
        await record("await-signoff");
        await switchTo("variance");
        await button("重复返工").click();
        assert.equal(await field("question").inputValue(), "重复返工");
        await field("question").fill("返工和重新验收");
        const none = await send("查找同类经验");
        assert.equal(none.result.cards.length, 0);
        await record("no-lessons");
      }
      await switchTo("estimate");
      await heading("等待核准的变更范围").waitFor();
      await record("await-estimate");
      await switchTo("scope");
      await heading("需求变更立案").waitFor();
      await expand("载入追加站点演练");
      await send("载入追加站点演练");
      await record("draft");
      const panel = await expand("登记客户确认");
      await field("proof", panel).fill("第六页合成纪要");
      await field("excerpt", panel).fill(
        "新增站点和日报以本轮核对的范围为准。",
      );
      await send("登记客户确认");
      await send("提交独立复核");
      await logout();
      await login(editor);
      await switchTo("scope");
      const review = await expand("核准变更");
      await field("note", review).fill("与澄清函一致");
      const ok = await send("核准变更");
      assert.equal(ok.state.phase, "approved");
      await switchTo("estimate");
      await record("new-estimate");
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
