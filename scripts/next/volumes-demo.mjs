// Isolated R26 fixtures only. No route interception, external files, or customer data.
import assert from "node:assert/strict";
import { createHash, randomUUID } from "node:crypto";

// Small text-layer PDF for the actual page extractor, one clause per physical page.
export function volumePdf(clauses) {
  const pages = clauses.map((_, n) => 5 + n * 2);
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    `<< /Type /Pages /Count ${pages.length} /Kids [${pages.map((n) => n + " 0 R").join(" ")}] >>`,
    "<< /Type /Font /Subtype /Type0 /BaseFont /STSong-Light /Encoding /Identity-H /DescendantFonts [4 0 R] >>",
    "<< /Type /Font /Subtype /CIDFontType0 /BaseFont /STSong-Light /CIDSystemInfo << /Registry (Adobe) /Ordering (GB1) /Supplement 4 >> >>",
  ];
  for (const [i, line] of clauses.entries()) {
    const hex = Buffer.from(line, "utf16le").swap16().toString("hex");
    const text = `BT /F1 11 Tf 40 700 Td <${hex}> Tj ET\n`;
    objects.push(
      `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents ${pages[i] + 1} 0 R >>`,
      `<< /Length ${text.length} >>\nstream\n${text}endstream`,
    );
  }
  let pdf = "%PDF-1.5\n",
    offsets = "0000000000 65535 f \n";
  for (const [i, obj] of objects.entries()) {
    offsets += String(pdf.length).padStart(10, "0") + " 00000 n \n";
    pdf += `${i + 1} 0 obj\n${obj}\nendobj\n`;
  }
  pdf += `xref\n0 ${objects.length + 1}\n${offsets}trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${pdf.length}\n%%EOF\n`;
  return Buffer.from(pdf, "ascii");
}

const books = [
  {
    lot: "02",
    title: "园区内网部署与交付验收",
    clauses: [
      "知识库与推理服务必须在园区内网独立部署。",
      "应提供管理员培训计划及签到记录。",
      "须提供原厂授权书，范围应覆盖本标包。",
      "数据迁移后应按业务部门逐项确认。",
      "应在园区断网条件下完成应急演练。",
      "质保期自上线验收之日起计算。",
    ],
  },
  {
    lot: "01",
    title: "投标资格与商务条款",
    clauses: [
      "投标人须提供有效的资质证明。",
      "报价应列出软件许可与实施费用。",
      "付款节点与验收记录应逐项对应。",
    ],
  },
];

