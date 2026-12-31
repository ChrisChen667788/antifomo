// Internal records only. Nothing on this screen changes the customer's environment.
const PHASES = {
  draft: "准备中",
  submitted: "待放行复核",
  approved: "已放行",
  observing: "观察中",
  measured: "待验收",
  halted: "已叫停",
  timeout: "窗口已过期",
  recovering: "恢复待复验",
  recovered: "恢复已确认",
  accepted: "已验收",
};
const FIELDS = {
  title: "计划名称",
  reviewer: "独立复核与服务接收人",
  units: "站点总数",
  name: "批次名称",
  count: "本批站点数",
  owner: "执行人",
  start: "开始时间（含时区）",
  end: "结束时间（含时区）",
  reason: "原因",
  version: "目标版本",
  fallback: "恢复到的版本",
  procedure: "恢复步骤及核查方法",
  rto: "目标恢复时间（秒）",
  proof: "凭证编号",
  passed: "本项是否就绪",
  expected: "应参加培训人数",
  qualified: "实操合格人数",
  seconds: "观察期（秒）",
  minimum: "最低请求数",
  error_bps: "容许失败率（基点）",
  p95_ms: "P95 延迟上限（毫秒）",
  success: "是否已恢复服务",
  elapsed: "实际恢复时长（秒）",
  approve: "复核结论",
  note: "复核说明",
  requests: "本次请求数",
  failures: "本次失败数",
  latency: "本次 P95 延迟（毫秒）",
  remedy: "整改措施及再试条件",
  duty: "服务责任与值班方式",
  outstanding: "遗留事项及责任人",
};
const HINTS = {
  start: "系统按加入顺序给站点编号。先对照站点清单确认总数。",
  batch: "按清单顺序连续分配，所有批次须覆盖全部站点。批次确认后不能拆分。",
  import_pilot:
    "沿用已核准验证项目的名称与适用范围，原验证失效后将停止本计划的引用。",
  threshold: "100 基点等于 1%。建议覆盖真实业务周期，1 秒仅供合成演练。",
  schedule:
    "使用带时区的时间，例如 2031-05-01T09:00:00+08:00。调整后须重新提交放行。",
  observe:
    "按同一时间段填写三项数据。即使样本不足，失败率或延迟超限也会立即叫停。",
  restart: "保留原尝试。整改后要重新准备凭证、排窗和会签。",
  undo_batch: "撤销最后一批，站点退回未分配。原凭证编号将不能重复使用。",
  reassign:
    "改派后核查清单、培训、演练与原放行意见失效，需由新执行人重新确认。",
  withdraw:
    "停止引用本轮交接，不会自动撤销已发生的外部变更。原记录保留在历史修订中。",
};
const LIMITS = {
  title: 120,
  name: 80,
  version: 120,
  fallback: 120,
  proof: 120,
  reason: 300,
  procedure: 800,
  note: 500,
  remedy: 500,
  duty: 500,
  outstanding: 500,
};
function add(root, tag, value, cls) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value;
  if (cls) node.className = cls;
  if (root) root.append(node);
  return node;
}
function section(ui, title, caption) {
  const root = add(null, "section", undefined, "roll-section");
  ui.mount(root);
  add(root, "h2", title);
  if (caption) add(root, "p", caption);
  return root;
}
function fold(node, title, open = false) {
  const d = add(node, "details");
  d.open = open;
  add(d, "summary", title);
  return d;
}
function time(value) {
  return value
    .replace("T", " ")
    .replace(/\.\d+(?=[Z+-])/, "")
    .replace("Z", "+00:00");
}
const person = (ctx, id) => ctx.names[id] || "项目成员";
function choices(label, entries, val) {
  const sel = add(label, "select");
  for (const [k, v] of entries) sel.add(new Option(v, k));
  sel.value = val;
  return sel;
}
function inputField(form, key, cmd, ctx, s) {
  const val = cmd[key],
    label = add(form, "label", FIELDS[key]);
  let field;
  if (["owner", "reviewer"].includes(key)) {
    const eligible = ctx.editors.filter(
      (id) =>
        id !== (key === "reviewer" ? ctx.actor : s.reviewer) &&
        (cmd.action !== "reassign" ||
          id !== s.batches[cmd.batch - 1].operator.by),
    );
    field = choices(
      label,
      eligible.map((id) => [id, person(ctx, id)]),
      val,
    );
  } else if (typeof val === "boolean") {
    const captions = {
      approve: ["退回", "通过"],
      success: ["未恢复", "已恢复"],
      passed: ["未就绪", "已就绪"],
    }[key];
    field = choices(
      label,
      [
        ["", "请选择"],
        ["false", captions[0]],
        ["true", captions[1]],
      ],
      "",
    );
  } else if (typeof val === "number") {
    field = add(label, "input");
    field.type = "number";
    field.inputMode = "numeric";
    field.min = [
      "qualified",
      "requests",
      "failures",
      "latency",
      "error_bps",
    ].includes(key)
      ? "0"
      : "1";
    field.max =
      {
        units: 100000,
        count: s.remaining,
        error_bps: 9999,
        seconds: 2592000,
        p95_ms: 3600000,
        latency: 3600000,
        rto: 86400,
        elapsed: cmd.action === "drill" ? 604800 : 2592000,
        expected: 1000000,
      }[key] || 1000000000;
    field.step = "1";
    field.value = String(val);
  } else {
    const long = (LIMITS[key] || 0) > 120;
    field = add(label, long ? "textarea" : "input");
    if (long) {
      field.rows = 2;
      label.className = "roll-wide";
    }
    field.value = val;
    if (LIMITS[key]) field.maxLength = LIMITS[key];
    if (key === "version" && cmd.action === "rollback") {
      label.firstChild.textContent = "已恢复至";
      field.readOnly = true;
    }
    if (key === "proof") field.placeholder = "填脱敏且未使用的凭证编号";
  }
  field.required = true;
  field.name = key;
  field.autocomplete = "off";
  return () => {
    if (typeof val === "boolean") return field.value === "true";
    if (typeof val === "number") return field.valueAsNumber;
    return field.value.trim();
  };
}

