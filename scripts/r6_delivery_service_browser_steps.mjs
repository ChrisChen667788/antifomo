import assert from "node:assert/strict";

export async function measureAndConfirm({
  fixture,
  http,
  signin,
  project,
  click,
  field,
  save,
}) {
  const prefix = "/api/commercial/opportunities/" + fixture.opportunity_id;
  const opp = await http("seller", "GET", prefix);
  const customerSignal = await http(
    "seller",
    "GET",
    "/api/intelligence/signals/" + opp.signal_id,
  );
  const scopes = await http(
    "seller",
    "GET",
    "/api/intelligence/sources?space_id=" + fixture.space_id,
  );
  const source = scopes.find((s) => s.id === customerSignal.source_id);
  await http("seller", "PATCH", "/api/intelligence/sources/" + source.id, {
    ...source.config,
    expected_revision: source.revision,
    readable_scope: "body_and_attachments",
  });
  const signal = (
    await http(
      "seller",
      "POST",
      "/api/intelligence/sources/" + source.id + "/imports",
      {
        url: "https://fixture.example/onsite-record",
        title: "R6 现场验收原件",
        body: "工厂节点A同负载响应为 16 ms。",
        authorization_ref: "disposable fixture",
        idempotency_key: "field-signal",
      },
    )
  ).signals[0];
  const prep = await http("sa", "POST", prefix + "/pocs", {
    idempotency_key: "poc-225",
    title: "R6 工厂响应时长",
    sample: "同负载",
    environment: "预发布",
    data_scale: "100项",
    interfaces: "检索",
    compute: "CPU",
    network: "专网",
    acceptance: "P95",
    rollback: "上一版本",
    owner_id: fixture.participants.sa,
    scope: "internal",
    routes: ["process", "data", "ai"].map((route) => ({
      route,
      decision: "deferred",
      reason: "待测试",
    })),
    measurements: [
      { metric: "现场响应", threshold: 20, unit: "ms", comparison: "at_most" },
    ],
  });
  const approved = await http(
    "seller",
    "POST",
    prefix + "/pocs/" + prep.id + "/review",
    {
      expected_revision: 1,
      reason: "检查标准与单位",
      idempotency_key: "check-225",
    },
  );
  const delivery = (await http("seller", "GET", prefix + "/delivery-projects"))
      .items[0],
    item = delivery.data.items[0];
  assert.equal(item.status, "accepted");
  const name = "隔离签认代表",
    quote = name + "确认" + item.title + "现场验收通过。";
  const asset = await http(
    "seller",
    "POST",
    "/api/intelligence/signals/" + opp.signal_id + "/attachments",
    {
      revision_id: customerSignal.revision_id,
      filename: "r6-confirmation.txt",
      url: "https://fixture.example/r6-confirmation.txt",
      expected_version: 0,
      reader_ids: Object.values(fixture.participants),
      content_base64: Buffer.from(quote).toString("base64"),
    },
  );
  const link =
    prefix + "/delivery-projects/" + delivery.id + "/acceptance/" + item.id;
  await signin("delivery");
  await project(fixture.opportunity_title, "交付与服务移交");
  await field("验证与签收材料来源", signal.id);
  await click(item.title, "summary", true);
  await click("记录验收实测", "summary");
  await field("核对已批准 POC 指标", prep.id + "|" + approved.revision + "|0");
  await field("现场实测数值（核对 POC 时填写）", "16");
  await field("实测环境", "工厂节点A同负载");
  await field("实测判定", "pass");
  await field("实测出处", signal.spans[0].id);
  const tested = await save(link + "/tests", "保存测试记录");
  const test = tested.data.acceptance[item.id].tests.at(-1);
  assert.equal(test.poc_metric.unit, "ms");
  assert.equal(test.poc_metric.target, 20);
  await field("验证与签收材料来源", opp.signal_id);
  await click(item.title, "summary", true);
  await click("登记客户确认凭据", "summary");
  for (const [key, value] of [
    ["客户签认人", name],
    ["凭据类型", "signed_document"],
    ["签认附件版本", asset.id],
    ["签认原文", quote],
    ["客户确认时间", "2026-11-18T10:00"],
  ])
    await field(key, value);
  const recorded = await save(link + "/receipts", "登记待复核凭据");
  const original = recorded.data.acceptance[item.id].receipts.at(-1);
  await signin("seller");
  await project(fixture.opportunity_title, "交付与服务移交");
  await click(item.title, "summary", true);
  await click(name, "summary", true);
  await field("凭据核验", "approve");
  await field("核验记录", "独立核对现场数据、签认代表及项目范围");
  const signed = await save(
    "/receipts/" + original.id + "/review",
    "提交独立复核",
  );
  const accepted = signed.data.acceptance[item.id].receipts.at(-1);
  assert.equal(accepted.verified_by, fixture.participants.sales);
  assert.notEqual(accepted.verified_by, test.actor_id);
  assert.equal(signed.data.items[0].status, "signed");
  await click("冻结交付版本", "summary");
  await field("冻结用途", "service");
  await field("冻结依据", "转服务跟踪现场已签认的工作范围");
  const frozen = await save("/freeze", "冻结本用途版本");
  return {
    delivery_id: delivery.id,
    item_id: item.id,
    poc_revision: approved.revision,
    unit: "ms",
    goal: 20,
    observed: 16,
    independent_verification: true,
    customer_signer_fixture: true,
    service_version: frozen.revision,
    evidence_revision: signal.revision_id,
  };
}

