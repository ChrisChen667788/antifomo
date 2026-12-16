// Test identities, notices and workflows for the disposable 2.141.1 browser trial.
import assert from "node:assert/strict";
import { setTimeout as delay } from "node:timers/promises";

export const roles = {
  sales: ["销售", "首访预算归口", "先确认经费来源，再约拍板人。", "交预算核对表"],
  sa: ["售前", "技术偏离核验", "对照验收环境与指标口径。", "交缺件清单"],
  delivery: ["交付", "整改复测追踪", "按原条件复跑失败样本。", "交复验报告"],
  service: ["服务", "合同日历首响", "确认值班与暂停计时的依据。", "交首响记录"],
};

export async function setup(api, fixture, count = 4) {
  assert.match(api, /^http:\/\/127\.0\.0\.1:\d+$/);
  const { space_id, accounts } = fixture;
  const sessions = new Map();
  const denials = {};
  async function call(actor, route, body, method = body === undefined ? "GET" : "POST", expected = [200, 201]) {
    const target = new URL(route, api);
    assert.equal(target.origin, api);
    const headers = { "Content-Type": "application/json" };
    if (sessions.has(actor)) headers.Authorization = "Bearer " + sessions.get(actor);
    const reply = await fetch(target, {
      method,
      headers,
      redirect: "error",
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(20000),
    });
    assert.ok(expected.includes(reply.status), actor + " " + method + " " + target.pathname + " " + reply.status);
    return reply.ok ? reply.json() : reply.status;
  }

  for (const [actor, { username, password }] of Object.entries(accounts)) {
    const login = await call(actor, "/api/commercial/auth/login", { username, password });
    sessions.set(actor, login.access_token);
  }
  async function register(label) {
    const host = "notice-" + label + ".example";
    return call("owner", "/api/intelligence/sources", {
      space_id,
      name: "隔离验收来源 " + label,
      entry_url: "https://" + host + "/",
      approved_domains: [host],
      authorization_ref: "synthetic",
      kind: "procurement",
      status: "active",
      collection_method: "authorized_import",
      idempotency_key: "src-" + label,
    });
  }
  async function capture(source, label, title, body) {
    const reply = await call("owner", "/api/intelligence/sources/" + source.id + "/imports", {
      url: source.config.entry_url + label,
      title,
      body,
      authorization_ref: "synthetic",
      idempotency_key: "import-" + label,
    });
    return reply.signals[0];
  }

  const projects = [];
  const base = "/api/commercial/spaces/" + space_id + "/memories";
  for (let index = 1; index <= count; index++) {
    const key = "P" + index;
    const source = await register(key.toLowerCase());
    const excerpt = "仅适用第" + index + "组，范围须书面确认";
    const title = "演练 " + key + " 主证公告";
    const signal = await capture(
      source,
      key,
      title,
      "采购人：演练单位" + index + "。项目编号：CONTROL-" + index + "。需求：" + excerpt + "。",
    );
    const account = await call("owner", "/api/commercial/accounts", {
      space_id,
      name: "演练单位" + index,
      signal_ids: [signal.id],
      idempotency_key: "account-" + key,
    });
    const opportunity = await call("owner", "/api/commercial/opportunities", {
      space_id,
      account_id: account.id,
      signal_id: signal.id,
      title: "同名流程验收（演练）",
      owner_id: accounts.owner.user_id,
      next_action: "确认授权",
      reason: "合成主证核对",
      idempotency_key: "opp-" + key,
    });
    const root = (suffix = "") => base + suffix + "?project_id=" + opportunity.id;
    const proof = {
      resource_type: "evidence",
      resource_id: signal.revision_id,
      revision: signal.version,
      content_digest: signal.content_sha256,
    };
    const personal = await call("owner", root("/candidates"), {
      kind: "working_context",
      audience: "personal",
      content: "仅归本人-演练-" + key,
      source_refs: [proof],
      destination: "local",
      idempotency_key: "private-" + key,
    });
    const before = await call("sales", "/api/intelligence/signals/" + signal.id);
    assert.equal(before.revision_id, proof.resource_id);
    projects.push({
      key,
      signal,
      source,
      proof,
      root,
      privateId: personal.id,
      title,
      excerpt,
      id: opportunity.id,
    });
  }
  await delay(1100);
  const noise = await register("noise");
  const decoys = new Set();
  for (let n = 0; n < 105; n++) {
    const item = await capture(
      noise,
      "noise-" + n,
      "干扰公告 " + n,
      "采购人：虚构公司。项目编号：DECOY-" + n + "。需求：演练用品。",
    );
    decoys.add(item.id);
  }
  assert.equal(decoys.size, 105);
  const recent = await call("sales", "/api/intelligence/signals?space_id=" + space_id);
  for (const project of projects) {
    const after = await call("sales", "/api/intelligence/signals/" + project.signal.id);
    assert.equal(after.revision_id, project.proof.resource_id);
    assert.equal(after.content_sha256, project.proof.content_digest);
    assert.ok(!recent.some((x) => x.id === project.signal.id));
  }
  async function approve(project, author, reviewer, card, review, checkSelf = false) {
    assert.notEqual(author, reviewer);
    const body = {
      expected_revision: review.draft_revision,
      expected_digest: review.content_digest,
      decision: "approved",
      reason: "已核对演练主证、条件和接手产物",
    };
    const decision = "/api/reviews/" + review.id + "/decision";
    const original = await call(reviewer, "/api/reviews/" + review.id + "/experience");
    assert.equal(original.record.id, card.id);
    assert.equal(original.record.source_refs[0].resource_id, project.proof.resource_id);
    if (checkSelf) denials.self_review = await call(author, decision, body, "POST", [403, 409]);
    await call(reviewer, decision, body);
    const command = {
      review_id: review.id,
      expected_digest: card.content_digest,
      expected_revision: card.revision,
    };
    const url = "/" + card.id + "/approve";
    if (checkSelf)
      denials.stale_revision = await call(
        reviewer,
        project.root(url),
        { ...command, expected_revision: card.revision + 1 },
        "POST",
        [403, 409],
      );
    const approved = await call(reviewer, project.root(url), command);
    assert.equal(approved.reviewer_user_id, accounts[reviewer].user_id);
    assert.equal(approved.owner_user_id, accounts[author].user_id);
    assert.equal(approved.status, "approved");
    return command;
  }
  async function restrict(project) {
    const { source } = project;
    await call(
      "owner",
      "/api/intelligence/sources/" + source.id,
      {
        ...source.config,
        expected_revision: source.revision,
        audience: "owner",
      },
      "PATCH",
    );
  }
  return {
    projects,
    call,
    approve,
    restrict,
    denials,
    signals: { decoys: decoys.size, recent_page_size: recent.length, recent_project_matches: 0 },
  };
}
