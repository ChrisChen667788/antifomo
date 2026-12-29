// Called by workbench_smoke.mjs --slides in an isolated project. Optional loopback model only.
import assert from "node:assert/strict";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { launch, open } from "../r26/session.mjs";

async function exercise(browser, out, engine, width, localTrial) {
  const narrow = width === 320;
  const { ctx, p, faults } = await open(browser, "editor", {
    tab: "business",
    tool: "library",
    project: "bid",
    width,
    height: narrow ? 760 : 1040,
    dark: narrow,
    touch: narrow,
  });
  const file = (name) => join(out, engine + "-" + width + "-" + name);
  const button = (name) => p.getByRole("button", { name, exact: true });
  p.setDefaultTimeout(15000);
  const errors = [];
  p.on("response", (res) => {
    if (res.url().includes("/review-lab/slides") && !res.ok())
      errors.push(res.status());
  });
  const capture = async (name, loc) => {
    await loc.evaluate((el) =>
      el.scrollIntoView({ block: "start", behavior: "instant" }),
    );
    await p.waitForTimeout(150);
    const overflow = await p.evaluate(
      () => document.documentElement.scrollWidth - innerWidth,
    );
    assert.ok(
      overflow <= 1,
      "horizontal overflow on " + name + ": " + overflow,
    );
    await loc.screenshot({ path: file(name + ".png"), animations: "disabled" });
  };
  try {
    await p.locator('summary[aria-label="查找商机工具"]').click();
    const input = p.getByRole("combobox", { name: "搜索商机工具" });
    await input.fill("PPTX");
    await input.press("Enter");
    await p.waitForURL((u) => u.searchParams.get("tool") === "slides");
    await button("试用门店案例").click();
    const studio = p.locator('input[accept=".pptx,.afslides"]').locator("..");
    if (localTrial) {
      const useModel = p.getByRole("checkbox", { name: /用服务端本地 AI/ });
      if (engine === "chromium" && !narrow) {
        await p
          .getByRole("textbox", { name: /这次给谁讲/ })
          .fill(
            "给连锁门店运营负责人做试点方案，说明服务台知识检索怎么从问题走到验收",
          );
        await p
          .getByRole("textbox", { name: "参考材料" })
          .fill(
            "门店员工要在三份手册里查退款规则，版本变动时容易答错。\n首轮建议在两家门店试用，只接入正式发布的制度。\n验收时逐条比对引用原文，记录错误原因和人工纠正结果。",
          );
        await p.getByRole("combobox", { name: "页数" }).selectOption("4");
        await capture("model-brief", studio);
        const [res] = await Promise.all([
          p.waitForResponse((r) => r.url().endsWith("/slides/plan"), {
            timeout: 95000,
          }),
          button("AI 生成初稿").click(),
        ]);
        assert.equal(res.status(), 200);
        const proposal = await res.json();
        assert.equal(proposal.engine, "ollama", proposal.message);
        assert.equal(proposal.deck.slides.length, 4);
        const thumbs = p
          .getByRole("group", { name: "页面缩略图" })
          .getByRole("button");
        await thumbs.nth(1).click();
        await capture("model-editor", studio);
        await button("检查与导出").click();
        await p.getByLabel(/包含演讲备注/).check();
        const [d] = await Promise.all([
          p.waitForEvent("download"),
          button("下载可编辑 PPTX").click(),
        ]);
        await d.saveAs(file("model.pptx"));
        console.log("Local trial", proposal.message);
        await button("新建文稿").click();
        await button("试用门店案例").click();
      }
      await useModel.uncheck();
    }
    await capture("brief", studio);
    await button("生成初稿").click();
    const editor = p.getByRole("region", { name: "逐页编辑" });
    await editor.waitFor();
    const strip = p
      .getByRole("group", { name: "页面缩略图" })
      .getByRole("button");
    assert.equal(await strip.count(), 5);
    await button("锁定").click();
    await strip.nth(1).click();
    await p
      .getByLabel("单页修改意见")
      .fill("标题改为门店答复要能追溯到现行制度");
    await button("只改本页").click();
    await button("采用全部修改").waitFor();
    await capture("review", studio);
    await button("采用全部修改").click();
    const title = p.getByRole("textbox", { name: "本页标题", exact: true });
    assert.equal(await title.inputValue(), "门店答复要能追溯到现行制度");
    await button("撤销").click();
    assert.notEqual(await title.inputValue(), "门店答复要能追溯到现行制度");
    await button("重做").click();
    await capture("edit", studio);
    async function download(name, ext) {
      const [d] = await Promise.all([
        p.waitForEvent("download"),
        button(name).click(),
      ]);
      assert.ok(d.suggestedFilename().endsWith(ext));
      const path = file("result" + ext);
      await d.saveAs(path);
      return path;
    }
    const copy = await download("保存工作稿", ".afslides");
    assert.equal(
      JSON.parse(readFileSync(copy, "utf8")).deck.slides[0].locked,
      true,
    );
    await button("检查与导出").click();
    const output = await download("下载可编辑 PPTX", ".pptx");
    assert.equal(readFileSync(output).subarray(0, 2).toString(), "PK");
    for (const [inputFile, api] of [
      [output, "import"],
      [copy, "resume"],
    ]) {
      await button("新建文稿").click();
      const [response] = await Promise.all([
        p.waitForResponse(
          (r) =>
            r.url().endsWith("/slides/" + api) &&
            r.request().method() === "POST",
        ),
        p.locator('input[accept=".pptx,.afslides"]').setInputFiles(inputFile),
      ]);
      assert.equal(response.status(), 200);
      await button("解锁").waitFor();
      assert.equal(await strip.count(), 5);
      assert.match(
        await strip.nth(1).getAttribute("aria-label"),
        /门店答复要能追溯到现行制度/,
      );
    }
    await button("English").last().click();
    await button("Check & export").waitFor();
    await capture("english", studio);
    assert.deepEqual(faults, []);
    assert.deepEqual(errors, []);
    return { engine, width, ok: true };
  } catch (e) {
    await p.screenshot({ path: file("error.png") }).catch(() => {});
    console.error(engine, width, errors, e.message.slice(0, 370));
    return { engine, width, ok: false };
  } finally {
    await ctx.close();
  }
}

export async function exerciseSlides(out, localTrial = false) {
  const results = [];
  for (const engine of ["chromium", "webkit"]) {
    const browser = await launch(engine);
    try {
      for (const width of [1440, 320]) {
        const r = await exercise(browser, out, engine, width, localTrial);
        results.push(r);
        writeFileSync(
          join(out, "results.json"),
          JSON.stringify(results, null, 2),
        );
        console.log(r);
      }
    } finally {
      await browser.close();
    }
  }
  assert.ok(results.every((r) => r.ok));
}
