// The server issues commands for the current grant. Never infer reviewer rights in the browser.
const titleFor = {
  title: "服务计划名称",
  start: "起始日期（UTC）",
  end: "结束日期（UTC）",
  notice: "合同通知期（自然日）",
  seats: "席位数",
  currency: "合同原币",
  owner: "负责人",
  reviewer: "独立复核人",
  objective: "与客户确认的业务目标",
  adoption: "最低活跃率（%）",
  usage: "最低核心功能使用率（%）",
  quality: "最低质量达标率（%）",
  saving: "最低单笔耗时降幅（%）",
  proof: "凭据摘要（SHA-256）",
  cohort: "统计群体与业务口径",
  cases: "业务笔数",
  minutes: "累计处理时间（分钟）",
  passed: "质量达标笔数",
  critical: "严重故障次数",
  reason: "原因与依据",
  remedy: "纠偏措施",
  risk: "触发事项",
  due: "行动期限（UTC）",
  result: "执行结果",
  demand: "新增用户需求",
  price: "每个新增席位年单价（原币分）",
  option: "续期方向",
  next_step: "下一步安排",
  note: "独立复核意见",
};
const modes = {
  retain: "维持续约",
  reduce: "缩减席位",
  expand: "新增席位",
  exit: "退出服务",
};
const types = {
  red: "优先干预",
  green: "达到目标",
  amber: "跟进风险",
  missing: "待补数据",
};
const outcome = {
  pending: "等待独立复核",
  approved: "已核准",
  returned: "已退修",
  stale: "当前依据已变化，请撤回后重审",
};
const progress = {
  closed: "已复验",
  inspect: "待复验",
  repair: "待重做",
  open: "待办理",
  today: "今天到期",
  overdue: "已逾期",
  done: "已完成",
  late: "逾期完成",
};
const hidden = new Set(["action", "stamp", "approved", "id", "step"]);
const tips = {
  open: "仅登记已确认的服务期和授权席位。演练值可替换，服务期至少 30 天。",
  adopt: "当前方案会跟随履约复盘。原复盘失效后停止引用，请勿填入客户隐私。",
  baseline:
    "基线应早于服务起始日，至少 30 笔、7 至 90 天，且不长于服务期。首个观察窗口入账后基线锁定。",
  observe:
    "观察期须在服务期内、不重叠且不晚于今天。比较要求每侧至少 30 笔，周期 7 至 90 天。",
  correct: "仅更正最新窗口。保存后须重新核实三项指标与续约情景。",
  active: "填去重人数。修改本项后须重新登记核心功能人数。",
  core: "只统计真正执行关键任务的活跃用户，分母为全部授权席位。",
  quality: "达标笔数不能超过本期业务总笔数。严重故障单列，独立触发干预。",
  expand: "先消化全部闲置席位，只试算差额的年度金额，不生成正式报价。",
  forecast:
    "登记拟议方向及下一步，无自动签约。改变统计或执行记录后需重新核对。",
  judge:
    "先核实目标、数据与范围。核准后可生成内部复核文件，仍需人工确认对外口径。",
  renew: "根据续期凭据另起一轮。旧版摘要保留，本期需重新指定责任人和目标。",
};
function el(tag, text, cls) {
  const n = document.createElement(tag);
  if (text !== undefined) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
function fold(root, label, open = false) {
  const node = el("details");
  node.open = open;
  node.append(el("summary", label));
  root.append(node);
  return node;
}
function section(ui, name) {
  const n = el("section", undefined, "af-success");
  n.append(el("h2", name));
  ui.mount(n);
  return n;
}
function strip(root, items) {
  const box = el("div", undefined, "cs-tiles");
  for (const [caption, value, hint] of items) {
    const item = el("div");
    item.append(el("small", caption), el("strong", value));
    if (hint) item.append(el("small", hint));
    box.append(item);
  }
  root.append(box);
}
function filePicker(group, input) {
  const picker = el("input"),
    label = el(
      "label",
      "也可选取本地文件计算摘要，不上传原件（最多 16 MiB）",
      "cs-file",
    );
  picker.type = "file";
  let count = 0;
  picker.onchange = async () => {
    const id = ++count,
      file = picker.files[0];
    input.value = "";
    picker.setCustomValidity("");
    if (!file) return;
    picker.setCustomValidity("正在计算摘要");
    try {
      if (!file.size || file.size > 16 * 1024 * 1024) throw Error();
      const bytes = new Uint8Array(
        await crypto.subtle.digest("SHA-256", await file.arrayBuffer()),
      );
      if (count !== id) return;
      input.value = Array.from(bytes, (b) =>
        b.toString(16).padStart(2, "0"),
      ).join("");
      picker.setCustomValidity("");
    } catch {
      if (count !== id) return;
      picker.setCustomValidity("请使用非空的小文件，或输入已核对的摘要。");
      picker.reportValidity();
    }
  };
  input.addEventListener("input", () => {
    count++;
    picker.value = "";
    picker.setCustomValidity("");
  });
  label.append(picker);
  group.append(label);
}
function people(ctx, key, action, s) {
  return ctx.editors
    .filter((id) => action !== "issue" || id !== s.roles.reviewer)
    .map((id) => [
      id,
      (ctx.names[id] || "项目编辑") +
        " · " +
        id.slice(0, 8) +
        (key === "reviewer" ? "（复核）" : ""),
    ]);
}
function edit(parent, entry, view, ui) {
  const { label, cmd } = entry,
    { ctx, state: s } = view;
  const keys = Object.keys(cmd).filter((k) => !hidden.has(k));
  const a = cmd.action;
  if (!keys.length) {
    const b = el("button", label, "primary");
    b.type = "button";
    b.onclick = () => ui.send(label, cmd);
    parent.append(b);
    return;
  }
  const box = fold(parent, label),
    form = el("form");
  if (tips[a]) form.append(el("p", tips[a]));
  const fields = el("div", undefined, "cs-fields"),
    controls = {};
  for (const k of keys) {
    let choices = null;
    if (["owner", "reviewer"].includes(k)) choices = people(ctx, k, a, s);
    if (k === "currency")
      choices = ["CNY", "USD", "EUR", "SGD", "GBP"].map((v) => [v, v]);
    if (k === "option")
      choices = Object.entries(modes).filter(
        ([v]) => v !== "expand" || s.proposal?.additional,
      );
    if (k === "risk")
      choices = [...s.analysis.risk, ...s.analysis.gaps]
        .filter(
          (r) =>
            !["干预已逾期", "干预尚未复验"].includes(r) &&
            !s.actions.some((x) => x.risk === r && x.state !== "closed"),
        )
        .map((r) => [r, r]);
    if (k === "passed" && a === "inspect")
      choices = [
        ["true", "复验通过"],
        ["false", "退回重做"],
      ];
    const caption =
      k === "count"
        ? a === "core"
          ? "使用核心功能人数"
          : "活跃人数"
        : k === "passed" && a === "inspect"
          ? "复验结论"
          : titleFor[k];
    const f = el("label", caption),
      input = el(choices ? "select" : "input");
    if (choices) for (const [v, t] of choices) input.append(new Option(t, v));
    else if (typeof cmd[k] === "number") {
      input.type = "number";
      input.step = "1";
      input.min = "0";
    } else if (["start", "end", "due"].includes(k)) input.type = "date";
    else if (k === "proof") {
      input.pattern = "[a-f0-9]{64}";
      input.maxLength = 64;
      input.placeholder = "64 位小写十六进制";
    }
    input.value = cmd[k];
    input.required = true;
    controls[k] = input;
    f.append(input);
    fields.append(f);
    if (k === "proof") {
      f.className = "cs-wide";
      filePicker(fields, input);
    }
  }
  if (a === "forecast") {
    const change = () => {
      const mode = controls.option.value;
      controls.seats.readOnly = mode !== "reduce";
      controls.seats.value =
        mode === "exit"
          ? 0
          : mode === "expand"
            ? s.proposal.total
            : mode === "reduce"
              ? Math.max(1, s.plan.seats - 1)
              : s.plan.seats;
    };
    controls.option.onchange = change;
    change();
  }
  const error = el("p");
  error.setAttribute("role", "alert");
  const submit = el("button", label, "primary");
  submit.type = "submit";
  form.onsubmit = (e) => {
    e.preventDefault();
    const args = { ...cmd };
    for (const [k, v] of Object.entries(controls))
      args[k] =
        typeof cmd[k] === "number"
          ? v.valueAsNumber
          : typeof cmd[k] === "boolean"
            ? v.value === "true"
            : v.value.trim();
    if (a === "assign" && args.owner === args.reviewer) {
      error.textContent = "负责人和复核人必须不同。";
      return;
    }
    if (a === "target" && args.usage > args.adoption) {
      error.textContent = "核心功能使用目标不能高于活跃率目标。";
      return;
    }
    if (
      a === "forecast" &&
      args.option === "reduce" &&
      (args.seats < 1 || args.seats >= s.plan.seats)
    ) {
      error.textContent = "缩减后至少保留一席且少于当前数量。";
      return;
    }
    if (args.end && args.start > args.end) {
      error.textContent = "结束日期不能早于起始日期。";
      return;
    }
    if (a === "baseline") {
      const days =
        1 + (Date.parse(args.end) - Date.parse(args.start)) / 86400000;
      const service =
        1 + (Date.parse(s.plan.end) - Date.parse(s.plan.start)) / 86400000;
      if (
        args.end >= s.plan.start ||
        args.cases < 30 ||
        days < 7 ||
        days > Math.min(90, service)
      ) {
        error.textContent =
          "请核对基线。须为服务开始前至少 30 笔数据，持续 7 至 90 天且不长于服务期。";
        return;
      }
    }
    ui.send(label, args);
  };
  form.append(fields, error, submit);
  box.append(form);
}
function reportText(b) {
  const m = b.metrics;
  return [
    "客户业务回顾 · 第 " + b.period + " 期",
    "服务期　" +
      b.service.start +
      " 至 " +
      b.service.end +
      "　授权 " +
      b.service.seats +
      " 席",
    "服务前　" +
      b.baseline.start +
      " 至 " +
      b.baseline.end +
      "　" +
      b.baseline.cases +
      " 笔 / " +
      b.baseline.minutes +
      " 分钟",
    "观察期　" +
      b.observed.start +
      " 至 " +
      b.observed.end +
      "　" +
      b.observed.cases +
      " 笔 / " +
      b.observed.minutes +
      " 分钟",
    "活跃率 " +
      m.adoption +
      "%　核心使用 " +
      m.core_use +
      "%　质量达标 " +
      m.pass_rate +
      "%",
    "按本期业务量折算，单笔耗时降幅 " +
      m.change +
      "%，节省 " +
      m.saved_hours +
      " 小时。负值代表耗时增加。",
    "关注事项　" +
      (b.alerts.join("、") || "本期达到约定目标") +
      "　已复验干预 " +
      b.interventions_closed +
      " 项",
    "拟议方向　" +
      modes[b.next_period.option] +
      " · " +
      b.next_period.seats +
      " 席　行动期限 " +
      b.next_period.due,
    "下一步　" + b.next_action,
    "合同通知日　" + b.cutoff,
    "依据摘要　" + b.evidence_digest,
    b.limitations,
    b.reference
      ? "核准时间　" + b.approved_at + "　复核摘要 " + b.reference
      : "待核准草案",
  ].join("\n");
}
function download(root, brief) {
  const button = el("button", "保存可读回顾稿", "primary");
  button.type = "button";
  button.onclick = () => {
    const a = el("a");
    a.download = "customer-review-" + brief.period + ".txt";
    a.href = URL.createObjectURL(
      new Blob([reportText(brief)], { type: "text/plain;charset=utf-8" }),
    );
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  };
  root.append(button);
}
function item(root, label, detail, state) {
  const row = el("div", undefined, "cs-line");
  row.append(
    el("b", label),
    el("span", detail),
    el("small", progress[state] ?? state),
  );
  root.append(row);
}
function number(value, unit = "%") {
  return value == null ? "待核" : value + unit;
}
export function render(view, ui) {
  const { ctx, state: s, examples, result } = view;
  const member = (id) => ctx.names[id] || id.slice(0, 8);
  const commands = (root, actions) => {
    for (const ex of examples)
      if (actions.includes(ex.cmd.action)) edit(root, ex, view, ui);
  };
  const top = section(ui, s.plan?.title || "客户成功计划");
  if (s.history.length) {
    const past = fold(top, "已归档的周期 · " + s.history.length);
    for (const row of s.history) {
      item(
        past,
        "第 " + row.cycle + " 期",
        row.at.slice(0, 10) + " · " + row.stamp.slice(0, 10),
        row.reason === "renewed" ? "已续期" : "已失效",
      );
      if (row.record)
        fold(past, "上期记录 · 第 " + row.cycle + " 期（不可重新签发）").append(
          el("div", reportText(row.record), "cs-report"),
        );
    }
  }
  if (!s.plan) {
    top.append(
      el(
        "p",
        s.stage === "expired"
          ? "原履约复盘、项目或岗位授权发生变化。已停止引用，请管理员归档后重新核实。"
          : "用服务前基线和实际使用记录核对客户价值，安排续约节点。仅供内部演练，示例值需自行核实。",
      ),
    );
    commands(top, ["archive", "adopt", "open"]);
    if (!examples.length)
      top.append(el("small", "请联系项目负责人建立或恢复计划。"));
    return;
  }
  commands(top, ["archive"]);
  const d = s.analysis,
    stats = d.stats;
  top.append(
    el(
      "p",
      "第 " +
        s.cycle +
        " 期 · " +
        (s.linked ? "承接履约复盘" : "独立登记") +
        " · " +
        s.plan.start +
        " 至 " +
        s.plan.end +
        " · " +
        s.plan.seats +
        " 席",
    ),
  );
  if (s.roles.owner)
    top.append(
      el(
        "small",
        "负责人　" +
          member(s.roles.owner) +
          "　／　独立复核　" +
          member(s.roles.reviewer),
      ),
    );
  else {
    top.append(
      el(
        "p",
        ctx.editors.length < 2
          ? "需要第二位项目编辑参与独立复核。"
          : "请由建档人安排两名不同的项目成员。",
      ),
    );
    commands(top, ["assign"]);
  }
  const badge = el("span", types[d.health], "cs-badge");
  badge.dataset.health = d.health;
  top.append(badge);
  if (s.target) top.append(el("b", s.target.objective));
  const issues = [...d.risk, ...d.gaps];
  if (issues.length) top.append(el("p", issues.join(" · ")));
  if (s.target) {
    const goal = (k) => "目标 ≥ " + s.target[k] + "%";
    strip(top, [
      ["活跃率", number(stats.adoption), goal("adoption")],
      ["核心功能", number(stats.core_use), goal("usage")],
      ["质量达标", number(stats.pass_rate), goal("quality")],
      ["单笔耗时降幅", number(stats.change), goal("saving")],
    ]);
    if (stats.saved_hours != null)
      top.append(
        el(
          "p",
          "按本期业务量折算节省 " +
            stats.saved_hours +
            " 小时。负值表示耗时增加。闲置 " +
            number(stats.idle, " 席") +
            "，只登录未使用核心功能 " +
            number(stats.login_only, " 人") +
            "。",
        ),
      );
  }
  if (s.review) {
    const report = section(ui, "业务回顾 · " + outcome[s.stage]);
    if (s.review.note) report.append(el("p", "复核意见　" + s.review.note));
    const b = result?.brief ?? s.review.brief;
    if (b) report.append(el("div", reportText(b), "cs-report"));
    if (result?.brief) {
      download(report, b);
      ui.download("保存结构化回顾", "customer-review.json", b);
    }
    commands(report, ["judge", "export", "retract", "renew"]);
  }
  const cal = s.calendar;
  const dates = section(ui, "续约倒排");
  dates.append(
    el(
      "p",
      "最迟通知 " +
        cal.cutoff +
        "（UTC） · " +
        (cal.days < 0 ? "已过 " + -cal.days : "剩余 " + cal.days) +
        " 天",
    ),
  );
  for (const x of cal.steps) item(dates, x.title, x.due, x.status);
  commands(dates, ["milestone"]);
  if (!s.roles.owner) return;
  const measures = section(ui, "采纳与客户价值");
  measures.append(
    el(
      "p",
      "最近观察期结束后 45 天内有效。统计群体、口径或天数不同，不计算节省工时。",
    ),
  );
  const records = [...(s.base ? [s.base] : []), ...s.observations];
  if (records.length) {
    const chart = fold(
      measures,
      "基线与 " + s.observations.length + " 个观察窗口",
      true,
    );
    for (const [i, r] of records.entries()) {
      const card = fold(
        chart,
        (i ? "第 " + i + " 期" : "基线") +
          " · " +
          r.start +
          " 至 " +
          r.end +
          " · " +
          r.cases +
          " 笔",
      );
      card.append(el("p", r.cohort + " · 累计 " + r.minutes + " 分钟"));
      if (i)
        card.append(
          el(
            "p",
            "活跃 " +
              number(r.active, " 人") +
              " · 核心使用 " +
              number(r.core, " 人") +
              " · 质量达标 " +
              number(r.passed, " 笔") +
              " · 严重故障 " +
              number(r.critical, " 次"),
          ),
        );
      for (const [k, label] of [
        ["proof", "工时"],
        ["active_proof", "活跃"],
        ["core_proof", "核心功能"],
        ["quality_proof", "质量"],
      ])
        if (r[k]) card.append(el("small", label + "凭据　" + r[k]));
    }
  }
  commands(measures, [
    "target",
    "baseline",
    "observe",
    "correct",
    "active",
    "core",
    "quality",
  ]);
  const issuesBox = section(ui, "流失干预");
  if (!s.actions.length)
    issuesBox.append(
      el(
        "p",
        d.eligible
          ? "暂无待办风险。"
          : "核对风险项后指派负责人，完成纠偏后请另一人复验。",
      ),
    );
  for (const a of s.actions) {
    item(
      issuesBox,
      a.id + " · " + a.risk,
      member(a.owner) + " · " + a.due,
      a.state,
    );
    issuesBox.append(el("p", a.remedy));
    for (const [i, r] of a.attempts.entries()) {
      const log = fold(
        issuesBox,
        "第 " + (i + 1) + " 次处理 · " + r.at.slice(0, 10),
      );
      log.append(el("p", r.result), el("small", r.proof));
      if (r.reason) log.append(el("p", r.reason), el("small", r.checked));
    }
  }
  commands(issuesBox, ["issue", "evidence", "inspect"]);
  const scenario = section(ui, "续约情景与范围");
  const comparison = fold(scenario, "比较四种续约情景", !!s.decision);
  for (const alt of s.alternatives)
    item(
      comparison,
      modes[alt.option],
      alt.attention,
      number(alt.seats, " 席"),
    );
  if (s.proposal) {
    const x = s.proposal;
    const annual = new Intl.NumberFormat("zh-CN", {
      style: "currency",
      currency: x.currency,
    }).format(x.annual_minor / 100);
    strip(scenario, [
      ["新增需求", x.demand],
      ["先利用闲置", x.reuse],
      ["净增席位", x.additional],
      ["年度增量试算", annual],
    ]);
  }
  if (!d.eligible)
    scenario.append(el("p", "本期暂不建议扩容。请先处理风险并补齐指标。"));
  if (s.decision)
    scenario.append(
      el(
        "p",
        modes[s.decision.option] +
          " · " +
          s.decision.seats +
          " 席　" +
          s.decision.next_step +
          " · " +
          s.decision.due,
      ),
    );
  if (s.decision && !s.ready)
    scenario.append(
      el("p", "原情景已失效，请重核数据与行动期限。", "cs-alert"),
    );
  commands(scenario, ["expand", "forecast", "submit"]);
  const refs = fold(scenario, "复核凭据");
  for (const [caption, r] of [
    ["客户目标", s.target],
    ["新增需求", s.proposal],
    ["续约安排", s.decision],
    ["业务回顾", s.review],
  ])
    if (r?.proof) refs.append(el("small", caption + "　" + r.proof));
  for (const x of cal.steps)
    if (s.milestones[x.key])
      refs.append(el("small", x.title + "　" + s.milestones[x.key].proof));
}
