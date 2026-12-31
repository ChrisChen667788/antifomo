// Read-only projections and native controls. No form submits to a procurement site.
const labels = {
  title: "名称",
  due: "截止时刻（含时区）",
  qualified: "主体资质齐备",
  fit: "能力范围匹配",
  independent: "利益冲突已排除",
  proof: "证明编号",
  receipt: "核验依据",
  note: "核对意见",
  lot: "标包代号",
  limit: "限价（分）",
  currency: "原币",
  doc: "文件代号",
  number: "原文件页码",
  text: "正文",
  clause: "条款代号",
  kind: "条款属性",
  excerpt: "原文片段",
  evidence_required: "必须提供证明",
  writer: "撰写人",
  reviewer: "独立复核人",
  valid_from: "生效时刻（含时区）",
  expires: "失效时刻（含时区）",
  lots: "允许使用的标包",
  question: "待澄清事项",
  responder: "答复责任人",
  reply: "澄清结论",
  commitment: "包含待授权服务承诺",
  alternative: "偏离与替代方案（完全符合时留空）",
  decision: "处理意见",
  owner: "履约责任人",
  service_due: "履约时刻（含时区）",
  recipient: "交付接收人",
  reason: "撤回原因",
  mandatory: "强制",
  score: "评分",
  info: "说明",
  pass: "通过",
  return: "退回",
  assignment: "待分工",
  answer: "待答复",
  verification: "待核引文",
  review: "待复核",
  returned: "已退回",
  clarification: "待澄清",
  promise: "承诺待核",
  exception: "偏离待核",
  source: "来源需重核",
  qualification: "待会审",
  requirements: "未拆条款",
  price: "报价待核",
};
const actions = {
  start: "新建应标",
  import_pursuit: "转入商机",
  renew: "重新绑定",
  qualify: "复核资格",
  lot: "创建标包",
  adjust_deadline: "更正项目截止",
  adjust_lot: "更正本包截止",
  retire_lot: "放弃本标包",
  page: "登记原文",
  requirement: "新增条款",
  assign: "分派责任",
  proof: "登记证明",
  attach: "关联证明",
  ask: "提出澄清",
  clarify: "答复澄清",
  amend: "应用补遗",
  answer: "答复改版",
  verify: "核查依据",
  review: "独立复核",
  exception: "偏离复核",
  promise: "登记承诺",
  authorize: "授权承诺",
  quote: "提交报价",
  approve_price: "报价复核",
  freeze: "冻结",
  release: "放行",
  accept: "交付签收",
  withdraw: "撤回",
};
const groups = {
  setup: [
    "start",
    "import_pursuit",
    "renew",
    "qualify",
    "lot",
    "page",
    "requirement",
    "assign",
    "adjust_lot",
    "retire_lot",
  ],
  evidence: ["proof", "attach", "ask", "clarify", "amend"],
  review: ["answer", "promise", "authorize", "verify", "exception", "review"],
  costs: ["quote", "approve_price"],
  seal: [
    "calendar",
    "matrix",
    "freeze",
    "release",
    "manifest",
    "accept",
    "withdraw",
  ],
};
const esc = (name) => (Object.hasOwn(labels, name) ? labels[name] : name);
function n(tag, cls, ...children) {
  const a = document.createElement(tag);
  if (cls) a.className = cls;
  a.append(...children);
  return a;
}
function button(label, click, cls) {
  const b = n("button", cls, label);
  b.type = "button";
  b.onclick = click;
  return b;
}
function select(pairs, current) {
  const t = n("select");
  for (const [value, label] of pairs) {
    const o = n("option", "", label);
    o.value = value;
    o.selected = value === current;
    t.append(o);
  }
  return t;
}
const caption = (title, value) =>
  n("div", "rsp-figure", n("small", "", title), n("strong", "", value));
