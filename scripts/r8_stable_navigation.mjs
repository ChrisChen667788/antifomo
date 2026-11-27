import assert from "node:assert/strict";
import { signInFromForm } from "./r5_browser_signin.mjs";

// Verify the user can discover each domain from the stable home without a copied deep link.
export async function verifyStableNavigation({page, web, fixture, click}) {
  await page.goto(web + "/commercial", {waitUntil: "networkidle2"});
  assert.equal(new URL(page.url()).search, "");
  await signInFromForm(page, "seller", fixture.password);
  await page.waitForSelector('.commercial-shell[data-workbench="2.36.1"][data-commercial-milestone="2.46"]');
  async function expand(label) {
    const target = await page.waitForFunction((text) =>
      [...document.querySelectorAll("summary")].find(el => el.checkVisibility() && el.offsetHeight && el.textContent === text), {}, label);
    await target.asElement().click();
    await target.dispose();
  }
  await click("情报雷达");
  await click("信号检索");
  await page.waitForFunction(() => [...document.querySelectorAll("button")].some(
    el => el.offsetHeight && el.textContent === "应用检索条件",
  ));
  await click("来源与健康");
  await click("市公共资源交易公告（演练）", true);
  await expand("邮件与字幕取证");
  await page.waitForSelector('section[aria-label="逐段核准资料"] input[type=file]', {visible:true});
  await click("客户与商机");
  await click(fixture.opportunity_title, true);
  await click("售前与投标");
  await click("拜访准备与记录");
  await expand("议程与会后落实");
  await page.waitForSelector('section[aria-label="议程与会后落实"]', {visible:true});
  await click("空间管理");
  await click("产品与商机复盘");
  await page.waitForSelector('section[aria-label="需求取舍"]', {visible:true});
  await click("商机组合复盘");
  await page.waitForSelector('section[aria-label="商机组合复盘"]', {visible:true});
  return {
    entry: "/commercial",
    form_login_status: 200,
    workbench: "2.36.1",
    opportunities_from: "客户与商机 → 选取商机",
    visible_paths: [
      "情报雷达 → 信号检索 → 应用检索条件",
      "情报雷达 → 来源与健康 → 已授权栏目 → 邮件与字幕取证",
      "客户与商机 → 选取商机 → 售前与投标 → 拜访准备与记录 → 议程与会后落实",
      "空间管理 → 产品与商机复盘 → 产品需求取舍 / 商机组合复盘",
    ],
  };
}
