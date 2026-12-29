/** Project-local review. The host renders everything with textContent. */
const risks = {
  missing: "缺失",
  multi_overwrite: "多值可能被覆盖",
  type_change: "类型变化",
};
const directions = {
  inbound: "CRM → 项目",
  outbound: "项目 → CRM",
  conflict: "两端冲突",
};
const statuses = {
  preview: "待另一人复核",
  reviewed: "已复核",
  aligned: "一致",
  resolve: "需协商",
  quarantined: "已隔离",
  stale: "版本已变更",
};
const receiptStatus = {
  query_original: "先查原请求",
  settled: "已核对生效回执",
  reapprove_new_revision: "原请求被拒，更新版本后重新审批",
  unknown: "未查到结果",
  mismatch: "与原请求不符",
  unverified_file: "仅文件核对，尚未验真",
};
const money = (value) =>
  Object.entries(value)
    .map(([unit, n]) => unit + " " + n)
    .join("、") || "—";
const fields = (row) => row.stage ?? row.currency + " " + row.amount;

export function render(view, ui) {
  const { state: s, examples, ctx } = view;
  const commands = (name, list) => {
    for (const { label, cmd } of examples.filter(
      (e) => e.cmd.action === name,
    )) {
      const controls = list.filter(([k]) =>
        Object.hasOwn(cmd, k.split(".")[0]),
      );
      if (controls.length) ui.form(label, cmd, controls);
      else ui.action(label, cmd);
    }
  };
  const changes = s.sync?.latest ?? [];
  const master = s.directory?.masters ?? {};
  const proposals = Object.entries(s.proposals ?? {});
  ui.metrics([
    ["客户主档", Object.keys(master).length],
    ["疑似重复组", s.directory?.possible_duplicates?.length ?? 0],
    ["已隔离", changes.filter((d) => d.action === "delete").length],
    ["待协商", proposals.filter(([, p]) => p.state === "resolve").length],
  ]);
  ui.heading("只读范围与字段差异");
  ui.note(
    "用脱敏材料替换演练值。此处只保存项目核对记录，不会写回 CRM。首次预检将绑定该项目的来源。",
  );
  if (s.scope) {
    const source =
      s.scope.environment === "sandbox" ? "人工文件" : "本地只读镜像";
    ui.note([source, s.scope.system, ...s.profile.permissions].join(" · "));
    const issues = s.profile.samples.flatMap((r) =>
      r.issues.map((i) => [
        r.row,
        i.field,
        i.expected,
        i.observed,
        risks[i.risk],
      ]),
    );
    if (issues.length)
      ui.table(["样本", "字段", "预期", "实际", "风险"], issues);
    else ui.note("抽样字段符合声明的类型。");
  }
  commands("inspect", [
    ["system", "系统代号"],
    ["profile", "预期字段、只读权限和脱敏样本"],
  ]);
  if (!s.scope) return;

  ui.heading("客户主档与独立合同");
  const rows = Object.entries(master).flatMap(([id, aliases]) =>
    aliases.map((link) => [
      id,
      link.path.join(" → "),
      link.aliases.join("、"),
      link.parent ?? "—",
      link.contracts.join("、") || "—",
      money(link.paid),
    ]),
  );
  if (rows.length)
    ui.table(
      ["主档", "外部编号路径", "现名及旧称", "上级", "合同", "历史到账"],
      rows,
    );
  if (s.directory?.possible_duplicates.length) {
    ui.note(
      "疑似重复组　" +
        s.directory.possible_duplicates.map((g) => g.join(" / ")).join("；"),
    );
    ui.note(
      "independent 保持独立，request_merge 仅登记合并建议。收到明确的上游合并记录后再归入同一主档。",
    );
  }
  if (s.decisions?.length)
    ui.table(
      ["编号", "决定", "对应修订", "时间"],
      s.decisions
        .slice(-8)
        .map((d) => [
          d.accounts.join(" / "),
          d.decision === "independent" ? "保留独立" : "申请合并",
          d.revisions.join(" / "),
          d.at,
        ]),
    );
  commands("map", [["accounts", "授权客户、别名和合同列表"]]);
  commands("dedupe", [
    ["a", "客户编号"],
    ["b", "对照编号"],
    ["decision", "核对决定"],
  ]);

  ui.heading("增量同步与删除隔离");
  ui.note(
    "下一游标　" +
      (s.sync?.cursor ?? "start") +
      "。删除会阻止后续提案，原签发编号保留。",
  );
  if (changes.length)
    ui.table(
      ["商机", "客户", "标包", "修订", "状态", "已签材料"],
      changes.map((d) => [
        d.external_id,
        d.account_ref,
        d.lot_id,
        d.external_revision,
        d.action === "delete" ? "已隔离" : "可核对",
        s.sync.issued[d.external_id]?.join?.("、") || "—",
      ]),
    );
  commands("pull", [
    ["cursor", "本页游标"],
    ["after", "下一游标"],
    ["changes", "本次商机变化"],
    ["issued", "已签发材料编号"],
  ]);

  ui.heading("双边责任与变更复核");
  ui.note(
    "仅管理员可分配责任人。两位责任人都须拥有该项目的编辑权限。双方修改同一字段时先协商，再比较新版本。",
  );
  const owners = Object.entries(s.owners ?? {});
  if (owners.length)
    ui.table(
      ["主档", "项目责任人", "CRM 责任人"],
      owners.map(([key, pair]) => [key, pair.local, pair.remote]),
    );
  if (ctx.editors.length < 2) ui.note("当前项目还需要另一位编辑参与复核。");
  commands("owners", [
    ["account_ref", "客户编号"],
    ["local", "项目责任人 ID"],
    ["remote", "CRM 责任人 ID"],
  ]);
  if (proposals.length) {
    ui.table(
      ["商机", "外部修订", "状态", "提交人", "复核人"],
      proposals.map(([key, p]) => [
        key,
        p.external_revision,
        statuses[p.state],
        p.author,
        p.reviewer ?? "—",
      ]),
    );
    const diffs = proposals.flatMap(([key, p]) =>
      p.diffs.map((d) => [
        key,
        directions[d.direction],
        fields(d.before),
        fields(d.local),
        fields(d.remote),
      ]),
    );
    if (diffs.length) ui.table(["商机", "方向", "基准", "项目", "CRM"], diffs);
  }
  for (const { cmd } of examples.filter((e) => e.cmd.action === "confirm")) {
    ui.action("确认差异 · " + cmd.external_id, cmd);
  }
  commands("propose", [
    ["baseline", "上次一致记录"],
    ["local", "项目副本"],
    ["remote", "CRM 副本"],
    ["local_revision", "项目副本修订"],
    ["external_revision", "CRM 修订"],
  ]);

  ui.heading("销售管道差异账");
  if (s.balance) {
    const b = s.balance;
    ui.note("上次快照　" + b.at + "。同步新数据后请重新核对。");
    ui.table(
      [
        "阶段",
        "币种",
        "项目笔数",
        "项目金额",
        "CRM 笔数",
        "CRM 金额",
        "项目减 CRM",
      ],
      b.stages.map((r) => [
        r.stage,
        r.currency,
        r.local.count,
        r.local.amount,
        r.remote.count,
        r.remote.amount,
        r.delta_local_minus_remote,
      ]),
    );
    ui.note(
      "仅项目有　" +
        (b.only_local.join("、") || "无") +
        "　仅 CRM 有　" +
        (b.only_remote.join("、") || "无"),
    );
    if (b.mismatch.length)
      ui.table(
        ["两端均有的商机", "差异字段"],
        b.mismatch.map((d) => [d.external_id, d.fields.join("、")]),
      );
  }
  commands("balance", [
    ["local", "项目管道"],
    ["remote", "CRM 导出管道"],
  ]);

  ui.heading("回执丢失先查原请求");
  ui.note(
    "按工单原请求号核验。人工文件仅供核对，未查到回执、结果不符或来源未验证时均禁止自动重试。",
  );
  const tickets = Object.entries(s.receipts ?? {});
  if (tickets.length)
    ui.table(
      ["请求号", "工单", "回执", "核对结果"],
      tickets.map(([id, r]) => [
        id,
        r.request.external_id,
        r.receipt_id ?? "—",
        receiptStatus[r.action],
      ]),
    );
  commands("lookup", [
    ["request_id", "原请求号"],
    ["receipt", "人工取得的脱敏回执"],
  ]);
  commands("lost", [["request", "原始请求信息"]]);
}
