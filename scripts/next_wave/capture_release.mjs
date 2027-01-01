// Run from the repository root. Node 22 and local Playwright Chromium required.
// node scripts/next_wave/capture_release.mjs <fresh-output-directory>
// Optional AF_ENTERPRISE_PYTHON and R26_PLAYWRIGHT override local installations.
// Each PNG is the actual element at 2x. Place frames at top left, never stretch.
// Pointer coordinates are in PNG pixels. Durations are editorial holds, not
// measurements of server latency. No project identifiers or login footage.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { mkdir, writeFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { delimiter, join, resolve } from "node:path";
import { createInterface } from "node:readline";

const require = createRequire(resolve("package.json"));
const { chromium } = require(process.env.R26_PLAYWRIGHT || "playwright");
const version = "24.49.0-alpha.5";
assert(process.argv[2], "Supply a new output directory");
const dest = resolve(process.argv[2]);
await mkdir(dest);
const env = {
  PATH: process.env.PATH,
  HOME: process.env.HOME,
  ...(process.env.TMPDIR ? { TMPDIR: process.env.TMPDIR } : {}),
  PYTHONDONTWRITEBYTECODE: "1",
  PYTHONPATH: ["backend", "backend/tests", "scripts", "scripts/next_wave", "."]
    .map((p) => resolve(p))
    .join(delimiter),
  AF_BROWSER_GENERATION: "20",
  AF_BROWSER_LINKED: "1",
  AF_ENTERPRISE_TEST: "1",
  AF_TEST_CLONE_SCHEMA: "1",
  DATABASE_URL: "sqlite://",
  WECHAT_AGENT_AUTO_START: "false",
  WECHAT_URL_SEARCH_ENABLED: "false",
  PENDING_ITEM_RECOVERY_ENABLED: "false",
  RESEARCH_JOB_WORKER_ENABLED: "false",
  COMMERCIAL_TEAM_MODE: "false",
  LLM_PROVIDER: "mock",
  STRATEGY_LLM_PROVIDER: "mock",
  HF_HUB_OFFLINE: "1",
  TRANSFORMERS_OFFLINE: "1",
  LANGSMITH_TRACING: "false",
  LANGCHAIN_TRACING_V2: "false",
  OPENBLAS_NUM_THREADS: "1",
  OMP_NUM_THREADS: "1",
};
const child = spawn(
  process.env.AF_ENTERPRISE_PYTHON || "backend/.venv311/bin/python",
  ["scripts/next_wave/enterprise_browser.py"],
  { env, stdio: ["pipe", "pipe", "ignore"] },
);
const exited = once(child, "exit");
let stage = "start ephemeral team";
let browser;
try {
  const lines = createInterface({ input: child.stdout });
  const [boot] = await Promise.race([
    once(lines, "line"),
    exited.then(() => []),
  ]);
  lines.close();
  child.stdout.resume();
  assert(boot);
  const { port, token, project, editor } = JSON.parse(boot);
  assert(Number.isInteger(port));
  const origin = "http://127.0.0.1:" + port;
  stage = "start Chromium";
  browser = await chromium.launch({
    headless: true,
    args: ["--disable-background-networking"],
  });
  const scale = 2,
    viewport = { width: 1320, height: 988 };
  const page = await browser.newPage({
    viewport,
    colorScheme: "light",
    deviceScaleFactor: scale,
    serviceWorkers: "block",
  });
  page.setDefaultTimeout(12000);
  let failed = false,
    posts = 0;
  page.on("pageerror", () => {
    failed = true;
  });
  page.on("response", (r) => {
    if (r.status() >= 400) failed = true;
  });
  await page.route("**/*", (route) => {
    const req = route.request();
    if (new URL(req.url()).origin !== origin) {
      failed = true;
      return route.abort();
    }
    if (req.method() === "POST") posts++;
    return route.continue();
  });
  const button = (name) => page.getByRole("button", { name, exact: true });
  const detail = page.locator("#detail");
  const question = detail.locator('[name="question"]');
  async function action(loc, ending) {
    const [res] = await Promise.all([
      page.waitForResponse((r) => r.url().endsWith("/enterprise/" + ending)),
      loc.click(),
    ]);
    assert.equal(res.status(), 200);
    assert.equal(res.headers()["x-af-contract"], version);
    await page.waitForFunction(
      () => !document.getElementById("notice").textContent.includes("正在核对"),
    );
    assert(
      !((await page.locator("#notice").getAttribute("class")) || "").includes(
        "error",
      ),
    );
    return (await res.json()).result;
  }
  stage = "open demo workspace";
  await page.goto(origin + "/console");
  await page.locator("#project").fill(project);
  await page.locator("#token").fill(token);
  await action(button("进入工作区"), "actions");
  await page.locator("#workspace").waitFor();
  assert.equal(await page.locator("#token").inputValue(), "");
  await action(page.locator('#steps button[data-module="finder"]'), "finder");
  await detail.locator('[name="role"]').selectOption("交付");
  async function ask(text) {
    await question.fill(text);
    const result = await action(button("查找经验"), "finder");
    await detail.locator(".ff-results").waitFor();
    return result;
  }
  async function sequence(name, locator) {
    const folder = join(dest, name);
    await mkdir(folder);
    await locator.evaluate((el) => el.scrollIntoView({ block: "start" }));
    const frames = [];
    let time = 0,
      cursor = null;
    const initialPosts = posts;
    async function capture(event, ms, click = false) {
      stage = name + " / " + event;
      const clean = await locator.evaluate((el) =>
        [
          el.innerText,
          ...Array.from(el.querySelectorAll("input"), (n) => n.value),
        ].join("\n"),
      );
      assert([project, token, editor].every((value) => !clean.includes(value)));
      assert(!failed);
      assert.equal(posts, initialPosts);
      const file =
        String(frames.length).padStart(2, "0") + "-" + event + ".png";
      const png = await locator.screenshot({ caret: "initial" });
      const width = png.readUInt32BE(16),
        height = png.readUInt32BE(20);
      await writeFile(join(folder, file), png, { flag: "wx" });
      frames.push({ file, t: time, ms, width, height, cursor, click });
      time += ms;
    }
    async function move(target, offset = 0) {
      const root = await locator.boundingBox(),
        b = await target.boundingBox();
      const x = Math.floor(b.x + (offset || b.width / 2)),
        y = Math.floor(b.y + b.height / 2);
      cursor = [
        Math.round((x - root.x) * scale),
        Math.round((y - root.y) * scale),
      ];
      await page.mouse.move(x, y, { steps: 8 });
      return { x, y };
    }
    async function hit(target, event, ms, offset = 0) {
      const { x, y } = await move(target, offset);
      await page.mouse.click(x, y, { delay: 55 });
      await capture(event, ms, true);
    }
    async function type(label, text, event) {
      const field = locator.getByLabel(label, { exact: true });
      await hit(field, event + "-focus", 160, 58);
      for (const [i, ch] of [...text].entries()) {
        await page.keyboard.type(ch);
        await capture(event + "-" + (i + 1), i === text.length - 1 ? 410 : 150);
      }
      assert.equal(await field.inputValue(), text);
    }
    async function finish() {
      assert(!failed);
      assert.equal(posts, initialPosts);
      const width = Math.max(...frames.map((f) => f.width)),
        height = Math.max(...frames.map((f) => f.height));
      const map = {
        version,
        name,
        scale,
        viewport,
        width,
        height,
        duration: time,
        frames,
      };
      await writeFile(
        join(folder, "timeline.json"),
        JSON.stringify(map, null, 2) + "\n",
        { flag: "wx" },
      );
      console.log(name, frames.length, width, height, time);
    }
    return { capture, hit, type, finish, move };
  }
  stage = "find acceptance";
  const goods = await ask(
    "订单要求交付80台，客户签收80台。实际验收数量跟订单一致吗？",
  );
  assert.equal(goods.comparison.status, "ambiguous");
  assert.equal(goods.proof.stage, "accepted");
  const intro = await sequence("proof-intro", detail.locator(".ff-details"));
  await intro.capture("missing-acceptance", 1800);
  await intro.finish();
  const card = detail.getByRole("region", { name: "凭证复核" });
  const sheet = card.locator(".ff-check");
  const proof = await sequence("proof", card);
  await proof.capture("start", 950);
  await proof.hit(sheet.locator("summary"), "open", 680, 100);
  await proof.type("目标数量", "80", "target");
  await proof.type("第 1 笔编号", "A1", "ref1");
  await proof.type("第 1 笔数值", "75", "qty1");
  await proof.hit(button("添加明细"), "add", 480);
  await proof.type("第 2 笔编号", "A2", "ref2");
  await proof.type("第 2 笔数值", "3", "qty2");
  await proof.hit(sheet.getByRole("checkbox"), "confirm", 750);
  assert(await sheet.getByRole("checkbox").isChecked());
  await proof.hit(button("复算差额"), "calculate", 2750);
  assert.match(
    await sheet.locator("output").innerText(),
    /验收通过 78.*目标数量 80.*少 2/,
  );
  await proof.finish();
  stage = "find handoff";
  const multi = await ask(
    "售前等原厂开通账号，销售跟进合同外的免费培训，交付负责返工。交接有哪些任务？",
  );
  assert.deepEqual(Object.keys(multi.routes).sort(), [
    "dependency",
    "rework",
    "scope",
  ]);
  assert.deepEqual(
    multi.handoff.map((item) => item.owner),
    ["售前", "销售", "交付"],
  );
  const brief = await sequence(
    "handoff-intro",
    detail.locator(".af-finder form"),
  );
  await brief.capture("request", 2100);
  await brief.finish();
  const handCard = detail.getByRole("region", { name: "交接核对清单" });
  const handoff = await sequence("handoff", handCard);
  const items = handCard.locator(".ff-handoffs li:not([hidden])");
  const status = handCard.getByRole("status");
  async function completed(count, visible) {
    assert.equal(await items.count(), visible);
    assert.equal(await status.innerText(), "已核对 " + count + " / 3");
  }
  await completed(0, 3);
  await handoff.capture("tasks", 1600);
  await handoff.hit(items.first().getByRole("checkbox"), "check-first", 1300);
  await completed(1, 3);
  await handoff.hit(button("只看未核对"), "pending-only", 1650);
  await completed(1, 2);
  await handoff.hit(items.first().getByRole("checkbox"), "check-second", 1600);
  await completed(2, 1);
  await handoff.hit(button("显示全部"), "all", 2050);
  await completed(2, 3);
  await handoff.finish();
  stage = "enter payment question";
  await question.fill("");
  const query = await sequence("bank-query", detail.locator(".af-finder form"));
  await query.capture("ready", 450);
  await query.hit(question, "focus", 200, 78);
  const parts = [
    "应收",
    "8000元，",
    "第一笔到账",
    "6000元，",
    "第二笔金额",
    "还没确认。",
    "回款目标",
    "是否达标？",
  ];
  for (const [i, part] of parts.entries()) {
    await page.keyboard.insertText(part);
    await query.capture(
      "phrase-" + (i + 1),
      i === parts.length - 1 ? 720 : 320,
    );
  }
  assert.equal(await question.inputValue(), parts.join(""));
  const submit = button("查找经验");
  await query.move(submit);
  await page.mouse.down();
  await query.capture("submit", 140, true);
  await query.finish();
  const pending = page.waitForResponse(
    (r) =>
      r.request().method() === "POST" && r.url().endsWith("/enterprise/finder"),
  );
  await page.mouse.up();
  const response = await pending;
  assert.equal(response.status(), 200);
  assert.equal(response.headers()["x-af-contract"], version);
  const bank = (await response.json()).result;
  assert.equal(bank.comparison.status, "ambiguous");
  assert.equal(bank.proof.title, "银行流水");
  const panel = detail.locator(".ff-details");
  await panel.waitFor();
  assert.match(await panel.innerText(), /请补充尚未确认/);
  const answer = await sequence("bank-result", panel);
  await answer.capture("unconfirmed", 3450);
  await answer.hit(panel.locator(".ff-events summary"), "reasoning", 2150, 90);
  await answer.finish();
  await button("断开会话").click();
  await page.locator("#start").waitFor();
  assert(!failed);
  await page.close();
} catch (error) {
  throw Error(stage + " failed (" + error.name + ")");
} finally {
  if (!child.stdin.destroyed) child.stdin.end();
  if (browser) await browser.close();
  const [code] = await exited;
  assert.equal(code, 0, "isolated team stopped unexpectedly");
}
