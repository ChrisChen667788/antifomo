import { launch, open, root } from "./session.mjs";
import assert from "node:assert/strict";
const b = await launch();
try {
  const { p } = await open(b, "admin", { project: "bid", tool: "bidroom" });
  const btn = (name) => p.getByRole("button", { name, exact: true });
  await btn("新建或换版").click();
  await p.locator("input[value=originals]").check();
  await p.fill('form input[maxlength="70"]', "R26 · 专项长标");
  await p.fill(
    "input[name=deadline]",
    new Date(Date.now() + 36 * 86400000).toISOString().slice(0, 10) + "T17:00",
  );
  await p.fill("input[name=title]", "园区智能运营平台 · 交付条件与技术要求");
  await p.fill("input[name=confirmation]", "核对本版原件 · 隔离合成演练");
  const docs = ["技术要求.docx", "服务验收.xlsx", "原厂授权.pdf"];
  await p.fill("[aria-label=原件导入] textarea", docs.join("\n"));
  await p
    .locator("input[type=file][multiple]")
    .setInputFiles(docs.map((f) => root + "/long/" + f));
  await btn("预览原件").click();
  await p.waitForSelector("[aria-label=原件覆盖范围]", { timeout: 16000 });
  console.log("detected", await p.locator("[aria-label=解析预览] li").count());
  const response = p.waitForResponse(
    (r) => r.url().endsWith("/bidroom") && r.request().method() === "POST",
    { timeout: 15000 },
  );
  await btn("建立核对清单").click();
  const receipt = await response;
  const lot = (await receipt.json()).books.find(
    (x) => x.lot === "R26 · 专项长标",
  );
  assert.equal(receipt.status(), 200);
  assert.equal(lot.rows.length, 80);
  assert.equal(lot.coverage.complete, true);
} finally {
  await b.close();
}
