// Synthetic, isolated 2.12 browser acceptance. Never points at the user's account.
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import puppeteer from 'puppeteer-core';

const seedFile = process.env.COMMERCIAL_E2E_SEED;
if (!seedFile) throw new Error('COMMERCIAL_E2E_SEED must point to a synthetic bootstrap fixture');
const seed = JSON.parse(await fs.readFile(seedFile, 'utf8'));
const base = process.env.COMMERCIAL_E2E_WEB ?? 'http://127.0.0.1:3010';
if (!['localhost', '127.0.0.1'].includes(new URL(base).hostname)) throw new Error('Isolated loopback server required');
const browser = await puppeteer.launch({ executablePath: process.env.CHROME_PATH ?? '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: true });
const page = await browser.newPage();
await page.setViewport({ width: 1440, height: 1000 });
const failures = [];
page.on('pageerror', e => failures.push(String(e)));
const waitText = text => page.waitForFunction(value => document.body.innerText.includes(value), {}, text);
async function click(text) {
  await page.waitForFunction(value => [...document.querySelectorAll('button,summary')].some(e => e.textContent.trim() === value && !e.disabled), {}, text);
  await page.evaluate(value => [...document.querySelectorAll('button,summary')].find(e => e.textContent.trim() === value && !e.disabled).click(), text);
}
async function fill(label, value) {
  const handle = await page.evaluateHandle(label => [...document.querySelectorAll('label')].find(e => e.firstChild?.textContent.trim() === label)?.querySelector('input,textarea'), label);
  assert(handle.asElement(), `Field not found: ${label}`);
  await handle.asElement().click({ clickCount: 3 });
  await handle.asElement().press('Backspace');
  await handle.asElement().type(value);
  await handle.dispose();
}
try {
  await page.goto(`${base}/commercial`, { waitUntil: 'networkidle0' });
  await fill('账号', seed.username); await fill('密码', seed.password); await click('登录');
  await waitText('当前权限：空间负责人');
  await click('组织配置'); await waitText('尚未配置');
  await fill('组织名称', '合成AI与数字化团队');
  await click('保存组织配置'); await waitText('配置已保存为第 1 版');
  await click('草稿与审阅'); await click('新建草稿');
  await fill('草稿标题', '合成案例：知识检索业务诊断');
  await fill('决策问题', '如何减少业务人员检索已授权制度资料的耗时？');
  await fill('事实与出处', '合成资料：现有制度文档已具备访问授权；尚无真实客户结论。');
  await fill('待验证假设', '检索问答可能适用，需要验证问题集和数据质量。');
  await fill('待补资料与反例', '补充检索耗时基线；比较现有搜索改善方案。');
  await fill('建议下一步', '由方案负责人确认三条代表问题。');
  await click('保存草稿'); await waitText('请求审阅');
  await click('提交审阅'); await waitText('已提交当前版本的审阅请求');
  await click('阅读待审内容');
  await fill('审阅理由：合成案例：知识检索业务诊断', '合成验收：事实、假设与待补资料清晰，接受内部使用。');
  await click('接受'); await waitText('当前版本已接受');
  await fill('建议下一步', '由方案负责人确认五条代表问题，并补充权限边界。');
  await click('保存新版本'); await waitText('已失效 · 需要新版本审阅');
  assert.equal(await page.evaluate(() => [...Object.keys(localStorage), ...Object.keys(sessionStorage)].some(k => /commercial.*token|access_token/i.test(k))), false);
  const screenshot = path.join(path.dirname(seedFile), 'foundation-review.png');
  await page.screenshot({ path: screenshot, fullPage: true });
  await click('成员权限'); await waitText('空间成员');
  await click('运行状态'); await waitText('运行');
  await click('退出登录'); await waitText('登录团队空间');
  assert.equal(await page.evaluate(() => document.body.innerText.includes('合成案例：知识检索业务诊断')), false);
  assert.deepEqual(failures, []);
  const receipt = { status: 'passed', synthetic: true, checks: ['login', 'profile_revision', 'draft_create', 'review_accept', 'revision_invalidates_review', 'token_not_persisted', 'members', 'runs', 'logout_clears_data'], page_errors: failures, screenshot };
  await fs.writeFile(path.join(path.dirname(seedFile), 'foundation-result.json'), JSON.stringify(receipt, null, 2));
  console.log(JSON.stringify(receipt));
} finally { await browser.close(); }
