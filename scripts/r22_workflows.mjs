// Run inside the isolated migrated R21 demonstration with --project-team.
import assert from "node:assert/strict";
export async function workflows({ page, choose, see, report }) {
  const go = async (tool, check, name) => {
    await page.select(".r22-switch select", tool);
    await page.waitForFunction(
      (key) => document.querySelector(".r22-switch select")?.value === key,
      {},
      tool,
    );
    await see("r22-" + name, check);
  };
  await go("dealroom", "Identify a business sponsor", "deal");
  await go("bidroom", "Capture one lot for review", "lot");
  await go("fulfilment", "No pinned contract", "service");
  await go("practice", "Your recommendation", "coach");
  const text = await page.$eval(
    ".r21-page blockquote",
    (el) => el.innerText.trim().slice(0, 64).split("\n")[0],
  );
  assert(text.length >= 4);
  const input = async (name, val) => {
    await page.focus('.r21-page textarea[name="' + name + '"]');
    await page.keyboard.sendCharacter(val);
  };
  await page.select('.r21-page select[name="decision"]', "retire");
  await input("quote", text);
  await input(
    "rationale",
    "Assume the customer has already accepted the deal.",
  );
  await choose("Submit decision");
  await see("r22-rewrite", "Revise your decision");
  await page.select('.r21-page select[name="decision"]', "verify");
  await input("quote", text);
  await input(
    "rationale",
    "Ask the customer lead for a decision date and confirm the acceptance test.",
  );
  await choose("Submit decision");
  await see("r22-waiting", "Awaiting review");
  await choose("My worklist");
  await see("r22-queue", "Coaching on this page");
  await choose("Pin");
  await see("r22-pin", "Pinned");
  await choose("Reset");
  await page.waitForFunction(() => !document.body.innerText.includes("Pinned"));
  await choose("Open coaching");
  await page.waitForSelector(".r22-switch select");
  await choose("简体中文");
  await page.setViewport({ width: 390, height: 844 });
  await page.emulateMediaFeatures([
    { name: "prefers-color-scheme", value: "dark" },
  ]);
  await see("r22-coach-mobile", "待负责人复核");
  await go("dealroom", "先找到支持项目的业务发起人", "deal-mobile");
  await go("bidroom", "按标包录入核对材料", "lot-mobile");
  await go("fulfilment", "未绑定合同", "service-mobile");
  await page.emulateMediaFeatures([
    { name: "prefers-color-scheme", value: "light" },
  ]);
  await page.setViewport({ width: 1440, height: 990 });
  await choose("English");
  await page.waitForSelector(".r21-root[lang=en]");
  await go("work", "Project guide", "return");
  report.r22 = {
    correction: true,
    queued: true,
    pinAndResume: true,
    localOnly: true,
  };
}