const note = (text) => n("p", "rsp-line", text);
const money = (minor, currency) => {
  const s = String(minor).padStart(3, "0");
  return (
    currency +
    " " +
    s.slice(0, -2).replace(/\B(?=(\d{3})+(?!\d))/g, ",") +
    "." +
    s.slice(-2)
  );
};
const when = (v) =>
  v.replace("T", " ").replace(/\.\d+/, "").replace("+00:00", "Z");
function receipt(form, caption) {
  const pin = n("input");
  pin.required = true;
  pin.autocomplete = "off";
  pin.maxLength = 64;
  pin.pattern = "[0-9a-f]{64}";
  pin.placeholder = "64 位小写 SHA-256";
  pin.setAttribute("aria-label", caption);
  const file = n("input");
  file.type = "file";
  file.setAttribute("aria-label", "在本机计算" + caption + "摘要");
  const explain = n(
    "small",
    "",
    "可粘贴摘要，或选择不超过 16 MiB 的文件。本页只提交摘要，不上传文件。",
  );
  let active = 0;
  pin.oninput = () => {
    active++;
    file.value = "";
  };
  file.onchange = async () => {
    const attempt = ++active;
    pin.value = "";
    const source = file.files?.[0];
    if (!source || source.size > 16777216 || !source.size) {
      explain.textContent = "请选择有效文件，或直接粘贴依据摘要。";
      return;
    }
    explain.textContent = "在本机计算摘要…";
    try {
      const bytes = await crypto.subtle.digest(
        "SHA-256",
        await source.arrayBuffer(),
      );
      if (attempt !== active || !form.isConnected) return;
      pin.value = Array.from(new Uint8Array(bytes), (x) =>
        x.toString(16).padStart(2, "0"),
      ).join("");
      explain.textContent = "已计算摘要。请核对原件来源与有效期。";
    } catch {
      if (attempt === active)
        explain.textContent = "无法读取该文件，请粘贴依据摘要。";
    }
  };
  form.append(n("label", "", caption, pin), file, explain);
  return () => pin.value;
}
function lines(form, cmd, lot) {
  const rows = n("div", "rsp-prices"),
    summary = n("small");
  const controls = [];
  function sum() {
    let total = 0;
    for (const [, qty, unit] of controls)
      total += Number(qty.value) * Number(unit.value);
    summary.textContent = !Number.isSafeInteger(total)
      ? "金额超出支持范围"
      : money(total, cmd.currency) +
        " · " +
        (total > lot.limit
          ? "已超限价"
          : "限价 " + money(lot.limit, cmd.currency));
  }
  function add(v) {
    const box = n("div", "rsp-price");
    const controlsRow = [];
    for (const [key, title] of [
      ["sku", "货号"],
      ["quantity", "数量"],
      ["unit", "单价（分）"],
    ]) {
      const input = n("input");
      input.required = true;
      input.value = v[key];
      input.oninput = sum;
      if (key === "sku") input.pattern = "[A-Za-z0-9][A-Za-z0-9._\\-]{0,47}";
      else {
        input.type = "number";
        input.step = "1";
        input.min = "1";
        input.max = key === "quantity" ? "100000" : "1000000000000";
      }
      controlsRow.push(input);
      box.append(n("label", "", title, input));
    }
    box.append(
      button("移除行", () => {
        if (controls.length > 1) {
          controls.splice(controls.indexOf(controlsRow), 1);
          box.remove();
          sum();
        }
      }),
    );
    controls.push(controlsRow);
    rows.append(box);
    sum();
  }
  cmd.lines.forEach(add);
  form.append(
    rows,
    button("增加报价项", () => {
      if (controls.length < 100) add({ sku: "", quantity: 1, unit: 1 });
    }),
    summary,
  );
  return () =>
    controls.map(([sku, qty, unit]) => ({
      sku: sku.value,
      quantity: Number(qty.value),
      unit: Number(unit.value),
    }));
}
function command(ui, ctx, s, entry, lot) {
  const { cmd, label } = entry;
  const action = cmd.action;
  if (["calendar", "matrix", "manifest"].includes(action))
    return button(label, () => ui.send(label, cmd));
  const title = n("summary", "", label);
  const form = n("form");
  const group = n("details", "rsp-action", title, form);
  group.dataset.intent = action;
  const fields = {};
  const hidden = new Set(["action", "prior", "reference", "stamp", "version"]);
  if (action !== "lot") hidden.add("lot");
  if (action !== "requirement") hidden.add("clause");
  if (action === "attach") {
    hidden.add("proof");
    const p = select(
      Object.entries(s.proofs)
        .filter(
          ([id, record]) =>
            record.active &&
            record.lots.includes(cmd.lot) &&
            Date.parse(record.expires) >= Date.parse(lot.due) &&
            id !== lot.items[cmd.clause].proof,
        )
        .map(([id, record]) => [id, id + " · " + record.title]),
      cmd.proof,
    );
    form.append(n("label", "", "使用证明", p));
    fields.proof = () => p.value;
  }
  if (action === "quote") hidden.add("currency");
  if (cmd.lot && action !== "lot")
    form.append(
      note(
        "标包 " +
          cmd.lot +
          (cmd.clause && action !== "requirement"
            ? " · 条款 " + cmd.clause
            : ""),
      ),
    );
  if (cmd.reference || cmd.stamp)
    form.append(
      n("small", "rsp-mono", "依据版本 " + (cmd.reference || cmd.stamp)),
    );
  if (action === "adjust_deadline")
    form.append(
      note(
        "登记独立项目的更正公告。新截止将收紧超出期限的标包，延期时须逐包核实。另一位同事需重新会审资格。",
      ),
    );
  if (action === "adjust_lot")
    form.append(
      note(
        "本包原截止 " +
          when(lot.due) +
          "。按更正公告填写新时刻，不得晚于项目截止。更正后仅本包需重做条款和报价，项目资格需再次会审。",
      ),
    );
  if (action === "retire_lot")
    form.append(
      note(
        "将放弃 " +
          cmd.lot +
          " · " +
          lot.title +
          "。保留历史且不再纳入交接，原代号不能复用。其余标包需重新会审参投资格。",
      ),
    );
  if (action === "withdraw")
    form.append(note("撤回后旧清单立即失效，重新交接需再次冻结及双人放行。"));
  if (action === "amend")
    form.append(note("只重开当前条款。既有答复保留历史，须重新核实。"));
  if (action === "requirement" || action === "amend") {
    hidden.add("doc");
    hidden.add("number");
    hidden.add("excerpt");
    const page = select(
      Object.keys(lot.pages).map((k) => [k, k]),
      cmd.doc + "/" + cmd.number,
    );
    const source = n("textarea"),
      fragment = n("textarea");
    source.rows = 5;
    source.readOnly = true;
    fragment.rows = 3;
    fragment.required = true;
    fragment.maxLength = 2000;
    const read = () => {
      source.value = lot.pages[page.value].text;
      fragment.value = source.value.slice(0, 2000);
    };
    page.onchange = read;
    read();
    const pick = button("使用选中原文", () => {
      if (source.selectionEnd > source.selectionStart)
        fragment.value = source.value.slice(
          source.selectionStart,
          source.selectionEnd,
        );
    });
    form.append(
      n("label", "", "引用来源 / 页码", page),
      n("label", "", "在原文中选中片段", source),
      pick,
      n("label", "", "核对引文（须在本页唯一）", fragment),
    );
    fields.doc = () => page.value.split("/")[0];
    fields.number = () => Number(page.value.split("/")[1]);
    fields.excerpt = () => fragment.value;
  }
  for (const [k, v] of Object.entries(cmd)) {
    if (hidden.has(k)) continue;
    if (k === "receipt" || (k === "proof" && action === "qualify")) {
      fields[k] = receipt(form, action === "qualify" ? "资格凭证" : "核验凭证");
      continue;
    }
    if (k === "lines") {
      fields[k] = lines(form, cmd, lot);
      continue;
    }
    if (k === "lots") {
      const box = n("fieldset", "", n("legend", "", "允许使用的标包"));
      const inputs = Object.entries(s.lots).map(([id, l]) => {
        const b = n("input");
        b.type = "checkbox";
        b.checked = lot ? l === lot : v.includes(id);
        b.value = id;
        box.append(n("label", "rsp-check", b, id + " · " + l.title));
        return b;
      });
      form.append(box);
      fields[k] = () => inputs.filter((b) => b.checked).map((b) => b.value);
      continue;
    }
    const options = {
      kind: ["mandatory", "score", "info"],
      currency: ["CNY", "USD", "GBP", "EUR", "SGD"],
      decision: ["pass", "return"],
    };
    let control;
    if (["writer", "reviewer", "owner", "recipient", "responder"].includes(k)) {
      control = select(
        ctx.editors.map((id) => [
          id,
          (ctx.names[id] || "成员") + " · " + id.slice(0, 8),
        ]),
        v,
      );
    } else if (options[k])
      control = select(
        options[k].map((x) => [x, esc(x)]),
        v,
      );
    else if (typeof v === "boolean")
      control = select(
        [
          ["yes", "是"],
          ["no", "否"],
        ],
        v ? "yes" : "no",
      );
    else {
      const multi = [
        "question",
        "reply",
        "text",
        "alternative",
        "note",
        "reason",
      ].includes(k);
      control = n(multi ? "textarea" : "input");
      control.value = v;
      control.required = k !== "alternative";
      if (multi) control.rows = 3;
      if (typeof v === "number") {
        control.type = "number";
        control.min = 1;
        control.step = 1;
      }
    }
    control.name = k;
    const label =
      k === "reason" && action !== "withdraw"
        ? action === "retire_lot"
          ? "放弃原因"
          : "更正缘由与公告编号"
        : k === "due" && ["adjust_lot", "adjust_deadline"].includes(action)
          ? "新截止时刻（含时区）"
          : k === "text" && action === "promise"
            ? "核准服务范围"
            : k === "text" && action === "answer"
              ? "应答内容"
              : esc(k);
    form.append(n("label", "", label, control));
    fields[k] = () =>
      typeof v === "number"
        ? Number(control.value)
        : typeof v === "boolean"
          ? control.value === "yes"
          : control.value;
  }
  const send = n(
    "button",
    ["withdraw", "retire_lot"].includes(action) ? "rsp-negative" : "primary",
    label,
  );
  send.type = "submit";
  form.append(send);
  form.onsubmit = (e) => {
    e.preventDefault();
    const value = structuredClone(cmd);
    for (const [k, read] of Object.entries(fields)) value[k] = read();
    ui.send(label, value);
  };
  return group;
}
function corrections(s, who) {
  const box = n(
    "details",
    "",
    n("summary", "", "截止更正与弃标记录 · " + s.corrections.length),
  );
  for (const row of s.corrections.slice().reverse()) {
    const d = n(
      "details",
      "",
      n(
        "summary",
        "",
        actions[row.action] + " · " + who(row.by) + " · " + when(row.at),
      ),
      note(row.reason),
    );
    if (row.before)
      d.append(note("项目　" + when(row.before) + " → " + when(row.after)));
    for (const change of row.changes) {
      d.append(
        note(
          change.lot +
            "　" +
            when(change.before) +
            " → " +
            (change.after ? when(change.after) : "放弃"),
        ),
      );
      const retired = s.retired?.[change.lot];
      if (!change.after && retired) {
        d.append(
          note(
            retired.title +
              " · 保留 " +
              Object.keys(retired.items).length +
              " 条要求、" +
              retired.prices.length +
              " 版报价",
          ),
        );
        for (const [id, x] of Object.entries(retired.items))
          d.append(note(id + " · " + x.title + " · " + x.citation.excerpt));
      }
    }
    d.append(n("small", "rsp-mono", "依据 " + row.receipt));
    box.append(d);
  }
  return box;
}
function ledger(s, who) {
  const d = n("details", "", n("summary", "", "办理记录 · " + s.events.length));
  const list = n("ol", "rsp-log");
  for (const v of s.events.slice().reverse()) {
    const row = n(
      "li",
      "",
      actions[v.action] || v.action,
      n("small", "", who(v.by) + " · " + when(v.at)),
    );
    if (v.lot)
      row.append(n("small", "", v.lot + (v.clause ? " / " + v.clause : "")));
    if (v.action === "withdraw") {
      const event = s.withdrawals.find((w) => w.at === v.at && w.by === v.by);
      if (event)
        row.append(note(event.reason), n("small", "rsp-mono", event.stamp));
    }
    list.append(row);
  }
  d.append(list);
  return d;
}
function detail(lot, x, who) {
  const box = n("div", "rsp-card");
  if (!x) return box;
  const cite = x.citation;
  box.append(
    n(
      "small",
      "",
      esc(x.kind) + " · " + cite.page + " · 第 " + x.edition + " 版",
    ),
    n("h3", "", x.title),
    n("blockquote", "", cite.excerpt),
    n("small", "", tracer(cite)),
  );
  const full = n(
    "details",
    "",
    n("summary", "", "查看整页及摘要"),
    n("p", "rsp-doc", lot.pages[cite.page].text),
    n("small", "rsp-mono", cite.hash),
  );
  box.append(full);
  for (const a of x.amendments)
    box.append(
      n(
        "details",
        "",
        n("summary", "", "补遗 " + a.from.page + " → " + a.to.page),
        note(a.from.excerpt),
        note(a.to.excerpt),
      ),
    );
  for (const q of x.questions)
    box.append(
      n(
        "details",
        "",
        n(
          "summary",
          "",
          q.reply ? "已澄清" : "待 " + who(q.responder.by) + " 澄清",
        ),
        note(q.question),
        note(q.reply || "待答复"),
      ),
    );
  if (x.proof)
    box.append(
      note(
        "证明 " + x.proof + " · " + (x.proof_ok ? "覆盖标包截止" : "已失效"),
      ),
    );
  if (x.assigned)
    box.append(
      note("撰写 " + who(x.writer.by) + "　复核 " + who(x.reviewer.by)),
    );
  if (x.current)
    box.append(
      n("h4", "", "当前答复 · v" + x.responses.length),
      nodeCopy(x.responses.at(-1).text),
    );
  if (x.promise)
    box.append(
      n("h4", "", "承诺范围"),
      note(x.promise.text),
      n("small", "", who(x.promise.owner.by) + " · " + when(x.promise.due)),
    );
  if (x.responses.length) {
    const history = n(
      "details",
      "",
      n("summary", "", "答复与意见 · " + x.responses.length + " 版"),
    );
    for (const r of x.responses.slice().reverse()) {
      history.append(
        n("h4", "", "v" + r.version + "　" + who(r.by)),
        nodeCopy(r.text),
      );
      if (r.alternative) history.append(note("替代方案　" + r.alternative));
      for (const v of x.comments.filter((c) => c.version === r.version))
        history.append(
          note(esc(v.decision) + " · " + who(v.by) + "　" + v.note),
        );
    }
    box.append(history);
  }
  return box;
}
function nodeCopy(text) {
  return n("p", "rsp-copy", text);
}
function tracer(cite) {
  return "原文第 " + (cite.start + 1) + "–" + cite.end + " 个字符";
}

