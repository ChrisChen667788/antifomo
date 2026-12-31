/* A single project owns each change. Never submit an edit against a portfolio projection. */
const node = (tag, text, cls) => {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (cls) el.className = cls;
  return el;
};
function button(text, run, cls) {
  const b = node("button", text, cls);
  b.type = "button";
  b.onclick = run;
  return b;
}
function field(box, title, value, options) {
  const label = node("label", title);
  const input = node(options ? "select" : "input");
  if (options)
    for (const [id, name] of options) input.add(new Option(name, id));
  input.value = value ?? "";
  label.append(input);
  box.append(label);
  return input;
}
const when = (iso) =>
  new Date(iso).toLocaleString("zh-CN", {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
function dueText(t) {
  if (t.minutes == null) return t.status;
  const min = Math.abs(t.minutes);
  const delta =
    min < 60
      ? Math.max(min, 1) + " 分钟"
      : min < 1440
        ? Math.floor(min / 60) + " 小时"
        : Math.floor(min / 1440) + " 天";
  return (t.minutes <= 0 ? "逾期 " : "还剩 ") + delta + " · " + when(t.due);
}
const names = {
  reason: "原因",
  result: "办理说明",
  note: "复核意见",
  title: "行动名称",
  proof: "独立凭证的 SHA-256 摘要",
};
const verbs = {
  delegate: "派发",
  claim: "认领",
  return_work: "退回",
  move: "改派",
  delay: "申请延期",
  settle: "审批延期",
  escalate: "逾期升级",
  submit_work: "提交",
  inspect: "验收",
  rebase: "重建",
};
function edit(example, ctx, stages, ui, row) {
  const { cmd: c, label } = example;
  const title = row ? " · " + row.title : "";
  const send = (cmd) => ui.send(label + title, cmd);
  if (["history", "claim", "handover"].includes(c.action))
    return button(label, () => send(c), c.action === "claim" ? "primary" : "");
  const block = node("details", undefined, "af-edit");
  block.append(node("summary", label));
  const form = node("form", undefined, "af-fields"),
    inputs = {};
  if (c.stage)
    inputs.stage = field(
      form,
      "关联流程",
      c.stage,
      stages.map((s) => [s.module, s.label]),
    );
  if ("title" in c) inputs.title = field(form, names.title, c.title);
  if (c.stage)
    inputs.stage.onchange = () => {
      if (stages.some((s) => s.hint === inputs.title.value))
        inputs.title.value = stages.find(
          (s) => s.module === inputs.stage.value,
        ).hint;
    };
  if (c.owner) {
    const options = ctx.editors
      .filter(
        (id) =>
          !ctx.admins.includes(id) &&
          (c.action !== "move" || row.phase === "returned" || id !== row.owner),
      )
      .map((id) => [id, ctx.names[id]]);
    if (!options.length) return document.createDocumentFragment();
    inputs.owner = field(
      form,
      "办理人",
      options.some(([id]) => id === c.owner) ? c.owner : options[0][0],
      options,
    );
  }
  if (c.due) {
    const time = new Date(c.due);
    const local = new Date(time.getTime() - time.getTimezoneOffset() * 60000)
      .toISOString()
      .slice(0, 16);
    inputs.due = field(form, "截止时间 · 本地时间", "");
    inputs.due.type = "datetime-local";
    inputs.due.value = local;
  }
  for (const key of ["reason", "note", "result", "proof"])
    if (key in c) inputs[key] = field(form, names[key], "");
  if (inputs.proof) {
    inputs.proof.pattern = "[a-fA-F0-9]{64}";
    inputs.proof.placeholder = "粘贴摘要，或选择本地文件计算";
    if (globalThis.crypto?.subtle) {
      const file = field(form, "本机计算摘要 · 文件不上传", "");
      file.type = "file";
      const hint = node(
        "small",
        "可选，单个文件不超过 20 MiB。摘要只能核对文件是否相同。",
      );
      hint.setAttribute("role", "status");
      form.append(hint);
      let round = 0;
      file.onchange = async () => {
        const mark = ++round,
          source = file.files[0];
        inputs.proof.value = "";
        if (!source || source.size === 0 || source.size > 20 * 1024 * 1024) {
          inputs.proof.readOnly = false;
          submit.disabled = false;
          hint.textContent =
            "请选择非空且不超过 20 MiB 的文件，或手动粘贴摘要。";
          file.value = "";
          return;
        }
        hint.textContent = "正在本机计算…";
        submit.disabled = true;
        inputs.proof.readOnly = true;
        try {
          const data = await crypto.subtle.digest(
            "SHA-256",
            await source.arrayBuffer(),
          );
          if (mark !== round || !file.isConnected) return;
          inputs.proof.value = Array.from(new Uint8Array(data), (b) =>
            b.toString(16).padStart(2, "0"),
          ).join("");
          hint.textContent = "已计算，仅提交摘要。请保留原件。";
        } catch {
          if (mark === round)
            hint.textContent = "计算失败，请重新选择或手动粘贴摘要。";
        } finally {
          if (mark === round) {
            inputs.proof.readOnly = false;
            submit.disabled = false;
            file.value = "";
          }
        }
      };
      inputs.proof.oninput = () => {
        hint.textContent = "正在使用手动输入的摘要。";
      };
    }
  }
  for (const [key, x] of Object.entries(inputs)) {
    x.required = true;
    if (x.type === "text")
      x.maxLength = key === "title" ? 120 : key === "proof" ? 64 : 320;
  }
  const submit = node("button", label, "primary");
  submit.type = "submit";
  form.append(submit);
  form.onsubmit = (e) => {
    e.preventDefault();
    const cmd = { ...c };
    for (const [key, x] of Object.entries(inputs)) cmd[key] = x.value.trim();
    if (inputs.stage)
      cmd.stamp = stages.find((s) => s.module === cmd.stage).stamp;
    if (cmd.due) cmd.due = new Date(cmd.due).toISOString();
    if (cmd.proof) cmd.proof = cmd.proof.toLowerCase();
    send(cmd);
  };
  block.append(form);
  return block;
}
function portfolio(box, s, ui, focus) {
  const controls = node("div", undefined, "af-filters");
  controls.dataset.live = "";
  const f = ui.actionFilters;
  const q = field(controls, "搜索项目或行动", f.q);
  q.type = "search";
  q.placeholder = "输入关键词";
  const scope = field(controls, "责任范围", f.scope || "all", [
    ["all", "全部成员"],
    ["mine", "轮到我"],
    ["here", "当前项目"],
  ]);
  const phase = field(
    controls,
    "办理状态",
    f.phase || "",
    ["", "待认领", "待改派", "办理中", "待复核", "需重建"].map((v) => [
      v,
      v || "全部未完成",
    ]),
  );
  const count = node("small");
  count.setAttribute("role", "status");
  const list = node("div", undefined, "af-list");
  function update() {
    Object.assign(f, { scope: scope.value, phase: phase.value, q: q.value });
    list.replaceChildren();
    const rows = s.queue.filter(
      (t) =>
        (f.scope !== "mine" || t.mine) &&
        (f.scope !== "here" || t.here) &&
        (!f.phase || f.phase === t.status) &&
        [t.project_title, t.title].some((v) =>
          v.toLowerCase().includes(f.q.trim().toLowerCase()),
        ),
    );
    count.textContent = rows.length + " 项待办 · 按紧急程度排列";
    for (const t of rows) {
      const b = button(
        "",
        () => (t.here ? focus(t.id) : ui.openProject(t.project, "actions")),
        "af-entry",
      );
      const text = node("span");
      text.append(
        node("small", t.project_title + " / " + t.module),
        node("strong", t.title),
      );
      const time = node("span");
      time.append(
        node(
          "b",
          t.priority,
          t.minutes !== null && t.minutes <= 0 ? "af-late" : "",
        ),
        node("small", dueText(t)),
      );
      b.append(
        text,
        node("span", (t.mine ? "轮到我" : t.name) + " · " + t.status),
        time,
        node("span", t.here ? "查看办理" : "打开项目", "af-link"),
      );
      list.append(b);
    }
    if (!rows.length)
      list.append(
        node(
          "p",
          s.queue.length
            ? "没有符合条件的行动。试试清除筛选。"
            : "暂无待办。可从下方流程查看仍需核对的依据。",
        ),
      );
  }
  controls.append(
    button("清除筛选", () => {
      q.value = phase.value = "";
      scope.value = "all";
      update();
      q.focus();
    }),
  );
  controls.oninput = update;
  update();
  box.append(controls, count, list);
}
export function render({ ctx, state: s, result: r, examples }, ui) {
  ui.heading("项目行动台");
  const box = node("div", undefined, "af-actions");
  const focus = (id) => {
    const detail = box.querySelector('[data-task="' + id + '"]');
    if (!detail) return;
    detail.open = true;
    detail.querySelector("summary").focus();
    detail.scrollIntoView({ block: "center" });
  };
  ui.metrics([
    ["关联项目", s.projects],
    ["轮到我", s.queue.filter((t) => t.mine).length],
    ["已逾期", s.counts["已逾期"] || 0],
    ["24 小时内", s.counts["24 小时内"] || 0],
  ]);
  if (s.limited)
    ui.note("已显示当前项目和另外 30 个授权项目。请进入其他项目核对其余待办。");
  ui.mount(box);
  if (r?.handover) {
    box.append(
      node(
        "p",
        "当前项目有 " +
          r.handover.open.length +
          " 项待你办理。清单仅供内部使用。",
      ),
    );
    ui.download("保存交班清单", "handover.json", r.handover);
  }
  if (r?.history) {
    const entries = node("ol");
    for (const x of r.history)
      entries.append(
        node(
          "li",
          [
            when(x.when),
            ctx.names[x.actor],
            verbs[x.action],
            x.approve === undefined ? "" : x.approve ? "通过" : "退回",
            x.message,
          ]
            .filter(Boolean)
            .join(" · "),
        ),
      );
    box.append(node("strong", "本次指派记录"), entries);
  }
  portfolio(box, s, ui, focus);
  box.append(node("h3", "当前项目 · " + ctx.title));
  const unverified = s.stages.filter(
    (x) =>
      !x.ready &&
      ![
        "finder",
        "vocabulary",
        "fieldcheck",
        "calibration",
        "practicum",
      ].includes(x.module),
  );
  if (unverified.length) {
    const next = unverified.find((x) => x.started) || unverified[0];
    const n = node("div", undefined, "af-hint");
    n.append(
      node("span", next.hint),
      button("打开" + next.label, () => ui.open(next.module)),
    );
    box.append(n);
  } else box.append(node("p", "当前流程均已核实，仍需跟进未办结行动。"));
  for (const e of examples.filter(
    (x) => !x.cmd.id && (!ctx.readonly || x.cmd.action === "handover"),
  ))
    box.append(edit(e, ctx, s.stages, ui));
  if (
    ctx.admins.includes(ctx.actor) &&
    !ctx.editors.some((id) => !ctx.admins.includes(id))
  )
    box.append(node("p", "项目需要另一位编辑承担办理工作。"));
  for (const t of s.items) {
    const item = node("details", undefined, "af-task");
    item.dataset.task = t.id;
    item.open = t.id === r?.id;
    item.append(
      node("summary", t.status + "　" + t.title),
      node(
        "p",
        [
          t.module,
          t.name,
          dueText(t),
          t.escalated ? "已登记升级" : "",
          t.message !== t.result ? t.message : "",
        ]
          .filter(Boolean)
          .join(" · "),
      ),
    );
    if (t.delay?.due)
      item.append(
        node("p", "申请延期至 " + when(t.delay.due) + " · " + t.delay.reason),
      );
    if (t.result) item.append(node("p", "办理说明 " + t.result));
    if (t.receipt) item.append(node("p", "待核凭证 " + t.receipt));
    item.append(button("查看" + t.module, () => ui.open(t.stage)));
    for (const e of examples.filter(
      (x) => x.cmd.id === t.id && (!ctx.readonly || x.cmd.action === "history"),
    ))
      item.append(edit(e, ctx, s.stages, ui, t));
    box.append(item);
  }
  if (s.load.length) {
    ui.heading("当前项目负荷");
    ui.table(
      ["责任人", "积压", "逾期", "待复核"],
      s.load.map((x) => [x.name, x.total, x.late, x.review]),
    );
  }
}
