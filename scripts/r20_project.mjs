// Isolated browser check. Run with --joint-discovery --project-nav.
import assert from "node:assert/strict";

export async function review({ open, snap, report }) {
  const page = await open("business", "sa", "competitors");
  const selector = '[aria-label="查找商机工具"]';
  const query = '[aria-label="搜索商机工具"]';
  const hotkey = async () => {
    await page.keyboard.down("Alt");
    await page.keyboard.press("KeyK");
    await page.keyboard.up("Alt");
    await page.waitForSelector(query, { visible: true });
  };
  await page.waitForSelector(selector, { visible: true });
  const original = new URL(page.url()).searchParams;
  await page.click(selector);
  await page.waitForSelector(query, { visible: true });
  assert.equal(
    await page.$$eval(
      "dialog[aria-label=切换商机工具] [role=option]",
      (list) => list.length,
    ),
    17,
  );
  await snap(page, "finder", "共 17 项");
  await page.keyboard.type("售前申请");
  await page.waitForFunction(
    () =>
      document.querySelectorAll("dialog[aria-label=切换商机工具] [role=option]")
        .length === 1,
  );
  await page.keyboard.press("Enter");
  await page.waitForSelector('[aria-label="销售与售前联访"]');
  const target = new URL(page.url()).searchParams;
  assert.equal(target.get("opportunityId"), original.get("opportunityId"));
  assert.equal(target.get("tool"), "meetings");
  assert.equal(target.get("section"), "presales");
  await snap(page, "meeting", "打开联访");
  await page.emulateMediaFeatures([
    { name: "prefers-color-scheme", value: "dark" },
  ]);
  await hotkey();
  await page.keyboard.type("投标");
  await page.keyboard.press("ArrowDown");
  await snap(page, "finder-dark", "投标决策");
  await page.keyboard.press("Escape");
  await page.waitForFunction(
    () => document.activeElement?.getAttribute("aria-label") === "查找商机工具",
  );
  await page.setViewport({ width: 390, height: 844 });
  await page.waitForSelector('[aria-label="选择商机分区"]', { visible: true });
  await snap(page, "meeting-mobile", "打开联访");
  await page.click(selector);
  await page.waitForSelector(query, { visible: true });
  await page.keyboard.type("SLA");
  await snap(page, "finder-mobile", "工单与回访");
  await page.keyboard.press("Enter");
  await page.waitForFunction(
    () => new URL(location.href).searchParams.get("tool") === "service",
  );
  const next = new URL(page.url()).searchParams;
  assert.equal(next.get("section"), "delivery");
  assert.equal(next.get("opportunityId"), original.get("opportunityId"));
  report.project = {
    synthetic: true,
    tools: 17,
    focus_restored: true,
    retained_project: true,
    searches: ["售前申请", "投标", "SLA"],
  };
}
