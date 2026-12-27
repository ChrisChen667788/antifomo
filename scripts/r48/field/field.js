"use strict";
const items = [
  [
    "full",
    "检查客户计划",
    "默认字号下进入客户推进，逐一核对 6 名参与人、6 个岗位、3 项行动及 3 项检查。核对标识符与引荐顺序，无整页横向滚动。",
  ],
  [
    "touch",
    "单手核对引荐人",
    "进入角色，展开一份依据，定位第二位引荐人，再从详情返回。点击相邻按钮时各自只触发预期动作。",
  ],
  [
    "ime",
    "用系统输入法搜索",
    "在行动搜索框用系统输入法组词，选词期间焦点不跳走，键盘不挡住输入位置。提交后核对结果，再取消一次候选并清空。",
  ],
  [
    "rotate",
    "转屏与分节往返",
    "输入林岚，竖屏转横屏再恢复。由行动页尾进入预测后返回，复核筛选词和选中章节、展开的岗位依据。",
  ],
  [
    "text",
    "系统辅助字号",
    "在系统设置中调至较大辅助字号，回到工作台。确认文字实际变大，标书第 68 项详情、证据和返回操作均可读可达。若系统字号没有生效，记录异常。",
  ],
  [
    "reader",
    "触摸读屏",
    "开启系统读屏，只用滑动和双击从角色进入行动再进入搜索。听到名称、选中状态和结果数量，焦点与当前章节一致，能够返回。",
  ],
  [
    "recover",
    "恢复设备",
    "恢复测试前的字号、读屏和输入设置，退出合成账号，关闭测试页。",
  ],
];
const $ = (id) => document.getElementById(id);
const choices = [
  ["pending", "待测"],
  ["ok", "符合预期"],
  ["problem", "存在异常"],
  ["blocked", "条件不足"],
];
for (const [id, title, text] of items) {
  const section = document.createElement("section");
  const heading = document.createElement("h2");
  heading.id = id + "-title";
  heading.textContent = title;
  const description = document.createElement("p");
  description.textContent = text;
  description.id = id + "-description";
  const select = document.createElement("select");
  select.id = id;
  select.setAttribute("aria-labelledby", heading.id);
  select.setAttribute("aria-describedby", description.id);
  for (const [value, label] of choices) select.add(new Option(label, value));
  section.append(heading, description, select);
  $("tasks").append(section);
}
function update() {
  const results = Object.fromEntries(items.map(([id]) => [id, $(id).value]));
  const values = Object.values(results);
  const started = values.some((value) => value !== "pending");
  const ready = $("consent").checked && !!$("platform").value;
  for (const [id] of items) $(id).disabled = !ready;
  $("language").disabled = $("platform").disabled = started;
  $("result").textContent = choices
    .map(([v, name]) => name + " " + values.filter((x) => x === v).length)
    .join(" · ");
  $("download").disabled = !ready || !started;
  return results;
}
document.addEventListener("change", update);
$("download").addEventListener("click", () => {
  const results = update();
  if ($("download").disabled) return;
  const data = {
    schema: "af-field-1",
    source: "observer-declared",
    release: "R48",
    platform: $("platform").value,
    language: $("language").value,
    results,
  };
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download =
    "af-r48-field-" + data.platform + "-" + data.language + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 3000);
});
update();
