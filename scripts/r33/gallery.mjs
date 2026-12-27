// Build a local review album from a verified, synthetic R33 trial.
// Only paired browser PNGs are copied. Never include a fixture or account log.
import assert from "node:assert/strict";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { resolve, join } from "node:path";
import { pathToFileURL } from "node:url";

if (!process.argv[2])
  throw Error("usage: node scripts/r33/gallery.mjs RUN [BASELINE]");
const run = resolve(process.argv[2]);
const baseline = process.argv[3] ? resolve(process.argv[3]) : undefined;
const load = (dir, file) => JSON.parse(readFileSync(join(dir, file), "utf8"));
const current = load(run, "launch/index.json");
const summary = load(run, "verification.json");
assert.equal(current.length, summary.audit.states);
const previous = baseline
  ? new Map(load(baseline, "launch/index.json").map((r) => [r.name, r]))
  : null;
const out = join(run, "gallery");
mkdirSync(join(out, "assets"), { recursive: true });
const groups = {
  "": "桌面",
  md: "手机深色",
  ed: "英语深色",
  em: "英语手机",
  n: "中等屏幕",
  k: "快速前往",
  s: "收起侧栏",
  e: "英语登录",
};
const titles = {
  login: "登录",
  today: "工作队列",
  intelligence: "情报雷达",
  business: "商机档案",
  evidence: "依据目录",
  service: "交付与服务",
  drafts: "草稿与审阅",
  memory: "上下文与经验",
  profile: "组织配置",
  members: "成员权限",
  runs: "运行状态",
  migration: "旧资料迁移",
  quality: "质量与成本",
  outcomes: "岗位成效",
  portfolio: "产品与商机复盘",
  pilot: "试点与交接",
  priorities: "我的待办",
  work: "跟进",
  dealroom: "客户推进",
  source: "依据与资格",
  bidroom: "投标核对",
  people: "售前与分工",
  terms: "会签与履约",
  fulfilment: "验收与服务",
  channels: "地区与伙伴",
  practice: "岗位带教",
  learning: "经验复盘",
  handoff: "交接单",
  intake: "新建商机",
  organization: "组织与岗位",
  collaboration: "项目协同",
  project: "商机档案详情",
};
const scenes = [];
const save = (dir, path, prefix) => {
  assert.match(path, /^[a-z0-9-]+\/[a-z0-9-]+\.png$/);
  const file = readFileSync(join(dir, path));
  assert.equal(file.readUInt32BE(0), 0x89504e47);
  const name = "assets/" + prefix + "-" + path.replace("/", "-");
  writeFileSync(join(out, name), file);
  return name;
};
for (const page of current) {
  const [key, mode = ""] = page.name.split(":");
  const title = titles[key],
    group = groups[mode];
  assert.ok(
    title && group && !page.errors.length && !page.axe.length,
    page.name,
  );
  const filename = "launch/" + page.name.replace(":", "-") + ".png";
  const pair = previous?.get(page.name);
  const item = {
    g: group,
    title,
    desc: group + " · " + page.width + " CSS 像素宽",
    after: save(run, filename, "current"),
  };
  if (
    pair &&
    pair.width === page.width &&
    !pair.errors.length &&
    !pair.axe?.length
  )
    item.before = save(baseline, filename, "reference");
  scenes.push(item);
}
for (const [file, title, desc] of [
  [
    "continuity/chromium-path.png",
    "引荐关系",
    "键盘访问引荐人后可回到原位置。",
  ],
  [
    "tender-ui/chromium-390-zoom-detail.png",
    "条文核对",
    "文本放大两倍，复核第 74 条。",
  ],
  [
    "tender-ui/chromium-390-zoom-return.png",
    "回到清单",
    "核对后检查原行是否仍可见。",
  ],
  [
    "org-ui/chromium-390-manager.png",
    "主管",
    "用另一种语言查找有权使用的操作。",
  ],
  ["org-ui/chromium-320-partner.png", "外部伙伴", "只显示本角色可用的操作。"],
  ["glyphs/glyphs.png", "图标全览", "按实际渲染尺寸检查图标。"],
])
  scenes.push({ g: "专项", title, desc, after: save(run, file, "current") });
const template = readFileSync(
  new URL("./gallery.html", import.meta.url),
  "utf8",
);
writeFileSync(
  join(out, "index.html"),
  template.replace("DATASET", () =>
    JSON.stringify(scenes).replaceAll("<", "\\u003c"),
  ),
);
writeFileSync(
  join(out, "mark.svg"),
  readFileSync(new URL("../../src/app/icon.svg", import.meta.url)),
);
console.log(pathToFileURL(join(out, "index.html")).href);
