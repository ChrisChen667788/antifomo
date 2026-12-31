const issues = {
  missing: "缺少译文",
  placeholder: "占位符不一致",
  unknown_key: "多出的键",
};
const blockers = {
  date: "请由草稿提交人确认原始日期采用的地区格式。",
  language_pack: "先修复语言包的问题，再交给另一人复核。",
  recipient: "当前地区、语言与收件人没有匹配的对外条目。",
  placeholder: "对外条目仍有未替换的占位符。",
};
const fields = [
  ["form.recipient", "收件代号"],
  ["form.language", "目标语言（zh、en 或 de）"],
  ["form.date_text", "来源日期（ISO 或斜线格式）"],
  ["form.deadline", "采购截止（含时区）"],
  ["form.lead_days", "提前营业日数"],
  ["form.customer", "采购地与工作日历"],
  ["form.delivery", "交付地与工作日历"],
  ["form.currency", "原币代码"],
  ["form.money", "金额（保留尾数）"],
  ["form.source", "原文键值"],
  ["form.translations", "译文键值"],
  ["form.terms", "采购术语与适用范围"],
  ["form.lines", "交接条目（含收件范围）"],
  ["form.questions", "多语同题试卷"],
];
const pct = (n) => (n == null ? "无目标题" : (n * 100).toFixed(1) + "%");
export function render({ state: s, ctx, examples, result: r }, u) {
  function action(name, inputs) {
    for (const { cmd, label } of examples.filter(
      (e) => e.cmd.action === name,
    )) {
      if (inputs) u.form(label, cmd, inputs);
      else u.action(label, cmd);
    }
  }
  u.heading("交接前检查");
  if (!s.form) {
    u.note(
      "先加载一份新加坡采购、国内交付的演练草稿。请确认 05/06 的实际含义，再让另一位空间负责人复核。",
    );
    action("prepare", fields);
    return;
  }
  const { check: c, form: f } = s;
  const schedule = c.schedule;
  u.metrics([
    ["采购地 / 交付地", f.customer.region + " / " + f.delivery.region],
    ["内部截止", schedule.internal_due_date],
    [
      "语言包",
      c.pack.ready
        ? "校验通过"
        : Object.keys(c.pack.issues).length + " 处待修复",
    ],
    ["收件范围", f.recipient + " · " + c.selected.length + " 条"],
  ]);
  if (!s.current) u.note("项目或授权已变化。请先核对全部字段，再提交新草稿。");
  u.note(
    "原文日期 " +
      f.date_text +
      "　" +
      (c.date.confirmation_needed
        ? "待确认"
        : c.date.date + (s.confirmed ? "（" + s.confirmed + "）" : "")),
  );
  if (c.date.confirmation_needed)
    u.note("日/月 → " + c.date.options.DMY + "　月/日 → " + c.date.options.MDY);
  c.blocked.forEach((k) => u.note(blockers[k]));
  action("confirm_date");
  if (!c.pack.ready)
    u.table(
      ["原文键", "问题"],
      Object.entries(c.pack.issues).map(([k, v]) => [k, issues[v]]),
    );
  u.note("编辑后需要重新确认日期、复核译文及登记收件授权。");
  action("prepare", fields);

  u.heading("地区工作日");
  u.note(
    "按采购地时间 " +
      schedule.deadline_local +
      " 回推 " +
      f.lead_days +
      " 个营业日。双方可用日只比较日历日期。",
  );
  u.table(
    ["日历", "可用日"],
    [
      ["采购方", schedule.customer_open.join("、") || "无"],
      ["交付方", schedule.delivery_open.join("、") || "无"],
      ["共同日期", schedule.shared_dates.join("、") || "无"],
    ],
  );
  u.note(
    "原币金额 " +
      f.money +
      " " +
      f.currency +
      "，保留 " +
      c.amounts.en.scale +
      " 位小数。切换语言不换算。",
  );
  u.table(
    ["语言", "显示金额"],
    Object.entries(c.amounts).map(([l, a]) => [l, a.display]),
  );

  u.heading("双语术语与独立复核");
  u.note(
    s.approved
      ? "本版已核准。语言包用于本项目，不替换系统词典。"
      : "待独立复核。由项目编辑提交后，另一位空间负责人核对原文、译名和收件范围。",
  );
  u.table(
    ["键", "原文", "本版译文"],
    Object.entries(f.source).map(([k, v]) => [
      k,
      v,
      f.translations[k] ?? "缺译",
    ]),
  );
  const prior = s.published?.terms || [];
  const terms = f.terms.map((t) => [
    t.original,
    prior.find(
      (p) =>
        p.id === t.id &&
        p.original === t.original &&
        p.language === t.language &&
        p.region === t.region,
    )?.translation || "—",
    t.translation,
    t.aliases.join("、"),
    t.source_class + " / " + t.scope,
  ]);
  u.table(["原文", "上次核准", "当前译名", "同义词", "来源与适用范围"], terms);
  u.table(
    ["条目", "当前项目拟交接内容"],
    f.lines
      .filter((l) => c.selected.includes(l.id))
      .map((l) => [l.id, l.content]),
  );
  action("publish");
  if (s.approved) {
    u.download("保存已复核语言包", "region-language.json", {
      language: f.language,
      region: f.customer.region,
      source: f.source,
      translations: f.translations,
      terms: f.terms,
      revision: s.stamp,
    });
    action("lookup", [["term", "原文、核准译名或同义词"]]);
    action("benchmark");
  }
  if (r?.matches) {
    u.note(
      r.ambiguous
        ? "存在多义匹配，请按来源与范围判断。"
        : r.matches.length
          ? "找到唯一匹配。"
          : "未匹配当前地区的核准词条。",
    );
    const hints = r.matches.length ? [] : r.suggestions || [];
    if (hints.length)
      u.note(
        "以下为近义提示。若本项目采用该说法，请将它加入同义词，交由另一位同事核准。",
      );
    if (r.matches.length || hints.length)
      u.table(
        ["原文", "译名", "来源", "适用范围"],
        (r.matches.length ? r.matches : hints).map((t) => [
          t.original,
          t.translation,
          t.source_class,
          t.scope,
        ]),
      );
  }
  if (r?.test) {
    u.note(
      "同一组 " +
        r.questions +
        " 题。首位召回仅统计有目标题，错误率统计全部题。",
    );
    u.table(
      ["语言", "目标题", "首位召回", "错误率", "错题"],
      Object.entries(r.test).map(([lang, t]) => [
        lang,
        t.targets,
        pct(t.recall_at_1),
        pct(t.error_rate),
        t.runs
          .filter((x) => x.wrong)
          .map((x) => x.question)
          .join("、") || "无",
      ]),
    );
  }
  u.heading("Word 样张与收件授权");
  u.note(
    "内部样张仅供验证版式。核准交接文件按当前项目、采购地区、语言和收件人筛选。文件保存在本机，不会发送。",
  );
  u.note(
    s.permitted
      ? "已登记 " + f.recipient + " 的收件授权，有效至 " + s.until
      : "当前没有有效收件授权。",
  );
  action("proof");
  action("grant", [
    ["evidence", "授权凭据 SHA-256（只填 64 位小写十六进制摘要）"],
    ["until", "授权截止（含时区，最多 30 天）"],
  ]);
  action("revoke");
  action("handover");
  if (r?.docx) {
    u.note(
      "已检查文件结构，模板字体 " +
        r.proof.font +
        "，共 " +
        r.proof.numbering.length +
        " 项。请在目标软件复核实际字体与分页。",
    );
    u.binary(
      r.internal ? "保存 Word 样张" : "保存交接文件",
      r.internal ? "regional-proof.docx" : "regional-handover.docx",
      r.docx,
    );
  }
  if (s.journal?.length) {
    u.heading("最近复核记录");
    u.table(
      ["提交", "复核", "时间", "修订摘要"],
      s.journal.map((e) => [
        ctx.names[e.author] || "原提交人",
        ctx.names[e.reviewer] || "原复核人",
        e.at,
        e.stamp.slice(0, 10),
      ]),
    );
  }
}
