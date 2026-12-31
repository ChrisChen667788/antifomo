import { render as fieldcheck } from "./fieldcheck.js";
import { render as calibration } from "./calibration.js";
import { render as practicum } from "./practicum.js";
import { render as sourcing } from "./sourcing.js";
import { render as success } from "./success.js";
import { render as strategy } from "./strategy.js";
import { render as actions } from "./actions.js";
import { render as pursuit } from "./pursuit.js";
import { render as response } from "./response.js";
import { render as fulfil } from "./fulfil.js";
import { render as library } from "./library.js";
import { render as region } from "./region.js";
import { render as desk } from "./desk.js";
import { render as coach } from "./coach.js";
import { render as crm } from "./crm.js";
import { render as commerce } from "./commerce.js";
import { render as capacity } from "./capacity.js";

import { render as mutual } from "./mutual.js";
import { render as pilot } from "./pilot.js";
import { render as rollout } from "./rollout.js";
import { render as outlook } from "./outlook.js";
import { render as scope } from "./scope.js";
import { render as estimate } from "./estimate.js";
import { render as signoff } from "./signoff.js";
import { render as variance } from "./variance.js";
import { render as vocabulary } from "./vocabulary.js";
import { render as finder } from "./finder.js";
import { render as trace } from "./trace.js";
import { render as briefing } from "./briefing.js";
const $ = (id) => document.getElementById(id);
const stages = {
  fieldcheck: ["同题检验", "先给出正确分类，再比较两代检索。", fieldcheck],
  calibration: ["反馈学习", "检查修订样本和反例，先试用再启用。", calibration],
  practicum: [
    "新人试用",
    "用相同任务比较两种检索，分别记录独立作答与用时。",
    practicum,
  ],
  vocabulary: [
    "项目术语",
    "把团队常说的词与业务原因对应，检查误命中后再核准。",
    vocabulary,
  ],
  finder: ["找经验", "用工作中的说法提问，查看授权项目的整改经验。", finder],
  trace: ["项目查证", "核对变更条目和有效凭据，固定交接依据。", trace],
  briefing: [
    "岗位交接",
    "逐项核实依据，明确下一步工作，再由接收人确认。",
    briefing,
  ],
  scope: ["需求变更", "区分原范围与新增要求，确认本轮可报价条目。", scope],
  estimate: [
    "变更报价",
    "逐项估算投入，核对折让、授权与客户接受记录。",
    estimate,
  ],
  signoff: ["变更验收", "复查交付缺陷，逐项登记客户验收和实际成本。", signoff],
  variance: [
    "变更复盘",
    "核对毛利差额，跟踪整改结果，查找其他项目的处理经验。",
    variance,
  ],

  mutual: [
    "客户计划",
    "确认业务目标与双方分工，倒排决策前的关键路径。",
    mutual,
  ],
  pilot: ["售前验证", "固定验收口径，记录每轮样本与验证结论。", pilot],
  rollout: [
    "分批上线",
    "按批次检查就绪条件，记录观察结果、暂停和交接。",
    rollout,
  ],
  outlook: [
    "经营预测",
    "把预测和实际结果分开复核，定位滑期及金额变化。",
    outlook,
  ],
  sourcing: [
    "订阅雷达",
    "核查公开公告的来源与更正，确认后交给商机负责人。",
    sourcing,
  ],
  strategy: [
    "竞标策略",
    "用项目证据比较方案、准备异议并确定下一步。",
    strategy,
  ],
  success: ["客户成功", "结合履约结果复核客户目标与续约计划。", success],
  pursuit: ["商机资格", "从公告核对采购条件、截止窗口与跟进责任。", pursuit],
  response: ["应标签收", "逐条核对依据与承诺。完成内部会审后交接。", response],
  fulfil: ["履约复盘", "逐项验收交付承诺，记录服务反馈和复验结果。", fulfil],
  library: [
    "经验发布",
    "检索经同事复核的经验，引用前请核对原文和适用范围。",
    library,
  ],
};
const parts = {
  ...stages,
  actions: [
    "项目行动台",
    "跨项目查看待办，在所属项目认领、交接与验收。",
    actions,
  ],
  desk: ["项目审阅", "并排对照依据、客户与报价，按条款记录意见。", desk],
  crm: [
    "客户与管道",
    "核对主数据、同步缺口与字段变更。默认只读，不触发 CRM 回写。",
    crm,
  ],
  commerce: [
    "商务与到账",
    "分清试算、会签、开票与到账。流水须由另一名项目成员核对。",
    commerce,
  ],
  capacity: [
    "资源与收益",
    "核对排期、成本、续约和可比样本。模拟收益单独呈现。",
    capacity,
  ],
  region: ["地区交接", "按采购地点核对日期、术语及对外收件范围。", region],
  coach: ["岗位练习", "按岗位练习真实工作场景。独立作答后查看反馈。", coach],
  ops: [
    "运行与恢复",
    "管理当前区域的项目分区。只有空间负责人可以导出租户快照。",
    operations,
  ],
  tools: [
    "工具复核",
    "只读核对当前商机字段，保留证据，所有结果只生成草案。",
    tools,
  ],
};
function el(tag, text, cls) {
  const x = document.createElement(tag);
  if (text !== undefined) x.textContent = text ?? "—";
  if (cls) x.className = cls;
  return x;
}
function button(label, fn, cls) {
  const b = el("button", label, cls);
  b.type = "button";
  b.onclick = fn;
  return b;
}
function show(text, error = false) {
  if (
    $("notice").textContent === text &&
    $("notice").classList.contains("error") === error
  )
    return;
  $("notice").textContent = text;
  $("notice").className = error ? "error" : "";
}
let moduleName = "crm",
  omissions = null,
  session = null,
  view = null,
  target = null,
  busy = false,
  retry = null,
  changed = false,
  controller;
