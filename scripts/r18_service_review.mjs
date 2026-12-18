// Two isolated login contexts. Browser requests only target the disposable local stack.
import assert from "node:assert/strict";
export async function review({
  open,
  button,
  fill,
  post,
  fixture,
  snap,
  data,
}) {
  const wait = (p, text) =>
    p.waitForFunction((t) => document.body.innerText.includes(t), {}, text);
  async function panel(p, text) {
    await p.waitForFunction(
      (t) =>
        [...document.querySelectorAll("summary")].some((el) =>
          el.innerText.includes(t),
        ),
      {},
      text,
    );
    await p.evaluate((t) => {
      const head = [...document.querySelectorAll("summary")].find((el) =>
        el.innerText.includes(t),
      );
      if (!head.parentNode.open) head.click();
      head.scrollIntoView({ block: "center" });
    }, text);
  }
  const page = await open("business", "sa", "service");
  await panel(page, "内部协办");
  await fill(page, "核对事项", "retest");
  await fill(page, "协办人", fixture.accounts.owner.user_id);
  await fill(
    page,
    "回复期限",
    new Date(Date.now() + 86400000 * 3).toISOString().slice(0, 10) + "T16:30",
  );
  await fill(page, "请对方核对什么", "复测前请核实三条接口回执是否连续。");
  const req = await post(page, "/coordination", "发起协办");
  assert.equal(req.coordination.state, "request");
  assert.equal(req.clocks.first_response_minutes, null);
  const peer = await open("business", "owner", "service");
  await panel(peer, "内部协办");
  await snap(peer, "2.212-request", "复测前请核实");
  await fill(peer, "核对结论", "三条连续，已核对入站时间。");
  const result = await post(peer, "/coordination", "提交核对结论");
  assert.equal(result.coordination.state, "confirm");
  assert.equal(result.clocks.first_response_minutes, null);
  assert.equal(result.data.owner_id, fixture.accounts.sa.user_id);
  await panel(peer, "内部协办");
  await panel(peer, "回看办理过程");
  await snap(peer, "2.215-history", "1 次答复");
  const delivery = await open("business", "sa", "delivery");
  await panel(delivery, "交付差异复核");
  await fill(delivery, "对照版次", "1");
  await button(delivery, "比较两版");
  await snap(delivery, "2.218-delta", "补测或核对口径 2");
  await button(delivery, "重新核验并导出数量");
  await wait(delivery, "已按最新可见范围导出数量");
  await panel(delivery, "试算待定变更");
  const check = (label) =>
    delivery.evaluate((text) => {
      const input = [...document.querySelectorAll("input[type=checkbox]")].find(
        (el) =>
          (
            el.getAttribute("aria-label") ||
            el.closest("label")?.innerText ||
            ""
          ).includes(text) && el.getClientRects().length,
      );
      if (!input) throw Error("missing " + text);
      input.click();
    }, label);
  await check("补充模拟环境");
  await check("增加抽验轮次");
  await panel(delivery, "联排变更");
  await check("已核对依赖");
  await button(delivery, "设为本页对照方案");
  await check("依赖 工单接口");
  await check("已核对依赖");
  await fill(delivery, "原交付日", "2027-03-26");
  await fill(delivery, "最多顺延", "4");
  await fill(delivery, "可增人日", "4");
  await fill(delivery, "预算余量", "8000");
  await wait(delivery, "工期 +2 天");
  await wait(delivery, "2027-03-31");
  const center = () =>
    delivery.evaluate(() =>
      [...document.querySelectorAll("dt")]
        .find((e) => e.innerText === "组合顺延")
        .scrollIntoView({ block: "center" }),
    );
  await center();
  await snap(delivery, "2.217-critical", "5 天 · 超出 1");
  await delivery.emulateMediaFeatures([
    { name: "prefers-color-scheme", value: "dark" },
  ]);
  await delivery.setViewport({ width: 390, height: 844 });
  await center();
  await snap(delivery, "2.217-mobile", "5 天 · 超出 1");
  assert.ok(data.revision > 2);
}
