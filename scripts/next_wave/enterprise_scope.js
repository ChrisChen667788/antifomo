// Project-local comparison. Inputs and source excerpts are always rendered as text.
const phases = {
  draft: "待核对",
  confirmed: "已登记客户确认",
  review: "待独立复核",
  approved: "已核准",
  included: "已核准 · 均属原范围",
  overdue: "答复已逾期",
  expired: "客户确认过期",
  stale: "依据有变化",
  empty: "待立案",
};
const captions = {
  title: "项目标题",
  reviewer: "独立复核人",
  due: "内部答复截止时间",
  locator: "版本和页码",
  text: "原文（仅粘贴脱敏节选）",
  kind: "范围判定",
  before: "原约定摘录",
  after: "请求摘录",
  reason: "原因",
  test: "验收标准",
  owner: "测算负责人",
  hours: "预计投入（人时）",
  days: "额外日历天",
  risk: "风险与处置",
  question: "待客户澄清的问题",
  answer: "客户答复",
  proof: "独立凭证编号或定位",
  excerpt: "客户确认的范围与限制（脱敏）",
  expires: "客户确认有效至",
  note: "复核意见",
};
const hints = {
  start: "仅用于没有签收记录的独立变更。选择未参与影响测算的同事复核。",
  import_rollout: "签收凭证变化后，本轮结论会自动停用。",
  demo: "带入三项虚构需求与影响测算，仍需两人核对。仅供隔离项目试用。",
  add: "对照两份原文，分别摘录同一变更点。置换须写明放弃的原义务，并取得客户澄清。",
  revise: "保存后本项需重新澄清和测算，下游关联项也须重算。",
  impact: "前置项并行计算。更新测算后，直接或间接依赖本项的工作均需重新测算。",
  ask: "将问题记入本地清单，不会代你联系客户。当前测算及关联项测算将清除。",
  confirm:
    "核对客户确认的范围和有效期。凭证不能与澄清、旧轮确认或原文定位重复。",
  review: "请核对原约定、客户确认和工作量。退回后需要新凭证。",
  withdraw: "将保留原记录，但会立即停用下游引用。再次提交需要新的客户确认。",
  archive:
    "归档后只在此处展示摘要，原报价依据立即停用。请先确认所有关联工作已处理。",
};
const elem = (parent, tag, text, cls) => {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  parent.append(node);
  return node;
};
function fold(host, label, open = false) {
  const details = elem(host, "details");
  details.open = open;
  elem(details, "summary", label);
  return details;
}
function date(value) {
  return new Date(value).toLocaleString("zh-CN", {
    dateStyle: "medium",
    timeStyle: "short",
  });
}
function control(form, key, cmd, s, ctx) {
  const value = cmd[key];
  if (key === "needs") {
    const options = Object.entries(s.lines).filter(
      ([id]) => id !== cmd.id && !s.summary.downstream[cmd.id]?.includes(id),
    );
    if (!options.length) return () => [];
    const set = elem(form, "fieldset");
    elem(set, "legend", "依赖哪些前置项（无则留空）");
    const boxes = options.map(([id, line]) => {
      const label = elem(set, "label");
      const input = elem(label, "input");
      input.name = "needs";
      input.type = "checkbox";
      input.value = id;
      input.checked = value.includes(id);
      elem(label, "span", line.title);
      return input;
    });
    return () => boxes.filter((box) => box.checked).map((box) => box.value);
  }
  const title =
    key === "title" && cmd.kind
      ? "条目名称"
      : key === "reason" && cmd.kind
        ? "判定理由"
        : captions[key];
  const group = elem(form, "div");
  const label = elem(group, "label", title);
  if (["owner", "reviewer", "kind"].includes(key)) {
    const input = elem(label, "select");
    const options =
      key === "kind"
        ? s.kinds
        : ctx.editors.filter(
            (id) => id !== (key === "reviewer" ? ctx.actor : s.reviewer.by),
          );
    for (const id of options) {
      const option = elem(
        input,
        "option",
        key === "kind" ? id : ctx.names[id] + " · " + id.slice(0, 8),
      );
      option.value = id;
    }
    input.name = key;
    input.required = true;
    input.value = value;
    return () => input.value;
  }
  const multiline = [
    "text",
    "before",
    "after",
    "answer",
    "excerpt",
    "note",
    "risk",
    "reason",
    "test",
    "question",
  ].includes(key);
  const input = elem(label, multiline ? "textarea" : "input");
  input.name = key;
  input.required = true;
  input.autocomplete = "off";
  if (typeof value === "number") {
    input.type = "number";
    input.min = "0";
    input.max = key === "days" ? "730" : "100000";
    input.value = value;
    return () => input.valueAsNumber;
  }
  if (["due", "expires"].includes(key)) {
    const t = new Date(value);
    input.type = "datetime-local";
    input.step = "1";
    input.value = new Date(t.valueOf() - t.getTimezoneOffset() * 60000)
      .toISOString()
      .slice(0, 19);
    elem(
      group,
      "small",
      "使用此设备时区 · " + Intl.DateTimeFormat().resolvedOptions().timeZone,
    );
    return () => new Date(input.value).toISOString();
  }
  input.value = value;
  if (multiline) input.rows = key === "text" ? 5 : 2;
  input.maxLength =
    {
      title: cmd.kind ? 90 : 120,
      text: 4000,
      locator: 140,
      proof: 140,
      excerpt: 500,
      before: 300,
      after: 300,
    }[key] || 320;
  if (key === "before" || key === "after") {
    const source = key === "before" ? s.baseline : s.request;
    const original = fold(group, "从「" + source.locator + "」摘录");
    const copy = elem(original, "textarea");
    copy.readOnly = true;
    copy.rows = 3;
    copy.value = source.text;
    copy.setAttribute("aria-label", title + "原文");
    const choose = elem(original, "button", "使用选中的文字");
    choose.type = "button";
    const message = elem(original, "small");
    message.setAttribute("role", "status");
    choose.onclick = () => {
      const excerpt = copy.value
        .slice(copy.selectionStart, copy.selectionEnd)
        .trim();
      if (!excerpt || excerpt.length > 300) {
        message.textContent = "请选取 1 到 300 个字符";
        copy.focus();
        return;
      }
      message.textContent = "已摘录所选文字";
      input.value = excerpt;
      input.dispatchEvent(new Event("input", { bubbles: true }));
      input.focus();
    };
    const check = () =>
      input.setCustomValidity(
        source.text.includes(input.value.trim())
          ? ""
          : "请从对应原文中连续摘录。",
      );
    input.addEventListener("input", check);
  }
  return () => input.value.trim();
}

