// Internal workback view. Do not pass the customer's excerpt to the pilot or a download.
const phases = {
  draft: "起草中",
  confirmed: "已登记客户依据",
  review: "待同事复核",
  approved: "已核准",
  invalid: "依据失效",
};
const captions = {
  title: "标题",
  due: "目标时刻（含时区）",
  objective: "客户希望改善什么",
  metric: "指标名称",
  target: "目标耗时（分钟/件）",
  monthly: "预计每月处理件数",
  from_date: "样本开始日",
  to_date: "样本截止日",
  samples: "实际件数",
  minutes: "实际总耗时（分钟）",
  reference: "依据定位（含版本或页码）",
  role: "客户职责",
  start: "计划开始日",
  zone: "客户时区",
  holidays: "停工日期（可选，以逗号隔开）",
  owner: "我方全日负责人",
  output: "双方核验的产出",
  duration: "工期（1–30 个工作日）",
  wait: "开始前需等待的工作日（替换值，0–40）",
  reason: "原因",
  note: "说明",
  excerpt: "客户确认的脱敏摘录",
  expires: "确认有效至（含时区）",
};
const limits = {
  target: 1440,
  monthly: 10000000,
  samples: 10000000,
  minutes: 14400000000,
  duration: 30,
  wait: 40,
};
const add = (to, tag, label, cls) => {
  const e = document.createElement(tag);
  if (label != null) e.textContent = label;
  if (cls) e.className = cls;
  to.append(e);
  return e;
};
function expand(node, label, opened = false) {
  const detail = add(node, "details");
  detail.open = opened;
  add(detail, "summary", label);
  return detail;
}
function click(to, label, action, cls) {
  const b = add(to, "button", label, cls);
  b.type = "button";
  b.onclick = action;
  return b;
}
function control(form, key, value, cmd, s, ctx) {
  const title =
    cmd.action === "buyer" && key === "title"
      ? "客户岗位称谓（无需姓名）"
      : captions[key];
  if (key === "needs") {
    const set = add(form, "fieldset");
    add(set, "legend", "前置步骤（全不选表示可并行）");
    const inputs = Object.keys(s.steps)
      .filter((k) => k !== cmd.step)
      .map((k) => {
        const l = add(set, "label");
        const box = add(l, "input");
        box.type = "checkbox";
        box.value = k;
        box.checked = value.includes(k);
        add(l, "span", k + " · " + s.steps[k].title);
        return box;
      });
    return () => inputs.filter((x) => x.checked).map((x) => x.value);
  }
  const cell = add(form, "label", title);
  if (["owner", "role", "zone"].includes(key)) {
    const select = add(cell, "select");
    const options =
      key === "owner"
        ? ctx.editors
        : key === "zone"
          ? s.zones
          : cmd.action === "buyer"
            ? s.roles
            : Object.keys(s.buyers);
    for (const k of options) {
      let title = k;
      if (key === "owner") title = ctx.names[k] + " · " + k.slice(0, 8);
      if (key === "role" && s.buyers[k]) title += " · " + s.buyers[k];
      const opt = add(select, "option", title);
      opt.value = k;
    }
    select.required = true;
    select.value = options.includes(value) ? value : "";
    return () => select.value;
  }
  const input = add(
    cell,
    ["excerpt", "objective", "output", "note", "reason"].includes(key)
      ? "textarea"
      : "input",
  );
  input.required = key !== "holidays";
  input.autocomplete = "off";
  if (key === "holidays") {
    input.value = value.join(", ");
    input.placeholder = "2030-01-01, 2030-02-04";
    return () => input.value.split(/[,，\s]+/).filter(Boolean);
  }
  if (typeof value === "number") {
    input.type = "number";
    input.min = key === "wait" ? 0 : 1;
    input.max = limits[key];
    input.step = 1;
    input.value = value || key === "wait" ? String(value) : "";
    return () => input.valueAsNumber;
  }
  if (["start", "to_date", "from_date"].includes(key)) input.type = "date";
  else if (["due", "expires"].includes(key)) {
    input.placeholder = "2030-06-30T17:00:00+08:00";
    input.title = "例如 2030-06-30T17:00:00+08:00";
  } else {
    input.maxLength = { objective: 240, excerpt: 300, output: 200 }[key] || 120;
    if (key === "title")
      input.maxLength =
        cmd.action === "buyer" ? 70 : cmd.action === "step" ? 90 : 160;
  }
  input.value = value;
  return () => input.value.trim();
}
function action(area, { label, cmd }, s, ctx, ui) {
  const keys = Object.keys(cmd).filter(
    (k) => Object.hasOwn(captions, k) || k === "needs",
  );
  if (!keys.length) {
    click(
      area,
      label,
      () => ui.send(label, cmd),
      ["submit", "handoff", "import_pursuit"].includes(cmd.action)
        ? "primary"
        : undefined,
    );
    return;
  }
  const group = expand(area, label);
  const form = add(group, "form");
  if (cmd.action === "confirm")
    add(
      form,
      "p",
      "仅登记实际取得的客户依据。请勿输入客户个人资料。此处不会给客户发消息。",
    );
  if (cmd.action === "calendar")
    add(
      form,
      "p",
      "按客户所在地周一至周五排期，另扣除下方停工日。目标时刻请写明时区。",
    );
  if (cmd.action === "baseline")
    add(form, "p", "不同样本的日期不可重叠，总耗时按全部样本合计。");
  if (cmd.action === "outcome" && Object.keys(s.samples).length)
    add(form, "p", "如需更换指标口径，请先移除旧样本。");
  if (cmd.action === "review")
    add(
      form,
      "p",
      cmd.verdict === "通过"
        ? "请核对原始纪要、双方分工、样本口径和日期。"
        : "退回后需重新取得客户依据。",
    );
  if (cmd.action === "withdraw")
    add(form, "p", "已核准的交接单将停用，阶段结果转入历史。");
  if (cmd.action === "archive")
    add(form, "p", "保留本轮摘要，下游验证会失去当前依据。");
  const fields = keys.map((k) => [k, control(form, k, cmd[k], cmd, s, ctx)]);
  const submit = add(
    form,
    "button",
    label,
    ["drop", "withdraw", "archive"].includes(cmd.action)
      ? undefined
      : "primary",
  );
  submit.type = "submit";
  form.onsubmit = (e) => {
    e.preventDefault();
    const values = { ...cmd };
    for (const [key, read] of fields) values[key] = read();
    ui.send(label, values);
  };
}
export function render({ ctx, state: s, result, examples }, ui) {
  const name = (id) => ctx.names[id] || "待重派";
  const panel = (title, description) => {
    const section = document.createElement("section");
    section.className = "af-mutual";
    add(section, "h2", title);
    if (description) add(section, "p", description);
    ui.mount(section);
    return section;
  };
  function controls(group, actions, condition = () => true) {
    for (const item of examples) {
      if (actions.includes(item.cmd.action) && condition(item.cmd))
        action(group, item, s, ctx, ui);
    }
  }
  if (!s.phase) {
    const group = panel(
      "倒排客户决策日",
      "将客户目标、双方分工和试点交付物放到同一条时间线上。仅供项目内复核。",
    );
    controls(group, ["import_pursuit", "start", "demo"]);
    if (!examples.length)
      add(group, "p", "请由空间负责人立案，或由已核商机的接手人发起。");
    for (const x of s.history || [])
      add(
        group,
        "small",
        "上轮 " + x.round + " · " + x.title + " · " + x.reason,
      );
    return;
  }
  if (s.phase === "stale") {
    const group = panel("暂停引用原计划", s.issues[0]);
    controls(group, ["archive"]);
    return;
  }
  const d = s.dates;
  const top = panel(
    s.title,
    (s.demo ? "合成演练" : s.linked ? "已关联商机" : "独立计划") +
      " · " +
      name(s.owner) +
      " · 第 " +
      s.round +
      " 轮 · " +
      phases[s.phase],
  );
  const score = add(top, "div", null, "map-stats");
  for (const [label, value, warning] of [
    ["预计完成", d.finish || "待排期", d.margin < 0],
    ["工期余量", d.margin + " 个工作日", d.margin < 0],
    [
      "已有结果",
      Object.keys(s.done).length + " / " + Object.keys(s.steps).length,
      s.overdue.length > 0,
    ],
    [
      "预计年节时",
      s.value?.annual_hours > 0
        ? s.value.annual_hours.toLocaleString("zh-CN") + " 小时"
        : "待核算",
      false,
    ],
  ]) {
    const item = add(score, "div");
    add(item, "small", label);
    add(item, "strong", value, warning ? "map-alert" : "");
  }
  const format = new Intl.DateTimeFormat("zh-CN", {
    timeZone: s.zone,
    dateStyle: "medium",
    timeStyle: "short",
  });
  add(
    top,
    "p",
    "决策窗口截止 " + format.format(new Date(s.due)) + " · " + s.zone,
  );
  if (s.last_note && !s.handoff)
    add(top, "p", "上轮意见 · " + s.last_note, "map-alert");
  if (s.issues.length) {
    const issues = add(top, "ul", null, "map-alert");
    for (const item of s.issues) add(issues, "li", item);
  } else if (s.phase === "review")
    add(
      top,
      "p",
      s.owner === ctx.actor
        ? "已冻结，请另一名项目成员复核。"
        : "请核对下方确认依据、目标和里程碑。",
    );
  else if (s.phase === "confirmed")
    add(top, "p", "排期或目标有变请重新取得确认。核对无误后交同事复核。");
  else if (s.phase === "draft")
    add(top, "p", "计划已齐备，请核对客户确认的版本、范围和有效期。");
  if (s.confirmation) {
    const info = add(top, "div", null, "map-evidence");
    add(
      info,
      "small",
      s.confirmation.reference +
        " · 有效至 " +
        format.format(new Date(s.confirmation.expires)),
    );
    add(info, "p", s.confirmation.excerpt);
    if (s.approval)
      add(info, "small", name(s.approval.by) + " · " + s.approval.note);
  }
  controls(top, ["confirm", "submit", "review", "handoff"]);
  if (s.handoff) click(top, "进入试点验证", () => ui.open("pilot"));
  if (result?.handoff) {
    add(
      top,
      "p",
      result.handoff.metric +
        "　" +
        result.handoff.baseline +
        " → " +
        result.handoff.target +
        " 分钟/件",
    );
    ui.download("下载内部验证交接单", "pilot-goals.json", result.handoff);
  }
  if (result?.scenario) {
    const trial = result.scenario,
      box = add(top, "div", null, "map-evidence");
    box.setAttribute("role", "status");
    add(box, "b", "试算结果 · 尚未调整计划");
    add(
      box,
      "p",
      "完工 " +
        trial.finish +
        "，余量 " +
        trial.margin +
        " 个工作日。" +
        (trial.affected.length
          ? "变化步骤 " + trial.affected.join("、")
          : "未改变步骤日期") +
        "。",
    );
    if (trial.conflicts.length)
      add(
        box,
        "p",
        "试算后仍需解决 " + trial.conflicts.length + " 处人员冲突。",
        "map-alert",
      );
  }
  const outcome = panel("客户要验证的结果", s.goal?.objective);
  if (s.goal)
    add(
      outcome,
      "p",
      s.goal.metric +
        " · 当前 " +
        (s.value?.baseline ?? "待采样") +
        " → 目标 " +
        s.goal.target +
        " 分钟/件",
    );
  if (s.goal && s.value)
    add(
      outcome,
      "small",
      "核对 " +
        s.value.samples +
        " 件，共 " +
        s.value.minutes +
        " 分钟。预计每月 " +
        s.goal.monthly +
        " 件，年节时只作试算。",
    );
  controls(outcome, ["outcome"]);
  if (s.goal) controls(outcome, ["baseline"]);
  for (const [id, sample] of Object.entries(s.samples)) {
    const box = expand(
      outcome,
      sample.reference + " · " + sample.samples + " 件",
    );
    add(
      box,
      "p",
      sample.from_date +
        " 至 " +
        sample.to_date +
        " · 共 " +
        sample.minutes +
        " 分钟",
    );
    controls(box, ["discard_sample"], (cmd) => cmd.sample === id);
  }
  const graph = panel(
    "双方里程碑",
    "按前置步骤排期。关键步骤决定最早完成日，余量为负时需重新协商范围或日期。",
  );
  const contacts = add(graph, "div", null, "map-roles");
  for (const [role, title] of Object.entries(s.buyers))
    add(contacts, "span", role + " · " + title);
  controls(graph, ["buyer", "calendar"]);
  if (s.holidays.length) add(graph, "small", "停工日 " + s.holidays.join("、"));
  for (const conflict of d.conflicts) {
    add(
      graph,
      "p",
      name(conflict.owner) +
        " · " +
        conflict.steps.join(" 和 ") +
        " 发生冲突，" +
        conflict.start +
        " 至 " +
        conflict.finish +
        "，共 " +
        conflict.days +
        " 个工作日。",
      "map-alert",
    );
  }
  const list = add(graph, "ol", null, "map-timeline");
  for (const [id, slot] of Object.entries(d.slots).sort(
    ([, a], [, b]) => a.begin - b.begin,
  )) {
    const t = s.steps[id],
      done = s.done[id],
      alert = s.overdue.includes(id) || t.block;
    const li = add(list, "li", null, slot.critical ? "map-critical" : "");
    const summary = add(li, "div", null, "map-row");
    add(summary, "b", id + " · " + t.title);
    add(
      summary,
      "span",
      done
        ? "已登记"
        : t.block
          ? "有障碍"
          : alert
            ? "已逾期"
            : slot.critical
              ? "关键步骤"
              : "并行",
      alert ? "map-alert" : "",
    );
    add(
      li,
      "p",
      slot.start + " 至 " + slot.finish + " · " + t.duration + " 个工作日",
    );
    add(
      li,
      "small",
      name(t.owner) + " × " + s.buyers[t.role] + " · " + t.output,
    );
    if (t.block) add(li, "p", t.block.reason, "map-alert");
    if (done) add(li, "p", done.reference + " · " + done.note);
    controls(li, ["complete"], (cmd) => cmd.step === id);
    const editor = expand(li, "排期与依赖 · " + id);
    add(
      editor,
      "p",
      (t.needs.length ? "等待 " + t.needs.join("、") : "无前置") +
        " · 另等 " +
        t.wait +
        " 个工作日",
    );
    add(
      editor,
      "small",
      "最晚开工 " +
        (slot.latest_start || "早于计划起点") +
        " · 可调整 " +
        slot.slack +
        " 个工作日",
    );
    if (t.reschedule) add(editor, "small", "重排原因 · " + t.reschedule.reason);
    if (t.resolution) add(editor, "small", "障碍处理 · " + t.resolution.note);
    controls(
      editor,
      ["scenario", "step", "dependencies", "delay", "block", "resolve", "drop"],
      (cmd) => cmd.step === id,
    );
  }
  controls(graph, ["step"], (cmd) => !Object.hasOwn(s.steps, cmd.step));
  if (!Object.keys(s.buyers).length)
    add(graph, "p", "请先登记客户岗位，再添加里程碑。");
  const archive = expand(graph, "修订记录与撤回");
  for (const entry of s.reviews.slice().reverse()) {
    add(
      archive,
      "p",
      entry.reason +
        " · " +
        entry.confirmation.reference +
        " · 记录结果 " +
        Object.keys(entry.done || {}).length +
        " 项",
    );
  }
  for (const row of s.history)
    add(
      archive,
      "small",
      "第 " + row.round + " 轮 · " + row.title + " · " + row.reason,
    );
  controls(archive, ["withdraw", "archive"]);
}
