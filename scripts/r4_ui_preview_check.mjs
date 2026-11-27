// Isolated local-only interaction and visual checks. Never controls a desktop session.
import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";
import puppeteer from "puppeteer-core";

const base = process.env.R4_PREVIEW_URL ?? "http://127.0.0.1:3038";
const destination = path.resolve(process.env.R4_PREVIEW_OUTPUT ?? "docs/r5/ui/compatibility");
assert(["127.0.0.1", "localhost"].includes(new URL(base).hostname), "Loopback preview only");
await fs.mkdir(destination, { recursive: true });
const browser = await puppeteer.launch({ executablePath: process.env.CHROME_PATH ?? "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", headless: true });
const page = await browser.newPage();
page.setDefaultTimeout(20000);
const receipt = { status: "running", date: new Date().toISOString(), url: base + "/commercial/preview/r4", synthetic: true, headless: true, desktop_mouse_used: false, development_overlay_hidden_for_capture: true, external_service_validation: false, wechat: "deferred by user", checks: [], screenshots: [], responsive_checks: [], mobile_table_checks: [], page_errors: [], blocked_requests: [] };
page.on("pageerror", error => receipt.page_errors.push(String(error)));
await page.setRequestInterception(true);
page.on("request", request => {
  const url = new URL(request.url());
  const localAsset = url.origin === new URL(base).origin && !/^\/api(?:\/|$)/.test(url.pathname);
  if (["data:", "blob:"].includes(url.protocol) || localAsset) request.continue();
  else { receipt.blocked_requests.push(request.url()); request.abort(); }
});

const visibleText = async text => page.waitForFunction(value => document.body.innerText.includes(value), {}, text);
async function control(text, selector = "button") {
  await page.waitForFunction((text, selector) => [...document.querySelectorAll(selector)].some(node => node.textContent.trim() === text && !node.disabled && node.getClientRects().length), {}, text, selector);
  return (await page.evaluateHandle((text, selector) => [...document.querySelectorAll(selector)].find(node => node.textContent.trim() === text && !node.disabled && node.getClientRects().length), text, selector)).asElement();
}
async function click(text, selector = "button") { const item = await control(text, selector); assert(item, text); await item.click(); await item.dispose(); }
async function nav(text) {
  // The review item also contains a count badge; match its explicit name span.
  const item = (await page.evaluateHandle(text => [...document.querySelectorAll('nav[aria-label="R4 工作空间"] button')].find(node => node.querySelector("span")?.textContent === text), text)).asElement();
  assert(item, text); await item.click(); await item.dispose();
}
async function deal(tab) {
  await nav("商机作战室");
  const button = await page.evaluateHandle(text => [...document.querySelectorAll('.r4-deal-tabs button')].find(node => node.querySelector("span")?.textContent === text), tab);
  assert(button.asElement(), tab); await button.asElement().click(); await button.dispose();
}
async function fill(selector, value) {
  const input = await page.$(selector); assert(input, selector); await input.click({ clickCount: 3 }); await page.keyboard.press("Backspace"); await input.type(value); await input.dispose();
}
async function dismissToast() { const close = await page.$('button[aria-label="关闭操作提示"]'); if (close) { await close.click(); await close.dispose(); } }
async function capture(name) {
  await dismissToast();
  // Hide only Next's development toolbar, which can obscure the product avatar.
  await page.addStyleTag({ content: "nextjs-portal { display: none !important; }" });
  await page.evaluate(async () => { await document.fonts.ready; window.scrollTo(0, 0); document.querySelectorAll(".r4-table-scroll, .r4-table-wrap").forEach(node => { node.scrollLeft = 0; }); });
  await new Promise(resolve => setTimeout(resolve, 100));
  const sizing = await page.evaluate(() => ({ width: window.innerWidth, scrollWidth: document.documentElement.scrollWidth, height: document.documentElement.scrollHeight }));
  assert(sizing.scrollWidth <= sizing.width + 1, `${name}: horizontal overflow ${JSON.stringify(sizing)}`);
  await page.screenshot({ path: path.join(destination, name), fullPage: true });
  receipt.screenshots.push({ name, ...sizing });
}
async function check(name, fn) { await fn(); receipt.checks.push({ name, status: "passed" }); console.log("PASS", name); }
async function checkMobileTable(name) {
  const region = (await page.evaluateHandle(() => [...document.querySelectorAll('.r4-table-scroll, .r4-table-wrap')].find(node => node.getClientRects().length))).asElement();
  assert(region, name + " table region");
  const before = await page.evaluate(node => {
    node.scrollIntoView({ block: "center" });
    node.scrollLeft = 0;
    node.focus();
    return { role: node.getAttribute("role"), label: node.getAttribute("aria-label"), tabIndex: node.tabIndex, focused: document.activeElement === node, clientWidth: node.clientWidth, scrollWidth: node.scrollWidth, hint: getComputedStyle(node, "::before").content };
  }, region);
  assert.equal(before.role, "region"); assert.equal(before.tabIndex, 0); assert.equal(before.focused, true);
  assert(before.label); assert(before.hint.includes("横向滑动"));
  assert(before.scrollWidth > before.clientWidth, name + " has scrollable table overflow");
  await page.keyboard.press("ArrowRight");
  await page.waitForFunction(node => node.scrollLeft > 0, {}, region);
  const scrollLeft = await page.evaluate(node => node.scrollLeft, region);
  receipt.mobile_table_checks.push({ name, ...before, arrow_right_scroll_left: scrollLeft, status: "passed" });
  await page.evaluate(node => { node.scrollLeft = 0; node.blur(); }, region);
  await region.dispose();
}

