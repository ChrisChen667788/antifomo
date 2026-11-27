import assert from "node:assert/strict";
import { signInFromForm } from "./r5_browser_signin.mjs";

export async function verifyRedesignPermissions({
  page,
  fixture,
  web,
  api,
  save,
}) {
  assert.equal(fixture.synthetic, true);
  for (const origin of [web, api])
    assert.equal(new URL(origin).hostname, "127.0.0.1");
  assert.ok(
    fixture.other_space_id && fixture.other_space_id !== fixture.space_id,
  );
  const tokens = new Map();
  async function request(actor, method, path, body, status = 200) {
    if (!tokens.has(actor)) {
      const login = await fetch(api + "/api/commercial/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: actor, password: fixture.password }),
      });
      assert.equal(login.status, 200, "test account login");
      tokens.set(actor, (await login.json()).access_token);
    }
    const response = await fetch(api + path, {
      method,
      headers: {
        Authorization: "Bearer " + tokens.get(actor),
        "Content-Type": "application/json",
      },
      body: body ? JSON.stringify(body) : undefined,
    });
    assert.ok(
      [status, ...(status === 200 ? [201] : [])].includes(response.status),
      method + " " + path + " " + response.status,
    );
    return response.json();
  }
  const create = (path, id, body) =>
    request("seller", "POST", path, {
      ...body,
      idempotency_key: "2362-auth-" + id,
    });
  async function source(id) {
    const host = id + ".scope.example";
    return create("/api/intelligence/sources", id, {
      space_id: fixture.space_id,
      name: "隔离 " + id,
      entry_url: "https://" + host + "/",
      approved_domains: [host],
      kind: "procurement",
      status: "active",
      authorization_ref: "local fixture",
      audience: "space",
    });
  }
  const label = "隔离证明栏目·独立配额证明";
  const quote = "专属验证段M42：提供隔离校验所需的签发方证明。";
  const publicSource = await source("listing"),
    original = await source("annex");
  const capture = async (s, title, txt) =>
    (
      await create("/api/intelligence/sources/" + s.id + "/imports", s.id, {
        url: s.config.entry_url + "notice",
        title,
        authorization_ref: "test only",
        body: "采购人：独立演练采购方\n项目编号：VFY-421\n包号：02\n" + txt,
      })
    ).signals[0];
  const notice = await capture(
    publicSource,
    "独立权限验证采购公告",
    "投标截止时间：2030年12月1日10时00分",
  );
  const annex = await capture(original, label + "采购公告", quote);
  const span = annex.spans.find((s) => s.text.includes(quote));
  assert.ok(span, "source paragraph");
  const customer = await create("/api/commercial/accounts", "client", {
    space_id: fixture.space_id,
    name: "隔离校验采购方",
    signal_ids: [notice.id],
  });
  const opp = await create("/api/commercial/opportunities", "deal", {
    space_id: fixture.space_id,
    account_id: customer.id,
    signal_id: notice.id,
    title: "合成独立资质核查",
    owner_id: fixture.participants.sales,
    next_action: "核查第二包",
    reason: "隔离验收",
  });
  const path = "/api/commercial/opportunities/" + opp.id;
  const bid = await create(path + "/bids", "bid", {
    package_key: "02",
    title: "独立权限验证包",
  });
  const matrix = await create(
    path + "/bids/" + bid.id + "/requirements",
    "row",
    {
      label,
      category: "hard_gate",
      quote,
      evidence: {
        signal_id: annex.id,
        revision_id: annex.revision_id,
        span_id: span.id,
        quote,
      },
      owner_id: fixture.participants.sa,
      reviewer_id: fixture.participants.sales,
      expected_revision: 1,
    },
  );
  const row = matrix.data.rows[0];
  const versions = "/api/intelligence/signals/" + annex.id + "/revisions";
  const decisions = path + "/bid-qualification-decisions";
  await request(
    "service",
    "POST",
    decisions,
    {
      bid_id: bid.id,
      bid_revision: matrix.revision,
      expected_revision: 0,
      owner_id: fixture.participants.sales,
      outcome: "hold",
      reason: "本次计划等待复核",
      idempotency_key: "restricted-signoff",
    },
    403,
  );
  const unchanged = await request("seller", "GET", decisions);
  assert.equal(unchanged.items[0].decision_revision, 0);
  const originalLink = new URL("/commercial", web);
  originalLink.search = new URLSearchParams({
    tab: "business",
    space: fixture.space_id,
    opportunityId: opp.id,
    section: "overview",
    bidId: bid.id,
    rowId: row.id,
  }).toString();
  const readMarkers = () =>
    page.evaluate(
      (markers) => {
        const inputs = [
          ...document.body.querySelectorAll("input,textarea,select"),
        ];
        const attrs = [...document.body.querySelectorAll("*")].flatMap((n) =>
          [...n.attributes].map((a) => a.value),
        );
        return markers.filter(
          (m) =>
            document.body.textContent.includes(m) ||
            inputs.some((n) => String(n.value).includes(m)) ||
            attrs.some((v) => v.includes(m)),
        );
      },
      [label, quote],
    );
  const checkEmpty = async () => {
    assert.deepEqual(
      await readMarkers(),
      [],
      "source text, input values and DOM attributes",
    );
  };
  async function open(actor, url) {
    await page.goto(url.href, { waitUntil: "networkidle2" });
    await signInFromForm(page, actor, fixture.password);
  }
  // The actor owns a different, real space. The material is still team-visible at this point.
  await request("separate-team", "GET", versions, undefined, 403);
  await request("separate-team", "GET", decisions, undefined, 403);
  const foreignLink = new URL(originalLink);
  foreignLink.searchParams.set("space", fixture.other_space_id);
  await open("separate-team", foreignLink);
  await page.waitForFunction(() =>
    document.querySelector("main")?.innerText.includes("权限不足"),
  );
  await checkEmpty();

  const overview = new URL(originalLink);
  overview.searchParams.delete("bidId");
  overview.searchParams.delete("rowId");
  await open("sa", overview);
  await page.waitForSelector('[data-return-focus="cite-' + bid.id + '"]', {
    visible: true,
  });
  await page.click('[data-return-focus="cite-' + bid.id + '"]');
  await page.waitForFunction(
    (t) =>
      document
        .querySelector('[aria-label="证据侧阅"] blockquote')
        ?.textContent.includes(t),
    {},
    quote,
  );
  assert.equal(new URL(page.url()).searchParams.get("rowId"), row.id);
  assert.deepEqual(await readMarkers(), [label, quote]);
  assert.ok(await page.$eval('[data-return-focus="cite-'+bid.id+'"]', (button, term) => button.getAttribute("aria-label").includes(term), label));
  // Include the real, otherwise collapsed opportunity form and its source options.
  await page.$$eval("summary", summaries => summaries.find(el => el.textContent.includes("跟进安排、阶段与诊断")).click());
  await page.waitForFunction(term => [...document.querySelectorAll("option")].some(option => option.textContent.includes(term)), {}, label);
  await request("seller", "PATCH", "/api/intelligence/sources/" + original.id, {
    ...original.config,
    expected_revision: original.revision,
    audience: "owner",
  });
  // Hold actual API responses in this page after the server has replied. The
  // test can now inspect the stale-data window without timing or sleep guesses.
  const slowPaths = [decisions, path + "/assignments", versions, "/api/intelligence/signals"];
  await page.evaluate((paths) => {
    const read = window.fetch.bind(window);
    let release;
    const gate = new Promise(resolve => { release = resolve; });
    const probe = { seen: [], release: () => { window.fetch = read; release(); } };
    window.slowPermissionReads = probe;
    window.fetch = async (...args) => {
      const result = await read(...args);
      const route = new URL(result.url).pathname;
      if (paths.includes(route)) {
        probe.seen.push(route);
        await gate;
      }
      return result;
    };
  }, slowPaths);
  let blockedResponses;
  try {
    await page.evaluate(() => window.dispatchEvent(new Event("focus")));
    await page.waitForFunction(paths => paths.every(path => window.slowPermissionReads.seen.includes(path)),
      {}, [decisions, path + "/assignments", "/api/intelligence/signals"]);
    await checkEmpty();
    blockedResponses = await page.evaluate(() => new Set(window.slowPermissionReads.seen).size);
  } finally {
    await page.evaluate(() => { window.slowPermissionReads.release(); delete window.slowPermissionReads; });
  }
  await page.waitForFunction(() => {
    const main = document.querySelector("main")?.innerText || "";
    return main.includes("指定依据当前不可用") || main.includes("资料来源的阅读权限已变化");
  });
  await checkEmpty();
  await request("sa", "GET", versions, undefined, 403);
  assert.equal(
    (await request("sa", "GET", decisions)).items.some(
      (i) => i.bid_id === bid.id,
    ),
    false,
  );
  await page.goBack({ waitUntil: "domcontentloaded" });
  await checkEmpty();
  await open("sa", originalLink);
  await page.waitForFunction(() =>
    document.querySelector("main")?.innerText.includes("指定依据当前不可用"),
  );
  await checkEmpty();
  if (save) await save("revoked-lot");
  return {
    separate_space_read: 403,
    reviewer_decision: 403,
    decision_revision_after_denial: 0,
    authorized_quote_seen: true,
    scoped_read_after_restriction: 403,
    revoked_dom_markers: 0,
    held_authorization_responses: blockedResponses,
    labels_quotes_attributes_and_selector_options_cleared_while_pending: true,
    back_and_reopened_deep_link: true,
  };
}
