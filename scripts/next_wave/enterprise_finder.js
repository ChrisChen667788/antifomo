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
  project: "项目术语",
  selected: "手动选择",
  reviewed: "已复核反馈",
  relation: "业务关系",
  balance: "数值与口径",
};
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
      if (picked.has(id)) picked.delete(id);
      else picked.add(id);
      refresh();
    });
    b.value = id;
    choices.append(b);
  }
  q.oninput = () => {
    picked.clear();
    refresh();
  };
  role.onchange = outcome.onchange = refresh;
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
      const diagnosis = node(
        "h3",
        r.matched.length
          ? "已识别 " + r.matched.join("、")
          : "暂时无法确定分类",
      );
      panel.append(diagnosis);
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
      if (r.segments.length) {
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
        (source) => source === "semantic" || source === "similar",
      )
    )
      out.append(
        node(
          "p",
          "这是按相近说法推测的分类。请先确认是否符合本次问题，再参考建议。",
          "ff-info",
        ),
      );
    if (feedback[r.model]) out.append(node("p", feedback[r.model]));
    if (hints[r.status]) out.append(node("p", hints[r.status], "ff-info"));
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
