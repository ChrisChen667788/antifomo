/** Internal release-to-service workflow. The server filters available actions by role. */
const phase = {
  new: "选择交接来源",
  frozen: "移交已冻结",
  intake: "指定接手人",
  packing: "清点交付材料",
  sent: "等待交付接收",
  returned: "原岗补件",
  delivery: "核对履约依据",
  service: "服务与复盘",
};
const status = {
  pending: "待提交",
  submitted: "待复核",
  repair: "待返修",
  accepted: "已核验",
  open: "待首响",
  active: "处理中",
  waiting: "等待客户",
  retesting: "待复验",
  verified: "待客户确认",
  closed: "已结单",
};
const lessons = {
  verify: "独立复验与客户确认",
  return: "原岗补件",
  pause: "等待与暂停",
  rework: "返修追踪",
  shift: "跨班交接",
  reopen: "复发后重新计时",
  breach: "逾期留痕",
};
const roles = { owner: "商务", delivery: "交付", service: "服务" };
const digestTitle = "凭据 SHA-256（64 位小写十六进制）";
const title = {
  title: "交付项目",
  commitments: "交付承诺，每行一项",
  service: "服务责任人",
  delivery: "交付接收人",
  to: "接班人",
  pattern: "从本案事实提炼",
  priority: "事件级别",
  scope: "变更后的范围",
  item: "关联承诺",
  due: "承诺日期（UTC）",
  delta_fen: "成本变化（分，可填负数）",
  proof: digestTitle,
  days: "复用有效天数（1–180）",
  minutes: "最长等待分钟数",
  zone: "服务时区（IANA）",
  weekdays: "服务日（周一至周日为 1–7，逗号分隔）",
  holidays: "停服日期（YYYY-MM-DD，逗号分隔，可留空）",
  start_hour: "起始整点（0–23）",
  end_hour: "结束整点（1–24）",
  impact: "影响范围",
  promise: "对客承诺",
  update: "下次更新（含时区，24 小时内）",
};
function el(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}
const short = (x) => (x ? x.slice(0, 10) + "…" : "待补");
const split = (x) =>
  x
    .split(/[,，\n]/)
    .map((y) => y.trim())
    .filter(Boolean);
const date = (stamp, zone) =>
  new Intl.DateTimeFormat("zh-CN", {
    timeZone: zone,
    dateStyle: "short",
    timeStyle: "medium",
  }).format(new Date(stamp));
