// All records are created through authenticated HTTP in the disposable rehearsal space.
import assert from "node:assert/strict";
export async function seedUxCase(api, fixture) {
  assert.equal(fixture.synthetic, true);
  const login = await fetch(api + "/api/commercial/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: "seller", password: fixture.password }),
  });
  assert.ok(login.ok);
  const token = (await login.json()).access_token;
  async function post(route, data) {
    const response = await fetch(api + route, {
      method: "POST",
      headers: {
        Authorization: "Bearer " + token,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(data),
    });
    assert.ok(
      response.ok,
      route +
        " " +
        response.status +
        " " +
        (!response.ok ? await response.text() : ""),
    );
    return response.json();
  }
  const source = await post("/api/intelligence/sources", {
    space_id: fixture.space_id,
    name: "市公共资源交易公告（演练）",
    entry_url: "https://tender.example/",
    approved_domains: ["tender.example"],
    kind: "procurement",
    status: "active",
    authorization_ref: "隔离演练",
    idempotency_key: "ux-source",
  });
  const identity =
    "采购人：华东公共服务中心\n统一社会信用代码：91310000000000020X\n项目编号：YJ-630\n";
  async function notice(title, slug, text) {
    const response = await post(
      "/api/intelligence/sources/" + source.id + "/imports",
      {
        title,
        url: "https://tender.example/" + slug,
        body: identity + text,
        authorization_ref: "隔离演练",
        idempotency_key: slug,
      },
    );
    return response.signals[0];
  }
  const date = (days) =>
    new Intl.DateTimeFormat("zh-CN", {
      timeZone: "Asia/Shanghai",
      year: "numeric",
      month: "long",
      day: "numeric",
    }).format(new Date(Date.now() + days * 86400000));
  const items = [];
  for (const [key, title, days, clause] of [
    ["01", "档案治理服务", -2, "数据归档规范"],
    ["02", "知识检索平台", 5, "供应商授权书"],
  ]) {
    const signal = await notice(
      "第 " + key + " 包采购公告",
      key,
      "包号：" +
        key +
        "\n资格要求：须提交" +
        clause +
        "\n投标截止时间：" +
        date(days) +
        "12时00分（北京时间）",
    );
    items.push({ key, title, signal, clause });
  }
  const account = await post("/api/commercial/accounts", {
    space_id: fixture.space_id,
    name: "华东公共服务中心",
    signal_ids: [items[0].signal.id],
    idempotency_key: "ux-account",
  });
  const deal = await post("/api/commercial/opportunities", {
    space_id: fixture.space_id,
    account_id: account.id,
    signal_id: items[1].signal.id,
    title: "公共服务知识检索平台采购",
    owner_id: fixture.participants.sales,
    next_action: "向售前核实第 02 包供应商授权书",
    reason: "已公布采购资格要求",
    idempotency_key: "ux-deal",
  });
  const base = "/api/commercial/opportunities/" + deal.id + "/bids";
  for (const item of items) {
    const { signal, key, clause } = item;
    const bid = await post(base, {
      package_key: key,
      title: item.title,
      idempotency_key: "ux-lot-" + key,
    });
    const span = signal.spans.find((s) => s.text.includes(clause));
    const updated = await post(base + "/" + bid.id + "/requirements", {
      label: clause,
      category: "hard_gate",
      quote: clause,
      evidence: {
        signal_id: signal.id,
        revision_id: signal.revision_id,
        span_id: span.id,
        quote: span.text,
      },
      reviewer_id: fixture.participants.sales,
      owner_id: fixture.participants.sa,
      expected_revision: 1,
      idempotency_key: "ux-row-" + key,
    });
    item.bid = bid.id;
    item.row = updated.data.rows[0].id;
  }
  await notice("第 01 包采购终止公告", "stop-01", "包号：01\n本包采购终止");
  return {
    deal: deal.id,
    title: deal.title,
    sourceId: source.id,
    activeSignalId: items[1].signal.id,
    lots: items.map(({ key, bid, row, clause }) => ({ key, bid, row, clause })),
  };
}
