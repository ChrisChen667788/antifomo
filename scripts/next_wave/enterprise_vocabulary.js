// Project vocabulary. The inspection field is transient and never persisted here.
const phases = {
  draft: "草稿",
  review: "待复核",
  active: "已生效",
  scheduled: "待启用",
  returned: "已退回",
  expired: "已到期",
  disabled: "已禁用",
  withdrawn: "已撤回",
  reported: "有异议",
  stale: "授权变化",
};
const decisions = {
  approve: "核准",
  reject: "退回",
  disable: "禁用",
  lift: "解除禁用",
  cancel: "撤销送审",
  withdraw: "撤回",
  revise: "修订",
  report: "反馈有误",
};
const labels = {
  term: "项目用语",
  gloss: "团队约定的意思",
  cause: "对应复盘原因",
  purpose: "用途",
  reviewer: "独立复核人",
  origin: "建议来源",
  observed: "之前查成了哪一类",
  begins: "启用时间（留空从核准起生效）",
  expires: "到期时间",
  pattern: "合成样句（用 {词} 代替实际术语）",
  expected: "期望结果",
  note: "复核意见",
  reason: "操作理由",
  issue: "问题类型",
  text: "输入要试查的说法",
};
const hints = {
  propose:
    "输入团队常用的简称，不要粘贴原始问题、合同、姓名或联系方式。仅释义的词不会改变检索结果。",
  sample: "在句中保留一个 {词}。可以模拟常用说法，也可以验证不该命中的说法。",
  revise:
    "保存即停用原映射。换人或授权变化后须重新填写样句，再次回放并交给另一人核准。",
  inspect:
    "只检查本项目已启用的检索词，不查询实际项目资料。本次输入不会进入词表。",
  archive:
    "释放本项目的名称及一个名额。只保留归档摘要，旧编号不复用。请确认已不再需要原词条。",
  conflicts: "检查重名和互相包含的词。词条停用后仍保留原名，可由原提议人修订。",
  report:
    "提交后立即暂停这个词，提议人必须重新核对和送审。请先确认不是输入错误。",
  disable: "禁用后禁止检索、重提和修订。解除禁用后仍需重新复核。",
  withdraw: "撤回后旧映射立即停用，重新发布前需另行复核。",
  reset: "将归档原轮次摘要，原词表不再可用。请按新项目口径重新立项。",
  decide: "请确认范围、用途和样句一致。对应原因只在本项目生效。",
};
const element = (root, tag, value, cls) => {
  const el = document.createElement(tag);
  if (value != null) el.textContent = value;
  if (cls) el.className = cls;
  root.append(el);
  return el;
};
function disclosure(parent, title, opened = false) {
  const box = element(parent, "details");
  box.open = opened;
  element(box, "summary", title);
  return box;
}
function button(parent, label, callback, cls) {
  const b = element(parent, "button", label, cls);
  b.type = "button";
  b.onclick = callback;
  return b;
}
const date = (value) =>
  new Date(value).toLocaleString("zh-CN", {
    dateStyle: "medium",
    timeStyle: "short",
  });
