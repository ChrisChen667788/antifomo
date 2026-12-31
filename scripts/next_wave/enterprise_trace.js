// Project citations have a closed vocabulary. Never copy source HTML or store a query.
const labels = {
  scope: "需求变更",
  estimate: "变更报价",
  signoff: "变更验收",
  variance: "变更复盘",
};
const statuses = {
  draft: "核验待办",
  review: "独立核验",
  sealed: "交接依据已固定",
};
const messages = {
  private:
    "查证页不提供金额、人员、原文或其他项目资料。请只问本项目的阶段和条目。",
  unknown: "暂时无法确认要查哪个阶段。可以问「第二项报价客户接受了吗」。",
  filter: "问题和所选阶段不一致。请选择全部阶段，或换一个问题。",
  missing: "目前没有可引用的有效依据。请核对阶段、使用权限和截止时间。",
  item: "所选阶段没有这个编号的有效记录。请在需求变更中核对编号。",
  number: "请逐项注明编号，例如「第 1 项、第 3 项」。不支持区间或金额查询。",
  aggregate: "复盘只核对整单。请去掉编号再查，不能用整单观察替代分项结果。",
  changed: "引用或权限已变化。请重新查询，再选择需要的条目。",
};
function el(root, tag, value, cls) {
  const n = document.createElement(tag);
  if (value !== undefined) n.textContent = value;
  if (cls) n.className = cls;
  root.append(n);
  return n;
}
function button(root, name, click, cls = "", label = "") {
  const b = el(root, "button", name, cls);
  b.type = "button";
  if (label) b.setAttribute("aria-label", label);
  b.onclick = click;
  return b;
}
function fold(root, title, open = false) {
  const block = el(root, "details");
  el(block, "summary", title);
  block.open = open;
  return block;
}
function select(root, key, name, pairs) {
  const box = el(root, "label", name);
  const input = el(box, "select");
  input.name = key;
  input.setAttribute("aria-label", name);
  for (const [value, text] of pairs) input.add(new Option(text, value));
  return input;
}
function reference(card) {
  return { id: card.id, token: card.token };
}
function localTime(iso) {
  return new Date(iso).toLocaleString("zh-CN", {
    dateStyle: "medium",
    timeStyle: "short",
  });
}
function source(root, card, ui) {
  el(root, "p", card.fact);
  el(
    root,
    "small",
    "核对路径 · " + labels[card.module] + " / " + card.item + " / " + card.path,
  );
  const version = el(
    root,
    "small",
    "有效至 " + localTime(card.expires) + " · ",
  );
  el(version, "code", card.version);
  const row = el(root, "div", undefined, "trace-actions");
  button(
    row,
    "复查引用",
    () => ui.send("复查引用", { action: "locate", ...reference(card) }),
    "",
    "复查引用 · " + card.title,
  );
  button(
    row,
    "打开" + labels[card.module],
    () => ui.open(card.module),
    "",
    "打开" + labels[card.module] + " · " + card.item,
  );
  return row;
}
function query(root, s, ui, selected) {
  const form = el(root, "form", undefined, "trace-search");
  form.dataset.live = "true";
  const input = el(el(form, "label", "本项目要核对什么"), "input");
  input.type = "search";
  input.name = "question";
  input.maxLength = 180;
  input.required = true;
  input.placeholder = "例如 第 2 项验收了吗";
  input.autocomplete = "off";
  input.spellcheck = false;
  const stage = select(form, "stage", "查询阶段", [
    ["all", "全部阶段"],
    ...Object.entries(labels),
  ]);
  stage.value = selected || "all";
  const submit = el(form, "button", "查证项目", "primary");
  submit.type = "submit";
  form.onsubmit = (e) => {
    e.preventDefault();
    if (!input.value.trim()) {
      input.focus();
      return;
    }
    ui.send("查证项目", {
      action: "ask",
      question: input.value.trim(),
      stage: stage.value,
    });
  };
  const shortcuts = el(root, "div", undefined, "trace-shortcuts");
  for (const [k, name] of Object.entries(labels)) {
    const n = s.available[k];
    const text =
      name + " · " + (n ? n + (k === "variance" ? " 份" : " 项") : "暂无");
    button(shortcuts, text, () => {
      stage.value = k;
      input.value = "查全部依据";
      input.focus();
    });
  }
  el(
    root,
    "small",
    "只查当前有效记录，不展示人员、内部金额或原文。点阶段可填入查询条件。",
  );
}
function results(root, r, s, ui) {
  const area = el(root, "div", undefined, "trace-results");
  if (r.reason) {
    const notice = el(area, "p", messages[r.reason], "trace-callout");
    notice.setAttribute("role", "status");
    return;
  }
  if (r.card) {
    el(area, "h3", "当前引用有效 · " + r.card.title);
    source(area, r.card, ui);
    return;
  }
  const chosen = new Set((s.items || []).map((x) => x.id));
  const marked = new Map();
  const space = 20 - chosen.size;
  const head = el(
    area,
    "h3",
    "查到 " +
      r.count +
      " 项 · 第 " +
      (r.offset + 1) +
      "–" +
      (r.offset + r.cards.length) +
      " 项",
  );
  head.setAttribute("role", "status");
  if (r.missing_items)
    el(
      area,
      "p",
      "另有 " + r.missing_items + " 个编号没有匹配记录。",
      "trace-warning",
    );
  if (r.missing_modules.length)
    el(
      area,
      "p",
      "未找到有效依据 · " + r.missing_modules.join("、"),
      "trace-warning",
    );
  if (r.aggregate_excluded)
    el(area, "small", "复盘按整单出具，已从本次分项结果中排除。");
  const candidates = [];
  for (const item of r.cards) {
    const card = el(area, "article", undefined, "trace-card");
    const title = el(card, "div", undefined, "trace-heading");
    const selected = chosen.has(item.id);
    if (!selected && s.can_pick) {
      const wrap = el(title, "label", undefined, "trace-check");
      const box = el(wrap, "input");
      box.type = "checkbox";
      box.setAttribute("aria-label", "选择 " + item.title);
      box.dataset.live = "true";
      el(wrap, "span", item.title);
      candidates.push([item, box]);
    } else {
      el(title, "h4", item.title);
      if (selected) el(title, "small", "已在清单", "trace-mark");
    }
    el(card, "small", item.why);
    source(card, item, ui);
  }
  const actions = el(area, "div", undefined, "trace-actions");
  const pageButtons = [];
  for (const [key, name] of [
    ["prev", "上一页"],
    ["next", "下一页"],
  ])
    if (r[key]) {
      pageButtons.push(
        button(actions, name, () =>
          ui.send(name, { action: "page", cursor: r[key] }),
        ),
      );
    }
  if (!candidates.length) return;
  const fill = button(actions, "全选本页", () => {
    const all = marked.size === Math.min(space, candidates.length);
    marked.clear();
    for (const [item, box] of candidates) {
      box.checked = !all && marked.size < space;
      if (box.checked) marked.set(item.id, reference(item));
    }
    sync();
  });
  const b = button(
    actions,
    "加入核验待办",
    () =>
      ui.send("加入核验待办", {
        action: "pick",
        stamp: s.stamp,
        picks: [...marked.values()],
        cursor: r.current,
      }),
    "primary",
  );
  const count = el(area, "small");
  count.setAttribute("role", "status");
  function sync() {
    for (const [, box] of candidates)
      box.disabled = !box.checked && marked.size >= space;
    for (const nav of pageButtons) nav.disabled = marked.size > 0;
    fill.textContent =
      marked.size === Math.min(space, candidates.length)
        ? "取消本页选择"
        : "全选本页";
    b.disabled = !marked.size;
    count.textContent = marked.size
      ? "已选 " + marked.size + " 项。请先加入待办或清空选择，再翻页。"
      : "本轮还可加入 " + space + " 项。";
  }
  for (const [item, box] of candidates)
    box.onchange = () => {
      if (box.checked) marked.set(item.id, reference(item));
      else marked.delete(item.id);
      sync();
    };
  sync();
}
function correction(root, item, s, ui) {
  const box = fold(root, "退回此项");
  box.dataset.live = "true";
  const options = ["编号待核", "依据不足", "阶段不符"];
  const selectReason = select(
    box,
    "reason",
    "退回原因",
    options.map((a) => [a, a]),
  );
  el(box, "small", "此项会从清单移出。其他条目将在重新送审后再次核验。");
  button(box, "确认退回", () =>
    ui.send("确认退回", {
      action: "fix",
      id: item.id,
      stamp: s.stamp,
      reason: selectReason.value,
    }),
  );
}
function checklist(root, s, readonly, ui, actions) {
  const { phase, items } = s;
  if (phase === "empty") {
    el(root, "p", "选择查到的依据加入核验待办。提交后由另一位成员逐项确认。");
    return;
  }
  if (phase === "restricted" || phase === "stale") {
    el(
      root,
      "p",
      phase === "restricted"
        ? "项目已有一份清单，只有起草人和核验人可处理。你仍可查询当前依据。"
        : "依据版本、权限或时钟已变化，原清单暂停交接。请撤回并重新查询。",
      "trace-warning",
    );
    return;
  }
  const review = phase === "review" && !s.owner && !readonly;
  const edit = phase === "draft" && s.owner && !readonly;
  const checked = items.filter((i) => i.checked).length;
  const area = el(root, "div", undefined, "trace-list");
  el(area, "h3", statuses[phase] + " · 第 " + s.edition + " 轮");
  const tip =
    phase === "sealed"
      ? "各条已核验。若来源或权限更改，交接自动失效。"
      : phase === "draft"
        ? s.owner
          ? "提交前可调整核对顺序。"
          : "等待起草人完成选择并送审。"
        : review
          ? "请逐项核对业务页面，确认当前版本或退回问题项。"
          : "等待另一位成员逐项核验。";
  el(area, "p", tip);
  if (s.returned && phase === "draft")
    el(
      area,
      "p",
      "已退回 " +
        s.returned.id +
        " · " +
        s.returned.reason +
        "。请重新选择或核对剩余条目后再提交。",
      "trace-warning",
    );
  if (items.length) {
    const progress = el(area, "div", undefined, "trace-progress");
    el(progress, "small", "已核验 " + checked + " / " + items.length + " 项");
    const meter = el(progress, "progress");
    meter.setAttribute("aria-label", "核验进度");
    meter.max = items.length;
    meter.value = checked;
  }
  if (s.coverage.length) {
    const c = fold(area, "同一条目跨页核对", phase === "draft");
    for (const row of s.coverage) {
      const list = el(c, "div", undefined, "trace-path");
      el(list, "b", row.item);
      for (const part of row.stages) {
        const title = labels[part.module] + " · " + part.status;
        if (part.status === "可补选" && s.can_pick)
          button(list, title, () =>
            ui.send("补查" + labels[part.module], {
              action: "ask",
              question: row.item,
              stage: part.module,
            }),
          );
        else
          el(list, "span", title, part.status === "已选" ? "trace-mark" : "");
      }
    }
    el(c, "small", "未选的阶段不会被交接。复盘按整单核对。");
  }
  for (const [index, item] of items.entries()) {
    const detail = fold(
      area,
      index + 1 + " · " + item.title + (item.checked ? " · 已核验" : ""),
      review && index === items.findIndex((i) => !i.checked),
    );
    const row = source(detail, item, ui);
    if (edit) {
      for (const [name, direction] of [
        ["上移", -1],
        ["下移", 1],
      ]) {
        if (items[index + direction])
          button(row, name, () =>
            ui.send(name, {
              action: "move",
              stamp: s.stamp,
              id: item.id,
              direction,
            }),
          );
      }
      button(row, "移出清单", () =>
        ui.send("移出清单", { action: "remove", stamp: s.stamp, id: item.id }),
      );
    }
    if (review) {
      if (!item.checked)
        button(
          row,
          "已核对此项",
          () =>
            ui.send("已核对此项", {
              action: "check",
              stamp: s.stamp,
              ...reference(item),
            }),
          "primary",
        );
      correction(detail, item, s, ui);
    }
  }
  for (const key of ["submit", "seal", "manifest"]) {
    const opt = actions[key];
    if (opt)
      button(area, opt.label, () => ui.send(opt.label, opt.cmd), "primary");
  }
  if (phase === "sealed")
    button(area, "前往岗位交接", () => ui.open("briefing"));
}
export function render({ ctx, state: s, examples, result }, ui) {
  const main = document.createElement("section");
  main.className = "trace-panel";
  main.dataset.phase = s.phase;
  ui.mount(main);
  const actions = Object.fromEntries(examples.map((x) => [x.cmd.action, x]));
  el(main, "h2", "核对项目依据");
  query(main, s, ui, result?.current?.query?.stage);
  if (result?.cards || result?.card) results(main, result, s, ui);
  checklist(main, s, ctx.readonly, ui, actions);
  if (actions.withdraw) {
    const panel = fold(main, "撤回核验清单");
    panel.dataset.live = "true";
    const reasons = ["依据更新", "重新选取", "停止交接"];
    const reason = select(
      panel,
      "reason",
      "撤回原因",
      reasons.map((v) => [v, v]),
    );
    el(panel, "small", "本轮清单停用，引用本轮的岗位交接将失效。");
    button(panel, "撤回核验清单", () =>
      ui.send("撤回核验清单", { action: "withdraw", reason: reason.value }),
    );
  }
  if (s.history.length) {
    const history = fold(main, "已撤回 · " + s.history.length + " 轮");
    for (const item of s.history)
      el(
        history,
        "p",
        "第 " +
          item.edition +
          " 轮 · " +
          item.reason +
          " · " +
          localTime(item.at),
      );
  }
  if (result?.manifest)
    ui.download("下载核验清单", "trace-list.json", result.manifest);
}
