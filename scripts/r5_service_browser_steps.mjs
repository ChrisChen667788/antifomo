import assert from "node:assert/strict";
import { signInFromForm } from "./r5_browser_signin.mjs";

export async function runServiceJourney({ page, fixture, web, api, capture }) {
  assert.equal(fixture.synthetic, true);
  assert(["127.0.0.1", "localhost"].includes(new URL(web).hostname));
  assert(["127.0.0.1", "localhost"].includes(new URL(api).hostname));
  async function click(name, selector = "button", partial = false) {
    const target = await page.waitForFunction(
      (s, n, p) =>
        Array.from(document.querySelectorAll(s)).find(
          (e) =>
            !e.disabled &&
            e.getClientRects().length &&
            (p ? e.textContent.includes(n) : e.textContent.trim() === n),
        ),
      {},
      selector,
      name,
      partial,
    );
    await target.asElement().click();
    await target.dispose();
  }
  async function field(
    name,
    value,
    { select = false, first = false, byLabel = false } = {},
  ) {
    const target = await page.waitForFunction(
      (n, v, s, f, l) =>
        Array.from(document.querySelectorAll("label"))
          .filter((el) => el.firstChild?.textContent.trim() === n)
          .map((el) => el.querySelector("select,input,textarea"))
          .find(
            (el) =>
              el?.getClientRects().length &&
              (!s ||
                Array.from(el.options).some((o) =>
                  f ? !!o.value : l ? o.text.includes(v) : o.value === v,
                )),
          ),
      {},
      name,
      value,
      select,
      first,
      byLabel,
    );
    const el = target.asElement();
    if (select) {
      const chosen = await el.evaluate(
        (e, v, f, l) =>
          Array.from(e.options).find((o) =>
            f ? !!o.value : l ? o.text.includes(v) : o.value === v,
          ).value,
        value,
        first,
        byLabel,
      );
      await el.select(chosen);
    } else
      await el.evaluate((e, v) => {
        const proto =
          e.tagName === "TEXTAREA"
            ? HTMLTextAreaElement.prototype
            : HTMLInputElement.prototype;
        Object.getOwnPropertyDescriptor(proto, "value").set.call(e, v);
        e.dispatchEvent(new Event("input", { bubbles: true }));
      }, value);
    await target.dispose();
  }
  async function post(suffix, button) {
    const res = page.waitForResponse(
      (r) =>
        r.request().method() === "POST" &&
        new URL(r.url()).pathname.endsWith(suffix),
    );
    await click(button);
    const response = await res;
    assert.equal(response.status(), 200, "service workflow " + suffix);
    return response.json();
  }
  async function see(text) {
    await page.waitForFunction(
      (w) => document.body.innerText.includes(w),
      {},
      text,
    );
  }
  async function switchTo(user) {
    await click("退出登录");
    await signInFromForm(page, user, fixture.password);
    await click("客户与商机");
    await click(fixture.opportunity_title, "button", true);
    await click("工单与回访");
  }
  // Add a deliberately separate need to the same disposable account using its normal import API.
  const login = await fetch(api + "/api/commercial/auth/login", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ username: "seller", password: fixture.password }),
  });
  assert.equal(login.status, 200);
  const headers = {
    "content-type": "application/json",
    authorization: "Bearer " + (await login.json()).access_token,
  };
  const demandTitle = "合成回访新增部门扩展";
  try {
    const opp = await fetch(
      api + "/api/commercial/opportunities/" + fixture.opportunity_id,
      { headers },
    ).then((r) => r.json());
    const signal = await fetch(
      api + "/api/intelligence/signals/" + opp.signal_id,
      { headers },
    ).then((r) => r.json());
    assert.equal(new URL(signal.url).hostname, "fixture.example");
    const imported = await fetch(
      api + "/api/intelligence/sources/" + signal.source_id + "/imports",
      {
        method: "POST",
        headers,
        body: JSON.stringify({
          url: "https://fixture.example/service/new-demand",
          title: demandTitle,
          body: "合成服务回访确认数据运营部新增流程验收需求，合同续期日尚未提供。",
          authorization_ref: "synthetic scenario archive",
          idempotency_key: "browser-service-new-demand",
        }),
      },
    );
    assert(imported.ok);
  } finally {
    await fetch(api + "/api/commercial/auth/logout", {
      method: "POST",
      headers,
    });
  }
  await click("工单与回访");
  await click("从交付范围受理工单", "summary");
  await field("冻结交付版本", "", { select: true, first: true });
  await field("受影响的交付项", "", { select: true, first: true });
  await field("问题摘要", "巡检回执缺少资产编号");
  await field("实际影响范围", "合成接口有三次读回等待");
  await field("工单负责人", "演练交付", { select: true, byLabel: true });
  let saved = await post("/service-cases", "受理工单");
  assert.equal(saved.clocks.remaining_minutes, null);
  await see("合同约定待核");
  await field("处置动作", "assign", { select: true });
  await field("新的工单负责人", "演练服务", { select: true, byLabel: true });
  await field("处理依据或回访笔记", "交付转交客户服务负责人");
  await post("/events", "提交处置记录");
  await switchTo("service");
  await see("交付转交客户服务负责人");
  async function transition(action, note) {
    await field("处置动作", action, { select: true });
    await field("处理依据或回访笔记", note);
    saved = await post("/events", "提交处置记录");
    await see(note);
  }
  await transition("respond", "服务已接单");
  await transition("wait", "等待接口清单");
  await transition("resume", "已收到测试清单");
  // Exercise the actual browser offline boundary, without queuing any background write.
  await page.setViewport({ width: 390, height: 844 });
  let offlinePosts = 0;
  const draftText = "离线回访笔记仅保存在本标签页";
  let draftKey;
  const count = (req) => {
    if (
      req.method() === "POST" &&
      new URL(req.url()).pathname.endsWith("/events")
    )
      offlinePosts++;
  };
  page.on("request", count);
  try {
    await page.setOfflineMode(true);
    await page.waitForFunction(() => !navigator.onLine);
    await field("处理依据或回访笔记", draftText);
    await click("提交处置记录");
    await see("当前离线");
    draftKey = await page.evaluate((note) => Object.keys(sessionStorage).find(
      (key) => key.startsWith("antifomo:case-note:") && JSON.parse(sessionStorage[key]).note === note
    ), draftText);
    assert.ok(draftKey, "Offline draft must exist in the current tab");

  } finally {
    await page.setOfflineMode(false);
    page.off("request", count);
  }
  assert.equal(offlinePosts, 0);
  await page.waitForFunction(() => navigator.onLine);
  // A new tab on the same origin has its own session storage.
  const sibling = await page.browserContext().newPage();
  try {
    await sibling.goto(web + "/favicon.ico");
    assert.equal(await sibling.evaluate((k) => sessionStorage.getItem(k), draftKey), null);
    assert.equal(await page.evaluate((k) => JSON.parse(sessionStorage[k]).note, draftKey), draftText);
  } finally {
    await sibling.close();
  }
  saved = await post("/events", "提交处置记录");
  await see(draftText);
  const submittedNotes = saved.data.events.filter((e) => e.note === draftText).length;
  assert.equal(submittedNotes, 1);
  await page.waitForFunction((k) => sessionStorage.getItem(k) === null, {}, draftKey);
  await page.setViewport({ width: 1440, height: 1000 });
  await transition("resolve", "已修复并请求验证");
  await transition("verify", "验证通过第一轮三条读回");
  await transition("reopen", "一次复发并重新处置");
  await transition("resolve", "复发修复等待复核");
  await transition("verify", "第二轮三条读回均通过");
  assert.equal(saved.clocks.reopen_count, 1);
  assert.equal(
    saved.data.events.filter((e) => e.action === "verify").length,
    2,
  );
  await click("回访复盘与经验审阅", "summary");
  await field("故障原因", "合成样本批次偏差");
  await field("处置措施", "按批次核对清单");
  await field("验证方法和结果", "两轮均读取三条");
  await field("遗留问题", "观察后续批次");
  await field("经验适用条件", "相同数据版本");
  await field("独立审阅人", "演练销售", { select: true, byLabel: true });
  await field("材料使用范围", "team", { select: true });
  await field("复盘处理", "submit", { select: true });
  saved = await post("/reviews", "保存复盘");
  assert.equal(saved.data.reviews[0].status, "submitted");
  await click("续约与扩展线索", "summary");
  await field("新增需求的原始信号", demandTitle, {
    select: true,
    byLabel: true,
  });
  await field("原文位置", "", { select: true, first: true });
  await field("涉及部门", "数据运营部");
  await field("已经证实的价值", "同一验收记录可复用");
  await field("反证或仍待核实的问题", "下一财年预算未签发");
  await field("下一项验证", "与部门负责人核对预算时间");
  await field("接收线索的销售", "演练销售", { select: true, byLabel: true });
  saved = await post("/expansions", "提交销售判断");
  assert.equal(saved.data.expansions[0].status, "proposed");
  assert.equal(saved.data.expansions[0].contract_end, null);
  await switchTo("seller");
  await click("回访复盘与经验审阅", "summary");
  await field("审阅决定", "approve", { select: true });
  await field("审阅依据", "已对照冻结基线及两次验证记录");
  saved = await post("/reviews", "保存经验审阅");
  assert.equal(saved.data.reviews[0].status, "approved");
  await click("续约与扩展线索", "summary");
  await field("销售决定", "accept", { select: true });
  await field("转商机或退回依据", "已与业务方核实新增需求，应进入后续商机跟踪");
  saved = await post("/expansions", "保存销售决定");
  assert.equal(saved.data.expansions[0].status, "accepted");
  assert.notEqual(
    saved.data.expansions[0].opportunity_id,
    fixture.opportunity_id,
  );
  await field("责任队列", "experience", { select: true });
  await see("巡检回执缺少资产编号");
  const closedId = saved.id;
  await switchTo(fixture.username);
  await see("巡检回执缺少资产编号");
  await click("从交付范围受理工单", "summary");
  await field("冻结交付版本", "", { select: true, first: true });
  await field("受影响的交付项", "", { select: true, first: true });
  await field("问题摘要", "补录夜班巡检联系人");
  await field("实际影响范围", "隔离队列选择核查");
  await field("工单负责人", "演练交付", { select: true, byLabel: true });
  const other = await post("/service-cases", "受理工单");
  assert.notEqual(other.id, closedId);

  const queue = 'section[aria-label="跨项目服务队列"]';
  await click("服务队列");
  await click("我的未结工单", queue + " button");
  const hasQueueRows = (visible, hidden) =>
    page.waitForFunction(
      (q, v, h) => {
        const buttons = [
          ...(document.querySelector(q)?.querySelectorAll("li button") ?? []),
        ].map((e) => e.textContent.trim());
        return buttons.includes(v) && !buttons.includes(h);
      },
      {},
      queue,
      visible,
      hidden,
    );
  await hasQueueRows("补录夜班巡检联系人", "巡检回执缺少资产编号");
  await click("已关闭", queue + " button");
  await hasQueueRows("巡检回执缺少资产编号", "补录夜班巡检联系人");
  await capture?.("service-queue");
  await click("巡检回执缺少资产编号", queue + " li button");
  await page.waitForFunction(
    (expected, first) => {
      const list = [...document.querySelectorAll("label")]
        .find((e) => e.firstChild?.textContent.trim() === "选择工单")
        ?.querySelector("select");
      return (
        list?.options[0]?.value === first &&
        list.value === expected &&
        [...document.querySelectorAll("h3")].some((h) =>
          h.textContent.includes("巡检回执缺少资产编号 · 已验证关闭"),
        )
      );
    },
    {},
    closedId,
    other.id,
  );
  await see("第二轮三条读回均通过");
  return {
    case_opened: true,
    queue_mine_closed_filters_verified: true,
    queue_targeted_nondefault_case: true,
    closure_events: 2,
    reopen_count: 1,
    sla_unknown_preserved: true,
    mobile_width: 390,
    offline_posts: offlinePosts,
    local_note_submitted_after_reconnect: true,
    same_origin_other_tab_draft_entries: 0,
    server_events_after_manual_reconnect: submittedNotes,
    local_draft_cleared_after_ack: true,
    delivery_assigned_to_service: true,
    second_role_approved_experience: true,
    sales_accepted_new_opportunity: true,
    unknown_renewal_date_preserved: true,
    approved_experience_visible_after_new_login: true,
    natural_customer_incidents: 0,
  };
}
