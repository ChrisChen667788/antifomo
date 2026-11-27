// Three synthetic business routes through the actual browser and authenticated API.
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import puppeteer from 'puppeteer-core';
const seedFile = process.env.COMMERCIAL_E2E_SEED;
if (!seedFile) throw new Error('An isolated synthetic seed is required');
const seed = JSON.parse(await fs.readFile(seedFile, 'utf8'));
const base = process.env.COMMERCIAL_E2E_WEB ?? 'http://127.0.0.1:3010';
if (!['127.0.0.1', 'localhost'].includes(new URL(base).hostname)) throw new Error('Loopback only');
const browser = await puppeteer.launch({ executablePath: process.env.CHROME_PATH ?? '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: true });
const page = await browser.newPage();
await page.setViewport({ width: 1440, height: 1000 });
page.setDefaultTimeout(20000);
const errors = [], receipts = [];
page.on('pageerror', error => errors.push(String(error)));
const waitText = text => page.waitForFunction(value => document.body.innerText.includes(value), {}, text);
async function click(text) {
  await page.waitForFunction(value => [...document.querySelectorAll('button,summary')].some(e => e.textContent.trim() === value && !e.disabled && e.getClientRects().length), {}, text);
  await page.evaluate(value => [...document.querySelectorAll('button,summary')].find(e => e.textContent.trim() === value && !e.disabled && e.getClientRects().length).click(), text);
}
async function field(label, selector = 'input,textarea,select') {
  const handle = await page.evaluateHandle((label, selector) => [...document.querySelectorAll('label')].find(e => e.firstChild?.textContent.trim() === label)?.querySelector(selector), label, selector);
  assert(handle.asElement(), `Missing field ${label}`); return handle.asElement();
}
async function fill(label, value) { const el = await field(label); await el.click({ clickCount: 3 }); await el.press('Backspace'); await el.type(value); await el.dispose(); }
async function choose(label, value, byText = false) {
  if (byText) await page.waitForFunction((label, text) => { const select = [...document.querySelectorAll('label')].find(e => e.firstChild?.textContent.trim() === label)?.querySelector('select'); return select && [...select.options].some(o => o.textContent.trim() === text); }, {}, label, value);
  const el = await field(label, 'select');
  if (byText) value = await el.evaluate((select, text) => [...select.options].find(o => o.textContent.trim() === text)?.value, value);
  assert(value !== undefined, `Missing option for ${label}`); await el.select(value); await el.dispose();
}
async function postClick(button, suffix) {
  const receipt = page.waitForResponse(response => response.request().method() === 'POST' && new URL(response.url()).pathname.endsWith(suffix));
  await click(button); const response = await receipt;
  const body = await response.json(); assert(response.ok(), `${suffix}: ${response.status()} ${JSON.stringify(body)}`); return body;
}
async function fact(label, value, quotePrefix) {
  await page.evaluate(label => { const summary = [...document.querySelectorAll('summary')].find(e => e.textContent.startsWith(label + ' ·')); summary.parentElement.open = true; }, label);
  await choose(label + '判断', value);
  await page.waitForFunction(label => [...document.querySelectorAll('legend')].some(e => e.textContent === label + '的原文依据'), {}, label);
  await page.evaluate((label, quote) => {
    const legend = [...document.querySelectorAll('legend')].find(e => e.textContent === label + '的原文依据');
    const checkbox = [...legend.parentElement.querySelectorAll('label')].find(e => e.textContent.includes(quote))?.querySelector('input');
    if (!checkbox) throw new Error('Current evidence unavailable'); checkbox.click();
  }, label, quotePrefix);
}
try {
  await page.goto(base + '/commercial', { waitUntil: 'networkidle0' });
  await fill('账号', seed.username); await fill('密码', seed.password); await click('登录'); await waitText('当前权限：空间负责人');
  await click('情报雷达'); await click('来源与健康'); await click('登记来源');
  const suffix = Date.now().toString(36);
  await fill('来源名称', '合成案例来源 ' + suffix); await fill('入口网址', 'https://fixture.example/start');
  await fill('批准域名（每行一个完整主机名）', 'fixture.example'); await fill('授权或公开来源依据', '合成资料自有授权，仅软件测试');
  await choose('来源类型', 'company'); await choose('来源状态', 'active');
  await postClick('保存来源配置', '/sources'); await waitText('人工导入已授权原文'); await click('人工导入已授权原文');
  const cases = [
    { key: 'knowledge', label: 'AI知识问答', route: '检索增强问答', facts: [['业务痛点与价值已明确', 'yes'], ['数据质量与范围已就绪', 'yes'], ['数据使用已获授权', 'yes']], body: '业务依据：知识检索需要提效，已提供质量确认的制度样本并获得使用授权。' },
    { key: 'migration', label: '一次性ERP迁移', route: '流程、规则或迁移服务', facts: [['业务痛点与价值已明确', 'yes'], ['系统接口与实施条件已就绪', 'yes']], body: '业务依据：一次性ERP迁移价值明确，导出接口与实施条件已确认；无需以AI为前提。' },
    { key: 'analytics', label: '数据条件待补证', route: 'BI与数据治理', facts: [['业务痛点与价值已明确', 'yes'], ['数据质量与范围已就绪', 'no']], body: '业务依据：经营分析口径冲突造成返工，数据质量不足，供应商能力与授权范围尚待核实。' },
  ];
  for (const [i, item] of cases.entries()) {
    item.title = `${item.label} ${suffix}`;
    await fill('原文标题', item.title); await fill('原文网址', `https://fixture.example/${suffix}/${i}`);
    await fill('本次导入授权依据', '合成样本'); await fill('原文正文', `采购人：合成客户${i + 1}\n${item.body}\n此记录仅用于软件验收，不是真实客户需求或效果承诺。`);
    const imported = await postClick('导入原文', '/imports'); assert.equal(imported.captured, 1);
  }
  for (const [i, item] of cases.entries()) {
    await click('客户与商机'); await click('客户主体'); await click('新建客户主体');
    item.account = `合成客户${i + 1} ${suffix}`;
    await fill('主体名称', item.account);
    await page.waitForFunction(title => [...document.querySelectorAll('label')].some(e => e.textContent.trim() === title && e.querySelector('input[type=checkbox]')), {}, item.title);
    await page.evaluate(title => { const label = [...document.querySelectorAll('label')].find(e => e.textContent.trim() === title); label.querySelector('input').click(); }, item.title);
    await postClick('保存客户主体', '/accounts'); await click('商机'); await click('接受线索为商机');
    await choose('客户主体', item.account, true); await choose('触发信号', item.title, true);
    await fill('商机标题', item.title); await fill('接受线索的理由', '合成验收：确认业务触发，进入发现'); await fill('明确下一步动作', '负责人访谈核对价值、样本与约束');
    const opportunity = await postClick('确认接受线索', '/opportunities');
    await waitText('业务诊断与路线比较'); await fill('业务问题与目标', item.body); await fill('价值基线（未测量请说明）', '尚未实际测量；这是合成走查。');
    await choose('业务场景', item.key);
    for (const [label, value] of item.facts) await fact(label, value, item.body);
    const assessment = await postClick('保存诊断并比较路线', '/assessments');
    assert(assessment.result.routes.some(r => r.label === item.route)); await waitText(item.route);
    await postClick('将诊断整理为内部审阅草稿', '/drafts'); await waitText('诊断已整理为内部草稿');
    receipts.push({ scenario: item.label, route: assessment.result.recommended_route, opportunity_id: opportunity.id, priority: assessment.result.priority, source_refs_present: true, synthetic: true });
    if (i === 0) await page.screenshot({ path: path.join(path.dirname(seedFile), 'closed-loop-diagnosis.png'), fullPage: true });
    await click('今日工作'); await waitText('待补证');
  }
  await page.screenshot({ path: path.join(path.dirname(seedFile), 'closed-loop-today.png'), fullPage: true });
  await click('草稿与审阅'); await waitText('诊断内部审阅');
  await click('上下文与经验'); await waitText('经验');
  await click('退出登录'); await waitText('登录团队空间');
  assert.deepEqual(errors, []);
  const result = { status: 'passed', synthetic: true, scenarios: receipts, page_errors: errors, human_business_acceptance: false, external_memory_providers_called: false };
  await fs.writeFile(path.join(path.dirname(seedFile), 'closed-loop-result.json'), JSON.stringify(result, null, 2));
  console.log(JSON.stringify(result));
} catch (error) {
  await page.screenshot({ path: path.join(path.dirname(seedFile), 'closed-loop-failure.png'), fullPage: true });
  console.error(String(error)); console.error((await page.locator('body').waitHandle()).asElement() ? await page.evaluate(() => document.body.innerText.slice(-6000)) : ''); process.exitCode = 1;
} finally { await browser.close(); }
