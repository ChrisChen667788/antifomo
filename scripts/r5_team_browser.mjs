// Exercise the real team entry with an isolated, locally bootstrapped fixture.
import assert from "node:assert/strict";
import { signInFromForm } from "./r5_browser_signin.mjs";
import fs from "node:fs/promises";
import path from "node:path";
import puppeteer from "puppeteer-core";

const file = process.env.COMMERCIAL_E2E_SEED;
if (!file) throw new Error("Provide the isolated commercial test account file");
const seed = JSON.parse(await fs.readFile(file, "utf8"));
const web = new URL(process.env.COMMERCIAL_E2E_WEB ?? "http://127.0.0.1:3057");
const api = new URL(process.env.COMMERCIAL_E2E_API ?? "http://127.0.0.1:8357");
for (const url of [web, api]) assert(["127.0.0.1", "localhost"].includes(url.hostname));
const browser = await puppeteer.launch({
  headless: true,
  executablePath:
    process.env.CHROME_PATH ?? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
});
try {
  const page = await browser.newPage();
  await page.setViewport({ width: 1440, height: 1000 });
  const errors = [],
    requests = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  page.on("response", (response) => {
    if (new URL(response.url()).origin === api.origin)
      requests.push({ path: new URL(response.url()).pathname, status: response.status() });
  });
  async function click(label) {
    if (process.env.R5_BROWSER_TRACE) console.error("UI", label);
    await page.waitForFunction(
      (text) =>
        Array.from(document.querySelectorAll("button,summary")).some(
          (el) => el.textContent.trim() === text && !el.disabled,
        ),
      {},
      label,
    );
    await page.evaluate(
      (text) =>
        Array.from(document.querySelectorAll("button,summary"))
          .find((el) => el.textContent.trim() === text && !el.disabled)
          .click(),
      label,
    );
  }
  const has = (text) => page.waitForFunction((v) => document.body.innerText.includes(v), {}, text);
  const fixturePath =
    process.env.COMMERCIAL_E2E_OBJECTS ?? path.join(path.dirname(file), "objects.json");
  const objects = JSON.parse(await fs.readFile(fixturePath, "utf8"));
  const extraWrites = [];
  await page.goto(new URL("/commercial", web).href, { waitUntil: "networkidle2" });
  await signInFromForm(page, seed.username, seed.password);
  await has("旧资料迁移");
  await click("旧资料迁移");
  await has("选择来源");
  await page.waitForNetworkIdle();
  assert(requests.some((req) => req.path.endsWith("/migrations/candidates") && req.status === 200));
  if (objects.legacy_focus_id) {
    await page.waitForSelector('label input[type="checkbox"]');
    if (await page.evaluate(() => Array.from(document.querySelectorAll("button")).some((b) => b.textContent.trim() === "授权给本空间"))) {
      await click("授权给本空间");
      await click("确认授权给本空间");
      await has("已获授权");
    }
    await page.evaluate(() => {
      const label = Array.from(document.querySelectorAll("label")).find((el) => el.textContent.includes("演练专用旧版行动资料"));
      if (!label) throw new Error("Missing synthetic legacy fixture");
      label.querySelector("input").click();
    });
    await click("预演所选资料（1）");
    await has("本次预演共 1 项，可迁入 1 项");
    await click("提交这一批次");
    await has("已收到迁移回执");
    await click("撤回批次");
    await click("确认撤回此批次");
    await has("已收到撤回回执");
    await click("核对我的原件");
    await has("合成原件：回访前核对验收人。");
    await click("撤销授权");
    await click("确认撤销授权");
    await has("待授权");
    extraWrites.push("source_grant", "migration_apply", "migration_withdraw", "source_revoke");
  }
  await click("情报雷达");
  await has("机会分派");
  await click("机会分派");
  await has("待我处理");
  await click("待我处理");
  await page.waitForFunction(
    () => new URL(location.href).searchParams.get("radar_view") === "mine",
  );
  await page.waitForNetworkIdle();
  assert(requests.some((req) => req.path.endsWith("/signal-inbox") && req.status === 200));
  // Use the isolated account and a known synthetic opportunity. Never pick the first real record.
  const login = await fetch(new URL("/api/commercial/auth/login", api), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: seed.username, password: seed.password }),
  });
  assert(login.ok);
  const bearer = (await login.json()).access_token;
  const headers = { Authorization: "Bearer " + bearer, "Content-Type": "application/json" };
  const previousDeadline = "澄清截止时间由2030年11月28日 12:00";
  const correctedDeadline = previousDeadline + "更正为2030年11月30日 12:00（北京时间）";
  let dealTitle, correctionSpanId;
  try {
    const original = await fetch(
      new URL("/api/commercial/opportunities/" + encodeURIComponent(objects.opportunity_id), api),
      { headers },
    );
    assert(original.ok);
    const marker = await original.json();
    assert.equal(marker.space_id, seed.space_id);
    assert.equal(marker.owner_id, seed.user_id);
    assert.equal(
      marker.title,
      "仓储知识库项目（演练）",
      "Require the designated isolated browser fixture",
    );
    async function seedRecord(pathname, payload) {
      const result = await fetch(new URL(pathname, api), {
        method: "POST",
        headers,
        body: JSON.stringify(payload),
      });
      assert(
        result.ok,
        "Unable to prepare synthetic procurement fixture " + pathname + " (" + result.status + ")",
      );
      return result.json();
    }
    const source = await seedRecord("/api/intelligence/sources", {
      space_id: seed.space_id,
      idempotency_key: "r5-ui-procurement-source",
      name: "浏览器演练采购公告",
      entry_url: "https://local-uat.invalid/start",
      approved_domains: ["local-uat.invalid"],
      authorization_ref: "synthetic_fixture",
      kind: "procurement",
      status: "active",
    });
    const imported = await seedRecord("/api/intelligence/sources/" + source.id + "/imports", {
      idempotency_key: "r5-ui-procurement-notice",
      url: "https://local-uat.invalid/notice",
      title: "模拟采购公告：工单知识检索服务",
      body: "采购人：浏览器演练工厂。\n项目编号：UAT-218。\n项目内容：测试工单数据检索，响应人需核实系统接口。\n" + correctedDeadline,
      authorization_ref: "synthetic_fixture",
    });
    const sid = imported.signals[0].id;
    correctionSpanId = imported.signals[0].spans.find(span => span.text.includes(correctedDeadline))?.id;
    assert(correctionSpanId, "Synthetic notice must have the complete dated correction");
    const account = await seedRecord("/api/commercial/accounts", {
      space_id: seed.space_id,
      name: "浏览器演练工厂",
      signal_ids: [sid],
      idempotency_key: "r5-ui-procurement-account",
    });
    const deal = await seedRecord("/api/commercial/opportunities", {
      space_id: seed.space_id,
      account_id: account.id,
      signal_id: sid,
      title: "浏览器验收采购机会（合成）",
      owner_id: seed.user_id,
      next_action: "核对接口与需求",
      reason: "本机隔离演练",
      idempotency_key: "r5-ui-procurement-opportunity",
    });
    dealTitle = deal.title;
  } finally {
    await fetch(new URL("/api/commercial/auth/logout", api), { method: "POST", headers });
  }
  const sampleId = crypto.randomUUID().slice(0, 8);
  const saved = [];
  async function field(label, value, { select = false } = {}) {
    const target = await page.waitForFunction(
      (text) =>
        Array.from(document.querySelectorAll("label"))
          .filter(
            (l) => l.firstChild?.textContent?.trim() === text && l.control?.getClientRects().length,
          )
          .map((l) => l.control)[0] ?? false,
      {},
      label,
    );
    const el = target.asElement();
    assert(el, "missing form field " + label);
    if (select) {
      await page.waitForFunction((node, wanted) => [...node.options].some((o) => o.value === wanted), {}, el, value);
      await el.select(value);
    }
    else
      await el.evaluate((node, input) => {
        const proto =
          node.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
        Object.getOwnPropertyDescriptor(proto, "value").set.call(node, input);
        node.dispatchEvent(new Event("input", { bubbles: true }));
      }, value);
    await target.dispose();
  }
  async function savedWrite(suffix, button) {
    const response = page.waitForResponse(
      (r) => new URL(r.url()).pathname.endsWith(suffix) && r.request().method() === "POST",
    );
    await click(button);
    const result = await response;
    assert.equal(result.status(), 200, "save failed " + suffix);
    saved.push(suffix);
  }
  if (seed.accounts?.sa) {
    await click("全部机会");
    await has("演练仓储知识库采购公告");
    await page.evaluate(() => Array.from(document.querySelectorAll("button"))
      .find((b) => b.querySelector("strong")?.textContent === "演练仓储知识库采购公告").click());
    await page.waitForNetworkIdle();
    await field("处理方式", "assigned", { select: true });
    await field("跟进负责人", seed.accounts.sa.user_id, { select: true });
    await field("处理理由", "核对采购公告 " + sampleId);
    const assigned = page.waitForResponse((r) => r.request().method() === "POST" && new URL(r.url()).pathname.endsWith("/triage"));
    await click("保存处理决定");
    assert.equal((await assigned).status(), 200);
    extraWrites.push("radar_assignment");
  }
  await click("客户与商机");
  await page.waitForFunction(
    (title) =>
      Array.from(document.querySelectorAll("button")).some((b) => b.textContent.includes(title)),
    {},
    dealTitle,
  );
  await page.evaluate(
    (title) =>
      Array.from(document.querySelectorAll("button"))
        .find((b) => b.textContent.includes(title))
        .click(),
    dealTitle,
  );
  await click("六卡与行动");
  await has("本项目行动");
  await click("拜访准备与记录");
  await has("三个发现问题");
  await field("客户确认的事实", "合成客户确认提供样本 " + sampleId);
  await field("下一步", "核实授权样本字段 " + sampleId);
  const colleague = seed.accounts?.sa;
  await field("行动负责人", colleague?.user_id ?? seed.user_id, { select: true });
  // Drop the first committed response to exercise an ordinary retry after a lost acknowledgement.
  const cdp = await page.createCDPSession();
  await cdp.send("Fetch.enable", { patterns: [{ urlPattern: api.origin + "/api/commercial/opportunities/*/meetings", requestStage: "Response" }] });
  let firstRequestKey;
  const lostReceipt = new Promise((resolve, reject) => {
    const deadline = AbortSignal.timeout(30000);
    deadline.addEventListener("abort", () => reject(new Error("Missing committed meeting response")), { once: true });
    cdp.on("Fetch.requestPaused", async (event) => {
      try {
        if (event.request.method === "POST" && event.responseStatusCode === 200) {
          firstRequestKey = JSON.parse(event.request.postData).idempotency_key;
          await cdp.send("Fetch.failRequest", { requestId: event.requestId, errorReason: "ConnectionReset" });
          resolve();
        } else {
          await cdp.send("Fetch.continueRequest", { requestId: event.requestId });
        }
      } catch (err) { reject(err); }
    });
  });
  await click("保存拜访并分派");
  await lostReceipt;
  await cdp.detach();
  const retry = page.waitForRequest((req) => req.method() === "POST" && new URL(req.url()).pathname.endsWith("/meetings"));
  await savedWrite("/meetings", "保存拜访并分派");
  assert.equal(JSON.parse((await retry).postData()).idempotency_key, firstRequestKey);
  await has("拜访和下一步任务已保存");
  await click("六卡与行动");
  await has("核实授权样本字段 " + sampleId);
  await click("资料与引用");
  await has("产品缺口");
  await field("方案中的具体字段", "样本脱敏");
  await field("处理结论", "missing", { select: true });
  await field("业务问题与理由", "演练待补资料 " + sampleId);
  await field("跟进人", seed.user_id, { select: true });
  await savedWrite("/citations", "保存字段结论");
  await has("演练待补资料 " + sampleId);
  await click("会审与演练");
  await has("新人演练");
  await click("提出议题");
  await field("待决策问题", "是否投入接口核实 " + sampleId);
  await savedWrite("/decision-reviews", "发起会审");
  await has("是否投入接口核实 " + sampleId);
  await click("政策与投标响应");
  await has("政策适用核对");
  await click("建立标包");
  await field("标包编号", "UAT-" + sampleId);
  await field("标包名称", "接口核查演练包");
  await savedWrite("/bids", "建立响应矩阵");
  await has("UAT-" + sampleId);
  await click("登记公告更正");
  await field("更正类型", "question", { select: true });
  await field("更正公告原文", correctionSpanId, { select: true });
  await field("更正原文", previousDeadline);
  await field("更正后的时间（北京时间）", "2030-11-28T12:00");
  const rejectedDeadline = page.waitForResponse(r => r.request().method() === "POST" && new URL(r.url()).pathname.endsWith("/corrections"));
  await click("核对并登记更正");
  const rejected = await rejectedDeadline;
  assert.equal(rejected.status(), 422);
  await has("填写的时间与更正原文不一致");
  await field("更正原文", correctedDeadline);
  await field("更正后的时间（北京时间）", "2030-11-30T12:00");
  await savedWrite("/corrections", "核对并登记更正");
  await click("查看标包日历和我的提醒");
  await has("2030-11-30 12:00:00（北京时间）");
  await click("交付与服务移交");
  await has("交付项目");
  await click("架构与 POC");
  await click("建立同样本对照验证");
  await field("指标名称", "响应时间");
  await field("目标值", "3");
  await field("用量单位", "秒");
  const pocFields = {
    验证名称: "接口可用性验证 " + sampleId,
    共同业务样本: "合成脱敏工单",
    验证环境: "隔离测试环境",
    数据规模: "10 行",
    接口边界: "只读测试接口",
    计算资源: "本机 CPU",
    网络约束: "回环地址",
    验收条件: "复核响应时间",
    回退条件: "切回人工核对",
    流程优化取舍依据: "人工录入重复",
    数据治理取舍依据: "先校准字段",
    "AI 应用取舍依据": "先收集样本",
  };
  for (const [name, value] of Object.entries(pocFields)) await field(name, value);
  await field("验证负责人", seed.user_id, { select: true });
  await field("流程优化路线", "selected", { select: true });
  await field("数据治理路线", "deferred", { select: true });
  await field("AI 应用路线", "excluded", { select: true });
  await savedWrite("/pocs", "保存验证对照");
  await has("接口可用性验证 " + sampleId);
  await click("服务移交");
  await has("服务移交包");
  await page.waitForNetworkIdle();
  const readBack = [];
  if (colleague) {
    const task = "核实授权样本字段 " + sampleId;
    await click("今日工作");
    await has("刷新今日工作");
    await page.waitForNetworkIdle();
    assert(!(await page.evaluate((title) => document.body.innerText.includes(title), task)),
      "The author's personal queue must exclude work delegated to a colleague");

    await click("退出登录");
    await page.reload({ waitUntil: "networkidle2" });
    await signInFromForm(page, colleague.username, colleague.password);
    await has(task);
    await page.evaluate((name) =>
      Array.from(document.querySelectorAll("button")).find((b) => b.querySelector("strong")?.textContent === name).click(), task);
    const openTask = await page.waitForFunction((name) =>
      Array.from(document.querySelectorAll("article")).find((a) => a.querySelector("h3")?.textContent === name && a.querySelector("details[open]")) || false,
      {}, task);
    const done = page.waitForResponse((response) => response.request().method() === "PATCH" && /\/assignments\/[^/]+$/.test(new URL(response.url()).pathname));
    await openTask.asElement().evaluate((row) =>
      Array.from(row.querySelectorAll("button")).find((button) => button.textContent.trim() === "完成任务").click());
    assert.equal((await done).status(), 200);
    await has("已完成");
    const savedMeetings = page.waitForResponse((res) => res.request().method() === "GET" && new URL(res.url()).pathname.endsWith("/meetings"));
    await click("拜访准备与记录");
    await has("合成客户确认提供样本 " + sampleId);
    assert.equal((await (await savedMeetings).json()).items.filter((row) => row.data.customer_facts === "合成客户确认提供样本 " + sampleId).length, 1);
    readBack.push("meeting");
    await click("资料与引用");
    await has("演练待补资料 " + sampleId);
    readBack.push("citation");
    await click("会审与演练");
    await has("是否投入接口核实 " + sampleId);
    readBack.push("decision_review");
    await click("政策与投标响应");
    await has("UAT-" + sampleId);
    await click("查看标包日历和我的提醒");
    await has("2030-11-30 12:00:00（北京时间）");
    readBack.push("bid", "corrected_deadline");
    await click("交付与服务移交");
    await has("交付项目");
    await click("架构与 POC");
    await has("接口可用性验证 " + sampleId);
    readBack.push("poc");
    await click("情报雷达");
    await click("机会分派");
    await click("待我处理");
    await has("演练仓储知识库采购公告");
    readBack.push("radar_assignment");
    await click("今日工作");
    await has("刷新今日工作");
    await page.waitForNetworkIdle();
    assert(!(await page.evaluate((name) => document.body.innerText.includes(name), task)),
      "Completed work must leave the assignee's open queue");
  }
  const mobileChecks = [];
  await page.setViewport({ width: 390, height: 844 });
  const toggle = await page.waitForSelector(".cu-mobile-toggle", { visible: true });
  await toggle.click();
  await page.waitForSelector('aside[role="dialog"]', { visible: true });
  await page.keyboard.press("Escape");
  await page.waitForFunction(() => document.activeElement === document.querySelector(".cu-mobile-toggle"));
  async function mobileTab(tab) { await toggle.click(); await click(tab); }
  async function checkScreen(version, marker) {
    await has(marker);
    await page.waitForNetworkIdle();
    for (const scheme of ["light", "dark"]) {
      await page.emulateMediaFeatures([{ name: "prefers-color-scheme", value: scheme }]);
      await page.waitForFunction((wanted) => document.documentElement.dataset.afTheme === wanted, {}, scheme);
      const width = await page.evaluate(() => document.documentElement.scrollWidth);
      assert(width <= 391, version + " mobile workspace overflows (" + width + "px)");
    }
    mobileChecks.push(version);
  }
  await mobileTab("旧资料迁移");
  await checkScreen("2.12", "刷新可用资料");
  await mobileTab("情报雷达");
  await click("机会分派");
  await checkScreen("2.13", "刷新队列");
  await mobileTab("客户与商机");
  const dealPicker = await page.waitForFunction((title) => {
    const open = document.querySelector('nav[aria-label="办理当前商机"]');
    if (open) return true;
    return Array.from(document.querySelectorAll("button")).find((b) => b.textContent.includes(title)) || false;
  }, {}, dealTitle);
  if (dealPicker.asElement()) await dealPicker.asElement().click();
  await click("拜访准备与记录");
  await checkScreen("2.14.x", "三个发现问题");
  await click("资料与引用");
  await checkScreen("2.15", "产品缺口");
  await click("会审与演练");
  await checkScreen("2.16", "新人演练");
  await click("政策与投标响应");
  await checkScreen("2.17", "政策适用核对");
  await click("交付与服务移交");
  await checkScreen("2.18", "交付项目");
  assert.deepEqual(requests.filter(req => req.status >= 400), [{ path: new URL(rejected.url()).pathname, status: 422 }]);
  assert.deepEqual(errors, []);
  const result = {
    status: "passed",
    actual_login: true,
    synthetic_account: true,
    paths: [...new Set(requests.map((req) => req.path.replace(/[a-f0-9-]{36}/g, "{id}")))],
    stages: ["2.12", "2.13", "2.14.x", "2.15", "2.16", "2.17", "2.18"],
    persisted_writes: saved,
    migration_and_radar_writes: extraWrites,
    second_role_after_page_reload: readBack,
    assignee_completed_task_from_today: Boolean(colleague),
    committed_meeting_response_lost_and_retried: true,
    browser_errors: errors,
    superseded_deadline_rejected: true,
    accepted_beijing_deadline: "2030-11-30T12:00:00+08:00",
    headless: true,
    mobile_390px_light_and_dark: mobileChecks,
    keyboard_escape_restored_focus: true,
  };
  if (process.env.R5_BROWSER_RECEIPT)
    await fs.writeFile(process.env.R5_BROWSER_RECEIPT, JSON.stringify(result, null, 2) + "\n");
  console.log(JSON.stringify(result));
} finally {
  await browser.close();
}
