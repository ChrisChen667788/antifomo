// Headless UI test. Uses synthetic HTTP responses; the service isn't started.
import assert from "node:assert/strict";
import { createHash, randomUUID } from "node:crypto";
import { createRequire } from "node:module";
import { readFile, mkdir, mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";

const { chromium } = createRequire(import.meta.url)(
  process.env.R26_PLAYWRIGHT || "playwright",
);
const output = process.env.AF_PARTNER_CHECKS;
if (output) await mkdir(output, { recursive: true });
const origin = "http://127.0.0.1:31999",
  project = randomUUID(),
  invite = randomUUID();
const base = "/api/commercial/opportunities/" + project + "/review-lab/";
const html = await readFile(
  new URL("./candidate_console.html", import.meta.url),
);
const pdf = Buffer.from("%PDF-1.4\nSynthetic dispute fixture\n%%EOF");
const receipt = "b".repeat(64),
  ownerRef = "c".repeat(64),
  partnerRef = "d".repeat(64);
const sha256 = createHash("sha256").update(pdf).digest("hex");
const time = "2031-01-05T13:00:00Z";
const file = (version) => ({
  link: randomUUID(),
  version,
  sha256,
  size: pdf.length,
  acknowledged: false,
});
let model = { revision: 1, lot: "A", file: file(1), cases: [] },
  role,
  session,
  changeWhileDownloading = false;
const errors = [],
  writes = [];
const work = await mkdtemp(join(tmpdir(), "af-dispute-"));
let browser;
try {
  browser = await chromium.launch({
    headless: true,
    timeout: 100000,
    downloadsPath: work,
  });
  const context = await browser.newContext({
    acceptDownloads: true,
    serviceWorkers: "block",
    locale: "zh-CN",
    viewport: { width: 1280, height: 900 },
  });
  const page = await context.newPage();
  page.setDefaultTimeout(35000);
  page.on("pageerror", (e) => errors.push(e.message));
  await context.route("**/*", async (route) => {
    const r = route.request(),
      u = new URL(r.url());
    try {
      assert.equal(u.origin, origin);
      assert(!u.hash && !u.search);
      const headers = {
        "X-AF-Contract": "5.9.0-alpha.1",
        "X-AF-Audience": role,
        "Cache-Control": "no-store",
      };
      const respond = (json) => route.fulfill({ headers, json });
      if (u.pathname === "/console") {
        assert(!r.headers().authorization);
        return route.fulfill({
          headers,
          body: html,
          contentType: "text/html; charset=utf-8",
        });
      }
      assert.equal(r.headers().authorization, "Bearer " + session);
      if (u.pathname === base + "partner") {
        assert.equal(r.method(), "GET");
        return respond({
          items: [
            {
              status: "active",
              host: role === "host",
              invite,
              lot: "A",
              until: "2031-02-01T00:00:00Z",
            },
          ],
        });
      }
      assert.equal(u.pathname, base + "partner-pdf/" + invite);
      const cmd = r.postDataJSON();
      assert.equal(cmd.lot, model.lot);
      if (cmd.action === "status") return respond(model);
      for (const field of ["link", "sha256", "version"])
        assert.equal(cmd[field], model.file[field]);
      if (cmd.action === "open") {
        assert.equal(role, "partner");
        if (changeWhileDownloading) {
          model.revision++;
          changeWhileDownloading = false;
        }
        return route.fulfill({
          headers: { ...headers, "X-Partner-Receipt": receipt },
          contentType: "application/pdf",
          body: pdf,
        });
      }
      assert.match(cmd.idempotency_key, /^[a-f0-9]{32}$/);
      assert.equal(cmd.revision, model.revision);
      const item = model.cases.at(-1);
      if (cmd.action === "dispute") {
        assert.equal(role, "partner");
        assert.equal(cmd.reason, "scope");
        model.cases.push({
          stage: "frozen",
          version: cmd.version,
          reason: cmd.reason,
          sha256,
          opened_at: time,
        });
        model.file.acknowledged = false;
      } else if (cmd.action === "respond") {
        assert.equal(role, "host");
        assert.equal(item.stage, "frozen");
        assert.equal(cmd.evidence, ownerRef);
        Object.assign(item, {
          stage: "reviewed",
          decision: cmd.decision,
          reviewed_at: time,
          review_ref: ownerRef,
        });
      } else if (cmd.action === "resolve") {
        assert.equal(role, "partner");
        assert.equal(item.stage, "reviewed");
        assert.equal(cmd.decision, item.decision);
        assert.equal(cmd.evidence, partnerRef);
        Object.assign(item, {
          stage: "resolved",
          closed_at: time,
          resolution_ref: partnerRef,
        });
      } else if (cmd.action === "withdraw") {
        assert.equal(role, "host");
        item.stage = "withdrawn";
        item.at = time;
        model.file = null;
        model.blocked = false;
      } else {
        assert.equal(role, "partner");
        assert.equal(cmd.action, "ack");
        assert.equal(cmd.receipt, receipt);
        assert(
          cmd.confirmed &&
            (!item ||
              (item.stage === "resolved" && item.decision === "retain")),
        );
        model.file.acknowledged = true;
      }
      writes.push(cmd.action);
      model.revision++;
      return respond(model);
    } catch (e) {
      errors.push(e.message);
      return route.abort();
    }
  });
  const button = (name) => page.getByRole("button", { name, exact: true });
  const click = (name) => button(name).click();
  const wait = () => page.locator('#work:not([aria-busy="true"])').waitFor();
  async function check(label, ...absent) {
    await wait();
    assert.deepEqual(errors, []);
    for (const name of absent)
      assert.equal(await button(name).count(), 0, name);
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth + 1,
      ),
    );
    assert(!(await page.locator("body").innerText()).includes(session));
    if (output)
      await page.screenshot({
        path: join(output, label + ".png"),
        fullPage: true,
      });
    console.log(label, "OK");
  }
  async function connect(audience, width = 1280) {
    role = audience;
    session = randomUUID();
    await page.setViewportSize({ width, height: 900 });
    await page.goto(origin + "/console", { timeout: 100000 });
    await page.locator("#start:enabled").waitFor();
    await page.locator("#project").fill(project);
    await page.locator("#token").fill(session);
    await click("进入工作区");
    await click("读取有效邀请");
    await click("核对附件");
    await button("重新读取附件").waitFor();
    await wait();
  }
  async function confirm(name) {
    await click(name);
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "确认", exact: true })
      .click();
    await wait();
    assert.deepEqual(errors, []);
  }
  async function download() {
    const [d] = await Promise.all([
      page.waitForEvent("download"),
      click("下载并校验 PDF"),
    ]);
    assert.equal(await d.failure(), null);
    assert.equal(
      d.suggestedFilename(),
      "partner-v" + model.file.version + ".pdf",
    );
    await wait();
  }
  for (const [v, decision, other] of [
    [1, "重新交付", "保留原版"],
    [2, "保留原版", "重新交付"],
  ]) {
    if (v === 2) {
      model.file = file(2);
      model.revision++;
    }
    await connect("partner", 390);
    await download();
    await button("签收附件").waitFor();
    await confirm("提出争议 · 范围不符");
    await download();
    await check(
      v + "-frozen",
      "签收附件",
      "提出争议 · 范围不符",
      "提议" + decision,
      "确认" + decision,
    );
    await connect("host");
    await button("撤回附件").waitFor();
    await check(v + "-host", "交付新版本", "确认" + decision, "签收附件");
    await page.locator("#caseRef").fill("bad");
    await click("提议" + decision);
    await page.getByText("请核对复核凭证摘要。", { exact: true }).waitFor();
    assert.equal(model.cases.at(-1).stage, "frozen");
    await page.locator("#caseRef").fill(ownerRef);
    await confirm("提议" + decision);
    await check(
      v + "-reviewed",
      "交付新版本",
      "确认" + decision,
      "提议" + decision,
      "签收附件",
    );
    await connect("partner", 320);
    await download();
    await button("确认" + decision).waitFor();
    await check(v + "-confirm", "签收附件", "确认" + other, "提议" + decision);
    await page.locator("#caseRef").fill(partnerRef);
    await confirm("确认" + decision);
    await check(v + "-resolved", "签收附件", "确认" + decision);
    await download();
    if (v === 1) {
      await check("1-replace-no-ack", "签收附件");
      await connect("host");
      await button("交付新版本").waitFor();
    } else {
      await confirm("签收附件");
      assert(model.file.acknowledged);
      await check("2-retain-ack", "签收附件");
    }
  }
  model.file = file(3);
  model.revision++;
  changeWhileDownloading = true;
  await connect("partner");
  await click("下载并校验 PDF");
  await page
    .getByText("内容或权限已经变化，请重新读取后核对。", { exact: true })
    .waitFor();
  await check("3-concurrent-change", "签收附件");
  await click("读取有效邀请");
  await click("核对附件");
  await confirm("提出争议 · 范围不符");
  model.blocked = true;
  await connect("host");
  await button("撤回附件").waitFor();
  await check("3-blocked", "交付新版本", "提议重新交付", "提议保留原版");
  await confirm("撤回附件");
  await page.getByText("暂无可领取附件。", { exact: true }).waitFor();
  await check("3-withdrawn", "签收附件", "撤回附件");
  assert.deepEqual(writes, [
    "dispute",
    "respond",
    "resolve",
    "dispute",
    "respond",
    "resolve",
    "ack",
    "dispute",
    "withdraw",
  ]);
  await context.close();
  console.log(
    "Synthetic only. All requests intercepted.",
    writes.length,
    "writes.",
  );
} finally {
  await browser?.close();
  await rm(work, { recursive: true, force: true });
}
