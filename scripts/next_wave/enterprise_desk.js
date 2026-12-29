// Shared records stay on the server. Tab state contains layout and opaque selectors only.
const labels = {
  project: ["项目", "Project"],
  source: ["原文", "Source"],
  customer: ["客户", "Accounts"],
  quote: ["报价", "Quotes"],
  opinions: ["会签", "Reviews"],
  review: ["待核原文", "Source to check"],
  missing_action: ["缺下一步", "Next step missing"],
  duplicate: ["疑似重复", "Possible duplicate"],
  unassigned: ["未指派", "Unassigned"],
  returned: ["退回", "Returned"],
  policy: ["旧规则", "Old policy"],
  pending: ["待会签", "Pending review"],
  checked: ["已核", "Checked"],
  return: ["退回", "Return"],
  clarify: ["待澄清", "Clarify"],
  retain: ["保留", "Retain"],
  margin: ["毛利不足", "Low margin"],
  discount: ["折扣超限", "Discount"],
  payment_window: ["账期超限", "Payment window"],
  nonstandard_service: ["非标服务", "Service exception"],
};
function stamp(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isFinite(date.getTime())
    ? date.toISOString().slice(0, 16).replace("T", " ") + " UTC"
    : value;
}
const fields = ["review", "next"];
let refresh = null;
function node(tag, cls, ...children) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  n.append(...children);
  return n;
}
function button(key, text, fn, pressed) {
  const b = node("button", "", text);
  b.type = "button";
  b.dataset.desk = key;
  if (pressed !== undefined) b.setAttribute("aria-pressed", String(pressed));
  b.onclick = fn;
  return b;
}
function read(key) {
  try {
    return JSON.parse(sessionStorage.getItem(key)) || {};
  } catch {
    return {};
  }
}
function bounds(n, lo, hi, d) {
  return Number.isInteger(n) ? Math.max(lo, Math.min(n, hi)) : d;
}

