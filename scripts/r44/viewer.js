"use strict";
const el = (id) => document.getElementById(id);
const metrics = JSON.parse(el("metrics").textContent);
const scenes = [
  [
    "network",
    "决策链",
    "客户决策链",
    "单层引荐直接显示联系人，跨层引荐保留完整路径。共 6 名参与人。",
  ],
  [
    "roles",
    "岗位依据",
    "岗位与依据",
    "六个角色使用同一出处时，分组标一次。展开任一角色，仍可单独核对原文和记录人。",
  ],
  [
    "start",
    "计划摘要",
    "承诺前的风险",
    "从计划摘要查风险行动。对比数字是整份项目全览的高度，未使用查询或分区筛选。",
  ],
  [
    "risk",
    "风险行动",
    "核对一项等待中的行动",
    "左图从未结行动筛选风险，右图从承诺检查直达同一项。核对后可回到原入口。",
  ],
  [
    "review",
    "价值与预测",
    "价值对照与预测",
    "对照数值、复核结论及原文入口并排呈现。申报档位不代表通过内部审核。",
  ],
  [
    "currency",
    "必填进度",
    "会签提报",
    "已选段落、摘录与币种，核实下一处需要填写的报价编号。",
  ],
  [
    "payment",
    "补件定位",
    "定位付款条件",
    "从表头快捷入口出发。基线先转到报价付款，再用两次 Tab。新版直接跳至当前缺项。",
  ],
  [
    "correction",
    "纠错",
    "核对原文和金额",
    "摘录不匹配、金额精度错误时先回到摘录。原有输入保留，不能提交。",
  ],
  [
    "viewport",
    "大字与旋转",
    "英文或中文大字复核",
    "同版界面旋转后返回窄屏，保留行动查询。右图为放大字号压力场景。",
  ],
  [
    "keyboard",
    "输入焦点",
    "可见区域变矮后的输入框",
    "使用不同高度的浏览器视口模拟输入区变化。仅验证输入框和查询，未调用真实输入法。",
  ],
];
let selected = 0;
const group = el("scenes");
function draw() {
  const [id, , title, desc] = scenes[selected];
  const isForm = selected >= 5 && selected <= 7;
  const mobile = selected >= 8;
  const w = el("width");
  w.disabled = mobile;
  w.options[1].disabled = isForm;
  if (isForm && w.value === "320") w.value = "390";
  const width = w.value,
    engine = el("engine").value,
    lang = el("lang").value;
  const key = engine + "-" + width + "-" + lang;
  const px = (v) => metrics.find((m) => m.key === key && m.v === v).px;
  const delta = px("R40") - px("R44");
  el("title").textContent = title;
  el("description").textContent = desc;
  el("measure").textContent = mobile
    ? "R44 · 触控模拟"
    : isForm
      ? "待核对字段"
      : "全览总高 · CSS 像素";
  el("delta").textContent = mobile
    ? id === "viewport"
      ? "320 · 大字"
      : "竖屏 → 横屏"
    : isForm
      ? ["报价编号", "付款条件", "依据摘录"][selected - 5]
      : px("R40") +
        " → " +
        px("R44") +
        "   " +
        (delta > 0 ? "↓ " + ((100 * delta) / px("R40")).toFixed(1) + "%" : "");
  const stage = el("stage");
  stage.replaceChildren();
  const print = (name, path, tag, sz) => {
    const fig = document.createElement("figure");
    const cap = document.createElement("figcaption");
    const badge = document.createElement("b");
    badge.textContent = name;
    cap.append(badge, document.createTextNode(tag));
    const a = document.createElement("a");
    a.href = "screens/" + path + ".png";
    a.target = "_blank";
    a.rel = "noopener";
    const img = new Image();
    img.alt = title + " · " + name + " · " + tag + "，打开原始截图";
    img.width = sz;
    img.src = a.href;
    const original = document.createElement("a");
    original.textContent = "原图 ↗";
    original.href = a.href;
    original.target = "_blank";
    original.rel = "noopener";
    original.setAttribute("aria-label", name + " · " + tag + "，查看原图");
    cap.append(original);
    a.tabIndex = -1;
    a.append(img);
    fig.append(cap, a);
    stage.append(fig);
  };
  if (mobile) {
    const prefix = engine + "-" + lang + "-";
    if (id === "viewport") {
      print("R44", prefix + "320", "320 × 640", 320);
      print("R44", prefix + "large", "放大字号", 320);
    } else {
      print("R44", prefix + "390", "390 × 352", 390);
      print("R44", prefix + "844", "844 × 390", 844);
    }
  } else {
    for (const v of ["R40", "R44"])
      print(
        v,
        v + "-" + key + "-" + id,
        v === "R40" ? "优化前" : "本轮",
        Number(width),
      );
  }
  [...group.children].forEach((b, i) =>
    b.setAttribute("aria-pressed", String(i === selected)),
  );
}
scenes.forEach((s, i) => {
  const b = document.createElement("button");
  b.textContent = s[1];
  b.type = "button";
  b.onclick = () => {
    b.focus({ preventScroll: true });
    selected = i;
    draw();
  };
  b.onkeydown = (e) => {
    if (!["ArrowLeft", "ArrowRight"].includes(e.key)) return;
    e.preventDefault();
    const next =
      group.children[
        (i + scenes.length + (e.key === "ArrowRight" ? 1 : -1)) % scenes.length
      ];
    next.focus();
    next.click();
  };
  group.append(b);
});
for (const id of ["engine", "lang", "width"]) el(id).onchange = draw;
draw();