function chooser(ctx, s, key) {
  if (["service", "delivery", "to"].includes(key)) {
    return ctx.editors
      .filter((x) => key === "service" || x !== ctx.actor)
      .map((x) => [x, (ctx.names[x] || "编辑") + " · " + x.slice(0, 8)]);
  }
  if (key === "pattern") return s.summary.patterns.map((x) => [x, lessons[x]]);
  if (key === "priority")
    return [
      ["P1", "P1 严重 · 30 分首响 / 4 小时恢复"],
      ["P2", "P2 一般 · 2 小时首响 / 8 小时恢复"],
    ];
  if (key === "item")
    return Object.entries(s.items).map(([k, r]) => [k, k + " · " + r.scope]);
}
function digestInput(box, field) {
  const picker = el("input"),
    label = el("label", "或从本机文件计算摘要（文件不上传，最大 32 MiB）");
  picker.type = "file";
  label.className = "fulfil-picker";
  let revision = 0;
  field.addEventListener("input", () => {
    revision++;
    picker.value = "";
    picker.setCustomValidity("");
  });
  picker.onchange = async () => {
    const n = ++revision,
      file = picker.files[0];
    field.value = "";
    if (!file) {
      picker.setCustomValidity("");
      return;
    }
    picker.setCustomValidity("正在本机计算，请稍候");
    try {
      if (file.size > 32 * 1024 * 1024 || !file.size) throw Error();
      const out = await globalThis.crypto.subtle.digest(
        "SHA-256",
        await file.arrayBuffer(),
      );
      if (n !== revision) return;
      field.value = Array.from(new Uint8Array(out), (b) =>
        b.toString(16).padStart(2, "0"),
      ).join("");
      picker.setCustomValidity("");
    } catch {
      if (n !== revision) return;
      picker.setCustomValidity(
        "文件为空、过大或浏览器不支持。请选择其他文件或直接填写摘要。",
      );
      picker.reportValidity();
    }
  };
  label.append(picker);
  box.append(label);
}
function editor({ ctx, state: s }, ui, { cmd, label }) {
  const a = cmd.action;
  const keys = Object.keys(cmd).filter(
    (k) => Object.hasOwn(title, k) && (k !== "item" || a === "case"),
  );
  if (!keys.length && !cmd.lines && !cmd.issues) {
    ui.action(label, cmd);
    return;
  }
  const box = el("details"),
    form = el("form"),
    submit = el("button", label),
    read = [];
  box.className = "fulfil-edit";
  form.autocomplete = "off";
  function field(
    container,
    key,
    value,
    caption = title[key],
    optional = false,
  ) {
    const options = chooser(ctx, s, key),
      numeric = typeof value === "number";
    const input = el(
      options
        ? "select"
        : ["commitments", "scope", "impact", "promise"].includes(key)
          ? "textarea"
          : "input",
    );
    const wrapper = el("label", caption);
    if (options)
      for (const [v, t] of options) {
        const opt = el("option", t);
        opt.value = v;
        input.append(opt);
      }
    else if (numeric) {
      input.type = "number";
      input.step = "1";
    } else if (key === "proof") {
      input.pattern = "[a-f0-9]{64}";
      input.maxLength = 64;
      input.spellcheck = false;
    } else if (key === "due") input.type = "date";
    else if (key === "update") input.placeholder = "2030-01-08T09:00:00+08:00";
    if (input.tagName === "TEXTAREA") input.rows = 3;
    input.value = Array.isArray(value)
      ? value.join(key === "commitments" ? "\n" : ", ")
      : value;
    input.required = !optional && key !== "holidays";
    wrapper.append(input);
    container.append(wrapper);
    if (key === "proof") digestInput(container, input);
    return () => {
      const val = input.value.trim();
      if (key === "commitments")
        return val
          .split("\n")
          .map((v) => v.trim())
          .filter(Boolean);
      if (key === "weekdays") return split(val).map(Number);
      if (key === "holidays") return split(val);
      return numeric ? Number(val) : val;
    };
  }
  for (const k of keys) {
    const get = field(form, k, cmd[k]);
    read.push((data) => {
      data[k] = get();
    });
  }
  if (cmd.lines) {
    for (const [n, row] of cmd.lines.entries()) {
      const g = el("fieldset");
      g.append(el("legend", row.item + " · " + s.items[row.item].scope));
      const getDue = field(g, "due", row.due);
      const getProof = field(
        g,
        "proof",
        "",
        digestTitle + (a === "send" ? "，缺件可留空" : ""),
        a === "send",
      );
      read.push((data) => {
        data.lines[n] = { item: row.item, due: getDue(), proof: getProof() };
      });
      form.append(g);
    }
  }
  const message = el("p");
  message.setAttribute("role", "alert");
  if (cmd.issues) {
    form.append(el("p", "仅填写需要补交的项目。缺件和过期项必须退回。"));
    read.push((data) => {
      data.issues = [];
    });
    for (const [k, row] of Object.entries(s.items)) {
      const line = s.packets.at(-1).lines[k],
        required = !line.proof || line.due < ctx.now.slice(0, 10);
      const reason = field(
        form,
        "issue",
        required ? "请补齐或更新交付凭据" : "",
        k + " · " + row.scope + " · 退回原因",
        !required,
      );
      read.push((data) => {
        if (reason()) data.issues.push({ item: k, reason: reason() });
      });
    }
  }
  submit.type = "submit";
  submit.className = "primary";
  form.append(message, submit);
  form.onsubmit = (e) => {
    e.preventDefault();
    const data = structuredClone(cmd);
    read.forEach((apply) => apply(data));
    if (data.issues && !data.issues.length) {
      message.textContent = "请至少填写一项退回原因。";
      return;
    }
    ui.send(label, data);
  };
  box.append(el("summary", label), form);
  ui.mount(box);
}
function showCases(view, ui) {
  const { state: s, ctx } = view;
  if (!s.cases.length) return;
  const list = el("div");
  list.className = "fulfil-list";
  for (const r of [...s.cases].reverse()) {
    const box = el("details"),
      zone = r.calendar.zone,
      offer = r.offer,
      over = [];
    if (r.first_late) over.push("首响");
    if (r.restore_late) over.push("恢复");
    const header = el(
      "summary",
      r.id + " · " + r.priority + " · " + status[r.status] + " · " + r.impact,
    );
    if (over.length) header.append(el("span", "超时：" + over.join("、")));
    box.append(header);
    box.open = r.status !== "closed";
    const who = (x) => ctx.names[x] || x;
    box.append(
      el(
        "p",
        r.item +
          " · " +
          who(r.owner) +
          (r.parent ? " · 复发自 " + r.parent : "") +
          " · " +
          zone,
      ),
      el(
        "p",
        "首响期限 " +
          date(r.first_due, zone) +
          "　恢复期限 " +
          date(r.restore_due, zone),
      ),
      el(
        "p",
        "暂停计入 " +
          r.excluded_seconds +
          " 秒 · 修复 " +
          r.repairs.length +
          " 次 · 升级 " +
          Object.keys(r.escalations).length +
          " 次",
      ),
    );
    if (r.waiting)
      box.append(
        el("p", "等候至 " + date(r.waiting.until, zone) + "，到期自动恢复。"),
      );
    if (offer)
      box.append(
        el("p", "待 " + who(offer.to) + " 接班。原班次继续负责。"),
        el("p", "影响　" + r.impact),
        el("p", offer.promise ? "承诺　" + offer.promise : "交班承诺仅交接双方可见"),
        el("p", "更新　" + offer.update),
      );
    if (!offer && r.status === "active" && r.shifts.at(-1)?.outcome === "revoked")
      box.append(el("p", "接班授权已变更，原班次继续负责，可重新交班。"));
    for (const [k, x] of Object.entries(r.escalations))
      box.append(
        el(
          "p",
          (k === "first_late" ? "首响" : "恢复") + "已升级至 " + who(x.to),
        ),
      );
    if (r.confirmation)
      box.append(
        el(
          "p",
          "客户确认 " + short(r.confirmation) + " · " + date(r.closed, zone),
        ),
      );
    const local = {
      ...ui,
      mount: (node) => box.append(node),
      action: (label, cmd) => {
        const b = el("button", label);
        b.type = "button";
        b.onclick = () => ui.send(label, cmd);
        box.append(b);
      },
    };
    for (const op of view.examples.filter((x) => x.cmd.case === r.id))
      editor(view, local, op);
    list.append(box);
  }
  ui.mount(list);
}
function findings(s, ui) {
  const p = s.packets.at(-1);
  if (p)
    ui.note(
      "交接包第 " +
        s.packets.length +
        " 版" +
        (s.baseline ? " · 基线 " + short(s.baseline) : ""),
    );
  ui.table(
    ["承诺", "期限（UTC）", "凭据", "进度"],
    Object.entries(s.items).map(([k, r]) => {
      const line = p?.lines[k];
      return [
        k + " · " + r.scope,
        r.due || line?.due || "待约定",
        short(r.checks.at(-1)?.proof || line?.proof),
        p?.issues?.[k] ||
          status[r.status] ||
          (line?.proof ? "待核对" : "待补件"),
      ];
    }),
  );
  if (s.changes.length)
    ui.table(
      ["变更", "原范围与日期", "新范围与日期", "成本调整（分）"],
      s.changes.map((x) => [
        x.item +
          " · " +
          {
            pending: "会签 " + Object.keys(x.votes).length + "/2",
            applied: "已生效",
            declined: "已退回",
          }[x.status],
        x.before.scope + " · " + x.before.due,
        x.after.scope + " · " + x.after.due,
        x.delta_fen,
      ]),
    );
}
export function render(view, ui) {
  const { state: s, ctx, examples } = view;
  ui.heading(phase[s.phase] + (s.title ? " · " + s.title : ""));
  if (s.phase === "new") {
    if (s.notice) ui.note(s.notice);
    ui.note(
      "接管已放行的应标承诺，或由空间负责人建立独立交付。请先备好交接清单和接收人。",
    );
    if (s.available)
      ui.table(
        ["移交来源", "承诺"],
        s.available.commitments.map((x) => [s.available.title, x]),
      );
  } else if (s.phase === "frozen") {
    ui.note(
      "授权或应标来源发生变化，已停止复用。负责人可清除本模块当前记录，仅留摘要后重新建档。",
    );
  } else {
    ui.note(
      (s.origin === "response" ? "应标移交" : "独立交付") +
        " · 仅供团队内部登记。凭据摘要不能代替客户签署或核验。",
    );
    ui.metrics(
      Object.entries(s.roles).map(([k, v]) => [roles[k], ctx.names[v] || v]),
    );
    findings(s, ui);
    if (s.phase === "service") {
      ui.heading(
        "服务单 · " +
          s.cases.filter((x) => x.status !== "closed").length +
          " 笔待处理",
      );
      const c = s.calendar;
      if (c)
        ui.note(
          c.zone +
            " · 周 " +
            c.weekdays.join("、") +
            " · " +
            c.start_hour +
            ":00 至 " +
            c.end_hour +
            ":00 · 停服日 " +
            (c.holidays.join("、") || "无") +
            "。调整仅影响新单。",
        );
      else ui.note("商务负责人设置服务日历后，服务岗即可开单。");
      showCases(view, ui);
    }
    if (s.summary) {
      ui.heading("履约复盘");
      const m = s.summary.metrics;
      ui.metrics([
        ["结单", m.cases],
        ["首响超时", m.first_late],
        ["恢复超时", m.restore_late],
        ["客户等待（次）", m.waiting],
        ["扣除（秒）", m.paused_seconds],
        ["升级", m.escalations],
        ["复发", m.reopened],
        ["退件", m.returns],
        ["返修", m.rework],
        ["换班", m.shifts],
        ["成本调整（分）", m.net_change_fen],
      ]);
      if (s.lesson) {
        const x = s.lesson;
        ui.note(
          roles[x.role] +
            " · " +
            (x.reusable
              ? "可复用至 " + x.until
              : x.status === "approved"
                ? "已停止复用"
                : "待独立复核"),
        );
        ui.note(x.lesson);
      }
    }
  }
  const ops = examples.filter((x) => !x.cmd.case);
  if (ops.length) {
    ui.heading("当前可办");
    for (const op of ops) editor(view, ui, op);
  } else if (!examples.length) {
    ui.note(
      ctx.readonly
        ? "当前只读。"
        : s.phase === "intake" && ctx.editors.length < 2
          ? "请先添加另一名有权接收的项目编辑。"
          : "当前账号暂无可办事项。请核对上游放行状态和岗位分工。",
    );
  }
}
