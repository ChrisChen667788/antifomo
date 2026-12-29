// The shell renders all text through textContent and supplies the authenticated command sender.
const reasons = {
  discount: "折扣超限",
  margin: "毛利不足",
  payment_window: "账期超限",
  nonstandard_service: "非标服务",
};
const roles = {
  finance: "财务",
  sales_lead: "销售负责人",
  service_lead: "服务负责人",
};
const issues = {
  duplicate_statement: "银行流水重复",
  duplicate_plan: "计划流水重复",
  repeated_receipts: "历史收款号重复",
  outside_statement: "银行流水跨期",
  outside_plan: "计划跨期",
  unused_fx: "未关联汇率",
  statement_only: "未关联流水",
  unconfirmed: "待核计划",
  overpaid: "超收余额",
};
const evidence = ["evidence", "复核凭证摘要（64 位小写 SHA-256）"];
const draft = [
  ["contract", "合同代号"],
  ["currency", "币种"],
  ["terms_days", "付款周期（天）"],
  ["lines", "逐项报价（数量、单价、成本、目录价、交期）"],
  ["promises", "承诺服务代号"],
];
const fields = {
  policy: [
    ["rules.max_discount_bps", "折扣上限（基点）"],
    ["rules.minimum_margin_bps", "毛利下限（基点）"],
    ["rules.terms_days", "最长账期（天）"],
    ["rules.allowed", "标准服务代号"],
    ["reviewers.sales_lead", "销售负责人 ID"],
    ["reviewers.finance", "财务负责人 ID"],
    ["reviewers.service_lead", "服务会签人 ID"],
  ],
  simulate: [...draft, ["candidate", "拟议规则 · 只做对照"]],
  quote: draft,
  review_quote: [["checks", "复核项序号"], evidence],
  milestone: [
    ["accepted_bps", "累计确认比例（基点）"],
    ["billed", "累计已开金额（分）"],
    evidence,
  ],
  invoice: [["requested", "本次拟申请金额（分）"]],
  cash: [
    ["reviewer", "接收人 ID"],
    ["balances", "期初未清余额（分）"],
    ["plan", "收款计划原文"],
    ["statement", "银行明细原文"],
    ["fx", "汇兑凭证原文（没有换汇时留空）"],
  ],
  review_cash: [["lines", "计划行号"], evidence],
  reassign_cash: [["reviewer", "新的复核人 ID"]],
  withdraw_cash: [evidence],
};
function money(n, currency) {
  // All supported currencies use two fractional digits. Avoid converting cents to a float.
  const digits = String(Math.abs(n)).padStart(3, "0");
  return (
    currency +
    " " +
    (n < 0 ? "−" : "") +
    digits.slice(0, -2) +
    "." +
    digits.slice(-2)
  );
}
function problems(ui, item) {
  for (const [key, label] of Object.entries(issues)) {
    if (item[key]?.length) ui.note(label + " · " + item[key].join("、"));
  }
  if (item.mismatches?.length)
    ui.table(
      ["计划行", "流水行", "差异字段"],
      item.mismatches.map((x) => [
        x.row || "—",
        x.statement_row || "—",
        x.fields.join("、"),
      ]),
    );
}
function changes(ui, quote) {
  const cell = (x) =>
    x
      ? x.quantity +
        " 件 · " +
        money(x.amount, quote.draft.currency) +
        " · " +
        x.due
      : "—";
  if (quote.changes.length)
    ui.table(
      ["货号", "原数量、金额、交期", "新数量、金额、交期", "差额"],
      quote.changes.map((x) => [
        x.sku,
        cell(x.before),
        cell(x.after),
        money(x.difference, quote.draft.currency),
      ]),
    );
}
function report(ui, result) {
  if (result?.kind === "simulation") {
    ui.heading("拟议规则对照");
    ui.note(
      result.policy
        ? "按已保存的规则版本 " + result.policy + " 比较。"
        : "尚未配置会签规则，使用演练基线。",
    );
    const rows = [];
    for (const [label, entries] of [
      ["现行", result.active_review],
      ["新增", result.added],
      ["移除", result.removed],
    ]) {
      for (const [item, key, role] of entries)
        rows.push([label, item || "整单", reasons[key], roles[role]]);
    }
    if (rows.length) ui.table(["会签变化", "条目", "原因", "转交"], rows);
    else ui.note("本次试算没有触发会签条件。");
    changes(ui, result);
    ui.download("导出模拟差异", "quote-comparison.json", result);
  } else if (result?.kind === "invoice") {
    ui.heading(
      result.hold
        ? "暂停申请 · 累计金额超过验收上限"
        : "未超本次确认上限 · 仍需人工审批",
    );
    ui.metrics([
      ["可开上限", money(result.ceiling_minor, result.currency)],
      ["未申请额度", money(result.remaining_minor, result.currency)],
      ["本次拟申请", money(result.requested, result.currency)],
    ]);
  } else if (result?.kind === "close_check") {
    ui.heading(
      !result.active_batches
        ? "未导入有效批次"
        : result.ready_for_manual_review
          ? "当前范围可送人工检查"
          : "关账前待处理",
    );
    for (const item of result.exceptions) {
      ui.note("#" + item.batch_id + " · " + item.start + " 至 " + item.end);
      problems(ui, item);
    }
    ui.download("导出账期检查单", "period-exceptions.json", result);
  }
}

