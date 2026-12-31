// Render labels and evidence as plain text. The server decides which actions are valid.
const phases = {
  plan: "拟定中",
  review: "待复核",
  measure: "待实测",
  results: "待结论",
  approved: "可交接",
  stopped: "已停止",
};
const reviews = {
  protocol: "验证方案",
  retest: "重测申请",
  conclusion: "验证结论",
};
const labels = {
  title: "验证名称",
  objective: "要解决的业务问题",
  inside: "本轮验证范围",
  outside: "不保证的事项",
  expires: "验证有效期（含时区）",
  reviewer: "独立复核人",
  kind: "样本类型",
  dataset: "样本集名称及版本",
  reference: "授权记录位置",
  purpose: "限定用途",
  until: "授权到期（须覆盖验证期）",
  baseline: "基线版本",
  candidate: "候选版本",
  hardware: "软硬件环境",
  load: "相同负载和运行条件",
  label: "场景名称",
  ids: "匿名编号（逗号或空格分隔）",
  minimum: "最低成功率（%）",
  critical: "业务级别",
  gain: "至少提升（百分点）",
  p95: "P95 上限（毫秒）",
  budget: "整批费用上限（人民币分）",
  note: "复核意见",
  evidence: "本轮原始记录位置",
  lines: "配对结果（每行一题，无表头）",
  cause: "问题归因",
  fix: "修复内容",
  verdict: "建议结论",
  limits: "适用限制",
  followup: "下一步安排",
  reason: "撤销原因",
};
const ranges = {
  minimum: [1, 100],
  gain: [0, 100],
  p95: [1, 3600000],
  budget: [0, 10000000000],
};
const options = { kind: ["合成", "脱敏"], critical: ["常规", "关键"] };
const fieldsWide = [
  "objective",
  "inside",
  "outside",
  "lines",
  "ids",
  "note",
  "limits",
  "followup",
  "cause",
  "fix",
];
function append(parent, tag, value, cls) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value;
  if (cls) node.className = cls;
  parent.append(node);
  return node;
}
function reveal(parent, title, open = false) {
  const box = append(parent, "details");
  append(box, "summary", title);
  box.open = open;
  return box;
}
function row(parent, key, value) {
  const wrap = append(parent, "div", undefined, "pilot-row");
  append(wrap, "span", key);
  append(wrap, "strong", value);
  return wrap;
}
function listPairs(parent, content) {
  for (const [k, v] of Object.entries(content)) row(parent, labels[k] || k, v);
}
function initial(s, cmd) {
  if (cmd.action === "dataset" && s.dataset) {
    const { name, ...rest } = s.dataset;
    return { ...cmd, ...rest, dataset: name };
  }
  if (["environment", "limits"].includes(cmd.action))
    return { ...cmd, ...s[cmd.action] };
  if (cmd.action === "batch" && s.rounds.length) {
    const lines = Object.entries(s.last_pairs)
      .map(([id, [base]]) => [id, ...base, "", "", ""].join(","))
      .join("\n");
    return { ...cmd, lines };
  }
  return cmd;
}
function choices(key, ctx, s, cmd) {
  if (key === "reviewer")
    return ctx.editors
      .filter((x) => x !== ctx.actor)
      .map((x) => [x, ctx.names[x] || x.slice(0, 8)]);
  let values = options[key];
  if (key === "label" && cmd.action === "remove_group")
    values = s.groups.map((g) => g.label);
  if (key === "verdict")
    values = s.rounds.at(-1).blockers.length ? ["停止"] : ["移交", "停止"];
  return values?.map((v) => [v, v]);
}
function dataProblem(text, s) {
  const needed = new Set(s.groups.flatMap((g) => g.ids));
  const seen = new Set();
  for (const [n, line] of text.split(/\r?\n/).entries()) {
    const [id, ...cells] = line.split(/[,，\t]/).map((v) => v.trim());
    const start = "第 " + (n + 1) + " 行";
    if (!needed.has(id)) return start + "的编号未登记，请核对大小写。";
    if (seen.has(id)) return start + "与前面使用了相同编号。";
    if (cells.length !== 6) return start + "须有七列（包含编号）。";
    for (const index of [0, 3]) {
      if (!["通过", "失败", "无效", "超时"].includes(cells[index]))
        return start + "的结果只能是通过、失败、无效或超时。";
      if (
        !/^[0-9]{1,7}$/.test(cells[index + 1]) ||
        +cells[index + 1] < 1 ||
        +cells[index + 1] > 3600000
      )
        return start + "的时延须在 1 到 3,600,000 毫秒之间。";
      if (!/^[0-9]{1,9}$/.test(cells[index + 2]))
        return start + "的费用须为最多九位非负整数，单位为分。";
    }
    const prev = s.last_pairs[id]?.[0];
    if (
      prev &&
      (prev[0] !== cells[0] || prev[1] !== +cells[1] || prev[2] !== +cells[2])
    )
      return start + "的基线已变动，请恢复原值。";
    seen.add(id);
  }
  const missing = [...needed].filter((id) => !seen.has(id));
  return missing.length
    ? "缺 " +
        missing.length +
        " 题，请补齐 " +
        missing.slice(0, 5).join("、") +
        "。"
    : "";
}
function form(parent, entry, ctx, s, ui, expanded) {
  const cmd = initial(s, entry.cmd);
  const fields = Object.keys(cmd).filter(
    (k) =>
      k !== "action" &&
      k !== "stamp" &&
      !(cmd.action === "review" && k === "verdict"),
  );
  if (!fields.length) {
    const b = append(parent, "button", entry.label, "primary");
    b.type = "button";
    b.onclick = () => ui.send(entry.label, cmd);
    return;
  }
  const wrap = reveal(parent, entry.label, expanded);
  const box = append(wrap, "form");
  const inputs = {};
  const hint = {
    import_mutual: "采用当前已核准计划的名称。上游撤销或修订后，须重新立案。",
    group:
      "同一编号只能出现一次。关键组原本通过的题若退步，即使总分提高也不能移交。",
    dataset: "不上传原始数据。请只登记可复查的授权单号或位置，勿填个人信息。",
    limits:
      "P95 计算所有请求，超时与无效均计失败。费用按本轮所有候选请求合计。",
    batch:
      "粘贴七列，依次为编号、基线结果、基线毫秒、基线费用、候选结果、候选毫秒、候选费用。费用用分。支持逗号和制表符。",
    retest:
      "记录原因与新版本。核准后必须按原方案全量重测，原始基线不变。最多六轮。",
    conclude: "通过门槛仍可选择停止。移交只允许内部继续验证，不自动批准上线。",
    withdraw: "本次审批及下游引用会失效。原修订保存在项目历史中。",
  }[cmd.action];
  if (hint) append(box, "small", hint);
  const grid = append(box, "div", undefined, "pilot-form");
  for (const key of fields) {
    const label = append(
      grid,
      "label",
      labels[key],
      fieldsWide.includes(key) ? "pilot-wide" : "",
    );
    const opts = choices(key, ctx, s, cmd);
    const control = append(
      label,
      opts ? "select" : ["lines", "ids"].includes(key) ? "textarea" : "input",
    );
    control.name = key;
    control.setAttribute("aria-label", labels[key]);
    control.required = true;
    control.autocomplete = "off";
    if (opts) for (const [k, v] of opts) control.add(new Option(v, k));
    else if (ranges[key]) {
      control.type = "number";
      control.step = 1;
      [control.min, control.max] = ranges[key];
    } else {
      control.maxLength =
        {
          title: 300,
          ids: 18000,
          lines: 48000,
          baseline: 100,
          candidate: 100,
          label: 60,
          dataset: 100,
        }[key] || 240;
    }
    if (key === "ids") {
      control.placeholder = "A01, A02, A03";
      control.rows = 2;
    }
    if (key === "lines") {
      control.rows = 6;
      control.spellcheck = false;
      control.placeholder = s.groups[0].ids[0] + ",通过,900,4,通过,1200,10";
      append(
        label,
        "small",
        "结果可填通过、失败、超时或无效。首列必须使用已登记的匿名编号。",
      );
    }
    control.value = cmd[key];
    inputs[key] = control;
  }
  const error = append(box, "p", "", "pilot-warning");
  error.setAttribute("role", "alert");
  const submit = append(
    box,
    "button",
    entry.label,
    ["withdraw", "remove_group"].includes(cmd.action) || cmd.verdict === "退回"
      ? ""
      : "primary",
  );
  submit.type = "submit";
  box.onsubmit = (event) => {
    event.preventDefault();
    const payload = { ...cmd };
    error.textContent = "";
    for (const [k, field] of Object.entries(inputs)) {
      if (!field.value.trim()) {
        error.textContent = "请填写" + labels[k] + "。";
        field.focus();
        return;
      }
      payload[k] = ranges[k] ? field.valueAsNumber : field.value.trim();
    }
    if (inputs.lines) {
      const problem = dataProblem(payload.lines, s);
      if (problem) {
        error.textContent = problem;
        inputs.lines.focus();
        return;
      }
    }
    if (inputs.ids) {
      const ids = payload.ids.split(/[\s,，]+/);
      const all = [...s.groups.flatMap((g) => g.ids), ...ids].map((v) =>
        v.toLowerCase(),
      );
      if (
        ids.some(
          (v) =>
            !/^[A-Za-z0-9][A-Za-z0-9._-]{0,47}$/.test(v) || v === "constructor",
        ) ||
        new Set(all).size !== all.length ||
        all.length > 300
      ) {
        error.textContent =
          "编号需以字母或数字开头，限 48 位，可加点、短横线和下划线。所有组共用最多 300 个不重复的编号。";
        inputs.ids.focus();
        return;
      }
    }
    if (inputs.until && !(Date.parse(payload.until) >= Date.parse(s.expires))) {
      error.textContent = "授权到期时刻须覆盖验证有效期。";
      inputs.until.focus();
      return;
    }
    if (
      inputs.expires &&
      !(Date.parse(payload.expires) > Date.parse(ctx.now))
    ) {
      error.textContent = "请使用未来的有效期并保留时区。";
      inputs.expires.focus();
      return;
    }
    ui.send(entry.label, payload);
  };
}
function compare(parent, r, limits) {
  const blocks = append(parent, "div", undefined, "pilot-stats");
  for (const [label, value, sub] of [
    ["成功率", r.trial.percent + "%", "基线 " + r.baseline.percent + "%"],
    [
      "提升百分点",
      String(r.gain_pp),
      "进步 " + r.gains + " 题，退步 " + r.regressions + " 题",
    ],
    ["P95 时延", r.trial.p95 + " 毫秒", "基线 " + r.baseline.p95 + " 毫秒"],
    [
      "实测费用",
      r.trial.cost + " 分",
      r.remaining < 0
        ? "超出 " + -r.remaining + " 分"
        : "余 " + r.remaining + " 分",
    ],
  ]) {
    const cell = append(blocks, "div");
    append(cell, "small", label);
    append(cell, "strong", value);
    append(cell, "small", sub);
  }
  for (const reason of r.blockers) append(parent, "p", reason, "pilot-warning");
  if (!r.blockers.length)
    append(parent, "p", "本轮达到预设门槛。交接还须核对结论及有效期。");
  for (const group of r.groups) {
    const line = row(
      parent,
      group.label,
      group.passed + " / " + group.count + " 通过 · " + group.losses + " 退步",
    );
    const meter = append(line, "progress");
    meter.max = group.count;
    meter.value = group.passed;
    meter.setAttribute("aria-label", group.label + "通过数");
  }
  const detail = reveal(parent, "对照口径与例外 · " + r.issues.length + " 项");
  for (const [name, stat] of [
    ["基线", r.baseline],
    ["候选", r.trial],
  ]) {
    row(
      detail,
      name + " · 共 " + stat.count + " 题",
      Object.entries(stat.outcomes)
        .map(([k, v]) => k + " " + v)
        .join(" · "),
    );
    row(
      detail,
      name + "费用",
      stat.cost +
        " 分 · " +
        (stat.per_pass === null
          ? "无成功样本"
          : "每次成功 " + stat.per_pass + " 分"),
    );
  }
  row(detail, "记录位置", r.evidence);
  row(detail, "批次摘要", r.stamp);
  for (const issue of r.issues) {
    row(
      detail,
      issue.group + " · " + issue.case,
      (issue.regression ? "退步 · " : "") +
        issue.before +
        " → " +
        issue.after +
        " · " +
        issue.ms +
        " 毫秒" +
        (issue.ms > limits.p95 ? " · 超时延门槛" : ""),
    );
  }
}
function protocol(parent, s, ctx) {
  const content = reveal(
    parent,
    "范围、样本及验收标准",
    s.phase === "plan" || s.proposal?.kind === "protocol",
  );
  row(
    content,
    "执行与复核",
    (ctx.names[s.owner] || s.owner) +
      " / " +
      (ctx.names[s.reviewer] || s.reviewer),
  );
  row(content, "有效期", s.expires);
  row(content, "本轮涵盖", s.inside);
  row(content, "不保证", s.outside);
  if (s.goal?.metric)
    row(
      content,
      s.goal.metric + " · 业务目标",
      s.goal.baseline +
        " → " +
        s.goal.target +
        " " +
        s.goal.unit +
        "（待业务实测）",
    );
  if (s.dataset) {
    row(content, "样本", s.dataset.kind + " · " + s.dataset.name);
    row(
      content,
      "授权记录",
      s.dataset.reference +
        " · " +
        s.dataset.purpose +
        " · 至 " +
        s.dataset.until,
    );
  }
  if (s.environment) listPairs(content, s.environment);
  for (const group of s.groups) {
    row(
      content,
      group.critical + " · " + group.label,
      group.ids.length + " 题 · 至少 " + group.minimum + "% 通过",
    );
    append(content, "small", group.ids.join("、"));
  }
  if (s.limits) listPairs(content, s.limits);
}
export function render({ ctx, state: s, examples, result }, ui) {
  const main = document.createElement("section");
  main.className = "pilot-panel";
  main.dataset.phase = s.phase || "start";
  ui.mount(main);
  function forms(parent, actions, expand = []) {
    for (const entry of examples)
      if (actions.includes(entry.cmd.action))
        form(parent, entry, ctx, s, ui, expand.includes(entry.cmd.action));
  }
  if (s.archive?.length) {
    const history = reveal(main, "已撤销记录 · " + s.archive.length);
    for (const old of s.archive)
      row(
        history,
        "第 " + old.edition + " 版 · " + old.at,
        old.reason + " · " + old.rounds + " 轮 · " + old.stamp,
      );
  }
  if (!s.phase) {
    append(main, "h2", "拟定验证章程");
    append(
      main,
      "p",
      "先约定要证明什么、不能承诺什么。由同事确认口径，再用同一批题对比两个版本。",
    );
    if (!examples.length)
      append(
        main,
        "p",
        ctx.readonly
          ? "当前只读。"
          : "需要两名有权限的项目成员，分别承担执行与复核。",
      );
    forms(main, ["import_mutual", "start"]);
    return;
  }
  if (s.restricted) {
    append(main, "h2", s.title + " · " + phases[s.phase]);
    append(main, "p", "仅执行人与指定复核人可查看原始试验记录。");
    if (s.limits) row(main, "移交限制", s.limits);
    forms(main, ["brief", "withdraw"]);
    if (result?.brief)
      ui.download("下载验证摘要", "pilot-summary.json", result.brief);
    return;
  }
  if (s.phase === "stale") {
    append(main, "h2", "验证已失效");
    append(
      main,
      "p",
      "上游计划、使用期限或项目授权已变化。停止使用旧判断，撤销后再按当前条件重建。",
    );
    forms(main, ["withdraw"]);
    return;
  }
  append(
    main,
    "small",
    (s.linked ? "承接共同行动计划" : "独立验证") +
      " · 第 " +
      s.edition +
      " 版 · " +
      phases[s.phase],
    "pilot-kicker",
  );
  append(main, "h2", s.title);
  append(main, "p", s.objective);
  if (s.phase === "plan" && s.missing.length)
    append(main, "p", "待补 · " + s.missing.join("、"), "pilot-warning");
  if (s.phase === "measure")
    append(
      main,
      "p",
      "实测版本 · " +
        (s.reviews.at(-1).content.candidate || s.environment.candidate) +
        "。需录入 " +
        s.groups.flatMap((g) => g.ids).length +
        " 条记录。",
    );
  if (s.rounds.length) {
    const current = s.rounds.at(-1);
    append(main, "h3", "第 " + s.rounds.length + " 轮 · " + current.candidate);
    compare(main, current, s.limits);
    const pairs = reveal(main, "逐题复核 · 编号 / 结果 / 毫秒 / 分");
    for (const [key, [base, trial]] of Object.entries(s.last_pairs))
      row(pairs, key, base.join(" / ") + " → " + trial.join(" / "));
    for (const [index, r] of s.rounds.slice(0, -1).entries()) {
      compare(
        reveal(main, "第 " + (index + 1) + " 轮 · " + r.candidate),
        r,
        s.limits,
      );
    }
  }
  protocol(main, s, ctx);
  if (s.proposal) {
    append(
      main,
      "h3",
      reviews[s.proposal.kind] +
        " · 待 " +
        (ctx.names[s.reviewer] || s.reviewer) +
        " 复核",
    );
    listPairs(main, s.proposal.content);
  }
  if (["approved", "stopped"].includes(s.phase)) {
    const conclusion = s.reviews.at(-1);
    append(
      main,
      "h3",
      s.phase === "approved" ? "交接限制与后续安排" : "本轮停止，暂不交接",
    );
    listPairs(main, conclusion.content);
    append(main, "p", conclusion.note);
    if (result?.brief)
      ui.download("下载验证摘要", "pilot-summary.json", result.brief);
  }
  if (s.reviews.length) {
    const latest = s.reviews.at(-1);
    if (latest.verdict === "退回")
      append(main, "p", "退修原因 · " + latest.note, "pilot-warning");
    const history = reveal(main, "复核记录 · " + s.reviews.length);
    for (const record of s.reviews) {
      row(
        history,
        reviews[record.kind] + " · " + record.verdict,
        (ctx.names[record.by] || record.by) + " · " + record.at,
      );
      listPairs(history, record.content);
      append(history, "small", record.note);
    }
  }
  const actions = examples.filter((e) => e.cmd.action !== "withdraw");
  if (actions.length) {
    append(main, "h3", "下一步");
    forms(
      main,
      actions.map((e) => e.cmd.action),
      ["batch"],
    );
  } else if (!ctx.readonly && ["plan", "measure", "results"].includes(s.phase))
    append(main, "p", "等待 " + (ctx.names[s.owner] || s.owner) + " 办理。");
  forms(main, ["withdraw"]);
}
