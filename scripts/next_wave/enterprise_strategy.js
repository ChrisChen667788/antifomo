// Deal planning is internal. Use textContent for all imported or authored material.
const phases = {
  draft: "编写中",
  review: "待会审",
  approved: "已核准",
  outcome: "待核实结果",
  closed: "已复盘",
  stale: "已停用",
};
const labels = {
  title: "标题",
  due: "截止时刻（含时区）",
  owner: "责任人",
  name: "名称",
  weight: "权重（百分比）",
  threshold: "必过分数（0 表示无门槛）",
  label: "资料名及页码",
  body: "原文所在段落",
  quote: "逐字引用",
  expires: "到期时刻（含时区）",
  ref: "核实依据",
  reason: "原因",
  person: "买方角色称谓",
  role: "决策职责",
  influence: "影响力（1–5）",
  attitude: "态度",
  via: "由谁引荐",
  option: "方案",
  criterion: "评估标准",
  score: "评分（0–5）",
  kind: "核实情况",
  rationale: "判断依据",
  question: "客户异议",
  answer: "建议回应",
  limit: "不可承诺的范围",
  note: "复核意见",
  verdict: "处理决定",
  result: "实际进展",
  decision: "下一步决策",
  summary: "会审摘要",
  outcome: "实际结果",
  winner: "获选方案",
  cause: "主要原因",
  instruction: "下次的具体做法",
  lesson: "经验教训",
};
const n = (tag, value, cls) => {
  const el = document.createElement(tag);
  if (value !== undefined) el.textContent = value;
  if (cls) el.className = cls;
  return el;
};
const append = (parent, tag, value, cls) => {
  const item = n(tag, value, cls);
  parent.append(item);
  return item;
};
function fold(parent, title, open = false) {
  const el = append(parent, "details");
  el.open = open;
  append(el, "summary", title);
  return el;
}
function button(parent, title, fn) {
  const b = append(parent, "button", title);
  b.type = "button";
  b.onclick = fn;
  return b;
}
function list(parent, items) {
  const lines = append(parent, "ul");
  for (const text of items) append(lines, "li", text);
}
function options(entries) {
  return entries.map((v) => [v, v]);
}
function choices(key, s, ctx, cmd) {
  const pairs = (obj) => Object.entries(obj).map(([id, row]) => [id, row.name]);
  const field = key === "person" && cmd.action === "stakeholder" ? "new" : key;
  switch (field) {
    case "ref":
      return [
        ...(cmd.action === "rate" ? [["", "不引用（仅推测）"]] : []),
        ...Object.entries(s.sources)
          .filter(([, r]) => r.current)
          .map(([id, r]) => [id, id + " · " + r.label]),
      ];
    case "owner":
      return ctx.editors.map((id) => [id, ctx.names[id] || id.slice(0, 8)]);
    case "role":
      return options(["决策", "技术", "业务", "采购", "财务", "使用"]);
    case "attitude":
      return options(["未知", "中立", "支持", "反对"]);
    case "kind":
      return options(["推测", "已核实"]);
    case "person":
      return pairs(s.people);
    case "via":
      return [["", "直接联系"], ...pairs(s.people)];
    case "option":
      return pairs(s.options);
    case "criterion":
      return pairs(s.criteria);
    case "verdict":
      return cmd.action === "review" ? null : options(["退回", "通过"]);
    case "decision":
      return options(s.permitted);
    case "outcome":
      return options(["输单", "赢单", "取消"]);
    case "winner":
      return [["", "无（取消）"], ...pairs(s.options)];
    default:
      return null;
  }
}
function form(parent, entry, s, ctx, ui) {
  const { label, cmd } = entry;
  const fields = Object.keys(cmd).filter(
    (k) =>
      !["action", "stamp", "issue", "task"].includes(k) &&
      !(cmd.action === "review" && k === "verdict"),
  );
  if (!fields.length) {
    button(parent, label, () => ui.send(label, cmd));
    return;
  }
  const wrap = fold(parent, label);
  const box = append(wrap, "form");
  const controls = {};
  const add = (key, name, value, optionsList, weight = false) => {
    const tag = append(box, "label", name);
    const large = [
      "body",
      "quote",
      "summary",
      "question",
      "answer",
      "instruction",
      "note",
      "rationale",
      "lesson",
      "cause",
    ].includes(key);
    const type = optionsList ? "select" : large ? "textarea" : "input";
    const input = append(tag, type);
    input.setAttribute("aria-label", name);
    input.name = key;
    controls[key] = input;
    input.required = !(
      ["winner", "via"].includes(key) ||
      (key === "ref" && cmd.action === "rate")
    );
    if (optionsList)
      for (const [k, v] of optionsList) input.add(new Option(v, k));
    if (large) input.rows = 3;
    if (typeof value === "number") {
      input.type = "number";
      input.min = ["threshold", "score"].includes(key) ? 0 : 1;
      input.max = key === "weight" || weight ? 100 : 5;
      input.step = 1;
    }
    input.value = value;
    return input;
  };
  if (cmd.action === "stakeholder")
    append(
      box,
      "small",
      "相同称谓会更新原有角色，并要求重新核实其异议。请使用匿名代称。",
    );
  if (cmd.action === "challenge")
    append(box, "small", "写下反问及理由。请逐条核对原句能否支撑回应。");
  if (cmd.action === "result")
    append(
      box,
      "small",
      "结果须有新的采购结论依据。赢单请选择我方，取消请选择无。",
    );
  if (cmd.action === "cite")
    append(
      box,
      "small",
      "只使用允许团队查阅的段落。保存摘录、字符位置和段落摘要。",
    );
  if (cmd.action === "archive")
    append(
      box,
      "small",
      "归档后，当前引用和核准结果将失效。确认后才能重新立案。",
    );
  for (const key of fields) {
    if (key === "values") {
      for (const [cid, v] of Object.entries(cmd.values))
        add(cid, s.criteria[cid].name + "（%）", v, null, true);
    } else add(key, labels[key], cmd[key], choices(key, s, ctx, cmd));
  }
  if (controls.kind)
    controls.kind.onchange = () => {
      const provisional = controls.kind.value === "推测";
      controls.ref.required = !provisional;
      controls.ref.selectedIndex = provisional
        ? 0
        : Math.min(1, controls.ref.options.length - 1);
    };
  const error = append(box, "p", "", "str-error");
  error.setAttribute("role", "alert");
  const save = append(box, "button", label, "primary");
  save.type = "submit";
  box.onsubmit = (e) => {
    e.preventDefault();
    const change = structuredClone(cmd);
    for (const [key, input] of Object.entries(controls)) {
      const val =
        input.type === "number" ? input.valueAsNumber : input.value.trim();
      if (cmd.values) change.values[key] = val;
      else change[key] = val;
    }
    if (
      change.values &&
      Object.values(change.values).reduce((a, b) => a + b, 0) !== 100
    )
      error.textContent = "权重合计应为 100%。";
    else if (change.body && !change.body.includes(change.quote))
      error.textContent = "请从原文中完整复制引用片段。";
    else if (change.kind && (change.kind === "推测") === !!change.ref)
      error.textContent = "推测不能关联证据，已核实必须选择证据。";
    else if (
      change.outcome &&
      ((change.outcome === "赢单") !== (change.winner === "own") ||
        (change.outcome === "取消") !== !change.winner)
    )
      error.textContent = "请核对获选方案与实际结果是否相符。";
    else ui.send(label, change);
  };
}
function chart(parent, matrix, s) {
  const out = append(parent, "div", undefined, "str-chart");
  const total = Object.values(matrix.weights).reduce((a, b) => a + b, 0);
  append(
    out,
    "small",
    matrix.complete
      ? "实色为已核分，浅色为未核区间。推测不计分。"
      : "权重合计 " + total + "% · 调整为 100% 后显示分数。",
  );
  for (const row of matrix.rows) {
    const card = append(out, "div", undefined, "str-row");
    const name = append(card, "strong", row.name);
    if (matrix.leader === row.option) append(name, "small", "  ·  已核优势");
    const headline = row.failed.length
      ? "门槛未过"
      : row.gates.length
        ? "门槛待核"
        : row.known === 100
          ? "已核完"
          : "待补依据";
    append(
      card,
      "span",
      matrix.complete
        ? (row.low === row.high ? row.low : row.low + " – " + row.high) + " 分"
        : "未计分",
      "str-number",
    );
    if (matrix.complete) {
      const meter = append(card, "div", undefined, "str-score");
      for (const [kind, v] of [
        ["high", row.high],
        ["low", row.low],
      ]) {
        const p = append(meter, "progress", undefined, "str-" + kind);
        p.max = 100;
        p.value = v;
        p.setAttribute(
          "aria-label",
          row.name + (kind === "high" ? "可能上限" : "已核分数"),
        );
      }
    }
    append(
      card,
      "small",
      headline + (matrix.complete ? " · 已核权重 " + row.known + "%" : ""),
      row.failed.length ? "str-error" : "",
    );
    if (row.items.length) {
      const details = fold(card, "查看评分依据");
      for (const chip of row.items) {
        const rule = s.criteria[chip.criterion];
        append(
          details,
          "p",
          rule.name +
            " · " +
            chip.weight +
            "%" +
            (rule.threshold ? " · 必过 " + rule.threshold + " 分" : ""),
        );
        append(
          details,
          "strong",
          chip.label + "　" + (chip.value ?? chip.estimate ?? "—") + " / 5",
        );
        if (chip.rationale) append(details, "p", chip.rationale);
        if (chip.ref)
          append(
            details,
            "blockquote",
            chip.ref + "　" + s.sources[chip.ref].quote,
          );
      }
    }
  }
}
export function render({ ctx, state: s, examples, result: r }, ui) {
  const names = (id) => ctx.names[id] || id.slice(0, 8);
  const section = (title, copy) => {
    const box = n("section", undefined, "str-section");
    append(box, "h2", title);
    if (copy) append(box, "p", copy);
    ui.mount(box);
    return box;
  };
  const actions = (area, keys, field, key) => {
    for (const item of examples)
      if (keys.includes(item.cmd.action) && (!field || item.cmd[field] === key))
        form(area, item, s, ctx, ui);
  };
  if (!s.phase) {
    const p = section(
      "建立竞标策略",
      "先定位买方如何取舍，再核实我方能证明哪些差异。每份策略仅供内部会审。",
    );
    if (!examples.length)
      append(p, "p", "请由负责人立案，或先取得已核商机的接手权限。");
    actions(p, ["demo", "start", "import_pursuit"]);
    return;
  }
  if (s.phase === "stale") {
    const p = section("策略已停止引用", s.blockers[0]);
    actions(p, ["archive"]);
    return;
  }
  const label = phases[s.phase];
  const lead = section(
    s.title,
    (s.demo ? "合成演练 · " : s.origin + " · ") +
      names(s.owner) +
      " · " +
      label +
      " · 第 " +
      s.round +
      " 版",
  );
  append(lead, "small", "截止 " + s.due + " · 本页不发送客户消息");
  if (s.expired)
    append(
      lead,
      "p",
      "项目已截止且无关联的应标签收记录。原推进意见仅供复盘，不能继续推进。",
    );
  actions(lead, ["bind_bid", "coach", "brief"]);
  if (s.commitments.length) list(fold(lead, "已签收承诺"), s.commitments);
  if (s.intent) {
    append(
      lead,
      "h3",
      s.intent.decision +
        " · " +
        (s.intent.forecast
          ? "区间领先 " + s.options[s.intent.forecast].name
          : "尚无明确领先方案"),
    );
    append(lead, "p", s.intent.summary);
  }
  if (s.review)
    append(lead, "p", names(s.review.by) + " 核准 · " + s.review.note);
  if (s.blockers.length)
    list(fold(lead, "会审前需处理 " + s.blockers.length + " 项"), s.blockers);
  actions(lead, ["submit", "review"]);
  if (r?.brief) {
    ui.download("下载内部简报", "strategy-internal.json", r.brief);
    append(lead, "small", "仅限授权成员保存，引用前请再次核对。");
  }
  const guide = r?.coach || r?.brief?.meeting;
  if (guide) {
    const p = section(
      "演练提纲",
      "不确定的判断先向客户求证。只说明已核准的范围。",
    );
    append(p, "h3", "请先问");
    list(
      p,
      guide.questions.length
        ? guide.questions
        : ["已登记事项已核实，仍请确认近期变动。"],
    );
    append(p, "h3", "请勿承诺");
    list(p, guide.avoid.length ? guide.avoid : ["不扩大已记录的范围。"]);
    if (guide.committed.length) {
      append(p, "h3", "已签收事项");
      list(p, guide.committed);
    }
  }
  const score = section(
    "方案对照",
    "0–5 分按权重折算，区间表示仍可能变化的范围，不能解读为赢单概率。",
  );
  chart(score, s.choices, s);
  actions(score, ["pressure", "scenario", "gap_plan"]);
  if (r?.scenario) {
    append(score, "h3", "替代权重 · 未保存");
    chart(score, r.scenario, s);
  }
  if (r?.pressure) {
    const check = r.pressure;
    append(
      score,
      "p",
      check.rival
        ? "若其他未明项均不利，我方相对 " +
            s.options[check.rival].name +
            " 的分差为 " +
            check.margin +
            " 分。" +
            (check.own_blocked ? "我方门槛尚未通过。" : "")
        : "暂无通过门槛或可继续比较的替代方案。",
    );
    list(
      score,
      check.risks.map(
        (row) =>
          s.criteria[row.criterion].name + " · 最多落后 " + row.loss + " 分",
      ),
    );
  }
  if (r?.gaps)
    list(
      score,
      r.gaps.map(
        (row) => row.reason + " · " + row.weight + "%　" + row.question,
      ),
    );
  const rules = section(
    "买方标准与依据",
    "先录入方案、标准及原句，再对照原话逐项评分。",
  );
  for (const [k, d] of Object.entries(s.criteria))
    append(
      rules,
      "p",
      k +
        " · " +
        d.name +
        "　" +
        d.weight +
        "%" +
        (d.threshold ? " · 必过 " + d.threshold + " 分" : ""),
    );
  for (const [k, d] of Object.entries(s.sources)) {
    const item = fold(rules, k + " · " + d.label);
    if (d.current) {
      append(item, "blockquote", d.quote);
      append(
        item,
        "small",
        "起始字符 " + (d.start + 1) + " · " + d.expires + " 到期",
      );
      append(item, "p", d.hash);
    }
  }
  actions(rules, [
    "competitor",
    "criterion",
    "weights",
    "cite",
    "rate",
    "withdraw_source",
  ]);
  const team = section("决策路径", "按影响力排序。未经核实的关系请先确认。");
  for (const route of s.routes) {
    const item = s.people[route.person];
    append(
      team,
      "strong",
      route.path.map((key) => s.people[key].name).join(" → "),
    );
    append(
      team,
      "p",
      [
        item.role,
        "影响力 " + item.influence + "/5",
        item.attitude,
        route.verified ? item.ref : "需重新核实",
      ].join(" · "),
    );
  }
  actions(team, ["stakeholder", "introduce"]);
  const objections = section(
    "异议攻防",
    "写出依据和不能答应的事项，由另一人提出反问并核验。",
  );
  for (const [id, row] of Object.entries(s.issues)) {
    const panel = fold(objections, id + " · " + row.question, !row.passed);
    append(
      panel,
      "small",
      s.people[row.person].name + " · " + s.criteria[row.criterion].name,
    );
    if (row.reply && !row.reply.invalid) {
      append(panel, "p", row.reply.answer);
      append(
        panel,
        "blockquote",
        row.reply.ref + "　" + s.sources[row.reply.ref].quote,
      );
      append(panel, "p", "边界　" + row.reply.limit);
    }
    if (row.challenge)
      append(
        panel,
        "p",
        names(row.challenge.by) +
          " · " +
          (row.passed ? "通过" : "待重核") +
          " · " +
          row.challenge.note,
      );
    actions(panel, ["reply", "challenge"], "issue", id);
  }
  actions(objections, ["object"]);
  const tasks = section("下一步");
  for (const row of s.tasks) {
    const item = fold(
      tasks,
      row.title +
        " · " +
        (!row.valid
          ? "需改派"
          : row.done
            ? "已回填"
            : row.late
              ? "逾期"
              : "待办"),
      !row.done,
    );
    append(
      item,
      "p",
      names(row.owner) +
        " · " +
        row.due +
        " · " +
        s.criteria[row.criterion].name,
    );
    if (row.result) append(item, "p", row.result);
    if (row.ref)
      append(
        item,
        "small",
        "派工依据 " +
          row.ref +
          (row.receipt ? " · 回执依据 " + row.receipt : ""),
      );
    actions(item, ["complete", "replace_task"], "task", row.id);
  }
  actions(tasks, ["assign"]);
  const result = section("会审与结果");
  if (s.result) {
    const facts = s.result;
    append(
      result,
      "strong",
      facts.outcome + " · " + (s.options[facts.winner]?.name || "未选定"),
    );
    append(result, "p", s.criteria[facts.criterion].name + " · " + facts.cause);
    append(result, "blockquote", facts.proof.label + " · " + facts.proof.quote);
  }
  if (s.lesson) {
    append(result, "h3", "复盘 · " + s.lesson.fit);
    append(result, "p", s.lesson.lesson);
    append(result, "p", "下次　" + s.lesson.instruction);
  }
  for (const old of s.prior) append(result, "p", old.at + " · " + old.reason);
  if (!s.intent)
    append(result, "small", "先提交策略，由另一人独立会审后，再登记实际结果。");
  actions(result, ["result", "retrospect", "reopen", "archive"]);
}