export function render({ ctx, state: s, result }, ui) {
  const { rows, accounts, prices, timeline } = s;
  const byId = new Map(rows.map((r) => [r.id, r]));
  const key = "af.desk.1." + s.scope;
  const saved = read(key);
  const valid = byId.has(saved.id) && byId.get(saved.id).basis === saved.basis;
  let row = valid ? byId.get(saved.id) : rows[0];
  let en = saved.en === true;
  let page =
    valid && ["source", "customer", "quote", "opinions"].includes(saved.page)
      ? saved.page
      : "source";
  let filter = valid && saved.filter === true && row.pending;
  let mode = ["table", "list"].includes(saved.mode) ? saved.mode : "auto";
  let path =
    valid && Array.isArray(saved.path)
      ? saved.path
          .filter((x) =>
            ["source", "customer", "quote", "opinions"].includes(x),
          )
          .slice(-10)
      : [];
  let list = saved.list === true;
  const split = [
    bounds(saved.left, 29, 44, 35),
    bounds(saved.right, 23, 34, 27),
  ];
  const root = node("div", "afdesk");
  const status = node("div", "ad-status");
  status.setAttribute("role", "status");
  status.setAttribute("aria-atomic", "true");
  const body = node("div", "ad-body");
  root.append(status, body);
  ui.mount(root);
  const tr = (zh, eng) => (en ? eng : zh);
  const word = (k) => (Object.hasOwn(labels, k) ? labels[k][Number(en)] : k);
  const who = (k) => ctx.names[k] || word("unassigned");
  const caption = (k) =>
    k === "review" ? tr("核查意见", "Review note") : tr("下一步", "Next step");
  const focus = (name) =>
    body.querySelector('[data-desk="' + name + '"]')?.focus();
  const notify = (text) => {
    if (status.textContent !== text) status.textContent = text;
  };
  const risk = (r) => (r.risk ? word(r.risk) : tr("未标风险", "No flag"));
  const prefs = () => {
    try {
      sessionStorage.setItem(
        key,
        JSON.stringify({
          id: row.id,
          basis: row.basis,
          page,
          filter,
          mode,
          path,
          en,
          list,
          left: split[0],
          right: split[1],
        }),
      );
    } catch {
      notify(tr("此标签页无法保存布局。", "Layout storage unavailable."));
    }
  };
  let input = { ...row.fields },
    clause = "",
    message = "",
    decision = "clarify";
  const unresolved = {};
  const dirty = () =>
    fields.some((k) => input[k] !== row.fields[k]) ||
    clause ||
    message ||
    Object.keys(unresolved).length;
  // The draft lives through one explicit GET only. Changing principal or source
  // invalidates it, even if a previously selected identifier still exists.
  const old = refresh;
  if (old && old.scope === s.scope && byId.get(old.id)?.basis === old.basis) {
    row = byId.get(old.id);
    input = { ...row.fields };
    filter = filter && row.pending;
    ({ clause, message, decision } = old);
    for (const k of fields) {
      if (old.input[k] === old.base[k] || old.input[k] === row.fields[k])
        continue;
      input[k] = old.input[k];
      if (old.base[k] !== row.fields[k]) unresolved[k] = true;
    }
    notify(
      Object.keys(unresolved).length
        ? tr(
            "同一字段有两份修改，请逐项选择。",
            "Resolve each conflicting field.",
          )
        : !dirty()
          ? tr("已核对最新记录。", "Up to date.")
          : tr(
              "已合并不同字段，核对后再保存。",
              "Merged separate fields. Check before saving.",
            ),
    );
  } else if (old || (!valid && saved.id)) {
    notify(
      tr(
        "依据已变化，已回到当前有效记录。",
        "The source changed. Showing current records.",
      ),
    );
  }
  function load() {
    if (Object.keys(unresolved).length) {
      notify(tr("先处理字段分歧。", "Resolve conflicts first."));
      return;
    }
    const draft = {
      scope: s.scope,
      id: row.id,
      basis: row.basis,
      base: row.fields,
      input,
      clause,
      message,
      decision,
    };
    refresh = draft;
    Promise.resolve(ui.reload()).finally(() => {
      if (refresh === draft) refresh = null;
    });
  }
  function switchRow(next) {
    if (next !== row && dirty()) {
      notify(
        tr("请先保存或放弃当前输入。", "Save or discard current edits first."),
      );
      return;
    }
    if (row !== next) input = { ...next.fields };
    row = next;
    notify("");
    filter = filter && row.pending;
    page = "source";
    path = [];
    draw("reading");
  }
  function goto(target) {
    if (target !== page) {
      path = [...path.slice(-9), page];
      page = target;
    }
    draw("go-" + target);
  }
  function reset() {
    split[0] = 35;
    split[1] = 27;
    apply();
    prefs();
  }
  const apply = () => {
    body.style.setProperty("--ad-left", split[0] + "%");
    body.style.setProperty("--ad-right", split[1] + "%");
    body.querySelectorAll("[role=separator]").forEach((x, i) => {
      x.setAttribute("aria-valuenow", split[i]);
      x.setAttribute("aria-valuetext", split[i] + "%");
    });
  };
  function divider(i) {
    const el = node("div", "ad-divider ad-split" + i);
    const [min, max] = i === 0 ? [29, 44] : [23, 34],
      sign = i === 0 ? 1 : -1;
    el.tabIndex = 0;
    el.setAttribute("role", "separator");
    el.setAttribute(
      "aria-label",
      i === 0 ? tr("清单宽度", "Queue width") : tr("批注栏宽度", "Notes width"),
    );
    el.setAttribute("aria-orientation", "vertical");
    el.setAttribute("aria-valuemin", min);
    el.setAttribute("aria-valuemax", max);
    const resize = (n) => {
      split[i] = bounds(n, min, max, split[i]);
      apply();
      prefs();
    };
    el.onkeydown = (e) => {
      const move = {
        ArrowLeft: split[i] - 2 * sign,
        ArrowRight: split[i] + 2 * sign,
        Home: min,
        End: max,
        Enter: i ? 27 : 35,
      };
      if (Object.hasOwn(move, e.key)) {
        e.preventDefault();
        resize(move[e.key]);
      }
    };
    let start;
    el.onpointerdown = (e) => {
      if (e.button !== 0) return;
      start = [e.clientX, split[i]];
      el.setPointerCapture(e.pointerId);
    };
    el.onpointermove = (e) => {
      if (el.hasPointerCapture(e.pointerId) && start)
        resize(
          Math.round(
            start[1] + (sign * (e.clientX - start[0]) * 100) / body.clientWidth,
          ),
        );
    };
    el.ondblclick = () => resize(i ? 27 : 35);
    return el;
  }
  function queue() {
    const shown = rows.filter((r) => !filter || r.pending);
    const q = node("div", "ad-queue");
    const toggle = button(
      "filter",
      tr("待补", "Pending") + " " + rows.filter((r) => r.pending).length,
      () => {
        if (!filter && !row.pending) {
          const first = rows.find((r) => r.pending);
          if (!first || dirty()) {
            notify(
              tr(
                "暂无可切换的待补项，请先核对当前输入。",
                "Check current edits or pending items.",
              ),
            );
            return;
          }
          row = first;
          input = { ...row.fields };
          page = "source";
          path = [];
        }
        filter = !filter;
        draw("filter");
      },
      filter,
    );
    q.append(
      node(
        "div",
        "ad-tools",
        node("h3", "", tr("核查项", "Checks") + " · " + shown.length),
        toggle,
      ),
    );
    const compact = mode === "auto" ? window.innerWidth < 960 : mode === "list";
    q.append(
      node(
        "div",
        "ad-tools",
        ...["list", "table"].map((m) =>
          button(
            m,
            m === "list" ? tr("列表", "List") : tr("表格", "Table"),
            () => {
              mode = m;
              draw(m);
            },
            m === "list" ? compact : !compact,
          ),
        ),
      ),
    );
    const select = (r) => {
      const b = button(r === row ? "selected" : "select", r.title, () =>
        switchRow(r),
      );
      if (r === row) b.setAttribute("aria-current", "true");
      return b;
    };
    const cards = node("ul", "ad-rows");
    const wrap = node("div", "ad-grid");
    wrap.tabIndex = 0;
    wrap.setAttribute("role", "region");
    wrap.setAttribute(
      "aria-label",
      tr("核查项与负责人对照", "Compare checks and owners"),
    );
    const table = node("table"),
      thead = node("tr"),
      tbody = node("tbody");
    for (const title of [
      tr("核查项", "Item"),
      tr("负责人", "Owner"),
      tr("来源", "Origin"),
      tr("风险", "Risk"),
      tr("批注", "Notes"),
      tr("修改时间", "Edited"),
    ]) {
      const th = node("th", "", title);
      th.scope = "col";
      thead.append(th);
    }
    for (const r of shown) {
      const owner = who(r.owner),
        progress = r.pending ? tr("待补", "Pending") : tr("已填写", "Filled");
      if (compact) {
        cards.append(
          node(
            "li",
            r === row ? "ad-picked" : "",
            select(r),
            node(
              "small",
              "",
              word(r.kind) + " · " + owner + " · " + risk(r) + " · " + progress,
            ),
          ),
        );
      } else {
        const title = node("th", "", select(r));
        title.scope = "row";
        tbody.append(
          node(
            "tr",
            r === row ? "ad-picked" : "",
            title,
            ...[owner, word(r.kind), risk(r), progress, stamp(r.changed)].map(
              (x) => node("td", "", x),
            ),
          ),
        );
      }
    }
    if (compact) q.append(cards);
    else {
      table.append(node("thead", "", thead), tbody);
      wrap.append(table);
      q.append(wrap);
      const prompt = node(
        "small",
        "ad-columns",
        tr(
          "横向滚动可查看风险、批注与修改时间",
          "Scroll sideways for risk, notes and last edit.",
        ),
      );
      q.append(prompt);
      const update = () => {
        prompt.hidden =
          wrap.scrollWidth <= wrap.clientWidth + 1 ||
          wrap.scrollLeft + wrap.clientWidth >= wrap.scrollWidth - 1;
      };
      wrap.addEventListener("scroll", update, { passive: true });
      requestAnimationFrame(update);
    }
    return q;
  }
  function network(target) {
    target.append(
      button(
        "graph",
        tr("关系图", "Map"),
        () => {
          list = false;
          draw("graph");
        },
        !list,
      ),
      button(
        "accessible",
        tr("逐条阅读", "List"),
        () => {
          list = true;
          draw("accessible");
        },
        list,
      ),
    );
    const panel = node("ul", list ? "ad-network" : "ad-network ad-map");
    for (const a of accounts) {
      const r = byId.get(a.id);
      const edge =
        a.master !== a.code
          ? tr("归入", "Merged into") + " " + a.master
          : a.parent
            ? tr("上级", "Parent") + " " + a.parent
            : tr("主档", "Account");
      const b = button(
        "account",
        node(
          "span",
          "",
          node("span", "", r.title),
          node("small", "", a.code + " · " + risk(r)),
        ),
        () => switchRow(r),
      );
      b.dataset.node = a.id;
      panel.append(node("li", "", node("small", "", edge), b));
    }
    if (!accounts.length)
      target.append(
        node(
          "p",
          "",
          tr("当前项目还没有客户主档。", "No accounts in this project."),
        ),
      );
    target.append(
      panel,
      open("crm", tr("进入客户与管道", "Open customer records")),
    );
  }
  function open(name, text) {
    return button("open-" + name, text, () => {
      prefs();
      try {
        sessionStorage.setItem(key + ".return", name);
      } catch {}
      ui.open(name);
    });
  }
  function quotes(target) {
    if (!prices.length)
      target.append(
        node(
          "p",
          "",
          tr(
            "暂无已提交报价，模拟结果不计入。",
            "No submitted quotes. Simulations are excluded.",
          ),
        ),
      );
    for (const p of prices) {
      const value = String(p.amount).padStart(3, "0");
      target.append(
        node(
          "div",
          "ad-price",
          button("contract", p.contract + " · " + p.version, () =>
            switchRow(byId.get(p.id)),
          ),
          node(
            "strong",
            "",
            p.currency + " " + value.slice(0, -2) + "." + value.slice(-2),
          ),
          node(
            "small",
            "",
            tr("账期 ", "Payment ") +
              p.terms +
              tr(" 天 · 待核 ", " days · Pending ") +
              p.pending +
              " · " +
              risk(byId.get(p.id)),
          ),
        ),
      );
    }
    target.append(
      open("commerce", tr("进入商务与到账", "Open commercial reviews")),
    );
  }
  function opinions(target) {
    const editor = node(
      "details",
      "ad-opinion",
      node("summary", "", tr("记录条款意见", "Comment on a clause")),
    );
    const topic = node("input"),
      text = node("textarea"),
      choice = node("select");
    topic.value = clause;
    topic.maxLength = 120;
    topic.oninput = () => {
      clause = topic.value;
    };
    text.value = message;
    text.rows = 3;
    text.maxLength = 600;
    text.oninput = () => {
      message = text.value;
    };
    for (const v of ["clarify", "retain", "return"]) {
      const item = node("option", "", word(v));
      item.value = v;
      choice.append(item);
    }
    choice.value = decision;
    choice.onchange = () => {
      decision = choice.value;
    };
    const add = button("opinion", tr("提交意见", "Submit comment"), () => {
      if (
        fields.some((k) => input[k] !== row.fields[k]) ||
        Object.keys(unresolved).length
      ) {
        notify(tr("请先保存草稿。", "Save the draft first."));
        return;
      }
      if (!clause.trim() || !message.trim()) {
        notify(tr("请补齐条款和意见。", "Enter a clause and message."));
        (!clause.trim() ? topic : text).focus();
        return;
      }
      ui.send(add.textContent, {
        action: "add_opinion",
        clause,
        message,
        decision,
      });
    });
    editor.open = !!(clause || message);
    add.disabled = ctx.readonly;
    editor.append(
      node("label", "", tr("条款编号", "Clause"), topic),
      node("label", "", tr("建议", "Position"), choice),
      node("label", "", tr("意见", "Comment"), text),
      add,
    );
    target.append(
      editor,
      node(
        "p",
        "",
        tr("批注仅供复核，不代替会签。", "Comments do not approve terms."),
      ),
    );
    for (const t of timeline) {
      const section = node("div", "ad-clause", node("h4", "", t.clause));
      if (t.split)
        section.append(
          node("small", "ad-risk", tr("存在分歧", "Different positions")),
        );
      for (const g of t.groups) {
        const detail = node(
          "details",
          "",
          node(
            "summary",
            "",
            word(g.decision) +
              " · " +
              (g.origin === "commerce" ? word(g.message) : g.message) +
              " × " +
              g.entries.length,
          ),
        );
        for (const item of g.entries)
          detail.append(
            node("p", "", who(item.actor) + " · " + stamp(item.at)),
          );
        section.append(detail);
      }
      target.append(section);
    }
  }
  function reading() {
    const selected = node("div", "ad-reading");
    const goBack = () => {
      page = path.pop() || "source";
      draw("go-" + page);
    };
    const bar = node("div", "ad-tools");
    for (const p of ["source", "customer", "quote", "opinions"])
      bar.append(button("go-" + p, word(p), () => goto(p), page === p));
    const title = node("h3", "", row.title);
    title.tabIndex = -1;
    title.dataset.desk = "reading";
    selected.append(
      bar,
      title,
      node(
        "small",
        "",
        word(row.kind) + " · " + who(row.owner) + " · " + risk(row),
      ),
    );
    if (page === "customer") network(selected);
    else if (page === "quote") quotes(selected);
    else if (page === "opinions") opinions(selected);
    else {
      const text = row.text || tr("暂无补充内容。", "No further detail.");
      selected.append(node("p", "ad-copy", text.slice(0, 320)));
      if (text.length > 320)
        selected.append(
          node(
            "details",
            "",
            node("summary", "", tr("阅读完整原文", "Read full source")),
            node("p", "ad-copy", text.slice(320)),
          ),
        );
      selected.append(
        button(
          "write",
          tr("填写核查意见", "Write review"),
          () => focus("review"),
          undefined,
        ),
      );
    }
    const back = node("div", "ad-tools");
    if (path.length)
      back.append(button("back", "← " + word(path.at(-1)), goBack));
    back.append(
      button("to-row", tr("定位清单行", "Find this item"), () =>
        focus("selected"),
      ),
    );
    selected.append(back);
    return selected;
  }
  function notes() {
    const n = node(
      "div",
      "ad-notes",
      node("h3", "", tr("协作草稿", "Team draft")),
    );
    n.append(node("small", "ad-edit-hint"));
    if (row.stale)
      n.append(
        node(
          "p",
          "ad-risk",
          tr("来源已更新，旧稿已隐藏。", "Source updated. Old notes hidden."),
        ),
      );
    if (row.changed)
      n.append(node("small", "", who(row.editor) + " · " + stamp(row.changed)));
    const save = button("save", tr("保存草稿", "Save draft"), () => {
      if (clause || message) {
        notify(
          tr(
            "请先清空条款输入或单独提交意见。",
            "Clear the pending clause or submit it separately.",
          ),
        );
        return;
      }
      if (Object.keys(unresolved).length) {
        notify(tr("请逐项选择版本。", "Resolve every field."));
        return;
      }
      const before = {},
        changes = {};
      for (const k of fields)
        if (input[k] !== row.fields[k]) {
          changes[k] = input[k];
          before[k] = row.fields[k];
        }
      if (!Object.keys(changes).length) {
        notify(tr("草稿没有变化。", "Draft unchanged."));
        return;
      }
      ui.send(save.textContent, {
        action: "save_review",
        id: row.id,
        basis: row.basis,
        before,
        changes,
      });
    });
    for (const k of fields) {
      const t = node("textarea");
      t.dataset.desk = k;
      t.maxLength = 1200;
      t.rows = 3;
      t.value = input[k];
      t.readOnly = ctx.readonly || !!unresolved[k];
      t.oninput = () => {
        input[k] = t.value;
        notify("");
      };
      n.append(node("label", "", caption(k), t));
      if (unresolved[k]) {
        const pick = (local) => {
          if (!local) input[k] = row.fields[k];
          delete unresolved[k];
          if (!Object.keys(unresolved).length)
            notify(tr("已核对全部字段。", "All conflicts checked."));
          draw(k);
        };
        n.append(
          node(
            "div",
            "ad-merge",
            node("small", "", tr("最新版本", "Latest")),
            node("p", "ad-copy", row.fields[k] || tr("空白", "Empty")),
            button("mine-" + k, tr("用我的", "Keep mine"), () => pick(true)),
            button("theirs-" + k, tr("用最新", "Keep latest"), () =>
              pick(false),
            ),
          ),
        );
      }
    }
    save.disabled = ctx.readonly || !!Object.keys(unresolved).length;
    save.className = "primary";
    n.append(
      save,
      button("compare", tr("读取最新并比较", "Compare latest"), load),
    );
    n.append(
      button("discard", tr("放弃输入", "Discard edits"), () => {
        if (!dirty()) return;
        const dialog = node(
          "dialog",
          "",
          node(
            "p",
            "",
            tr(
              "放弃本地未保存的批注和意见？",
              "Discard unsaved notes and comments?",
            ),
          ),
        );
        dialog.append(
          button("cancel", tr("取消", "Cancel"), () => dialog.close()),
          button("clear", tr("确认放弃", "Discard"), () => {
            dialog.close();
            input = { ...row.fields };
            clause = message = "";
            for (const k of Object.keys(unresolved)) delete unresolved[k];
            notify("");
            draw("review");
          }),
        );
        dialog.onclose = () => dialog.remove();
        n.append(dialog);
        dialog.showModal();
      }),
    );
    return n;
  }
  function lockEditors() {
    root.dataset.dirty = String(!!dirty());
    const hasComment = clause !== "" || message !== "";
    const hasDraft =
      fields.some((k) => input[k] !== row.fields[k]) ||
      Object.keys(unresolved).length;
    for (const k of fields)
      body.querySelector('[data-desk="' + k + '"]').readOnly =
        ctx.readonly || hasComment || !!unresolved[k];
    for (const control of body.querySelectorAll(
      ".ad-opinion input,.ad-opinion textarea,.ad-opinion select",
    ))
      control.disabled = ctx.readonly || !!hasDraft;
    const hint = body.querySelector(".ad-edit-hint");
    const txt = hasComment
      ? tr(
          "先提交或放弃条款意见，再编辑草稿。",
          "Submit or discard the comment before editing.",
        )
      : hasDraft
        ? tr(
            "先处理草稿，再提交条款意见。",
            "Finish the draft before adding comments.",
          )
        : "";
    if (hint.textContent !== txt) hint.textContent = txt;
  }
  body.addEventListener("input", lockEditors);
  function draw(restore) {
    root.lang = en ? "en" : "zh-CN";
    const head = node(
      "div",
      "ad-head",
      node("strong", "", tr("项目复核", "Project review")),
      button("reset", tr("重置分栏", "Reset layout"), reset),
      button("language", tr("English", "中文"), () => {
        en = !en;
        draw("language");
      }),
    );
    body.replaceChildren(
      head,
      queue(),
      divider(0),
      reading(),
      divider(1),
      notes(),
    );
    lockEditors();
    apply();
    prefs();
    if (restore) focus(restore);
  }
  let back;
  try {
    back = sessionStorage.getItem(key + ".return");
    sessionStorage.removeItem(key + ".return");
  } catch {}
  draw();
  if (old)
    focus(
      Object.keys(unresolved).length
        ? "mine-" + Object.keys(unresolved)[0]
        : "review",
    );
  else if (back === "commerce" || back === "crm") focus("open-" + back);
  else if (result?.kind === "review") focus("save");
}
