import { isCraftLayout, type Slide } from "./slides-types";
import recipes from "./slides-scenes.json";

type Frame = { slide: Slide; index: number; total: number };

const pad = (n: number) => String(n).padStart(2, "0");
function splitPanel(line: string) {
  const chars = Array.from(line),
    n = chars.length;
  if (n < 36 || n > 132 || line.includes("\n")) return;
  for (const stops of ["。；", "，"]) {
    let best = -1;
    for (let i = 1; i < n; i++) {
      if (
        stops.includes(chars[i - 1]) &&
        i >= n * 0.32 &&
        i <= n * 0.73 &&
        !/\s/u.test(chars[i]) &&
        Math.max(i, n - i) <= 77 &&
        (best < 0 || Math.abs(i * 100 - n * 54) < Math.abs(best * 100 - n * 54))
      )
        best = i;
    }
    if (best > 0)
      return [chars.slice(0, best).join(""), chars.slice(best).join("")];
  }
}
// Role patterns are authored next to the PowerPoint recipes and shared by
// both engines. Only explicit, ordered headings can opt into a diagram.
const matches = (role: keyof typeof recipes.roles, text: string) =>
  new RegExp(recipes.roles[role], "u").test(text);

function semanticLayout(
  layout: string,
  values: Record<string, string>,
  n: number,
) {
  if ((layout !== "layers" && layout !== "journey") || (n !== 3 && n !== 4))
    return layout;
  const labels = Array.from({ length: n }, (_, i) =>
    values["head" + i].trim().toLowerCase(),
  );
  const copy = labels.map((_, i) => values["text" + i]);
  if (
    !labels.every(Boolean) ||
    [...labels, ...copy].some((s) => s.includes("\n"))
  )
    return layout;
  if (
    layout === "layers" &&
    n === 3 &&
    matches("lookup", labels[1]) &&
    !labels.some((s) => matches("skip", s))
  ) {
    if (matches("front", labels[0]) && matches("store", labels[2]))
      return "retrieval";
    if (matches("store", labels[0]) && matches("front", labels[2]))
      return "retrievalUp";
  }
  if (
    layout === "journey" &&
    labels.every((s) => Array.from(s).length <= 14) &&
    copy.every((s) => Array.from(s).length <= 64)
  ) {
    const closure = labels[n - 1] + " " + copy[n - 1].toLowerCase();
    if (n === 4 && matches("return", closure) && !matches("qualifier", closure))
      return "cycle";
    if (
      matches("check", labels[n - 2]) &&
      !matches("skip", labels[n - 2]) &&
      matches("handoff", labels[n - 1]) &&
      !matches("skip", labels[n - 1]) &&
      !matches("exempt", copy[n - 2].toLowerCase())
    )
      return "gate";
  }
  return layout;
}

