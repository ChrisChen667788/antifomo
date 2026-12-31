// Only project data and text nodes. No remote previews, redirects, automatic sends or storage.
const roleNames = { business: "业务", technical: "技术", procurement: "采购" };
const stanceNames = { support: "支持", open: "待确认", opposed: "反对" };
const aspects = {
  need: "需求与验收",
  authority: "决策权限",
  budget: "预算与费用",
  timing: "投标与交付时限",
  access: "准入及资质",
};
const verdict = { met: "已核实", pending: "待澄清", failed: "不满足" };
const promises = {
  none: "无额外承诺",
  within: "范围内且有依据",
  outside: "超出标准范围",
  unknown: "边界待查",
};
const labels = {
  industry: "行业不符",
  area: "地区不符",
  required: "缺必要词",
  excluded: "命中排除词",
  score: "低于门槛",
  roles: "缺决策角色",
  opposition: "分歧待解决",
  followup: "缺跟进结果",
  clarification: "资格条件待澄清",
  commitment: "承诺越界或待查",
  deadline: "已过截止",
};
const clock = (s) => (s ? s.replace("T", " ").replace(/\.\d+/, "") : "—");
const node = (tag, txt, cls) => {
  const x = document.createElement(tag);
  if (txt != null) x.textContent = txt;
  if (cls) x.className = cls;
  return x;
};
const phase = (r) =>
  r.withdrawn
    ? "已撤回"
    : r.window.expired
      ? "已过期"
      : !r.trusted
        ? "来源失效"
        : r.label === "pending"
          ? "待独立复核"
          : !r.eligible
            ? "未入选"
            : !r.assigned
              ? "待指派"
              : r.work.job.needs_reassignment
                ? "待管理员改派"
                : r.work.job.returned
                  ? "已退回"
                  : r.window.late
                    ? "认领逾期"
                    : !r.work.job.accepted
                      ? "待认领"
                      : r.work.release
                        ? "已交应标"
                        : r.work.review
                          ? "待交接"
                          : r.work.request
                            ? "资格复核中"
                            : "跟进中";

// Use native typed controls for member, outcome and evidence fields instead of editable raw IDs.
function editor(ui, ex, fields) {
  const box = node("details", null, "pursuit-editor"),
    form = node("form");
  const handlers = [];
  for (const [path, title, choices] of fields) {
    const bits = path.split("."),
      key = bits.pop();
    const parent = (d) => bits.reduce((obj, k) => obj[k], d);
    const source = parent(ex.cmd)[key];
    const wrap = node("label", title);
    const options = typeof choices === "object" ? choices : null;
    const input = node(
      options ? "select" : choices === "long" ? "textarea" : "input",
    );
    if (options)
      for (const [id, txt] of Object.entries(options)) {
        const opt = node("option", txt);
        opt.value = id;
        input.append(opt);
      }
    if (choices === "long") input.rows = 4;
    input.value = String(source ?? "");
    input.required = true;
    input.autocomplete = "off";
    input.spellcheck = false;
    if (path === "anchor" && ex.cmd.action === "commitment")
      input.required = false;
    wrap.append(input);
    form.append(wrap);
    handlers.push((d) => {
      const v = input.value.trim();
      parent(d)[key] =
        typeof source === "boolean"
          ? v === "true"
          : typeof source === "number"
            ? Number(v)
            : v;
    });
  }
  form.append(node("button", ex.label, "primary"));
  form.onsubmit = (e) => {
    e.preventDefault();
    const c = structuredClone(ex.cmd);
    handlers.forEach((f) => f(c));
    if (c.action === "commitment" && c.status !== "within") c.anchor = null;
    ui.send(ex.label, c);
  };
  box.append(node("summary", ex.label), form);
  ui.mount(box);
}