async function setup(p) {
  const { fixture, api } = await import("../r26/session.mjs");
  const endpoint =
    api + "/api/commercial/opportunities/" + fixture.projects.bid + "/bidroom";
  async function login(role) {
    const res = await p.request.post(api + "/api/commercial/auth/login", {
      data: fixture[role],
    });
    assert.equal(res.status(), 200);
    const headers = {
      Authorization: "Bearer " + (await res.json()).access_token,
    };
    const me = await p.request.get(api + "/api/me", { headers });
    assert.equal(me.status(), 200);
    return { headers, id: (await me.json()).user_id };
  }
  const manager = await login("manager"),
    editor = await login("editor"),
    admin = await login("admin"),
    delivery = await login("delivery");
  const board = await (
    await p.request.get(endpoint, { headers: manager.headers })
  ).json();
  assert(board.roles.includes("manager"));
  async function read(user) {
    const res = await p.request.get(endpoint + "/volumes", {
      headers: user.headers,
    });
    assert.equal(res.status(), 200);
    return res.json();
  }
  let desk = await read(manager);
  async function send(action, payload, user = manager) {
    const res = await p.request.post(endpoint + "/volumes", {
      headers: user.headers,
      data: {
        action,
        ...payload,
        basis: desk.basis,
        expected_revision: desk.revision,
        idempotency_key: randomUUID(),
      },
    });
    assert.equal(
      res.status(),
      200,
      `volume demo ${action}, HTTP ${res.status()}`,
    );
    desk = await res.json();
  }
  const at = (days) =>
    new Date(Date.parse(board.as_of) + days * 86400000).toISOString();
  for (const book of books) {
    const { lot, title, clauses } = book;
    const pdf = volumePdf(clauses);
    const digest = createHash("sha256").update(pdf).digest("hex");
    let vol = desk.volumes.find((v) => v.lot === lot);
    if (!vol) {
      await send("register", {
        lot,
        title,
        total: clauses.length,
        parts: [
          { name: title + ".pdf", start: 1, end: clauses.length, digest },
        ],
        bidder: "澄江数智",
        issuer: "启明软件",
        product: "园区智能运营平台",
        delegated: true,
        deadline: at(9),
        opening: at(10),
        performance: at(75),
      });
      vol = desk.volumes.find((v) => v.lot === lot);
    }
    const volume = vol.id;
    const current = () => desk.volumes.find((v) => v.id === volume);
    if (!vol.rows.length)
      await send("parse", {
        volume,
        part: 1,
        digest,
        content: pdf.toString("base64"),
      });
    assert.deepEqual(
      current().rows.map((r) => r.text),
      clauses,
    );
    if (!current().spans.length)
      await send("assign", {
        volume,
        start: 1,
        end: clauses.length,
        owner: editor.id,
      });
    if (lot !== "02") continue;
    for (const [index, note] of [
      "按园区安全域划分应用与推理节点，演练期间物理断开外网。",
      "安排三场管理员培训，每场结束后由园区运维负责人确认签到记录。",
    ].entries()) {
      const row = current().rows[index];
      if (!row.response)
        await send("respond", { volume, ref: row.ref, note }, editor);
      if (!index && !row.review)
        await send("review", {
          volume,
          ref: row.ref,
          approve: true,
          reason: "部署拓扑及离线演练清单已确认。",
        });
    }
  }
  if (!desk.lot_access.restricted) {
    await send("lot_access", {
      reason: "按商务、技术和交付分工限制查阅范围。",
      grants: [
        [admin, ["02"], 8],
        [editor, ["01", "02"], 9],
        [delivery, ["02"], 6],
      ].map(([person, lots, days]) => ({
        user_id: person.id,
        lots,
        expires: at(days),
      })),
    });
  }
  assert.deepEqual(
    (await read(admin)).volumes.map((v) => v.lot),
    ["02"],
  );
  assert.equal((await read(editor)).volumes.length, 2);
}

export async function lotDemo(p, engine) {
  await setup(p);
  const panel = p.getByRole("region", { name: "长卷与证明", exact: true });
  const toggle = panel.getByRole("button", { name: "长卷与证明", exact: true });
  const [response] = await Promise.all([
    p.waitForResponse(
      (r) =>
        r.request().method() === "GET" && r.url().endsWith("/bidroom/volumes"),
    ),
    toggle.click(),
  ]);
  assert.equal(response.status(), 200);
  const state = await response.json();
  assert.equal(state.volumes.length, 2);
  assert.equal(state.lot_access.grants.filter((g) => g.active).length, 3);
  const focus = state.volumes.find((v) => v.lot === "02");
  assert.equal(focus.counts.reviewed, 1);
  await panel.getByLabel("在办长卷").selectOption(focus.id);
  const frame = async (name) => {
    await panel.evaluate((el) => {
      el.scrollIntoView({ block: "start" });
      window.scrollBy(0, -78);
    });
    await p.evaluate(() => document.fonts.ready);
    await p.screenshot({
      path: engine + "-lot-" + name + ".png",
      animations: "disabled",
    });
  };
  await panel
    .getByText("园区内网部署与交付验收.pdf", { exact: false })
    .first()
    .waitFor();
  await frame("review");
  await panel.getByRole("button", { name: "标包授权", exact: true }).click();
  await panel.getByRole("heading", { name: "按标包限制访问" }).waitFor();
  assert.equal(await panel.locator('input[type="datetime-local"]').count(), 3);
  await frame("access");
  return {
    volumes: state.volumes.length,
    pages: state.volumes.reduce((n, v) => n + v.rows.length, 0),
    grantees: 3,
    limitedSalesLots: 1,
  };
}
