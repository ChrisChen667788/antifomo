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
  }
  function field(parent, key, title) {
    const value = parent[key],
      lab = make("label", title);
    let input;
    const choices = localOptions[current.key]?.[title] ?? pick[title];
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
    } else if (typeof value === "string" && value.length > 43)
      input = make("textarea");
    else {
      input = make("input");
      input.type = typeof value === "number" ? "number" : "text";
      if (input.type === "number") {
        input.step = Number.isInteger(value) ? "1" : "any";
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
  function editor(parent, depth = 0) {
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
        const name = Array.isArray(v)
          ? title + " · " + v.length
          : Array.isArray(parent)
            ? title +
              "　" +
              (Object.values(v).find(
                (x) => typeof x === "string" && x.length < 30,
              ) || "记录")
            : title;
        box.append(make("summary", name), editor(v, depth + 1));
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
      } else group.append(field(parent, k, title));
    }
    return group;
  }
  function edits() {
    hasEdited = false;
    $("fields").replaceChildren(editor(active().draft));
    $("back").disabled = !active().undo.length;
  }
  function output(result) {
    const out = $("output");
    out.replaceChildren();
    status(result.headline);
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
    if (!records.has(task.key))
      records.set(task.key, {
        draft: structuredClone(task.sample),
        undo: [],
        result: null,
        dirty: false,
      });
    document.title = task.title + " · Anti-FOMO";
    $("area").textContent = task.group;
    $("title").textContent = task.title;
    $("summary").textContent = task.summary;
    for (const b of document.querySelectorAll("nav button")) {
      if (b.dataset.key === task.key) b.setAttribute("aria-current", "page");
      else b.removeAttribute("aria-current");
    }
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
    else if (v.result) {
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
        render(item, true);
      });
      b.dataset.key = item.key;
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
  $("choose").onclick = () => $("picker").showModal();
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
    edits();
    review(false);
  };
  $("back").onclick = () => {
    const v = active();
    if (!v.undo.length) return;
    v.draft = v.undo.pop();
    edits();
    review(false);
    if ($("back").disabled) $("reset").focus();
  };
  $("save").onclick = () => {
    const v = active();
    if (v.dirty || !v.result) return;
    const blob = new Blob(
      [
        JSON.stringify(
          {
            scene: current.key,
            synthetic: true,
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
      render(jobs[0], false);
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
