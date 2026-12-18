// Use node scripts/r16_pipeline_ui.mjs --joint-discovery with isolated credentials.
import assert from "node:assert/strict";
export async function review({
  open,
  button,
  fill,
  focus,
  snap,
  post,
  report,
}) {
  const group = '[aria-label="销售与售前联访"]';
  const suffix = "/sales-development/pursuit";
  async function capture(page, name, t) {
    await page.waitForFunction(
      (s) => document.body.innerText.includes(s),
      {},
      t,
    );
    await focus(page, group);
    await snap(page, name, t);
  }
  async function pickQuote(page, target) {
    const value = await page.$eval(
      group + " select[aria-label='客户事实原句']",
      (e, target) => [...e.options].find((o) => o.text.includes(target))?.value,
      target,
    );
    assert(value != null);
    await fill(page, "客户事实原句", value);
  }
  const engineer = await open("business", "sa", "meetings");
  await button(engineer, "打开联访");
  await capture(engineer, "2.230-discovery", "可申请售前协同");
  await button(engineer, "决策链");
  await capture(engineer, "2.231-chain", "个可触达对象");
  await button(engineer, "竞争路线");
  await pickQuote(engineer, "口径不同");
  await fill(engineer, "另一场会谈的验证结果", "unclear");
  await fill(
    engineer,
    "为什么改变或保留判断",
    "尚无同口径对照，暂不推断替代收益。",
  );
  const found = await post(engineer, suffix, "记录验证结果");
  assert.equal(found.route.finding.outcome, "unclear");
  await capture(engineer, "2.232-route", "尚无同口径对照");
  await button(engineer, "售前协同");
  await fill(engineer, "本次处理", "accept");
  await fill(engineer, "协作意见", "会前由售前核实样本条件。");
  const accepted = await post(engineer, suffix, "确认处理申请");
  assert.equal(accepted.slot.state, "accept");
  await capture(engineer, "2.233-reservation", "已接单");
  const seller = await open("business", "owner", "competitors");
  await button(seller, "回收异议反馈");
  await seller.waitForSelector(group + " select[aria-label='客户事实原句']");
  await pickQuote(seller, "口径不同");
  await fill(seller, "客户如何回应", "challenged");
  await fill(seller, "下次需要什么反证或样本", "请架构组提供同一批脱敏样本。");
  const feedback = await post(seller, suffix, "保存会谈反馈");
  assert.equal(feedback.feedback.reaction, "challenged");
  await capture(seller, "2.234-feedback", "下次核查");
  await button(seller, "共同下一步");
  await fill(seller, "销售下一步", "联系业务主管安排验收复测");
  await fill(seller, "售前下一步", "核对测试环境并准备对照记录");
  const d = new Date(Date.now() + 86400000);
  await fill(
    seller,
    "共同行动期限",
    new Date(+d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16),
  );
  await fill(seller, "是否关联反馈", "yes");
  const plan = await post(seller, suffix, "创建两项行动");
  assert(plan.plan.linked);
  assert.equal(new Set(plan.plan.actions.map((a) => a.owner_id)).size, 2);
  await capture(seller, "2.235-actions", "本轮共同行动");
  await button(seller, "决策链");
  await seller.setViewport({ width: 390, height: 844 });
  await capture(seller, "2.231-mobile", "个可触达对象");
  await seller.setViewport({ width: 1440, height: 990 });
  await seller.emulateMediaFeatures([
    { name: "prefers-color-scheme", value: "dark" },
  ]);
  await capture(seller, "2.231-dark", "个可触达对象");
  report.discovery = {
    synthetic: true,
    owners: 2,
    independent_reservation: true,
    source_pinned: true,
  };
}
