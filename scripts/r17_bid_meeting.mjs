// Run from repo root: node scripts/r16_pipeline_ui.mjs --meeting
// See r16_pipeline_ui for the disposable database, headless driver, and origin allowlist.
import assert from "node:assert/strict";
export async function review({
  open,
  button,
  fill,
  focus,
  snap,
  post,
  fixture,
  data,
  report,
}) {
  report.meeting = { synthetic: true, versions: [] };
  const page = await open("business", "owner", "responseBook");
  const api = "/response-book/";
  const panel = '[aria-label="标包会审工作单"]';
  const check = (t) =>
    page.waitForFunction(
      (text) => document.body.innerText.includes(text),
      {},
      t,
    );
  async function capture(id, label, expected) {
    await check(expected);
    await focus(page, panel);
    await snap(page, id + "-" + label, expected);
    report.meeting.versions.push(id);
  }
  await fill(page, "响应标包", data.second);
  await check("报告的供应商授权页");
  await button(page, "缺材料，直接派工", "summary");
  await fill(page, "补证负责人", fixture.accounts.sa.user_id);
  await fill(
    page,
    "补证期限",
    new Date(Date.now() + 2 * 86400000).toISOString().slice(0, 10) + "T13:45",
  );
  await fill(
    page,
    "所缺材料及要求",
    "请补交适用于本标包的供应商授权原件，核对有效期。",
  );
  const assignment = await post(page, api + data.second, "登记缺口并派工");
  assert.equal(assignment.queue.length, 1);
  await button(page, "会审工作单");
  await button(page, "核对两包时点");
  await capture("2.175", "timing", "两个标包同时截标");
  await button(page, "补证排期");
  await capture("2.177", "schedule", "预留");
  await button(page, "授权核对");
  await capture("2.178", "proof", "未明确限定本包");
  await button(page, "新人提问");
  await fill(page, "澄清子项", data.criterion);
  await capture("2.180", "ask", "报告的供应商授权页");
  const ask = await post(page, api + data.second, "登记到当前标包");
  assert.equal(ask.questions[0].target, data.criterion);
  assert(ask.blockers.some((item) => item.code === "question"));
  await check("已登记 1 问");
  await button(page, "澄清影响");
  await capture("2.176", "impact", "待正式答复");
  await button(page, "竞品复测");
  await fill(page, "本方案报告与页码", "测试记录 A · 第 4 页");
  await fill(page, "竞品报告与页码", "测试记录 B · 第 8 页");
  await fill(page, "本方案实测值", "180");
  await fill(page, "竞品实测值", "0.24");
  await fill(page, "竞品单位", "s");
  await check("暂不比较");
  const flags = await page.$$(panel + " input[type=checkbox]");
  assert.equal(flags.length, 4);
  for (const flag of flags) {
    await flag.focus();
    await page.keyboard.press("Space");
  }
  await capture("2.179", "comparison", "25%");
  await page.setViewport({ width: 390, height: 844 });
  await focus(page, panel + " fieldset");
  await snap(page, "2.179-mobile", "25%");
  await page.setViewport({ width: 1440, height: 990 });
  // Empty transient inputs before navigation so the unsaved worksheet cannot be discarded silently.
  for (const title of [
    "本方案报告与页码",
    "竞品报告与页码",
    "本方案实测值",
    "竞品实测值",
  ])
    await fill(page, title, "");
  await check("请分别注明");
  await button(page, "标包对时");
  await button(page, "转到标包 01");
  await check("标包 01 · 2 条要求");
  await button(page, "会审工作单");
  await button(page, "签发核读");
  const read = panel + ' input[type="checkbox"]';
  await page.waitForSelector(read);
  await page.focus(read);
  await page.keyboard.press("Space");
  await capture("2.181", "review", "已核读 1 / 2 段");
  await button(page, "前往签发检查");
  const consent = '[aria-label="本版签发检查"] input[type="checkbox"]';
  await page.waitForSelector(consent, { visible: true });
  await page.focus(consent);
  await page.keyboard.press("Space");
  const signed = await post(page, api + data.bid, "按当前正文指纹签发");
  assert.equal(signed.receipts.at(-1).valid, true);
  await button(page, "会审工作单");
  await button(page, "交接清单");
  await button(page, "核验回执并查看清单");
  await capture("2.182", "handoff", "2 处验收引用");
  assert(
    !(await page.$eval(panel, (p) => p.innerText)).includes("内部笔记哨兵"),
  );
  await page.emulateMediaFeatures([
    { name: "prefers-color-scheme", value: "dark" },
  ]);
  await focus(page, panel);
  await snap(page, "2.182-dark", "2 处验收引用");
  await page.evaluate(() => window.dispatchEvent(new Event("blur")));
  await page.waitForFunction(
    () => !document.body.innerText.includes("2 处验收引用"),
  );
  report.meeting.versions.sort();
}