function control(root, item, ctx, s, ui) {
  const { label, cmd } = item;
  const keys = Object.keys(cmd).filter((k) => Object.hasOwn(FIELDS, k));
  const isRisk = [
    "withdraw",
    "stop",
    "unblock",
    "undo_batch",
    "reassign",
  ].includes(cmd.action);
  if (!keys.length) {
    const button = add(root, "button", label, "primary");
    button.type = "button";
    button.onclick = () => ui.send(label, cmd);
    return;
  }
  const scope = fold(root, label);
  if (isRisk) scope.className = "roll-danger";
  const form = add(scope, "form", undefined, "roll-form");
  if (HINTS[cmd.action]) add(form, "small", HINTS[cmd.action], "roll-wide");
  const entries = keys.map((k) => [k, inputField(form, k, cmd, ctx, s)]);
  const error = add(form, "small", "", "roll-wide roll-bad");
  error.setAttribute("role", "alert");
  const submit = add(form, "button", label, isRisk ? "roll-danger" : "primary");
  submit.type = "submit";
  form.onsubmit = (event) => {
    event.preventDefault();
    const c = { ...cmd };
    for (const [k, read] of entries) c[k] = read();
    if (keys.some((k) => c[k] === "")) error.textContent = "请补全空白项。";
    else if (
      c.start &&
      (![c.start, c.end].every((t) =>
        /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)$/.test(
          t,
        ),
      ) ||
        !(Date.parse(c.start) < Date.parse(c.end)))
    )
      error.textContent = "请附带时区，且结束时间须晚于开始时间。";
    else if (c.qualified > c.expected)
      error.textContent = "合格人数不能多于应训人数。";
    else if (
      c.failures > c.requests ||
      (c.action === "observe" && Boolean(c.requests) !== Boolean(c.latency))
    )
      error.textContent = "检查请求与失败数。仅当没有请求时，延迟应填 0。";
    else if (c.action === "plan" && c.version === c.fallback)
      error.textContent = "目标版和恢复版应当不同。";
    else {
      error.textContent = "";
      const batch = c.batch ? s.batches[c.batch - 1].name + " · " : "";
      ui.send(
        batch +
          label +
          (c.approve === undefined ? "" : c.approve ? " · 通过" : " · 退回"),
        c,
      );
    }
  };
}
function origin(node, pilot) {
  if (!pilot) return;
  const p = add(node, "div", undefined, "roll-origin");
  add(p, "b", "已核准 PoC · " + pilot.title);
  if (pilot.limits) add(p, "p", pilot.limits);
  if (pilot.expires) add(p, "small", "准入有效期至 " + time(pilot.expires));
}
function coverage(root, s) {
  const metrics = add(root, "dl", undefined, "roll-metrics");
  for (const [label, v] of [
    ["已验收", s.completed + " / " + s.units],
    ["未分批", s.remaining],
    ["上线中或待恢复", s.risk],
    ["其中待复验", s.awaiting_restore_check],
  ]) {
    const cell = add(metrics, "div");
    add(cell, "dt", label);
    add(cell, "dd", v);
  }
  const p = add(root, "progress");
  p.value = s.completed;
  p.max = s.units;
  p.setAttribute("aria-label", "已验收站点占比");
}
function details(root, b) {
  if (b.window)
    add(root, "p", time(b.window.start) + " 至 " + time(b.window.end));
  if (b.remedy) add(root, "p", "本次整改 · " + b.remedy);
  if (b.plan) {
    add(
      root,
      "b",
      b.plan.version +
        " · 异常时恢复到 " +
        b.plan.fallback +
        "，目标 " +
        b.plan.rto +
        " 秒",
    );
    add(root, "p", b.plan.procedure);
  }
  if (b.threshold) {
    const t = b.threshold;
    add(
      root,
      "p",
      "观察 " +
        t.seconds +
        " 秒，至少 " +
        t.minimum +
        " 次请求。失败率 ≤ " +
        (t.error_bps / 100).toFixed(2) +
        "%，P95 ≤ " +
        t.p95_ms +
        " 毫秒。",
    );
  }
  if (b.blockers?.length) add(root, "p", b.blockers.join(" · "), "roll-bad");
  if (b.wait?.length) add(root, "small", b.wait.join(" · "));
  if (b.until && ["observing", "measured"].includes(b.phase))
    add(
      root,
      "p",
      "最早验收时刻 " + time(b.until) + "。等待后请重新提交观测。",
    );
  if (b.incident || b.phase === "timeout")
    add(root, "p", b.incident || "变更窗口已过，须登记恢复结果。", "roll-bad");
  const last = b.observations.at(-1);
  if (last) {
    const line = last.requests
      ? last.failures +
        " / " +
        last.requests +
        " 次失败，P95 " +
        last.latency +
        " 毫秒"
      : "暂无请求";
    add(root, "p", line + " · " + (last.reasons.join("、") || "达到观测要求"));
  }
  const prior = b.changes
    .filter((x) => x.note && typeof x.approve === "boolean")
    .at(-1);
  if (prior)
    add(root, "p", (prior.approve ? "复核通过" : "退回") + " · " + prior.note);
  if (b.restores?.length) {
    const r = b.restores.at(-1);
    add(
      root,
      "p",
      "已登记恢复至 " +
        r.version +
        "，耗时 " +
        r.elapsed +
        " 秒" +
        (r.overdue ? "，超过目标" : ""),
      r.overdue ? "roll-bad" : "",
    );
  }
  const evidence = fold(root, "凭证与尝试记录");
  const checks = Object.entries(b.checks);
  for (const [name, x] of checks)
    add(
      evidence,
      "p",
      name + " · " + (x.passed ? "已就绪" : "未就绪") + " · " + x.proof,
    );
  if (b.training)
    add(
      evidence,
      "p",
      "实操合格 " +
        b.training.qualified +
        " / " +
        b.training.expected +
        " · " +
        b.training.proof,
    );
  if (b.drill)
    add(
      evidence,
      "p",
      "恢复演练 " +
        b.drill.elapsed +
        " 秒 · " +
        (b.drill.passed ? "通过" : "未通过") +
        " · " +
        b.drill.proof,
    );
  if (!checks.length && !b.training && !b.drill)
    add(evidence, "small", "等待执行人补充准备记录。");
  if (b.began)
    add(evidence, "p", "登记开始 " + time(b.began.at) + " · " + b.launch);
  for (const r of b.observations)
    add(
      evidence,
      "small",
      time(r.at) +
        " · 请求 " +
        r.requests +
        " 次，失败 " +
        r.failures +
        " 次，P95 " +
        r.latency +
        " 毫秒 · " +
        r.proof,
    );
  for (const r of b.restores || [])
    add(
      evidence,
      "small",
      time(r.at) + " · 恢复至 " + r.version + " · " + r.proof,
    );
  for (const r of b.changes) {
    if (r.action === "reassign")
      add(evidence, "small", time(r.at) + " · 改派执行人 · " + r.note);
    else if (r.previous)
      add(
        evidence,
        "small",
        "原窗口 " + time(r.previous.start) + " 至 " + time(r.previous.end),
      );
    else
      add(
        evidence,
        "small",
        time(r.at) +
          " · " +
          { accept: "验收", review: "放行", recheck: "复验" }[r.action] +
          (r.approve ? "通过" : "退回") +
          " · " +
          r.note +
          (r.proof ? " · " + r.proof : ""),
      );
  }
  for (const [i, row] of b.history.entries())
    add(
      evidence,
      "p",
      "第 " +
        (i + 1) +
        " 次尝试 · " +
        row.version +
        " · " +
        row.incident +
        "，恢复 " +
        row.restore.version +
        " 用时 " +
        row.restore.elapsed +
        " 秒。",
    );
}
export function render({ ctx, state: s, examples, result }, ui) {
  const forms = (node, keys, filter = () => true) => {
    for (const item of examples)
      if (keys.includes(item.cmd.action) && filter(item.cmd))
        control(node, item, ctx, s, ui);
  };
  if (!s.phase) {
    const node = section(
      ui,
      "安排分批上线",
      "从小范围开始，先验证恢复能力和实际使用，再决定是否扩展。这里只登记内部记录，不执行部署。",
    );
    if (s.archived)
      add(node, "small", "已撤回 " + s.archived + " 轮，新计划需重新核验。");
    origin(node, s.pilot);
    if (!examples.length)
      add(node, "p", "请空间负责人和另一名有本项目编辑权限的同事一起建案。");
    forms(node, ["import_pilot", "start"]);
    return;
  }
  if (s.phase === "stale") {
    const node = section(
      ui,
      "上线依据已失效",
      "PoC、项目内容或成员权限已变化。请负责人撤回旧记录后重新核对。",
    );
    forms(node, ["withdraw"]);
    return;
  }
  const title =
    s.phase === "accepted"
      ? "服务已接收"
      : s.phase === "handoff"
        ? "等待服务接收"
        : s.title;
  const lead = section(
    ui,
    title,
    (title === s.title ? "" : s.title + " · ") +
      "第 " +
      s.cycle +
      " 轮 · " +
      (s.source ? "承接验证结果" : "独立建案") +
      " · 负责人 " +
      person(ctx, s.owner) +
      " · 复核与接收 " +
      person(ctx, s.reviewer),
  );
  origin(lead, s.pilot);
  coverage(lead, s);
  add(
    lead,
    "small",
    "当前时刻 " + time(ctx.now) + " · 本页只登记与核对，不执行任何外部操作。",
  );
  const refresh = add(lead, "button", "重新核对时间与权限");
  refresh.type = "button";
  refresh.onclick = () => ui.reload();
  forms(lead, ["batch"]);
  if (s.blackouts.length || examples.some((x) => x.cmd.action === "blackout")) {
    const area = fold(lead, "禁改期 · " + s.blackouts.length);
    for (const [i, blackout] of s.blackouts.entries()) {
      add(
        area,
        "p",
        time(blackout.start) +
          " 至 " +
          time(blackout.end) +
          " · " +
          blackout.reason,
      );
      forms(area, ["unblock"], (x) => x.index === i + 1);
    }
    forms(area, ["blackout"]);
  }
  if (s.handoffs.length || s.completed === s.units) {
    const node = section(ui, "服务交接");
    for (const x of s.handoffs) {
      add(node, "p", x.duty);
      add(node, "p", "未结事项 · " + x.outstanding);
      if (x.review)
        add(
          node,
          "small",
          (x.review.approved ? "已接收" : "已退回") +
            " · " +
            x.review.note +
            " · " +
            x.review.proof,
        );
    }
    forms(node, ["handoff", "receive", "receipt"]);
    if (result?.receipt)
      ui.download("下载内部签收摘要", "rollout-receipt.json", result.receipt);
  }
  const first = s.batches.find((b) => b.phase !== "accepted");
  for (const b of s.batches) {
    const title = "第 " + b.id + " 批 · " + b.name + " · " + PHASES[b.phase];
    const shell = add(null, "section", undefined, "roll-section roll-batch");
    ui.mount(shell);
    const area = fold(shell, title, b === first);
    add(
      area,
      "small",
      "站点 " +
        b.first +
        "–" +
        (b.first + b.count - 1) +
        " · 第 " +
        b.attempt +
        " 次尝试 · 执行人 " +
        person(ctx, b.operator.by),
    );
    details(area, b);
    const todo = examples.filter((x) => x.cmd.batch === b.id);
    if (!todo.length && b.phase !== "accepted")
      add(
        area,
        "p",
        "当前账号无待办。可按批次状态联系负责人、执行人或复核人。",
      );
    for (const item of todo) control(area, item, ctx, s, ui);
  }
  if (examples.some((x) => x.cmd.action === "withdraw")) {
    const footer = add(null, "div", undefined, "roll-section roll-archive");
    ui.mount(footer);
    forms(footer, ["withdraw"]);
  }
}