export function render(view, ui) {
  const { ctx, state: s, examples, result } = view;
  const who = (id) => (id ? ctx.names[id] || "已离开项目" : "未分派");
  const root = n("div", "rsp");
  ui.mount(root);
  if (!s.source) {
    root.append(
      n(
        "div",
        "rsp-card",
        n("h2", "", "从投标决定开始"),
        note(
          "可转入已通过复核的商机，或为当前项目单独建档。资格会审须由另一位编辑完成。",
        ),
        note(
          "示例仅用于隔离演练，实际操作前请核实工期、分工与证明。这里不会对外提交。",
        ),
        ...examples.map((row) => command(ui, ctx, s, row)),
      ),
    );
    return;
  }
  const a = s.assessment;
  const ids = Object.keys(s.lots);
  const labelsByGroup = {
    setup: "标包与条款",
    evidence: "证明与澄清",
    review: "答复与复核",
    costs: "报价",
    seal: "放行交接",
  };
  let lid = ids.includes(result?.selection?.lot)
      ? result.selection.lot
      : ids[0],
    cid;
  let area =
    Object.keys(groups).find((k) => groups[k].includes(result?.action)) ||
    "setup";
  if (s.frozen) area = "seal";
  let dirty = false;
  root.addEventListener("input", (e) => {
    if (e.target.closest("form")) dirty = true;
  });
  function draw() {
    const lot = s.lots[lid];
    const x = lot?.items[cid];
    root.replaceChildren();
    const phase = !s.current
      ? "来源失效"
      : s.accepted
        ? "已交付签收"
        : s.released
          ? "待交付签收"
          : s.frozen && !s.intact
            ? "请撤回重核"
            : s.frozen
              ? "已冻结"
              : !s.admitted
                ? "待资格会审"
                : a.ready
                  ? "可组卷"
                  : "逐条复核";
    const header = n(
      "div",
      "rsp-overview",
      n(
        "div",
        "",
        n(
          "small",
          "",
          (s.linked ? "跟进项目转入" : "独立应标") +
            " · 负责人 " +
            who(s.leader.by),
        ),
        n("h2", "", s.source.title),
        n("small", "", "投标截止　" + when(s.source.due)),
      ),
      n("span", "rsp-badge", phase),
    );
    const count = n(
      "div",
      "rsp-stats",
      caption("标包清单", String(ids.length)),
      caption("条款已核", a.complete + " / " + a.total),
      caption("强制项未清", String(a.mandatory_open)),
      caption("合规覆盖率", a.coverage_bp / 100 + "%"),
    );
    root.append(header, count);
    if (!s.current)
      root.append(
        note(
          "来源或项目授权已变化。暂停组卷和流转，请核对后重新绑定；已冻结时先撤回。",
        ),
      );
    else if (!s.admitted)
      root.append(
        note(
          s.qualification && !s.qualification.passed
            ? "参投资格未通过，请核对资质、履约能力与利益冲突。"
            : "需其他项目成员先完成资格会审。",
        ),
      );
    if (s.qualification) {
      const q = s.qualification;
      root.append(
        n(
          "details",
          "",
          n(
            "summary",
            "",
            "资格会审 · " + who(q.by) + " · " + (q.passed ? "通过" : "待补齐"),
          ),
          note(
            ["qualified", "fit", "independent"]
              .map((k) => esc(k) + (q[k] ? " · 是" : " · 否"))
              .join("　"),
          ),
          note(q.note),
          n("small", "rsp-mono", q.proof),
        ),
      );
    }
    if (s.corrections?.length) root.append(corrections(s, who));
    if (!s.on_time && !s.released)
      root.append(
        note(
          s.frozen
            ? "已到截止时间，需先撤回冻结。"
            : "已有标包或项目到期。负责人可在标包与条款中凭公告更正截止或放弃本标包。转入项目延期须先在上游复核。",
        ),
      );
    for (const action of examples.filter((e) =>
      ["qualify", "renew", "lot", "adjust_deadline"].includes(e.cmd.action),
    )) {
      root.append(command(ui, ctx, s, action, lot));
    }
    const tabs = n("div", "rsp-tabs");
    for (const [k, title] of Object.entries(labelsByGroup)) {
      const btn = button(title, () =>
        change(() => {
          area = k;
        }, "tab-" + k),
      );
      btn.setAttribute("aria-pressed", k === area);
      btn.dataset.response = "tab-" + k;
      tabs.append(btn);
    }
    root.append(tabs);
    const layout = n("div", "rsp-columns"),
      left = n("div", "rsp-card"),
      right = n("div", "rsp-card");
    root.append(layout);
    layout.append(left, right);
    left.append(n("h3", "", "合规矩阵"));
    for (const warning of a.gates) {
      const keys = warning.split("/");
      left.append(
        n(
          "small",
          "rsp-alert",
          keys.length === 2
            ? keys[0] + " · " + esc(keys[1])
            : warning === "lots"
              ? "待建立首个标包"
              : esc(warning),
        ),
      );
    }
    if (ids.length) {
      const pick = select(
        ids.map((id) => [id, id + " · " + s.lots[id].title]),
        lid,
      );
      pick.dataset.response = "lot";
      pick.onchange = () => {
        const choice = pick.value;
        pick.value = lid;
        change(() => {
          lid = choice;
          cid = Object.keys(s.lots[lid].items)[0];
        }, "lot");
      };
      left.append(n("label", "", "当前标包", pick));
      const progress = a.by_lot[lid];
      left.append(
        n(
          "small",
          "",
          "本包已核 " +
            progress.complete +
            " / " +
            progress.total +
            " · 覆盖 " +
            progress.coverage_bp / 100 +
            "%",
        ),
      );
      const time = s.deadlines.find((v) => v.lot === lid);
      left.append(
        n(
          "small",
          time.status === "open" ? "" : "rsp-alert",
          when(time.due) +
            " · " +
            (time.status === "closed"
              ? "已截标"
              : "余 " +
                Math.floor(time.remaining_minutes / 60) +
                " 小时 " +
                (time.remaining_minutes % 60) +
                " 分钟"),
        ),
      );
      const queue = n("div", "rsp-list");
      for (const l of a.lines.filter((v) => v.lot === lid)) {
        const btn = button("", () =>
          change(() => {
            cid = l.clause;
          }, "clause-" + l.clause),
        );
        btn.dataset.response = "clause-" + l.clause;
        if (cid === l.clause) btn.setAttribute("aria-current", "true");
        btn.append(
          n("small", "", esc(l.kind) + " · " + l.clause),
          n("span", "", l.title),
          n(
            "small",
            l.blockers.length ? "rsp-alert" : "",
            l.blockers
              .map((b) => (b === "proof" ? "待补证明" : esc(b)))
              .join(" · ") || "已复核",
          ),
        );
        queue.append(btn);
      }
      if (!queue.childElementCount)
        queue.append(note("请先登记原文，再从页内拆分条款。"));
      left.append(queue);
    } else left.append(note("先确认参投资格，再建立标包和限价。"));
    left.append(ledger(s, who));
    right.append(n("h3", "", labelsByGroup[area]));
    if (x && ["setup", "review", "evidence"].includes(area))
      right.append(detail(lot, x, who));
    if (area === "evidence") {
      for (const [id, p] of Object.entries(s.proofs)) {
        right.append(
          n(
            "details",
            "",
            n("summary", "", id + " · " + p.title),
            note("适用 " + p.lots.join("、")),
            !p.active
              ? n("small", "rsp-alert", "尚未生效、已过期或登记人授权失效")
              : !lot || !p.lots.includes(lid)
                ? n("small", "", lot ? "不适用于当前标包" : "暂无在办标包")
                : n(
                    "small",
                    "",
                    Date.parse(p.expires) < Date.parse(lot.due)
                      ? "未覆盖当前标包截止"
                      : "有效期覆盖当前标包截止",
                  ),
            note(when(p.valid_from) + " 至 " + when(p.expires)),
            n("small", "rsp-mono", p.receipt),
          ),
        );
      }
    }
    if (area === "costs" && lot) {
      right.append(caption("本包限价", money(lot.limit, lot.currency)));
      for (const price of lot.prices.slice().reverse()) {
        const d = n(
          "details",
          "",
          n(
            "summary",
            "",
            "第 " +
              price.version +
              " 版 · " +
              money(price.amount, lot.currency) +
              " · " +
              who(price.by),
          ),
        );
        for (const line of price.lines)
          d.append(
            note(
              line.sku +
                "　" +
                line.quantity +
                " × " +
                money(line.unit, lot.currency),
            ),
          );
        right.append(d);
      }
    }
    if (area === "seal") {
      if (s.deadlines.length) {
        const calendar = n(
          "details",
          "",
          n("summary", "", "全部标包时限 · " + s.deadlines.length),
        );
        for (const row of s.deadlines)
          calendar.append(
            note(
              row.lot +
                " · " +
                when(row.due) +
                " · " +
                { open: "正常", closed: "已截标", urgent: "不足一天" }[
                  row.status
                ],
            ),
          );
        calendar.open = result?.action === "calendar";
        right.append(calendar);
      }
      right.append(
        note(
          "冻结后禁止修改。负责人先确认，再交另一名项目成员复核。仅生成内部交接清单，不会向采购平台发送材料。",
        ),
      );
      if (s.frozen) {
        right.append(
          n("small", "rsp-mono", s.frozen.stamp),
          note(
            "签核 " +
              s.frozen.signs.length +
              "/2 · 接收 " +
              who(s.frozen.recipient.by),
          ),
        );
        for (const sign of s.frozen.signs)
          right.append(note(who(sign.by) + "　" + when(sign.at)));
      }
      if (result?.handover) {
        const file = result.handover;
        right.append(
          note("交付承诺 " + file.commitments.length + " 项"),
          button(
            "下载内部交接单",
            () => {
              const a = n("a");
              a.href = URL.createObjectURL(
                new Blob([JSON.stringify(file, null, 2)], {
                  type: "application/json",
                }),
              );
              a.download = "internal-handover-" + file.id + ".json";
              a.click();
              setTimeout(() => URL.revokeObjectURL(a.href), 4000);
            },
            "primary",
          ),
        );
      }
    }
    const available = examples.filter(
      ({ cmd: c }) =>
        groups[area].includes(c.action) &&
        !["qualify", "renew", "lot"].includes(c.action) &&
        (!c.lot || c.lot === lid) &&
        (!c.clause || c.action === "requirement" || c.clause === cid),
    );
    if (area === "costs" && lot?.price)
      right.append(
        note(
          lot.price_approved && lot.price_live
            ? "已由 " + who(lot.payment.by) + " 独立核准"
            : "当前价格待复核",
        ),
      );
    for (const e of available) right.append(command(ui, ctx, s, e, lot));
    if (!available.length)
      right.append(
        note("当前没有可办理的操作。请核对左侧缺项、角色分工和截止时间。"),
      );
  }
  function change(fn, target) {
    const go = () => {
      dirty = false;
      fn();
      draw();
      root.querySelector('[data-response="' + target + '"]')?.focus();
    };
    if (!dirty) {
      go();
      return;
    }
    const modal = n(
      "dialog",
      "",
      n("h3", "", "放弃尚未提交的输入？"),
      note("切换视图会清空当前表单。"),
    );
    modal.append(
      button("继续填写", () => modal.close()),
      button("放弃输入并切换", () => {
        modal.close();
        go();
      }),
    );
    modal.setAttribute("aria-label", "放弃尚未提交的输入？");
    root.append(modal);
    modal.onclose = () => modal.remove();
    modal.showModal();
  }
  const clauses = Object.keys(s.lots[lid]?.items || {});
  cid = clauses.includes(result?.selection?.clause)
    ? result.selection.clause
    : clauses[0];
  draw();
}