function reset() {
  controller?.abort();
  ui.actionFilters = {};
  $("back-home").hidden = true;
  session = view = retry = target = omissions = null;
  changed = busy = false;
  $("start").hidden = false;
  $("workspace").hidden = $("exit").hidden = true;
  for (const key of [
    "steps",
    "title",
    "tenant",
    "detail",
    "output",
    "advanced",
    "rev",
  ])
    $(key).replaceChildren();
  $("connect").reset();
  $("verify").onclose = null;
  $("prompt").textContent = "";
  $("summary").textContent = "";
  $("verify").close();
  show("");
  $("project").focus();
}
function renderPanel(question) {
  $("detail").replaceChildren();
  $("output").replaceChildren();
  $("advanced").replaceChildren();
  const { ctx, examples, result } = view;
  if (
    moduleName === "tools" &&
    omissions &&
    omissions.basis === ctx.basis &&
    omissions.generation === view.state.active?.generation
  ) {
    for (const { cmd } of examples)
      if (["preview", "draft"].includes(cmd.action))
        cmd.remove = omissions.fields.slice();
  }
  $("start").hidden = true;
  $("workspace").hidden = $("exit").hidden = false;
  $("tenant").textContent =
    ctx.region +
    "   /   " +
    (ctx.admins.includes(ctx.actor) ? "空间负责人" : "项目编辑") +
    "   /   " +
    (ctx.names[ctx.actor] || ctx.actor.slice(0, 8));
  $("title").textContent = ctx.title;
  $("rev").textContent = (ctx.readonly ? "只读 · " : "") + "修订 " + ctx.rev;
  $("intro").textContent = parts[moduleName][1];
  $("steps").replaceChildren();
  const next = ctx.journey?.find(
    (s) =>
      !s.ready &&
      ![
        "finder",
        "vocabulary",
        "fieldcheck",
        "calibration",
        "practicum",
      ].includes(s.module),
  );
  for (const [i, step] of (ctx.journey || []).entries()) {
    const b = button("", () => navigate(step.module));
    b.dataset.module = step.module;
    b.dataset.ready = String(step.ready);
    b.append(
      el("b", String(i + 1).padStart(2, "0")),
      el("span", step.label),
      el("small", step.status + (next === step ? " · 下一步" : "")),
    );
    if (step.module === moduleName) b.setAttribute("aria-current", "page");
    $("steps").append(b);
  }
  for (const entry of $("nav").children) {
    if (entry.dataset.module === moduleName)
      entry.setAttribute("aria-current", "page");
    else entry.removeAttribute("aria-current");
  }
  // Reveal the selected stage after a form submit rebuilt the narrow scroll strip.
  for (const region of [$("steps"), $("nav")]) {
    const selected = region.querySelector('[aria-current="page"]');
    if (selected && region.scrollWidth > region.clientWidth) {
      const { left, right } = selected.getBoundingClientRect();
      const bounds = region.getBoundingClientRect();
      if (left < bounds.left || right > bounds.right)
        region.scrollLeft += left - bounds.left - 4;
    }
  }
  target = $("detail");
  if (result?.package) {
    target = $("output");
    ui.heading("导出文件已就绪");
    ui.note("请将摘要与备份分开保存。仅在有权限的设备上查看。");
    ui.note("校验摘要　" + result.package.digest);
    ui.download("保存租户备份", "enterprise-backup.json", result.package);
    target = $("detail");
  }
  parts[moduleName][2](view, ui, question);
  const a = el("details");
  a.append(el("summary", "高级操作与原始结果"));
  if (result && !result.package && !result.docx)
    a.append(el("pre", JSON.stringify(result, null, 2)));
  if (examples.length) {
    const select = el("select");
    select.setAttribute("aria-label", "选择操作");
    examples.forEach(({ label }, i) => {
      const opt = el("option", label);
      opt.value = i;
      select.append(opt);
    });
    const area = el("textarea");
    area.rows = 10;
    area.spellcheck = false;
    area.setAttribute("aria-label", "请求内容");
    select.onchange = () => {
      area.value = JSON.stringify(examples[select.value].cmd, null, 2);
    };
    select.onchange();
    a.append(
      select,
      area,
      button("检查并提交", () => {
        try {
          const value = JSON.parse(area.value);
          if (value.action !== examples[select.value].cmd.action) throw Error();
          submit(select.selectedOptions[0].textContent, value);
        } catch {
          show("请检查 JSON 格式。", true);
        }
      }),
    );
  }
  $("advanced").append(a);
  changed = $("detail").querySelector('.afdesk[data-dirty="true"]') !== null;
}
function editable(path, title, cmd) {
  const segments = path.split(".");
  const v = segments.reduce((acc, k) => acc[k], cmd);
  if (
    typeof v === "string" &&
    Object.hasOwn(view.ctx.names, v) &&
    (path.startsWith("reviewers.") ||
      ["reviewer", "person", "assignee", "owner"].includes(path))
  ) {
    const label = el("label", title),
      select = el("select");
    for (const id of view.ctx.editors) {
      const opt = el("option", view.ctx.names[id] + " · " + id.slice(0, 8));
      opt.value = id;
      select.append(opt);
    }
    select.value = v;
    label.append(select);
    return {
      label,
      apply(obj) {
        const owner = segments.slice(0, -1).reduce((acc, k) => acc[k], obj);
        owner[segments.at(-1)] = select.value;
      },
    };
  }
  const asJSON = typeof v !== "string";
  const val = asJSON ? JSON.stringify(v, null, 2) : v;
  const multi = typeof v === "object" || val.includes("\n") || val.length > 95;
  const label = el("label", title),
    input = el(multi ? "textarea" : "input");
  if (multi) input.rows = Math.min(12, Math.max(3, val.split("\n").length));
  if (!multi && typeof v === "number") input.inputMode = "numeric";
  input.value = val;
  input.spellcheck = false;
  input.autocomplete = "off";
  label.append(input);
  return {
    label,
    apply(obj) {
      const owner = segments.slice(0, -1).reduce((acc, k) => acc[k], obj);
      owner[segments.at(-1)] = asJSON ? JSON.parse(input.value) : input.value;
    },
  };
}
const ui = {
  actionFilters: {},
  openProject(project, name) {
    if (Object.hasOwn(parts, name)) navigate(name, project);
  },
  mount(node) {
    target.append(node);
  },
  send(label, cmd) {
    submit(label, cmd);
  },
  open(name) {
    if (Object.hasOwn(parts, name)) navigate(name);
  },
  reload() {
    return request(moduleName);
  },
  binary(label, name, base64) {
    target.append(
      button(label, () => {
        const link = el("a");
        const binary = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
        link.href = URL.createObjectURL(
          new Blob([binary], {
            type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
          }),
        );
        link.download = name;
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 30000);
      }),
    );
  },
  heading(text) {
    target = el("section");
    target.append(el("h2", text));
    $("detail").append(target);
  },
  note(text) {
    target.append(el("p", text));
  },
  metrics(items) {
    const strip = el("div", undefined, "metrics");
    for (const [k, v] of items) {
      const d = el("div");
      d.append(el("small", k), el("strong", v));
      strip.append(d);
    }
    target.append(strip);
  },
  table(headers, rows) {
    const box = el("div", undefined, "scroll");
    if (headers.length <= 4) box.classList.add("short-table");
    box.tabIndex = 0;
    box.setAttribute("role", "region");
    box.setAttribute("aria-label", headers.join("、"));
    const t = el("table"),
      tr = el("tr"),
      thead = el("thead"),
      body = el("tbody");
    for (const title of headers) {
      const th = el("th", title);
      th.scope = "col";
      tr.append(th);
    }
    thead.append(tr);
    for (const row of rows) {
      const r = el("tr");
      for (const cell of row) {
        const person =
          typeof cell === "string" && Object.hasOwn(view.ctx.names, cell);
        const td = el("td", person ? view.ctx.names[cell] : cell);
        if (person) td.title = cell;
        r.append(td);
      }
      body.append(r);
    }
    t.append(thead, body);
    if (moduleName === "fulfil") {
      box.classList.add("af-fulfil-table");
      t.setAttribute("role", "table");
      for (const group of [thead, body]) {
        group.setAttribute("role", "rowgroup");
        for (const row of group.rows) {
          row.setAttribute("role", "row");
          for (const cell of row.cells) {
            cell.setAttribute(
              "role",
              group === thead ? "columnheader" : "cell",
            );
            if (group === body) {
              const label = el(
                "span",
                headers[cell.cellIndex],
                "af-cell-label",
              );
              label.setAttribute("aria-hidden", "true");
              cell.prepend(label);
            }
          }
        }
      }
    }
    box.append(t);
    target.append(box);
  },
  action(label, cmd) {
    target.append(button(label, () => submit(label, cmd)));
  },
  download(label, name, obj) {
    target.append(
      button(label, () => {
        const link = el("a");
        link.href = URL.createObjectURL(
          new Blob([JSON.stringify(obj, null, 2)], {
            type: "application/json",
          }),
        );
        link.download = name;
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 30000);
      }),
    );
  },
  form(label, cmd, fields) {
    const details = el("details"),
      form = el("form");
    const controls = fields.map(([path, caption]) =>
      editable(path, caption, cmd),
    );
    for (const x of controls) form.append(x.label);
    const send = el("button", label, "primary");
    send.type = "submit";
    form.append(send);
    form.onsubmit = (e) => {
      e.preventDefault();
      try {
        const data = structuredClone(cmd);
        controls.forEach((c) => c.apply(data));
        submit(label, data);
      } catch {
        show("请检查数值、选项和数组的格式。", true);
        $("notice").focus();
      }
    };
    details.append(el("summary", label), form);
    target.append(details);
  },
};
function operations({ state: s, examples, result: r }, u) {
  u.heading("项目分区");
  const rows = r?.queue || s.queue || [];
  u.metrics([
    ["等待领取", rows.filter((j) => j.status === "queued").length],
    ["需要处理", rows.filter((j) => j.alert).length],
    ["已核验", rows.filter((j) => j.status === "done").length],
    ["附件", Object.keys(s.documents || {}).length],
  ]);
  if (r?.objects)
    u.note(
      "已在独立 SQLite 中恢复 " +
        r.objects +
        " 个对象，耗时 " +
        r.milliseconds +
        " 毫秒。与当前记录差异 " +
        r.differences.length +
        " 项。",
    );
  if (r?.priorities)
    u.table(
      ["队列", "待处理", "最长等待（秒）", "重试", "预警"],
      Object.entries(r.priorities).map(([key, row]) => [
        { urgent: "紧急", normal: "常规", batch: "批处理" }[key],
        row.pending,
        row.oldest_seconds,
        row.retries,
        row.alerts,
      ]),
    );
  if (r?.events) u.table(["事件", "次数"], Object.entries(r.events));
  const labels = {
    urgent: "紧急",
    normal: "常规",
    batch: "批处理",
    running: "执行中",
    changed: "项目变化",
    queued: "待领取",
    expired: "待接管",
    revoked: "已撤权",
    done: "已核验",
    exhausted: "重试用尽",
  };
  if (rows.length)
    u.table(
      ["任务", "优先级", "当前状态", "等待秒数", "重试", "提醒"],
      rows.map((j) => [
        j.id.slice(0, 8),
        labels[j.priority],
        labels[j.status],
        j.waiting_seconds,
        j.retries,
        j.alert ? "需处理" : "—",
      ]),
    );
  for (const { cmd, label } of examples) {
    if (cmd.action === "document")
      u.form(label, cmd, [
        ["label", "附件代号"],
        ["source", "授权来源"],
        ["attachment", "文件内容（Base64）"],
      ]);
    else if (cmd.action === "enqueue")
      u.form(label, cmd, [["priority", "优先级 · urgent / normal / batch"]]);
    else u.action(label, cmd);
  }
  if (view.ctx.admins.includes(view.ctx.actor)) {
    u.heading("与上次备份比较");
    u.note(
      "在独立数据库演练，保留当前项目。大于 480 KiB 的快照请用本地恢复命令。",
    );
    const sample = el("input"),
      pin = el("input");
    sample.type = "file";
    sample.accept = ".json";
    sample.setAttribute("aria-label", "读取备份");
    pin.placeholder = "备份时单独保存的摘要";
    pin.setAttribute("aria-label", "预期摘要");
    target.append(
      sample,
      pin,
      button("检查恢复差异", async () => {
        const f = sample.files[0];
        if (!f || f.size > 480 * 1024 || !/^[0-9a-f]{64}$/.test(pin.value)) {
          show("请检查备份大小、类型及校验摘要。", true);
          return;
        }
        const previous = view;
        try {
          const data = JSON.parse(await f.text());
          if (view === previous)
            submit("检查恢复差异", {
              action: "restore",
              package: data,
              expected: pin.value,
            });
        } catch {
          show("无法解析备份。", true);
        }
      }),
    );
  }
}
function tools({ state: s, examples, result: r }, u) {
  u.heading("输入范围与草案");
  if (s.active)
    u.metrics([
      ["当前工具", s.active.manifest.name],
      ["版本", s.active.manifest.version],
      ["调用上限", s.active.budget.calls],
      ["记录", s.runs?.length || 0],
    ]);
  else if (s.retired?.length)
    u.note("工具已退役。历史依据仍可核对，新申请进入原生人工复核队列。");
  else u.note("当前没有启用的清单。请由空间负责人检查字段和权限后登记。");
  if (r?.retired) u.note("此为退役工具的历史记录，不可继续执行。");
  if (s.native?.length)
    u.table(
      ["人工复核", "负责人", "处理状态"],
      s.native.map((x) => [
        x.instruction,
        x.owner,
        x.status === "recorded"
          ? "已有依据"
          : x.basis !== view.ctx.basis
            ? "项目已变更"
            : "待复核",
      ]),
    );
  if (r?.rows)
    u.table(
      ["旧工具", "版本", "处理", "差异"],
      r.rows.map((row) => [
        row.plugin.name,
        row.plugin.version,
        row.status === "block" ? "阻止" : "待人工核对",
        row.issues.join("、"),
      ]),
    );
  if (r?.fields || r?.verified_fields)
    u.table(
      ["项目字段", "内容"],
      Object.entries(r.fields || r.verified_fields),
    );
  if (r?.steps)
    u.table(
      ["步骤", "当前原文", "来源摘要", "工具版本"],
      r.steps.map((step) => [
        step.field,
        step.text || "快照已变化",
        step.address.ref,
        r.version,
      ]),
    );
  if (r?.status === "external_blocked")
    u.note("默认离线，已阻止外部访问。依赖 " + r.dependencies.join("、"));
  if (r?.status === "limited") u.note("超出预算，未生成草案。" + r.reason);
  if (r?.next) u.note("已登记复核意见。后续处理 " + r.next);
  if (r?.status === "draft_only")
    u.note("已生成本地草案。须由另一位负责人核对，未签发或发送。");
  const fields = {
    complete_native: [["receipt", "已办依据的 SHA-256 摘要"]],
    inventory: [["inventory", "插件与调用权限清单"]],
    install: [
      ["plugin", "工具描述"],
      ["declaration", "字段与权限声明"],
      ["budget", "预算上限"],
    ],
    draft: [
      ["remove", '去除可选字段，例如 ["next_action"]'],
      ["stop_after", "暂停前的核对步数"],
    ],
    preview: [["remove", '去除可选字段，例如 ["next_action"]']],
    correct: [
      ["link", "核对步骤编号"],
      ["kind", "误引 misquote、错算 calculation、越权 authority、过时 stale"],
      ["note", "复核意见"],
    ],
  };
  if (s.runs?.length) {
    const status = {
      paused: "已暂停",
      draft_only: "仅草案",
      needs_revision: "待修正",
    };
    u.table(
      ["草案", "状态", "已核查", "工具版本"],
      s.runs
        .slice()
        .reverse()
        .map((j) => [
          j.id.slice(0, 8),
          status[j.status],
          j.checkpoint.steps.length + " / " + j.checkpoint.planned,
          j.checkpoint.version,
        ]),
    );
  }
  for (const { cmd, label } of examples) {
    const id = cmd.job || cmd.archive || cmd.case;
    const title = label + (id ? " · " + id.slice(0, 8) : "");
    if (fields[cmd.action] && !(cmd.action === "draft" && !s.active))
      u.form(title, cmd, fields[cmd.action]);
    else u.action(title, cmd);
  }
}
function ask(title, description, fn) {
  const d = $("verify");
  $("prompt").textContent = title;
  $("summary").textContent = description;
  const previous = session,
    record = view;
  d.returnValue = "";
  d.onclose = () => {
    d.onclose = null;
    if (
      d.returnValue === "proceed" &&
      session &&
      previous === session &&
      record === view
    )
      fn();
  };
  d.showModal();
}
function submit(label, cmd) {
  if (busy || !view) return;
  if (typeof cmd.action !== "string") return;
  const fields =
    (cmd.action === "draft" || cmd.action === "preview") &&
    view.state.active &&
    Array.isArray(cmd.remove)
      ? " · 使用字段 " +
        [
          ...view.state.active.manifest.required,
          ...view.state.active.manifest.optional.filter(
            (k) => !cmd.remove.includes(k),
          ),
        ].join("、")
      : "";
  const body = {
    revision: view.ctx.rev,
    basis: view.ctx.basis,
    idempotency_key: crypto.randomUUID(),
    cmd,
  };
  if (moduleName === "finder" && ["query", "replay"].includes(cmd.action))
    return request(moduleName, body);
  ask(
    label,
    view.ctx.title +
      " · " +
      parts[moduleName][0] +
      " · 修订 " +
      body.revision +
      " · " +
      cmd.action +
      fields,
    () => request(moduleName, body),
  );
}
async function request(name, body, project = session?.project) {
  if (busy || !session) return;
  busy = true;
  show("正在核对项目权限与当前修订…");
  const handle = (controller = new AbortController());
  try {
    const res = await fetch(
      "/api/commercial/opportunities/" + project + "/enterprise/" + name,
      {
        method: body ? "POST" : "GET",
        headers: {
          Authorization: "Bearer " + session.token,
          "Content-Type": "application/json",
        },
        body: body ? JSON.stringify(body) : undefined,
        signal: handle.signal,
        credentials: "omit",
        cache: "no-store",
        redirect: "error",
      },
    );
    if (handle !== controller) return;
    if (!res.ok) {
      if ([401, 403, 404].includes(res.status)) {
        reset();
        show("会话或项目权限不可用，请核对后重新连接。", true);
        return;
      }
      const errors = {
        409:
          name === "desk"
            ? "修订已变化。点「读取最新并比较」逐项合并输入。"
            : "修订或授权已变化，请保存输入内容后重新读取。",
        423: "维护期间只开放读取。",
        413: "内容超过此操作的容量限制。",
      };
      show(
        errors[res.status] ||
          "操作未通过。请核对字段、责任人、凭证与当前阶段。",
        true,
      );
      $("notice").focus();
      return;
    }
    const next = await res.json();
    if (handle !== controller) return;
    const contract = res.headers.get("X-AF-Contract") || "";
    const modern = Number.parseInt(contract, 10) >= 10;
    if (modern && !view && name === "crm" && !body) {
      busy = false;
      return request("actions");
    }
    if (session.project !== project) omissions = null;
    session.project = project;
    $("back-home").hidden = project === session.home;
    for (const link of $("nav").children)
      link.hidden =
        (link.dataset.module === "actions" && !modern) ||
        (contract.startsWith("5.") &&
          ["desk", "coach", "region"].includes(link.dataset.module));
    const oldRev = view?.ctx.rev;
    moduleName = name;
    if (
      name === "tools" &&
      body?.cmd?.action === "preview" &&
      next.result?.status === "preview"
    ) {
      omissions = {
        basis: next.ctx.basis,
        generation: next.state.active.generation,
        fields: body.cmd.remove,
      };
    }
    view = next;
    retry = null;
    renderPanel(
      name === "finder" && body?.cmd?.action === "query"
        ? body.cmd.question
        : undefined,
    );
    show(
      body
        ? view.result?.replayed
          ? "已核对先前提交，没有重复保存。"
          : oldRev === view.ctx.rev
            ? "核对完成，原记录未变。"
            : "已保存到项目修订 " + view.ctx.rev + "。"
        : "",
    );
    if (body)
      (
        (name === "finder" && document.querySelector(".ff-results")) ||
        $("notice")
      ).focus();
  } catch {
    if (handle !== controller || handle.signal.aborted) return;
    show("读取或提交中断，请核对连接。", true);
    if (body) {
      retry = body;
      $("notice").append(
        button("用原请求核对结果", () => request(name, retry)),
      );
    }
  } finally {
    if (controller === handle) busy = false;
  }
}
function navigate(name, project = session?.project) {
  if (!session || busy) return;
  const go = () => request(name, undefined, project);
  if (changed || $("detail").querySelector('.afdesk[data-dirty="true"]'))
    ask("离开当前表单？", "尚未提交的输入会丢失。", go);
  else go();
}
for (const [name, [title]] of Object.entries(parts)) {
  if (Object.hasOwn(stages, name)) continue;
  const item = button(title, () => navigate(name));
  item.dataset.module = name;
  $("nav").append(item);
}
$("connect").onsubmit = (e) => {
  e.preventDefault();
  if (busy) return;
  const project = $("project").value.trim().toLowerCase(),
    token = $("token").value.trim();
  if (
    !/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(project) ||
    !/^[-A-Za-z0-9_]{43}$/.test(token)
  ) {
    show("请核对商机编号及团队会话。", true);
    return;
  }
  session = { project, token, home: project };
  $("token").value = "";
  request("crm");
};
$("back-home").onclick = () => navigate("actions", session.home);
$("exit").onclick = reset;
$("refresh").onclick = () => navigate(moduleName);
for (const key of ["advanced", "detail"])
  $(key).addEventListener("input", (event) => {
    if (!event.target.closest("[data-live]")) changed = true;
  });
window.addEventListener("pagehide", reset);
