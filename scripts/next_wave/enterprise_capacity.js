// All strings, including receipt codes, pass through the shell's text-only helpers.
const labels = {
  labour: "人力",
  travel: "差旅",
  outsourcing: "外包",
  original: "原合同",
  signed: "已签变更",
  with_pending: "含待签变更",
  pending: "待核",
  declined: "未采用",
  commercial: "商务",
  delivery: "交付",
  service: "服务",
  acceptance: "交付验收",
  incident: "服务故障",
  feedback: "使用反馈",
  positive: "已确认",
  negative: "未通过",
  open: "待解决",
  scale: "规模",
  seniority: "资历",
  job: "岗位",
  work: "任务",
};
const lookup = (key) => (Object.hasOwn(labels, key) ? labels[key] : key);
const num = (n) => (n == null ? "—" : n.toLocaleString("zh-CN"));
const who = (ctx, key) => (key === ctx.actor ? "我" : key || "待指派");
const clock = (s) => (s ? s.slice(0, 16).replace("T", " ") : "—");
const span = (row) =>
  row ? clock(row.start) + " 至 " + clock(row.end) : "暂无可用时段";
const calendarFields = [
  ["calendar.people", "人员、技能、班次与占用上限"],
  ["calendar.bookings", "已承诺时间与外部忙时"],
  ["calendar.requests", "待接单的支援需求"],
  ["calendar.stages", "交付任务与前置条件"],
];
const id = ["id", "记录编号"];
const receipt = ["receipt", "回执代号"];
const role = ["role", "岗位 · service / delivery / commercial"];
const work = [
  id,
  ["skill", "所需技能代号"],
  ["share", "人员占比（%）"],
  ["minutes", "连续时长（分钟）"],
  ["earliest", "最早开始时间"],
  ["due", "最晚完成时间"],
];
const forms = {
  replay_radar: [["rates", "每条筛选秒数、每小时人力及每条采集成本（分）"]],
  compare_period: [
    ["window", "同期等规模样本、成本和独立凭据。演练请保留 synthetic"],
  ],
  attest_period: [["receipt", "独立复核凭据 SHA-256"]],
  request: [
    ...work,
    ["respond_by", "响应期限"],
    ["escalation_owner", "超时负责人 ID"],
  ],
  busy: [
    id,
    ["project", "本项目 ID 或外部匿名编号 busy-数字"],
    ["start", "开始时间"],
    ["end", "结束时间"],
    ["share", "占用比例（%）"],
  ],
  stage: [
    ...work,
    ["baseline", "原负责人 ID"],
    ["proposed", "候选负责人 ID"],
    ["after", "前置里程碑编号列表"],
  ],

  open: [
    ["original_minor", "合同原额（最小单位）"],
    ["currency", "币种"],
    ["expires", "到期日"],
    ["zone", "日期时区"],
    ["day_minutes", "每人日分钟数"],
    ...calendarFields,
    ["rates", "时薪与缺测假设"],
  ],
  calendar: calendarFields,
  release: [["id", "取消后将任务重新开放给符合条件的人员。填写预约编号确认"]],
  propose: [
    ["change.id", "变更编号"],
    ["change.revenue_delta_minor", "收入变化"],
    ["change.cost_delta_minor", "成本变化"],
  ],
  attest: [id, ["outcome", "已签填 signed，未采用填 declined"], receipt],
  assign: [role, ["owner", "负责人 ID"]],
  complete: [role, receipt],
  register: [
    ["pair", "配对代号"],
    ["native", "原流程样本 · 禁填耗时"],
    ["local", "本地辅助样本 · 禁填耗时"],
  ],
  verify: [["id", "填写已核对来源的依据编号"]],
  nominate: [["id", "开放的反馈依据编号"]],
  withdraw: [["id", "撤回后相关提名将失效，续费事项需复核。填写依据编号确认"]],
  observe: [id, ["seconds", "任务耗时（秒）"]],
  sensitivity: [
    ["hourly_low_minor", "时薪下限"],
    ["hourly_high_minor", "时薪上限"],
    ["missing_upper_seconds", "缺测时间上限（秒）"],
  ],
};
function controls(ui, view, ...actions) {
  for (const { cmd, label } of view.examples) {
    if (!actions.includes(cmd.action)) continue;
    let fields = forms[cmd.action];
    if (cmd.action === "expense") {
      fields = [
        ["line.id", "费用代号"],
        ["line.incurred", "发生日"],
        ...(cmd.line.category === "labour"
          ? [
              ["line.minutes", "本人投入分钟数"],
              ["line.day_rate_minor", "日费率"],
            ]
          : [["line.fixed_minor", "发生金额"]]),
      ];
    } else if (cmd.action === "signal") {
      fields = [
        ["signal.id", "已获授权的依据代号"],
        ["signal.observed_at", "发生时间，精确到分钟，含时区"],
        ["signal.outcome", "状态 · positive / negative / open"],
      ];
      if (cmd.signal.gap) fields.push(["signal.gap", "业务缺口代号"]);
    }
    if (fields) ui.form(label, cmd, fields);
    else ui.action(label, cmd);
  }
}
function schedule(ui, view) {
  const { state: s, ctx } = view;
  const r = s.report;
  const stages = r.delivery_assuming_support_holds;
  ui.note(
    "排班采用 UTC。跨项目只导入脱敏忙时，日历变更后请重新核验。成员本人接单才占用时段。",
  );
  controls(ui, view, "refresh");
  if (r.support.length)
    ui.table(
      ["支援需求", "匹配人员", "建议时段", "超时升级给"],
      r.support.map((row) => [
        row.request,
        row.proposal ? who(ctx, row.proposal.person) : "无人匹配",
        span(row.proposal),
        Object.hasOwn(s.alerts, row.request)
          ? who(ctx, s.alerts[row.request].owner)
          : "未超时",
      ]),
    );
  if (Object.keys(s.accepted).length)
    ui.table(
      ["已接需求", "成员", "预约时段"],
      Object.entries(s.accepted).map(([key, v]) => [
        key,
        who(ctx, v.by),
        span(v.slot),
      ]),
    );
  controls(ui, view, "accept", "release");
  if (r.conflicts.length)
    ui.table(
      ["冲突人员", "重叠时段", "关联预约", "超额"],
      r.conflicts.map((row) => [
        who(ctx, row.person),
        span(row),
        row.bookings.join("、"),
        row.over_pct + " 个百分点",
      ]),
    );
  if (stages.milestones.length) {
    const spanMinutes = stages.from_as_of_minutes[ctx.project];
    const end = (slot) =>
      slot ? who(ctx, slot.person) + " · " + clock(slot.end) : "未排定";
    ui.note(
      "假设支援时段全部保留，距完工的基线时长为 " +
        num(spanMinutes.baseline) +
        " 分钟，调整后为 " +
        num(spanMinutes.proposed) +
        " 分钟。",
    );
    ui.table(
      ["里程碑", "原负责人及完成时间", "调整后", "相差分钟"],
      stages.milestones.map((row) => [
        row.id,
        end(row.before),
        end(row.after),
        num(row.delta_minutes) + (row.late ? " · 逾期" : ""),
      ]),
    );
  }
  controls(ui, view, "request", "busy", "stage", "calendar");
}
function costs(ui, view, p) {
  ui.heading("履约成本与变更");
  ui.note(
    "金额均按 " +
      view.state.currency +
      " 最小单位记录。以 " +
      view.state.day_minutes +
      " 分钟计一人日。复核变更须由另一人核对外部签署依据。",
  );
  if (p.cost_lines.length)
    ui.table(
      ["费用代号", "月份", "类别", "发生金额"],
      p.cost_lines.map((row) => [
        row.id,
        row.period,
        lookup(row.category),
        num(row.amount_minor),
      ]),
    );
  ui.table(
    ["测算口径", "收入", "成本", "毛利", "毛利率"],
    Object.entries(p.margin_scenarios).map(([k, v]) => [
      lookup(k),
      num(v.contract_minor),
      num(v.cost_minor),
      num(v.gross_minor),
      v.gross_pct == null ? "—" : v.gross_pct + "%",
    ]),
  );
  if (view.state.job.changes.length)
    ui.table(
      ["变更", "状态", "收入变化", "成本变化"],
      view.state.job.changes.map((row) => [
        row.id,
        lookup(row.status),
        num(row.revenue_delta_minor),
        num(row.cost_delta_minor),
      ]),
    );
  controls(ui, view, "expense", "propose", "attest");
}
function renewal(ui, view, p) {
  const { state: s, ctx } = view;
  ui.heading("客户健康与续费");
  ui.note(
    "仅登记已获授权的代号，核验人与提交人须为不同账号。新依据确认或撤回后，续费事项需要复核。",
  );
  ui.table(
    ["依据", "已复核记录", "等待另一人复核"],
    Object.entries(p.health).map(([k, rows]) => [
      lookup(k),
      rows.map((x) => x.id + " · " + lookup(x.outcome)).join("、") || "暂无",
      s.job.evidence
        .filter((x) => !x.verified && x.kind === k)
        .map((x) => x.id)
        .join("、") || "—",
    ]),
  );
  controls(ui, view, "signal", "verify", "withdraw");
  ui.table(
    ["续费分工", "负责人", "期限", "进度"],
    p.renewal.map((x) => [
      lookup(x.role),
      who(ctx, x.owner),
      x.due,
      s.done[x.role]
        ? "已登记 · " + s.done[x.role].receipt
        : x.past_due
          ? "已逾期"
          : "待办",
    ]),
  );
  controls(ui, view, "assign", "complete");
  if (p.expansion_candidates.length) {
    ui.table(
      ["业务缺口", "客户依据", "增购建议"],
      p.expansion_candidates.map((x) => [
        x.gap,
        x.basis,
        Object.hasOwn(s.nominations, x.basis)
          ? "已提名，待人工判断"
          : "可列入复核",
      ]),
    );
    controls(ui, view, "nominate");
  } else
    ui.note(
      "暂无符合条件的增购建议。需确认验收通过、合同有效、无未结故障，并有已核实的开放需求。",
    );
}
function study(ui, view) {
  const base = view.state.report.labour_scenarios;
  const changed =
    view.result && Object.hasOwn(view.result, "including_missing");
  const trial = changed ? view.result : base;
  ui.heading("组织工时对照");
  ui.note(
    "按项目规模、人员资历、岗位与任务配对。净值是估计节省的人力价值扣除工具增量成本，不能用作实际回款。",
  );
  if (trial.pairs.length)
    ui.table(
      ["配对", "原流程 / 本地辅助", "节约秒数", "工具增量"],
      trial.pairs.map((row) => [
        row.pair,
        row.native + " / " + row.local,
        num(row.seconds_saved),
        num(row.incremental_minor),
      ]),
    );
  if (trial.excluded.length)
    ui.table(
      ["排除配对", "未匹配条件"],
      trial.excluded.map((row) => [
        row.pair,
        row.fields?.map(lookup).join("、") || "缺少一侧记录",
      ]),
    );
  const measures = [
    ["基准 · 完整记录", base.complete_only],
    ["基准 · 含缺测", base.including_missing],
  ];
  if (changed)
    measures.push(
      ["试算 · 完整记录", trial.complete_only],
      ["试算 · 含缺测", trial.including_missing],
    );
  if (trial.pairs.length)
    ui.table(
      ["工时价值口径", "配对数", "净值下界", "净值上界"],
      measures.map(([key, c]) => [
        key,
        num(c?.matched),
        num(c?.net_bounds_minor[0]),
        num(c?.net_bounds_minor[1]),
      ]),
    );
  if (changed)
    ui.note(
      "本次试算的缺测上限为 " +
        num(trial.assumed_missing_seconds[1]) +
        " 秒，未改动原记录。",
    );
  controls(ui, view, "register", "observe", "sensitivity");
}
export function render(view, ui) {
  const { state: s } = view;
  ui.heading("资源与履约");
  if (!s.report) {
    ui.note(
      "每个项目只能初始化一次。演练请选择专用项目，正式录入前请清空示例内容并填写获授权的脱敏代号。",
    );
    controls(ui, view, "demo", "open");
    return;
  }
  const p = s.report.projects[0];
  ui.note(
    (s.kind === "synthetic" ? "合成演练" : "脱敏计划") +
      " · 核验于 " +
      clock(s.report.as_of) +
      " UTC · 查看的是上次核验结果。",
  );
  ui.metrics([
    ["待接单", num(s.report.support.length)],
    ["超时升级", num(Object.keys(s.alerts).length)],
    ["资源冲突", num(s.report.conflicts.length)],
    ["待完续费", num(p.renewal.length - Object.keys(s.done).length)],
  ]);
  schedule(ui, view);
  costs(ui, view, p);
  renewal(ui, view, p);
  study(ui, view);
  if (!view.examples.some((item) => item.cmd.action === "compare_period"))
    return;
  ui.heading("线索成本与经营对照");
  ui.note(
    "公告历史重放与项目回款分别计算。收入须扣除退款和直接成本，金额单位为人民币分。",
  );
  if (view.result?.historical) {
    const h = view.result.all;
    ui.table(
      ["筛选方式", "入选", "确认有效", "误报", "漏报", "估算成本（元）"],
      [
        ["首轮", h.first],
        ["含补检", h.first_and_rescue],
        ["优先队列", h.priority],
      ].map(([label, d]) => [
        label,
        d.selected,
        d.tp,
        d.fp,
        d.fn,
        d.estimated_cny,
      ]),
    );
    ui.note(
      "历史样本 " +
        h.first.total +
        " 条，暂不计入判断 " +
        h.first.excluded +
        " 条。工时与采集成本来自输入假设。",
    );
  }
  const period = s.value_observation;
  if (period) {
    const t = period.summary;
    ui.note(
      period.period +
        " · " +
        (period.population === "synthetic" ? "合成情境" : "申报材料") +
        " · " +
        (!period.current
          ? "项目或权限已变化"
          : period.reviewed
            ? "已由另一人核对"
            : "待独立复核"),
    );
    const percent = (v) => (v === null ? "暂不计算" : v + "%");
    ui.table(
      [
        "分组",
        "核实有效率",
        "待判",
        "新增前总成本（分）",
        "扣除直接成本后贡献（分）",
      ],
      [
        ["对照", t.baseline],
        ["试点", t.pilot],
      ].map(([label, d]) => [
        label,
        percent(d.precision_pct),
        d.unjudged,
        d.cost_fen,
        d.contribution_fen,
      ]),
    );
    ui.metrics([
      ["增量净收益（分）", t.net_fen],
      ["试算回报率", percent(t.scenario_pct)],
      ["人工核对口径", percent(t.organizational_roi)],
    ]);
    ui.note(
      "缺少判定或增量成本不为正时暂不计算回报率。合成项目不能计为真实组织收益。",
    );
  }
  controls(ui, view, "replay_radar", "compare_period", "attest_period");
}
