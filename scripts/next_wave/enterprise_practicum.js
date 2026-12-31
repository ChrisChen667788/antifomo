// Only display the current assignment and the server's bounded report.
const phases = {
  invited: "待本人同意",
  ready: "待开始",
  running: "作答中",
  expired: "待登记超时",
  complete: "已完成",
  stale: "授权或项目已变更",
};
function add(host, tag, text, cls) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  host.append(node);
  return node;
}
function select(host, name, title, options, value = "") {
  const label = add(host, "label", title);
  const input = add(label, "select");
  input.name = name;
  input.required = true;
  if (!value) add(input, "option", "请选择").value = "";
  for (const [key, text] of options) add(input, "option", text).value = key;
  input.value = value;
  return input;
}
function checkbox(host, name, title, required = false) {
  const label = add(host, "label", null, "practice-check");
  const input = add(label, "input");
  input.type = "checkbox";
  input.name = name;
  input.required = required;
  add(label, "span", title);
  return input;
}
function timer(host, elapsed, limit) {
  const value = add(host, "span", null, "practice-time");
  value.setAttribute("role", "timer");
  const start = performance.now();
  function update() {
    const left =
      limit - elapsed - Math.floor((performance.now() - start) / 1000);
    value.textContent =
      left > 0
        ? "剩余 " + Math.floor(left / 60) + " 分 " + (left % 60) + " 秒"
        : "请重新读取并登记超时";
    if (left <= 60) value.classList.add("practice-warning");
    if (left > 0 && host.isConnected) setTimeout(update, 1000);
  }
  update();
}
function report(root, data, state) {
  add(root, "h3", "同岗配对结果");
  add(root, "p", data.notice);
  if (!data.groups.length) add(root, "p", "还没有已同意且授权有效的参与者。");
  for (const group of data.groups) {
    const box = add(root, "div", null, "practice-group");
    add(box, "h4", group.role + " · " + state.modes[group.mode]);
    if (group.suppressed) {
      add(
        box,
        "p",
        "本组完成配对不足 " + data.human_min + " 人，暂不展示统计。",
      );
      continue;
    }
    add(
      box,
      "p",
      "已配对 " +
        group.paired +
        " / 已同意 " +
        group.enrolled +
        (group.arms
          ? " 人 · 其中先试 " +
            data.arms.baseline +
            " 的有 " +
            group.baseline_first +
            " 人"
          : " 人"),
    );
    if (!group.arms) continue;
    const diff = (v) => (v > 0 ? "+" : "") + v;
    add(
      box,
      "b",
      data.arms.candidate +
        " 相比 " +
        data.arms.baseline +
        " · 独立完成率 " +
        diff(group.change_pp) +
        " 个百分点 · 用时中位数 " +
        diff(group.change_median_s) +
        " 秒",
      "practice-diff",
    );
    const paired = group.paired_changes;
    if (paired) {
      add(
        box,
        "p",
        "每人两题总用时的差值中位数（" +
          data.arms.candidate +
          " 减 " +
          data.arms.baseline +
          "）为 " +
          diff(paired.median_block_delta_ms / 1000) +
          " 秒，包含放弃和超时。误判率按已提交题数计算，归类或动作有错就计一次。",
      );
    }
    const grid = add(box, "div", null, "practice-pair");
    for (const [arm, label] of Object.entries(data.arms)) {
      const x = group.arms[arm];
      const panel = add(grid, "div", null, "practice-arm");
      add(panel, "small", label + "　独立完成率");
      add(panel, "strong", x.independent_pct + "%");
      add(
        panel,
        "small",
        "独立完成 " + x.independent + " / 分配 " + x.tasks + " 题",
      );
      const dl = add(panel, "dl");
      for (const [title, value] of [
        ["用时中位数", x.median_s + " 秒"],
        [
          "独立完成用时中位数",
          x.independent_median_s == null ? "—" : x.independent_median_s + " 秒",
        ],
        ["命中准确 / 已交判断", x.exact + " / " + x.submitted],
        ["其中有授权经验卡", x.exact_card],
        ["未求助且判断正确", x.unaided_correct],
        ["其中检索未准确命中", x.recovered],
        ...(paired
          ? [
              [
                "提交误判率",
                x.submitted
                  ? ((100 * paired.errors[arm]) / x.submitted).toFixed(1) +
                    "%（" +
                    paired.errors[arm] +
                    "/" +
                    x.submitted +
                    "）"
                  : "无提交",
              ],
            ]
          : []),
        ["归类错 / 动作错", x.wrong_cause + " / " + x.wrong_action],
        ["其中高风险动作", x.unsafe],
        ["用过帮助", x.helped],
        ["未作答 / 其中超时", x.skipped + " / " + x.timeout],
        ["平均上手难度（1–5）", x.effort_mean ?? "—"],
      ]) {
        add(dl, "dt", title);
        add(dl, "dd", value);
      }
    }
  }
  add(
    root,
    "small",
    "只比较两版都做完的人。归类和动作都正确、检索准确且未求助，才计入独立完成。类别命中不要求有经验卡。放弃或超时仍算分配题。难度只看已交判断，分数越低越容易。重复做题可能影响结果。",
  );
}

