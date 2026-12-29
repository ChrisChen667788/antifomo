import type { Slide, SlideDeck, SlideTheme } from "./slides-types";

import { craftFits } from "./slides-design-fit";

export const themes: [SlideTheme, string, string, string][] = [
  ["azure", "蓝白", "Azure", "#185ADB"],
  ["jade", "松石", "Jade", "#087765"],
  ["midnight", "深夜", "Midnight", "#14283F"],
];

export function studioExample(en: boolean) {
  return en
    ? {
        prompt:
          "Prepare a store knowledge pilot proposal for the operations lead",
        material:
          "Staff check three manuals to find the current refund policy.\nStart with two stores and approved policies only.\nReview the quoted paragraph with the store manager. Record errors and corrections before expansion.",
      }
    : {
        prompt: "给运营负责人做一份门店知识检索试点方案",
        material:
          "门店员工需要在三份手册里查退款规则，版本变化时容易答错。\n首轮建议只在两家门店试用，只接入已发布的制度。\n验收时由店长逐条核对原文，记录错答原因和纠正结果。",
      };
}
export function samplePage(en: boolean): Slide {
  return {
    layout: "flow",
    title: en ? "Can staff verify the answer?" : "一条退款答复，如何验到原文？",
    body: en
      ? ["Ask a store question", "Locate the policy", "Check the exact clause"]
      : ["门店提出问题", "定位现行制度", "店长核对原文"],
    source: en ? "Pilot proposal · sample" : "演示样本 · 试点建议",
    notes: "",
    locked: false,
    image: "",
  };
}

export function changedSlides(original: SlideDeck, proposed: SlideDeck) {
  return proposed.slides.flatMap((page, i) =>
    original.theme !== proposed.theme ||
    !original.slides[i] ||
    (Object.keys({ ...original.slides[i], ...page }) as (keyof Slide)[]).some(
      (key) =>
        key === "body" || key === "chart"
          ? JSON.stringify(page[key]) !==
            JSON.stringify(original.slides[i][key])
          : page[key] !== original.slides[i][key],
    )
      ? [i]
      : [],
  );
}

export function reviewSlides(deck: SlideDeck, en: boolean) {
  return deck.slides.flatMap((page, index) => {
    const text = [page.title, ...page.body].join(" ");
    const issues: string[] = [];
    if (!page.title.trim()) issues.push(en ? "Add a title" : "缺少标题");
    if (
      !page.body.some((s) => s.trim()) &&
      !page.image &&
      !page.chart &&
      page.layout !== "cover"
    )
      issues.push(en ? "No supporting content" : "缺少正文或配图");
    if (!craftFits(page))
      issues.push(
        en
          ? "Too dense for this layout. Export will use key points."
          : "当前版式容量不足，导出将改用要点排版",
      );
    if (page.chart && !page.chart.unit)
      issues.push(en ? "Confirm the chart unit" : "图表未标单位，请确认口径");
    if (page.chart && !page.body.some((x) => x.trim()))
      issues.push(
        en ? "Add an interpretation for the chart" : "请补充读图结论或适用条件",
      );
    if ((page.chart || /[0-9０-９]/.test(text)) && !page.source.trim())
      issues.push(en ? "Check figures and cite the source" : "数字缺少出处");
    if (
      /待确认|待补|待核|尚未|未验证|需核实|\b(?:TBD|unverified|unconfirmed)\b/i.test(
        text,
      )
    )
      issues.push(en ? "Resolve open questions" : "有待核实内容");
    if (/保证|确保|承诺|无条件|\b(?:guarantee|commit(?:ment)?)\b/i.test(text))
      issues.push(en ? "Review customer commitments" : "复核对客承诺");
    if (
      page.title.length > 48 ||
      page.body.some((s) => s.length > 80) ||
      page.body.join("").length > (page.image ? 175 : 330)
    )
      issues.push(en ? "Check line wrapping" : "字多，检查换行");
    return issues.length ? [{ index, issues }] : [];
  });
}

export function filename(title: string) {
  return (
    title
      .replace(/[\\/:*?"<>|\p{Cc}\p{Cf}]/gu, " ")
      .trim()
      .slice(0, 80) || "Anti-FOMO"
  );
}

export function downloadFile(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 60000);
}

export function fileBytes(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1]);
    reader.onabort = reader.onerror = () => reject(new Error("read"));
    reader.readAsDataURL(file);
  });
}