function batch(ui, b) {
  ui.heading(
    "批次 #" +
      b.batch_id +
      (b.blocked ? " · 已暂停" : "") +
      " · " +
      b.start.slice(0, 10) +
      " 至 " +
      b.end.slice(0, 10),
  );
  ui.table(
    ["交接人", "复核人", "银行原件摘要"],
    [[b.actor, b.reviewer, b.original]],
  );
  if (b.blocked) {
    problems(ui, b.problems);
    return;
  }
  ui.table(
    ["合同 / 期次", "期初未清", "预计未清", "提示"],
    b.balances.map((x) => [
      x.contract + " / " + x.phase,
      money(x.outstanding, x.currency),
      money(x.projected_minor, x.currency),
      x.overpaid ? "超收待核" : "未过账",
    ]),
  );
  ui.table(
    [
      "计划行",
      "收款 / 流水",
      "入账时间",
      "合同金额",
      "银行净额",
      "冲正来源",
      "凭证",
    ],
    b.rows.map((x) => [
      x.line,
      x.receipt + " / " + x.bank_reference,
      x.booked,
      money(x.amount, x.currency),
      money(x.net_minor, x.bank_currency),
      x.reverse ? x.reverse + " / " + x.reverse_reference : "—",
      x.confirmation ? "已复核" : "待核",
    ]),
  );
  const fx = b.rows.filter((r) => r.rate);
  if (fx.length)
    ui.table(
      ["计划行", "换算方向", "汇率", "生效 / 截止", "已含手续费", "凭证摘要"],
      fx.map(({ line, rate: r }) => [
        line,
        r.source + " → " + r.target,
        r.numerator + " / " + r.denominator,
        r.valid_from + " / " + r.valid_until,
        money(r.fee_minor, r.target),
        r.evidence,
      ]),
    );
}

export function render({ state, examples, result, ctx }, ui) {
  const { policies = [], quotes = [], batches = [] } = state;
  const latest = new Map(quotes.map((row) => [row.draft.contract, row]));
  const current = Array.from(latest.values()).filter(
    (q) => q.policy === policies.length,
  );
  const active = batches.filter((b) => !b.withdrawn);
  const waiting = (b) => !b.blocked && b.rows.some((r) => !r.confirmation);
  ui.metrics([
    ["当前规则", policies.length || "未设"],
    ["在核报价", current.length],
    ["待核批次", active.filter(waiting).length],
    [
      "异常批次",
      active.filter((b) => b.blocked || b.balances.some((x) => x.overpaid))
        .length,
    ],
  ]);
  ui.note(
    "本页只生成内部复核记录。填报金额用分，比例用基点，10000 表示 100%。凭证原件由复核人另行检查。",
  );
  report(ui, result);
  ui.heading("报价与验收");
  if (policies.length) {
    const { rules, reviewers } = policies[policies.length - 1];
    ui.note(
      "折扣上限 " +
        rules.max_discount_bps +
        " 基点 · 毛利下限 " +
        rules.minimum_margin_bps +
        " 基点 · 最长 " +
        rules.terms_days +
        " 天",
    );
    ui.table(
      ["岗位", "指派账号"],
      Object.entries(reviewers).map(([k, v]) => [roles[k], v]),
    );
  } else ui.note("先模拟规则差异。管理员配置会签人后，由另一名成员提交报价。");
  for (const q of current.slice().reverse()) {
    const returned = q.checks.some((c) => c.decision === "return");
    ui.heading(
      q.draft.contract +
        " · 报价 #" +
        q.quote_id +
        (returned ? " · 已退回" : ""),
    );
    ui.note(
      "账期 " +
        q.draft.terms_days +
        " 天 · 服务 " +
        (q.draft.promises.join("、") || "未填"),
    );
    ui.table(
      ["货号", "数量", "单价", "目录价", "成本", "交期"],
      q.draft.lines.map((line) => [
        line.sku,
        line.quantity,
        money(line.unit_minor, q.draft.currency),
        money(line.catalogue_minor, q.draft.currency),
        money(line.cost_minor, q.draft.currency),
        line.due,
      ]),
    );
    if (q.previous) changes(ui, q);
    if (q.checks.length)
      ui.table(
        ["序号", "条目", "原因", "会签人", "状态"],
        q.checks.map((c) => [
          c.check,
          c.item || "整单",
          reasons[c.reason],
          c.owner === ctx.actor ? "我" : c.owner,
          c.decision === "checked"
            ? "已核"
            : c.decision === "return"
              ? "退回"
              : "待核",
        ]),
      );
    if (!returned && !q.checks.some((c) => !c.decision) && !q.milestones.length)
      ui.note("等待财务核对累计验收比例与已开发票。");
    const confirmed = q.milestones.at(-1);
    if (confirmed)
      ui.note(
        "已确认 " +
          confirmed.accepted_bps +
          " 基点 · 已开 " +
          money(confirmed.billed, q.draft.currency),
      );
  }
  const show = ({ cmd, label }) =>
    fields[cmd.action]
      ? ui.form(label, cmd, fields[cmd.action])
      : ui.action(label, cmd);
  ui.heading("试算与会签操作");
  examples
    .filter(
      (e) => !e.cmd.action.includes("cash") && e.cmd.action !== "close_check",
    )
    .forEach(show);
  ui.heading("银行流水与冲正");
  ui.note(
    "交接人与复核人须使用不同账号。演练数据按本项目生成，重复交接会触发冲突。关账检查仅覆盖已导入批次。",
  );
  if (ctx.editors.length < 2)
    ui.note("当前项目需有两名具备编辑权限的成员才能交接流水。");
  examples.filter((e) => e.cmd.action === "close_check").forEach(show);
  for (const b of active.slice().reverse()) batch(ui, b);
  if (examples.some((e) => e.cmd.action.includes("cash")))
    ui.heading("交接与复核操作");
  examples.filter((e) => e.cmd.action.includes("cash")).forEach(show);
}
