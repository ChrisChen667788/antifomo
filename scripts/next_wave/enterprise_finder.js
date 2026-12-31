// Only categorical filters are bookmarked. Question drafts die with the view.
const node = (tag, text, cls) => {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text;
  if (cls) e.className = cls;
  return e;
};
function button(text, fn) {
  const b = node("button", text);
  b.type = "button";
  b.onclick = fn;
  return b;
}
const routes = {
  phrase: "直接命中",
  pattern: "语境判断",
  similar: "相近说法",
  semantic: "本地向量",
  learned: "本地分类器",
  project: "项目术语",
  selected: "手动选择",
  reviewed: "已复核反馈",
  relation: "业务关系",
  event: "事件与约束",
  balance: "数值与口径",
};
function eventSummary(result, state, types) {
  const { events, operations = [] } = result;
  const panel = node("details", undefined, "ff-events");
  const names = {
    prior: "此前",
    next: "后续",
    closed: "实际进展",
    current: "",
    external: "外部",
    team: "团队",
    unspecified: "",
    terms: "约定范围",
    cost: "预算与实耗",
    access: "前置资源",
    asset: "可用资产",
    labor: "人力与时间",
    acceptance: "质量与验收",
    other: "",
    reason: "原因",
    consequence: "影响",
    condition: "前提",
    independent: "",
  };
  panel.append(
    node(
      "summary",
      "判断依据 · " +
        events.length +
        " 个分句" +
        (operations.length ? " · 含核算步骤" : ""),
    ),
  );
  const rows = node("ol");
  for (const ev of events) {
    const row = node("li");
    const parts = [ev.link, ev.period, ev.actor, ev.object]
      .map((k) => names[k])
      .filter(Boolean);
    const tags = ev.causes.map((k) => state.causes[k]);
    const skip =
      (result.segments || []).find((s) => s.part === ev.part)?.excluded || [];
    const title = tags.join("、") || types[ev.kind] || "补充信息";
    row.append(node("strong", title));
    if (skip.length)
      parts.push("不计入" + skip.map((k) => state.causes[k]).join("、"));
    if (parts.length) row.append(node("span", parts.join(" · ")));
    rows.append(row);
  }
  panel.append(rows);
  if (operations.length) {
    const steps = node("div", undefined, "ff-proof");
    steps.append(node("strong", "核算步骤"));
    for (const step of operations) steps.append(node("p", step));
    panel.append(steps);
  }
  return panel;
}
const hints = {
  unknown: "还不能判断原因。试着讲清谁在等什么，或直接选上方的分类。",
  no_evidence: "按当前分类未找到授权复盘。可调整分类后重查。",
  filtered: "这个结果条件下暂无记录。可以切换到「全部结果」。",
};
const feedback = {
  unavailable: "本地模型暂不可用，已按普通检索处理。",
  disagreement: "两种检索意见不同，请手动选分类。",
  abstained: "相似度不足，请核对分类。",
};
export function render({ state: s, ctx, result: r }, ui, question = "") {
  const root = node("div", undefined, "af-finder");
  const top = node("div", undefined, "ff-row");
  top.append(
    node("h2", "找项目经验"),
    node(
      "span",
      s.terms + " 个项目术语 · " + (s.enabled ? "已配置本地向量" : "本地检索"),
      "ff-muted",
    ),
  );
  const form = node("form");
  form.dataset.live = "true";
  const prompts = node("div", undefined, "ff-line");
  const q = node("input");
  q.type = "search";
  q.value = question;
  q.autocomplete = "off";
  q.name = "question";
  q.maxLength = 160;
  q.placeholder = "例如，客户想免费多加两家门店";
  q.setAttribute("aria-label", "用日常说法提问");
  const submit = node("button", "查找经验", "primary");
  submit.type = "submit";
  prompts.append(q, submit);
  const choices = node("div", undefined, "ff-picks");
  choices.setAttribute("role", "group");
  choices.setAttribute("aria-label", "手动选择一个或多个分类");
  const picked = new Set();
  let resultView;
  function invalidate() {
    if (resultView && s.reliable) resultView.hidden = true;
  }
  const controls = node("div", undefined, "ff-line");
  function menu(name, label, values) {
    const l = node("label", label);
    const e = node("select");
    e.name = name;
    for (const v of values) e.append(node("option", v));
    e.value = r?.[name] || values[0];
    l.append(e);
    controls.append(l);
    return e;
  }
  const role = menu("role", "岗位", s.roles),
    outcome = menu("outcome", "复盘结果", s.outcomes);
  const spec = () => ({
    role: role.value,
    selected: [...picked].sort(),
    outcome: outcome.value,
  });
  const pinned = (f) =>
    s.filters.some(
      (row) =>
        row.role === f.role &&
        row.outcome === f.outcome &&
        row.selected.join() === f.selected.join(),
    );
  const save = button("保存筛选", () =>
    ui.send("保存筛选", { action: "save", ...spec() }),
  );
  if (!ctx.readonly) controls.append(save);
  function refresh() {
    for (const b of choices.children)
      b.setAttribute("aria-pressed", String(picked.has(b.value)));
    save.disabled = !picked.size || pinned(spec()) || s.filters.length >= 8;
    save.textContent = pinned(spec())
      ? "已保存"
      : s.filters.length >= 8
        ? "已存满 8 组"
        : "保存筛选";
    q.required = !picked.size;
    submit.disabled = !picked.size && !q.value.trim();
  }
  for (const [id, label] of Object.entries(s.causes)) {
    const b = button(label, () => {
      invalidate();
      if (picked.has(id)) picked.delete(id);
      else picked.add(id);
      refresh();
    });
    b.value = id;
    choices.append(b);
  }
  q.oninput = () => {
    invalidate();
    picked.clear();
    refresh();
  };
  role.onchange = outcome.onchange = () => {
    invalidate();
    refresh();
  };
  if (r?.routes)
    for (const [k, v] of Object.entries(r.routes))
      if (v === "selected") picked.add(k);
  const mode = node(
    "p",
    "也可直接选分类，可多选。选中时只查分类，继续打字可切回提问。",
    "ff-muted",
  );
  form.append(prompts, mode, choices, controls);
  form.onsubmit = (event) => {
    event.preventDefault();
    if (submit.disabled) return;
    ui.send("查找经验", {
      action: "query",
      ...spec(),
      question: picked.size ? "" : q.value.trim(),
    });
  };
  refresh();
  root.append(top, form);
  if (r?.routes) {
    const out = node("div", undefined, "ff-results");
    resultView = out;
    out.tabIndex = -1;
    out.setAttribute("role", "region");
    out.setAttribute("aria-label", "经验检索结果");
    const title = node("div", undefined, "ff-row");
    title.append(
      node("h3", r.role + " · " + r.outcome),
      node("span", r.cards.length + " 类可参考", "ff-muted"),
    );
    out.append(title);
    if (s.semantic && r.segments) {
      const panel = node("div", undefined, "ff-details");
      const guide = r.guidance;
      const types = {
        field: "界面与字段",
        report: "报表与记录",
        definition: "术语解释",
        unrelated: "其他事项",
        business: "项目事项",
        uncertain: "意图待确认",
      };
      const diagnosis = node(
        "h3",
        r.matched.length
          ? "已识别 " + r.matched.join("、")
          : guide?.origin === "quantity"
            ? "数量核对"
            : guide
              ? types[guide.kind]
              : "暂时无法确定分类",
      );
      panel.append(diagnosis);
      if (guide && (!r.matched.length || guide.reason.includes("略过")))
        panel.append(node("p", guide.reason, "ff-muted"));
      if (r.comparison?.status && r.comparison.status !== "absent") {
        const title = {
          equal: "持平",
          different: "存在差额",
          ambiguous: "口径待确认",
        }[r.comparison.status];
        panel.append(
          node("p", title + " · " + r.comparison.basis, "ff-balance"),
        );
      }
      if (r.transitions?.length) {
        const changes = node("section", undefined, "ff-changes");
        changes.setAttribute("aria-label", "本次条件变化");
        changes.append(node("strong", "本次条件变化"));
        const items = node("ul");
        for (const line of r.transitions) items.append(node("li", line));
        changes.append(items);
        panel.append(changes);
      }
      if (guide?.question) {
        const aside = node("div", undefined, "ff-clarify");
        aside.append(node("strong", guide.question));
        const replies = node("div", undefined, "ff-row");
        for (const k of guide.options) {
          const b = button("按「" + s.causes[k] + "」查", () => {
            picked.clear();
            picked.add(k);
            refresh();
            form.requestSubmit();
          });
          replies.append(b);
        }
        replies.append(
          button("补充提问", () => {
            q.focus();
            q.setSelectionRange(q.value.length, q.value.length);
          }),
        );
        aside.append(replies);
        if (guide.origin === "ledger") aside.append(ledgerPanel());
        panel.append(aside);
      }
      if (r.events?.length) panel.append(eventSummary(r, s, types));
      else if (r.segments.length) {
        const detail = node("details");
        detail.append(
          node("summary", "分句判断 · " + r.segments.length + " 段"),
        );
        for (const { part, accepted, excluded } of r.segments) {
          const reason = [
            ...accepted.map(
              (k) => s.causes[k] + "（" + routes[r.routes[k]] + "）",
            ),
            ...excluded.map((k) => "不计入" + s.causes[k]),
          ];
          detail.append(
            node(
              "p",
              "第 " +
                part +
                " 段　" +
                (reason.join("，") || "没有单独确定分类"),
            ),
          );
        }
        panel.append(detail);
      }
      if (s.learning)
        panel.append(button("反馈分类问题", () => ui.open("calibration")));
      out.append(panel);
    }
    if (r.excluded.length)
      out.append(
        node(
          "p",
          "按提问排除　" + r.excluded.map((k) => s.causes[k]).join("、"),
          "ff-muted",
        ),
      );
    if (
      Object.values(r.routes).some(
        (source) =>
          source === "semantic" || source === "learned" || source === "similar",
      )
    )
      out.append(
        node(
          "p",
          "这是按相近说法推测的分类。请先确认是否符合本次问题，再参考建议。",
          "ff-info",
        ),
      );
    if (feedback[r.model] && (!r.guidance || r.model === "unavailable"))
      out.append(node("p", feedback[r.model]));
    if (hints[r.status] && !(r.guidance && r.status === "unknown"))
      out.append(node("p", hints[r.status], "ff-info"));
    for (const c of r.cards) {
      const a = node("article");
      const h = node("div", undefined, "ff-row");
      h.append(
        node("strong", c.label),
        node("span", routes[r.routes[c.cause]], "ff-source"),
      );
      const bar = node("meter");
      bar.max = c.projects;
      bar.value = c.improved;
      bar.setAttribute("aria-label", "有改善的项目占比");
      a.append(h, node("p", c.action, "ff-action"), node("p", c.check), bar);
      const metrics = node("div", undefined, "ff-metrics ff-muted");
      for (const text of [
        "共 " + c.projects + " 个项目",
        "有改善 " + c.improved,
        "未改善 " + c.unchanged,
        "符合筛选 " + c.subset,
      ])
        metrics.append(node("span", text));
      a.append(metrics);
      out.append(a);
    }
    if (r.missing.length)
      out.append(
        node(
          "p",
          "无可用结果　" + r.missing.map((k) => s.causes[k]).join("、"),
          "ff-muted",
        ),
      );
    if (r.limited) out.append(node("p", "检索窗口有限，最多汇总 30 个项目。"));
    if (r.matched.length)
      out.append(
        button("用这些分类调整筛选", () => {
          picked.clear();
          for (const k of Object.keys(r.routes)) picked.add(k);
          refresh();
          invalidate();
          choices.firstChild.focus();
        }),
      );
    root.append(out);
  }
  const list = node("div", undefined, "ff-list");
  list.append(
    node("h3", "我的筛选 · " + s.filters.length + " / 8"),
    node(
      "p",
      "只保存分类、岗位与结果条件。每次重查都会核对当前权限。",
      "ff-muted",
    ),
  );
  for (const item of s.filters) {
    const row = node("div", undefined, "ff-row");
    row.append(
      node(
        "span",
        [
          item.role,
          item.selected.map((k) => s.causes[k]).join("、"),
          item.outcome,
        ].join(" · "),
      ),
      button("重新查询", () =>
        ui.send("重新查询", { action: "replay", key: item.key }),
      ),
    );
    if (!ctx.readonly)
      row.append(
        button("移除筛选", () =>
          ui.send("移除筛选", { action: "remove", key: item.key }),
        ),
      );
    list.append(row);
  }
  const links = node("div", undefined, "ff-row");
  links.append(button("管理项目术语", () => ui.open("vocabulary")));
  if (s.trace) links.append(button("核对项目依据", () => ui.open("trace")));
  if (s.semantic) links.append(button("同题检验", () => ui.open("fieldcheck")));
  if (s.learning) links.append(button("新人试用", () => ui.open("practicum")));
  root.append(list, links);
  ui.mount(root);
}

