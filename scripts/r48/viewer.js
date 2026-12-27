"use strict";
const el = (id) => document.getElementById(id);
const { measurements: metrics, layouts } = JSON.parse(
  el("metrics").textContent,
);
const scenes = [
  {
    id: "network",
    button: "决策链",
    title: "客户决策链",
    desc: "窄屏并排显示联系人与单层引荐，多层引荐保留姓名、编号和顺序。",
    section: "决策链",
  },
  {
    id: "roles",
    button: "岗位依据",
    title: "岗位与依据",
    desc: "在同一项目内核对六个岗位和各自的原文入口，检查长岗位名换行是否影响相邻记录。",
    section: "岗位区",
  },
  {
    id: "start",
    button: "计划摘要",
    title: "客户计划全览",
    desc: "从完整项目顶部开始，核对首屏能看到的项目摘要、承诺检查与下一步入口。",
    section: "摘要区",
  },
  {
    id: "review",
    button: "价值与预测",
    title: "价值对照与内部预测",
    desc: "对照目标、实测结果和预测档位。分区读数为价值与预测两块的高度之和，不含块间距。",
    section: "价值与预测合计",
  },
  {
    id: "risk",
    button: "风险行动",
    title: "承诺检查中的风险行动",
    desc: "两版都从承诺检查进入同一条待处理行动。图中是筛选结果，高度读数取自筛选前的完整全览。",
  },
  {
    id: "currency",
    button: "必填进度",
    title: "会签提报",
    desc: "对照已选段落、摘录与币种后，报价编号缺失时的提示与焦点。",
    form: "报价编号",
  },
  {
    id: "payment",
    button: "补件定位",
    title: "付款条件补件",
    desc: "从同一个表头入口核对付款条件缺失时的定位结果。",
    form: "付款条件",
  },
  {
    id: "correction",
    button: "纠错",
    title: "核对原文和金额",
    desc: "给定摘录不匹配和金额精度错误两个问题，核查更正入口与既有输入是否同屏可见。",
    form: "依据摘录",
  },
  {
    id: "390",
    button: "输入焦点",
    title: "输入区域缩小时的焦点",
    desc: "将浏览器视口缩至 390 × 352，检查行动搜索框与查询词。未调用系统输入法。",
    viewport: [390, 352],
  },
  {
    id: "844",
    button: "横屏",
    title: "横屏输入",
    desc: "同一次模拟查询转到 844 × 390，复核焦点与输入内容。",
    viewport: [844, 390],
  },
  {
    id: "320",
    button: "返回窄屏",
    title: "横屏后回到窄屏",
    desc: "将同一次查询切回 320 × 640，检查焦点和搜索内容是否仍在可见区域。",
    viewport: [320, 640],
  },
  {
    id: "large",
    button: "大字号",
    title: "放大字号后的全览",
    desc: "在 320 × 640 视口下覆盖页面字体样式，检查换行、控件与阅读顺序。未调用系统动态字号。",
    viewport: [320, 640],
  },
];
const modes = [
  ["standard", "标准布局"],
  ["reading", "专注阅读"],
  ["wide", "宽屏核对"],
  ["narrow", "专注阅读转窄屏"],
];
if (Object.keys(layouts).length)
  scenes.push({
    id: "layout",
    button: "本轮布局",
    title: "同一项目的三种桌面布局",
    desc: "在同一版工作台中对照侧栏、正文宽度和表格空间。最后一张为专注阅读切换至 320 像素窄屏后的状态。",
  });
const group = el("scenes");
const widthPicker = el("width");
let preferredWidth = widthPicker.value;
let selected = 0;