function action(host, { label, cmd }, s, ctx, ui) {
  const keys = Object.keys(cmd).filter(
    (k) => Object.hasOwn(captions, k) || k === "needs",
  );
  if (!keys.length) {
    const button = elem(host, "button", label, "primary");
    button.type = "button";
    button.onclick = () => ui.send(label, cmd);
    return;
  }
  const box = fold(host, label);
  const form = elem(box, "form");
  if (hints[cmd.action]) elem(form, "p", hints[cmd.action]);
  const fields = keys.map((k) => [k, control(form, k, cmd, s, ctx)]);
  const caution =
    ["withdraw", "archive", "drop"].includes(cmd.action) ||
    cmd.approve === false;
  elem(form, "button", label, caution ? "scope-alert" : "primary").type =
    "submit";
  form.onsubmit = (event) => {
    event.preventDefault();
    const next = { ...cmd };
    for (const [key, read] of fields) next[key] = read();
    ui.send(label, next);
  };
}

export function render({ ctx, state: s, examples, result }, ui) {
  const name = (id) => ctx.names[id] || "授权已变更";
  const panel = (title, description) => {
    const element = document.createElement("section");
    element.className = "af-scope";
    elem(element, "h2", title);
    if (description) elem(element, "p", description);
    ui.mount(element);
    return element;
  };
  function controls(host, actions, id) {
    for (const row of examples) {
      if (actions.includes(row.cmd.action) && id === row.cmd.id)
        action(host, row, s, ctx, ui);
    }
  }
  const empty = s.phase === "empty",
    stale = s.phase === "stale";
  const hero = panel(
    empty ? "需求变更立案" : stale ? "请复核原始依据" : s.title,
    empty
      ? "从已签收项目接续，或独立登记变更。请仅使用授权、脱敏的材料。"
      : null,
  );
  if (s.rollback)
    elem(
      hero,
      "p",
      "当前时间早于最近一次操作，请先校准服务时间。",
      "scope-alert",
    );
  if (s.history.length) {
    const past = fold(hero, "已归档 · " + s.history.length + " 轮");
    for (const h of [...s.history].reverse()) {
      elem(
        past,
        "b",
        "第 " + h.cycle + " 轮 · " + h.title + " · " + phases[h.phase],
      );
      elem(past, "p", h.count + " 项 · " + date(h.at) + " · " + h.reason);
    }
  }
  if (empty) {
    if (s.origin)
      elem(
        hero,
        "p",
        s.origin.title +
          " · 已签收 " +
          s.origin.units +
          " 个站点，共 " +
          s.origin.batches +
          " 批。",
        "scope-callout",
      );
    if (!examples.length && !s.rollback)
      elem(
        hero,
        "p",
        ctx.readonly
          ? "空间维护中，暂不可立案。"
          : "请由空间管理员立案，并指定另一位有权限的同事独立复核。",
      );
    controls(hero, ["import_rollout", "start", "demo"]);
    return;
  }
  if (stale) {
    elem(
      hero,
      "p",
      "签收凭证、项目内容或成员授权已变化。当前变更已停止交接，请由管理员核对后重建。",
      "scope-alert",
    );
    controls(hero, ["archive"]);
    return;
  }
  if (s.handoff) {
    elem(
      hero,
      "p",
      "交接有效至 " +
        date(s.handoff.expires) +
        "。仅供内部测算，尚不构成报价或实施授权。",
      "scope-callout",
    );
    controls(hero, ["handoff"]);
    if (result?.handoff?.stamp === s.handoff.stamp) {
      const list = elem(hero, "ol");
      list.setAttribute("aria-label", "计价条目");
      for (const item of result.handoff.items) elem(list, "li", item.title);
      ui.download("下载内部计价清单", "scope-handoff.json", result.handoff);
    }
    const open = elem(hero, "button", "进入变更报价");
    open.onclick = () => ui.open("estimate");
  }
  if (s.limited) {
    elem(
      hero,
      "p",
      phases[s.phase] + " · 仅经办、测算和复核人员可查看变更依据。",
    );
    return;
  }
  const { summary: stat, lines } = s;
  const chain = (ids) => ids.map((k) => lines[k].title).join(" → ");
  elem(
    hero,
    "strong",
    (s.demo ? "合成演练 · " : "") +
      phases[s.phase] +
      " · 第 " +
      s.cycle +
      " 轮",
    "scope-stage",
  );
  elem(
    hero,
    "p",
    "经办 " +
      name(s.leader.by) +
      " · 复核 " +
      name(s.reviewer.by) +
      " · 答复期限 " +
      date(s.due),
  );
  if (s.source)
    elem(
      hero,
      "p",
      "承接上线签收 · " +
        s.source.units +
        " 个站点 · " +
        s.source.batches +
        " 批",
    );
  const stats = elem(hero, "div", null, "scope-stats");
  for (const [key, value] of [
    ["可计价范围", stat.count + " 项"],
    ["变更投入", stat.added + " 人时"],
    ["原范围投入", stat.included + " 人时"],
    ["额外工期", stat.days == null ? "待测算" : stat.days + " 天"],
  ]) {
    const item = elem(stats, "div");
    elem(item, "small", key);
    elem(item, "strong", value);
  }
  if (stat.critical.length)
    elem(hero, "p", "影响最长的路径 · " + chain(stat.critical));
  if (Object.keys(stat.workload).length)
    elem(
      hero,
      "small",
      "已测算 · " +
        Object.entries(stat.workload)
          .map(([id, h]) => name(id) + " " + h + " 人时")
          .join("　"),
    );
  if (s.issues.length) {
    const issues = fold(
      hero,
      "待补齐 · " + s.issues.length + " 处",
      s.issues.length <= 3,
    );
    const list = elem(issues, "ul");
    for (const issue of s.issues) elem(list, "li", issue);
  }
  if (["overdue", "expired"].includes(s.phase))
    elem(
      hero,
      "p",
      "已停止交接。请先撤回原确认，再按需调整期限并重新取证。",
      "scope-alert",
    );
  if (s.phase === "included")
    elem(
      hero,
      "p",
      "本轮全部工作已在原范围内，无需另行报价。",
      "scope-callout",
    );
  if (s.phase === "review")
    elem(
      hero,
      "p",
      "请 " + name(s.reviewer.by) + " 核对以下材料并独立给出意见。",
      "scope-callout",
    );
  const docs = panel(
    "原约定与客户请求",
    "两侧原文用于逐项核验。已有条目时锁定原文，需先按依赖逆序移除条目才能更换。",
  );
  const compare = elem(docs, "div", null, "scope-pair");
  for (const [key, title] of [
    ["baseline", "交付基线"],
    ["request", "客户请求"],
  ]) {
    const doc = elem(compare, "div");
    elem(doc, "strong", title);
    if (s[key]) {
      const body = fold(doc, s[key].locator, s[key].text.length <= 160);
      elem(body, "p", s[key].text, "scope-text");
    } else elem(doc, "p", "尚待登记");
    controls(doc, [key]);
  }
  if (s.request) {
    const area = panel(
      "范围与影响",
      "额外工期按最长依赖路径估算，未考虑人员排班与节假日。",
    );
    controls(area, ["add"]);
    for (const [id, line] of Object.entries(lines)) {
      const waiting =
        (!!line.question && !line.answer) ||
        (line.kind === "置换" && !line.answer);
      const status = waiting
        ? "待澄清"
        : line.impact
          ? line.impact.hours + " 人时 · " + line.impact.days + " 天"
          : "待测算";
      const box = fold(
        area,
        line.kind + " · " + line.title + " · " + status,
        Object.keys(lines).length <= 3 ||
          (!line.impact && line.owner === ctx.actor),
      );
      const text = elem(box, "div", null, "scope-pair");
      for (const [title, excerpt] of [
        ["原约定", line.before],
        ["客户请求", line.after],
      ]) {
        const item = elem(text, "div");
        elem(item, "small", title);
        elem(item, "p", excerpt);
      }
      elem(box, "p", "判定 · " + line.reason);
      elem(box, "p", "验收 · " + line.test);
      if (line.needs.length)
        elem(
          box,
          "p",
          "前置 · " + line.needs.map((i) => lines[i].title).join("、"),
        );
      if (stat.downstream[id].length)
        elem(
          box,
          "p",
          "变动影响 · " +
            stat.downstream[id].map((i) => lines[i].title).join("、"),
        );
      if (waiting && !line.question)
        elem(box, "p", "置换需先向客户核对停止履行的旧义务。", "scope-alert");
      if (line.question)
        elem(
          box,
          "p",
          "澄清 · " +
            line.question +
            "　" +
            (line.answer
              ? line.answer.text + "（" + line.answer.proof + "）"
              : "待客户答复"),
        );
      const missing = line.needs.filter((k) => !lines[k].impact);
      elem(
        box,
        "p",
        "责任人 · " +
          name(line.owner) +
          (line.impact
            ? "　风险与处置 · " + line.impact.risk
            : missing.length
              ? "　先测算 " + missing.map((i) => lines[i].title).join("、")
              : ""),
      );
      controls(box, ["ask", "answer", "impact", "revise", "drop"], id);
    }
  }
  const approval = panel(
    "客户确认与独立复核",
    "只登记已取得的确认，不代替客户签署。",
  );
  if (s.confirmation) {
    elem(approval, "strong", s.confirmation.proof);
    elem(approval, "p", s.confirmation.excerpt, "scope-text");
    elem(approval, "p", "有效至 " + date(s.confirmation.expires));
  }
  if (s.approval)
    elem(
      approval,
      "p",
      name(s.approval.by) +
        " · " +
        date(s.approval.at) +
        " · " +
        s.approval.note,
      "scope-callout",
    );
  if (s.reviews.length) {
    const trail = fold(
      approval,
      "退回与撤回 · " + s.reviews.length + " 次",
      s.phase === "draft",
    );
    for (const entry of [...s.reviews].reverse()) {
      elem(
        trail,
        "p",
        date(entry.actor.at) +
          " · " +
          name(entry.actor.by) +
          " · " +
          entry.reason,
      );
      if (entry.approval)
        elem(trail, "small", "原核准意见 · " + entry.approval.note);
    }
  }
  controls(approval, [
    "confirm",
    "submit",
    "review",
    "withdraw",
    "extend",
    "archive",
  ]);
}
