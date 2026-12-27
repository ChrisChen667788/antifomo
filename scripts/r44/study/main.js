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
  // Keep the read-aloud script aligned with the Chinese synthetic fixtures.
  const englishTasks = {
    销售: ["平台架构师", "采购经理"].map(
      (target) =>
        "Who can introduce you to " +
        target +
        "? Show the recorded path, then return to your starting point.",
    ),
    售前: [68, 72].map(
      (n) =>
        "Find item " +
        n +
        ". State the requirement and verification record number, show the source and return to the list.",
    ),
    交付: [
      "Use the departmental reviews to confirm the payment milestone and deadline. Return to the relevant department.",
      "Use the departmental reviews to confirm the concurrency target and who signs off. Return to the relevant department.",
    ],
    服务: [
      "What two things must the customer provide for retesting? Show the issued evidence and return to the summary.",
      "Which two areas of work are excluded? Show the issued evidence and return to the summary.",
    ],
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
    controls();
  };
  el("mode").onchange = () => {
    el("agreed").checked = false;
    write("badge", el("mode").selectedOptions[0].textContent);
    write("notice", "");
    consent();
    update();
  };
  el("agreed").onchange = consent;
  for (const k of ["pair", "locale", "device"])
    el(k).onchange = () => {
      write("notice", "");
      el("agreed").checked = false;
      consent();
      update();
    };
  const maxMs = 300000;
  const limit = 500;
  const schema = "af-study-2";
  const versions = () => el("pair").value.split("-");
  const settings = ["mode", "pair", "locale", "device"];
  const context = () =>
    Object.fromEntries(settings.map((k) => [k, el(k).value]));
  const sessionPrefix = () => Object.values(context()).join("/") + "/";
  let loading = false;
  const controls = () => {
    for (const k of settings)
      el(k).disabled = loading || !!active || !!rows.length;
    el("load").disabled = loading || !!active;
    el("reset").disabled = el("save").disabled =
      loading || !!active || !rows.length;
    el("enroll").disabled =
      loading ||
      rows.length >= limit ||
      (!el("consent").hidden && !el("agreed").checked);
  };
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
    controls();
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
  // Restore block balance after merging independently randomized batches.
  function allocationCounts(group) {
    return versions().flatMap((v) =>
      ["AB", "BA"].map((order) => ({
        version: v,
        order,
        n: group.filter((p) => p.version === v && p.order === order).length,
      })),
    );
  }
  function allocate(role, level) {
    const cells = allocationCounts(
      rows.filter((p) => p.role === role && p.level === level),
    );
    const min = Math.min(...cells.map((c) => c.n));
    const eligible = cells.filter((c) => c.n === min);
    return eligible[Math.floor(Math.random() * eligible.length)];
  }
  const letter = () => active.order[active.rounds.length];
  const question = () =>
    exercises[active.role].questions[letter() === "A" ? 0 : 1];
  function ready() {
    write("counter", "00:00");
    write(
      "info",
      el("context").textContent +
        " · " +
        active.role +
        " · " +
        active.level +
        "　从「" +
        exercises[active.role].start +
        "」开始，单题上限 5 分钟。",
    );
    write("hint", "读给参与者 · 题 " + letter());
    const english = el("locale").value === "en";
    el("task").lang = english ? "en" : "zh-CN";
    write(
      "task",
      english
        ? englishTasks[active.role][letter() === "A" ? 0 : 1]
        : question()[0],
    );
    renderPhase("ready");
  }
  el("enroll").onclick = () => {
    if (phase !== "setup" || el("enroll").disabled) return;
    const role = el("role").value,
      level = el("level").value;
    const { version, order } = allocate(role, level);
    write("notice", "");
    active = {
      code: codeFor(rows.length + 1),
      id: sessionPrefix() + crypto.randomUUID(),
      role,
      level,
      version,
      order,
      rounds: [],
      withdrawn: false,
    };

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
    const full = events.length >= 10000;
    el("help").disabled = el("wrong").disabled = full;
    write(
      "events",
      "求助 " +
        t.help +
        " 次 · 误操作 " +
        t.errors +
        " 次" +
        (full ? " · 达到计数上限，请核对" : ""),
    );
    el("undo").disabled = !events.length;
  };
  for (const key of ["help", "wrong", "undo"])
    el(key).onclick = () => {
      if (phase !== "live") return;
      tick();
      if (phase !== "live") return;
      if (key === "undo") events.pop();
      else if (events.length < 10000) events.push(key);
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
    if (rows.length >= limit) {
      write("notice", "本批已满 500 场。请先导出，再清空本批。");
      el("save").focus();
    } else el("role").focus();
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
  const codeFor = (n) => "P" + String(n).padStart(3, "0");
  const rate = (n, d) => (d ? n / d : null);
  const difference = (current, base) =>
    current === null || base === null ? null : current - base;
  function summarize(group) {
    const paired = group.filter(
      (p) => p.rounds.length === 2 && p.rounds.every((r) => r.independent),
    );
    return {
      assigned: group.length,
      orderAB: count(group, (p) => p.order === "AB"),
      orderBA: count(group, (p) => p.order === "BA"),
      withdrawn: count(group, (p) => p.withdrawn),
      rounds: [0, 1].map((i) => {
        const attempts = group.map((p) => p.rounds[i]).filter(Boolean);
        const alone = attempts.filter((r) => r.independent);
        const withError = count(attempts, (r) => r.errors > 0);
        return {
          attempted: attempts.length,
          missing: group.length - attempts.length,
          independent: alone.length,
          withHelp: count(attempts, (r) => r.help > 0),
          withError,
          independentRate: rate(alone.length, attempts.length),
          independentLowerBound: rate(alone.length, group.length),
          errorRate: rate(withError, attempts.length),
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
  function summaries(records = rows) {
    const strata = new Set(records.map((p) => p.role + " · " + p.level));
    return [...strata].map((name) => {
      const participants = records.filter(
        (p) => p.role + " · " + p.level === name,
      );
      const cells = allocationCounts(participants);
      const [base, current] = versions();
      const a = summarize(participants.filter((p) => p.version === base));
      const b = summarize(participants.filter((p) => p.version === current));
      return {
        name,
        incompleteBlock: cells.some((c) => c.n !== cells[0].n),
        [base]: a,
        [current]: b,
        change: {
          rounds: b.rounds.map((r, i) => ({
            independentRate: difference(
              r.independentRate,
              a.rounds[i].independentRate,
            ),
            errorRate: difference(r.errorRate, a.rounds[i].errorRate),
            medianIndependentMs: difference(
              r.medianIndependentMs,
              a.rounds[i].medianIndependentMs,
            ),
          })),
          pairedMedianChangeMs: difference(
            b.medianSecondMinusFirstMs,
            a.medianSecondMinusFirstMs,
          ),
        },
      };
    });
  }
  const percent = (x) => (x === null ? "暂无" : (100 * x).toFixed(1) + "%");
  const points = (x) =>
    x === null
      ? "暂无"
      : (x > 0 ? "+" : "") + (100 * x).toFixed(1) + " 个百分点";
  const seconds = (ms) =>
    ms === null ? "暂无" : (ms / 1000).toFixed(1) + " 秒";
  function update() {
    write(
      "count",
      el("mode").selectedOptions[0].textContent + "　" + rows.length + " 场",
    );
    write(
      "context",
      ["pair", "locale", "device"]
        .map((k) => el(k).selectedOptions[0].textContent)
        .join(" · "),
    );
    show("method", rows.length > 0);
    el("results").replaceChildren();
    for (const group of summaries()) {
      const title = document.createElement("h3");
      title.textContent =
        group.name + (group.incompleteBlock ? " · 分组未齐" : " · 已分配整组");
      const grid = document.createElement("div");
      grid.className = "grid";
      el("results").append(title, grid);
      for (const version of versions()) {
        const d = group[version],
          card = document.createElement("article"),
          name = document.createElement("b");
        name.textContent =
          version +
          "　分配 " +
          d.assigned +
          " 人 · 退出 " +
          d.withdrawn +
          " 人 · AB " +
          d.orderAB +
          " / BA " +
          d.orderBA;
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
                percent(r.independentRate) +
                "，按分配 " +
                percent(r.independentLowerBound) +
                "）· 中位 " +
                seconds(r.medianIndependentMs) +
                " · 求助 " +
                r.withHelp +
                " 人 · 误操作 " +
                r.withError +
                " 人（" +
                percent(r.errorRate) +
                "）"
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
      const contrast = document.createElement("div");
      contrast.className = "contrast";
      const [base, current] = versions();
      const first = group.change.rounds[0];
      contrast.textContent =
        first.independentRate === null
          ? "两版均有首题尝试后显示差值。"
          : current +
            " 减 " +
            base +
            " · 首题独立率 " +
            points(first.independentRate) +
            " · 误操作率 " +
            points(first.errorRate) +
            " · 独立耗时中位数差 " +
            seconds(first.medianIndependentMs) +
            " · 配对变化差 " +
            seconds(group.change.pairedMedianChangeMs);
      el("results").append(contrast);
    }
  }
  el("save").onclick = () => {
    if (active || loading || !rows.length) return;
    const mode = el("mode").value;
    const data = {
      schema,
      ...context(),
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
    a.download =
      "af-" +
      el("pair").value.toLowerCase() +
      "-" +
      mode +
      "-" +
      rows.length +
      ".json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  };
  // Files are untrusted. Never render filenames, arbitrary labels or supplied summaries.
  class ImportError extends Error {}
  function check(
    ok,
    message = "记录内容或统计不一致，请使用未经修改的原始导出。",
  ) {
    if (!ok) throw new ImportError(message);
  }
  function fields(obj, keys) {
    check(
      obj !== null &&
        typeof obj === "object" &&
        !Array.isArray(obj) &&
        Object.keys(obj).length === keys.length &&
        keys.every((k) => Object.hasOwn(obj, k)),
    );
  }
  function equal(actual, expected) {
    if (expected === null || typeof expected !== "object")
      return actual === expected;
    if (Array.isArray(expected))
      return (
        Array.isArray(actual) &&
        expected.length === actual.length &&
        expected.every((v, i) => equal(actual[i], v))
      );
    const keys = Object.keys(expected);
    fields(actual, keys);
    return keys.every((k) => equal(actual[k], expected[k]));
  }
  const integer = (n, min, max) =>
    Number.isSafeInteger(n) && n >= min && n <= max;
  function validate(data) {
    check(
      data?.schema === schema,
      "需要 R48 观察台导出的 af-study-2 文件。旧格式无唯一场次编号，请单独留存。",
    );
    fields(data, [
      "schema",
      ...settings,
      "observerReported",
      "maxMs",
      "rows",
      "summary",
    ]);
    check(
      settings.every((k) => data[k] === el(k).value),
      "来源、版本、语言或设备不匹配，请分批处理。",
    );
    check(
      data.maxMs === maxMs &&
        data.observerReported === true &&
        Array.isArray(data.rows) &&
        integer(data.rows.length, 1, limit),
    );
    const seen = new Set();
    for (const [i, p] of data.rows.entries()) {
      fields(p, [
        "code",
        "id",
        "role",
        "level",
        "version",
        "order",
        "withdrawn",
        "rounds",
      ]);
      const prefix = sessionPrefix();
      check(
        p.code === codeFor(i + 1) &&
          typeof p.id === "string" &&
          p.id.startsWith(prefix) &&
          /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/.test(
            p.id.slice(prefix.length),
          ) &&
          !seen.has(p.id),
      );
      seen.add(p.id);
      check(
        typeof p.role === "string" &&
          Object.hasOwn(exercises, p.role) &&
          ["新人", "熟手"].includes(p.level) &&
          versions().includes(p.version) &&
          ["AB", "BA"].includes(p.order) &&
          Array.isArray(p.rounds) &&
          p.rounds.length <= 2 &&
          p.withdrawn === p.rounds.length < 2,
      );
      for (const [j, r] of p.rounds.entries()) {
        fields(r, [
          "task",
          "ms",
          "reason",
          "help",
          "errors",
          "checked",
          "verified",
          "independent",
        ]);
        check(
          r.task === p.order[j] &&
            ["finished", "abandoned", "timeout"].includes(r.reason) &&
            integer(r.ms, 1, maxMs) &&
            (r.reason === "timeout") === (r.ms === maxMs) &&
            integer(r.help, 0, 10000) &&
            integer(r.errors, 0, 10000) &&
            r.help + r.errors <= 10000 &&
            integer(r.checked, 0, r.reason === "finished" ? 2 : 0) &&
            r.verified === (r.checked === 2) &&
            r.independent === (r.verified && r.help === 0),
        );
      }
    }
    check(equal(data.summary, summaries(data.rows)));
  }
  el("load").onclick = () => el("files").click();
  el("files").onchange = async () => {
    const files = [...el("files").files];
    el("files").value = "";
    if (active || loading || !files.length) return;
    loading = true;
    controls();
    el("notice").dataset.error = "false";
    write("notice", "正在本地核对…");
    try {
      check(
        files.length <= 20 && files.every((f) => f.size <= 1024 * 1024),
        "每次最多 20 份，每份不超过 1 MiB。",
      );
      const pending = new Map(rows.map((p) => [p.id, p]));
      let repeated = 0;
      for (const file of files) {
        let data;
        try {
          data = JSON.parse(await file.text());
        } catch {
          throw new ImportError("无法读取文件，请选择完整的匿名 JSON。");
        }
        validate(data);
        for (const row of data.rows) {
          const prior = pending.get(row.id);
          if (prior) {
            check(
              equal({ ...row, code: prior.code }, prior),
              "同一场次有不同记录，请核对原始导出。",
            );
            repeated++;
          } else {
            check(pending.size < limit, "合并超过 500 场，请分批处理。");
            pending.set(row.id, { ...row, code: codeFor(pending.size + 1) });
          }
        }
      }
      const added = pending.size - rows.length;
      if (
        added &&
        el("mode").value === "observed" &&
        !window.confirm(
          "确认新增 " +
            added +
            " 场均已获同意，参与者互不重复，试用条件相同且没有混入演练？",
        )
      ) {
        write("notice", "已取消，记录未变。");
        return;
      }
      rows.splice(0, rows.length, ...pending.values());
      update();
      write(
        "notice",
        "新增 " +
          added +
          " 场，跳过 " +
          repeated +
          " 场重复记录。共 " +
          rows.length +
          (rows.length === limit ? " 场，已达上限，请先导出。" : " 场。"),
      );
    } catch (e) {
      el("notice").dataset.error = "true";
      write(
        "notice",
        "未合并，原记录不变。" +
          (e instanceof ImportError ? e.message : "请核对文件格式。"),
      );
    } finally {
      loading = false;
      el("agreed").checked = false;
      consent();
    }
  };
  el("reset").onclick = () => {
    if (
      active ||
      loading ||
      !window.confirm("清空所有记录并恢复演练模式？请先导出本批数据。")
    )
      return;
    rows.length = 0;
    write("notice", "");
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
