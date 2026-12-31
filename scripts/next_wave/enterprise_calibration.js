// Corrections use fresh operator-bound commands. No query prefill or local storage.
const phases = {
  draft: "待验证",
  review: "待复核",
  returned: "已退回",
  trial: "两人试用",
  active: "已启用",
  reported: "误判停用",
  disabled: "已禁用",
  withdrawn: "已撤回",
  expired: "已过期",
  stale: "授权变化",
};
const actions = {
  feedback: "标记错误",
  revise: "修订口径",
  sample: "补充样本",
  discard: "移除样本",
  check: "验证修订",
  submit: "提交复核",
  decide: "核准试用",
  reject: "退回补正",
  cancel: "撤销送审",
  report: "记录反馈",
  promote: "正式启用",
  share: "同意跨项目提示",
  unshare: "停止跨项目提示",
  withdraw: "撤回修订",
  disable: "禁用规则",
  lift: "解除禁用",
};
const labels = {
  role: "适用岗位",
  phrase: "去敏短语",
  observed: "原来查到",
  expected: "应该查到",
  reviewer: "独立复核人",
  expires: "到期时间",
  positive: "样本用途",
  reason: "核对结论",
  verdict: "实际效果",
  text: "临时试查",
  sanitized: "已改写为通用说法，不含原问、客户名称或个人信息",
};
const hints = {
  feedback:
    "另写 3 至 12 字的通用说法，只用汉字、英文字母或空格。漏查时原类别留空，误收时目标类别留空。",
  sample:
    "正例用包含短语的另一种说法。反例可以是相似但不应触发的情形。请勿粘贴客户原话。",
  revise: "保存后立即停用当前版。换复核人或授权变化时，需要重新补充样本。",
  inspect: "只试查当前可用的修订。输入不会写入反馈记录，也不会查询客户资料。",
  share:
    "提议人、复核人都同意后，仅向同时有权访问两边项目的同岗位查询提示分类。至少两个来源一致才会提示，不会展示原词和例句，也不会自动套用。",
  report: "请先在对应岗位实际试查。任何误判都会立即停用本条规则。",
  decide: "核对岗位、分类及正反例后再决定。核准后仅你与提议人可以试用。",
  disable: "立即停止使用并禁止修订。解除禁用后仍须重新验证。",
  withdraw: "所选修订立即停用，需要重新审核才能生效。",
  retire: "仅保留归档摘要，释放当前名额和短语。",
  reset: "按新的项目依据清空当前规则，保留原轮次摘要。",
  lift: "解除后仍处于撤回状态，须重新送审才能启用。",
};
function el(parent, tag, value, cls) {
  const node = document.createElement(tag);
  if (value != null) node.textContent = value;
  if (cls) node.className = cls;
  parent.append(node);
  return node;
}
function fold(root, title, open = false) {
  const box = el(root, "details");
  box.open = open;
  el(box, "summary", title);
  return box;
}
function button(parent, title, run, cls) {
  const b = el(parent, "button", title, cls);
  b.type = "button";
  b.onclick = run;
  return b;
}
const date = (time) =>
  new Date(time).toLocaleString("zh-CN", {
    dateStyle: "medium",
    timeStyle: "short",
  });
