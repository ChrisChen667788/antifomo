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
    ["15", "16"].includes(generation) &&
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
        generation === "15" ? 17 : 19,
      );
      for (const key of ["trace", "briefing"]) {
        assert.equal(
          await page.locator('#steps [data-module="' + key + '"]').count(),
          generation === "15" ? 0 : 1,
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
      const term = await switchTo("vocabulary");
      assert.equal(term.state.enabled, 1);
      await record("term");
      await switchTo("finder");
      await field("role").selectOption("服务");
      await field("question").fill("银杏返场");
      const hit = await read("查找经验");
      assert.deepEqual(hit.routes, { rework: "project" });
      assert.equal(hit.cards[0].projects, 1);
      assert.equal(hit.cards[0].improved, 1);
      assert.equal(hit.role, "服务");
      assert.equal(await field("question").inputValue(), "银杏返场");
      await record("lookup");
      await button("用这些分类调整筛选").click();
      const saved = await send("保存筛选");
      assert.equal(saved.state.filters.length, 1);
      assert.equal(await field("question").inputValue(), "");
      assert(!JSON.stringify(saved.state.filters).includes("银杏"));
      await record("saved");
      const rerun = await read("重新查询");
      assert.deepEqual(rerun.cards, hit.cards);
      await field("outcome").selectOption("未改善");
      const filtered = await read("查找经验");
      assert.equal(filtered.status, "filtered");
      await record("filtered");
      const removed = await send("移除筛选");
      assert.deepEqual(removed.state.filters, []);
      await switchTo("vocabulary");
      for (const label of ["撤回用语", "归档并释放名额"]) {
        step = label;
        const summary = detail
          .locator("summary")
          .filter({ hasText: label })
          .first();
        const form = summary.locator("..");
        if (!(await form.evaluate((e) => e.open))) await summary.click();
        await field("reason", form).fill("试用结束，已核对替代口径");
        const done = await send(label);
        assert.equal(done.state.enabled, 0);
        if (label === "归档并释放名额") {
          assert.equal(done.state.retired.length, 1);
          assert.deepEqual(done.state.rows, []);
          await record("archive");
        }
      }
      if (generation === "15") return;
      await switchTo("trace");
      await heading("核对项目依据").waitFor();
      await field("question").fill("全流程");
      const proof = await send("查证项目");
      assert(proof.result.cards.length);
      await record("trace");
      const listing = await send("生成核验清单");
      assert.deepEqual(
        await readDownload("下载核验清单", "trace-list.json"),
        listing.result.manifest,
      );
      await record("manifest");
      await switchTo("briefing");
      await heading("交接已接收").waitFor();
      const received = await send("生成交接摘要");
      assert.deepEqual(
        await readDownload("下载交接摘要", "briefing-receipt.json"),
        received.result.receipt,
      );
      await record("briefing");
    }
    async function blank() {
      await switchTo("finder");
      await heading("找项目经验").waitFor();
      await field("question").fill("今天开会的会议室在哪");
      const off = await read("查找经验");
      assert.equal(off.status, "unknown");
      await record("unknown");
      await field("question").fill("不查返工，只看客户免费加需求");
      const scoped = await read("查找经验");
      assert.deepEqual(scoped.excluded, ["rework"]);
      assert.deepEqual(Object.keys(scoped.routes), ["scope"]);
      assert.equal(scoped.status, "no_evidence");
      await record("negation");
      await button("重复返工").click();
      await detail.locator(".ff-picks button[value=dependency]").click();
      const multi = await read("查找经验");
      assert.deepEqual(multi.routes, {
        rework: "selected",
        dependency: "selected",
      });
      await record("manual");
      await switchTo("vocabulary");
      await record("pending");
      if (generation === "15") return;
      await switchTo("trace");
      await record("empty");
      await switchTo("briefing");
      await record("await-evidence");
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
