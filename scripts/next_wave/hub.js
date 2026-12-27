(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const make = (tag, text, cls) => {
    const x = document.createElement(tag);
    if (text !== undefined) x.textContent = String(text);
    if (cls) x.className = cls;
    return x;
  };
  const symbols = {
    historical: "M3 12a9 9 0 1 1 2 6M3 6v6h6M12 7v6l3 2",
    reading: "M3 7V3h4M17 3h4v4M21 17v4h-4M7 21H3v-4M6 9h12M6 13h12M6 17h8",
    retrieval: "M16 16l5 5M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0M7 8h6M7 12h4",
    context:
      "M6 5h12v14H6zM9 2v3M15 2v3M9 19v3m6-3v3M3 9h3M3 15h3m12-6h3M18 15h3M10 9h4v6h-4z",
    mentor: "M3 4h5l4 2 4-2h5v15h-5l-4 2-4-2H3zM12 6v15",
    training: "M2 8l10-5 10 5-10 5zM5 10v6q7 6 14 0v-6M22 8v8",
    cohorts:
      "M5 7a3 3 0 1 0 6 0 3 3 0 1 0-6 0M2 20v-2q0-4 6-4t6 4v2M15 4q7 3 0 6M17 14q5 0 5 6",
    ops: "M4 6q8-6 16 0v12q-8 6-16 0zM4 6q8 6 16 0M4 12q8 6 16 0",
    guarded: "M5 11h14v10H5zM8 11V7a4 4 0 1 1 8 0v4M12 15v2",
    locale:
      "M12 2a10 10 0 1 0 0 20 10 10 0 1 0 0-20M2 12h20M12 2q8 10 0 20-8-10 0-20",
    procurement:
      "M12 2a10 10 0 1 0 10 10M12 6a6 6 0 1 0 6 6M12 12l8-8M16 4h4v4",
    qualification: "M12 2 3 6v5q0 7 9 11 9-4 9-11V6zM8 12l3 3 5-6",
    funnel: "M3 4h18l-7 9v5l-4 2v-7z",
    clauses: "M3 4h18v16H3zM3 9h18M3 14h18M10 9v11",
    amendment: "M6 6h9l-3-3m3 3-3 3m6 9H9l3-3m-3 3 3 3M3 9v6m18-6v6",
    seals: "M4 18h16v-4l-5-2V9a4 4 0 1 0-6 0v3l-5 2zM6 21h12",
    pipeline: "M4 3h16v5H4zM4 16h16v5H4zM8 8v8M16 8v8",
    settlement: "M3 5h18v14H3zM3 10h18M6 15h4",
    benefit: "M4 20V9m5 11V6m5 14v-7m5 7V3",
    handoff: "M3 7h17m-5-5 5 5-5 5M21 17H4l5 5M4 17l5-5",
    contacts:
      "M4 18v3l5-3h10a2 2 0 0 0 2-2V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v11q0 1 1 2M7 9h10M7 13h6",
    silence: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 7v5l3 2",
    forecast: "M3 4v16h18M7 15l4-5 4 2 6-7M16 5h5v5",
    quote: "M5 3h14v18H5zM9 7h6M9 12h1m4 0h1M9 16h1m4 0h1",
    commerce: "M8 3h8v4H8zM8 5H5v16h14V5h-3M8 13l3 3 5-5",
    partner:
      "M9 4H5a2 2 0 0 0-2 2v13h18V6a2 2 0 0 0-2-2h-4M9 4h6v4H9zM7 13h10M7 16h5",
    retention: "M3 3h18v5H3zM5 8v13h14V8M10 12h4",
    kickoff: "M5 21V3h13l-3 5 3 5H5",
    service: "M4 14v-3a8 8 0 1 1 16 0v6q0 4-5 4h-3M4 12h4v5H4zM20 12h-4v5h4z",
    capacity: "M4 6h16v15H4zM8 3v5M16 3v5M4 11h16M8 15h3M14 15h2",
  };
  const pick = {
    岗位: ["销售", "售前", "交付", "服务"],
    主题: ["需求", "报价", "合同", "验收", "续约"],
    状态: ["已核实", "待核实", "已撤回", "内部记录", "原文变化"],
    阶段: [
      "线索",
      "需求澄清",
      "资格确认",
      "方案设计",
      "报价投标",
      "已签约",
      "已失单",
    ],
    操作人: ["原负责人", "代岗人"],
    动作: ["接单", "归还", "退回", "更新", "收回"],
    原因: [
      "缺少证明",
      "范围不符",
      "排期冲突",
      "代岗结束",
      "交接完成",
      "指派错误",
    ],
    判断: ["看好", "不看好", "待定"],
    结果: ["签约", "失单", "未决"],
    失单原因: ["价格", "竞争", "预算", "时机", "适配", "采购取消", "其他"],
    币种: ["CNY", "USD", "EUR"],
    舍入方式: ["half_up", "half_even"],
    含税拆分顺序: ["tax_first", "net_first"],
    合作状态: ["在职", "离职", "撤回邀请", "邀请过期", "撤回原件"],
    附件状态: ["已交付", "已签收", "已换版", "有争议", "已解决", "已收回"],
    原件状态: ["可核验", "已撤回"],
    服务日历: ["工作日", "全天"],
  };
  const localOptions = {
    procurement: {
      法国结果: ["有公告", "空日", "失败", "停采"],
      德国结果: ["有公告", "空日", "失败", "停采"],
      法国采购代码: ["软件", "运维", "软硬件混合", "硬件"],
      德国采购代码: ["软件", "运维", "软硬件混合", "硬件"],
      原公告采购方: ["甲方", "乙方"],
      译文采购方: ["甲方", "乙方"],
      更正采购方: ["甲方", "乙方"],
      原公告引用: ["可核验", "未找到", "非当前版"],
      变更标包: ["第一包", "第二包"],
    },
    qualification: {
      投标主体: ["主体甲", "主体乙"],
      适用标包: ["第一包", "第二包", "两个标包"],
      材料状态: ["已复核", "待复核", "已撤回"],
      授权链: ["主链", "独立链"],
    },
    funnel: { 渠道: ["政府采购", "行业公告", "海外公告"] },
    settlement: {
      流水情况: ["正常", "重复流水号", "缺少冲正", "冲正引用不符", "原件变化"],
    },
    benefit: {
      对照范围: ["同类任务", "项目规模不同", "资历不同", "任务不同"],
      计时状态: ["完整", "原流程缺测", "新流程缺测", "双方缺测"],
    },
    clauses: { 分包确认: ["已核实", "待核实", "已撤回"] },
    amendment: { 处理方式: ["复核", "替换", "撤回"] },
    seals: { 旋转角度: ["0°", "90°", "180°", "270°"] },
    quote: { 币种: ["CNY", "USD", "EUR", "GBP", "SGD", "JPY", "KWD"] },
    service: { 状态: ["处理", "等客户", "等内部", "复验"] },
    kickoff: { 状态: ["已核实", "待核实", "已撤回"] },
  };
  const names = {
    half_up: "四舍五入",
    half_even: "五成双",
    tax_first: "先算税额",
    net_first: "先算未税额",
  };
  const records = new Map();
  let jobs = [],
    current,
    serial = 0,
    pending,
    hasEdited = false;
  function active() {
    return records.get(current.key);
  }
  function button(text, fn) {
    const node = make("button", text);
    node.type = "button";
    node.onclick = fn;
    return node;
  }
  function clear() {
    serial++;
    pending?.abort();
    $("compare").replaceChildren();
    $("compare").hidden = true;
    $("output").replaceChildren();
    $("output").removeAttribute("aria-busy");
    $("run").disabled = false;
    $("save").disabled = true;
    $("run").textContent = "重新核对";
    $("message").removeAttribute("data-mode");
  }
  function status(value) {
    if ($("message").textContent !== value) $("message").textContent = value;
  }
  function pendingState() {
    $("message").dataset.mode = "pending";
    status("数据已变化。请重新核对后再使用结果。");
    $("revision").textContent = "有未核对的修改";
  }
  function update(parent, k, value, field) {
    const v = active();
    if (!hasEdited || hasEdited !== field) {
      v.undo.push(structuredClone(v.draft));
      if (v.undo.length > 15) v.undo.shift();
      hasEdited = field;
    }
    parent[k] = value;
    v.result = null;
    v.dirty = true;
    clear();
    pendingState();
    $("back").disabled = false;
    resetGuide();
  }
  function field(parent, key, title, seed) {
    const value = parent[key],
      lab = make("label", title);
    let input;
    const choices =
      current.options[title] ??
      localOptions[current.key]?.[title] ??
      pick[title];
    if (Array.isArray(choices) && (choices.includes(value) || value === null)) {
      input = make("select");
      if (["原因", "失单原因"].includes(title))
        input.add(new Option("未填写", ""));
      for (const s of choices) input.add(new Option(names[s] || s, s));
    } else if (typeof value === "boolean") {
      input = make("input");
      input.type = "checkbox";
      input.checked = value;
      lab.className = "bool";
    } else if (typeof seed === "string" && seed.length > 43)
      input = make("textarea");
    else {
      input = make("input");
      input.type = typeof seed === "number" ? "number" : "text";
      if (input.type === "number") {
        input.step =
          Number.isInteger(seed) && !title.endsWith("（元）") ? "1" : "any";
        input.required = true;
      }
    }
    if (typeof value !== "boolean") input.value = value ?? "";
    if (
      [
        "数量",
        "单价",
        "小计",
        "税率百分比",
        "填报税额",
        "计税基数",
        "填报含税总额",
        "签约额",
        "预测额",
      ].includes(title)
    )
      input.inputMode = "decimal";
    if (current.key === "quote" && title === "小计")
      input.className = "subtotal";
    if (
      title === "小计" ||
      title === "复核时间" ||
      title === "结果时间" ||
      title === "检查时间"
    )
      lab.classList.add("wide");

    if (typeof value === "string" && /^20[0-9]{2}-/.test(value))
      input.placeholder = value.includes("T")
        ? "YYYY-MM-DDTHH:mm:ss+08:00"
        : "YYYY-MM-DD HH:mm";
    input.autocomplete = "off";
    input.spellcheck = false;
    input.oninput = () => {
      const x =
        input.type === "checkbox"
          ? input.checked
          : input.type === "number"
            ? input.value === ""
              ? null
              : Number(input.value)
            : (value === null || title === "原因" || title === "失单原因") &&
                input.value === ""
              ? null
              : input.value;
      update(parent, key, x, input);
      if (current.key === "forecast" && key === "结果") {
        if (x === "未决") delete parent.结果时间;
        else parent.结果时间 ??= "";
        if (x === "签约") parent.签约额 ??= "";
        else delete parent.签约额;
        if (x === "失单") parent.失单原因 ??= null;
        else delete parent.失单原因;
        redraw(input);
      }
      if (current.key === "handoff" && key === "动作") {
        if (["归还", "退回", "收回"].includes(x)) parent.原因 ??= null;
        else delete parent.原因;
        redraw(input);
      }
    };
    input.onblur = () => {
      hasEdited = false;
    };
    if (current.exercise) {
      const path = current.exercise.path;
      const obj = path.slice(0, -1).reduce((a, k) => a?.[k], active().draft);
      if (parent === obj && String(key) === String(path.at(-1)))
        input.id = "exercise-input";
    }
    lab.append(input);
    return lab;
  }
  function redraw(input, locate) {
    const opened = Array.from(
      document.querySelectorAll("#fields details"),
      (n) => n.open,
    );
    const nodeIndex = Array.from(
      document.querySelectorAll(
        "#fields input,#fields textarea,#fields select",
      ),
    ).indexOf(input);
    edits();
    document
      .querySelectorAll("#fields details")
      .forEach((n, i) => (n.open = opened[i] ?? n.open));
    const target = locate
      ? locate()
      : document.querySelectorAll(
          "#fields input,#fields textarea,#fields select",
        )[nodeIndex];
    if (target) {
      for (let n = target; n; n = n.parentElement)
        if (n.tagName === "DETAILS") n.open = true;
      target.focus();
    }
  }
  function rowTitle(title, row) {
    return (
      title +
      "　" +
      (Object.values(row).find(
        (x) => typeof x === "string" && x.trim() && x.length < 30,
      ) || "记录")
    );
  }
  function editor(parent, depth = 0, sample = current.sample) {
    const group = make("div", undefined, "input-group");
    if (!Object.keys(parent).length) {
      group.append(make("small", "当前示例没有此类记录"));
      return group;
    }
    let opened = false;
    for (const [k, v] of Object.entries(parent)) {
      if (current.key === "quote" && k === "格式") continue;
      const title = Array.isArray(parent)
        ? String(Number(k) + 1).padStart(2, "0")
        : k;
      if (v !== null && typeof v === "object") {
        const box = make("details");
        const isRow = Array.isArray(parent) && !Array.isArray(v);
        const name = Array.isArray(v)
          ? title + " · " + v.length
          : isRow
            ? rowTitle(title, v)
            : title;
        const heading = make("summary", name);
        box.append(heading, editor(v, depth + 1, sample?.[k] ?? v));
        if (isRow)
          box.addEventListener("input", () => {
            heading.textContent = rowTitle(title, v);
          });
        box.open = !opened && depth < 2;
        opened = true;
        group.append(box);
        if (
          current.key === "handoff" &&
          k === "处理记录" &&
          Array.isArray(v) &&
          v.length < 30
        ) {
          const actions = make("div", undefined, "add");
          const index = active().draft.交接单.indexOf(parent);
          const add = button("添加处理记录", () => {
            const newRow = {
              时间: active().draft.核对时刻,
              操作人: "原负责人",
              动作: "收回",
              依据版本: v.length + 1,
              原因: "代岗结束",
            };
            update(parent, k, [...v, newRow], add);
            redraw(add, () =>
              document
                .querySelectorAll("#fields .add")
                [index].previousElementSibling.querySelector(
                  ":scope > details:last-of-type input",
                ),
            );
          });
          actions.append(add);
          box.append(actions);
        }
      } else group.append(field(parent, k, title, sample?.[k] ?? v));
    }
    return group;
  }
  function matchesOriginal() {
    return JSON.stringify(current.sample) === JSON.stringify(active().draft);
  }
  function resetGuide() {
    const guide = current.exercise;
    $("practice").hidden = !guide;
    if (!guide) return;
    $("question").textContent = guide.question;
    const label = (x) =>
      x === true ? "是" : x === false ? "否" : (x ?? "未填写");
    const original = guide.path.reduce((a, k) => a[k], current.sample);
    $("change").textContent =
      guide.path
        .map((k) => (Number.isInteger(k) ? "第 " + (k + 1) + " 项" : k))
        .join(" / ") +
      "　" +
      label(original) +
      " → " +
      label(guide.target);
    const clean = matchesOriginal();
    $("apply").disabled = !clean || !active().result || active().dirty;
    $("practice-note").textContent = clean
      ? "试算只改变示例中这一项，支持撤销。"
      : "当前有个人修改。还原示例后可重新试算。";
  }
  function locateField() {
    const input = $("exercise-input");
    if (!input) return;
    for (let n = input.parentElement; n; n = n.parentElement)
      if (n.tagName === "DETAILS") n.open = true;
    input.focus({ preventScroll: true });
    input.scrollIntoView({ block: "center" });
    if (input.type === "text") input.select();
  }
  $("locate").onclick = locateField;
  $("apply").onclick = () => {
    if (
      !current.exercise ||
      !matchesOriginal() ||
      active().dirty ||
      !active().result
    )
      return;
    const { path, target } = current.exercise;
    const parent = path.slice(0, -1).reduce((a, k) => a[k], active().draft);
    hasEdited = false;
    update(parent, path.at(-1), target, $("apply"));
    edits();
    review(true);
  };
  function comparison(result) {
    const original = active().original;
    const panel = $("compare");
    panel.hidden = true;
    panel.replaceChildren();
    if (matchesOriginal()) {
      active().original = result;
      return;
    }
    if (!original) return;
    const diff = [];
    const same =
      JSON.stringify(original.columns) === JSON.stringify(result.columns);
    if (same) {
      for (
        let i = 0;
        i < Math.max(original.rows.length, result.rows.length);
        i++
      ) {
        const before = original.rows[i],
          after = result.rows[i];
        if (JSON.stringify(before) === JSON.stringify(after)) continue;
        diff.push({ i, before, after });
      }
    }
    const info = make("details");
    const text = same
      ? diff.length
        ? "有 " + diff.length + " 行内容或顺序发生变化"
        : "明细行未变化"
      : "本次结果列已改变";
    info.append(
      make("summary", "与原始示例对照 · " + text),
      make("p", "原结论　" + original.headline),
    );
    const list = make("ul");
    const describe = (row) =>
      row
        ? row
            .map((v) => (v === true ? "是" : v === false ? "否" : (v ?? "—")))
            .join(" · ")
        : "无此行";
    for (const { i, before, after } of diff.slice(0, 10)) {
      const li = make("li");
      li.append(
        make("strong", "第 " + (i + 1) + " 行"),
        make("p", "原　" + describe(before)),
        make("p", "现　" + describe(after)),
      );
      list.append(li);
    }
    if (list.children.length) info.append(list);
    if (diff.length > 10)
      info.append(make("p", "仅展示前十行差异，请核对下方完整结果。"));
    panel.append(info);
    panel.hidden = false;
  }
  function edits() {
    hasEdited = false;
    $("fields").replaceChildren(editor(active().draft));
    $("back").disabled = !active().undo.length;
    resetGuide();
  }
  function output(result) {
    const out = $("output");
    out.replaceChildren();
    status(result.headline);
    comparison(result);
    resetGuide();
    $("message").removeAttribute("data-mode");
    if (current.key === "quote")
      $("message").dataset.mode = result.headline.startsWith("复算通过")
        ? "verified"
        : "pending";
    if (result.rows.length) {
      const frame = make("div", undefined, "table");
      frame.tabIndex = 0;
      frame.setAttribute("role", "region");
      frame.setAttribute("aria-label", "结果明细");
      const table = make("table"),
        head = table.createTHead().insertRow();
      for (const c of result.columns) {
        const th = make("th", c);
        th.scope = "col";
        head.append(th);
      }
      const body = table.createTBody();
      for (const [rowNo, row] of result.rows.entries()) {
        const line = body.insertRow();
        row.forEach((v, n) => {
          const cell = line.insertCell();
          cell.dataset.field = result.columns[n];
          cell.textContent =
            typeof v === "boolean" ? (v ? "是" : "否") : (v ?? "—");
          if (current.key === "quote" && n === 0) {
            const go = button(v, () => {
              const input =
                document.querySelectorAll("#fields .subtotal")[rowNo];
              for (let n = input; n; n = n.parentElement)
                if (n.tagName === "DETAILS") n.open = true;
              input.focus({ preventScroll: true });
              input.scrollIntoView({ block: "center" });
              input.select();
            });
            go.className = "edit-line";
            go.setAttribute("aria-label", "定位 " + v + " 的小计");
            cell.replaceChildren(go);
          }
          if (current.key === "quote" && n === 4 && v !== "一致")
            cell.classList.add("issue");
        });
      }
      frame.append(table);
      out.append(frame);
    } else out.append(make("p", "当前没有需列出的明细。"));
    if (result.notes.length) {
      const notes = make("ul");
      for (const value of result.notes) notes.append(make("li", value));
      out.append(notes);
    }
    $("save").disabled = false;
  }
  async function review(manual) {
    clear();
    hasEdited = false;
    const v = active(),
      id = serial;
    // Invalidate any previous copy before starting an asynchronous restore.
    v.result = null;
    v.reviewed = null;
    resetGuide();
    const draft = JSON.stringify(v.draft);
    pending = new AbortController();
    $("run").disabled = true;
    $("run").textContent = "核对中…";
    $("output").setAttribute("aria-busy", "true");
    status("正在本机核对…");
    const timer = setTimeout(() => {
      if (serial === id) pending.abort();
    }, 10000);
    try {
      const r = await fetch("/review", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ key: current.key, data: v.draft }),
        signal: pending.signal,
      });
      if (!r.ok) throw new Error(String(r.status));
      const result = await r.json();
      if (id !== serial) return;
      if (JSON.stringify(v.draft) !== draft) return;
      v.reviewed = draft;
      v.result = result;
      v.dirty = false;
      output(result);
      $("revision").textContent =
        JSON.stringify(current.sample) === JSON.stringify(v.draft)
          ? "示例数据"
          : "已核对本次修改";
      if (manual) $("result").focus();
    } catch (e) {
      if (id !== serial) return;
      v.result = null;
      v.dirty = true;
      $("message").dataset.mode = "pending";
      status(
        e.message === "422"
          ? "无法核对。请检查必填项、日期先后和金额格式，或撤销刚才的编辑。"
          : e.message === "413"
            ? "数据量过大，请缩短输入再试。"
            : "暂时无法连接本机服务。检查服务后重试，输入仍保留在页面中。",
      );
      $("revision").textContent = "尚未核对";
      $("run").textContent = "重试";
      if (manual) $("result").focus();
    } finally {
      clearTimeout(timer);
      if (id === serial) {
        $("run").disabled = false;
        $("output").removeAttribute("aria-busy");
        if ($("run").textContent === "核对中…")
          $("run").textContent = "重新核对";
      }
    }
  }
  function render(task, move) {
    clear();
    current = task;
    $("practice").open = false;
    if (!records.has(task.key))
      records.set(task.key, {
        draft: structuredClone(task.sample),
        undo: [],
        result: null,
        dirty: false,
      });
    document.title = task.title + " · Anti-FOMO";
    $("area").textContent = task.group;
    $("source").textContent =
      task.key === "historical" ? "工时与单价" : "演练数据";
    $("return").textContent =
      task.key === "historical" ? "返回工时与单价 ↑" : "返回演练数据 ↑";
    $("title").textContent = task.title;
    $("summary").textContent = task.summary;
    for (const b of document.querySelectorAll("nav button")) {
      if (b.dataset.key === task.key) b.setAttribute("aria-current", "page");
      else b.removeAttribute("aria-current");
    }
    const selected = $("menu").querySelector("button[aria-current]");
    if (selected && selected.offsetWidth)
      selected.scrollIntoView({ block: "nearest" });
    edits();
    $("revision").textContent = "示例数据";
    $("panels").hidden = false;
    $("peek").hidden = false;
    if (move) {
      $("title").focus({ preventScroll: true });
      window.scrollTo(0, 0);
    }
    const v = active();
    if (v.dirty) pendingState();
    else if (v.result && v.reviewed === JSON.stringify(v.draft)) {
      output(v.result);
      if (JSON.stringify(v.draft) !== JSON.stringify(task.sample))
        $("revision").textContent = "已核对本次修改";
    } else review(false);
  }
  function menu(root) {
    let group = "";
    root.replaceChildren();
    for (const item of jobs) {
      if (group !== item.group) {
        group = item.group;
        root.append(make("h3", group));
      }
      const b = button(item.title, () => {
        if ($("picker").open) $("picker").close();
        if (current?.key !== item.key)
          history.pushState(null, "", "#task-" + item.key);
        for (const search of [$("modal-search"), $("sidebar-search")])
          if (search.value) {
            search.value = "";
            search.dispatchEvent(new Event("input"));
          }
        render(item, true);
      });
      b.dataset.key = item.key;
      b.dataset.search = fold(
        [
          item.key,
          item.group,
          item.title,
          item.summary,
          aliases[item.key] || "",
        ].join(" "),
      );
      const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"),
        path = document.createElementNS(svg.namespaceURI, "path");
      svg.setAttribute("viewBox", "0 0 24 24");
      svg.setAttribute("aria-hidden", "true");
      path.setAttribute("d", symbols[item.key] || symbols.quote);
      svg.append(path);
      b.prepend(svg);
      root.append(b);
    }
  }
  $("peek").onclick = () => {
    $("result").focus();
    $("report").scrollIntoView({ block: "start" });
  };
  $("return").onclick = () => {
    $("source").focus();
    $("source").scrollIntoView({ block: "start" });
  };
  const aliases = {
    historical: "历史 真实 样本 成本 误报 漏报 有效线索",
    reading: "OCR 中文 合计 大写",
    retrieval: "授权 证据 混合检索",
    context: "大模型 上下文 本地 推理 预算",
    mentor: "导师 经验 审核",
    training: "入职 培训 首周 独立 演练",
    cohorts: "试用 对照 学习 成本",
    ops: "恢复 校验 归档",
    guarded: "工具 权限 预算",
    locale: "地区 时区 日期 国际",
    procurement: "招采 海外 雷达 采购 TED",
    qualification: "证书 投标 资质",
    funnel: "商机 漏报 误报 获客成本",
    pipeline: "CRM 漏斗",
    settlement: "财务 对账 银行 到账",
    benefit: "ROI 投资回报 提效",
    clauses: "标书 证据 条款",
    amendment: "补遗 招标延期 答疑",
    seals: "盖章 签章",
    silence: "跟进 催办",
    contacts: "重联",
    capacity: "排期 负载",
    service: "SLA 服务",
    quote: "单价 税率 差额",
    forecast: "签约 预测",
    commerce: "变更 开票",
    handoff: "授权 代岗",
    partner: "伙伴 权限",
    kickoff: "交付 启动 验收",
    retention: "原件 保留 删除",
  };
  function fold(value) {
    return value.normalize("NFKC").toLowerCase().trim();
  }
  function filter(which, root) {
    const field = $(which + "-search"),
      info = $(which + "-status");
    function apply() {
      const query = fold(field.value);
      const words = query.split(/\s+/);
      let visible = 0,
        heading;
      for (const n of root.children) {
        if (n.tagName === "H3") {
          heading = n;
          n.hidden = true;
          continue;
        }
        n.hidden = !words.every((w) => n.dataset.search.includes(w));
        if (!n.hidden) {
          visible++;
          heading.hidden = false;
        }
      }
      info.textContent = !query
        ? ""
        : visible
          ? "找到 " + visible + " 个任务"
          : "没有匹配项，按 Esc 清除";
      root.scrollTop = 0;
    }
    field.oninput = apply;
    field.onkeydown = (e) => {
      if (e.isComposing || e.keyCode === 229) return;
      if (e.key === "Escape" && field.value) {
        e.preventDefault();
        e.stopPropagation();
        field.value = "";
        apply();
      }
      if (e.key === "ArrowDown" || e.key === "Enter") {
        e.preventDefault();
        const first = root.querySelector("button:not([hidden])");
        if (e.key === "Enter") first?.click();
        else first?.focus();
      }
    };
  }
  function showPicker() {
    if (!$("picker").open) $("picker").showModal();
    $("modal-search").focus();
  }
  $("choose").onclick = showPicker;
  document.addEventListener("keydown", (e) => {
    if (
      e.isComposing ||
      e.defaultPrevented ||
      e.key !== "/" ||
      e.altKey ||
      e.ctrlKey ||
      e.metaKey ||
      e.target.matches("input,select,textarea,[contenteditable]")
    )
      return;
    e.preventDefault();
    if ($("picker").open || $("choose").offsetWidth) showPicker();
    else $("sidebar-search").focus();
  });
  $("details").onsubmit = (e) => {
    e.preventDefault();
    review(true);
  };
  $("details").addEventListener(
    "invalid",
    (e) => {
      for (let n = e.target.parentElement; n; n = n.parentElement)
        if (n.tagName === "DETAILS") n.open = true;
    },
    true,
  );
  $("reset").onclick = () => {
    const v = active();
    v.undo.push(structuredClone(v.draft));
    if (v.undo.length > 15) v.undo.shift();
    v.draft = structuredClone(current.sample);
    v.dirty = false;
    v.result = null;
    edits();
    review(false);
  };
  $("back").onclick = () => {
    const v = active();
    if (!v.undo.length) return;
    v.draft = v.undo.pop();
    v.dirty = false;
    v.result = null;
    edits();
    review(false);
    if ($("back").disabled) $("reset").focus();
  };
  $("save").onclick = () => {
    const v = active();
    if (v.dirty || !v.result || v.reviewed !== JSON.stringify(v.draft)) return;
    const blob = new Blob(
      [
        JSON.stringify(
          {
            scene: current.key,
            synthetic: current.key !== "historical",
            source:
              current.key === "historical"
                ? "redacted_notice_receipts"
                : "synthetic",
            costsEstimated: ["benefit", "historical", "funnel"].includes(
              current.key,
            ),
            approval: false,
            result: v.result,
          },
          null,
          2,
        ),
      ],
      { type: "application/json" },
    );
    const href = URL.createObjectURL(blob),
      link = make("a");
    link.href = href;
    link.download = "review-" + current.key + ".json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(href), 2000);
  };
  async function init() {
    $("failure").hidden = true;
    try {
      const r = await fetch("/catalog", { cache: "no-store" });
      if (!r.ok) throw new Error();
      jobs = await r.json();
      menu($("menu"));
      menu($("options"));
      filter("sidebar", $("menu"));
      filter("modal", $("options"));
      const resolve = () =>
        jobs.find((item) => "#task-" + item.key === location.hash);
      window.addEventListener("popstate", () => {
        if ($("picker").open) $("picker").close();
        const selected = resolve() || jobs[0];
        if (selected !== current) render(selected, true);
      });
      render(resolve() || jobs[0], false);
    } catch {
      $("failure").replaceChildren(
        document.createTextNode("未能读取任务，请确认本机服务仍在运行。"),
        button("重试", init),
      );
      $("failure").hidden = false;
    }
  }
  init();
})();