export async function routeFollowup({
  fixture,
  http,
  signin,
  project,
  click,
  field,
  save,
  has,
  ticket,
  evidence,
}) {
  for (const action of ["resolve", "verify"]) {
    await field("处置动作", action);
    await field("处理依据或回访笔记", "核对工厂现场复测和合同");
    await save("/events", "提交处置记录");
  }
  await click("回访复盘与经验审阅", "summary");
  await field("回访补充材料", evidence.id);
  await field("回访原文位置", evidence.spans[0].id);
  for (const [key, value] of [
    ["故障原因", "索引格式变化"],
    ["处置措施", "已调整格式"],
    ["验证方法和结果", "工厂现场复测达标"],
    ["遗留问题", "下期预算待核"],
    ["经验适用条件", "相同索引版本"],
    ["复盘处理", "submit"],
    ["材料使用范围", "team"],
    ["独立审阅人", fixture.participants.sa],
  ])
    await field(key, value);
  const submitted = await save("/reviews", "保存复盘");
  const rid = submitted.data.reviews.at(-1).id;
  await signin("sa");
  await project(fixture.opportunity_title, "工单与回访");
  await click("回访复盘与经验审阅", "summary");
  await field("审阅决定", "approve");
  await field("审阅依据", "核准回访材料与待跟进事项");
  await save("/reviews", "保存经验审阅");
  await click("凭本次回访交销售");
  for (const [key, value] of [
    ["线索类型", "renewal"],
    ["涉及部门", "工厂服务组"],
    ["已经证实的价值", "延续工厂知识服务"],
    ["反证或仍待核实的问题", "预算待确认"],
    ["下一项验证", "销售核对续约范围"],
    ["接收线索的销售", fixture.participants.sales],
  ])
    await field(key, value);
  const proposed = await save("/expansions", "提交销售判断");
  const candidate = proposed.data.expansions.at(-1);
  assert.equal(candidate.review_id, rid);
  assert.equal(candidate.evidence.signal_id, evidence.id);
  await signin("seller");
  await click("服务队列");
  await click("待我领取的续约或扩展");
  await has("隔离合同现场工单");
  await click("隔离合同现场工单");
  await click("续约与扩展线索", "summary");
  await field("销售决定", "accept");
  await field("转商机或退回依据", "已核对续约请求，可安排需求确认");
  const claimed = await save("/expansions", "保存销售决定");
  assert.equal(claimed.data.expansions[0].status, "accepted");
  const target = await http(
    "seller",
    "GET",
    "/api/commercial/opportunities/" +
      claimed.data.expansions[0].opportunity_id,
  );
  assert.equal(target.signal_id, evidence.id);
  assert.notEqual(target.id, ticket.opportunity_id);
  return {
    approved_followup_to_sales: true,
    reference_reused: true,
    closed_case_in_sales_inbox: true,
    new_opportunity_linked_to_evidence: true,
  };
}
