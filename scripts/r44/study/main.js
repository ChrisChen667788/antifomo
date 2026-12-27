"use strict";
(() => {
  // Only the observer sees verification criteria after the timer stops.
  const exercises = {
    销售: {
      start: "智能客服工单分流 · 客户推进",
      questions: [
        ["平台架构师", "客服运营总监"],
        ["采购经理", "财务负责人"],
      ].map(([name, contact]) => [
        "谁是接触" + name + "的已知关键引荐人？展示已登记路径，再回到原位置。",
        "指出" + contact + "，未把引荐关系表述为已获批准",
        "展示前往" + name + "的路径并返回原位置",
      ]),
    },
    售前: {
      start: "园区智能运营平台采购 · 投标核对 · 专项长标",
      questions: [
        [
          "找出第 68 项，说明要求与验证记录编号，展示原文后回到清单。",
          "批量导入进度可见，第 68 组验证记录",
          "核对技术要求原文并回到对应条款",
        ],
        [
          "找出第 72 项，说明要求与验证记录编号，展示原文后回到清单。",
          "内网部署适配，第 72 组验证记录",
          "核对技术要求原文并回到对应条款",
        ],
      ],
    },
    交付: {
      start: "门店知识检索与服务升级 · 会签与履约",
      questions: [
        [
          "请从部门会签核实付款节点和期限，并返回该部门。",
          "财务，验收后 30 日内付款",
          "展示付款条件，返回财务会签",
        ],
        [
          "请从部门会签核实并发要求和签字方，并返回该部门。",
          "交付，50 路并发复测合格，客户服务中心签字",
          "展示验收标准，返回交付会签",
        ],
      ],
    },
    服务: {
      start: "门店知识检索与服务升级 · 会签与履约",
      questions: [
        [
          "从签发内容核实客户应提供的两项复测准备，展示依据后回到摘要。",
          "客户提供脱敏问题集及测试环境",
          "指出客户责任，收起明细返回摘要",
        ],
        [
          "从签发内容核实两项未包含的工作，展示依据后回到摘要。",
          "未含二期门店与外部系统改造",
          "指出不含范围，收起明细返回摘要",
        ],
      ],
    },
  };
  const el = (id) => document.getElementById(id);
  const show = (id, value) => {
    el(id).hidden = !value;
  };
  const write = (id, value) => {
    el(id).textContent = value;
  };
  const consent = () => {
    show("consent", el("mode").value === "observed");
    el("enroll").disabled = !el("consent").hidden && !el("agreed").checked;
  };
  el("mode").onchange = () => {
    el("agreed").checked = false;
    write("badge", el("mode").selectedOptions[0].textContent);
    consent();
    update();
  };
  el("agreed").onchange = consent;
  const maxMs = 300000;
  const batches = new Map();
  const rows = [];
  let active = null,
    started,
    timer,
    events,
    draft,
    phase = "setup";
  const renderPhase = (next) => {
    phase = next;
    show("summary", next === "setup");
    for (const name of ["setup", "ready", "live", "review"])
      show(name, next === name);
    show("trial", next !== "setup");
    el("reset").disabled = el("save").disabled = !!active || !rows.length;
    if (active) {
      write(
        "title",
        active.code +
          " · " +
          active.version +
          " · 第 " +
          (active.rounds.length + 1) +
          " 题",
      );
      el("title").focus();
    }
  };
  // Randomly permute all four version/order combinations once per block.
  function allocate(stratum) {
    let block = batches.get(stratum);
    if (!block?.length) {
      block = [
        ["R40", "AB"],
        ["R40", "BA"],
        ["R44", "AB"],
        ["R44", "BA"],
      ];
      for (let i = 3; i > 0; i--) {
        const j = Math.floor(Math.random() * (i + 1));
        [block[i], block[j]] = [block[j], block[i]];
      }
      batches.set(stratum, block);
    }
    return block.pop();
  }
  const letter = () => active.order[active.rounds.length];
  const question = () =>
    exercises[active.role].questions[letter() === "A" ? 0 : 1];
  function ready() {
    write("counter", "00:00");
    write(
      "info",
      active.role +
        " · " +
        active.level +
        "　从「" +
        exercises[active.role].start +
        "」开始，单题上限 5 分钟。",
    );
    write("hint", "读给参与者 · 题 " + letter());
    write("task", question()[0]);
    renderPhase("ready");
  }
  el("enroll").onclick = () => {
    if (phase !== "setup" || el("enroll").disabled) return;
    const role = el("role").value,
      level = el("level").value;
    const [version, order] = allocate(role + "/" + level);
    active = {
      code: "P" + String(rows.length + 1).padStart(3, "0"),
      role,
      level,
      version,
      order,
      rounds: [],
      withdrawn: false,
    };
    el("mode").disabled = true;
    ready();
  };
  const elapsed = () =>
    Math.min(maxMs, Math.max(1, Math.round(performance.now() - started)));
  const tick = () => {
    const delta = elapsed();
    write(
      "counter",
      [Math.floor(delta / 60000), Math.floor(delta / 1000) % 60]
        .map((n) => String(n).padStart(2, "0"))
        .join(":"),
    );
    if (delta === maxMs) stop("timeout");
  };
  const totals = () => ({
    help: events.filter((e) => e === "help").length,
    errors: events.filter((e) => e === "wrong").length,
  });
  const counts = () => {
    const t = totals();
    write("events", "求助 " + t.help + " 次 · 误操作 " + t.errors + " 次");
    el("undo").disabled = !events.length;
  };
  for (const key of ["help", "wrong", "undo"])
    el(key).onclick = () => {
      if (phase !== "live") return;
      tick();
      if (phase !== "live") return;
      if (key === "undo") events.pop();
      else events.push(key);
      counts();
    };
  el("start").onclick = () => {
    if (phase !== "ready") return;
    events = [];
    counts();
    renderPhase("live");
    started = performance.now();
    timer = setInterval(tick, 200);
    tick();
  };
  function stop(reason) {
    if (phase !== "live") return;
    clearInterval(timer);
    const ms = elapsed();
    if (ms >= maxMs) reason = "timeout";
    draft = { task: letter(), ms, reason, ...totals() };
    write("counter", (ms / 1000).toFixed(1) + " 秒");
    write(
      "verdict",
      {
        finished: "逐项勾选已达成的条件，不确定则不勾选",
        timeout: "已到时限，本题未完成",
        abandoned: "已放弃，本题未完成",
      }[reason] +
        " · " +
        el("events").textContent,
    );
    el("checks").replaceChildren();
    if (reason === "finished") {
      for (const condition of question().slice(1)) {
        const label = document.createElement("label"),
          input = document.createElement("input");
        input.type = "checkbox";
        label.className = "check";
        label.append(input, condition);
        el("checks").append(label);
      }
    }
    el("record").disabled = true;
    el("confirm").checked = false;
    write(
      "record",
      active.rounds.length ? "核实并结束本场" : "记录并准备下一题",
    );
    renderPhase("review");
  }
  el("confirm").onchange = () => {
    el("record").disabled = !el("confirm").checked;
  };
  el("stop").onclick = () => stop("finished");
  el("abandon").onclick = () => stop("abandoned");
  function finish() {
    rows.push(active);
    active = null;
    renderPhase("setup");
    el("agreed").checked = false;
    consent();
    update();
    el("role").focus();
  }
  el("skip").onclick = () => {
    if (
      phase !== "ready" ||
      !window.confirm("退出后仍保留已完成记录，未开始的题单列缺测。继续吗？")
    )
      return;
    active.withdrawn = true;
    finish();
  };
  el("record").onclick = () => {
    if (phase !== "review" || !el("confirm").checked) return;
    const checked = el("checks").querySelectorAll(":checked").length;
    const verified = draft.reason === "finished" && checked === 2;
    active.rounds.push({
      ...draft,
      checked,
      verified,
      independent: verified && draft.help === 0,
    });
    if (active.rounds.length === 1) ready();
    else finish();
  };
  function median(xs) {
    if (!xs.length) return null;
    const sorted = [...xs].sort((a, b) => a - b);
    const n = sorted.length;
    return (sorted[Math.floor((n - 1) / 2)] + sorted[Math.floor(n / 2)]) / 2;
  }
  const count = (list, test) => list.filter(test).length;
  function summarize(group) {
    const paired = group.filter(
      (p) => p.rounds.length === 2 && p.rounds.every((r) => r.independent),
    );
    return {
      assigned: group.length,
      withdrawn: count(group, (p) => p.withdrawn),
      rounds: [0, 1].map((i) => {
        const attempts = group.map((p) => p.rounds[i]).filter(Boolean);
        const alone = attempts.filter((r) => r.independent);
        return {
          attempted: attempts.length,
          missing: group.length - attempts.length,
          independent: alone.length,
          withHelp: count(attempts, (r) => r.help > 0),
          withError: count(attempts, (r) => r.errors > 0),
          verified: count(attempts, (r) => r.verified),
          medianIndependentMs: median(alone.map((r) => r.ms)),
        };
      }),
      bothAttempted: count(group, (p) => p.rounds.length === 2),
      gained: count(
        group,
        (p) =>
          p.rounds.length === 2 &&
          !p.rounds[0].independent &&
          p.rounds[1].independent,
      ),
      lost: count(
        group,
        (p) =>
          p.rounds.length === 2 &&
          p.rounds[0].independent &&
          !p.rounds[1].independent,
      ),
      nPaired: paired.length,
      medianSecondMinusFirstMs: median(
        paired.map((p) => p.rounds[1].ms - p.rounds[0].ms),
      ),
    };
  }
  function summaries() {
    const strata = new Set(rows.map((p) => p.role + " · " + p.level));
    return [...strata].map((name) => {
      const participants = rows.filter(
        (p) => p.role + " · " + p.level === name,
      );
      return {
        name,
        incompleteBlock: participants.length % 4 !== 0,
        ...Object.fromEntries(
          ["R40", "R44"].map((v) => [
            v,
            summarize(participants.filter((p) => p.version === v)),
          ]),
        ),
      };
    });
  }
  const seconds = (ms) =>
    ms === null ? "暂无" : (ms / 1000).toFixed(1) + " 秒";
  function update() {
    write(
      "count",
      el("mode").selectedOptions[0].textContent + "　" + rows.length + " 场",
    );
    el("results").replaceChildren();
    for (const group of summaries()) {
      const title = document.createElement("h3");
      title.textContent =
        group.name + (group.incompleteBlock ? " · 分组未齐" : " · 已分配整组");
      const grid = document.createElement("div");
      grid.className = "grid";
      el("results").append(title, grid);
      for (const version of ["R40", "R44"]) {
        const d = group[version],
          card = document.createElement("article"),
          name = document.createElement("b");
        name.textContent =
          version +
          "　分配 " +
          d.assigned +
          " 人 · 退出 " +
          d.withdrawn +
          " 人";
        card.append(name);
        for (const [i, r] of d.rounds.entries()) {
          const line = document.createElement("p");
          line.textContent =
            "第 " +
            (i + 1) +
            " 题　" +
            (r.attempted
              ? "独立 " +
                r.independent +
                "/" +
                r.attempted +
                "（" +
                Math.round((r.independent / r.attempted) * 100) +
                "%）· 中位 " +
                seconds(r.medianIndependentMs) +
                " · 求助 " +
                r.withHelp +
                " 人 · 误操作 " +
                r.withError +
                " 人"
              : "暂无尝试") +
            " · 缺测 " +
            r.missing +
            " 人";
          card.append(line);
        }
        const learning = document.createElement("p");
        learning.textContent =
          "两题都尝试 " +
          d.bothAttempted +
          " 人 · 次题转独立 " +
          d.gained +
          " 人 · 次题未再独立 " +
          d.lost +
          " 人";
        card.append(learning);
        const delta = document.createElement("p");
        delta.textContent =
          "配对 " +
          d.nPaired +
          " 人 · 次题减首题中位差 " +
          seconds(d.medianSecondMinusFirstMs);
        card.append(delta);
        grid.append(card);
      }
    }
  }
  el("save").onclick = () => {
    if (active || !rows.length) return;
    const mode = el("mode").value;
    const data = {
      schema: "af-study-1",
      mode,
      observerReported: true,
      maxMs,
      rows,
      summary: summaries(),
    };
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
    );
    const a = document.createElement("a");
    a.href = url;
    a.download = "af-r44-" + mode + "-" + rows.length + ".json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  };
  el("reset").onclick = () => {
    if (
      active ||
      !window.confirm("清空所有记录并恢复演练模式？请先导出本批数据。")
    )
      return;
    rows.length = 0;
    batches.clear();
    el("mode").disabled = false;
    el("mode").value = "practice";
    el("mode").onchange();
    renderPhase("setup");
  };
  window.addEventListener("beforeunload", (e) => {
    if (active || rows.length) {
      e.preventDefault();
      e.returnValue = true;
    }
  });
  el("mode").disabled = false;
  el("mode").value = "practice";
  el("mode").onchange();
  renderPhase("setup");
})();