function evidence(ui, r, citation) {
  const quote = node("div", null, "pursuit-source");
  const body = node("textarea");
  body.readOnly = true;
  body.rows = 6;
  body.value = r.data.body;
  body.setAttribute("aria-label", "公告原文，可选择需要引用的片段");
  quote.append(body);
  if (citation) {
    const pick = node("button", "把选中文字存为引文"),
      status = node("p");
    status.setAttribute("role", "status");
    pick.type = "button";
    pick.onclick = () => {
      const a = body.selectionStart,
        b = body.selectionEnd;
      const excerpt = body.value.slice(a, b);
      const start = Array.from(body.value.slice(0, a)).length;
      const end = start + Array.from(excerpt).length;
      if (!excerpt.trim() || end - start > 1500) {
        status.textContent = "请在原文中选择 1 到 1500 个字符。";
        return;
      }
      const prior = Object.values(r.anchors).find(
        (x) => x.start === start && x.end === end,
      );
      if (prior) {
        status.textContent = "该区间已有引文 " + prior.key + "，可以直接使用。";
        return;
      }
      let i = 1;
      while (Object.hasOwn(r.anchors, "A" + i)) i++;
      const key = "A" + i;
      ui.send("保存引文 " + key, {
        ...citation.cmd,
        spans: [{ start, end, key, text: excerpt }],
      });
    };
    quote.append(pick, status);
  }
  ui.mount(quote);
  if (citation)
    ui.form(citation.label, citation.cmd, [
      ["spans", "引文数组。默认按段落生成，区间从 0 起，右端不含。"],
    ]);
  if (Object.keys(r.anchors).length)
    ui.table(
      ["引文", "字符区间", "已校原文"],
      Object.values(r.anchors).map((a) => [
        a.key,
        a.start + "–" + a.end,
        a.text,
      ]),
    );
}
function board(ui, rows, active, menu, names) {
  const panel = node("div", null, "pursuit-list");
  const field = node("input");
  field.type = "search";
  field.placeholder = "筛选标题、采购方、项目编号或标包";
  field.setAttribute("aria-label", field.placeholder);
  field.autocomplete = "off";
  const count = node("small");
  count.setAttribute("role", "status");
  const list = node("div", null, "pursuit-rows");
  const nodes = rows.map((r) => {
    const b = node("button");
    b.type = "button";
    const owner = r.assigned ? names[r.work.job.person.user] : "—";
    const e = menu.find((x) => x.cmd.action === "open" && x.cmd.id === r.id);
    if (e) b.onclick = () => ui.send(e.label, e.cmd);
    else b.setAttribute("aria-current", "true");
    b.append(
      node("span", r.data.tender + " / " + r.data.lot),
      node("strong", r.data.title),
      node("span", r.data.buyer),
      node("span", r.score.points + " 分 · " + phase(r)),
      node("span", owner),
    );
    list.append(b);
    return b;
  });
  field.oninput = () => {
    const q = field.value.trim().toLowerCase();
    for (const b of nodes) b.hidden = !b.textContent.toLowerCase().includes(q);
    count.textContent =
      nodes.filter((b) => !b.hidden).length +
      " / " +
      rows.length +
      " 个标包，筛选不改变当前选择。";
  };
  field.oninput();
  panel.append(field, count, list);
  ui.mount(panel);
  ui.note(
    "当前标包　" +
      active.data.tender +
      " / " +
      active.data.lot +
      " · " +
      active.data.title,
  );
}
export function render({ ctx, state: s, result: r, examples: menu }, ui) {
  const rows = s.rows || [],
    can = (a) => menu.find((e) => e.cmd.action === a);
  const by = (action) => menu.filter((e) => e.cmd.action === action);
  function show(a, fields, typed = false) {
    for (const e of by(a)) {
      if (!fields) ui.action(e.label, e.cmd);
      else if (typed) editor(ui, e, fields);
      else ui.form(e.label, e.cmd, fields);
    }
  }
  const editors = Object.fromEntries(
    ctx.editors.map((id) => [id, ctx.names[id] + " · " + id.slice(0, 8)]),
  );
  const owners = Object.fromEntries(
    Object.entries(editors).filter(([id]) =>
      ctx.admins.some((admin) => admin !== id),
    ),
  );
  const yesNo = { true: "是", false: "否" };
  ui.heading("商机跟进");
  if (s.offer) {
    const { buyer, host, title, tender, lot, due, prior } = s.offer;
    ui.heading(prior ? "订阅公告有更新" : "待转入的采购公告");
    ui.note(
      [title, tender + " / " + lot, buyer, host, "截止 " + due].join(" · "),
    );
    ui.note(
      prior
        ? "确认后归档原跟进记录并清空旧分派与引文，请重新核实。"
        : "确认后登记来源和采购人，转入公告。商机资格仍须单独复核。",
    );
    show("accept_source");
  }
  if (!rows.length) {
    ui.note(
      "先核准公告来源和采购方别名，再导入脱敏快照。管理员也可以从两份标包演练开始。这里只核对本地资料，不访问链接。",
    );
    show("demo");
  } else {
    ui.metrics([
      ["公告批次", s.batches],
      ["标包", rows.length],
      ["可跟进", rows.filter((x) => x.eligible).length],
      [
        "逾期或待改派",
        rows.filter(
          (x) =>
            (x.window.late || x.work.job?.needs_reassignment) &&
            x.eligible &&
            x.assigned,
        ).length,
      ],
    ]);
    if (s.demo) ui.note("含合成演练数据。核对结论须由项目人员确认。");
    const row = rows.find((x) => x.id === s.active);
    board(ui, rows, row, menu, ctx.names);
    const { data: d, score, work: w, brief } = row;
    const refs = Object.fromEntries(
      Object.values(row.anchors).map((a) => [
        a.key,
        a.key + " · " + a.text.slice(0, 34),
      ]),
    );
    ui.heading("来源与命中依据");
    if (row.source_link)
      ui.note(
        row.trusted
          ? "已关联采购订阅 · " + row.source_link.stamp.slice(0, 12)
          : "采购订阅授权已失效，请核对撤销或更正记录。",
      );
    ui.note(
      "第 " +
        row.version +
        " 版 · " +
        d.industry +
        " · " +
        d.area +
        " · " +
        row.copies.length +
        " 个转载 · " +
        (row.trusted ? "主机在核准范围" : "来源未通过") +
        "。",
    );
    ui.note("公告原址　" + d.url);
    ui.note("发布时间　" + clock(d.published) + "　截止　" + clock(d.due));
    if (row.withdrawn) ui.note("已撤回 · " + row.withdrawn.reason);
    if (row.copies.length)
      ui.table(
        ["转载地址", "发布时间", "版本依据"],
        row.copies.map((x) => [
          x.url,
          clock(x.published),
          x.revision === row.stamp ? "本版" : "历史版",
        ]),
      );
    if (row.changed.length)
      ui.note(
        "较前版变更　" + row.changed.join("、") + "。原引文和旧资格不沿用。",
      );
    if (!row.assigned && w.job)
      ui.note("项目、授权或规则变化，原责任关系仅供追溯，请重新指派。");
    ui.action(can("window").label, can("window").cmd);
    for (const e of by("window"))
      if (e.cmd.zone !== "Asia/Shanghai")
        editor(ui, e, [["zone", "时区名称，如 America/New_York"]]);
    if (r?.local)
      ui.note(
        r.zone +
          "　" +
          clock(r.local) +
          "　" +
          (r.expired
            ? "已过期"
            : "剩余 " +
              Math.floor(r.seconds / 3600) +
              " 小时 " +
              Math.floor((r.seconds % 3600) / 60) +
              " 分"),
      );
    ui.note(
      "规则得分 " +
        score.points +
        " / 门槛 " +
        score.minimum +
        "　" +
        (score.blocked.map((k) => labels[k]).join("、") || "通过筛选") +
        "。",
    );
    if (score.missing.length) ui.note("缺少　" + score.missing.join("、"));
    if (score.excluded.length) ui.note("排除词　" + score.excluded.join("、"));
    ui.table(
      ["词项", "命中位置", "计入分值"],
      score.reasons.map((x) => [
        x.word,
        x.field === "title" ? "标题" : x.field ? "正文" : "未命中",
        x.field ? x.points : 0,
      ]),
    );
    show("explain");
    if (r?.score)
      ui.download("保存评分明细", "pursuit-score.json", {
        id: row.id,
        version: row.version,
        stamp: row.stamp,
        explanation: r.score,
      });
    evidence(ui, row, can("cite"));
    if (row.last_label)
      ui.note(
        "筛选复核　" +
          row.last_label.reason +
          " · " +
          (row.label === "pending"
            ? "待独立复核"
            : row.label
              ? "判为有效"
              : "判为无效"),
      );
    show(
      "report",
      [
        ["anchor", "原文依据", refs],
        ["valid", "该标包值得跟进", yesNo],
        ["reason", "异议原因", "long"],
      ],
      true,
    );
    show(
      "verify",
      [
        ["valid", "复核结论为有效线索", yesNo],
        ["reason", "独立判断依据", "long"],
      ],
      true,
    );
    ui.heading("跟进人员与行动");
    ui.note("当前阶段　" + phase(row));
    if (w.job) {
      ui.note(
        "主责　" +
          (ctx.names[w.job.person.user] || "原成员") +
          "　认领限时　" +
          clock(w.job.by),
      );
      if (w.job.returned) ui.note("退回原因　" + w.job.explanation);
      if (w.job.needs_reassignment)
        ui.note(
          "已于 " +
            clock(w.job.escalated) +
            " 升级，等待管理员重新指派销售。管理员保留独立复审职责，不代为申请。",
        );
      else if (w.job.escalated)
        ui.note("已于 " + clock(w.job.escalated) + " 升级给后备人。");
    }
    show(
      "assign",
      [
        ["owner", "销售负责人", owners],
        ["backup", "后备负责人。唯一管理员只能处理改派", editors],
        ["by", "认领截止（含时区）"],
        ["reason", "指派原因。改派会封存本次跟进"],
      ],
      true,
    );
    show("accept");
    show("decline", [["reason", "退回原因"]], true);
    show("escalate");
    if (w.visits?.length)
      ui.table(
        ["序号", "行动", "截止", "结果"],
        w.visits.map((v, i) => [
          i + 1,
          v.task,
          clock(v.due),
          v.outcome || (brief.overdue.includes(i + 1) ? "逾期待办" : "待办"),
        ]),
      );
    show(
      "plan",
      [
        ["task", "跟进动作"],
        ["due", "完成时限（含时区）"],
      ],
      true,
    );
    show(
      "complete",
      [
        ["number", "待办序号"],
        ["outcome", "本次沟通结论", "long"],
        ["anchor", "原文依据", refs],
      ],
      true,
    );
    ui.heading("客户决策与首访");
    show("brief");
    const questions = r?.brief?.questions || brief.questions;
    if (questions.length)
      ui.table(
        ["待核条件", "访谈问题"],
        questions.map((q) => [aspects[q.key], q.question]),
      );
    if (!questions.length)
      ui.note("五项均已澄清，请核对回答、引文和承诺边界。");
    if (w.roles)
      ui.table(
        ["角色", "机构", "态度", "解决依据"],
        Object.entries(w.roles).map(([k, t]) => [
          roleNames[k],
          t.group + " · " + t.anchor,
          stanceNames[t.stance],
          t.resolution ? t.resolution + " · " + t.resolved_with : "—",
        ]),
      );
    if (can("roles")) {
      const controls = [];
      for (const k of Object.keys(can("roles").cmd.roles)) {
        controls.push(
          ["roles." + k + ".group", roleNames[k] + " · 负责部门"],
          ["roles." + k + ".stance", roleNames[k] + " · 当前态度", stanceNames],
          ["roles." + k + ".anchor", roleNames[k] + " · 来源", refs],
        );
      }
      show("roles", controls, true);
    }
    show(
      "resolve",
      [
        ["anchor", "选择新的依据", refs],
        ["resolution", "分歧解决经过", "long"],
      ],
      true,
    );
    if (w.answers)
      ui.table(
        ["项目", "状态", "澄清结果", "来源"],
        Object.entries(w.answers).map(([k, x]) => [
          aspects[k],
          verdict[x.result],
          x.answer,
          x.anchor,
        ]),
      );
    const clarify = can("clarify");
    if (clarify) {
      ui.note("可分次登记。每次只保存当前一项，其他待核问题保留在首访提纲。");
      for (const [key, title] of Object.entries(aspects)) {
        const part = {
          label: (w.answers?.[key] ? "更新澄清 · " : "登记澄清 · ") + title,
          cmd: { ...clarify.cmd, answers: { [key]: clarify.cmd.answers[key] } },
        };
        editor(ui, part, [
          ["answers." + key + ".answer", title + " · 回答", "long"],
          ["answers." + key + ".result", title + " · 结论", verdict],
          ["answers." + key + ".anchor", title + " · 引文", refs],
        ]);
      }
      if (
        s.demo &&
        !w.answers &&
        Object.values(clarify.cmd.answers).every(
          (x) => x.answer && x.result === "met",
        )
      )
        ui.action("演练 · 载入五项示例回执", clarify.cmd);
    }
    if (w.promise)
      ui.note(promises[w.promise.status] + " · " + w.promise.description);
    show(
      "commitment",
      [
        ["status", "承诺边界", promises],
        ["description", "核对说明"],
        ["anchor", "范围内承诺必须选择引文", { "": "未引用", ...refs }],
      ],
      true,
    );
    ui.heading("应标资格复审");
    if (brief.blocks.length)
      ui.note("待处理　" + brief.blocks.map((k) => labels[k]).join("、"));
    if (w.past?.length) ui.note("最近一次退回　" + w.past.at(-1).review.reason);
    if (w.request) ui.note("申请理由　" + w.request.why);
    if (w.review) ui.note("独立复审依据　" + w.review.reason);
    show("qualify", [["rationale", "为何建议进入应标？", "long"]], true);
    show("review", [["reason", "复审意见与依据", "long"]], true);
    show("handoff");
    show(
      "recall",
      [
        [
          "reason",
          "收回原因。将封存跟进并停止当前交接，不会撤回原公告。",
          "long",
        ],
      ],
      true,
    );
    if (s.handoff)
      ui.note(
        "当前交接　" +
          s.handoff.title +
          " · " +
          (s.handoff.expired ? "已到期，仅供追溯" : "已进入应标准备") +
          " · " +
          s.handoff.stamp.slice(0, 12),
      );
    ui.heading("公告修订记录");
    ui.note("原文摘要　" + row.body_hash);
    show("archive", [["version", "查看修订序号"]], true);
    if (r?.archive) {
      const older = r.archive.data;
      ui.table(
        ["字段", "所选版本", "当前"],
        Object.keys(d)
          .filter((k) => d[k] !== older[k])
          .map((k) => [k, older[k], d[k]]),
      );
      ui.note(older.body);
      ui.download("保存本次历史核对", "pursuit-history.json", r);
    }
    show("amend", [
      [
        "notice",
        row.trusted
          ? "新公告，须保留采购主体、项目号和标包号"
          : "重核原公告，保留原发布日期和原文",
      ],
      ["reason", row.trusted ? "更正事项和来源说明" : "来源重核依据"],
    ]);
    show(
      "withdraw",
      [
        ["reason", "撤回原因"],
        ["reference", "撤回凭据 SHA-256"],
      ],
      true,
    );
  }
  ui.heading("来源、采购方与筛选规则");
  if (Object.keys(s.sources || {}).length)
    ui.table(
      ["主机", "状态", "授权次序"],
      Object.entries(s.sources).map(([host, v]) => [
        host,
        v.enabled && v.live ? "已核准" : "未启用",
        v.epoch,
      ]),
    );
  show(
    "source",
    [
      ["host", "核准的 HTTPS 主机名"],
      ["enabled", "允许使用", yesNo],
      ["evidence", "线下确认凭据 SHA-256"],
    ],
    true,
  );
  if (Object.keys(s.buyers || {}).length)
    ui.table(
      ["主体代码", "名称与别名"],
      Object.entries(s.buyers).map(([code, names]) => [
        code,
        names.join(" / "),
      ]),
    );
  show("buyer", [
    ["code", "采购主体代码"],
    ["name", "规范名称"],
    ["aliases", "全部别名（数组）"],
  ]);
  show("ingest", [
    ["batch", "批次代码"],
    ["rows", "逐条快照（JSON 数组），请替换演练内容"],
  ]);
  show("subscription", [
    ["industries", "目标行业（数组，为空时不限）"],
    ["areas", "交付地区（数组，为空时不限）"],
  ]);
  show("keywords", [
    ["must", "必须全部包含的词"],
    ["weights", "加分词和分值"],
    ["exclude", "一票排除词"],
    ["minimum", "得分门槛"],
  ]);
  show("quality", [
    ["candidate", "待对照的筛选规则"],
    ["seconds", "每条人工复核秒数"],
    ["rate_fen", "每小时人工成本（分）"],
    ["cost_fen", "批次采集成本（分）"],
  ]);
  if (r?.cohort) {
    ui.note("仅统计有独立结论且仍有效的标包。人工成本来自输入假设。");
    ui.table(
      ["规则", "真阳性", "误报", "漏报", "真阴性", "预计复核分钟"],
      [
        ["现行", r.before],
        ["候选", r.after],
      ].map(([key, v]) => [key, v.tp, v.fp, v.fn, v.tn, v.review_minutes]),
    );
    ui.download("保存同批对照", "pursuit-comparison.json", r);
  }
}
