// All financial authority and rounding belong to the server. This page converts units only.
const phases = {
  draft: "起草中",
  review: "等待独立复核",
  approved: "已核准，待送达",
  delivered: "已送达，待客户答复",
  accepted: "已记录客户接受",
};
const labels = {
  reviewer: "独立复核人",
  currency: "报价币种",
  expires: "截止时刻（含时区）",
  item: "变更项",
  role: "工作岗位",
  quarters: "工时（小时）",
  rate: "每小时报价",
  cost_rate: "每小时成本",
  fee: "一次性报价",
  expense: "一次性成本",
  discount: "本项让价（%）",
  justification: "让步依据（有折扣必填）",
  payment: "付款及税费口径",
  requires: "交付前提",
  excludes: "排除事项",
  extra_discount: "再让价（%）",
  overrun: "人工超支（%）",
  reference: "凭据编号或定位",
  note: "核对意见",
  total: "客户确认金额",
  reason: "撤销原因",
};
const hints = {
  start:
    "每份报价只用一种币种。有效期不得超过 90 天和上游范围期限。若需特殊授权，请由非管理员起草，管理员复核。",
  price:
    "工时按 0.25 小时递增。让价适用于人工与一次性报价之和，免费请填 100%。一次只保存一项。",
  remove: "只清除本项估价，仍需重新填写，不改变已核准的需求范围。",
  terms: "三项内容会出现在报价预览中。请勿填写内部成本、审批信息或个人资料。",
  compare:
    "以当前净价为基数再让价，人工成本可同时上浮。一次性成本不变，不修改原报价。",
  approve:
    "请核对每项毛利、授权范围与条件。此操作只记录内部核准，不会发送报价。",
  return: "若只退回某一项，须修改该项才可再报。",
  deliver: "请先在系统外核对版本并送达。这里只记录送达凭据。",
  accept:
    "请按回执独立录入币种和金额，并核对客户授权及报价版本。不得复用送达凭据。",
  dispute: "将记录客户异议并退回起草。修订后须重新复核并登记送达。",
  withdraw: "撤销后该报价及下游引用即时失效，旧凭据仍不能复用。",
};
const limits = {
  quarters: [0.25, 10000],
  rate: [0.01, 10000000],
  cost_rate: [0.01, 10000000],
  fee: [0, 10000000000],
  expense: [0, 10000000000],
  total: [0, 10000000000],
  discount: [0, 100],
  extra_discount: [0, 100],
  overrun: [0, 100],
};
const digits = new Intl.NumberFormat("zh-CN", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const money = (value) => digits.format(value / 100);
const margin = (x) =>
  x.margin_tenths === null ? "无收入" : (x.margin_tenths / 10).toFixed(1) + "%";
function el(root, tag, value, cls) {
  const n = document.createElement(tag);
  if (value !== undefined) n.textContent = value;
  if (cls) n.className = cls;
  root.append(n);
  return n;
}
function fold(root, label, expanded = false) {
  const n = el(root, "details");
  el(n, "summary", label);
  n.open = expanded;
  return n;
}
function pair(root, key, value, warn = false) {
  const n = el(root, "div", undefined, "est-pair");
  el(n, "small", key);
  el(n, "span", value, warn ? "est-risk" : "");
}
function person(ctx, id) {
  return ctx.names[id] || id.slice(0, 8);
}
function choices(key, action, s, ctx) {
  if (key === "reviewer")
    return ctx.editors
      .filter(
        (id) => id !== ctx.actor && (action !== "assign" || s.reviewer !== id),
      )
      .map((id) => [
        id,
        person(ctx, id) + (ctx.admins.includes(id) ? " · 管理员" : ""),
      ]);
  if (key === "currency")
    return ["CNY", "USD", "GBP", "EUR", "SGD"].map((c) => [c, c]);
  if (key === "item") {
    const options = s.items
      .filter((i) => action !== "remove" || s.lines[i.id])
      .map((i) => [i.id, i.id + " · " + i.title]);
    if (action === "return") options.unshift(["", "退回整单"]);
    return options;
  }
}
function showValue(key, value) {
  if (value === null || value === undefined) return "";
  if (key === "quarters") return value / 4;
  return limits[key] ? (value / 100).toFixed(2) : value;
}
function form(root, { cmd, label }, s, ctx, ui, expanded) {
  const action = cmd.action;
  const keys = Object.keys(cmd).filter((k) => !["action", "stamp"].includes(k));
  const secondary = [
    "dispute",
    "return",
    "remove",
    "withdraw",
    "compare",
    "assign",
    "preview",
  ].includes(action);
  if (!keys.length) {
    const b = el(root, "button", label, secondary ? "" : "primary");
    b.type = "button";
    b.onclick = () => ui.send(label, cmd);
    return;
  }
  const container = fold(root, label, expanded);
  const box = el(container, "form");
  if (hints[action]) el(box, "p", hints[action]);
  const grid = el(box, "div", undefined, "est-grid");
  const inputs = {};
  for (const key of keys) {
    const caption =
      key === "note" && action === "dispute"
        ? "客户异议及修改要求"
        : labels[key];
    const wrap = el(
      grid,
      "label",
      caption,
      [
        "justification",
        "item",
        "note",
        "expires",
        "payment",
        "requires",
        "excludes",
      ].includes(key)
        ? "est-wide"
        : "",
    );
    const options = choices(key, action, s, ctx);
    const field = el(wrap, options ? "select" : "input");
    field.name = key;
    field.setAttribute("aria-label", caption);
    field.required =
      key !== "justification" && !(key === "item" && action === "return");
    field.autocomplete = "off";
    if (options)
      for (const [v, title] of options) field.add(new Option(title, v));
    else if (limits[key]) {
      field.inputMode = "decimal";
      field.maxLength = 15;
    } else field.maxLength = { role: 60, reference: 120 }[key] || 240;
    field.value = showValue(key, cmd[key]);
    inputs[key] = field;
  }
  const error = el(box, "p", "", "est-risk");
  error.setAttribute("role", "alert");
  if (action === "price") {
    // Keep unsaved values local to this form while switching line items.
    const cache = new Map();
    let active = inputs.item.value;
    const load = () => {
      const old = cache.get(active);
      const saved = s.lines[active] || cmd;
      for (const key of keys) {
        if (key === "item") continue;
        inputs[key].value = old
          ? old[key]
          : ["rate", "cost_rate"].includes(key) && !saved[key]
            ? ""
            : showValue(key, saved[key]);
      }
      error.textContent = "";
    };
    inputs.item.onchange = () => {
      cache.set(
        active,
        Object.fromEntries(keys.map((k) => [k, inputs[k].value])),
      );
      active = inputs.item.value;
      load();
    };
    load();
  }
  const b = el(box, "button", label, secondary ? "" : "primary");
  b.type = "submit";
  box.onsubmit = (event) => {
    event.preventDefault();
    const payload = { ...cmd };
    error.textContent = "";
    function fail(key, note) {
      error.textContent = note;
      inputs[key].focus();
    }
    for (const [key, input] of Object.entries(inputs)) {
      const v = input.value.trim();
      if (input.required && !v) return fail(key, "请填写" + labels[key] + "。");
      if (!limits[key]) {
        payload[key] = v;
        continue;
      }
      const [min, max] = limits[key];
      if (!/^\d+(?:\.\d{1,2})?$/.test(v) || Number(v) < min || Number(v) > max)
        return fail(
          key,
          labels[key] + "应在 " + min + " 至 " + max + " 之间，最多两位小数。",
        );
      const scaled = Math.round(Number(v) * 100);
      if (key === "quarters" && scaled % 25)
        return fail(key, "请按 0.25 小时递增填写。");
      payload[key] = key === "quarters" ? scaled / 25 : scaled;
    }
    if (action === "price" && payload.discount && !payload.justification)
      return fail("justification", "请留下本项让价或免费的依据。");
    if (
      action === "start" &&
      !(
        Date.parse(payload.expires) > Date.parse(ctx.now) &&
        Date.parse(payload.expires) <=
          Math.min(
            Date.parse(s.source.expires),
            Date.parse(ctx.now) + 90 * 86400000,
          )
      )
    )
      return fail("expires", "截止时刻须晚于现在且不超过上游期限或 90 天。");
    if (action === "accept") {
      if (payload.currency !== s.currency)
        return fail("currency", "客户回执币种不一致，请核实或登记异议。");
      if (payload.total !== s.summary.total)
        return fail("total", "金额与送达版本不一致，请核实或登记异议。");
    }
    ui.send(label, payload);
  };
}
function stats(root, summary) {
  const grid = el(root, "div", undefined, "est-stats");
  for (const [label, value, risk] of [
    ["净报价", money(summary.total)],
    ["内部成本", money(summary.cost)],
    ["毛利", money(summary.profit), summary.profit < 0],
    ["毛利率", margin(summary), summary.profit < 0],
  ]) {
    const cell = el(grid, "div");
    el(cell, "small", label);
    el(cell, "strong", value, risk ? "est-risk" : "");
  }
  if (summary.risks.length)
    el(root, "p", "需管理员复核 · " + summary.risks.join("、"), "est-risk");
}
function breakdown(main, s) {
  const panel = fold(
    main,
    "逐项核价 · " + Object.keys(s.lines).length + " / " + s.items.length,
    s.phase === "review",
  );
  pair(panel, "折前合计", money(s.summary.gross));
  pair(panel, "已让价", money(s.summary.discount_value));
  for (const { id, title } of s.items) {
    const line = s.lines[id];
    const x = s.summary.rows[id];
    const item = el(panel, "div", undefined, "est-item");
    el(item, "h4", id + " · " + title);
    if (!line) {
      el(item, "small", "未估价", "est-risk");
      continue;
    }
    pair(
      item,
      line.role + " · " + line.quarters / 4 + " 小时",
      "人工 " + money(x.labor) + " · 成本 " + money(x.labor_cost),
    );
    pair(
      item,
      "每小时",
      "报价 " + money(line.rate) + " · 成本 " + money(line.cost_rate),
    );
    pair(
      item,
      "一次性",
      "报价 " + money(line.fee) + " · 成本 " + money(line.expense),
    );
    if (line.discount)
      pair(
        item,
        "让价 " + line.discount / 100 + "%",
        money(x.discount_value) + " · " + line.justification,
      );
    pair(
      item,
      "净额 " + money(x.total),
      "毛利 " + money(x.profit) + " · " + margin(x),
      x.profit < 0,
    );
  }
}
export function render({ ctx, state: s, result, examples }, ui) {
  const main = el(
    document.createDocumentFragment(),
    "section",
    undefined,
    "estimate-panel",
  );
  ui.mount(main);
  main.dataset.phase = s.phase || "start";
  const forms = (actions, expand = []) => {
    for (const entry of examples)
      if (actions.includes(entry.cmd.action))
        form(main, entry, s, ctx, ui, expand.includes(entry.cmd.action));
  };
  if (!s.phase) {
    if (!s.source) {
      el(main, "h2", "等待核准的变更范围");
      el(
        main,
        "p",
        "请先确认新增和置换工作，并完成独立复核。原合同范围内的事项不重复计价。",
      );
      const b = el(main, "button", "核对需求变更");
      b.type = "button";
      b.onclick = () => ui.open("scope");
    } else {
      el(main, "h2", s.source.title);
      el(
        main,
        "p",
        "已核准 " +
          s.source.items.length +
          " 项 · 上游有效至 " +
          s.source.expires,
      );
      for (const item of s.source.items) pair(main, item.id, item.title);
      forms(["start"], ["start"]);
      if (!examples.length)
        el(
          main,
          "p",
          ctx.readonly
            ? "当前为只读模式。"
            : "请先添加一位有项目编辑权限的独立复核人。",
        );
    }
    if (s.history?.length) {
      const history = fold(main, "已撤销报价 · " + s.history.length);
      for (const item of s.history)
        pair(history, "第 " + item.edition + " 轮 · " + item.at, item.reason);
    }
    return;
  }
  if (s.phase === "stale") {
    el(main, "h2", "报价已失效");
    el(
      main,
      "p",
      "请核对核准范围、项目授权及截止时间。旧版不能继续交接，撤销后可重新起草。",
    );
    forms(["withdraw"]);
    return;
  }
  el(
    main,
    "small",
    "第 " + s.edition + " 轮 · " + phases[s.phase],
    "est-status",
  );
  el(main, "h2", s.title);
  if (s.restricted) {
    el(main, "p", "只有起草人和独立复核人可查看报价明细与成本。");
    forms(["brief", "withdraw"]);
  } else {
    el(
      main,
      "p",
      s.currency +
        " · 第 " +
        (s.revisions.length + 1) +
        " 稿 · " +
        person(ctx, s.owner) +
        " 起草，" +
        person(ctx, s.reviewer) +
        " 复核",
    );
    const count = Object.keys(s.lines).length;
    if (count) {
      if (count < s.items.length)
        el(main, "small", "暂计 " + count + " / " + s.items.length + " 项");
      stats(main, s.summary);
    }
    if (result?.compare) {
      const x = result.compare;
      const block = el(main, "div", undefined, "est-scenario");
      el(block, "h3", "议价与超支试算");
      el(
        block,
        "p",
        "再让价 " +
          x.extra_discount / 100 +
          "% · 人工成本上浮 " +
          x.overrun / 100 +
          "% · 不改变报价",
      );
      stats(block, x.scenario);
      pair(block, "成本变化", money(x.cost_delta));
      pair(block, "毛利变化", money(x.profit_delta), x.profit_delta < 0);
    }
    if (s.missing.length)
      el(main, "p", "待补 · " + s.missing.join("、"), "est-risk");
    if (s.difference) {
      const last = s.revisions.at(-1),
        x = s.difference;
      el(main, "p", last.kind + " · " + last.note, "est-risk");
      const changes = [...x.changed, ...(x.terms_changed ? ["条款"] : [])];
      pair(main, "与上一稿相比", changes.join("、") || "尚未修改");
      if (count === s.items.length)
        pair(
          main,
          "金额变化",
          "报价 " + money(x.price_delta) + " · 成本 " + money(x.cost_delta),
        );
    }
    forms(["brief", "preview", "submit"]);
    if (s.stamp) pair(main, "核对报价编号", s.stamp.slice(0, 12));
    breakdown(main, s);
    if (s.terms.payment) {
      const terms = fold(main, "报价条款与有效期", s.phase === "review");
      for (const key of ["payment", "requires", "excludes"])
        pair(terms, labels[key], s.terms[key]);
      pair(terms, "报价截止", s.expires);
    }
    forms(
      [
        "approve",
        "return",
        "deliver",
        "accept",
        "dispute",
        "price",
        "terms",
        "assign",
        "remove",
        "compare",
      ],
      [
        "approve",
        "deliver",
        "accept",
        count < s.items.length ? "price" : !s.terms.payment ? "terms" : "",
      ],
    );
    const notes = fold(main, "授权规则与操作记录");
    el(
      notes,
      "small",
      "折前报价达到 " +
        s.currency +
        " " +
        money(s.policy.value) +
        "、任一项毛利率低于 " +
        s.policy.margin / 100 +
        "%、让价超过 " +
        s.policy.discount / 100 +
        "% 或全免，均需要管理员独立复核。",
    );
    pair(notes, "报价截止", s.expires);
    for (const record of s.revisions)
      pair(
        notes,
        record.kind + " · " + record.at,
        record.note + " · 原报价 " + money(record.total),
      );
    for (const [key, name] of [
      ["approval", "核准"],
      ["delivery", "送达"],
      ["acceptance", "客户接受"],
    ]) {
      if (s[key])
        pair(
          notes,
          name + " · " + s[key].at,
          [s[key].reference, s[key].note].filter(Boolean).join(" · "),
        );
    }
    forms(["withdraw"]);
  }
  if (result?.brief)
    ui.download("下载交接清单", "estimate-handoff.json", result.brief);
  if (result?.preview) {
    el(
      main,
      "p",
      "预览不含内部费率与成本，请先核对条款和适用范围。系统没有发送报价。",
    );
    ui.download("下载报价预览", "estimate-preview.json", result.preview);
  }
}
