import assert from "node:assert/strict";

export async function review({
  open,
  button,
  post,
  focus,
  snap,
  fill,
  report,
  fixture,
}) {
  const board = '[aria-label="销售与售前联访"]';
  const endpoint = "/sales-development/pursuit";
  function inspect(page) {
    page.on("console", (event) => {
      if (event.type() === "error" && event.text().includes("same key"))
        report.errors.push("duplicate key");
    });
  }
  const seller = await open("business", "owner", "meetings");
  inspect(seller);
  await button(seller, "打开联访");
  await button(seller, "售前协同");
  await fill(seller, "本次处理", "withdraw");
  await fill(seller, "协作意见", "原协作人出差，改由值班同事协助");
  const released = await post(seller, endpoint, "确认处理申请");
  assert.equal(released.slot.state, "withdraw");
  const start = new Date(Date.now() + 2 * 86400000);
  start.setHours(14, 0, 0, 0);
  await fill(seller, "售前协作人", "pool");
  await fill(
    seller,
    "期望开始（本地时间）",
    new Date(+start - start.getTimezoneOffset() * 60000)
      .toISOString()
      .slice(0, 16),
  );
  await fill(seller, "占用分钟", "45");
  await fill(seller, "希望售前交付什么", "核对测试环境，整理可复用的验收样本");
  await focus(seller, board);
  await snap(seller, "request", "发起售前申请");
  const request = await post(seller, endpoint, "发起售前申请");
  assert.equal(request.slot.assignee, null);
  const sa = await open("today", "sa");
  inspect(sa);
  const row = '[aria-label="售前值班"] [data-return-focus^="duty-"]';
  await focus(sa, row);
  await snap(sa, "pool", "可认领");
  await sa.focus(row);
  await sa.keyboard.press("Enter");
  await sa.waitForSelector(board + " select[aria-label='本次处理']", {
    visible: true,
  });
  await fill(sa, "协作意见", "我负责复测，先与交付确认测试样本可重复使用。");
  await focus(sa, board);
  await snap(sa, "claim", "待售前认领");
  const accepted = await post(sa, endpoint, "确认处理申请");
  assert.equal(accepted.slot.state, "accept");
  assert.equal(accepted.slot.assignee, fixture.accounts.sa.user_id);
  await sa.waitForFunction(() => document.body.innerText.includes("已接单"));
  await sa.$eval(
    '[aria-label="销售与售前联访"] details',
    (n) => (n.open = true),
  );
  await focus(sa, board);
  await snap(sa, "history", "原协作人出差");
  await sa.emulateMediaFeatures([
    { name: "prefers-color-scheme", value: "dark" },
  ]);
  await sa.setViewport({ width: 390, height: 844 });
  await focus(sa, board);
  await snap(sa, "mobile", "已接单");
  const recheck = await open("today", "sa");
  assert.equal(await recheck.$(row), null);
  report.duty = {
    withdrawn: true,
    pool_assigned_by_server: true,
    claimed_by_same_sa: true,
  };
}
