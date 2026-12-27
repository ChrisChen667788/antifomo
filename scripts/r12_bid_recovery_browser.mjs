// Exercise the browser's real HTTP 403 recovery on a synthetic, loopback-only workspace.
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { fill, submit } from "./r11_workbench_browser.mjs";

export async function exerciseBidRecovery({
  api,
  fixture,
  deal,
  lot,
  signed,
  url,
  show,
}) {
  assert.equal(fixture.synthetic, true);
  assert.equal(new URL(api).hostname, "127.0.0.1");
  const sessions = new Map();
  async function request(user, method, path, body, expected) {
    if (!sessions.has(user)) {
      const auth = await fetch(api + "/api/commercial/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: user, password: fixture.password }),
      });
      assert.equal(auth.status, 200);
      sessions.set(user, (await auth.json()).access_token);
    }
    const res = await fetch(api + path, {
      method,
      headers: {
        Authorization: "Bearer " + sessions.get(user),
        "Content-Type": "application/json",
      },
      body: body ? JSON.stringify(body) : undefined,
    });
    assert.ok(expected === undefined ? res.ok : res.status === expected, method + " " + path + " " + res.status);
    return res.json();
  }
  const bookPath =
    "/api/commercial/opportunities/" + deal.deal + "/response-book/" + lot.bid;
  const stamp = randomUUID();
  const base = await request("sa", "GET", bookPath);
  assert.ok(base.criteria.length);
  const source = await request("seller", "POST", "/api/intelligence/sources", {
    space_id: fixture.space_id,
    name: "测评（恢复演练）",
    entry_url: "https://proof.example/",
    approved_domains: ["proof.example"],
    kind: "policy",
    status: "active",
    authorization_ref: "isolated fixture",
    idempotency_key: stamp,
  });
  const item = (
    await request(
      "seller",
      "POST",
      "/api/intelligence/sources/" + source.id + "/imports",
      {
        title: "独立测评",
        url: "https://proof.example/" + stamp,
        body: "在隔离环境核验材料签发方及有效期。",
        authorization_ref: "isolated fixture",
        idempotency_key: stamp,
      },
    )
  ).signals[0];
  const evidence = {
    signal_id: item.id,
    revision_id: item.revision_id,
    span_id: item.spans[0].id,
    quote: item.spans[0].text,
  };
  const knowledge = "/api/commercial/knowledge-entries";
  const scope = { space_id: fixture.space_id, opportunity_id: deal.deal };
  const answer = await request("sa", "POST", knowledge, {
    ...scope,
    title: "材料核验",
    body: "内部历史评估演练文本",
    scenario: "编审恢复演练",
    product_version: "R12",
    usage_scope: "project",
    expires_at: new Date(Date.now() + 86400000).toISOString(),
    sources: [evidence],
    expected_revision: 0,
    idempotency_key: stamp,
  });
  const review = knowledge + "/" + answer.id + "/review";
  const approved = await request("seller", "POST", review, {
    ...scope,
    expected_revision: answer.revision,
    decision: "approve",
    reason: "已核对隔离材料",
    idempotency_key: stamp,
  });
  await request("sa", "POST", bookPath, {
    action: "assess",
    target: base.criteria[0].id,
    result: "full",
    note: "旧稿私密意见不得出现在恢复页",
    entry_id: approved.id,
    entry_revision: approved.revision,
    expected_revision: base.revision,
    bid_revision: base.bid_revision,
    idempotency_key: stamp,
  });
  await request("seller", "POST", review, {
    ...scope,
    expected_revision: approved.revision,
    decision: "revoke",
    reason: "资料演练撤回",
    idempotency_key: randomUUID(),
  });
  await request("seller", "GET", bookPath, undefined, 403);
  const offer = await request("seller", "GET", bookPath + "?recovery=true");
  assert.deepEqual(Object.keys(offer).sort(), [
    "bid_revision",
    "restart_available",
    "revision",
  ]);
  assert.equal(offer.restart_available, true);
  await signed("seller", url, async (p) => {
    await fill(p, "响应标包", lot.bid);
    await p.waitForFunction(() =>
      document.body.innerText.includes("旧稿的依据已不可读取"),
    );
    assert.ok(
      !(await p.evaluate(() =>
        document.body.innerText.includes("旧稿私密意见不得出现在恢复页"),
      )),
    );
    if (show) await show(p, "当前标包原文仍可查阅", "response-recovery.png");
    await fill(p, "重新建稿原因", "依照当前已授权原文重新编审");
    await fill(p, "输入“封存旧稿并重新建稿”以确认", "封存旧稿并重新建稿");
    const fresh = await submit(
      p,
      "确认封存并重新建稿",
      "/response-book/" + lot.bid,
    );
    assert.equal(fresh.restart.sealed_through, offer.revision);
    assert.deepEqual(fresh.criteria, []);
    assert.deepEqual(fresh.receipts, []);
    await fill(p, "验收检查项", "恢复后重新核验授权书");
    const saved = await submit(p, "登记验收子项", "/response-book/" + lot.bid);
    assert.equal(saved.criteria.length, 1);
    assert.equal(saved.criteria[0].check, "恢复后重新核验授权书");
  });
}
