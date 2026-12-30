// Only text nodes for untrusted extracts. No third-party requests or persistent storage.
const roles = ["通用", "销售", "售前", "交付", "服务"];
function node(type, text, cls) {
  const n = document.createElement(type);
  if (text != null) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
function field(parent, title, value = "", type = "text", choices) {
  const label = node("label", title);
  const input = node(
    choices ? "select" : type === "long" ? "textarea" : "input",
  );
  if (choices)
    for (const choice of choices) input.append(new Option(choice, choice));
  else if (type !== "long") input.type = type;
  if (type === "checkbox") input.checked = !!value;
  else input.value = value ?? "";
  if (type === "long") input.rows = 3;
  label.append(input);
  parent.append(label);
  return input;
}
function action(parent, title, fn, primary = false) {
  const b = node("button", title, primary ? "primary" : "");
  b.type = "button";
  b.onclick = fn;
  parent.append(b);
  return b;
}
function fold(p, title, open = false) {
  const d = node("details");
  d.open = open;
  d.append(node("summary", title));
  p.append(d);
  return d;
}
function stack(p, cls = "lib-fields") {
  const d = node("div", null, cls);
  p.append(d);
  return d;
}
function extract(p, d) {
  p.append(
    node("strong", d.title),
    node("small", [d.topic, d.role, d.sector, d.stance].join(" / ")),
    node("blockquote", d.quote),
    node("p", d.advice),
  );
}
function edit(box, entry, ui) {
  const { label, cmd } = entry,
    d = cmd.data || cmd;
  const p = fold(box, label);
  const fields = stack(p);
  const inputs = {};
  if (cmd.data) {
    inputs.title = field(fields, "标题", d.title);
    inputs.topic = field(fields, "适用事项", d.topic);
    inputs.stance = field(fields, "执行条件", d.stance, "text", [
      "允许",
      "禁止",
      "提示",
    ]);
  }
  inputs.role = field(fields, "适用岗位", d.role, "text", roles);
  inputs.sector = field(fields, "行业", d.sector);
  inputs.days = field(fields, "有效天数（1–365）", d.days, "number");
  if (cmd.data) {
    inputs.source = field(p, "来源正文 · 仅限获准摘录的内容", d.source, "long");
    inputs.quote = field(p, "逐字引文", d.quote, "long");
  }
  inputs.advice = field(p, "使用建议", d.advice, "long");
  inputs.share = field(
    p,
    "允许同时有权的项目借鉴已核引文",
    d.share,
    "checkbox",
  );
  const msg = node("small");
  msg.setAttribute("role", "alert");
  p.append(msg);
  action(
    p,
    label,
    () => {
      const data = {};
      for (const [key, f] of Object.entries(inputs))
        data[key] =
          f.type === "checkbox"
            ? f.checked
            : f.type === "number"
              ? f.valueAsNumber
              : f.value.trim();
      if (cmd.data) {
        const i = data.source.indexOf(data.quote);
        if (!data.quote || i < 0) {
          msg.textContent = "找不到完全一致的引文，请从正文复制。";
          inputs.quote.focus();
          return;
        }
        data.start = [...data.source.slice(0, i)].length;
      }
      ui.send(label, cmd.data ? { ...cmd, data } : { ...cmd, ...data });
    },
    true,
  );
}
export function render({ state: s, ctx, examples, result: r }, ui) {
  const admin = ctx.admins.includes(ctx.actor);
  const card = (title, copy) => {
    const p = node("section", null, "lib-panel");
    p.append(node("h2", title));
    if (copy) p.append(node("p", copy));
    ui.mount(p);
    return p;
  };
  const send = (label, cmd) => ui.send(label, cmd);
  const find = (name, key) =>
    examples.find((x) => x.cmd.action === name && (!key || x.cmd.key === key));
  const search = card(
    "查找项目经验",
    s.cards.length +
      " 条可用 · " +
      s.queue.length +
      " 条需复核 · " +
      s.sources.length +
      " 个借鉴项目",
  );
  const defaults = r?.request || find("find_cards").cmd;
  const row = stack(search, "lib-search");
  const query = field(row, "遇到了什么问题？", defaults.query);
  const role = field(row, "岗位", defaults.role, "text", roles);
  const sector = field(row, "行业（选填）", defaults.sector);
  const criteria = () => ({
    query: query.value.trim(),
    sector: sector.value.trim(),
    role: role.value,
    limit: 6,
  });
  const lookup = () =>
    send("检索经验", { action: "find_cards", ...criteria() });
  action(row, "检索经验", lookup, true);
  query.onkeydown = (e) => {
    if (e.key === "Enter" && !e.isComposing) lookup();
  };
  search.append(
    node("small", "用双引号限定原话，用 - 排除词语。例如 “复验” -退款。"),
  );
  const extra = fold(
    search,
    "限定引用与可选排序",
    !!r?.citations || !!r?.route,
  );
  const pair = stack(extra);
  const budget = field(
    pair,
    "请求上限（字节）",
    defaults.budget ?? 8192,
    "number",
  );
  const reserve = field(
    pair,
    "预留输出（字节）",
    defaults.reserve ?? 2048,
    "number",
  );
  const pack = () => ({
    ...criteria(),
    budget: budget.valueAsNumber,
    reserve: reserve.valueAsNumber,
  });
  action(extra, "准备引用包", () =>
    send("准备引用包", { action: "pack_cards", ...pack() }),
  );
  if (r?.citations) {
    extra.append(
      node(
        "p",
        r.citations.length +
          " 条 · " +
          r.bytes +
          " 字节 · 跳过 " +
          r.omitted.length +
          " 条",
      ),
    );
    if (r.available) {
      const checks = [];
      for (const item of r.citations) {
        if (s.explicit_selection)
          checks.push([
            field(extra, "允许本地排序 · " + item.key, false, "checkbox"),
            item.key,
          ]);
        else extra.append(node("small", item.key));
        extra.append(node("blockquote", item.quote));
      }
      extra.append(
        node(
          "small",
          !s.ranker
            ? "未配置本地模型，沿用规则或手工排序。"
            : s.explicit_selection
              ? "只在本机处理你的问题及勾选的 1–6 条原文。结果须人工复核。"
              : "已配置本地排序。只向受信函数传递这个引用包。",
        ),
      );
      const selected = () =>
        checks.filter(([x]) => x.checked).map(([, key]) => key);
      const rank = action(extra, "核对本地排序", () =>
        send("核对本地排序", {
          ...(s.explicit_selection
            ? { action: "order_selected", keys: selected() }
            : { action: "local_rank" }),
          ...pack(),
          stamp: r.stamp,
        }),
      );
      if (s.explicit_selection) {
        rank.disabled = true;
        for (const input of [query, role, sector, budget, reserve]) {
          input.addEventListener("input", () => {
            rank.disabled = true;
            for (const [box] of checks) {
              box.checked = false;
              box.disabled = true;
            }
            rank.textContent = "条件已改，请重新准备引用包";
          });
        }
        for (const [box] of checks) {
          box.disabled = !s.ranker;
          box.onchange = () => {
            rank.disabled =
              !s.ranker || !selected().length || selected().length > 6;
          };
        }
      }
      const selection = field(
        extra,
        "候选次序 · 仅接受包内编号，每行一个",
        r.citations.map((x) => x.key).join("\n"),
        "long",
      );
      action(extra, "复核候选", () =>
        send("复核候选", {
          action: "rank_cards",
          ...pack(),
          selection: {
            stamp: r.stamp,
            selection: selection.value.trim().split(/\s+/),
          },
        }),
      );
      ui.download("保存引用包", "reviewed-extracts.json", {
        stamp: r.stamp,
        citations: r.citations,
      });
    }
  }
  if (r?.route)
    extra.append(
      node(
        "p",
        (r.route === "review" ? "仅供人工复核" : "使用本地顺序") +
          " · " +
          r.items.map((x) => x.key).join(" → "),
      ),
    );
  if (r?.route) {
    const reasons = {
      cooldown: "冷却中",
      timeout: "本地排序超时",
      queue_timeout: "排队超时",
      queue_full: "队列已满",
      not_configured: "未配置本地排序",
      unavailable: "暂时不可用",
      invalid: "候选未通过复核",
      no_evidence: "没有可用依据",
    };
    if (r.reason)
      extra.append(node("small", reasons[r.reason] ?? "请人工核对"));
    for (const [i, item] of r.items.entries())
      extra.append(node("blockquote", i + 1 + "　" + item.quote));
  }
  if (r?.evidence) {
    const check = fold(search, "已核引文 · " + r.evidence.origin, true);
    extract(check, r.evidence);
    check.append(
      node(
        "small",
        "起始字符 " +
          (r.evidence.start + 1) +
          " · 原文摘要 " +
          r.evidence.reference,
      ),
    );
  }
  if (r?.abstained)
    search.append(
      node(
        "p",
        r.hits.length
          ? "结论存在冲突，请人工核实适用范围。"
          : "没有匹配的已核依据，试试换一个关键词。",
        "lib-alert",
      ),
    );
  if (r?.opposing?.length) {
    const against = fold(
      search,
      "未进入搜索结果的相反依据 · " + r.opposing.length + " 条",
      true,
    );
    for (const card of s.cards.filter((x) => r.opposing.includes(x.key))) {
      const area = stack(against, "lib-extract");
      extract(area, card);
      area.append(
        node(
          "small",
          "第 " + card.version + " 版 · " + card.expires.slice(0, 10) + " 到期",
        ),
      );
      action(area, "回查相反依据", () =>
        send("回查相反依据", {
          action: "resolve_card",
          key: card.key,
          stamp: card.stamp,
        }),
      );
    }
  }
  for (const item of r?.hits ?? s.cards) {
    const article = stack(search, "lib-extract");
    extract(article, item);
    article.append(
      node(
        "small",
        (item.shared ? "借鉴项目 " + item.origin : "本项目") +
          " · 第 " +
          item.version +
          " 版 · " +
          item.expires.slice(0, 10) +
          " 到期",
      ),
    );
    if (item.reason)
      article.append(
        node(
          "small",
          "命中依据　" +
            ([...item.reason.topics, ...item.reason.terms].join("、") ||
              "原话匹配"),
        ),
      );
    const id = { key: item.key, stamp: item.stamp };
    action(article, "回查引文", () =>
      send("回查引文", { action: "resolve_card", ...id }),
    );
    if (item.conflict)
      article.append(
        node("p", "同一事项存在相反结论，暂停引用。", "lib-alert"),
      );
    else {
      const box = fold(article, "用于下一步");
      const step = field(box, "我的下一步");
      action(box, "记录行动", () =>
        send("记录行动", {
          action: "use_card",
          ...id,
          instruction: step.value.trim(),
        }),
      );
    }
    if (
      !item.shared &&
      s.pipeline.find((x) => x.key === item.key)?.can_withdraw
    ) {
      const box = fold(article, "停止引用");
      const reason = field(box, "撤回原因");
      action(box, "撤回经验", () =>
        send("撤回经验", {
          action: "withdraw_card",
          ...id,
          reason: reason.value.trim(),
        }),
      );
    }
  }
  const desk = card(
    "编写与复核",
    "候选稿只在本项目内复核。提交后由另一位有权限的同事决定是否采用。",
  );
  for (const name of ["adopt", "excerpt"])
    if (find(name)) edit(desk, find(name), ui);
  for (const item of s.pipeline) {
    const pending = s.queue.find((q) => q.key === item.key);
    const label =
      (item.preview?.title ??
        s.cards.find((x) => x.key === item.key)?.title ??
        "历史条目 " + item.key.slice(0, 6)) +
      " · " +
      (pending?.reasons.join("、") || "已发布");
    const panel = fold(desk, label, item.can_check);
    if (item.preview) {
      extract(panel, item.preview);
      panel.append(
        node("small", item.preview.share ? "可跨项目借鉴" : "限本项目"),
      );
      fold(panel, "对照原文").append(node("blockquote", item.preview.source));
    }
    if (item.note) panel.append(node("p", item.note));
    if (item.can_check) {
      const note = field(panel, "复核意见");
      for (const name of ["publish_card", "return_card"]) {
        const { cmd, label } = find(name, item.key);
        action(
          panel,
          label,
          () => send(label, { ...cmd, note: note.value.trim() }),
          name === "publish_card",
        );
      }
    }
    if (find("revise", item.key)) edit(panel, find("revise", item.key), ui);
  }
  if (s.usage.length) {
    const feedback = card("我的采纳记录");
    for (const u of s.usage) {
      const box = fold(
        feedback,
        u.current ? u.instruction : "依据失效 · 已停止引用",
      );
      if (!u.current) continue;
      if (u.helpful !== null) {
        box.append(
          node("p", (u.helpful ? "有帮助" : "不适用") + " · " + u.outcome),
        );
        continue;
      }
      const outcome = field(box, "具体结果"),
        proof = field(box, "结果凭据摘要（SHA-256）");
      for (const [label, helpful] of [
        ["有帮助", true],
        ["不适用", false],
      ])
        action(box, label, () =>
          send(label, {
            action: "outcome",
            id: u.id,
            helpful,
            outcome: outcome.value.trim(),
            proof: proof.value.trim(),
          }),
        );
    }
  }
  const tools = card("来源与质量");
  const link = fold(tools, "借鉴其他项目 · 最多 3 个");
  for (const source of s.sources) {
    link.append(
      node(
        "p",
        source.available
          ? source.id + " · 可核对"
          : "来源不可用 · " + source.link.slice(0, 6),
      ),
    );
    if (admin)
      action(link, "停止借鉴", () =>
        send("停止借鉴", { action: "disconnect_source", project: source.link }),
      );
  }
  if (admin) {
    const ref = field(link, "同空间、同地区商机编号");
    action(link, "连接来源", () =>
      send("连接来源", { action: "connect_source", project: ref.value.trim() }),
    );
  }
  action(tools, "对照检索效果", () =>
    send("对照检索效果", { action: "compare_search" }),
  );
  if (r?.synthetic) {
    tools.append(
      node(
        "p",
        "固定合成题 · " +
          r.positives +
          " 题有依据，" +
          (r.rows.length - r.positives) +
          " 题应拒答。",
      ),
    );
    for (const [label, x] of [
      ["字面匹配", r.literal],
      ["组合检索", r.combined],
    ])
      tools.append(
        node(
          "p",
          label +
            "　命中 " +
            x.hits +
            " · 错用 " +
            x.incorrect +
            " · 未答 " +
            x.abstained,
        ),
      );
  }
  const audit = fold(tools, "本地推理实验核对", !!r?.metrics);
  audit.append(
    node(
      "p",
      "只选本工具导出的隔离实验回执。校验时提交至本工作区服务，记录时仅保留指标和摘要。",
    ),
  );
  const file = field(audit, "实验回执 JSON", "", "file");
  const pin = field(audit, "独立留存的 SHA-256");
  const warn = node("small");
  warn.setAttribute("role", "alert");
  audit.append(warn);
  for (const [label, key] of [
    ["核对回执", "check_fifo"],
    ["保存核对结果", "record_check"],
  ]) {
    if (!admin && key === "record_check") continue;
    action(audit, label, async () => {
      const data = file.files[0];
      if (
        !data ||
        data.size > 380000 ||
        !/^[a-f0-9]{64}$/.test(pin.value.trim())
      ) {
        warn.textContent = "请检查回执大小和独立摘要。";
        return;
      }
      try {
        const raw = await data.text();
        if (file.files[0] === data && file.isConnected)
          send(label, { action: key, raw, pin: pin.value.trim() });
      } catch {
        warn.textContent = "无法读取回执。";
      }
    });
  }
  const report = r?.metrics ? r : s.last_check;
  if (report)
    audit.append(
      node(
        "p",
        report.status +
          " · " +
          report.metrics.attempts +
          " 次请求　" +
          report.reasons.join("、"),
      ),
    );

  for (const [key, name] of [
    ["short", "短输入"],
    ["long", "长输入"],
  ]) {
    const group = report?.metrics?.groups?.[key];
    if (group)
      audit.append(
        node(
          "p",
          name +
            " · 有效 " +
            group.valid +
            "/" +
            group.attempted +
            " · 模型命中 " +
            group.exact +
            " · 规则命中 " +
            group.native_exact +
            " · 排队 P95 " +
            group.wait_p95_ms +
            " ms · 处理 P95 " +
            group.service_p95_ms +
            " ms",
        ),
      );
  }
}