export function render({ state: s, examples, ctx, result }, ui) {
  const root = document.createElement("section");
  root.className = "af-practicum";
  ui.mount(root);
  add(root, "h2", "新人检索试用");
  if (s.phase === "future") {
    add(
      root,
      "p",
      "服务器时间早于最近操作，请校时后重新读取。",
      "practice-warning",
    );
    return;
  }
  const example = (action, row) =>
    examples.find(({ cmd }) => cmd.action === action && cmd.id === row?.id);
  function button(host, action, row, cls) {
    const entry = example(action, row);
    if (!entry) return;
    const btn = add(host, "button", entry.label, cls);
    btn.type = "button";
    btn.onclick = () => ui.send(entry.label, entry.cmd);
  }
  function submit(form, entry, fields) {
    add(form, "button", entry.label, "primary").type = "submit";
    form.onsubmit = (event) => {
      event.preventDefault();
      ui.send(entry.label, { ...entry.cmd, ...fields() });
    };
  }
  if (ctx.readonly)
    add(root, "p", "项目维护中，暂停作答和修改。", "practice-warning");
  if (s.admin) {
    add(
      root,
      "p",
      "每人用两版检索做相同的两道合成题。系统按岗位和试用类型交替安排先后顺序，须由受邀人本人同意。",
    );
    const entry = example("invite");
    if (entry) {
      const form = add(root, "form", null, "practice-invite");
      const names = s.eligible.map((id) => [
        id,
        ctx.names[id] + " · " + id.slice(0, 8),
      ]);
      const participant = select(
        form,
        "participant",
        "受邀项目编辑",
        names,
        entry.cmd.participant,
      );
      const role = select(
        form,
        "role",
        "试用岗位",
        s.roles.map((r) => [r, r]),
        entry.cmd.role,
      );
      const mode = select(
        form,
        "mode",
        "试用类型",
        Object.entries(s.modes),
        entry.cmd.mode,
      );
      submit(form, entry, () => ({
        participant: participant.value,
        role: role.value,
        mode: mode.value,
      }));
    } else if (!ctx.readonly) {
      add(
        root,
        "p",
        s.full
          ? "名额已满，请先核对并撤销不再需要的试用。"
          : "暂无可邀请的其他项目编辑。同一账号同时只保留一轮。",
      );
    }
    add(root, "h3", "参与进度");
    if (!s.rows.length) add(root, "p", "尚未发起试用。");
    for (const row of s.rows) {
      const line = add(root, "div", null, "practice-line");
      const summary = add(line, "div");
      if (row.phase === "stale") {
        add(summary, "b", row.id);
        add(summary, "small", phases.stale + " · 不纳入统计");
      } else {
        add(summary, "b", ctx.names[row.participant] + " · " + row.role);
        add(
          summary,
          "small",
          s.modes[row.mode] +
            " · " +
            phases[row.phase] +
            " · " +
            row.done +
            " / " +
            s.total,
        );
      }
      button(line, "withdraw", row, "practice-warning");
    }
    add(
      root,
      "p",
      "撤销后停止统计，当前轮次不可恢复。真人组须至少 " +
        s.human_min +
        " 人完成配对，合成演练单独展示。",
    );
    button(root, "export");
    if (result?.report) {
      report(root, result.report, s);
      ui.download("下载分组报告", "practicum.json", result.report);
    }
    return;
  }
  const row = s.rows[0];
  if (!row) {
    add(root, "p", "你还没有待办试用。受邀后重新读取即可查看岗位和参加说明。");
    return;
  }
  if (row.phase === "stale") {
    add(root, "p", "授权或项目已变化，试用已停用，结果不再纳入统计。");
    button(root, "withdraw", row);
    return;
  }
  const top = add(root, "div", null, "practice-line");
  add(top, "b", row.role + " · " + s.modes[row.mode]);
  add(top, "small", "已完成 " + row.done + " / " + s.total + " 题");
  const progress = add(root, "progress");
  progress.max = s.total;
  progress.value = row.done;
  progress.setAttribute("aria-label", "试用进度");
  if (row.phase === "invited") {
    add(root, "h3", "开始前，请确认参加方式");
    add(
      root,
      "p",
      "两道合成口语题会分别用两版检索重做。每题限时 " +
        s.limit_s / 60 +
        " 分钟。开始后离开页面仍会计时，两题之间可以休息。",
    );
    add(
      root,
      "p",
      "系统记录你的参与身份、判断结果、耗时、帮助和难度评分。负责人能看进度，导出的结果只按组汇总。可随时退出，之后的统计会排除本轮，已生成的文件和历史修订仍可能保留。",
    );
    const consent = example("consent", row);
    if (consent) {
      const form = add(root, "form");
      const agree = checkbox(
        form,
        "agree",
        row.mode === "human"
          ? "我同意参加本轮试用，并确认本人是该岗位新人，亲自作答"
          : "我同意参加本轮试用",
        true,
      );
      submit(form, consent, () => ({ agree: agree.checked }));
    }
  } else if (row.phase === "ready") {
    add(root, "h3", "准备第 " + (row.done + 1) + " 题");
    add(
      root,
      "p",
      "开始后按题中原话查找经验，结合结果自行归类并选择下一步。无结果也可提交判断。作答后不能重答。",
    );
    button(root, "begin", row, "primary");
  } else if (row.phase === "complete") {
    add(root, "h3", "本轮已完成");
    add(
      root,
      "p",
      "已记录四道题的处理情况。试用仅用于改进检索流程，不用于岗位认证。",
    );
  } else if (row.phase === "expired") {
    add(root, "p", "本题已到时。请登记超时后继续，未作答会计入本轮统计。");
    button(root, "skip", row, "primary");
  } else {
    const line = add(root, "div", null, "practice-line");
    add(line, "b", "第 " + (row.done + 1) + " 题 · 合成情境");
    timer(line, row.elapsed, s.limit_s);
    add(root, "h3", row.question, "practice-question");
    if (row.hint)
      add(
        root,
        "p",
        "提示已记录。先找对话里最需要解决的问题，再核对检索建议是否适用。选择职责内的第一步，避免替其他人签认。",
      );
    if (result?.action === "lookup") {
      const output = add(root, "div", null, "practice-output");
      output.setAttribute("role", "status");
      add(
        output,
        "b",
        result.matched.length
          ? "检索建议 · " + result.matched.join("、")
          : "没有找到匹配类别",
      );
      if (!result.cards.length)
        add(output, "small", "没有可展示的授权经验。请结合情境独立判断。");
      for (const card of result.cards) {
        add(output, "p", card.label + " · " + card.action);
        add(output, "small", card.check);
      }
      const answer = example("answer", row);
      if (answer) {
        const form = add(root, "form", null, "practice-answer");
        const cause = select(
          form,
          "cause",
          "你认为主要原因是什么？",
          Object.entries(row.causes),
        );
        const decision = select(
          form,
          "decision",
          "你会先怎么处理？",
          row.choices.map((x, i) => [i + 1, x]),
        );
        const preview = add(decision.parentElement, "small");
        decision.onchange = () => {
          preview.textContent = decision.value
            ? row.choices[Number(decision.value) - 1]
            : "";
        };
        const effort = select(
          form,
          "effort",
          "学会这样查找有多难？",
          ["很容易", "较容易", "一般", "较难", "很难"].map((x, i) => [
            i + 1,
            i + 1 + " · " + x,
          ]),
        );
        const assisted = checkbox(form, "assisted", "这道题还请了别人帮忙");
        submit(form, answer, () => ({
          proof: result.proof,
          cause: cause.value,
          decision: Number(decision.value),
          effort: Number(effort.value),
          assisted: assisted.checked,
        }));
      }
    } else {
      button(root, "lookup", row, "primary");
    }
    if (!row.hint && !ctx.readonly)
      add(root, "small", "查看提示将计入帮助，需要重新查找并填写判断。");
    button(root, "help", row);
    button(root, "skip", row);
  }
  if (example("withdraw", row)) {
    const exit = add(root, "details");
    add(exit, "summary", "不参加或中途退出");
    add(exit, "p", "退出后本轮不可恢复，不再计入新的统计。");
    button(exit, "withdraw", row, "practice-warning");
  }
}