function fields({ slide, index, total }: Frame) {
  const lines = slide.body.map((x) => x.trim()).filter(Boolean);
  const full = lines.length >= 4;
  const items = full ? lines.slice(1, -1) : lines;
  const values: Record<string, string> = {
    title: slide.title,
    source: slide.source,
    folio: pad(index + 1) + " / " + pad(total),
    lead: lines[0],
    decision: lines[lines.length - 1],
  };
  items.forEach((item, i) => {
    const j = item.indexOf("｜"),
      label = item.slice(0, j);
    const both =
      j > 0 &&
      label.trim() &&
      Array.from(label.trim()).length <= 18 &&
      item.slice(j + 1).trim();
    values["num" + i] = pad(i + 1);
    values["head" + i] = both ? label : "";
    values["text" + i] = both ? item.slice(j + 1) : "";
    values["plain" + i] = both ? "" : item;
  });
  let layout: string = slide.layout;
  if (
    layout === "layers" &&
    full &&
    items.length >= 3 &&
    items.reduce((s, x) => s + Array.from(x).length, 0) >= 54 * items.length
  ) {
    const pairs = items.map((_, i) => splitPanel(values["text" + i]));
    if (pairs.every(Boolean)) {
      layout = "blueprint";
      pairs.forEach((pair, i) => {
        if (pair) {
          values["text" + i] = pair[0];
          values["tail" + i] = pair[1];
        }
      });
    }
  }
  const heads = items.map((_, i) => values["head" + i].trim().toLowerCase());
  const tagged = (s: string) => {
    const [key, ...rest] = s.split("｜");
    return (
      key.trim() &&
      Array.from(key.trim()).length <= 18 &&
      rest.join("｜").trim()
    );
  };
  if (
    layout === "compare" &&
    full &&
    heads.every(Boolean) &&
    !tagged(lines[0]) &&
    !tagged(lines[lines.length - 1])
  ) {
    if (items.length === 2) layout = "alternatives";
    else if (heads.join("|") === "接收条件|退回条件|办理责任") layout = "peers";
  } else if (
    layout === "journey" &&
    full &&
    items.length === 3 &&
    new Set(heads).size === 3 &&
    heads.every((h) => matches("parallel", h))
  ) {
    layout = "peers";
  } else if (
    layout === "journey" &&
    full &&
    items.length === 4 &&
    heads.every(Boolean) &&
    matches("exception", heads[3]) &&
    matches("conditional", values.text3.toLowerCase()) &&
    !matches("negatedReturn", values.text3.toLowerCase()) &&
    values.text3
      .toLowerCase()
      .split(/[，。；,.!?！？;]/)
      .some(
        (part) =>
          part.endsWith("退回" + heads[0]) ||
          part.endsWith("return to " + heads[0]),
      )
  ) {
    layout = "returnBranch";
  } else layout = semanticLayout(layout, values, items.length);
  const raw = lines.join(" ");
  const ordered = [
    ...new Set(
      Array.from(
        raw.matchAll(/(?<![0-9])([0-9]{1,2}) *月 *([0-9]{1,2}) *日/g),
        (m) => Number(m[1]) * 100 + Number(m[2]),
      ),
    ),
  ].sort((a, b) => a - b);
  const dates =
    slide.layout === "evidence" &&
    /同一?年/.test(raw) &&
    !/不同一?年|非同一?年|跨年|次年|翌年|明年|上年|去年|[0-9]{4}年/.test(raw) &&
    ordered.length === 3 &&
    ordered.every(
      (d) =>
        d >= 101 &&
        d <= 1231 &&
        d % 100 > 0 &&
        d % 100 <=
          [0, 31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][
            Math.floor(d / 100)
          ],
    );
  const aligned =
    dates &&
    full &&
    (items.length === 3 || items.length === 4) &&
    items.every((item, i) => {
      const found = Array.from(
        item.matchAll(/(?<![0-9])([0-9]{1,2}) *月 *([0-9]{1,2}) *日/g),
        (m) => Number(m[1]) * 100 + Number(m[2]),
      );
      return (
        !!values["head" + i] &&
        (i < 3
          ? found.length === 1 && found[0] === ordered[i]
          : found.length === 0)
      );
    });
  if (dates)
    ordered.forEach((d, i) => {
      values["date" + i] = Math.floor(d / 100) + " 月 " + (d % 100) + " 日";
      if (aligned) {
        const match = /^([0-9]{1,2} *月 *[0-9]{1,2} *日)，(\S.*)$/.exec(
          values["text" + i],
        );
        if (match) {
          values["date" + i] = match[1];
          values["text" + i] = match[2];
        }
      }
    });
  return {
    values,
    key: [
      aligned ? "timeline" : dates ? "dates" : layout,
      items.length,
      Number(full),
    ].join("-"),
  };
}
function measure(text: string, width: number, height: number, limit: number) {
  const lengths = text
    .split("\n")
    .map((line) =>
      Array.from(line).reduce(
        (v, c) =>
          v +
          (/[\u2e80-\u9fff\uac00-\ud7ff\uff01-\uff60MW@%]/.test(c) ||
          c.length > 1
            ? 1.04
            : ".,:;! iljtfr".includes(c)
              ? 0.38
              : 0.75),
        0,
      ),
    );
  const max = Math.max(...lengths);
  if (limit >= 16 && max * limit >= width * 0.95 && max * limit <= width * 1.2)
    limit = Math.max(14, Math.floor((0.94 * width) / max));
  for (let pt = limit; pt >= 10; pt--) {
    const rows = lengths.reduce(
      (s, x) => s + 1 + Math.floor((x * pt) / (width * 0.93)),
      0,
    );
    if (rows * pt * 1.32 <= height) return pt;
  }
  return 0;
}

// Both preview and layout comparison use the same text budgets and drawing
// recipes as the native exporter. No DOM measurement or preview image is needed.
export function prepareCraft(props: Frame) {
  const { values, key } = fields(props);
  const ops = recipes[key as keyof typeof recipes] as
    (string | number)[][] | undefined;
  if (!ops) return;
  const sizes = new Map<string, number>();
  for (const op of ops) {
    if (op[0] !== "text") continue;
    const name = String(op[6]),
      text = values[name]?.trim();
    if (!text) continue;
    const family = name.replace(/\d+$/, "");
    const size = measure(text, Number(op[4]), Number(op[5]), Number(op[7]));
    if (!size) return;
    sizes.set(family, Math.min(sizes.get(family) ?? size, size));
  }
  return { key, values, ops, sizes };
}

// True means a craft fallback is not required. Chart and image pages
// have their own renderers and must not be scored against text-only layouts.
export function craftFits(slide: Slide): boolean {
  if (!isCraftLayout(slide.layout) || slide.image || slide.chart) return true;
  return !!prepareCraft({ slide, index: 0, total: 1 });
}
