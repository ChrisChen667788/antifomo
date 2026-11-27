// Local browser contract for the commercial design revision. Run from the repo root.
import assert from 'node:assert/strict';
import {mkdir, readFile, writeFile} from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import puppeteer from 'puppeteer-core';

const url = new URL(process.env.R5_PREVIEW_URL ?? 'http://127.0.0.1:3048/commercial/preview/r5');
assert(['localhost','127.0.0.1'].includes(url.hostname));
const evidence = path.resolve('docs/r5/ui');
const delivery = path.resolve(process.env.R5_GALLERY_DIR ?? evidence);
const names = {inbox:'跟进事项', coach:'销售拜访准备', bid:'投标策略', delivery:'交付与验收', service:'服务与复盘'};
const receipt = {url:url.href, started:new Date().toISOString(), synthetic:true, headless:true, physical_mouse:false, excluded:['微信 / 公众号'], checks:[], captures:[], page_errors:[], external_or_api:[], console_errors:[]};
await mkdir(evidence,{recursive:true}); await mkdir(delivery,{recursive:true});
const browser = await puppeteer.launch({executablePath:process.env.CHROME_PATH ?? '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true});
const page = await browser.newPage(); page.setDefaultTimeout(6000);
page.on('pageerror',e=>receipt.page_errors.push(String(e)));
page.on('console',msg=>{if(msg.type()==='error') receipt.console_errors.push(msg.text())});
await page.setRequestInterception(true);
page.on('request',req=>{
  const u=new URL(req.url());
  if(['data:','blob:'].includes(u.protocol)||(u.origin===url.origin&&!/^\/api(?:\/|$)/.test(u.pathname))) void req.continue();
  else {receipt.external_or_api.push(req.url()); void req.abort()}
});
const check=(name)=>receipt.checks.push(name);
async function click(label,selector='button') {
  const item=await page.waitForFunction((label,selector)=>[...document.querySelectorAll(selector)].find(el=>(el.textContent.trim()===label||el.querySelector('span')?.textContent===label)&&el.getClientRects().length&&!el.disabled),{},label,selector);
  await item.asElement().click(); await item.dispose();
}
async function show(tab){
  if(tab==='inbox') return click('今日推进','.r4-sidebar nav button');
  await click('商机作战室','.r4-sidebar nav button');
  await click(tab==='coach'?'新人作战手册':names[tab],'.r4-deal-tabs button');
}
async function capture(tab,theme,mobile=false){
  await page.evaluate(async()=>{await document.fonts.ready;window.scrollTo(0,0)});
  await page.waitForFunction(theme=>document.documentElement.dataset.afTheme===theme,{},theme);
  const geometry=await page.evaluate(()=>({width:innerWidth,scroll:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight}));
  assert(geometry.scroll<=geometry.width+1,JSON.stringify(geometry));
  const name=`r5-${mobile?'mobile':'desktop'}-${theme}-${tab}.png`;
  await page.screenshot({path:path.join(evidence,name),fullPage:tab!=='inbox'});
  receipt.captures.push({name,tab,theme,mobile,...geometry});
}
async function themeCheck(theme){
  const colors=await page.evaluate(()=>{
    const luminance=color=>{
      const rgb=color.match(/[\d.]+/g).slice(0,3).map(v=>Number(v)/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4);
      return .2126*rgb[0]+.7152*rgb[1]+.0722*rgb[2];
    };
    return ['.r5-task strong','.r5-context dt','.r5-context .primary'].map(selector=>{
      const el=document.querySelector(selector),fg=getComputedStyle(el).color; let node=el,bg;
      while(node){bg=getComputedStyle(node).backgroundColor;if(bg!=='rgba(0, 0, 0, 0)'&&bg!=='transparent')break; node=node.parentElement}
      const a=luminance(fg),b=luminance(bg);return {selector,fg,bg,contrast:(Math.max(a,b)+.05)/(Math.min(a,b)+.05)};
    });
  });
  for(const sample of colors) assert(sample.contrast>=4.5,JSON.stringify(sample));
  receipt[theme+'_contrast']=colors;
}
async function gallery(){
  const images=[];
  for(const shot of receipt.captures){const buffer=await readFile(path.join(evidence,shot.name));images.push({...shot,src:'data:image/png;base64,'+buffer.toString('base64')});}
  const body=`<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Anti-FOMO 工作台设计图册</title><style>:root{color-scheme:light dark;--paper:light-dark(#f3f7ff,#0d121b);--ink:light-dark(#182940,#eef5ff);--border:light-dark(#cfdaec,#344256);--panel:light-dark(#fff,#151d29);--accent:light-dark(#205cc3,#97bfff)}*{box-sizing:border-box}body{margin:auto;max-width:1450px;background:var(--paper);color:var(--ink);font:15px/1.6 system-ui,sans-serif;padding:22px}h1{font-size:24px;margin:0}p{font-size:13px}button,select{padding:8px 12px;border:1px solid var(--border);border-radius:5px;color:var(--ink);background:var(--panel);font:inherit}button{cursor:pointer}button[aria-pressed=true]{color:var(--accent);border-color:var(--accent)}nav,.controls{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0}h2{font-size:17px;margin:17px 0 8px}img{display:block;max-width:100%;width:100%;height:auto}img.mobile{max-width:390px;margin:auto}#zoom{display:block;width:100%;padding:0;overflow:hidden;cursor:zoom-in}dialog{width:98vw;max-width:98vw;height:94vh;max-height:94vh;padding:12px;overflow:auto;background:var(--paper);border:1px solid var(--border)}dialog button{position:sticky;top:0;float:right}dialog img{width:auto;max-width:none;margin:auto}dialog::backdrop{background:#0009}</style><header><h1>Anti-FOMO 商业工作台</h1><p>R5 · 合成项目 · 2026-11-18 · 实际浏览器截图。点击截图可按原尺寸阅读。</p></header><div class="controls"><label>截图主题 <select id="theme"><option value="auto">跟随系统</option><option value="light">蓝白</option><option value="dark">夜间黑</option></select></label><label>设备 <select id="device"><option value="desktop">桌面</option><option value="mobile">手机</option></select></label></div><nav></nav><h2></h2><button id="zoom" aria-label="查看原尺寸截图"><img id="picture" alt=""></button><dialog><button id="close">关闭原图</button><img id="large" alt=""></dialog><script>const shots=${JSON.stringify(images)},titles=${JSON.stringify(names)};const q=sel=>document.querySelector(sel),media=matchMedia('(prefers-color-scheme: dark)');let current='inbox';function draw(){let pref=q('#theme').value,theme=pref==='auto'?(media.matches?'dark':'light'):pref,mobile=q('#device').value==='mobile',allowed=shots.filter(x=>x.theme===theme&&x.mobile===mobile);if(!allowed.some(x=>x.tab===current))current='inbox';const shot=allowed.find(x=>x.tab===current);q('nav').replaceChildren(...allowed.map(x=>{const b=document.createElement('button');b.textContent=titles[x.tab];b.setAttribute('aria-pressed',String(current===x.tab));b.onclick=()=>{current=x.tab;draw()};return b}));q('h2').textContent=titles[current]+' · '+(theme==='dark'?'夜间黑':'蓝白');q('#picture').src=shot.src;q('#picture').alt=q('h2').textContent;q('#picture').className=mobile?'mobile':''}q('#theme').onchange=q('#device').onchange=draw;media.onchange=draw;q('#zoom').onclick=()=>{q('#large').src=q('#picture').src;q('#large').alt=q('#picture').alt;q('dialog').showModal()};q('#close').onclick=()=>q('dialog').close();draw();</script></html>`;
  const file=path.join(delivery,'Anti-FOMO_R5_日夜设计图册.html');await writeFile(file,body);
  const preview=await browser.newPage();await preview.goto(pathToFileURL(file).href);await preview.select('#theme','dark');await preview.click('nav button:last-child');await preview.click('#zoom');assert(await preview.$eval('dialog',d=>d.open));await preview.waitForFunction(()=>document.querySelector('#large').naturalWidth>0);await preview.keyboard.press('Escape');await preview.select('#device','mobile');await preview.waitForFunction(()=>document.querySelector('#picture').naturalWidth===390);await preview.close();check('离线图册日夜选择、手机图与原图弹窗');
}
try {
  await page.setViewport({width:1440,height:1000,deviceScaleFactor:1});
  await page.emulateMediaFeatures([{name:'prefers-color-scheme',value:'light'}]);
  const res=await page.goto(url.href,{waitUntil:'networkidle0'});assert.equal(res.status(),200);
  await page.waitForSelector('.r5-inbox');await page.addStyleTag({content:'nextjs-portal{display:none!important}'});
  for(const theme of ['light','dark']){
    await page.emulateMediaFeatures([{name:'prefers-color-scheme',value:theme}]);
    await page.setViewport({width:1440,height:1000,deviceScaleFactor:1});
    for(const tab of Object.keys(names)){await show(tab);await capture(tab,theme);if(tab==='inbox') await themeCheck(theme)}
    await page.setViewport({width:390,height:844,deviceScaleFactor:1});await show('inbox');await capture('inbox',theme,true);
  }
  check('同一会话切换系统外观，五个桌面页面与手机首屏在两种配色下均无整页水平溢出');check('两种主题下选中任务标题、详情字段名、主按钮三组文字对比度均达到4.5:1');
  await page.setViewport({width:1440,height:1000,deviceScaleFactor:1});await show('inbox');
  await click('分给我的','.r5-inbox button');assert.equal(await page.$$eval('.r5-task',n=>n.length),1);assert.match(await page.$eval('.r5-context h2',e=>e.textContent),/需求会/);
  await click('待指派','.r5-inbox button');assert.equal(await page.$$eval('.r5-task',n=>n.length),1);assert.match(await page.$eval('.r5-context h2',e=>e.textContent),/试点/);
  await click('全部','.r5-inbox button');await click('核对采购更正和资格附件','.r5-task strong');assert.match(await page.$eval('.r5-context h2',e=>e.textContent),/采购/);check('按负责人筛选及选中任务同步详情');
  await page.click('.r5-task[data-selected=true] input');await click('已完成','.r5-inbox button');assert.equal(await page.$$eval('.r5-task',n=>n.length),1);assert.match(await page.$eval('.r5-context',e=>e.innerText),/核对采购更正和资格附件/);check('完成一条任务后在已完成视图回读');
  await show('coach');await page.click('.r5-visit-log summary');
  assert(await page.$eval('.r5-visit-log form button',e=>e.disabled));
  await page.type('.r5-visit-log textarea','服务负责人会提供一份脱敏样本。'); await page.type('.r5-visit-log input:not([type=date])','确认试点样本的授权人');await page.select('.r5-visit-log select','周宁');await page.click('.r5-visit-log form button');
  await show('inbox');const selector='.r5-task button';const handle=await page.waitForFunction(sel=>[...document.querySelectorAll(sel)].find(e=>e.textContent.includes('确认试点样本的授权人')),{},selector);await handle.asElement().click();await handle.dispose();assert.match(await page.$eval('.r5-context',e=>e.innerText),/服务负责人会提供一份脱敏样本/);await show('service');await show('coach');assert.match(await page.$eval('.r5-visit-log ol',e=>e.innerText),/确认试点样本的授权人/);check('拜访提交形成带负责人和客户答复的跟进记录，导航后可重读');
  await click('机会雷达','.r4-sidebar nav button');await click('政策','.r4-signal-list button');assert.match(await page.$eval('.r4-signal-detail',e=>e.innerText),/尚未确认适用客户/);assert(await page.$eval('.r4-signal-detail .primary',e=>e.disabled));check('未关联客户的政策保留待确认且禁用商机跳转');
  assert.deepEqual(receipt.page_errors,[]);assert.deepEqual(receipt.external_or_api,[]);assert.deepEqual(receipt.console_errors,[]);check('业务API、外部网络请求、浏览器异常及控制台错误均为零');
  await gallery();receipt.status='passed';
} catch(e){receipt.status='failed';receipt.error=String(e.stack??e);process.exitCode=1;console.error(receipt.error)} finally {
  receipt.finished=new Date().toISOString();await writeFile(path.join(evidence,'r5-ui-check.json'),JSON.stringify(receipt,null,2)+'\n');await browser.close();console.log(receipt.status,receipt.checks.length,receipt.captures.length);
}