const options = (values) => Object.fromEntries(values.map((x) => [x, x]));
function field(form, k, cmd, s, ctx) {
  const label = element(form, "label", labels[k]);
  const reviewer = ctx.editors.filter(
    (x) =>
      x !== ctx.actor &&
      (ctx.admins.includes(ctx.actor) || ctx.admins.includes(x)),
  );
  const sets = {
    reviewer: Object.fromEntries(
      reviewer.map((id) => [id, ctx.names[id] + " · " + id.slice(0, 8)]),
    ),
    purpose: options(s.purposes),
    cause: s.causes,
    observed: { "": "请选择原类别", ...s.causes },
    origin: options(s.origins),
    expected: { true: "应命中", false: "应排除" },
    issue: options(s.reports),
  };
  const multiline = ["reason", "note", "gloss", "text"].includes(k);
  const input = element(
    label,
    sets[k] ? "select" : multiline ? "textarea" : "input",
  );
  input.name = k;
  input.autocomplete = "off";
  input.required = k !== "begins";
  if (sets[k]) {
    for (const [value, caption] of Object.entries(sets[k]))
      element(input, "option", caption).value = value;
  } else if (["begins", "expires"].includes(k)) {
    input.type = "datetime-local";
    input.step = "1";
    if (cmd[k]) {
      const t = new Date(cmd[k]);
      input.value = new Date(t.getTime() - t.getTimezoneOffset() * 60000)
        .toISOString()
        .slice(0, 19);
    }
    return () => (input.value ? new Date(input.value).toISOString() : "");
  } else {
    if (multiline) input.rows = 2;
    input.maxLength =
      { pattern: 100, gloss: 160, term: 52, text: 400 }[k] || 200;
    input.placeholder =
      {
        term: "例如 银杏返场",
        gloss: "描述该说法在当前项目的具体含义",
        pattern: "请找{词}的项目复盘",
        text: "有没有银杏返场的记录？",
      }[k] || "";
  }
  input.value = String(cmd[k]);
  return () => (k === "expected" ? input.value === "true" : input.value.trim());
}
function control(host, { cmd, label }, s, ctx, ui) {
  const keys = Object.keys(cmd).filter((k) => Object.hasOwn(labels, k));
  if (!keys.length) {
    button(
      host,
      label,
      () => ui.send(label, cmd),
      ["submit", "check"].includes(cmd.action) ? "primary" : "",
    );
    return;
  }
  const box = disclosure(host, label);
  const form = element(box, "form");
  if (hints[cmd.action]) element(form, "p", hints[cmd.action]);
  const fields = keys.map((k) => [k, field(form, k, cmd, s, ctx)]);
  const input = (k) => form.elements.namedItem(k);
  if (input("origin")) {
    const set = () => {
      const other = input("observed");
      other.disabled = input("origin").value !== "错查";
      other.closest("label").hidden = other.disabled;
      if (other.disabled) other.value = "";
      other.setCustomValidity(
        !other.disabled && input("cause").value === other.value
          ? "错查类别须与目标原因不同"
          : "",
      );
    };
    form.addEventListener("change", set);
    set();
  }
  if (input("expires"))
    element(
      form,
      "small",
      "按设备时区填写 · " +
        Intl.DateTimeFormat().resolvedOptions().timeZone +
        " · 最长 365 天",
    );
  if (input("pattern")) {
    const x = input("pattern");
    const demo = element(form, "p", null, "vocab-example");
    const term = s.rows.find((r) => r.id === cmd.id).term;
    const show = () => {
      const valid = x.value.split("{词}").length === 2;
      x.setCustomValidity(valid ? "" : "句中需要且只需要一个 {词}");
      demo.textContent = valid
        ? "回放预览 · " + x.value.replace("{词}", term)
        : "请保留一个 {词} 占位符";
    };
    x.oninput = show;
    show();
  }
  const risky =
    cmd.approve === false ||
    ["reset", "disable", "withdraw", "report", "archive"].includes(cmd.action);
  element(form, "button", label, risky ? "vocab-warning" : "primary").type =
    "submit";
  form.onsubmit = (e) => {
    e.preventDefault();
    const next = { ...cmd };
    for (const [k, read] of fields) next[k] = read();
    ui.send(label, next);
  };
}
export function render({ state: s, ctx, examples, result }, ui) {
  const name = (id) => ctx.names[id] || "授权已变更";
  const panel = (title, description) => {
    const section = document.createElement("section");
    section.className = "af-vocabulary";
    element(section, "h2", title);
    if (description) element(section, "p", description);
    ui.mount(section);
    return section;
  };
  function controls(root, actions, id, sample) {
    for (const e of examples) {
      if (
        actions.includes(e.cmd.action) &&
        e.cmd.id === id &&
        e.cmd.sample === sample
      )
        control(root, e, s, ctx, ui);
    }
  }
  function report(host, data) {
    const stat = element(host, "div", null, "vocab-example");
    stat.setAttribute("role", "status");
    element(
      stat,
      "strong",
      data.total
        ? "回放通过 " + data.passed + " / " + data.total + " 条"
        : "当前没有生效的检索词",
    );
    if (data.errors.length) {
      const terms = Object.fromEntries(s.rows.map((r) => [r.id, r.term]));
      for (const e of data.errors.slice(0, 8)) {
        element(
          stat,
          "p",
          (terms[e.id] || "关联词") +
            " · 第 " +
            e.example +
            " 条 · " +
            (e.expected ? "应命中本词" : "应排除") +
            "，实际" +
            (e.found.length
              ? "命中 " + e.found.map((i) => terms[i] || "关联词").join("、")
              : "未命中"),
          "vocab-warning",
        );
      }
      if (data.errors.length > 8)
        element(stat, "p", "另有 " + (data.errors.length - 8) + " 条未通过");
    }
  }
  const main = panel(
    "项目术语",
    "把团队常用说法与复盘原因关联。只有独立核准且在有效期内的检索词会参与查询。",
  );
  if (s.status !== "open") {
    element(
      main,
      "p",
      s.status === "rollback"
        ? "时间早于最近操作，暂停检索增强和编辑，请先校时。"
        : "项目依据已变化，旧词表已停用。请管理员核对后重建。",
      "vocab-warning",
    );
    controls(main, ["reset"]);
    return;
  }
  const mine = (row) =>
    (row.phase === "review" && row.reviewer) ||
    (row.owner &&
      ["draft", "expired", "stale", "returned", "reported"].includes(
        row.phase,
      ));
  const searchable = (row) =>
    row.phase === "active" && row.purpose === "检索与释义";
  const summary = element(main, "div", null, "vocab-metrics");
  for (const [key, value] of [
    ["可检索", s.enabled],
    ["仅释义", (s.counts.active || 0) - s.enabled],
    ["待我处理", s.rows.filter(mine).length],
  ]) {
    const cell = element(summary, "div");
    element(cell, "small", key);
    element(cell, "strong", value);
  }
  if (s.full)
    element(
      main,
      "p",
      "已达 40 个名额。管理员可以归档已撤回、过期或授权失效的词条。仍在使用的词须先撤回。",
    );
  if (ctx.readonly) element(main, "p", "维护期间只可查阅或试查。");
  controls(main, ["propose", "conflicts", "inspect", "evaluate"]);
  if (result?.action === "evaluate") report(main, result.evaluation);
  if (result?.action === "conflicts") {
    const block = element(main, "div", null, "vocab-example");
    block.setAttribute("role", "status");
    if (!result.conflicts.length)
      element(block, "strong", "未发现重名或相互包含的词条");
    for (const x of result.conflicts)
      element(block, "p", x.term + " · " + x.type);
  }
  if (result?.action === "inspect") {
    const block = element(main, "div", null, "vocab-example");
    block.setAttribute("role", "status");
    element(
      block,
      "strong",
      result.hits.length ? "当前映射" : "未命中项目术语",
    );
    for (const h of result.hits)
      element(block, "p", h.term + " → " + s.causes[h.cause]);
    if (result.excluded.length)
      element(block, "p", "按否定表达排除 · " + result.excluded.join("、"));
  }
  if (s.retired?.length) {
    const retired = disclosure(
      main,
      "本轮已归档 · 最近 " + s.retired.length + " 项",
    );
    for (const item of [...s.retired].reverse()) {
      element(
        retired,
        "p",
        item.id +
          " · 修订 " +
          item.revision +
          " · " +
          date(item.at) +
          " · " +
          item.reason,
      );
    }
  }
  if (s.archives.length) {
    const box = disclosure(main, "归档轮次 · " + s.archives.length);
    for (const cycle of s.archives)
      element(
        box,
        "p",
        "第 " +
          cycle.cycle +
          " 轮 · " +
          cycle.count +
          " 项 · " +
          date(cycle.at) +
          " · " +
          cycle.reason,
      );
  }
  if (!s.rows.length) {
    element(
      main,
      "p",
      examples.some((e) => e.cmd.action === "propose")
        ? "暂时没有词条。先提议常用说法，补充合成样句并检查组合影响，再交给同事复核。"
        : "暂无可见词条。提议需要另一位有权限的同事参与核准。",
    );
    return;
  }
  const list = panel(
    "术语与复核",
    "可随时撤回。到期、授权变化或收到错误反馈后立即停止使用。",
  );
  const query = element(element(list, "label", "查找项目用语"), "input");
  query.type = "search";
  query.placeholder = "按用语、含义或原因筛选";
  query.autocomplete = "off";
  const bar = element(list, "div", null, "vocab-filters");
  const groups = {
    全部: () => true,
    待我处理: mine,
    可检索: searchable,
    已停用: (r) =>
      ["stale", "withdrawn", "reported", "expired", "disabled"].includes(
        r.phase,
      ),
  };
  let filter = "全部";
  const tabs = Object.keys(groups).map((key) =>
    button(bar, key, () => {
      filter = key;
      update();
    }),
  );
  const noMatch = element(list, "p", "没有符合条件的术语。请更换筛选条件。");
  const records = s.rows.map((row) => {
    const id = row.id;
    const card = disclosure(
      list,
      row.term + " · " + phases[row.phase],
      s.rows.length === 1 ||
        (mine(row) && s.rows.length <= 5) ||
        result?.id === id,
    );
    card.className = "vocab-entry";
    element(
      card,
      "strong",
      s.causes[row.cause] + " · " + row.purpose,
      "vocab-cause",
    );
    element(card, "p", row.gloss);
    if (row.author) {
      element(
        card,
        "p",
        row.origin +
          (row.observed ? "（原查为 " + s.causes[row.observed] + "）" : "") +
          " · 提议 " +
          name(row.author.by) +
          " · 复核 " +
          name(row.assigned.by),
      );
      element(
        card,
        "small",
        "修订 " +
          row.revision +
          " · " +
          (row.begins ? date(row.begins) : "核准时") +
          " 至 " +
          date(row.expires),
      );
      if (row.phase === "reported")
        element(
          card,
          "p",
          "有人反馈口径不准确，已暂停。请核对并修订。",
          "vocab-warning",
        );
      if (row.phase === "review" && !row.fresh)
        element(
          card,
          "p",
          "检索词表已变化。请撤销送审或退回，再检查组合影响。",
          "vocab-warning",
        );
      if (row.history.length) {
        const past = disclosure(
          card,
          "变更记录 · " + row.history.length,
          ["returned", "reported"].includes(row.phase),
        );
        for (const e of [...row.history].reverse())
          element(
            past,
            "p",
            date(e.at) +
              " · " +
              name(e.by) +
              " · " +
              decisions[e.action] +
              " · " +
              e.reason +
              "（" +
              s.causes[e.cause] +
              "）",
          );
      }
      if (["draft", "review"].includes(row.phase)) {
        const cases = element(card, "div", null, "vocab-cases");
        element(cases, "b", "回放样句");
        element(
          cases,
          "p",
          "默认 2 条 · 「有没有" +
            row.term +
            "的记录」应命中，「别看" +
            row.term +
            "的情况」应排除。",
        );
        for (const [k, x] of Object.entries(row.samples)) {
          const item = element(cases, "div", null, "vocab-row");
          element(
            item,
            "span",
            (x.expected ? "应命中" : "应排除") +
              " · " +
              x.pattern.replace("{词}", row.term),
          );
          controls(item, ["discard"], id, k);
        }
        if (!Object.keys(row.samples).length)
          element(cases, "p", "还需添加至少一条合成样句。");
        controls(cases, ["sample"], id);
        if (row.check) {
          report(cases, row.check);
          if (!row.fresh && !row.check.errors.length)
            element(
              cases,
              "p",
              "检查结果已过期，需重新回放。",
              "vocab-warning",
            );
        }
        controls(cases, ["check", "submit", "decide", "cancel"], id);
      }
    } else element(card, "small", "到期 " + date(row.expires));
    controls(
      card,
      ["report", "revise", "withdraw", "disable", "lift", "archive"],
      id,
    );
    return { card, row };
  });
  function update() {
    const normalize = (t) =>
      t.normalize("NFKC").trim().toLowerCase().replace(/\s+/g, " ");
    for (const tab of tabs)
      tab.setAttribute("aria-pressed", String(tab.textContent === filter));
    for (const { card, row } of records)
      card.hidden =
        !groups[filter](row) ||
        !normalize(
          [row.term, row.gloss, s.causes[row.cause]].join(" "),
        ).includes(normalize(query.value));
    noMatch.hidden = records.some((x) => !x.card.hidden);
  }
  query.oninput = update;
  update();
}
