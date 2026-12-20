// node docs/r21/release/check-gallery.mjs output/r21/Anti-FOMO-2.252.2.html
import fs from 'node:fs/promises';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import puppeteer from 'puppeteer-core';

const url=pathToFileURL(process.argv[2]);
const browser=await puppeteer.launch({headless:true,executablePath:process.env.CHROME_PATH??"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",args:["--disable-background-networking","--disable-sync","--disable-extensions","--no-first-run"]});
const runs=[];
try{
 for(const [width,height,scheme] of [[1440,990,"light"],[390,844,"dark"]]){
  const p=await browser.newPage();
  const invalid=[],errors=[];
  await p.setRequestInterception(true);
  p.on("request",r=>{if(r.url()===url.href||r.url().startsWith("data:"))void r.continue();else{invalid.push("unexpected_request");void r.abort()}});
  p.on("pageerror",e=>errors.push(e.name));
  await p.setViewport({width,height});
  await p.emulateMediaFeatures([{name:"prefers-color-scheme",value:scheme}]);
  await p.goto(url.href,{waitUntil:"load"});
  for(let k=0;k<18;k++){
    for(const language of ["zh-CN","en"]){
     assert.equal(language,await p.evaluate(()=>document.documentElement.lang));
     const result=await p.evaluate(async()=>{
       const img=document.querySelector("#capture");
       await img.decode();
       return [document.querySelector("#picker").selectedIndex,img.naturalWidth,img.naturalHeight,document.documentElement.scrollWidth,document.querySelector("#title").innerText.length];
     });
     assert.deepEqual(result.slice(0,3),[k,...(k===17?[390,844]:[1440,990])]);
     assert(result[3]<=width&&result[4]>0);
     await p.click("#open");
     await p.$eval("#full",img=>img.decode());
     assert(await p.$("dialog[open]"));
     await p.keyboard.press("Escape");
     await p.waitForSelector("dialog[open]",{hidden:true});
     await p.click("#locale");
    }
    await p.click("#next");
  }
  assert.deepEqual(invalid,[]);assert.deepEqual(errors,[]);
  assert.equal(0,await p.$eval("#picker",n=>n.selectedIndex));
  runs.push({width,height,scheme,screens:18,languages:2,open_close:36,requests_outside_page:0,errors:0});
  await p.close();
 }
}finally{await browser.close()}
console.log(JSON.stringify({html_sha256:createHash("sha256").update(await fs.readFile(url)).digest("hex"),runs},null,2));
