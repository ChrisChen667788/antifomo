// Public metadata inspection. Portal links are shown as text, never fetched by this console.
function node(type, value, cls) {
  const el = document.createElement(type);
  if (value != null) el.textContent = value;
  if (cls) el.className = cls;
  return el;
}
function group(box, title, open = false) {
  const el = node("details");
  el.open = open;
  el.append(node("summary", title));
  box.append(el);
  return el;
}
function field(box, label, value = "", type = "text") {
  const el = node("label", label);
  const input = node(type === "long" ? "textarea" : "input");
  if (type === "long") input.rows = 3;
  else input.type = type;
  if (type === "checkbox") input.checked = !!value;
  else input.value = value;
  el.append(input);
  box.append(el);
  return input;
}
function button(box, label, fn, main = false) {
  const b = node("button", label, main ? "primary" : "");
  b.type = "button";
  b.onclick = fn;
  box.append(b);
  return b;
}
function explain(box, msg) {
  const n = node("p", msg);
  n.setAttribute("role", "alert");
  box.append(n);
  return n;
}
function status(r) {
  return (
    r.status ||
    (r.valid
      ? "已核准"
      : r.mark
        ? r.mark.accept
          ? "待核准"
          : "已排除"
        : r.ranking.picked
          ? "建议核对"
          : "未入选")
  );
}
function queryEditor(box, cmd, ui) {
  const form = group(box, "修改订阅条件 · 第 " + cmd.version + " 版");
  const p = cmd.profile;
  form.append(
    node(
      "small",
      "主题词用一行一个「词 = 分数」，分数为 1–100。分类匹配加 25 分。排除词优先。",
    ),
  );
  const weights = field(
    form,
    "主题与权重",
    Object.entries(p.topics)
      .map(([word, n]) => word + " = " + n)
      .join("\n"),
    "long",
  );
  const columns = node("div", null, "src-fields");
  form.append(columns);
  const input = {};
  for (const [key, title] of [
    ["cpv", "CPV 前缀 · 2 至 8 位"],
    ["areas", "地区 · GBR、FRA 等，留空不限"],
    ["sources", "渠道 · UK、TED、LAB"],
    ["exclude", "排除关键词"],
  ]) {
    input[key] = field(columns, title, p[key].join(", "));
  }
  const minimum = field(columns, "入选分数", p.minimum, "number");
  const active = field(form, "允许新批次入站", cmd.active, "checkbox");
  const error = explain(form, "");
  button(
    form,
    "保存订阅",
    () => {
      const rules = Object.create(null);
      for (const row of weights.value.split("\n").filter((x) => x.trim())) {
        const pair = row.match(/^(.+?)\s*=\s*(\d{1,3})\s*$/);
        if (!pair || !pair[1].trim() || Object.hasOwn(rules, pair[1].trim())) {
          error.textContent = "请逐行填写不重复的主题词及分数。";
          return;
        }
        rules[pair[1].trim()] = Number(pair[2]);
      }
      const profile = { minimum: minimum.valueAsNumber, topics: rules };
      for (const [key, item] of Object.entries(input))
        profile[key] = item.value
          .split(/[,、，]/)
          .map((x) => x.trim())
          .filter(Boolean);
      ui.send("保存订阅", { ...cmd, profile, active: active.checked });
    },
    true,
  );
}
function packageEditor(box, ui) {
  const detail = group(box, "导入公开公告快照");
  detail.append(
    node(
      "p",
      "选择采集工具导出的 page-*.json，粘贴终端为该页输出的 seal。仅上传经核准的公开摘要，原始材料保留在来源站点。",
    ),
  );
  const file = field(detail, "公开快照", "", "file"),
    pin = field(detail, "独立保存的页面摘要");
  file.accept = ".json";
  const error = explain(detail, "");
  button(
    detail,
    "核对并导入",
    async () => {
      const f = file.files[0];
      if (!f || f.size > 320000 || !/^[0-9a-f]{64}$/.test(pin.value.trim())) {
        error.textContent = "请选择不超过 320,000 字节的页面，填写完整摘要。";
        return;
      }
      try {
        const pack = JSON.parse(await f.text());
        if (!file.isConnected || f !== file.files[0]) return;
        if (pack?.schema !== "af.intake.1" || pack.seal !== pin.value.trim()) {
          error.textContent = "版本或独立摘要不符，请重新获取。";
          return;
        }
        ui.send("核对并导入", {
          action: "intake",
          package: pack,
          pin: pin.value.trim(),
        });
      } catch {
        error.textContent = "快照无法读取，请检查文件编码或格式。";
      }
    },
    true,
  );
}
function quality(box, r, find, ui) {
  const panel = group(box, "抽样与筛选成本", !!(r?.sample || r?.estimated));
  panel.append(
    node(
      "p",
      "按订阅入选和未入选分层抽取未标注项目。估算只看已核对的可跟进公告，不能代表真实节省。",
    ),
  );
  const amount = field(panel, "抽查条数（1–20）", 8, "number");
  button(panel, "分层抽样", () =>
    ui.send("分层抽样", { ...find("sample"), size: amount.valueAsNumber }),
  );
  const base = find("quality");
  const costs = node("div", null, "src-fields");
  panel.append(costs);
  const seconds = field(costs, "逐条复核（秒）", base.review_seconds, "number"),
    skip = field(costs, "未入选快筛（秒）", base.skip_seconds, "number"),
    rate = field(costs, "人工时薪（元）", base.hourly_minor / 100, "number");
  button(panel, "估算复核成本", () =>
    ui.send("估算复核成本", {
      action: "quality",
      review_seconds: seconds.valueAsNumber,
      skip_seconds: skip.valueAsNumber,
      hourly_minor: Math.round(rate.valueAsNumber * 100),
    }),
  );
  if (r?.estimated) {
    const pct = (x) => (x == null ? "样本不足" : (100 * x).toFixed(1) + "%");
    panel.append(
      node(
        "p",
        "已标注 " +
          r.reviewed +
          " · 未标注 " +
          r.unmarked +
          " · 不可交接 " +
          r.blocked,
      ),
      node(
        "p",
        "命中 " +
          r.tp +
          " · 误报 " +
          r.fp +
          " · 漏报 " +
          r.fn +
          " · 正确排除 " +
          r.tn,
      ),
      node("p", "查准率 " + pct(r.precision) + " · 召回率 " + pct(r.recall)),
      node(
        "p",
        "原估时 " +
          r.before_seconds +
          " 秒 · 分层筛选 " +
          r.after_seconds +
          " 秒 · 理论差额 " +
          (r.saving_minor / 100).toFixed(2) +
          " 元",
      ),
    );
  }
}
export function render({ ctx, state: s, result: r, examples }, ui) {
  const admin = ctx.admins.includes(ctx.actor);
  const find = (action, id) =>
    examples.find((x) => x.cmd.action === action && (!id || id === x.cmd.id))
      ?.cmd;
  ui.heading("公告订阅");
  ui.metrics([
    ["批次", s.batches.length],
    ["公告与标包", s.entries.length],
    [
      "入选待核",
      s.entries.filter((x) => x.ranking.picked && !x.status && !x.mark).length,
    ],
    ["已核准", s.entries.filter((x) => x.valid).length],
  ]);
  const box = node("div", null, "src-inbox");
  ui.mount(box);
  if (!s.active) box.append(node("p", "入站已暂停，历史公告仍可查阅。"));
  if (admin) {
    if (find("demo"))
      button(
        box,
        "载入订阅演练",
        () => ui.send("载入订阅演练", find("demo")),
        true,
      );
    queryEditor(box, find("policy"), ui);
    if (s.policy_history?.length) {
      const history = group(box, "订阅历史 · " + s.policy_history.length);
      for (const rev of s.policy_history.slice().reverse()) {
        const p = rev.profile;
        history.append(
          node(
            "p",
            "第 " +
              rev.version +
              " 版 · " +
              (rev.active ? "启用" : "暂停") +
              " · 截至 " +
              rev.until,
          ),
          node(
            "small",
            [
              p.sources.join(" / "),
              p.areas.join(" / ") || "全部地区",
              Object.entries(p.topics)
                .map(([word, pts]) => word + " +" + pts)
                .join("、") || "不限主题",
              "CPV " + (p.cpv.join("、") || "不限"),
              "排除 " + (p.exclude.join("、") || "无"),
              "门槛 " + p.minimum + " 分",
            ].join(" · "),
          ),
        );
      }
    }
    if (s.active) packageEditor(box, ui);
  }
  if (!s.entries.length)
    box.append(
      node(
        "p",
        "暂无公告。由管理员导入获准的英国 Find a Tender 或欧盟 TED 公开元数据。",
      ),
    );
  if (s.batches.length) {
    const batches = group(box, "来源与采集记录 · " + s.batches.length);
    for (const b of s.batches.slice().reverse()) {
      batches.append(
        node(
          "p",
          b.source +
            " 第 " +
            b.page +
            " 页 · 获取 " +
            b.received +
            " 份 · 新增 " +
            b.new +
            " 项 · 修订 " +
            b.revised +
            " 项 · 隔离 " +
            b.bad.length +
            " 份" +
            (b.more ? " · 尚有后续页面" : ""),
        ),
        node("small", "页面原始摘要 " + b.evidence),
      );
      if (b.bad.length)
        batches.append(node("p", "需复核的原始行 " + b.bad.join("、")));
    }
  }
  if (s.handoff) {
    const panel = node("div", null, "src-approved");
    panel.append(
      node(
        "strong",
        (s.handoff.expired ? "截止后仅回查 · " : "当前交接 · ") +
          s.handoff.notice.title,
      ),
    );
    button(panel, "核对交接回执", () =>
      ui.send("核对交接回执", find("replay")),
    );
    if (!s.handoff.expired)
      button(panel, "前往商机资格", () => ui.open("pursuit"), true);
    if (r?.handoff?.stamp === s.handoff.stamp)
      panel.append(node("small", "核准摘要 " + r.handoff.stamp));
    box.append(panel);
  }
  quality(box, r, find, ui);
  if (!s.entries.length) return;
  ui.heading("本批与历史公告");
  const panel = node("div", null, "src-inbox");
  ui.mount(panel);
  const set = new Set(r?.sample || []);
  if (r?.sample)
    panel.append(node("p", "本次抽样 " + set.size + " 项，已在列表置前。"));
  if (r?.trace)
    panel.append(
      node(
        "blockquote",
        "原文字符 " +
          (r.trace.start + 1) +
          " 至 " +
          r.trace.end +
          " · " +
          r.trace.quote,
      ),
      node("small", "快照摘要 " + r.trace.page_hash),
    );
  const search = field(panel, "筛选标题、采购人或编号");
  const list = node("div", null, "src-list");
  panel.append(list);
  const entries = s.entries
    .slice()
    .sort((a, b) => Number(set.has(b.id)) - Number(set.has(a.id)));
  for (const row of entries) {
    const d = row.row;
    const title = (set.has(row.id) ? "抽样 · " : "") + d.title;
    const card = group(
      list,
      title,
      entries.length <= 2 && row.id === entries[0].id,
    );
    const desc = card.firstChild;
    desc.append(
      node(
        "small",
        (d.source === "LAB" ? "合成演练" : d.source) +
          "　" +
          d.number +
          " / " +
          d.lot +
          "　" +
          row.ranking.score +
          " 分　" +
          status(row),
      ),
    );
    card.dataset.filter = [d.title, d.buyer, d.number, d.process, d.lot]
      .join(" ")
      .toLowerCase();
    card.append(
      node(
        "p",
        (d.buyer || "采购人待确认") +
          " · " +
          d.area +
          " · 截止 " +
          (d.due || "待核对"),
      ),
      node("small", row.url),
    );
    const score = Object.entries(row.ranking.topics).map(
      ([w, v]) => w + " +" + v,
    );
    if (row.ranking.categories.length)
      score.push("CPV " + row.ranking.categories.join("、") + " +25");
    card.append(
      node(
        "p",
        "匹配依据　" +
          (score.join(" · ") || "无") +
          (row.ranking.blocked.length
            ? "　排除依据　" + row.ranking.blocked.join("、")
            : ""),
      ),
    );
    const body = field(card, "公开正文摘录 · 选中片段可定位", d.body, "long");
    body.readOnly = true;
    button(card, "核对选中原文", () => {
      const begin = body.selectionStart,
        end = body.selectionEnd;
      const piece = body.value.slice(begin, end);
      const quote = piece.trim() || d.body;
      const offset = piece.trim() ? begin + piece.indexOf(quote) : 0;
      ui.send("核对选中原文", {
        action: "trace",
        id: row.id,
        version: row.version,
        start: [...body.value.slice(0, offset)].length,
        quote,
      });
    });
    const receipts = (target, versions, stamp) => {
      if (stamp)
        target.append(node("small", "历史核准摘要，仅供核对 · " + stamp));
      for (const item of versions || [])
        target.append(
          node("p", "同日冲突 · " + item.number + " · " + item.title),
          node("small", "原页摘要 · " + item.evidence),
          node("small", "版本摘要 · " + item.version),
        );
    };
    if (row.conflicts?.length)
      receipts(
        group(card, "待核对的同日公告 · " + row.conflicts.length),
        row.conflicts,
        row.suspended_stamp,
      );
    if (row.history.length) {
      const history = group(card, "历史版本 · " + row.history.length);
      for (const rev of row.history) {
        history.append(
          node("p", rev.published + " · " + rev.number),
          node("small", rev.evidence),
        );
        receipts(history, rev.conflicts, rev.prior_stamp);
      }
    }
    if (row.mark) card.append(node("p", "标注意见　" + row.mark.note));
    const mark = find("label", row.id),
      accept = find("approve", row.id),
      revoke = find("revoke", row.id),
      select = find("select", row.id);
    const renew = find("renew", row.id);
    if (mark || accept || revoke || renew) {
      if (renew)
        card.append(
          node(
            "small",
            "请先核对原页和摘要。重新核实后需重新标注与核准。" + row.evidence,
          ),
        );
      const note = field(card, "处理依据");
      const send = (label, cmd) => {
        if (!note.value.trim()) {
          note.focus();
          note.setCustomValidity("请填写处理依据");
          note.reportValidity();
          return;
        }
        ui.send(label, { ...cmd, note: note.value.trim() });
      };
      note.oninput = () => note.setCustomValidity("");
      if (renew)
        button(card, "重新核实来源", () => send("重新核实来源", renew));
      if (mark) {
        button(card, "标为有效", () =>
          send("标为有效", { ...mark, accept: true }),
        );
        button(card, "标为无效", () =>
          send("标为无效", { ...mark, accept: false }),
        );
      }
      if (accept)
        button(card, "核准转交", () => send("核准转交", accept), true);
      if (revoke) button(card, "撤销转交", () => send("撤销转交", revoke));
    }
    if (select && row.id !== s.handoff?.id)
      button(card, "选为当前交接", () => ui.send("选为当前交接", select));
  }
  search.oninput = (e) => {
    e.stopPropagation();
    for (const child of list.children)
      child.hidden = !child.dataset.filter.includes(
        search.value.trim().toLowerCase(),
      );
  };
  const recent = group(panel, "近期处理记录");
  for (const entry of s.recent.slice().reverse()) {
    const title = s.entries.find((x) => x.id === entry.key)?.row.title;
    recent.append(
      node(
        "p",
        entry.when.slice(0, 10) +
          " · " +
          title +
          " · " +
          {
            approve: "核准",
            label: "标注",
            revoke: "撤销",
            renew: "重新核实来源",
            select: "变更交接",
          }[entry.action] +
          " · " +
          (entry.note || ctx.names[entry.user] || "项目成员") +
          (entry.stamp ? " · " + entry.stamp.slice(0, 12) : ""),
      ),
    );
  }
}