function draw() {
  const { id, title, desc, section, form, viewport } = scenes[selected];
  const layout = id === "layout";
  const width = viewport
    ? String(viewport[0])
    : form && preferredWidth === "320"
      ? "390"
      : preferredWidth;
  widthPicker.hidden = !!viewport || layout;
  widthPicker.querySelector('[value="320"]').disabled = !!form;
  // A form has no 320px recording. Returning to the project restores the
  // last chosen width instead of permanently switching to 390px.
  if (!viewport) widthPicker.value = width;
  const engine = el("engine").value,
    lang = el("lang").value;
  const key = engine + "-" + width + "-" + lang;
  const before = metrics["R44-" + key],
    after = metrics["R48-" + key];
  el("title").textContent = title;
  el("description").textContent = desc;
  const delta = el("delta");
  const measure = el("measure");
  const part = el("part");
  part.textContent = "";
  delta.dataset.trend = "same";
  if (layout) {
    measure.textContent = "同版对照 · R48";
    delta.textContent = "桌面 1920　窄屏 320";
    part.textContent = "不计入跨版本对比";
  } else if (viewport) {
    measure.textContent = "浏览器视口 · CSS 像素";
    delta.textContent = viewport.join(" × ");
  } else if (form) {
    measure.textContent = "同题复核 · 当前缺项";
    delta.textContent = form;
    part.textContent = "表单录制宽度为 390 和 1440";
  } else {
    const change = after.total - before.total;
    const percent = ((100 * Math.abs(change)) / before.total).toFixed(1);
    delta.dataset.trend = change === 0 ? "same" : change > 0 ? "more" : "less";
    measure.textContent = "项目全览总高 · CSS 像素";
    delta.textContent =
      before.total +
      " → " +
      after.total +
      "　" +
      (change === 0
        ? "持平"
        : (change > 0 ? "增加 " : "减少 ") + percent + "%");
    if (section)
      part.textContent = section + "　" + before[id] + " → " + after[id];
  }
  const stage = el("stage");
  stage.replaceChildren();
  stage.classList.toggle("layouts", layout);
  stage.setAttribute(
    "aria-label",
    layout ? "本轮工作台布局" : "R44 与 R48 浏览器原图",
  );
  function print(v, path, tag, w, h) {
    const fig = document.createElement("figure");
    const cap = document.createElement("figcaption");
    const badge = document.createElement("b");
    badge.textContent = v;
    cap.append(badge, document.createTextNode(tag));
    const a = document.createElement("a");
    a.href = "screens/" + path + ".png";
    a.target = "_blank";
    a.rel = "noopener";
    const img = new Image();
    img.alt = title + " · " + v + " · " + tag + "，打开原始截图";
    img.width = w;
    img.height = h;
    img.src = a.href;
    const original = document.createElement("a");
    original.textContent = "原图 ↗";
    original.href = a.href;
    original.target = "_blank";
    original.rel = "noopener";
    original.setAttribute("aria-label", v + " · " + tag + "，查看原图");
    cap.append(original);
    a.tabIndex = -1;
    a.append(img);
    fig.append(cap, a);
    stage.append(fig);
  }
  if (layout) {
    const prefix = engine + "-" + lang;
    for (const [mode, label] of modes) {
      const phone = mode === "narrow";
      print(
        "R48",
        "R48-" + prefix + "-" + mode,
        label + " · 工作区 " + layouts[prefix][mode] + " px",
        phone ? 320 : 1920,
        phone ? 844 : 1000,
      );
    }
  } else {
    for (const v of ["R44", "R48"]) {
      const path = viewport
        ? [v, engine, lang, id].join("-")
        : [v + (form ? "-form" : ""), key, id].join("-");
      const tag = (v === "R44" ? "上版" : "本轮") + " · " + width + " px";
      print(
        v,
        path,
        tag,
        Number(width),
        viewport ? viewport[1] : width === "1440" ? 960 : 844,
      );
    }
  }
  // Narrow screens stack the originals. Jump between matching captions
  // without rerendering the scene or losing keyboard focus.
  if (!layout) {
    const jump = ["R48 ↓", "R44 ↑"].map((label, index) => {
      const control = document.createElement("button");
      control.type = "button";
      control.textContent = "对照 " + label;
      control.addEventListener("click", () => {
        const peer = jump[1 - index];
        peer.focus({ preventScroll: true });
        peer.parentElement.scrollIntoView({
          block: "start",
          behavior: "instant",
        });
      });
      stage.children[index].querySelector("figcaption a").before(control);
      return control;
    });
  }
  [...group.children].forEach((b, i) =>
    b.setAttribute("aria-pressed", String(i === selected)),
  );
}
scenes.forEach((s, i) => {
  const b = document.createElement("button");
  b.textContent = s.button;
  b.dataset.scene = s.id;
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
for (const id of ["engine", "lang"]) el(id).onchange = draw;
widthPicker.onchange = () => {
  preferredWidth = widthPicker.value;
  draw();
};
draw();