// Keep the scratchpad separate from the query form and ui.send.
function ledgerAmount(text) {
  const parts = /^([0-9]{1,18})(?:\.([0-9]{1,6}))?$/.exec(text.trim());
  if (!parts) return null;
  return BigInt(parts[1] + (parts[2] || "").padEnd(6, "0"));
}
function ledgerText(value) {
  const digits = (value < 0n ? -value : value).toString().padStart(7, "0");
  const fraction = digits.slice(-6).replace(/0+$/, "");
  return (
    (value < 0n ? "-" : "") +
    digits.slice(0, -6) +
    (fraction ? "." + fraction : "")
  );
}
function ledgerPanel() {
  const panel = node("details", undefined, "ff-ledger");
  panel.dataset.live = "true";
  const unit = node("select");
  for (const name of ["元", "工时", "人日"]) unit.append(node("option", name));
  const rows = node("div", undefined, "ff-stages");
  const result = node("div", undefined, "ff-ledger-result");
  result.setAttribute("role", "status");
  result.setAttribute("aria-atomic", "true");
  const stages = [];
  function input(cls, type = "text") {
    const field = node("input", undefined, cls);
    field.type = type;
    field.autocomplete = "off";
    field.spellcheck = false;
    return field;
  }
  function label(name, field) {
    const wrap = node("label", name);
    if (field.type === "checkbox") {
      wrap.className = "ff-check";
      wrap.prepend(field);
    } else wrap.append(field);
    return wrap;
  }
  const confirm = input("ff-confirm", "checkbox");
  function clear(event) {
    result.replaceChildren();
    if (event?.target !== confirm) confirm.checked = false;
  }
  panel.oninput = panel.onchange = clear;
  const add = button("添加阶段", () => appendStage().focus());
  function updateStages() {
    clear();
    add.disabled = stages.length >= 6;
    stages.forEach(({ legend, remove }, i) => {
      legend.textContent = "第 " + (i + 1) + " 阶段";
      remove.disabled = stages.length === 1;
    });
  }
  function appendStage() {
    const group = node("fieldset");
    const legend = node("legend");
    const name = input("ff-stage");
    name.maxLength = 24;
    name.placeholder = "可选";
    const approved = input("ff-approved");
    const actual = input("ff-actual");
    approved.inputMode = actual.inputMode = "decimal";
    const settled = input("ff-settled", "checkbox");
    const remove = button("移除阶段", () => {
      const index = stages.findIndex((s) => s.name === name);
      stages.splice(index, 1);
      group.remove();
      updateStages();
      (stages[index] || stages[index - 1]).name.focus();
    });
    const fields = node("div", undefined, "ff-stage-fields");
    fields.append(
      label("阶段名称", name),
      label("最终批准额度", approved),
      label("实际结算", actual),
    );
    const actions = node("div", undefined, "ff-row");
    actions.append(label("已结清", settled), remove);
    group.append(legend, fields, actions);
    rows.append(group);
    stages.push({ legend, name, approved, actual, settled, remove });
    updateStages();
    return name;
  }
  function warn(field, text) {
    result.textContent = text;
    field.focus();
  }
  function calculate() {
    const open = stages.find((s) => !s.settled.checked);
    if (open)
      return warn(
        open.settled,
        open.legend.textContent + "未结清，暂不判断差额。",
      );
    if (!confirm.checked) return warn(confirm, "请先确认范围及单位一致。");
    let approvedTotal = 0n;
    let actualTotal = 0n;
    let balanced = true;
    const lines = node("ul");
    const amount = (value) => ledgerText(value) + " " + unit.value;
    for (const row of stages) {
      const approved = ledgerAmount(row.approved.value);
      const actual = ledgerAmount(row.actual.value);
      const stage = row.legend.textContent;
      if (approved === null || actual === null) {
        const field = approved === null ? row.approved : row.actual;
        return warn(
          field,
          stage +
            "的" +
            (approved === null ? "最终批准额度" : "实际结算") +
            "请填非负数，整数最多 18 位，小数最多 6 位。",
        );
      }
      approvedTotal += approved;
      actualTotal += actual;
      const delta = actual - approved;
      if (delta !== 0n) balanced = false;
      const name = row.name.value.trim();
      lines.append(
        node(
          "li",
          stage + (name ? " · " + name : "") + "　差额 " + amount(delta),
        ),
      );
    }
    const delta = actualTotal - approvedTotal;
    const title = balanced
      ? "逐阶段持平"
      : delta === 0n
        ? "合计持平但阶段互抵"
        : "有差额";
    result.replaceChildren(
      node("strong", title),
      node("div", "合计差额 " + amount(delta)),
      node(
        "div",
        "最终批准 " +
          amount(approvedTotal) +
          " · 实际结算 " +
          amount(actualTotal),
      ),
      lines,
    );
  }
  appendStage();
  appendStage();
  const body = node("div", undefined, "ff-ledger-body");
  body.append(
    node(
      "p",
      "仅在当前页面核算，不保存、不发送，也不会改变检索结果。最多 6 个阶段，未勾选「已结清」按未结清处理。",
    ),
    label("统一单位", unit),
    node(
      "p",
      "切换单位不会换算。请填写非负数，最多 6 位小数。差额按实际结算减最终批准额度计算。",
    ),
    rows,
    add,
    label("确认范围及单位一致", confirm),
    button("核算差额", calculate),
    result,
  );
  panel.append(node("summary", "逐项核算"), body);
  return panel;
}
