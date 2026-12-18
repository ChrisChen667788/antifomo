import assert from "node:assert/strict";
export async function review({
  open,
  button,
  fill,
  post,
  snap,
  fixture,
  report,
}) {
  const wait = (page, t) =>
    page.waitForFunction(
      (text) => document.body.innerText.includes(text),
      {},
      t,
    );
  async function locate(p, part, selector = "summary") {
    await p.waitForFunction(
      (t, q) =>
        [...document.querySelectorAll(q)].some(
          (x) => x.textContent.includes(t) && x.getClientRects().length,
        ),
      {},
      part,
      selector,
    );
    await p.evaluate(
      (t, q) => {
        const el = [...document.querySelectorAll(q)].find(
          (x) => x.textContent.includes(t) && x.getClientRects().length,
        );
        if (q === "summary" && !el.parentNode.open) el.click();
        el.scrollIntoView({ block: "center" });
      },
      part,
      selector,
    );
  }
  let step = "load";
  try {
    step = "level";
    const delivery = await open("business", "sa", "delivery");
    await locate(delivery, "试算待定变更");
    const check = (p, t) =>
      p.evaluate((txt) => {
        const label = [...document.querySelectorAll("label")].find(
          (x) =>
            x.innerText.includes(txt) &&
            x.getClientRects().length &&
            x.querySelector("input[type=checkbox]"),
        );
        if (!label) throw Error("Checkbox: " + txt);
        label.querySelector("input").click();
      }, t);
    await check(delivery, "补充模拟环境");
    await check(delivery, "增加抽验轮次");
    await locate(delivery, "联排变更");
    await fill(delivery, "原交付日", "2027-03-26");
    await fill(delivery, "最多顺延", "4");
    await check(delivery, "已核对依赖");
    await locate(delivery, "人员排期");
    await wait(delivery, "2027-03-31");
    await locate(delivery, "同人共享后", "dt");
    await snap(delivery, "2.236-shared", "受挤占 1 项");
    await button(delivery, "记下本轮排期");
    await button(delivery, "添加请假、占用或调休");
    await fill(delivery, "例外日期", "2027-03-29");
    await wait(delivery, "2027-04-01");
    await locate(delivery, "同人共享后", "dt");
    await snap(delivery, "2.237-vacation", "延后 1 天");
    await delivery.evaluate((id) => {
      const input = [...document.querySelectorAll("select")].find((el) =>
        el.getAttribute("aria-label")?.includes("增加抽验轮次"),
      );
      input.value = id;
      input.dispatchEvent(new Event("change", { bubbles: true }));
    }, fixture.accounts.sa.user_id);
    await wait(delivery, "提前 1 天");
    await locate(delivery, "同人共享后", "dt");
    await snap(delivery, "2.238-level", "2027-03-30");
    await delivery.emulateMediaFeatures([
      { name: "prefers-color-scheme", value: "dark" },
    ]);
    await delivery.setViewport({ width: 390, height: 844 });
    await locate(delivery, "同人共享后", "dt");
    await snap(delivery, "2.239-mobile", "提前 1 天");
    step = "measure";
    const service = await open("business", "service", "successPlan");
    await locate(service, "客户价值验证");
    for (const [key, value] of [
      ["任务名称", "接口回执完整性核验"],
      ["计时依据编号", "DEMO-07"],
      ["同任务和质量标准", "同一批次逐项查缺漏、核签名，含返工"],
      ["人员全成本", "120"],
      ["本期总投入", "360"],
      ["假设处理量", "60"],
      ["配对计时记录", "A 30 10 2 通过\nB 30 32 2 通过\nC 30 24 1 通过"],
    ]) {
      await fill(service, key, value);
    }
    await check(service, "已核实任务和质量标准");
    await locate(service, "配对计时记录", "label");
    await snap(service, "2.240-pairs", "已识别 3 对");
    const estimate = await post(service, "/impact", "按两期样本试算");
    assert.equal(estimate.stats.credit, 19);
    await locate(service, "净节省 · 人分钟", "dt");
    await snap(service, "2.241-outcomes", "至少 29 件回本");
    step = "submit";
    await button(service, "提交跨岗复核");
    await wait(service, "待独立复核");
    step = "verify";
    const reviewer = await open("business", "sa", "successPlan");
    await locate(reviewer, "客户价值验证");
    await fill(
      reviewer,
      "复核或撤回理由",
      "逐条复查匿名计时记录，保留多用时的样本。",
    );
    await locate(reviewer, "复核或撤回理由", "label");
    await snap(reviewer, "2.242-review", "确认样本核算");
    await button(reviewer, "确认样本核算");
    await wait(reviewer, "客户价值验证 · 已复核");
    await locate(reviewer, "客户价值验证");
    await button(reviewer, "重新核验并生成去标识摘要");
    await locate(reviewer, "内部配对复盘", "pre");
    const reduced = await reviewer.evaluate(
      () =>
        [...document.querySelectorAll("pre")].find((e) =>
          e.innerText.includes("内部配对复盘"),
        ).innerText,
    );
    assert(!reduced.includes("DEMO-07") && !reduced.includes("¥"));
    await snap(reviewer, "2.243-summary", "未证明现金收益");
    report.outcome = {
      paired: 3,
      credit: 19,
      server_recheck: true,
      identifiers_in_summary: false,
    };
  } catch (err) {
    console.error("Stage:", step);
    throw err;
  }
}