const options = (items) => Object.fromEntries(items.map((x) => [x, x]));
function control(root, { cmd, label }, { ctx, state: s }, ui, row) {
  const op = cmd.action;
  const keys = Object.keys(cmd).filter((k) => Object.hasOwn(labels, k));
  if (!keys.length && !hints[op]) {
    const b = button(
      root,
      label,
      () => ui.send(label, cmd),
      ["submit", "promote", "check"].includes(op) ? "primary" : "",
    );
    b.dataset.op = op;
    return;
  }
  const box = fold(root, label);
  box.dataset.op = op;
  const form = el(box, "form");
  form.autocomplete = "off";
  el(form, "p", hints[op]);
  const admins = ctx.admins;
  const peers = ctx.editors.filter(
    (id) =>
      id !== ctx.actor && (admins.includes(ctx.actor) || admins.includes(id)),
  );
  const menus = {
    role: options(s.roles),
    observed: { "": "未查到相关类别", ...s.causes },
    expected: { "": "应该去掉原类别", ...s.causes },
    reviewer: Object.fromEntries(
      peers.map((id) => [
        id,
        (ctx.names[id] || "成员") + " · " + id.slice(0, 8),
      ]),
    ),
    positive: { true: "正例 · 应触发修订", false: "反例 · 不应触发" },
    reason: cmd.approve ? options([cmd.reason]) : options(s.reasons),
    verdict: options(s.verdicts.slice(row?.recorded ? 1 : 0)),
  };
  const inputs = {};
  for (const key of keys) {
    if (op === "revise" && ["role", "phrase"].includes(key)) continue;
    const line = el(form, "label", key === "sanitized" ? null : labels[key]);
    const input = el(line, menus[key] ? "select" : "input");
    inputs[key] = input;
    input.name = key;
    input.required = !["observed", "expected"].includes(key);
    if (menus[key]) {
      for (const [value, title] of Object.entries(menus[key]))
        el(input, "option", title).value = value;
      input.value = String(cmd[key]);
    } else if (key === "sanitized") {
      line.className = "cal-consent";
      input.type = "checkbox";
      el(line, "span", labels[key]);
    } else if (key === "expires") {
      input.type = "datetime-local";
      const t = new Date(cmd[key]);
      input.value = new Date(t.getTime() - t.getTimezoneOffset() * 60000)
        .toISOString()
        .slice(0, 16);
      el(line, "small", "设备时区 · 最长 180 天");
    } else if (key === "phrase") {
      input.minLength = 3;
      input.maxLength = 12;
      input.placeholder =
        op === "sample" ? "例如 白鹭折返补测" : "例如 白鹭折返";
      input.oninput = () => {
        const plain = input.value
          .normalize("NFKC")
          .trim()
          .toLowerCase()
          .replace(/\s+/g, " ");
        input.setCustomValidity(
          /^[a-z\u3400-\u9fff ]{3,12}$/.test(plain) && plain !== row?.phrase
            ? ""
            : "另写 3 至 12 字的通用说法，样本请与短语区分。",
        );
      };
    } else {
      input.placeholder = "例如 白鹭折返有没有案例";
      input.maxLength = 160;
    }
  }
  if (inputs.observed) {
    const check = () =>
      inputs.expected.setCustomValidity(
        inputs.observed.value === inputs.expected.value
          ? "请至少选择一个类别，并让两个类别不同。"
          : "",
      );
    inputs.observed.onchange = inputs.expected.onchange = check;
    check();
  }
  if (inputs.positive) {
    const note = el(form, "small");
    inputs.positive.onchange = () => {
      note.textContent =
        inputs.positive.value === "true"
          ? "正例应能匹配「" + row.phrase + "」。"
          : "包含「" + row.phrase + "」的反例会成为例外条件。";
    };
    inputs.positive.onchange();
  }
  const risky =
    ["withdraw", "retire", "disable", "reset"].includes(op) ||
    cmd.approve === false;
  el(form, "button", label, risky ? "cal-alert" : "primary").type = "submit";
  form.onsubmit = (event) => {
    event.preventDefault();
    const next = { ...cmd };
    for (const [key, input] of Object.entries(inputs)) {
      next[key] =
        key === "sanitized"
          ? input.checked
          : key === "positive"
            ? input.value === "true"
            : key === "expires"
              ? new Date(input.value).toISOString()
              : input.value.trim();
    }
    ui.send(label, next);
  };
}
function evaluation(root, data) {
  const result = el(root, "div", null, "cal-result");
  result.setAttribute("role", "status");
  el(result, "b", "规则回放通过 " + data.passed + " / " + data.total + " 条");
  const related = data.errors.filter((x) => x === "关联规则").length;
  const errors = data.errors.filter((x) => x !== "关联规则");
  if (errors.length)
    el(
      result,
      "p",
      "请核对 " + errors.join("、") + "，检查正例是否命中或与反例冲突。",
      "cal-alert",
    );
  if (related)
    el(
      result,
      "p",
      "影响另有 " + related + " 条关联样本，请调整说法和类别。",
      "cal-alert",
    );
}
export function render(view, ui) {
  const { state: s, ctx, examples, result } = view;
  const section = document.createElement("section");
  section.className = "af-calibration";
  ui.mount(section);
  const who = (id) => ctx.names[id] || "原成员";
  function controls(parent, actions, row, sample) {
    for (const e of examples)
      if (
        actions.includes(e.cmd.action) &&
        e.cmd.id === row?.id &&
        e.cmd.sample === sample
      )
        control(parent, e, view, ui, row);
  }
  el(section, "h2", "项目反馈学习");
  if (s.status !== "open") {
    el(
      section,
      "p",
      s.status === "rollback"
        ? "当前时间早于上次操作，校时后再试。"
        : "项目依据变化，旧规则已停用。请管理员核实后重建。",
      "cal-alert",
    );
    controls(section, ["reset"]);
    return;
  }
  el(
    section,
    "p",
    "用去敏短语纠正本项目的检索分类。按岗位生效，手动选定的类别优先。",
  );
  const pending = (r) =>
    (r.owner &&
      ["draft", "returned", "reported", "expired", "stale"].includes(
        r.phase,
      )) ||
    (r.reviewer && r.phase === "review") ||
    (r.phase === "trial" &&
      ((!r.recorded && (r.owner || r.reviewer)) || (r.ready && r.reviewer)));
  const counts = el(section, "div", null, "cal-counts");
  for (const [label, n] of [
    ["待我处理", s.rows.filter(pending).length],
    ["可试用", s.trial],
    ["已启用", s.enabled],
  ]) {
    const block = el(counts, "div");
    el(block, "small", label);
    el(block, "strong", n);
  }
  if (ctx.readonly) el(section, "p", "维护期间仅可查看、试查及回放。");
  if (s.full)
    el(
      section,
      "p",
      "已达 " +
        s.limit +
        " 条上限，管理员可以归档已撤回、到期或授权失效的记录。",
    );
  controls(section, ["feedback", "inspect", "replay"]);
  if (result?.action === "inspect") {
    const block = el(section, "div", null, "cal-result");
    block.setAttribute("role", "status");
    const names = (keys) => keys.map((k) => s.causes[k]).join("、");
    if (!result.add.length && !result.remove.length)
      el(block, "b", "本次没有需要调整的类别");
    if (result.add.length) el(block, "p", "补入类别 · " + names(result.add));
    if (result.remove.length)
      el(block, "p", "移除类别 · " + names(result.remove));
  }
  if (result?.action === "replay") evaluation(section, result.evaluation);
  if (s.retired.length || s.archives.length) {
    const archive = fold(section, "归档摘要");
    for (const e of [...s.archives, ...s.retired].reverse()) {
      el(
        archive,
        "p",
        (e.id
          ? e.id + " · " + phases[e.phase]
          : "第 " + e.cycle + " 轮 · " + e.count + " 条") +
          " · " +
          who(e.by) +
          " · " +
          date(e.at) +
          " · " +
          e.reference.slice(0, 12),
      );
    }
  }
  if (!s.rows.length) {
    el(
      section,
      "p",
      examples.some((e) => e.cmd.action === "feedback")
        ? "从一次漏查或错查开始。补充一条正例和一条反例，验证通过后交给同事复核。"
        : "暂无可见的修订。独立复核需要两位可编辑成员，其中至少一位是管理员。",
      "cal-result",
    );
    return;
  }
  const list = el(section, "div", null, "cal-list");
  const filters = el(list, "div", null, "cal-filters");
  const groups = {
    全部: () => true,
    待我处理: pending,
    使用中: (r) => ["trial", "active"].includes(r.phase),
    已停用: (r) =>
      ["reported", "expired", "stale", "disabled", "withdrawn"].includes(
        r.phase,
      ),
  };
  let group = "全部";
  const tabs = Object.keys(groups).map((name) =>
    button(filters, name, () => {
      group = name;
      update();
    }),
  );
  const none = el(list, "p", "这里暂时没有修订。");
  const rows = s.rows.map((r) => {
    const title = r.phrase ? r.role + " · " + r.phrase : r.id;
    const card = fold(
      list,
      title +
        " · " +
        (r.phase === "draft" && r.fresh ? "可送审" : phases[r.phase]),
      s.rows.length === 1 ||
        r.id === result?.id ||
        (s.rows.length <= 4 && pending(r)),
    );
    card.className = "cal-record";
    card.dataset.id = r.id;
    if (r.phrase) {
      const route = el(card, "div", null, "cal-route");
      el(route, "span", s.causes[r.observed] || "漏查");
      el(route, "span", "→");
      el(route, "b", s.causes[r.expected] || "移除原类别");
      el(
        card,
        "small",
        r.id + " · 第 " + r.revision + " 版 · " + date(r.expires) + " 到期",
      );
    }
    if (r.author) {
      el(card, "p", "提议 " + who(r.author) + " · 复核 " + who(r.assigned));
      if (r.phase === "trial")
        el(
          card,
          "p",
          "仅提议人和复核人可用。请各自试查，双方确认后由复核人正式启用。",
        );
      if (r.phase === "reported")
        el(
          card,
          "p",
          "已收到误判反馈，规则停止生效。请核对原因，修订后重新验证。",
          "cal-alert",
        );
      if (r.phase === "stale")
        el(
          card,
          "p",
          "原授权失效。提议人可在原授权仍有效时另选复核人，或由管理员归档后重新登记。",
          "cal-alert",
        );
      const expanded = ["draft", "review"].includes(r.phase);
      const cases = fold(card, "正反例与验证", expanded);
      const values = Object.entries(r.samples);
      el(
        cases,
        "small",
        "正反例各至少一条，最多 " +
          s.capacity +
          " 条。另检查短语本身和否定表达。",
      );
      for (const [key, v] of values) {
        const part = el(cases, "div", null, "cal-sample");
        el(
          part,
          "span",
          key + " · " + (v.positive ? "正例" : "反例") + " · " + v.phrase,
        );
        controls(part, ["discard"], r, key);
      }
      controls(cases, ["sample"], r);
      if (r.check) {
        evaluation(cases, r.check);
        if (
          !r.fresh &&
          !r.check.errors.length &&
          ["draft", "review", "trial"].includes(r.phase)
        )
          el(
            card,
            "p",
            "关联规则已变化。请撤销送审或重新修订，再次验证。",
            "cal-alert",
          );
      }
      controls(cases, ["check", "submit", "decide", "cancel"], r);
      const history = fold(
        card,
        "反馈与修订记录 · " + r.history.length,
        ["returned", "reported"].includes(r.phase),
      );
      for (const event of [...r.history].reverse()) {
        const line = el(history, "div", null, "cal-log");
        el(
          line,
          "b",
          actions[event.action] + (event.reason ? " · " + event.reason : ""),
        );
        el(
          line,
          "small",
          date(event.at) +
            " · " +
            who(event.by) +
            " · 第 " +
            event.revision +
            " 版 · " +
            event.reference.slice(0, 12),
        );
      }
    }
    if (r.phase === "trial" && r.author)
      el(card, "p", "试用确认 " + r.confirmed + " / 2", "cal-result");
    if (r.phase === "active")
      el(card, "p", "启用后确认有效 " + r.confirmed + " 人，误判将立即停用。");
    if (r.share_votes !== undefined)
      el(
        card,
        "p",
        "跨项目提示 · " +
          (r.share_votes === 2
            ? "已同意共享分类，可随时停止"
            : "已同意 " + r.share_votes + " / 2，暂不共享"),
        "cal-result",
      );
    controls(
      card,
      [
        "report",
        "promote",
        "share",
        "unshare",
        "revise",
        "withdraw",
        "disable",
        "lift",
        "retire",
      ],
      r,
    );
    return { card, r };
  });
  function update() {
    for (const tab of tabs)
      tab.setAttribute("aria-pressed", String(tab.textContent === group));
    for (const { card, r } of rows) card.hidden = !groups[group](r);
    none.hidden = rows.some((x) => !x.card.hidden);
  }
  update();
}
