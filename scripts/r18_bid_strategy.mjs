// Run with node scripts/r16_pipeline_ui.mjs --bid-strategy in a new temporary stage.
import assert from "node:assert/strict";
export async function review({
  open,
  button,
  fill,
  focus,
  snap,
  post,
  data,
  report,
}) {
  const stage = '[aria-label="投标推演与核查"]';
  const root = "/response-book/" + data.bid;
  const page = await open("business", "sa", "responseBook");
  const wait = (p, text) =>
    p.waitForFunction((t) => document.body.innerText.includes(t), {}, text);
  async function capture(p, name, value) {
    await wait(p, value);
    await focus(p, stage);
    await snap(p, name, value);
  }
  async function update(name, n) {
    await page.$eval(
      "input[aria-label='" + name + "工时']",
      (node, value) => {
        Object.getOwnPropertyDescriptor(
          HTMLInputElement.prototype,
          "value",
        ).set.call(node, String(value));
        node.dispatchEvent(new Event("input", { bubbles: true }));
      },
      n,
    );
  }
  await button(page, "推演与核查");
  await wait(page, "先判断能不能投");
  await capture(page, "2.205-qualification", "原文明示分值合计");
  await fill(page, "可投入工时", "60");
  await update("离线运行", 60);
  await update("审计导出", 30);
  await update("权限比对", 30);
  await wait(page, "条件已变化");
  const plan = await post(page, root, "重新试算");
  assert.equal(plan.plan.projected, 1500);
  assert.equal(plan.plan.picks.length, 2);
  await capture(page, "2.206-portfolio", "审计导出、权限比对");
  await button(page, "应答核对");
  await capture(page, "2.207-numeric", "可能未达标");
  await wait(page, "跨段口径差异");
  await button(page, "核对这段");
  await fill(page, "修订正文", "样本环境 P95 响应时间不超过 200 毫秒。");
  await fill(page, "修订说明", "按采购原句修正数值，验收口径还需核对样本。");
  const edited = await post(page, root, "提交修订并送审");
  assert.equal(edited.sections[0].redline_state, "pending");
  assert(edited.blockers.some((b) => b.code === "section_review"));
  await capture(page, "2.208-revision", "待其他编辑复核");
  const owner = await open("business", "owner", "responseBook");
  await button(owner, "推演与核查");
  await wait(owner, "先判断能不能投");
  await button(owner, "段落修订");
  await fill(owner, "复核结论", "accept");
  await fill(owner, "复核依据", "数值已对回同一份公告。");
  const approved = await post(owner, root, "保存复核结论");
  assert.equal(approved.sections[0].redline_state, "accept");
  await capture(owner, "2.208-check", "已复核通过");
  await button(owner, "竞品应对");
  await fill(owner, "对应验收子项", data.target);
  await button(owner, "匹配已审竞品依据");
  await capture(owner, "2.209-sources", "支持状态相反");
  await fill(owner, "练习岗位", "sa");
  await fill(owner, "我准备怎么问", "我们一定能赢。");
  await button(owner, "检查问法");
  await wait(owner, "把绝对承诺改成可核实的条件");
  assert(
    !(await owner.evaluate(() =>
      document.body.innerText.includes("保存到项目竞品异议"),
    )),
  );
  await fill(
    owner,
    "我准备怎么问",
    "离线检索的两份依据不一致，能否按同一环境复测并确认验收指标？",
  );
  await button(owner, "检查问法");
  await fill(
    owner,
    "还需谁提供什么反证",
    "请产品同事核实同版本断网环境的复测报告。",
  );
  await capture(owner, "2.210-practice", "已覆盖岗位问题");
  const saved = await post(
    owner,
    "/sales-development/objections",
    "保存到项目竞品异议",
  );
  assert.equal(saved.data.bid_focus.target, data.target);
  assert.equal(saved.data.bid_focus.role, "sa");
  await capture(owner, "2.210-feedback", "核查问题已留在本项目");
  await button(owner, "应答核对");
  await owner.setViewport({ width: 390, height: 844 });
  await capture(owner, "2.207-mobile", "核实额外承诺");
  await owner.setViewport({ width: 1440, height: 990 });
  await owner.emulateMediaFeatures([
    { name: "prefers-color-scheme", value: "dark" },
  ]);
  await capture(owner, "2.207-dark", "核实额外承诺");
  report.strategy = {
    synthetic: true,
    conditional_points: 15,
    minutes: 60,
    independent_reviewer: true,
    claim_referenced: true,
  };
}
