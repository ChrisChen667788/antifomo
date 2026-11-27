import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { promisify } from "node:util";

export async function runOfficialReview({
  page,
  fixture,
  api,
  python,
  root,
  manifest,
}) {
  assert(
    fixture.synthetic &&
      ["127.0.0.1", "localhost"].includes(new URL(api).hostname),
  );
  // Only the SHA-pinned public policy is read. Source text stays in this temporary browser fixture.
  const loader = [
    "import json,sys; from pathlib import Path",
    "from r5_official_quality_replay import documents",
    "spec,source,body,_=next(documents(Path(sys.argv[1]),'confirmation'))",
    "job=next(x for x in spec['tasks'] if x['id']=='s-service')",
    "print(json.dumps(dict(url=source['url'],body=body,question=job['question'],quote=job['required'][-1])))",
  ].join("\n");
  const { stdout } = await promisify(execFile)(
    python,
    ["-c", loader, manifest],
    {
      cwd: root,
      env: {
        ...process.env,
        PYTHONPATH: "backend:scripts",
        DATABASE_URL: "sqlite://",
        WECHAT_AGENT_AUTO_START: "false",
      },
    },
  );
  const doc = JSON.parse(stdout);
  const login = await fetch(api + "/api/commercial/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: "seller", password: fixture.password }),
  });
  assert.equal(login.status, 200);
  const headers = {
    Authorization: "Bearer " + (await login.json()).access_token,
    "Content-Type": "application/json",
  };
  async function post(endpoint, data) {
    const res = await fetch(api + endpoint, {
      method: "POST",
      headers,
      body: JSON.stringify(data),
    });
    assert(
      res.ok,
      "Official-text fixture returned HTTP " + res.status + " for " + endpoint,
    );
    return res.json();
  }
  const sid = fixture.space_id;
  const src = await post("/api/intelligence/sources", {
    space_id: sid,
    name: "公开政策正文（离线导入）",
    kind: "policy",
    entry_url: doc.url,
    approved_domains: [new URL(doc.url).hostname],
    authorization_ref: "approved offline public policy",
    collection_method: "authorized_import",
    audience: "space",
    status: "active",
    idempotency_key: "official-policy-source",
  });
  const signal = (
    await post("/api/intelligence/sources/" + src.id + "/imports", {
      url: doc.url,
      title: "公开政策·专精特新企业培育方案",
      body: doc.body,
      authorization_ref: "approved offline document",
      idempotency_key: "official-policy-body",
    })
  ).signals[0];
  const account = await post("/api/commercial/accounts", {
    space_id: sid,
    name: "隔离公文验证客户",
    signal_ids: [signal.id],
    idempotency_key: "public-policy-account",
  });
  const opp = await post("/api/commercial/opportunities", {
    space_id: sid,
    signal_id: signal.id,
    account_id: account.id,
    title: "公开政策原文复核",
    owner_id: fixture.participants.sales,
    next_action: "核对实际服务条款",
    reason: "隔离验证",
    idempotency_key: "public-policy-case",
  });
  const scope = "/api/commercial/spaces/" + sid + "/quality/samples";
  const sample = await post(scope, {
    role: "service",
    opportunity_id: opp.id,
    question: doc.question,
    evidence_quote: doc.quote,
    answerable: true,
    baseline_tool: "逐条读政策",
    provenance: "synthetic",
    difficulty: "complex",
    authorization_ref: "public policy QA fixture",
    idempotency_key: "public-policy-sample",
  });
  const comparison = await post(scope + "/" + sample.id + "/replay", {
    candidate: "ranked",
    reference_limit: 2,
    expected_revision: sample.revision,
    idempotency_key: "public-policy-comparison",
  });
  assert(
    Object.values(comparison.data.comparisons[0].outputs).some((r) =>
      r.review_hint?.locations.some((l) => l.page === 80),
    ),
  );
  const nav = await page.waitForFunction(() =>
    [...document.querySelectorAll("button")].find(
      (b) => b.textContent.trim() === "质量与成本" && b.getClientRects().length,
    ),
  );
  await nav.asElement().click();
  const dropdown = await page.waitForFunction(
    (id) =>
      [...document.querySelectorAll("select")].find((e) =>
        [...e.options].some((o) => o.value === id),
      ),
    {},
    sample.id,
  );
  await dropdown.asElement().select(sample.id);
  const details = await page.waitForFunction(() =>
    [...document.querySelectorAll("summary")].find(
      (e) =>
        e.textContent.trim().startsWith("对照 ") && e.getClientRects().length,
    ),
  );
  await details.asElement().click();
  const compare = await page.waitForFunction(() =>
    [
      ...document.querySelectorAll("aside[aria-label='引用待复核'] button"),
    ].find(
      (b) => b.getClientRects().length && b.textContent.includes("第 80 页"),
    ),
  );
  const raw = page.waitForResponse(
    (r) =>
      r.request().method() === "GET" &&
      new URL(r.url()).pathname.endsWith(
        "/api/intelligence/evidence/" + signal.revision_id,
      ),
  );
  await compare.asElement().click();
  assert.equal((await raw).status(), 200);
  await page.waitForFunction(() =>
    [...document.querySelectorAll("aside blockquote")].some(
      (e) =>
        e.textContent.includes("一站式") && e.textContent.includes("点对点"),
    ),
  );
  return {
    case_id: "s-service",
    scored_hit: false,
    review_hint_visible: true,
    user_opened_page: 80,
    authorized_original_http_status: 200,
    original_mentions_both_service_modes: true,
    human_participants: 0,
  };
}
