// Minor units stay integers across the API. Format only at the workbench boundary.
const CURRENCIES = ["CNY", "EUR", "GBP", "SGD", "USD"];
const STAGES = { mutual: "客户计划", pilot: "售前验证", rollout: "上线交接" };
const HINTS = {
  matched: "依据当前记录检索",
  no_evidence: "暂无匹配的风险依据。请核对成交日、凭据或买方决策。",
  not_configured: "未启用本地模型，保留规则结果。",
  consistent: "本地模型两次首选一致，仍需人工判断。",
  position_sensitive: "颠倒顺序后结论变化，已保留规则结果。",
  irrelevant: "模型首选与问题无关，已保留规则结果。",
  invalid: "模型未返回完整候选，已保留规则结果。",
  timeout: "模型超时，已保留规则结果。",
  cooldown: "模型暂时停用，已保留规则结果。",
};
function add(root, tag, text, cls) {
  const n = document.createElement(tag);
  if (text !== undefined) n.textContent = text;
  if (cls) n.className = cls;
  root.append(n);
  return n;
}
function field(root, key, label, value, kind = "text", values) {
  const box = add(root, "label", label);
  const input = add(
    box,
    values ? "select" : kind === "long" ? "textarea" : "input",
  );
  if (values)
    for (const [v, title, blocked] of values) {
      const opt = add(input, "option", title);
      opt.value = v;
      opt.disabled = !!blocked;
    }
  else if (kind !== "long") input.type = kind;
  else input.rows = 3;
  input.name = key;
  input.value = value;
  input.autocomplete = "off";
  input.required = true;
  return input;
}
function moneyInput(root, key, label, amount) {
  const input = field(root, key, label, (amount / 100).toFixed(2), "text");
  input.inputMode = "decimal";
  input.pattern = "(?:0|[1-9][0-9]{0,11})(?:[.][0-9]{1,2})?";
  input.title = "正数或零，最多两位小数，不含千分符。";
  return input;
}
function units(s) {
  const [whole, tail = ""] = s.split(".");
  return Number(whole) * 100 + Number(tail.padEnd(2, "0"));
}
function click(root, text, fn, cls) {
  const b = add(root, "button", text, cls);
  b.type = "button";
  b.onclick = fn;
  return b;
}
function fold(root, label, opened = false) {
  const d = add(root, "details");
  d.open = opened;
  add(d, "summary", label);
  return d;
}
function form(root, label, run) {
  const f = add(root, "form");
  const box = add(f, "div", undefined, "ol-fields");
  const error = add(f, "small", undefined, "ol-error");
  error.setAttribute("role", "alert");
  const button = add(f, "button", label, "primary");
  button.type = "submit";
  f.onsubmit = (e) => {
    e.preventDefault();
    const problem = run(Object.fromEntries(new FormData(f)));
    error.textContent = problem || "";
  };
  return box;
}
function cash(v, code) {
  return new Intl.NumberFormat("zh-CN", {
    style: "currency",
    currency: code,
    currencyDisplay: "code",
  }).format(v / 100);
}
function metrics(box, items) {
  const m = add(box, "div", undefined, "ol-metrics");
  for (const [label, value] of items) {
    const cell = add(m, "div");
    add(cell, "small", label);
    add(cell, "strong", value);
  }
}
function proposal(root, ex, s, ui) {
  const cmd = ex.cmd;
  const d = fold(
    root,
    "填写" + (s.current ? "新一轮预测" : "本次预测"),
    !s.current || ["已退修", "待重报", "已撤回"].includes(s.phase),
  );
  add(
    d,
    "p",
    "申报后需由另一位项目成员核对。提交新一轮会暂停上一轮预测，历史版本仍可查。",
  );
  const fields = form(d, ex.label, (v) => {
    if (v.close > v.horizon) return "预计成交日不能晚于本次期末。";
    if (v.close > v.expires) return "请补充覆盖预计成交日的有效凭据。";
    if (!v.evidence.includes(v.quote)) return "请从原文中逐字选择引用。";
    const amount = units(v.amount),
      probability = units(v.probability);
    if (!(amount > 0 && amount <= 1e12 && probability <= 10000))
      return "金额须大于零且不超过一百亿，概率须在 0 至 100 之间。";
    const pins =
      v.tier === "管道"
        ? {}
        : v.tier === "争取"
          ? { mutual: s.pins.mutual }
          : s.pins;
    ui.send(ex.label, {
      ...cmd,
      ...v,
      pins,
      amount,
      probability,
      expires: v.expires + "T23:59:59Z",
    });
  });
  const currency = field(
    fields,
    "currency",
    "预测币种",
    cmd.currency,
    "",
    CURRENCIES.map((c) => [c, c, !!s.current && cmd.currency !== c]),
  );
  const amt = moneyInput(
    fields,
    "amount",
    "预计金额（元或币种主单位）",
    cmd.amount,
  );
  const prob = moneyInput(
    fields,
    "probability",
    "赢单概率（%）",
    cmd.probability,
  );
  const tier = field(fields, "tier", "内部分类", cmd.tier, "", [
    ["管道", "管道"],
    ["争取", "争取 · 已有客户计划", !s.pins.mutual],
    ["承诺", "承诺 · 已核实技术验证", !s.can_commit],
  ]);
  if (!s.can_commit)
    add(
      fields,
      "small",
      s.requires_rollout
        ? "列为承诺需从客户计划接续验证，并完成关联的上线交接。"
        : "列为承诺需从客户计划接续验证并通过复核。独立验证不能代替关联交接。",
      "ol-full",
    );
  const summary = add(fields, "output", undefined, "ol-full ol-live");
  const recalc = () => {
    const preview = units(amt.value) * units(prob.value);
    summary.textContent =
      Number.isSafeInteger(preview) &&
      preview >= 0 &&
      units(prob.value) <= 10000
        ? "按当前概率加权　" +
          cash(Math.round(preview / 10000), currency.value) +
          "　·　" +
          tier.value +
          "预测"
        : "请核对金额与概率";
  };
  fields.addEventListener("input", recalc);
  recalc();
  for (const [key, label] of [
    ["close", "预计成交日"],
    ["horizon", "本次期末"],
  ])
    field(fields, key, label, cmd[key], "date");
  field(fields, "locator", "来源与页码", "", "text").placeholder =
    "如 会议纪要第 3 页";
  field(
    fields,
    "expires",
    "依据有效至（UTC 当日末）",
    cmd.expires.slice(0, 10),
    "date",
  );
  field(
    fields,
    "evidence",
    "脱敏原文段落",
    "",
    "long",
  ).parentElement.classList.add("ol-full");
  field(fields, "quote", "逐字摘录", "", "long");
  field(fields, "reason", "判断或修订理由", "", "long");
}
function followup(root, ex, ui) {
  const cmd = ex.cmd;
  const d = fold(root, ex.label, cmd.approve === true);
  if (cmd.action === "record") {
    const box = form(d, ex.label, (v) => {
      const actual = units(v.actual),
        won = v.won === "won";
      if (won && actual <= 0) return "赢单请填写已核实的实际金额。";
      ui.send(ex.label, {
        ...cmd,
        won,
        actual: won ? actual : 0,
        on: v.on,
        receipt: v.receipt,
      });
    });
    const won = field(box, "won", "客户决定", "won", "", [
      ["won", "赢单"],
      ["lost", "失单"],
    ]);
    const actual = moneyInput(
      box,
      "actual",
      "实际签约额（主单位）",
      cmd.actual,
    );
    won.onchange = () => {
      actual.readOnly = won.value === "lost";
      actual.value = actual.readOnly ? "0" : (cmd.actual / 100).toFixed(2);
    };
    field(box, "on", "客户决定日", cmd.on, "date");
    field(box, "receipt", "结果凭据定位", "");
  } else {
    const box = form(d, ex.label, (v) => ui.send(ex.label, { ...cmd, ...v }));
    field(
      box,
      "note",
      cmd.action === "withdraw" ? "撤回原因" : "核对依据与意见",
      "",
      "long",
    ).parentElement.classList.add("ol-full");
  }
}
function questions(root, signals, ui) {
  const panel = fold(root, "下次会谈要核实什么", true);
  for (const item of signals.items) {
    const x = add(panel, "div", undefined, "ol-risk");
    add(x, "b", item.reason);
    add(x, "span", item.quote);
  }
  if (!signals.items.length) {
    add(panel, "p", "没有触发当前检查条件，仍需核对客户原始材料。");
    return;
  }
  const f = add(panel, "form"),
    q = field(f, "question", "按当前记录提问", "下次该问什么");
  const send = (extra, label) =>
    ui.send(label, { question: q.value, stamp: signals.stamp, ...extra });
  f.onsubmit = (e) => {
    e.preventDefault();
    send({ action: "question" }, "查本次风险");
  };
  add(f, "button", "查本次风险", "primary").type = "submit";
  if (signals.items.length < 2) return;
  const d = fold(panel, "可选 · 本机换序复查");
  add(
    d,
    "p",
    "先在上方填写单一主题，例如“采购谁拍板”。勾选对应提示和至少一条对照。只把通用问题与勾选的通用提示交给本机模型。",
  );
  const picked = [];
  for (const item of signals.items) {
    const label = add(d, "label", undefined, "ol-check");
    const x = add(label, "input");
    x.type = "checkbox";
    x.value = item.key;
    add(label, "span", item.quote);
    picked.push(x);
  }
  const run = click(d, "交换顺序核对两次", () => {
    if (q.reportValidity())
      send(
        {
          action: "compare_signals",
          keys: picked.filter((x) => x.checked).map((x) => x.value),
          budget: 3000,
        },
        "换序复查",
      );
  });
  const toggle = () => {
    run.disabled = picked.filter((x) => x.checked).length < 2;
  };
  d.addEventListener("change", toggle);
  toggle();
}
export function render({ state: s, examples, result: r, ctx }, ui) {
  const row = s.current;
  const root = document.createElement("section");
  root.className = "ol-panel";
  ui.mount(root);
  const head = add(root, "div", undefined, "ol-heading");
  add(head, "h2", row ? "本轮经营预测" : "本期能落下多少订单");
  add(head, "span", row ? s.phase : "尚未申报", "ol-badge");
  if (r?.meeting) {
    const m = r.meeting,
      fmt = (v) => cash(v, m.currency);
    add(
      root,
      "p",
      m.horizon +
        " 期末 · 同币种在途 " +
        m.open +
        " 笔 · 已核结果 " +
        m.closed +
        " 笔",
    );
    if (m.limited)
      add(
        root,
        "p",
        "仅显示当前项目与最多 29 个获准项目。下列数据为局部估算，不能作为团队总额。",
        "ol-error",
      );
    metrics(root, [
      ["已核期内签约", fmt(m.actual)],
      ["未结加权额", fmt(m.pipeline)],
      ["预测合计", fmt(m.projected)],
      ["目标缺口", fmt(m.shortfall)],
    ]);
    add(root, "h3", "最大一笔没能签下，会差多少");
    add(
      root,
      "p",
      "若扣除 " +
        fmt(m.largest) +
        " 的未结加权额，目标缺口为 " +
        fmt(m.stress_gap) +
        "。",
    );
    add(
      root,
      "p",
      "已结案概率误差（Brier，越低越好） " +
        (m.brier === null ? "暂无样本" : m.brier.toFixed(4)) +
        "　金额误差（WAPE） " +
        (m.wape_bps === null
          ? "无有效分母"
          : (m.wape_bps / 100).toFixed(2) + "%") +
        "　跨期赢单 " +
        m.late +
        " 笔",
    );
    if (Object.keys(m.excluded).length)
      add(
        root,
        "small",
        "未纳入　" +
          Object.entries(m.excluded)
            .map(([k, v]) => k + " " + v)
            .join(" · "),
      );
    ui.download("下载脱敏例会摘要", "outlook-review.json", r);
  } else if (r?.items) {
    add(
      root,
      "p",
      HINTS[r.reason] || "模型暂时不可用，已保留规则结果。",
      "ol-live",
    );
    for (const item of r.items) add(root, "p", item.quote);
  }
  if (row) {
    const money = (n) => cash(n, row.currency);
    metrics(root, [
      ["预计金额", money(row.amount)],
      ["赢单概率", row.probability / 100 + "%"],
      ["预计成交", row.close],
      ["本次期末", row.horizon],
    ]);
    if (s.period_pending)
      add(
        root,
        "p",
        "期末已过，本笔暂不计入预测合计。请核对赢输结果或调整预计成交日。",
        "ol-error",
      );
    if (s.phase === "已结案 · 历史")
      add(
        root,
        "p",
        "以下为封存的期末结果。引用依据或授权已经变化，本笔不参与当前经营汇总。",
        "ol-error",
      );
    if (s.phase === "待重报")
      add(
        root,
        "p",
        "前提或授权已变化，本轮不再进入汇总。请核对原项目、期限及上游凭据。",
        "ol-error",
      );
    if (row.quote) {
      add(root, "blockquote", row.quote);
      add(
        root,
        "small",
        row.locator +
          "　·　" +
          row.tier +
          "　·　" +
          (ctx.names[row.author.by] || "项目成员") +
          "　·　原文有效至 " +
          row.expires.slice(0, 10),
      );
      if (Date.parse(s.effective_until) < Date.parse(row.expires))
        add(
          root,
          "p",
          "关联依据先到期，请在 " +
            new Date(s.effective_until)
              .toISOString()
              .slice(0, 16)
              .replace("T", " ") +
            " UTC 前复核。逾期将暂停汇总。",
          "ol-live",
        );
      add(root, "p", row.reason);
      if (row.evidence) add(fold(root, "对照原文段落"), "p", row.evidence);
      if (row.review) add(root, "p", "复核意见　" + row.review.note);
      if (row.returns?.length)
        add(root, "p", "结果退回　" + row.returns.at(-1).review.note);
      if (row.outcome)
        add(
          root,
          "p",
          row.outcome.on +
            "　" +
            (row.outcome.won ? "赢单 " + money(row.outcome.actual) : "失单") +
            "　" +
            row.outcome.receipt,
        );
    }
    if (s.score)
      add(
        root,
        "p",
        (s.score.late_win ? "跨期赢单，原期计零。" : "") +
          "期内金额与加权预期差额　" +
          money(s.score.variance),
        "ol-live",
      );
    if (s.trend.bridge) {
      const b = s.trend.bridge;
      const d = fold(
        root,
        "预测变化 · 连续滑期 " +
          s.trend.slips +
          " 次，累计 " +
          s.trend.days +
          " 天",
        true,
      );
      add(d, "p", "按前一期末 " + b.cutoff + " 对齐。负值表示从该期减少。");
      metrics(d, [
        ["上期加权", money(b.prior)],
        ["金额影响", money(b.amount)],
        ["概率影响", money(b.probability)],
        ["跨期影响", money(b.timing)],
        ["调整后", money(b.closing)],
      ]);
    }
  } else
    add(
      root,
      "p",
      "先核对当前项目的依据，或直接查看同币种、同期末的项目汇总。金额仅用于内部规划。",
    );
  const steps = add(root, "div", undefined, "ol-links");
  for (const [key, label] of Object.entries(STAGES))
    click(steps, label + (s.pins[key] ? " · 可引用" : " · 待核对"), () =>
      ui.open(key),
    );
  for (const ex of examples) {
    if (ex.cmd.action === "propose") proposal(root, ex, s, ui);
    else if (!["meeting", "question", "withdraw"].includes(ex.cmd.action))
      followup(root, ex, ui);
  }
  if (s.signals) questions(root, s.signals, ui);
  const meeting = examples.find((e) => e.cmd.action === "meeting");
  const d = fold(root, "跨项目例会 · 按期末和币种汇总");
  const box = form(d, meeting.label, (v) =>
    ui.send(meeting.label, { ...meeting.cmd, ...v, target: units(v.target) }),
  );
  field(
    box,
    "currency",
    "汇总币种",
    meeting.cmd.currency,
    "",
    CURRENCIES.map((k) => [k, k]),
  );
  field(box, "horizon", "汇总期末", meeting.cmd.horizon, "date");
  moneyInput(box, "target", "团队目标（主单位）", 0);
  if (s.history.length) {
    const history = fold(root, "历史申报 · " + s.history.length + " 版");
    for (const h of s.history.slice().reverse())
      add(
        history,
        "p",
        h.horizon +
          " 期末　" +
          h.tier +
          " · " +
          h.phase +
          "　" +
          cash(h.amount, h.currency) +
          " × " +
          h.probability / 100 +
          "%　预计 " +
          h.close,
      );
  }
  for (const ex of examples)
    if (ex.cmd.action === "withdraw") followup(root, ex, ui);
}
