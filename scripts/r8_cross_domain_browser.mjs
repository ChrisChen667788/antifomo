import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";
import { signInFromForm } from "./r5_browser_signin.mjs";

export async function verifyCrossDomain({
  page,
  fixture,
  web,
  api,
  click,
  downloads,
  downloaded,
  data,
  save,
}) {
  assert.equal(fixture.synthetic, true);
  for (const origin of [web, api])
    assert.equal(new URL(origin).hostname, "127.0.0.1");
  const credentials = new Map();
  async function request(actor, path, body) {
    if (!credentials.has(actor)) {
      const login = await fetch(api + "/api/commercial/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: actor, password: fixture.password }),
      });
      assert.equal(login.status, 200);
      credentials.set(actor, (await login.json()).access_token);
    }
    const res = await fetch(api + path, {
      method: body ? "POST" : "GET",
      headers: {
        Authorization: "Bearer " + credentials.get(actor),
        "Content-Type": "application/json",
      },
      body: body ? JSON.stringify(body) : undefined,
    });
    assert.ok(res.ok, path + " " + res.status);
    return res.json();
  }
  const marker = "融桥封装联调",
    withheld = "内部未选条款甲乙零五";
  const body = [
    "Subject: Engineering clarification",
    "Content-Type: text/plain; charset=utf-8",
    "",
    "采购方要求" + marker + "联测，并提供适配清单。",
    "",
    withheld,
  ].join("\r\n");
  const file = {
    filename: "cross-domain-r8.eml",
    content_base64: Buffer.from(body).toString("base64"),
  };
  const sourcePath = "/api/intelligence/sources/" + data.sourceId;
  const preview = await request(
    "seller",
    sourcePath + "/material-preview",
    file,
  );
  assert.equal(preview.segments.length, 2);
  const selected = preview.segments.find((s) => s.text.includes(marker));
  assert.ok(selected && !selected.text.includes(withheld));
  const imported = await request("seller", sourcePath + "/material-import", {
    ...file,
    expected_sha256: preview.sha256,
    expected_source_revision: preview.source_revision,
    selected: [selected.index],
    title: "集成要求来函",
    url: "https://tender.example/r8-bridge",
    authorization_ref: "本机合成跨版本验收",
  });
  assert.deepEqual(imported.selected, [selected.index]);
  const search =
    "/api/commercial/spaces/" + fixture.space_id + "/signal-search?";
  const found = await request(
    "sa",
    search + new URLSearchParams({ kind: "procurement", industry: marker }),
  );
  assert.equal(found.total, 1);
  assert.equal(found.items[0].id, imported.signal_id);
  const hidden = await request(
    "sa",
    search + new URLSearchParams({ industry: withheld }),
  );
  assert.equal(hidden.total, 0);
  const account = await request("seller", "/api/commercial/accounts", {
    space_id: fixture.space_id,
    name: "接力测试用户",
    signal_ids: [imported.signal_id],
    idempotency_key: "r8-bridge-account",
  });
  const opp = await request("seller", "/api/commercial/opportunities", {
    space_id: fixture.space_id,
    account_id: account.id,
    signal_id: found.items[0].id,
    title: "接力测试集成项目",
    owner_id: fixture.participants.sales,
    next_action: "约定接口联测",
    reason: "授权来函对集成提出要求",
    idempotency_key: "r8-bridge-opportunity",
  });
  assert.equal(opp.signal_id, imported.signal_id);
  const briefPath =
    "/api/commercial/opportunities/" + opp.id + "/research-brief";
  const available = await request("seller", briefPath);
  assert.ok(!JSON.stringify(available).includes(withheld));
  const span = available.sources.find((s) => s.quote.includes(marker));
  assert.equal(span.revision_id, imported.revision_id);
  const draft = await request("seller", briefPath, {
    expected_revision: 0,
    idempotency_key: "cross-draft",
    title: "集成验证范围简报",
    claims: [
      {
        statement: "采购方需核对联测清单",
        signal_id: span.signal_id,
        revision_id: span.revision_id,
        span_id: span.span_id,
      },
      { statement: "现场设备批次仍需客户确认" },
    ],
  });
  const reviewed = await request("sa", briefPath + "/review", {
    expected_revision: draft.revision,
    decision: "approved",
    reason: "核实来函出处和待核项",
    idempotency_key: "cross-review",
  });
  assert.equal(reviewed.brief.data.status, "approved");
  assert.notEqual(reviewed.brief.data.review.by, reviewed.brief.data.author_id);
  const url = new URL("/commercial", web);
  url.search = new URLSearchParams({
    tab: "business",
    space: fixture.space_id,
    opportunityId: opp.id,
    section: "history",
    tool: "library",
  });
  await page.goto(url.href, { waitUntil: "networkidle2" });
  await signInFromForm(page, "sa", fixture.password);
  const summary = await page.waitForFunction(() =>
    Array.from(document.querySelectorAll("summary")).find(
      (el) => el.offsetHeight && el.textContent === "项目调研简报",
    ),
  );
  await summary.asElement().click();
  await summary.dispose();
  await page.waitForFunction(
    (t) =>
      Array.from(document.querySelectorAll("blockquote")).some((n) =>
        n.innerText.includes(t),
      ),
    {},
    marker,
  );
  const downloadDir = path.join(downloads, "cross-domain");
  await fs.mkdir(downloadDir, { recursive: true });
  const client = await page.createCDPSession();
  await client.send("Page.setDownloadBehavior", {
    behavior: "allow",
    downloadPath: downloadDir,
  });
  const captured = page.waitForResponse(
    (r) =>
      r.request().method() === "GET" &&
      new URL(r.url()).pathname === briefPath + "/export",
  );
  await click("下载已复核版本");
  const response = await captured;
  assert.equal(response.status(), 200);
  const text = (
    await downloaded(path.join(downloadDir, "项目调研简报.txt"))
  ).toString("utf8");
  assert.equal(text, await response.text());
  await client.detach();
  assert.ok(
    text.includes(marker) &&
      text.includes("https://tender.example/r8-bridge") &&
      text.includes("待核实　现场设备批次"),
  );
  assert.ok(!text.includes(withheld));
  assert.equal(
    await page.evaluate((s) => document.body.textContent.includes(s), withheld),
    false,
  );
  await page.evaluate(() => {
    const summary = Array.from(
      document.querySelectorAll("details[open] > summary"),
    ).find((el) => el.textContent === "项目调研简报" && el.offsetHeight);
    if (!summary) throw new Error("Reviewed brief is no longer open");
    summary.scrollIntoView({ block: "start", behavior: "instant" });
  });
  await save("source-to-brief");
  if (process.env.R8_SAMPLE_BRIEF) {
    await fs.copyFile(
      path.join(downloadDir, "项目调研简报.txt"),
      process.env.R8_SAMPLE_BRIEF,
    );
  }
  return {
    intake_format: preview.format,
    selected_segments: imported.selected,
    signal_id: imported.signal_id,
    matched_search_id: found.items[0].id,
    opportunity_signal_id: opp.signal_id,
    project: opp.id,
    imported_revision: imported.revision_id,
    citation_revision: span.revision_id,
    distinct_reviewer: true,
    brief_revision: reviewed.revision,
    download_http_status: response.status(),
    saved_file_matches_response: true,
    withheld_hits: hidden.total,
    withheld_absent_from_download_and_dom: true,
  };
}
