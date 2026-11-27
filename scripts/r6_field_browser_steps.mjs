// Used by r5_delivery_browser.mjs --r6-field against its own migrated four-role database.
import assert from "node:assert/strict";
import { writeFile } from "node:fs/promises";
import path from "node:path";
import { signInFromForm } from "./r5_browser_signin.mjs";

export async function verifyR6Workbench({ page, fixture, web, api, receipt }) {
  assert.equal(fixture.synthetic, true);
  for (const origin of [api, web])
    assert.equal(new URL(origin).hostname, "127.0.0.1");
  const credentials = {},
    actions = [],
    sid = fixture.space_id,
    started = new Date().toISOString();
  for (const actor of ["seller", "sa", "delivery", "service"]) {
    const response = await fetch(api + "/api/commercial/auth/login", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ username: actor, password: fixture.password }),
    });
    assert.equal(response.status, 200);
    credentials[actor] = (await response.json()).access_token;
  }
  async function http(actor, method, route, body, status) {
    const response = await fetch(api + route, {
      method,
      headers: {
        "content-type": "application/json",
        authorization: "Bearer " + credentials[actor],
      },
      body: body ? JSON.stringify(body) : undefined,
    });
    if (status) assert.equal(response.status, status);
    else
      assert(
        response.ok,
        method +
          " " +
          route +
          " " +
          response.status +
          " " +
          (response.ok ? "" : await response.text()),
      );
    return response.json();
  }
  function has(text) {
    return page.waitForFunction((t)=>document.body.innerText.includes(t),{},text)
      .catch(async error=>{
        const pageState=await page.evaluate(()=>({route:location.search,
          headings:[...document.querySelectorAll("main h1, main h2")].map(el=>el.textContent),
          openSections:[...document.querySelectorAll("main details[open] > summary")].map(el=>el.textContent)}));
        throw new Error("未找到可见内容 "+text+" "+JSON.stringify(pageState),{cause:error});
      });
  }
  async function click(text, tag = "button", partial = false, article = "") {
    if (process.env.R5_BROWSER_TRACE==="1") console.log("Field journey action",tag,text);
    if(text==="试点与交接"){
      const management=await page.$('.cu-admin-toggle[aria-expanded="false"]');
      if(management){await management.click();await management.dispose();}
    }
    const handle = await page.waitForFunction(
      (t, tag, p, ctx) =>
        [...document.querySelectorAll(tag)].find(
          (e) =>
            e.checkVisibility() && e.getClientRects().length &&
            (!e.closest("details:not([open])") || e.closest("details:not([open])").querySelector(":scope > summary")?.contains(e)) &&
            !e.disabled &&
            (p ? e.textContent.includes(t) : e.textContent.trim() === t) &&
            (!ctx || e.closest("article")?.textContent.includes(ctx)),
        ),
      {},
      text,
      tag,
      partial,
      article,
    );
    await handle.asElement().click();
    await handle.dispose();
  }
  async function field(label, value, { first = false, article = "" } = {}) {
    if (process.env.R5_BROWSER_TRACE==="1") console.log("Field journey input",label);
    const handle = await page.waitForFunction(
      (label, value, first, ctx) =>
        [...document.querySelectorAll("label")]
          .filter(
            (e) =>
              e.firstChild?.textContent.trim() === label &&
              (!ctx || e.closest("article")?.textContent.includes(ctx)),
          )
          .map((e) => e.querySelector("select,input,textarea"))
          .find(
            (el) =>
              el?.checkVisibility() && el.getClientRects().length && !el.closest("details:not([open])") &&
              (el.tagName !== "SELECT" ||
                [...el.options].some((o) =>
                  first ? o.value : o.value === value,
                )),
          ),
      {},
      label,
      value,
      first,
      article,
    );
    const el = handle.asElement();
    const v = await el.evaluate(
      (e, v, first) => {
        if (e.tagName === "SELECT") {
          const o = [...e.options].find((o) =>
            first ? o.value : o.value === v,
          );
          return [o.value, o.text];
        }
        const proto =
          e.tagName === "TEXTAREA"
            ? HTMLTextAreaElement.prototype
            : HTMLInputElement.prototype;
        Object.getOwnPropertyDescriptor(proto, "value").set.call(e, v);
        e.dispatchEvent(new Event("input", { bubbles: true }));
        return null;
      },
      value,
      first,
    );
    if (v) await el.select(v[0]);
    await handle.dispose();
    return v?.[1];
  }
  async function save(suffix, button, opts = {}) {
    const waiting = page.waitForResponse(
      (r) =>
        r.request().method() === "POST" &&
        new URL(r.url()).pathname.endsWith(suffix),
    );
    await click(button, "button", false, opts.article ?? "");
    const response = await waiting;
    const data = await response.json();
    assert.equal(
      response.status(),
      opts.expected ?? 200,
      button + " " + JSON.stringify(data).slice(0, 800),
    );
    actions.push({ action: button, status: response.status() });
    return data;
  }
  async function signin(actor) {
    const present = await page.$('input[autocomplete="username"]');
    if (!present) await click("退出登录");
    await signInFromForm(page, actor, fixture.password);
    await has("今日工作");
  }
  async function reload(actor) {
    await page.reload({ waitUntil: "networkidle2" });
    await page.waitForFunction(
      () =>
        document.querySelector('input[autocomplete="username"]') ||
        [...document.querySelectorAll("button")].some(
          (b) => b.textContent === "退出登录",
        ),
    );
    if (await page.$('input[autocomplete="username"]'))
      await signInFromForm(page, actor, fixture.password);
    await has("今日工作");
  }
  async function project(title, tab) {
    await click("客户与商机");
    await click(title, "button", true);
    const section = tab==="拜访准备与记录"?"售前与投标":"交付与服务";
    const layout=await page.waitForSelector('nav[aria-label="商机分区"],nav[aria-label="办理当前商机"]',{visible:true});
    if(await layout.evaluate(nav=>nav.getAttribute("aria-label")==="商机分区")) await click(section);
    await layout.dispose();
    await click(tab);
  }
  async function options(actor) {
    await signin(actor);
    await click("试点与交接");
    await click("逐项评估 CRM、离线与记忆增强", "summary");
  }
  async function checkpoint(version, data) {
    await writeFile(
      path.join(path.dirname(receipt), version + "-workbench-browser.json"),
      JSON.stringify(
        {
          version,
          started,
          completed: new Date().toISOString(),
          synthetic: true,
          entry: "/commercial",
          ...data,
        },
        null,
        2,
      ) + "\n",
    );
  }
  async function opportunity(label, body) {
    const key = "r6-" + label,
      host = "https://" + key + ".example";
    const source = await http("seller", "POST", "/api/intelligence/sources", {
      space_id: sid,
      entry_url: host,
      name: label,
      approved_domains: [new URL(host).hostname],
      status: "active",
      kind: "company",
      authorization_ref: "disposable fixture",
      idempotency_key: key,
    });
    const info = (
      await http(
        "seller",
        "POST",
        "/api/intelligence/sources/" + source.id + "/imports",
        {
          url: host + "/brief",
          title: label + "原件",
          body,
          authorization_ref: "disposable fixture",
          idempotency_key: key,
        },
      )
    ).signals[0];
    const account = await http("seller", "POST", "/api/commercial/accounts", {
      space_id: sid,
      name: label,
      signal_ids: [info.id],
      idempotency_key: key,
    });
    const opp = await http("seller", "POST", "/api/commercial/opportunities", {
      space_id: sid,
      account_id: account.id,
      signal_id: info.id,
      owner_id: fixture.participants.sales,
      title: "R6 " + label + " 跟进",
      next_action: "核查需求",
      reason: "授权演练",
      idempotency_key: key,
    });
    return { source, info, opp };
  }
  console.log("2.24: follow-up order and meeting");
  const a = await opportunity(
    "xishan",
    "西山工坊拟采购流程改造服务。客户提出工单首响问题，预算待核。",
  );
  const b = await opportunity(
    "beiyuan",
    "北苑中心拟建设数据目录。主管要求核实接口责任与授权。",
  );
  await signin("seller");
  await click("今日工作");
  await click("待补证", "button", true);
  for (const [entry, pref] of [
    [b, "later"],
    [a, "first"],
  ]) {
    await click("跟进依据与排序", "summary", false, entry.opp.title);
    await field("在本组的顺序", pref, { article: entry.opp.title });
    await field("调整原因", "核对" + entry.info.title, {
      article: entry.opp.title,
    });
    await save("/followup-priority", "保存排序判断", {
      article: entry.opp.title,
    });
    await has("已记录排序判断。");
  }
  await click("刷新今日工作");
  const titles = await page.evaluate(() =>
    [...document.querySelectorAll(".cu-task-title")].map((e) =>
      e.textContent.trim(),
    ),
  );
  assert(
    titles.includes(a.opp.title) &&
      titles.indexOf(a.opp.title) < titles.indexOf(b.opp.title),
  );
  await project(a.opp.title, "拜访准备与记录");
  await has("三个发现问题");
  await click("查看提问依据", "summary");
  await has(a.info.spans[0].text);
  await field("拜访角色", "sa");
  await has("完成标准");
  await field("客户确认的事实", "现场需核查当前工单首响。");
  await field("下一步", "对接接口负责人");
  await field("行动负责人", fixture.participants.sa);
  await save("/meetings", "保存拜访并分派");
  await has("现场需核查当前工单首响。");
  await reload("seller");
  await project(a.opp.title, "拜访准备与记录");
  await has("现场需核查当前工单首响。");
  await http("seller", "PATCH", "/api/intelligence/sources/" + b.source.id, {
    ...b.source.config,
    expected_revision: b.source.revision,
    access_revoked: true,
  });
  await click("今日工作");
  await click("待补证", "button", true);
  await has(a.opp.title);
  await page.waitForFunction(
    (t) => !document.body.innerText.includes(t),
    {},
    b.opp.title,
  );
  const v224 = {
    two_distinct_sources: true,
    manual_order_persisted: true,
    role_guides: ["sales", "sa"],
    meeting_saved_after_reload: true,
    withdrawn_deal_hidden: true,
    writes: actions.slice(),
  };
  await checkpoint("2.24", v224);
  console.log(
    "2.25: contract creation, pinning and reopening the service ticket",
  );
  const { measureAndConfirm, routeFollowup } =
    await import("./r6_delivery_service_browser_steps.mjs");
  const utilities = { fixture, http, signin, project, click, field, save, has };
  const fieldAcceptance = await measureAndConfirm(utilities);
  await click("工单与回访");
  await click("合同服务规则", "summary");
  await click("新增或修订合同日历", "summary");
  await field("合同及条款编号", "R6-SLA-25");
  await field("合同处理时限（分钟）", "420");
  await field("休息日期（YYYY-MM-DD，逗号分隔）", "2026-11-20");
  await field("补班日期（YYYY-MM-DD，逗号分隔）", "2026-11-21");
  const contract = await save("/service-contracts", "保存合同版本");
  await click("从交付范围受理工单", "summary");
  await field(
    "冻结交付版本",
    fieldAcceptance.delivery_id + "|service|" + fieldAcceptance.service_version,
  );
  await field("受影响的交付项", "", { first: true });
  await field("问题摘要", "隔离合同现场工单");
  await field("实际影响范围", "数据检索流程");
  await field("工单负责人", fixture.participants.service);
  const ticket = await save("/service-cases", "受理工单");
  assert.deepEqual(ticket.data.contract, { id: contract.id, revision: 1 });
  await has("R6-SLA-25 第 1 版");
  await signin("service");
  await project(fixture.opportunity_title, "工单与回访");
  await has("R6-SLA-25 第 1 版");
  const renewal = await routeFollowup({
    ...utilities,
    ticket,
    evidence: a.info,
  });
  const v225 = {
    field_acceptance: fieldAcceptance,
    renewal,
    ticket_reopened_by_assignee: true,
    terms: ticket.data.contract_terms,
    source_scope: ticket.baseline.revision,
    contract_revision: ticket.data.contract.revision,
    writes: actions.filter((r) => !v224.writes.includes(r)),
  };
  await checkpoint("2.25", v225);
  console.log(
    "2.26: isolated four-role pilot, anonymous comparison and two independent votes",
  );
  const cases = ["ai", "digital", "insufficient"].map((kind, i) => ({
    opportunity_id: fixture.case_opportunities[i].id,
    kind,
    difficulty: i === 2 ? "uncertain" : "routine",
  }));
  const pilotRoute = "/api/commercial/spaces/" + sid + "/pilot";
  let pilot = await http("seller", "POST", pilotRoute, {
    title: "R6 记忆增强隔离评估",
    environment: "rehearsal",
    start_date: "2026-11-19",
    end_date: "2026-12-02",
    data_permission: "隔离合成材料",
    baseline_tool: "原工作台",
    success_criteria: "可读回两份结果",
    exit_procedure: "由演练负责人关闭",
    participants: fixture.participants,
    cases,
    idempotency_key: "options",
  });
  for (const actor of ["seller", "sa", "delivery", "service"])
    pilot = await http(
      actor,
      "POST",
      pilotRoute + "/" + pilot.id + "/confirm",
      {
        expected_revision: pilot.revision,
        attestation: "rehearsal",
        note: "认领本地演练材料",
        idempotency_key: "confirm-" + actor,
      },
    );
  await options("seller");
  await field("本次评估项目", cases[0].opportunity_id);
  await click("登记同一来源的两份结果", "summary");
  await field("候选提供方", "memmy");
  await field("对照岗位", "sales");
  await field("采样方式", "rehearsal");
  await field("同一岗位问题", "本次项目的技术判断是什么？");
  const gold = await field("金标所在原文段落", "", { first: true });
  await field("原文中用于判断的准确引文", gold);
  await field("当前方法的答复", "需补证。");
  await field("候选方法的答复", gold);
  const comparison = await save("/option-comparisons", "匿名提交两份答复");
  await has("已独评 0/2 人");
  assert(!comparison.data.option_comparisons[0].methods);
  assert.equal(comparison.data.option_comparisons[0].can_vote, false);
  for (const [i, actor] of ["sa", "delivery"].entries()) {
    await options(actor);
    await field("评 A", "correct");
    await field("评 B", "insufficient");
    await field("核对理由", "逐项核查原始材料");
    const updated = await save("/option-votes", "提交独立评审");
    await has("已独评 " + (i + 1) + "/2 人");
    assert.equal(!!updated.data.option_comparisons[0].methods, i === 1);
  }
  await options("seller");
  await field("本次评估项目", cases[0].opportunity_id);
  await click("记录单项能力决定", "summary");
  await field("能力", "memmy");
  await field("本次决定", "scoped_trial");
  await field("理由与适用范围", "本次使用隔离回放");
  await save("/option-decisions", "保存单项决定", { expected: 422 });
  await field("本次决定", "hold");
  await field("理由与适用范围", "待获准真实材料和成本数据");
  await save("/option-decisions", "保存单项决定");
  await has("暂缓 · 待获准真实材料和成本数据");
  await reload("seller");
  await click("试点与交接");
  await click("逐项评估 CRM、离线与记忆增强", "summary");
  await has("暂缓 · 待获准真实材料和成本数据");
  const v226 = {
    four_confirmed_roles: Object.keys(pilot.data.confirmations),
    independent_votes: 2,
    methods_hidden_until_second_vote: true,
    provider_calls: 0,
    scoped_trial_in_rehearsal_rejected: 422,
    decision_after_reload: "hold",
    writes: actions.slice(-5),
  };
  await checkpoint("2.26", v226);
  return {
    started,
    completed: new Date().toISOString(),
    synthetic: true,
    headless: true,
    v224,
    v225,
    v226,
  };
}