try {
  await page.setViewport({ width: 1440, height: 1050, deviceScaleFactor: 1 });
  assert.equal((await page.goto(receipt.url, { waitUntil: "networkidle0" })).status(), 200);
  await visibleText("跟进事项");
  await capture("01-today-desktop.png");
  await nav("机会雷达"); await capture("02-radar-desktop.png");
  await check("radar no-results clears stale detail and reset restores signals", async () => {
    await fill('[aria-label="搜索雷达"]', "不存在的合成关键词XYZ");
    await visibleText("没有匹配信号");
    assert.equal(await page.$(".r4-signal-detail"), null);
    await click("清除筛选");
    assert.equal(await page.$$eval(".r4-signal", nodes => nodes.length), 3);
    assert.equal(await page.$eval('[aria-label="搜索雷达"]', node => node.value), "");
  });
  await check("research-only feedback visible and preserved across navigation", async () => {
    await click("标记仅研究");
    await visibleText("本页 · 仅研究");
    await nav("今日推进"); await nav("机会雷达");
    await visibleText("本页已标记仅研究");
  });
  await deal("商机总览"); await capture("03-six-action-cards-desktop.png");
  await check("all six preserved action cards appear", async () => {
    const titles = await page.$$eval(".r4-card-grid h3", nodes => nodes.map(n => n.textContent));
    assert.deepEqual(titles, ["甲方建联", "差异化方案", "入场时钟与投标节奏", "新人拜访顺序", "生态牵线", "两周推进作战"]);
  });
  await deal("新人作战手册"); await capture("04-sales-coach-desktop.png");
  await check("sales and presales coaching differs in concrete questions", async () => {
    await visibleText("先找业务发起人");
    await click("售前新人"); await visibleText("先还原真实工作流");
    await visibleText("请用一张真实脱敏工单走一遍处理过程。");
    await capture("05-presales-coach-desktop.png");
    await click("销售新人"); await visibleText("先找业务发起人");
  });
  await check("preparation checklist persists across navigation", async () => {
    const checks = await page.$$(".r4-checklist input"); assert.equal(checks.length, 4);
    await checks[1].click(); await nav("今日推进"); await deal("新人作战手册");
    assert.equal(await page.$$eval(".r4-checklist input", nodes => nodes.filter(n => n.checked).length), 2);
  });
  await check("action queue deduplicates and can be read from Today", async () => {
    await click("加入今日工作"); await click("已加入今日工作 ✓");
    await nav("今日推进");
    const tasks = await page.$$eval(".r4-task strong", nodes => nodes.map(n => n.textContent));
    assert.equal(tasks.filter(t => t === "完成首次拜访准备").length, 1);
    assert.equal(tasks.length, 4);
  });
  await deal("投标策略");
  await check("amendment keeps clarification deadline distinct from bid deadline", async () => {
    await click("更正前后对照 +");
    await visibleText("澄清截止 11 月 8 日 17:00（北京时间）");
    await visibleText("澄清截止 11 月 10 日 17:00（北京时间）");
    await visibleText("正式投标截止未知");
    await visibleText("未知项不能算满足");
  });
  await capture("06-bid-strategy-desktop.png");
  await check("native evidence dialog traps focus and Escape restores invoker", async () => {
    const opener = await control("查看更正依据");
    await opener.click();
    await page.waitForSelector("dialog[open]");
    await page.waitForFunction(() => document.querySelector("dialog")?.contains(document.activeElement));
    await page.keyboard.press("Tab");
    assert.equal(await page.evaluate(() => document.querySelector("dialog")?.contains(document.activeElement)), true, "Tab escaped evidence dialog");
    await page.keyboard.down("Shift"); await page.keyboard.press("Tab"); await page.keyboard.up("Shift");
    assert.equal(await page.evaluate(() => document.querySelector("dialog")?.contains(document.activeElement)), true, "Shift+Tab escaped evidence dialog");
    await page.keyboard.press("Escape");
    await page.waitForFunction(() => !document.querySelector("dialog")?.open);
    assert.equal(await page.evaluate(node => document.activeElement === node, opener), true, "Escape did not restore evidence opener");
    await opener.dispose();
  });
  await deal("交付与验收");
  await check("delivery change draft does not overwrite unapproved baseline", async () => {
    await click("+ 记录变更草案");
    await fill(".r4-stack > .r4-field textarea", "合成变更：新增接口前先确认授权和工期影响。");
    await click("保存本地变更草案");
    await visibleText("合成变更：新增接口前先确认授权和工期影响。");
    await visibleText("当前基线 v0.1，尚未批准。");
    await nav("今日推进"); await deal("交付与验收");
    await visibleText("合成变更：新增接口前先确认授权和工期影响。");
  });
  await capture("07-delivery-desktop.png");
  await deal("服务与复盘");
  await check("service reflection draft persists across navigation without publishing", async () => {
    await fill(".r4-stack > .r4-field textarea", "合成复盘：权限变更后重新验证接口，增加交接负责人核查。");
    await click("保存复盘草稿");
    await visibleText("草稿已保存 · 待审阅");
    await nav("今日推进"); await deal("服务与复盘");
    assert.equal(await page.$eval(".r4-stack > .r4-field textarea", node => node.value), "合成复盘：权限变更后重新验证接口，增加交接负责人核查。");
    await visibleText("草稿已保存 · 待审阅");
  });
  await capture("08-service-desktop.png");
  await nav("知识与智囊"); await capture("09-knowledge-desktop.png");
  await click("项目智囊团"); await capture("10-council-desktop.png");
  await click("上下文与经验");
  await check("memory re-review updates visible status and preserves private boundary", async () => {
    await click("标记需要复核"); await visibleText("本页已标记 · 待复核");
    await click("我的上下文"); await visibleText("仅个人可见 · 合成样例");
    await click("团队经验"); await visibleText("本页已标记 · 待复核");
  });
  await capture("11-memory-desktop.png");
  await nav("审阅中心");
  await check("review return requires reason and acceptance remains internal", async () => {
    const disabled = await page.evaluate(() => [...document.querySelectorAll("button")].find(n => n.textContent === "退回补证")?.disabled);
    assert.equal(disabled, true);
    await fill(".r4-form-label textarea", "请补齐 IT 联系人与资料授权范围。");
    await click("退回补证"); await visibleText("本页已退回");
    await nav("今日推进"); await nav("审阅中心"); await visibleText("本页已退回");
    await click("接受用于内部准备"); await visibleText("本页已接受 · 内部准备");
    await visibleText("内部接受也不代表允许对外发送");
  });
  await capture("12-review-desktop.png");

  await page.setViewport({ width: 390, height: 844, deviceScaleFactor: 1 });
  await nav("今日推进"); await capture("13-today-mobile.png");
  await nav("机会雷达"); await capture("14-radar-mobile.png");
  await deal("商机总览"); await checkMobileTable("two-week plan"); await capture("15-six-action-cards-mobile.png");
  await deal("新人作战手册"); await click("销售新人"); await capture("16-sales-coach-mobile.png");
  await click("售前新人"); await capture("17-presales-coach-mobile.png");
  await deal("投标策略"); await checkMobileTable("qualification matrix"); await capture("18-bid-strategy-mobile.png");
  await deal("交付与验收"); await checkMobileTable("delivery responsibility matrix"); await capture("19-delivery-mobile.png");
  await deal("服务与复盘"); await capture("20-service-mobile.png");
  await nav("知识与智囊"); await click("知识与竞品"); await checkMobileTable("competitive comparison"); await capture("21-knowledge-mobile.png");
  await click("项目智囊团"); await capture("22-council-mobile.png");
  await click("上下文与经验"); await capture("23-memory-mobile.png");
  await nav("审阅中心"); await capture("24-review-mobile.png");
  receipt.checks.push({ name: "all 12 mobile pages have no document horizontal overflow at 390 px", status: "passed" });
  receipt.checks.push({ name: "all four mobile tables have named focusable regions, visible scroll hints and ArrowRight scrolling", status: "passed" });
  for (const width of [800, 1024]) {
    await check(`five key pages have no document horizontal overflow at ${width} px`, async () => {
      await page.setViewport({ width, height: 1050, deviceScaleFactor: 1 });
      for (const target of ["今日推进", "新人作战手册", "投标策略", "交付与验收", "服务与复盘"]) {
        if (target === "今日推进") await nav(target); else await deal(target);
        const sizing = await page.evaluate(() => ({ width: innerWidth, scrollWidth: document.documentElement.scrollWidth }));
        assert(sizing.scrollWidth <= sizing.width + 1, `${target} at ${width}: ${JSON.stringify(sizing)}`);
        receipt.responsive_checks.push({ page: target, ...sizing, status: "passed" });
      }
    });
  }
  await check("refresh resets all prototype state", async () => {
    await page.reload({ waitUntil: "networkidle0" }); await visibleText("跟进事项");
    assert.equal(await page.$$eval(".r4-task", nodes => nodes.length), 3);
    await deal("新人作战手册");
    assert.equal(await page.$$eval(".r4-checklist input", nodes => nodes.filter(n => n.checked).length), 1);
    await deal("服务与复盘"); assert.equal(await page.$eval(".r4-stack > .r4-field textarea", node => node.value), "");
    await nav("审阅中心"); assert.equal(await page.$eval(".r4-form-label textarea", node => node.value), "");
    await visibleText("待审阅");
  });
  assert.deepEqual(receipt.page_errors, [], "page exceptions");
  assert.deepEqual(receipt.blocked_requests, [], "API/external requests attempted");
  receipt.status = "passed";
} catch (error) {
  receipt.status = "failed"; receipt.error = String(error.stack ?? error);
  await page.screenshot({ path: path.join(destination, "failure.png"), fullPage: true }).catch(() => {});
  process.exitCode = 1;
} finally {
  receipt.finished_at = new Date().toISOString();
  await fs.writeFile(path.join(destination, "preview-check.json"), JSON.stringify(receipt, null, 2) + "\n");
  await browser.close();
  console.log(JSON.stringify({ status: receipt.status, checks: receipt.checks.length, screenshots: receipt.screenshots.length, error: receipt.error, output: destination }));
}
